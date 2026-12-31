"""Zone lamps and Zigbee frames through ZHA's zigpy application."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence, Set as AbstractSet
from contextlib import contextmanager, suppress
import functools
import logging
from typing import TYPE_CHECKING, Any, Final, Protocol

from homeassistant.components.zha.helpers import (
    ZHAGatewayProxy,
    get_zha_gateway_proxy,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from zha.application.const import (
    ATTR_IEEE,
    ATTR_TYPE,
    ZHA_GW_MSG,
    ZHA_GW_MSG_DEVICE_INFO,
    ZHA_GW_MSG_DEVICE_JOINED,
    ZHA_GW_MSG_DEVICE_REMOVED,
    ZHA_GW_MSG_GROUP_INFO,
    ZHA_GW_MSG_GROUP_MEMBER_ADDED,
    ZHA_GW_MSG_GROUP_MEMBER_REMOVED,
    ZHA_GW_MSG_GROUP_REMOVED,
)
from zha.application.platforms.light import BaseLight, Light
from zha.application.platforms.light.const import ColorMode
from zha.application.platforms.switch import Switch
from zigpy.exceptions import DeliveryError, ZigbeeException
from zigpy.profiles import zha as zha_profile, zll as zll_profile
from zigpy.types import EUI64
from zigpy.zcl.clusters.general import LevelControl, OnOff
from zigpy.zcl.foundation import ReadAttributesResponse, Status

from .const import DOMAIN
from .engine import SCENE_TRANSITION, TransportError
from .models import Lamp, LampKind, ZoneConfig
from .protocol import (
    ATTR_HUE_FEATURES,
    CLUSTER_HUE_EFFECTS,
    CLUSTER_LEVEL,
    CLUSTER_ON_OFF,
    CLUSTER_SCENES,
    CMD_DYNAMIC_PALETTE,
    MANUFACTURER_SIGNIFY,
    MAX_LEVEL,
    zcl_frame,
)

if TYPE_CHECKING:
    from zha.zigbee.device import Device
    from zha.zigbee.group import Group
    from zigpy.group import Group as ZigpyGroup

_LOGGER = logging.getLogger(__name__)

# minimum lights (when holding every light) or distinct areas for a Whole House group
_MIN_WHOLE_HOUSE_LIGHTS: Final = 2

# manufacturer names of Signify lamps, as ZHA matches them for its Hue light
SIGNIFY_MANUFACTURERS: Final = frozenset({"Philips", "Signify Netherlands B.V."})
# older Hue colour models limited to Gamut A or Gamut B rather than Hue's widest Gamut C
NARROW_GAMUT_MODELS: Final = (
    "LCT001",
    "LCT002",
    "LCT003",
    "LCT007",
    "LLM001",
    "LST001",
    "LLC005",
    "LLC006",
    "LLC007",
    "LLC010",
    "LLC011",
    "LLC012",
    "LLC013",
    "LLC014",
)
# retries of a failed send and the seconds between them, long enough for a busy channel to clear
SEND_RETRIES: Final = 2
SEND_RETRY_DELAY: Final = 0.5
# extra seconds after a fade to cover ZHA's 1 s current_level min_interval and mesh jitter
_ASSUME_TRANSITION_BUFFER: Final = 2.0
# fades of at least this duration (seconds) are polled by FadePoller rather than suppressed
_MAX_GUARDED_TRANSITION: Final = 30.0


class ZhaSceneTransport:
    """
    Sends Scenes cluster frames through ZHA's zigpy application controller.

    A failed send is tried again before an error is raised.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the transport."""
        self._hass = hass

    def _endpoint(self, lamp: Lamp) -> tuple[Any, Any]:
        """Return the ZHA device and zigpy endpoint of a lamp."""
        try:
            devices = _gateway_proxy(self._hass).gateway.devices
        except HomeAssistantError as err:
            raise TransportError(str(err)) from err
        try:
            device = devices[EUI64.convert(lamp.ieee)]
        except KeyError as err:
            raise TransportError(f"device {lamp.ieee} not found in ZHA") from err
        try:
            endpoint = device.device.endpoints[lamp.endpoint_id]
        except KeyError as err:
            raise TransportError(
                f"endpoint {lamp.endpoint_id} of {lamp.ieee} not found in ZHA"
            ) from err
        return device, endpoint

    def _cluster(self, lamp: Lamp, cluster_id: int) -> tuple[Any, Any]:
        """Return the zigpy endpoint and one input cluster of a lamp."""
        _, endpoint = self._endpoint(lamp)
        try:
            return endpoint, endpoint.in_clusters[cluster_id]
        except KeyError as err:
            raise TransportError(f"cluster 0x{cluster_id:04x} not found") from err

    def _zigpy_group(self, group_id: int) -> ZigpyGroup:
        """Return the zigpy group of a ZHA group."""
        try:
            groups = _gateway_proxy(self._hass).gateway.groups
        except HomeAssistantError as err:
            raise TransportError(str(err)) from err
        try:
            return groups[group_id].zigpy_group
        except KeyError as err:
            raise TransportError(f"group 0x{group_id:04x} not found in ZHA") from err

    async def async_scene_request(
        self, lamp: Lamp, command_id: int, payload: bytes, *, manufacturer: int | None = None
    ) -> int:
        """
        Send a Scenes cluster command to one lamp.

        :param manufacturer: Manufacturer code of a manufacturer specific command.
        :return: ZCL status of the lamp's response.
        :raises TransportError: The lamp did not answer.
        """
        device, endpoint = self._endpoint(lamp)
        tsn = device.device.get_sequence()
        with _translate_errors():
            response = await endpoint.request(
                CLUSTER_SCENES,
                tsn,
                zcl_frame(tsn, command_id, payload, manufacturer=manufacturer),
                command_id=command_id,
                retries=SEND_RETRIES,
                retry_delay=SEND_RETRY_DELAY,
            )
        # the scene response or a default response, both carry a status; zigpy parses the
        # Signify Add Scene response as Remove Scene Response, which has the same layout
        return int(response.status)

    async def async_read_features(self, lamp: Lamp) -> int:
        """
        Read the Hue features bitmap of one lamp.

        :raises TransportError: The lamp did not answer or did not report the bitmap.
        """
        _, cluster = self._cluster(lamp, CLUSTER_HUE_EFFECTS)
        with _translate_errors():
            response = await cluster.read_attributes_raw(
                [ATTR_HUE_FEATURES],
                manufacturer=MANUFACTURER_SIGNIFY,
                retries=SEND_RETRIES,
                retry_delay=SEND_RETRY_DELAY,
            )
        # a lamp that rejects the read answers with a default response instead
        records = response.status_records if isinstance(response, ReadAttributesResponse) else []
        if not records or records[0].status != Status.SUCCESS:
            raise TransportError(f"no features in {response}")
        return int(records[0].value.value)

    async def async_read_level(self, lamp: Lamp) -> int | None:
        """
        Read the current level (`0..254`) of one lamp without retrying.

        Uses `read_attributes` so zigpy emits an attribute event and ZHA updates the light
        entity (and any group light holding it).

        :return: Clamped level `0..254`, or None when no integer value was returned.
        :raises TransportError: The lamp did not answer or lacks the Level Control cluster.
        """
        _, cluster = self._cluster(lamp, CLUSTER_LEVEL)
        attr_id = LevelControl.AttributeDefs.current_level.id
        with _translate_errors():
            success, _ = await cluster.read_attributes([attr_id], allow_cache=False, retries=0)
        value = success.get(attr_id)
        if isinstance(value, bool) or not isinstance(value, int):
            return None
        return max(0, min(MAX_LEVEL, int(value)))

    async def async_ping(self, lamp: Lamp) -> None:
        """
        Verify a lamp responds on Zigbee by reading its `OnOff.on_off` attribute without retrying.

        Uses `read_attributes` so zigpy emits an attribute event and ZHA updates the light
        entity (and any group light holding it) with its real state.

        :raises TransportError: The lamp did not answer or lacks the On/Off cluster.
        """
        _, cluster = self._cluster(lamp, CLUSTER_ON_OFF)
        attr_id = OnOff.AttributeDefs.on_off.id
        with _translate_errors():
            await cluster.read_attributes([attr_id], allow_cache=False, retries=0)

    async def async_start_dynamic(self, group_id: int, payload: bytes) -> None:
        """
        Groupcast the Signify scene command to a Zigbee group.

        :param payload: From `dynamic_palette_payload` or `hue_recall_payload`.
        :raises TransportError: The frame could not be sent.
        """
        await self.async_group_command(
            group_id,
            CLUSTER_SCENES,
            CMD_DYNAMIC_PALETTE,
            payload,
            manufacturer=MANUFACTURER_SIGNIFY,
        )

    async def async_start_dynamic_lamp(self, lamp: Lamp, payload: bytes) -> None:
        """
        Unicast the Signify scene command to one lamp.

        :param payload: From `dynamic_palette_payload` or `hue_recall_payload`.
        :raises TransportError: The frame could not be sent.
        """
        await self.async_command(
            lamp, CLUSTER_SCENES, CMD_DYNAMIC_PALETTE, payload, manufacturer=MANUFACTURER_SIGNIFY
        )

    async def async_command(
        self,
        lamp: Lamp,
        cluster_id: int,
        command_id: int,
        payload: bytes,
        *,
        manufacturer: int | None = None,
    ) -> None:
        """
        Unicast a cluster command to one lamp without waiting for a response.

        :param manufacturer: Manufacturer code of a manufacturer specific command.
        :raises TransportError: The frame could not be sent.
        """
        device, endpoint = self._endpoint(lamp)
        tsn = device.device.get_sequence()
        frame = zcl_frame(
            tsn, command_id, payload, manufacturer=manufacturer, disable_default_response=True
        )
        with _translate_errors():
            await endpoint.request(
                cluster_id,
                tsn,
                frame,
                command_id=command_id,
                expect_reply=False,
                retries=SEND_RETRIES,
                retry_delay=SEND_RETRY_DELAY,
            )

    async def async_group_command(
        self,
        group_id: int,
        cluster_id: int,
        command_id: int,
        payload: bytes,
        *,
        manufacturer: int | None = None,
    ) -> None:
        """
        Groupcast a cluster command to a Zigbee group.

        :param manufacturer: Manufacturer code of a manufacturer specific command.
        :raises TransportError: The frame could not be sent.
        """
        group = self._zigpy_group(group_id)
        tsn = group.get_sequence()
        frame = zcl_frame(
            tsn, command_id, payload, manufacturer=manufacturer, disable_default_response=True
        )
        with _translate_errors():
            for attempt in range(SEND_RETRIES + 1):
                try:
                    await group.request(  # type: ignore[no-untyped-call]
                        zha_profile.PROFILE_ID, cluster_id, tsn, frame
                    )
                except DeliveryError as err:
                    if attempt == SEND_RETRIES:
                        raise
                    _LOGGER.debug("Groupcast to group 0x%04x not sent: %s", group_id, err)
                    await asyncio.sleep(SEND_RETRY_DELAY)
                else:
                    return

    @contextmanager
    def guard_transition(
        self, lamps: Sequence[Lamp], *, transition: float | None = None
    ) -> Iterator[None]:
        """
        Suppress mid-fade level reports on `lamps` while a scene dispatch is in flight.

        :param lamps: Lamps about to receive raw ZCL scene or effect frames.
        :param transition: Expected fade duration in seconds, or None for the default fade.
        """
        fade_s = SCENE_TRANSITION / 10 if transition is None else transition
        if fade_s < 0 or fade_s >= _MAX_GUARDED_TRANSITION:
            yield
            return
        guarded: list[Light] = []
        for lamp in lamps:
            light = _resolve_light(self._hass, lamp.entity_id)
            if light is not None and hasattr(light, "async_transition_set_flag"):
                _cancel_transition_listener(light)
                if hasattr(light, "_transition_brightness_buffer"):
                    light._transition_brightness_buffer = None  # noqa: SLF001
                light.async_transition_set_flag()
                guarded.append(light)
        try:
            yield
        finally:
            for light in guarded:
                if light.is_transitioning and getattr(light, "_transition_listener", None) is None:
                    _finish_transition(light)

    def settle_transition(self, lamp: Lamp, *, transition: float | None = None) -> None:
        """
        Extend ZHA's active transition guard on `lamp` without flushing stale mid-fade levels.

        Replaces ZHA's short `async_transition_complete` timer after a `light.turn_on` call so
        mid-fade `current_level` reports buffered during the fade are discarded on expiry instead
        of overwriting the commanded brightness.

        :param lamp: Lamp that just finished a `light.turn_on` call.
        :param transition: Expected fade duration in seconds, or None for the default fade.
        """
        fade_s = SCENE_TRANSITION / 10 if transition is None else transition
        if fade_s < 0 or fade_s >= _MAX_GUARDED_TRANSITION:
            return
        light = _resolve_light(self._hass, lamp.entity_id)
        if light is not None and light.is_transitioning:
            _arm_transition(light, fade_s + _ASSUME_TRANSITION_BUFFER)

    def assume_state(
        self,
        lamp: Lamp,
        level: int | None,
        *,
        xy: tuple[float, float] | None = None,
        mireds: int | None = None,
        transition: float | None = None,
    ) -> None:
        """
        Show a lamp in Home Assistant in the state it was started in; sends nothing.

        :param level: Level 1..254 of a lamp that is on; None for a lamp that is off.
        :param xy: Colour as CIE xy when the scene sets a colour.
        :param mireds: Colour temperature in mired when the scene sets a white shade.
        :param transition: Expected fade duration in seconds, or None for the default fade.
        """
        light = _resolve_light(self._hass, lamp.entity_id)
        if light is not None and light.is_transitioning:
            # ZHA ignores state updates of a light that is still fading
            _clear_transition(light)
        try:
            endpoint, on_off = self._cluster(lamp, CLUSTER_ON_OFF)
        except TransportError as err:
            _LOGGER.debug("Skipping assumed state for %s: %s", lamp.entity_id, err)
            return
        color_updated = False
        if light is not None and level is not None and (xy is not None or mireds is not None):
            color_updated = _assume_light_color(light, xy=xy, mireds=mireds)
        clusters = endpoint.in_clusters
        if level is not None and (cluster := clusters.get(CLUSTER_LEVEL)) is not None:
            cluster.update_attribute(LevelControl.AttributeDefs.current_level.id, level)
        on_off.update_attribute(OnOff.AttributeDefs.on_off.id, level is not None)
        if color_updated and light is not None:
            light.maybe_emit_state_changed_event()
        if light is not None:
            fade_s = SCENE_TRANSITION / 10 if transition is None else transition
            if 0 <= fade_s < _MAX_GUARDED_TRANSITION:
                _arm_transition(light, fade_s + _ASSUME_TRANSITION_BUFFER)


def _resolve_light(hass: HomeAssistant, entity_id: str) -> Light | None:
    """Return the ZHA `Light` entity for `entity_id`, or None when unavailable."""
    try:
        proxy = _gateway_proxy(hass)
    except HomeAssistantError:
        return None
    ref = proxy.get_entity_reference(entity_id)
    raw_light = ref.entity_data.entity if ref is not None else None
    return raw_light if isinstance(raw_light, Light) else None


def _cancel_transition_listener(light: Light) -> None:
    """Cancel any pending transition timer on `light` and drop it from ZHA's handle list."""
    old_handle = getattr(light, "_transition_listener", None)
    if hasattr(light, "_async_unsub_transition_listener"):
        light._async_unsub_transition_listener()  # noqa: SLF001
    elif old_handle is not None and hasattr(old_handle, "cancel"):
        old_handle.cancel()
        if hasattr(light, "_transition_listener"):
            light._transition_listener = None  # noqa: SLF001
    if old_handle is not None and isinstance(
        tracked := getattr(light, "_tracked_handles", None), list
    ):
        with suppress(ValueError):
            tracked.remove(old_handle)


def _clear_transition(light: Light) -> None:
    """Clear an in-progress transition on `light` without flushing a stale brightness buffer."""
    if hasattr(light, "_transition_brightness_buffer"):
        light._transition_brightness_buffer = None  # noqa: SLF001
    if hasattr(light, "transition_off"):
        light.transition_off()  # type: ignore[no-untyped-call]
    if hasattr(light, "_transitioning_individual") and hasattr(
        light, "_async_unsub_transition_listener"
    ):
        light._transitioning_individual = False  # noqa: SLF001
        _cancel_transition_listener(light)
    elif hasattr(light, "async_transition_complete"):
        light.async_transition_complete()


def _finish_transition(light: Light, handle: asyncio.TimerHandle | None = None) -> None:
    """
    End a guarded transition on `light`, discarding non-zero buffered mid-fade brightness.

    Honours a buffered 0 (meaning the lamp reported `on_off = False` while guarded) so a light
    that actually turned off is not left optimistically on.
    """
    buffered = getattr(light, "_transition_brightness_buffer", None)
    _clear_transition(light)
    if handle is not None and isinstance(tracked := getattr(light, "_tracked_handles", None), list):
        with suppress(ValueError):
            tracked.remove(handle)
    if buffered == 0:
        if hasattr(light, "_state"):
            light._state = False  # noqa: SLF001
        if hasattr(light, "maybe_emit_state_changed_event"):
            light.maybe_emit_state_changed_event()


def _arm_transition(light: Light, duration: float) -> None:
    """Arm a transition guard on `light` for `duration` seconds without flushing mid-fade levels."""
    if not hasattr(light, "async_transition_set_flag"):
        return
    _cancel_transition_listener(light)
    light.async_transition_set_flag()
    if (
        hasattr(light, "_transition_listener")
        and hasattr(light, "_transitioning_individual")
        and hasattr(light, "_async_unsub_transition_listener")
    ):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            _clear_transition(light)
            return
        handle_box: list[asyncio.TimerHandle] = []

        def _on_complete() -> None:
            _finish_transition(light, handle_box[0] if handle_box else None)

        handle = loop.call_later(duration, _on_complete)
        handle_box.append(handle)
        light._transition_listener = handle  # noqa: SLF001
        if isinstance(tracked := getattr(light, "_tracked_handles", None), list):
            tracked.append(handle)
    elif hasattr(light, "async_transition_start_timer"):
        light.async_transition_start_timer(duration)


def _assume_light_color(
    light: Light,
    *,
    xy: tuple[float, float] | None,
    mireds: int | None,
) -> bool:
    """Update ZHA's cached colour mode and value on `light`; return whether it changed."""
    supported = light.supported_color_modes
    # ZHA's Light entity does not listen to Color cluster reports, and
    # restore_external_state_attributes leaves the inactive attribute set across mode switches.
    if xy is not None and ColorMode.XY in supported:
        return _set_light_color(light, ColorMode.XY, xy, None)
    if mireds is not None and ColorMode.COLOR_TEMP in supported:
        lo, hi = light.min_mireds, light.max_mireds
        if lo and hi and lo <= hi:
            mireds = min(max(mireds, lo), hi)
        return _set_light_color(light, ColorMode.COLOR_TEMP, None, mireds)
    return False


def _set_light_color(
    light: Light, mode: ColorMode, xy: tuple[float, float] | None, mireds: int | None
) -> bool:
    """Set ZHA's private colour state of `light`; log and return False if ZHA changed it."""
    if not all(hasattr(light, attr) for attr in ("_color_mode", "_xy_color", "_color_temp")):
        _warn_light_changed()
        return False
    light._color_mode, light._xy_color, light._color_temp = mode, xy, mireds  # noqa: SLF001
    return True


@functools.cache
def _warn_light_changed() -> None:
    """Log once that ZHA's lights no longer keep their colour where Scenic-ZHA sets it."""
    _LOGGER.warning(
        "ZHA changed how lights keep their colour: lights may show their old colour after a "
        "scene until Scenic-ZHA is updated"
    )


@callback
def async_zha_ready(hass: HomeAssistant) -> bool:
    """Return whether ZHA's gateway is running."""
    try:
        get_zha_gateway_proxy(hass)
    except ValueError:
        return False
    return True


@callback
def device_last_seen(hass: HomeAssistant, ieee: str) -> float | None:
    """Return ZHA's `last_seen` timestamp for `ieee`, or None when unavailable."""
    try:
        device = _gateway_proxy(hass).gateway.devices.get(EUI64.convert(ieee))
    except HomeAssistantError, ValueError:
        return None
    last_seen = getattr(device, "last_seen", None)
    if isinstance(last_seen, bool) or not isinstance(last_seen, int | float):
        return None
    return float(last_seen)


@callback
def _async_group_lights(hass: HomeAssistant) -> dict[str, int]:
    """Return the ZHA group light entity ids with their Zigbee group id."""
    return {
        # a plain int: zigpy's group id type prints as hex, which would leak into storage keys
        ref.ha_entity_id: int(ref.entity_data.group_proxy.group.group_id)
        for refs in _gateway_proxy(hass).ha_entity_refs.values()
        for ref in refs
        if ref.entity_data.group_proxy is not None
        and ref.entity_data.is_group_entity
        and isinstance(ref.entity_data.entity, BaseLight)
    }


@callback
def async_device_lights(hass: HomeAssistant) -> dict[str, str]:
    """Return the light entity ids of ZHA devices with the IEEE address of their device."""
    return {
        ref.ha_entity_id: str(ref.entity_data.device_proxy.device.ieee)
        for refs in _gateway_proxy(hass).ha_entity_refs.values()
        for ref in refs
        if isinstance(ref.entity_data.entity, Light)
    }


@callback
def async_color_temperature_lights(hass: HomeAssistant) -> dict[str, Lamp]:
    """Return the ZHA device lights with colour temperature as lamps, by entity id."""
    lamps = (
        _lamp(light.device, light.endpoint.id, ref.ha_entity_id, light)
        for refs in _gateway_proxy(hass).ha_entity_refs.values()
        for ref in refs
        if isinstance(light := ref.entity_data.entity, Light)
    )
    return {lamp.entity_id: lamp for lamp in lamps if lamp.max_mireds is not None}


class _GroupMember(Protocol):
    """Minimal ZHA group member shape used to resolve light entities."""

    @property
    def device(self) -> Device:
        """Return the member's ZHA device."""

    @property
    def associated_entities(self) -> Iterable[object]:
        """Return the ZHA entities associated with this group member."""


def _member_light(proxy: ZHAGatewayProxy, member: _GroupMember) -> tuple[str, BaseLight] | None:
    """Return `(entity_id, light)` for a ZHA group member's light entity, if registered."""
    light = next((e for e in member.associated_entities if isinstance(e, BaseLight)), None)
    if light is None:
        return None
    refs = proxy.ha_entity_refs.get(member.device.ieee, [])
    light_entity: object = light
    entity_id = next(
        (ref.ha_entity_id for ref in refs if ref.entity_data.entity is light_entity), None
    )
    return None if entity_id is None else (entity_id, light)


@callback
def async_zone_lamps(
    hass: HomeAssistant, zone: ZoneConfig, *, include_unavailable: bool = False
) -> list[Lamp]:
    """
    Return the available lights of a zone.

    :param include_unavailable: Also return the lights that are unavailable now, like a lamp
        whose wall switch is off.
    :raises HomeAssistantError: ZHA is not loaded, or the zone's group or light does not
        exist.
    """
    proxy = _gateway_proxy(hass)
    if zone.group_id is None:
        return _single_lamp(hass, proxy, zone.entity_id, include_unavailable=include_unavailable)
    lamps = []
    for member in _group(proxy, zone.group_id).members:
        if not include_unavailable and not member.device.available:
            continue
        if (resolved := _member_light(proxy, member)) is None:
            continue
        entity_id, light = resolved
        lamps.append(_lamp(member.device, member.endpoint_id, entity_id, light))
    return lamps


def _group_plugs(proxy: ZHAGatewayProxy, group: Group) -> list[str]:
    """Return the `Switch` plug entity ids from a ZHA group's members."""
    plugs: list[str] = []
    for member in group.members:
        switch = next((e for e in member.associated_entities if isinstance(e, Switch)), None)
        if switch is None:
            continue
        refs = proxy.ha_entity_refs.get(member.device.ieee, [])
        plugs.extend(ref.ha_entity_id for ref in refs if ref.entity_data.entity is switch)
    return plugs


@callback
def async_zone_plugs(hass: HomeAssistant, zone: ZoneConfig) -> list[str]:
    """
    Return the entity ids of the plugs in a zone's ZHA group.

    A plug is a group member with ZHA's on/off switch entity, not one of its configuration
    switches. A single-light zone also picks up plugs from any ZHA group whose sole light
    member is that light.

    :raises HomeAssistantError: ZHA is not loaded, or the zone's group does not exist.
    """
    proxy = _gateway_proxy(hass)
    if zone.group_id is not None:
        return _group_plugs(proxy, _group(proxy, zone.group_id))
    if not zone.ieee:
        return []
    plugs: list[str] = []
    for group in proxy.gateway.groups.values():
        light_ieees = {
            str(m.device.ieee)
            for m in group.members
            if any(isinstance(e, BaseLight) for e in m.associated_entities)
        }
        if light_ieees == {zone.ieee}:
            plugs.extend(_group_plugs(proxy, group))
    return list(dict.fromkeys(plugs))


def entity_area_id(
    entity_id: str, entities: er.EntityRegistry, devices: dr.DeviceRegistry
) -> str | None:
    """Return an entity's area id from its registry entry or else its device."""
    if (entry := entities.async_get(entity_id)) is None:
        return None
    if entry.area_id is None and entry.device_id is not None:
        device = devices.async_get(entry.device_id)
        return None if device is None else device.area_id
    return entry.area_id


def send_failed(err: Exception) -> HomeAssistantError:
    """Return the error for a scene command that could not be sent."""
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="send_failed",
        translation_placeholders={"error": str(err)},
    )


def _group_area_ids(
    proxy: ZHAGatewayProxy, entities: er.EntityRegistry, devices: dr.DeviceRegistry
) -> dict[int, set[str]]:
    """Return distinct non-None Home Assistant area ids across each ZHA group's light members."""
    group_areas: dict[int, set[str]] = {}
    for group_id, group in proxy.gateway.groups.items():
        areas: set[str] = set()
        for member in group.members:
            if (resolved := _member_light(proxy, member)) is not None and (
                area_id := entity_area_id(resolved[0], entities, devices)
            ) is not None:
                areas.add(area_id)
        group_areas[int(group_id)] = areas
    return group_areas


@callback
def async_find_rooms(
    hass: HomeAssistant, stored: AbstractSet[str] = frozenset()
) -> tuple[dict[str, ZoneConfig], frozenset[str]] | None:
    """
    Find the rooms ZHA has: its light groups and the lights that are in no room group.

    A group whose lights strictly contain those of another group, that holds every light ZHA
    has (two or more), or whose lights span two or more areas is a Whole House group. It is a
    room, but it does not count when deciding which lights are single rooms. Groups that have
    lost their group light count for that when they are stored rooms, so a room losing a lamp
    does not turn the Whole House group into an ordinary room. The lamps of such a group are
    single rooms meanwhile. Other groups without a group light, like a stray one-lamp group,
    are ignored.

    :param stored: The zone ids of the rooms stored.

    :return: None when ZHA is not running. Otherwise the bare zones of the rooms whose light
        entity exists, by zone id, and the zone ids of all rooms in ZHA's library, whether or
        not their entity exists yet.
    """
    if not async_zha_ready(hass):
        return None
    proxy = _gateway_proxy(hass)
    gateway = proxy.gateway
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    group_lights = {
        int(group_id): {
            str(m.device.ieee)
            for m in group.members
            if any(isinstance(e, BaseLight) for e in m.associated_entities)
        }
        for group_id, group in gateway.groups.items()
    }
    group_areas = _group_area_ids(proxy, registry, devices)
    with_entity = {
        int(group_id)
        for group_id, group in gateway.groups.items()
        if any(isinstance(e, BaseLight) for e in group.group_entities.values())
    }
    group_lights = {
        group_id: ieees
        for group_id, ieees in group_lights.items()
        if ieees and (group_id in with_entity or str(group_id) in stored)
    }
    all_lights = {
        str(ieee)
        for ieee, device in gateway.devices.items()
        if any(isinstance(e, Light) for e in device.platform_entities.values())
    }

    def is_whole_house(group_id: int, ieees: set[str]) -> bool:
        return (
            any(ieees > other for other in group_lights.values())
            or (len(ieees) >= _MIN_WHOLE_HOUSE_LIGHTS and ieees >= all_lights)
            or len(group_areas.get(group_id, ())) >= _MIN_WHOLE_HOUSE_LIGHTS
        )

    grouped = {
        ieee
        for group_id, ieees in group_lights.items()
        if group_id in with_entity and not is_whole_house(group_id, ieees)
        for ieee in ieees
    }
    single_ieees = all_lights - grouped

    zones: list[ZoneConfig] = []
    for entity_id, group_id in _async_group_lights(hass).items():
        if group_id in with_entity and (entry := registry.async_get(entity_id)):
            zones.append(ZoneConfig(group_id=group_id, entity_id=entry.id))
    for entity_id, ieee in async_device_lights(hass).items():
        if ieee in single_ieees and (entry := registry.async_get(entity_id)):
            zones.append(ZoneConfig(group_id=None, entity_id=entry.id, ieee=ieee))
    known = frozenset(str(group_id) for group_id in gateway.groups) | single_ieees
    return {zone.zone_id: zone for zone in zones}, known


@callback
def async_listen_room_changes(hass: HomeAssistant, on_change: Callable[[], None]) -> CALLBACK_TYPE:
    """
    Report that the rooms may have changed, once after the changes settle.

    A ZHA group or device change, or a light entity added to or removed from the entity
    registry (a new group light, or a group dropping below two lights), calls `on_change`
    five seconds after the last one.

    :param on_change: Called with no arguments.
    """

    async def _notify() -> None:
        on_change()

    debouncer = Debouncer(hass, _LOGGER, cooldown=5, immediate=False, function=_notify)

    @callback
    def _handle_message(message: dict[str, Any]) -> None:
        if message[ATTR_TYPE] in (
            ZHA_GW_MSG_GROUP_MEMBER_ADDED,
            ZHA_GW_MSG_GROUP_MEMBER_REMOVED,
            ZHA_GW_MSG_GROUP_REMOVED,
            ZHA_GW_MSG_DEVICE_REMOVED,
        ):
            debouncer.async_schedule_call()

    @callback
    def _handle_registry(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        data = event.data
        entity_id = data["entity_id"]
        if entity_id.startswith(("light.", "switch.")) and (
            data["action"] in ("create", "remove")
            or (
                data["action"] == "update"
                and bool(set(data["changes"]) & {"area_id", "entity_id", "disabled_by"})
            )
        ):
            debouncer.async_schedule_call()

    @callback
    def _handle_device_registry(event: Event[dr.EventDeviceRegistryUpdatedData]) -> None:
        data = event.data
        if data["action"] == "update" and "area_id" in data["changes"]:
            debouncer.async_schedule_call()

    unsub_zha = async_dispatcher_connect(hass, ZHA_GW_MSG, _handle_message)
    unsub_registry = hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, _handle_registry)
    unsub_device = hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, _handle_device_registry)

    @callback
    def _unsub() -> None:
        unsub_zha()
        unsub_registry()
        unsub_device()
        debouncer.async_shutdown()

    return _unsub


@callback
def async_listen_scene_losses(
    hass: HomeAssistant, forget_lamp: Callable[[str], None], forget_group: Callable[[int], None]
) -> CALLBACK_TYPE:
    """
    Report devices and groups that may have lost their stored scenes.

    :param forget_lamp: Called with the IEEE of a device that joined with a new address
        (a reset lamp gets one) or was removed from ZHA. A power cycle keeps the address
        and the scenes.
    :param forget_group: Called with the id of a ZHA group that lost a member; a lamp
        leaving a group drops the scenes stored under it.
    """

    @callback
    def _handle(message: dict[str, Any]) -> None:
        if message[ATTR_TYPE] in (ZHA_GW_MSG_DEVICE_JOINED, ZHA_GW_MSG_DEVICE_REMOVED):
            forget_lamp(message[ZHA_GW_MSG_DEVICE_INFO][ATTR_IEEE])
        elif message[ATTR_TYPE] == ZHA_GW_MSG_GROUP_MEMBER_REMOVED:
            forget_group(int(message[ZHA_GW_MSG_GROUP_INFO]["group_id"]))

    return async_dispatcher_connect(hass, ZHA_GW_MSG, _handle)


class _DeviceAnnounceListener:
    """Forwards zigpy ZDO `device_announce` callbacks to a handler keyed by IEEE string."""

    __slots__ = ("_ieee", "_on_announce")

    def __init__(self, ieee: str, on_announce: Callable[[str], None]) -> None:
        """Initialize the listener."""
        self._ieee = ieee
        self._on_announce = on_announce

    def device_announce(self, _device: object) -> None:
        """Report that the Zigbee device announced itself on the network."""
        self._on_announce(self._ieee)


@callback
def async_listen_device_announces(
    hass: HomeAssistant,
    ieees: Collection[str],
    on_announce: Callable[[str], None],
) -> CALLBACK_TYPE:
    """
    Listen for Zigbee ZDO device announcements from the given device IEEEs.

    Returns an idempotent unsubscribe callback. When ZHA is not ready, returns a no-op callback.

    :param ieees: Device IEEE addresses to watch.
    :param on_announce: Called with the announcing device's IEEE string.
    """
    try:
        proxy = _gateway_proxy(hass)
    except HomeAssistantError:

        @callback
        def _noop() -> None:
            pass

        return _noop

    registered: list[tuple[Any, _DeviceAnnounceListener]] = []
    for ieee in dict.fromkeys(ieees):
        try:
            eui = EUI64.convert(ieee)
        except ValueError:
            continue
        if (device := proxy.gateway.devices.get(eui)) is None:
            continue
        zdo = device.device.zdo
        listener = _DeviceAnnounceListener(ieee, on_announce)
        zdo.add_listener(listener)
        registered.append((zdo, listener))

    @callback
    def _unsub() -> None:
        while registered:
            zdo, listener = registered.pop()
            zdo.remove_listener(listener)

    return _unsub


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Translate zigpy and timeout errors into `TransportError`."""
    try:
        yield
    except (ZigbeeException, TimeoutError) as err:
        raise TransportError(str(err) or type(err).__name__) from err


def _gateway_proxy(hass: HomeAssistant) -> ZHAGatewayProxy:
    """Return ZHA's gateway proxy."""
    try:
        return get_zha_gateway_proxy(hass)
    except ValueError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="zha_not_ready"
        ) from err


def _group(proxy: ZHAGatewayProxy, group_id: int) -> Group:
    """Return a ZHA group."""
    if (group := proxy.gateway.groups.get(group_id)) is None:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="group_not_found",
            translation_placeholders={"group": f"0x{group_id:04x}"},
        )
    return group


def _single_lamp(
    hass: HomeAssistant,
    proxy: ZHAGatewayProxy,
    entity_id: str,
    *,
    include_unavailable: bool = False,
) -> list[Lamp]:
    """
    Return the lamp of a ZHA light as a list.

    :param include_unavailable: Return the lamp even when it is unavailable; otherwise the list
        is empty then.
    """
    resolved = er.async_resolve_entity_id(er.async_get(hass), entity_id)
    ref = proxy.get_entity_reference(resolved) if resolved else None
    if ref is None or not isinstance(light := ref.entity_data.entity, Light):
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="light_not_found",
            translation_placeholders={"light": resolved or entity_id},
        )
    if not include_unavailable and not light.device.available:
        return []
    return [_lamp(light.device, light.endpoint.id, ref.ha_entity_id, light)]


def _lamp(device: Device, endpoint_id: int, entity_id: str, light: BaseLight) -> Lamp:
    """Return a light on an endpoint of a device as a lamp."""
    endpoint = device.device.endpoints[endpoint_id]
    signify = device.manufacturer in SIGNIFY_MANUFACTURERS
    hue_effects = signify and CLUSTER_HUE_EFFECTS in endpoint.in_clusters
    color_temp = ColorMode.COLOR_TEMP in light.supported_color_modes
    zll = getattr(endpoint, "profile_id", None) == zll_profile.PROFILE_ID
    model = device.model if isinstance(device.model, str) else ""
    wide_gamut = (
        signify
        and ColorMode.XY in light.supported_color_modes
        and not model.upper().startswith(NARROW_GAMUT_MODELS)
    )
    return Lamp(
        ieee=str(device.ieee),
        endpoint_id=endpoint_id,
        entity_id=entity_id,
        kind=_lamp_kind(light, hue_effects=hue_effects),
        signify=signify,
        hue_effects=hue_effects,
        max_mireds=light.max_mireds if color_temp else None,
        min_mireds=light.min_mireds if color_temp else None,
        zll=zll,
        wide_gamut=wide_gamut,
    )


def _lamp_kind(light: BaseLight, *, hue_effects: bool) -> LampKind:
    """Return what a light can do, from its colour modes and the Hue effects cluster."""
    if ColorMode.XY in light.supported_color_modes:
        return LampKind.DYNAMIC if hue_effects else LampKind.COLOR
    if ColorMode.COLOR_TEMP in light.supported_color_modes:
        return LampKind.COLOR_TEMP
    if light.supported_color_modes == {ColorMode.ONOFF}:
        return LampKind.ON_OFF
    return LampKind.PLAIN
