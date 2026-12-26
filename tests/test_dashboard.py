"""Tests for the Scenic-ZHA dashboard backend."""

from __future__ import annotations

from datetime import UTC, datetime
import os
from pathlib import Path
import threading
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.scenic_zha import dashboard, dashboard_store
from custom_components.scenic_zha.builtin import HUE_EFFECTS, STANDARD_SCENES
from custom_components.scenic_zha.const import (
    CONF_AUTOMATIONS_LABEL,
    CONF_RECOLOUR_LIGHT_CARDS,
    CONF_REDIRECT_OVERVIEW_LIGHTS,
    CONF_SCENE_IMAGES_PATH,
    CONF_ZONES,
    DOMAIN,
    SIGNAL_PLAYBACK_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
)
from custom_components.scenic_zha.manager import STORE_KEY_DASHBOARD
from custom_components.scenic_zha.models import (
    CapturedScene,
    ColorTemperature,
    EffectScene,
    Lamp,
    LampKind,
    LampState,
    Palette,
    PaletteSource,
    SceneKind,
    ZoneConfig,
)

from .common import (
    FakeTransport,
    call_ws,
    lamp,
    palette,
    stored_data,
    subscribed,
    ws_events,
    ws_ok,
    ws_pushed,
)
from .conftest import GROUP, INTEGRATION, ZONE_ID


def _last_result(conn: Mock) -> Any:
    """Return the payload passed to the most recent `send_result` call."""
    assert conn.send_result.call_count >= 1
    args = conn.send_result.call_args.args
    return args[1] if len(args) > 1 else None


async def test_register_and_unload_script(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Registration registers static paths once and unload removes the extra JS module."""
    assert dashboard.DATA_URL in hass.data
    url = hass.data[dashboard.DATA_URL]
    assert url.startswith(f"{dashboard.LOADER_URL}?v=")
    assert len(url.split("?v=")[1]) == 8
    assert url in hass.data[DATA_EXTRA_MODULE_URL].urls
    assert hass.http.async_register_static_paths.call_count == 1

    # Re-registering is a no-op once DATA_URL is populated.
    await dashboard.async_register(hass)
    assert hass.http.async_register_static_paths.call_count == 1

    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert url not in hass.data[DATA_EXTRA_MODULE_URL].urls


async def test_register_retries_after_static_path_failure(hass: HomeAssistant) -> None:
    """If static path registration raises, DATA_URL remains unset so a retry succeeds."""
    with patch.object(
        hass.http,
        "async_register_static_paths",
        side_effect=[RuntimeError("boom"), None],
    ):
        with pytest.raises(RuntimeError, match="boom"):
            await dashboard.async_register(hass)
        assert dashboard.DATA_URL not in hass.data

        await dashboard.async_register(hass)
        assert dashboard.DATA_URL in hass.data


def _register_lamp(
    hass: HomeAssistant,
    zha_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    item: Lamp,
    *,
    name: str,
    area_id: str | None = None,
    entity_area: bool = False,
    entity_name: str | None = None,
    state_friendly_name: str | None = None,
) -> er.RegistryEntry:
    """Register a ZHA lamp device and entity in registries."""
    dev = device_registry.async_get_or_create(
        config_entry_id=zha_entry.entry_id,
        identifiers={("zha", item.ieee)},
        name=name,
    )
    if area_id is not None and not entity_area:
        device_registry.async_update_device(dev.id, area_id=area_id)
    ent = entity_registry.async_get_or_create(
        "light",
        "zha",
        item.ieee,
        suggested_object_id=item.entity_id.split(".")[1],
        device_id=dev.id,
    )
    if entity_area or entity_name is not None:
        entity_registry.async_update_entity(
            ent.entity_id,
            area_id=area_id if entity_area else None,
            name=entity_name,
        )
    if state_friendly_name is not None:
        hass.states.async_set(item.entity_id, "on", {"friendly_name": state_friendly_name})
    return ent


async def test_config_multi_lamp_room_and_single_light(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    area_registry: ar.AreaRegistry,
    floor_registry: fr.FloorRegistry,
    transport: FakeTransport,
) -> None:
    """Config resolves rooms, single lights, area/floor metadata, lamp sorting and capabilities."""
    hass.config.components.add("zha")
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)

    ground = floor_registry.async_create("Ground", level=0)
    living = area_registry.async_create("Living room", icon="mdi:sofa", floor_id=ground.floor_id)
    study = area_registry.async_create("Study", icon="mdi:desk")

    group_dev = device_registry.async_get_or_create(
        config_entry_id=zha_entry.entry_id,
        identifiers={("zha", f"{GROUP:04x}")},
        name="Living Group",
    )
    device_registry.async_update_device(group_dev.id, area_id=living.id)
    group_light = entity_registry.async_get_or_create(
        "light",
        "zha",
        f"light_zha_group_0x{GROUP:04x}",
        suggested_object_id="living_group",
        config_entry=zha_entry,
        device_id=group_dev.id,
    )
    hass.states.async_set(
        group_light.entity_id,
        "on",
        {"friendly_name": "Living Room Lights", "icon": "mdi:ceiling-light"},
    )

    lamp_a = lamp(1, LampKind.DYNAMIC, signify=True)
    lamp_b = lamp(2, LampKind.COLOR_TEMP, signify=False)
    lamp_c = lamp(3, LampKind.COLOR_TEMP, signify=False)

    _register_lamp(
        hass,
        zha_entry,
        device_registry,
        entity_registry,
        lamp_a,
        name="Zebra Lamp",
        area_id=living.id,
        state_friendly_name="Zebra Lamp",
    )
    _register_lamp(
        hass,
        zha_entry,
        device_registry,
        entity_registry,
        lamp_b,
        name="Alpha Lamp",
        area_id=living.id,
        entity_area=True,
        entity_name="Alpha Lamp",
    )
    ent_c = _register_lamp(
        hass,
        zha_entry,
        device_registry,
        entity_registry,
        lamp_c,
        name="Desk Lamp",
        area_id=study.id,
    )

    def zone_lamps(
        _hass: HomeAssistant, zone: ZoneConfig, *, include_unavailable: bool = False
    ) -> list[Lamp]:
        if zone.group_id == GROUP:
            return [lamp_a, lamp_b]
        if zone.ieee == lamp_c.ieee:
            return [lamp_c]
        raise HomeAssistantError("missing")

    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {"group_id": GROUP, "entity_id": group_light.id, "standard_scenes": ["relax"]},
                {
                    "group_id": None,
                    "entity_id": ent_c.id,
                    "ieee": lamp_c.ieee,
                    "standard_scenes": ["read"],
                },
                {
                    "group_id": 0x9999,
                    "entity_id": "nonexistent-uuid",
                    "standard_scenes": ["bright"],
                },
            ]
        },
    )
    entry.add_to_hass(hass)

    with (
        patch(f"{INTEGRATION}.async_zha_ready", return_value=True),
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", side_effect=zone_lamps),
        patch(
            f"{INTEGRATION}.manager.async_zone_plugs",
            side_effect=lambda _hass, zone: (
                ["switch.living_plug"] if zone.group_id == GROUP else []
            ),
        ),
        patch(f"{INTEGRATION}.async_listen_scene_losses", return_value=lambda: None),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        hass.states.async_set("switch.living_plug", "off", {"friendly_name": "Living Plug"})
        result = _last_result(call_ws(hass, dashboard.websocket_config))

    assert result["add_dashboard"] is True
    room_zone, single_zone = result["zones"]
    assert (room_zone["zone_id"], room_zone["unique_id"]) == (ZONE_ID, f"{GROUP:04x}")
    assert (room_zone["is_group"], room_zone["umbrella"]) == (True, False)
    assert (room_zone["name"], room_zone["icon"]) == ("Living Room Lights", "mdi:ceiling-light")
    assert room_zone["light_entity_id"] == group_light.entity_id
    assert room_zone["select_entity_id"] == entity_registry.async_get_entity_id(
        "select", DOMAIN, f"{GROUP:04x}"
    )
    assert room_zone["dynamic_switch_entity_id"] == entity_registry.async_get_entity_id(
        "switch", DOMAIN, f"{GROUP:04x}_dynamic"
    )
    assert (
        room_zone["area_id"],
        room_zone["area_name"],
        room_zone["area_icon"],
        room_zone["floor_level"],
    ) == (living.id, "Living room", "mdi:sofa", 0)
    assert (room_zone["has_color"], room_zone["has_dynamic"], room_zone["has_signify"]) == (
        True,
        True,
        True,
    )
    assert [item["name"] for item in room_zone["lamps"]] == ["Alpha Lamp", "Zebra Lamp"]
    assert room_zone["plugs"] == [{"entity_id": "switch.living_plug", "name": "Living Plug"}]
    assert room_zone["lamps"][0] == {
        "entity_id": lamp_b.entity_id,
        "ieee": lamp_b.ieee,
        "name": "Alpha Lamp",
        "area_id": living.id,
        "kind": "color_temp",
        "signify": False,
    }

    assert (single_zone["zone_id"], single_zone["is_group"], single_zone["umbrella"]) == (
        lamp_c.ieee,
        False,
        False,
    )
    assert single_zone["plugs"] == []
    assert (single_zone["name"], single_zone["icon"]) == ("Desk Lamp", "mdi:lightbulb")
    assert (single_zone["area_id"], single_zone["area_name"], single_zone["floor_level"]) == (
        study.id,
        "Study",
        None,
    )
    assert (single_zone["has_color"], single_zone["has_dynamic"], single_zone["has_signify"]) == (
        False,
        False,
        False,
    )


async def test_config_umbrella_detection_subset(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    area_registry: ar.AreaRegistry,
    transport: FakeTransport,
) -> None:
    """Umbrella detection flags only groups strictly containing another zone, which shows the plugs
    of the rooms inside it; the live payload holds the same rooms as the config.
    """
    hass.config.components.add("zha")
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)

    area_1 = area_registry.async_create("Living")
    area_2 = area_registry.async_create("Kitchen")

    l1, l2, l3, l4, l5 = lamp(1), lamp(2), lamp(3), lamp(4), lamp(5)
    for item, area_id in (
        (l1, area_1.id),
        (l2, area_2.id),
        (l3, area_1.id),
        (l4, area_1.id),
    ):
        _register_lamp(
            hass,
            zha_entry,
            device_registry,
            entity_registry,
            item,
            name=item.entity_id,
            area_id=area_id,
        )

    # Three group lights and one single light:
    # 0x1001: lamps {l1, l2} -> spans 2 areas but holds no other zone -> umbrella=False
    # 0x1002: lamps {l3, l4} -> same area, but {l3} is a strict subset -> umbrella=True
    # l3:     single light {l3} -> not a group -> umbrella=False
    # 0x1005: lamps {l5} -> only 1 lamp -> umbrella=False
    # 0x1009: its group light is gone -> dormant, left out
    groups = {
        0x1001: ("light.whole_house", [l1, l2]),
        0x1002: ("light.living_all", [l3, l4]),
        0x1005: ("light.solo_group", [l5]),
    }
    for gid, (eid, _) in groups.items():
        ent = entity_registry.async_get_or_create(
            "light", "zha", f"grp_{gid}", suggested_object_id=eid.split(".")[1]
        )
        if gid == 0x1001:
            entity_registry.async_update_entity(ent.entity_id, icon="mdi:lamps")

    def zone_lamps(
        _hass: HomeAssistant, zone: ZoneConfig, *, include_unavailable: bool = False
    ) -> list[Lamp]:
        if zone.group_id is not None:
            return groups[zone.group_id][1] if zone.group_id in groups else []
        return [l3]

    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": 0x1001,
                    "entity_id": "light.whole_house",
                    "standard_scenes": ["relax"],
                },
                {"group_id": 0x1002, "entity_id": "light.living_all", "standard_scenes": ["relax"]},
                {
                    "group_id": None,
                    "entity_id": l3.entity_id,
                    "ieee": l3.ieee,
                    "standard_scenes": ["relax"],
                },
                {"group_id": 0x1005, "entity_id": "light.solo_group", "standard_scenes": ["relax"]},
                {"group_id": 0x1009, "entity_id": "0" * 32, "standard_scenes": ["relax"]},
            ]
        },
    )
    entry.add_to_hass(hass)

    with (
        patch(f"{INTEGRATION}.async_zha_ready", return_value=True),
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", side_effect=zone_lamps),
        patch(
            f"{INTEGRATION}.manager.async_zone_plugs",
            side_effect=lambda _hass, zone: [f"switch.plug_{zone.zone_id}"],
        ),
        patch(f"{INTEGRATION}.async_listen_scene_losses", return_value=lambda: None),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        result = _last_result(call_ws(hass, dashboard.websocket_config))
        with subscribed(hass) as sub:
            (live,) = ws_events(sub)

    by_id = {zone["zone_id"]: zone for zone in result["zones"]}
    assert by_id[str(0x1001)]["umbrella"] is False
    assert by_id[str(0x1001)]["icon"] == "mdi:lamps"
    assert by_id[str(0x1002)]["umbrella"] is True
    assert by_id[str(0x1002)]["icon"] == "mdi:home"
    assert by_id[l3.ieee]["umbrella"] is False
    assert by_id[str(0x1005)]["umbrella"] is False
    assert by_id[str(0x1005)]["icon"] == "mdi:lightbulb-group"
    assert [plug["entity_id"] for plug in by_id[str(0x1002)]["plugs"]] == [
        f"switch.plug_{0x1002}",
        f"switch.plug_{l3.ieee}",
    ]
    assert live["zone_scenes"].keys() == by_id.keys()


async def test_room_order_default_and_shared(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    area_registry: ar.AreaRegistry,
    floor_registry: fr.FloorRegistry,
    transport: FakeTransport,
    hass_storage: dict[str, Any],
) -> None:
    """Default order: umbrella, floor of most lamps, name, no floor last; set_room_order shares."""
    hass.config.components.add("zha")
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)

    ground_area = area_registry.async_create(
        "Ground area", floor_id=floor_registry.async_create("Ground", level=0).floor_id
    )
    upper_area = area_registry.async_create(
        "Upper area", floor_id=floor_registry.async_create("Upper", level=1).floor_id
    )
    lamps = [lamp(n) for n in range(1, 9)]
    for item, area in zip(
        lamps,
        (
            upper_area,
            upper_area,
            ground_area,
            ground_area,
            upper_area,
            None,
            upper_area,
            upper_area,
        ),
        strict=True,
    ):
        _register_lamp(
            hass,
            zha_entry,
            device_registry,
            entity_registry,
            item,
            name=item.entity_id,
            area_id=area.id if area else None,
        )

    # Whole holds every other room's lamps; Zeta is mostly upstairs, Alpha ties (lowest wins),
    # Aardvark is upstairs, and Beta has no floor.
    groups = {
        0x2001: ("Whole", lamps[:6]),
        0x2002: ("Zeta", lamps[:3]),
        0x2003: ("alpha", lamps[3:5]),
        0x2004: ("Aardvark", lamps[6:]),
        0x2005: ("Beta", lamps[5:6]),
    }
    zones = []
    for gid, (name, _) in groups.items():
        object_id = name.lower()
        ent = entity_registry.async_get_or_create(
            "light", "zha", f"grp_{gid}", suggested_object_id=object_id
        )
        entity_registry.async_update_entity(ent.entity_id, name=name)
        zones.append({"group_id": gid, "entity_id": ent.entity_id, "standard_scenes": ["relax"]})

    entry = MockConfigEntry(domain=DOMAIN, options={CONF_ZONES: zones})
    entry.add_to_hass(hass)
    with (
        patch(f"{INTEGRATION}.async_zha_ready", return_value=True),
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(
            f"{INTEGRATION}.manager.async_zone_lamps",
            side_effect=lambda _hass, zone, **_kw: groups[zone.group_id][1],
        ),
        patch(f"{INTEGRATION}.async_listen_scene_losses", return_value=lambda: None),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        zone_ids = {name: str(gid) for gid, (name, _) in groups.items()}
        config = {
            z["zone_id"]: z
            for z in _last_result(call_ws(hass, dashboard.websocket_config))["zones"]
        }
        assert config[zone_ids["Zeta"]]["floor_level"] == 1
        assert config[zone_ids["alpha"]]["floor_level"] == 0
        assert config[zone_ids["Beta"]]["floor_level"] is None

        default = [zone_ids[n] for n in ("Whole", "alpha", "Aardvark", "Zeta", "Beta")]
        with subscribed(hass) as sub:
            assert ws_events(sub)[-1]["room_order"] == default

            new_order = [zone_ids["Zeta"], zone_ids["Beta"]]
            call_ws(hass, dashboard.websocket_set_room_order, {"order": new_order})
            assert (await ws_pushed(hass, sub))[-1]["room_order"] == [
                *new_order,
                *(zone_id for zone_id in default if zone_id not in new_order),
            ]
            await entry.runtime_data.async_save()
            assert hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD]["room_order"] == new_order

            conn = call_ws(hass, dashboard.websocket_set_room_order, {"order": ["nope"]})
            assert conn.send_error.call_args.args[1] == "not_found"


async def test_config_missing_zha_group_fallback(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    group_device: dr.DeviceEntry,
    transport: FakeTransport,
) -> None:
    """When ZHA cannot resolve a zone's lamps, config falls back gracefully."""
    hass.config.components.add("zha")
    with (
        patch(f"{INTEGRATION}.async_zha_ready", return_value=True),
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(
            f"{INTEGRATION}.manager.async_zone_lamps",
            side_effect=HomeAssistantError("group missing"),
        ),
        patch(f"{INTEGRATION}.async_listen_scene_losses", return_value=lambda: None),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        result = _last_result(call_ws(hass, dashboard.websocket_config))

    (zone,) = result["zones"]
    assert zone["lamps"] == []
    assert zone["has_color"] is True
    assert zone["has_dynamic"] is False
    assert zone["has_signify"] is False
    assert zone["umbrella"] is False


async def test_config_all_five_scene_kinds_and_swatches(
    hass: HomeAssistant,
    zha: None,
    group_device: dr.DeviceEntry,
) -> None:
    """Config returns valid metadata, icons and swatches for all five scene kinds."""
    saved_active = CapturedScene(
        key="captured:movie",
        name="Movie night",
        scene_id=20,
        lamps={
            lamp(1).ieee: LampState(on=True, level=127, xy=(0.68, 0.31)),
            lamp(2).ieee: LampState(on=True, level=254, mireds=400),
            lamp(3).ieee: LampState(on=False),
        },
    )
    saved_dark = CapturedScene(
        key="captured:all_off",
        name="All off",
        scene_id=21,
        lamps={lamp(1).ieee: LampState(on=False)},
    )
    saved_zero_mireds = CapturedScene(
        key="captured:zero_mireds",
        name="Zero mireds",
        scene_id=22,
        lamps={lamp(1).ieee: LampState(on=True, level=127, mireds=0)},
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": GROUP,
                    "entity_id": "light.zone_group",
                    "smart_scenes": ["natural_light"],
                    "standard_scenes": ["relax", "nightlight"],
                    "captured_scenes": [
                        saved_active.to_dict(),
                        saved_dark.to_dict(),
                        saved_zero_mireds.to_dict(),
                    ],
                    "effects": ["candle", "sparkle"],
                    "palettes": ["savanna_sunset", "custom:a", "custom:zero_ct"],
                }
            ]
        },
    )
    entry.add_to_hass(hass)

    zero_ct_palette = Palette(
        palette_id="custom:zero_ct",
        name="Zero CT",
        source=PaletteSource.CUSTOM,
        colors=[],
        speed=0.5,
        color_temperature=ColorTemperature(mirek=0, brightness=50.0),
    )

    with (
        patch(
            f"{INTEGRATION}.smart_scenes.dt_util.utcnow",
            return_value=datetime(2026, 4, 15, 8, 30, tzinfo=UTC),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        entry.runtime_data.async_update_palettes(
            [palette("custom:a", name="Mine"), zero_ct_palette]
        )
        await hass.async_block_till_done()

        result = _last_result(call_ws(hass, dashboard.websocket_config))
        with subscribed(hass) as sub:
            sub_scenes = {s["key"]: s for s in ws_events(sub)[0]["zone_scenes"][ZONE_ID]}

    (zone,) = result["zones"]
    scenes = {scene["key"]: scene for scene in zone["scenes"]}
    assert list(scenes) == [
        "natural_light",
        "relax",
        "nightlight",
        "captured:movie",
        "captured:all_off",
        "captured:zero_mireds",
        "candle",
        "sparkle",
        "custom:a",
        "savanna_sunset",
        "custom:zero_ct",
    ]

    # 1. Smart scene at 08:30 UTC -> energize slot.
    smart = scenes["natural_light"]
    assert (smart["kind"], smart["icon"], smart["slot_key"], smart["slot_label"]) == (
        SceneKind.SMART.value,
        "mdi:theme-light-dark",
        "energize",
        "Energize",
    )
    assert (len(smart["rgb_colors"]), smart["brightness"]) == (1, [100])
    assert smart["scene_entity_id"] is not None

    # 2. Standard scenes (concrete mireds and xy RGB conversions).
    assert scenes["relax"]["kind"] == SceneKind.STANDARD.value
    assert scenes["relax"]["rgb_colors"] == [[255, 148, 43]]
    assert scenes["relax"]["brightness"] == [round(STANDARD_SCENES["relax"].brightness)]
    assert scenes["nightlight"]["rgb_colors"] == [[255, 161, 40]]
    assert scenes["nightlight"]["brightness"] == [10]

    # 3. Saved scenes (concrete active RGBs, all-off fallback, and mireds=0 guard).
    movie = scenes["captured:movie"]
    assert (movie["kind"], movie["name"], movie["rgb_colors"], movie["brightness"]) == (
        SceneKind.SAVED.value,
        "Movie night",
        [[255, 54, 26], [255, 159, 70]],
        [50, 100],
    )
    assert scenes["captured:all_off"]["rgb_colors"] == [[255, 167, 88]]
    assert scenes["captured:all_off"]["brightness"] == [1]
    assert scenes["captured:zero_mireds"]["rgb_colors"] == [[255, 167, 88]]

    # 4. Hue effects.
    candle = scenes["candle"]
    assert (
        candle["kind"],
        candle["source"],
        candle["base"],
        candle["preset"],
        candle["chip_name"],
        candle["speed"],
        candle["default_speed"],
        candle["min_speed"],
        candle["max_speed"],
        len(candle["rgb_colors"]),
        candle["brightness"],
    ) == (
        SceneKind.EFFECT.value,
        "builtin",
        "candle",
        1,
        "Default",
        HUE_EFFECTS["candle"].default_speed,
        HUE_EFFECTS["candle"].default_speed,
        0.0,
        1.0,
        1,
        [26],
    )
    assert "chips" not in candle
    assert "color_preset" not in candle
    assert candle["xy_colors"] == [[0.49, 0.41]]

    # 5. Built-in and custom palettes (including zero-mireds color_temperature fallback).
    custom = scenes["custom:a"]
    assert (custom["kind"], custom["source"], custom["speed"], custom["brightness"]) == (
        SceneKind.PALETTE.value,
        "custom",
        0.5,
        [80, 70, 60],
    )
    assert custom["rgb_colors"] == [[255, 54, 26], [0, 255, 66], [57, 53, 255]]
    assert (
        scenes["savanna_sunset"]["source"],
        scenes["savanna_sunset"]["categories"],
        sub_scenes["savanna_sunset"]["categories"],
    ) == ("builtin", ["Cosy", "Summer Glow"], ["Cosy", "Summer Glow"])
    assert all(
        "category" not in scene_map[k]
        for scene_map in (scenes, sub_scenes)
        for k in ("savanna_sunset", "custom:a")
    )
    assert all("categories" not in scene_map["custom:a"] for scene_map in (scenes, sub_scenes))
    assert len(scenes["savanna_sunset"]["rgb_colors"]) == len(
        entry.runtime_data.palettes["savanna_sunset"].colors
    )
    assert scenes["custom:zero_ct"]["rgb_colors"] == [[255, 167, 88]]
    assert "color_temperature" not in scenes["custom:zero_ct"]

    # Every swatch channel in 0..255 and brightness in 1..100.
    for scene in scenes.values():
        assert scene["rgb_colors"]
        assert len(scene["rgb_colors"]) == len(scene["brightness"])
        for rgb in scene["rgb_colors"]:
            assert len(rgb) == 3
            assert all(isinstance(ch, int) and 0 <= ch <= 255 for ch in rgb)
        assert all(isinstance(b, int) and 1 <= b <= 100 for b in scene["brightness"])


async def test_subscribe_initial_and_live_updates(
    hass: HomeAssistant,
    zha: None,
    group_device: dr.DeviceEntry,
) -> None:
    """Subscribe sends initial state, pushes layout/library/slot updates, and cleans up."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": GROUP,
                    "entity_id": "light.zone_group",
                    "smart_scenes": ["natural_light"],
                    "standard_scenes": ["relax", "read", "bright"],
                    "palettes": ["custom:a", "custom:b"],
                }
            ]
        },
    )
    entry.add_to_hass(hass)

    with (
        patch(
            f"{INTEGRATION}.smart_scenes.dt_util.utcnow",
            return_value=datetime(2026, 4, 15, 8, 30, tzinfo=UTC),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        manager = entry.runtime_data
        manager.async_update_palettes([palette("custom:a"), palette("custom:b")])
        await hass.async_block_till_done()

        with subscribed(hass) as sub:
            sub.send_result.assert_called_once_with(1)
            assert len(ws_events(sub)) == 1
            initial = ws_events(sub)[0]
            assert initial["layouts"] == {}
            assert initial["switches"] == []
            assert initial["lamp_scenes"] == {}
            assert initial["smart_slots"][ZONE_ID]["natural_light"]["slot_key"] == "energize"
            assert initial["smart_slots"][ZONE_ID]["natural_light"]["slot_label"] == "Energize"
            assert len(initial["smart_slots"][ZONE_ID]["natural_light"]["rgb_colors"]) == 1

            # 1. set_scenes dedupes order.
            call_ws(
                hass,
                dashboard.websocket_set_scenes,
                {
                    "zone_id": ZONE_ID,
                    "scenes": {
                        "order": ["bright", "relax", "custom:a", "relax"],
                    },
                },
            )
            assert len(await ws_pushed(hass, sub)) == 2
            assert ws_events(sub)[-1]["layouts"][ZONE_ID] == {
                "order": ["bright", "relax", "custom:a"],
            }

            # 2. Removing custom:b from library triggers push & omits stale scene key cleanly.
            manager.async_remove_palettes(["custom:b"])
            assert len(await ws_pushed(hass, sub)) == 3
            assert ws_events(sub)[-1]["layouts"][ZONE_ID] == {
                "order": ["bright", "relax", "custom:a"],
            }

            # 3. Smart slot change triggers push with updated active slot; signals that arrive
            # together are pushed once.
            record = manager._ensure_record(ZONE_ID)
            record.active_key = "natural_light"
            record.active_kind = SceneKind.SMART
            record.smart_slot_scene = "relax"
            async_dispatcher_send(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID), "relax")
            async_dispatcher_send(hass, SIGNAL_PLAYBACK_UPDATED)
            assert len(await ws_pushed(hass, sub)) == 4
            assert (
                ws_events(sub)[-1]["smart_slots"][ZONE_ID]["natural_light"]["slot_key"] == "relax"
            )
            assert (
                ws_events(sub)[-1]["smart_slots"][ZONE_ID]["natural_light"]["slot_label"] == "Relax"
            )

            # 4. Clearing the layout removes the zone's layout.
            call_ws(
                hass,
                dashboard.websocket_set_scenes,
                {"zone_id": ZONE_ID, "scenes": {"order": ["relax"]}},
            )
            assert (await ws_pushed(hass, sub))[-1]["layouts"][ZONE_ID] == {
                "order": ["relax"],
            }

            entry.runtime_data.set_dashboard_layout(ZONE_ID, None)
            assert (await ws_pushed(hass, sub))[-1]["layouts"] == {}

            # 5. An Own Scene is pushed, and a room scene press pushes its removal.
            await manager.async_start_lamp_scene(ZONE_ID, "light.lamp_01", "relax")
            assert (await ws_pushed(hass, sub))[-1]["lamp_scenes"] == {
                "light.lamp_01": {
                    "zone_id": ZONE_ID,
                    "key": "relax",
                    "paused": False,
                    "can_pause": False,
                }
            }
            await manager.async_activate(ZONE_ID, "read")
            assert (await ws_pushed(hass, sub))[-1]["lamp_scenes"] == {}

        # 6. Unsubscribe cleans up all listeners.
        count_after_unsub = len(ws_events(sub))
        async_dispatcher_send(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID), None)
        entry.runtime_data.set_dashboard_layout(ZONE_ID, {"order": ["relax"]})
        assert len(ws_events(sub)) == count_after_unsub


async def test_subscribe_rebinds_slot_listeners_across_zone_changes(
    hass: HomeAssistant,
    zha: None,
    group_device: dr.DeviceEntry,
) -> None:
    """Adding or removing a zone via options reload binds new slot listeners and drops old ones."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": GROUP,
                    "entity_id": "light.zone_group",
                    "smart_scenes": ["natural_light"],
                    "standard_scenes": ["relax"],
                }
            ]
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    with subscribed(hass) as sub:
        assert len(ws_events(sub)) == 1

        zone2_id = str(GROUP + 1)
        hass.config_entries.async_update_entry(
            entry,
            options={
                CONF_ZONES: [
                    *entry.options[CONF_ZONES],
                    {
                        "group_id": GROUP + 1,
                        "entity_id": "light.zone_group",
                        "smart_scenes": ["natural_light"],
                        "standard_scenes": ["relax"],
                    },
                ]
            },
        )
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        count_after_add_reload = len(ws_events(sub))
        assert zone2_id in ws_events(sub)[-1]["smart_slots"]

        record2 = entry.runtime_data._ensure_record(zone2_id)
        current_slot = ws_events(sub)[-1]["smart_slots"][zone2_id]["natural_light"]["slot_key"]
        next_slot = "relax" if current_slot != "relax" else "energize"
        record2.active_key = "natural_light"
        record2.active_kind = SceneKind.SMART
        record2.smart_slot_scene = next_slot
        async_dispatcher_send(hass, SIGNAL_SMART_SCENE_SLOT.format(zone2_id), next_slot)
        assert len(await ws_pushed(hass, sub)) == count_after_add_reload + 1

        hass.config_entries.async_update_entry(
            entry,
            options={CONF_ZONES: [entry.options[CONF_ZONES][0]]},
        )
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        count_after_remove_reload = len(ws_events(sub))
        assert zone2_id not in ws_events(sub)[-1]["smart_slots"]

        record2 = entry.runtime_data._ensure_record(zone2_id)
        record2.active_key = "natural_light"
        record2.active_kind = SceneKind.SMART
        record2.smart_slot_scene = "nightlight"
        async_dispatcher_send(hass, SIGNAL_SMART_SCENE_SLOT.format(zone2_id), "nightlight")
        assert len(ws_events(sub)) == count_after_remove_reload


async def test_subscribe_pushes_on_inactive_smart_scene_boundary(
    hass: HomeAssistant,
    zha: None,
    group_device: dr.DeviceEntry,
) -> None:
    """Inactive smart scenes still push updated smart_slots across time boundaries."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": GROUP,
                    "entity_id": "light.zone_group",
                    "smart_scenes": ["natural_light"],
                    "standard_scenes": ["nightlight", "energize"],
                }
            ]
        },
    )
    entry.add_to_hass(hass)

    now_before = datetime(2026, 4, 15, 6, 58, tzinfo=UTC)
    now_after = datetime(2026, 4, 15, 6, 59, 5, tzinfo=UTC)
    current_now = now_before

    def fake_now() -> datetime:
        return current_now

    with (
        patch(f"{INTEGRATION}.smart_scenes.dt_util.utcnow", side_effect=fake_now),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        with subscribed(hass) as sub:
            assert len(ws_events(sub)) == 1
            assert (
                ws_events(sub)[0]["smart_slots"][ZONE_ID]["natural_light"]["slot_key"]
                == "nightlight"
            )

            # Crossing 06:59 UTC (07:00 - 60s lead-in) updates the inactive smart slot live.
            current_now = now_after
            async_fire_time_changed(hass, now_after)
            await hass.async_block_till_done()

            assert len(ws_events(sub)) == 2
            slot = ws_events(sub)[-1]["smart_slots"][ZONE_ID]["natural_light"]
            assert slot["slot_key"] == "energize"
            assert slot["slot_label"] == "Energize"


async def test_claim_and_add_lights_dashboard(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Claiming, double-claiming, releasing, and adding the dashboard again from the options."""
    assert _last_result(call_ws(hass, dashboard.websocket_config))["add_dashboard"] is True

    # First claim succeeds.
    assert _last_result(call_ws(hass, dashboard.websocket_claim_dashboard)) == {"claimed": True}
    assert _last_result(call_ws(hass, dashboard.websocket_config))["add_dashboard"] is False

    # Second claim fails.
    assert _last_result(call_ws(hass, dashboard.websocket_claim_dashboard)) == {"claimed": False}

    # Release clears claim so next claim succeeds.
    assert _last_result(call_ws(hass, dashboard.websocket_claim_dashboard, {"release": True})) == {
        "claimed": False
    }
    assert _last_result(call_ws(hass, dashboard.websocket_config))["add_dashboard"] is True
    assert _last_result(call_ws(hass, dashboard.websocket_claim_dashboard)) == {"claimed": True}
    assert loaded.runtime_data.dashboard_added is True

    # The options offer to add the dashboard only when it was added and is missing.
    for exists, offered in ((True, False), (False, True)):
        with patch(f"{INTEGRATION}.config_flow._async_dashboard_exists", return_value=exists):
            flow = await hass.config_entries.options.async_init(loaded.entry_id)
        assert ("add_dashboard" in flow["menu_options"]) is offered
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "add_dashboard"}
    )
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "confirm_add_dashboard"}
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert loaded.runtime_data.dashboard_added is False
    assert _last_result(call_ws(hass, dashboard.websocket_config))["add_dashboard"] is True


async def test_ui_options_stream_updates_on_option_change_and_unload(
    hass: HomeAssistant, loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """ui_options streams recolour, redirect and dashboard_path live across updates and unload."""
    scenic_dash = Mock()
    scenic_dash.async_load = AsyncMock(return_value={"strategy": {"type": "custom:scenic-zha"}})
    other_dash = Mock()
    other_dash.async_load = AsyncMock(return_value={"views": []})
    lovelace = Mock(dashboards={None: other_dash, "other": other_dash, "lights": scenic_dash})

    client = ws_clients["admin"]
    with patch.dict(hass.data, {LOVELACE_DATA: lovelace}):
        await ws_ok(client, "ui_options")
        assert (await client.receive_json())["event"] == {
            CONF_RECOLOUR_LIGHT_CARDS: False,
            CONF_REDIRECT_OVERVIEW_LIGHTS: False,
            "dashboard_path": None,
        }

        hass.config_entries.async_update_entry(
            loaded,
            options={
                **loaded.options,
                CONF_RECOLOUR_LIGHT_CARDS: True,
                CONF_REDIRECT_OVERVIEW_LIGHTS: True,
            },
        )
        assert (await client.receive_json())["event"] == {
            CONF_RECOLOUR_LIGHT_CARDS: True,
            CONF_REDIRECT_OVERVIEW_LIGHTS: True,
            "dashboard_path": "/lights",
        }

        hass.config_entries.async_update_entry(
            loaded,
            options={k: v for k, v in loaded.options.items() if k != CONF_REDIRECT_OVERVIEW_LIGHTS},
        )
        assert (await client.receive_json())["event"] == {
            CONF_RECOLOUR_LIGHT_CARDS: True,
            CONF_REDIRECT_OVERVIEW_LIGHTS: False,
            "dashboard_path": None,
        }

        assert await hass.config_entries.async_unload(loaded.entry_id)
        assert (await client.receive_json())["event"] == {
            CONF_RECOLOUR_LIGHT_CARDS: False,
            CONF_REDIRECT_OVERVIEW_LIGHTS: False,
            "dashboard_path": None,
        }


async def test_dashboard_store_roundtrip_and_pruning(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Default dashboard state is omitted; stored data round-trips and prunes bad/deleted zones."""
    # Pre-populate storage with valid, deleted, and malformed entries.
    hass_storage[DOMAIN] = stored_data(
        {
            "palettes": [
                palette("custom:valid", name="Valid Palette").to_dict(),
                {"palette_id": "custom:bad", "name": "Broken", "source": "custom"},
                "not-a-dict",
            ],
            "scenes": {},
            "palettes_cached": {},
            STORE_KEY_DASHBOARD: {
                "added": True,
                "layouts": {
                    ZONE_ID: {"order": ["relax", 123, "relax"]},
                    "deleted_zone": {"order": ["relax"]},
                    "bad_type": "not-a-dict",
                },
                "room_order": [ZONE_ID, "deleted_zone", 5, ZONE_ID],
            },
        }
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    manager = entry.runtime_data
    assert "custom:valid" in manager.palettes
    assert "custom:bad" not in manager.palettes
    assert "Skipping malformed stored palette entry" in caplog.text
    assert manager.dashboard_added is True
    assert manager.dashboard_layouts == {ZONE_ID: {"order": ["relax"]}}
    assert manager.room_order == (ZONE_ID,)

    # Save & reload preserves cleaned state.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD] == {
        "added": True,
        "layouts": {ZONE_ID: {"order": ["relax"]}},
        "room_order": [ZONE_ID],
    }

    # Resetting to default omits STORE_KEY_DASHBOARD on save.
    manager = entry.runtime_data
    manager.claim_dashboard(release=True)
    manager.set_dashboard_layout(ZONE_ID, None)
    manager.set_room_order([])
    await manager.async_save()
    assert STORE_KEY_DASHBOARD not in hass_storage[DOMAIN]["data"]


def test_parse_dashboard_store_malformed_inputs() -> None:
    """Malformed store blobs and layouts safely fall back to defaults."""
    assert dashboard_store.parse_dashboard_store(None, {ZONE_ID}) == (False, {}, [])
    assert dashboard_store.parse_dashboard_store("bad", {ZONE_ID}) == (False, {}, [])
    assert dashboard_store.parse_dashboard_store(
        {"added": "yes", "layouts": [], "room_order": "bad"}, {ZONE_ID}
    ) == (False, {}, [])
    assert dashboard_store.parse_dashboard_store(
        {
            "added": True,
            "layouts": {
                ZONE_ID: {"order": "bad"},
            },
        },
        {ZONE_ID},
    ) == (True, {}, [])
    assert dashboard_store.sanitize_scene_layout("bad") is None
    assert dashboard_store.sanitize_scene_layout({"order": ["relax"], "hidden": ["read"]}) == {
        "order": ["relax"]
    }


def test_scene_images_path_and_scanner(tmp_path: Path) -> None:
    """Path normalization blocks traversal; scanner prefers .webp and skips unsafe entries."""
    assert dashboard_store.normalize_scene_images_path(None) is None
    assert dashboard_store.normalize_scene_images_path("   ") is None
    assert dashboard_store.normalize_scene_images_path("/local/scenic_zha/scenes/") == (
        "scenic_zha/scenes"
    )
    assert dashboard_store.normalize_scene_images_path("www/tiles") == "tiles"
    for bad in (
        "../etc",
        "/local/../etc",
        "https://example.com/a",
        "a\\b",
        "/",
        "/local",
        "local",
        "/www",
        "www",
        ".hidden",
        "a/.secret",
        "a b",
        "~home",
    ):
        with pytest.raises(ValueError, match=r"invalid|Invalid|subfolder"):
            dashboard_store.normalize_scene_images_path(bad)

    www = tmp_path / "www"
    folder = www / "scenic_zha" / "scenes"
    folder.mkdir(parents=True)
    outside = tmp_path / "secret.jpg"
    outside.write_bytes(b"secret")
    (folder / "relax.jpg").write_bytes(b"jpg")
    (folder / "Relax.webp").write_bytes(b"mixed")
    (folder / "relax.webp").write_bytes(b"webp")
    (folder / "Read.PNG").write_bytes(b"png")
    (folder / "relax_original.jpg").write_bytes(b"orig")
    (folder / ".hidden.webp").write_bytes(b"hidden")
    (folder / "bad.txt").write_bytes(b"txt")
    (folder / "escape.webp").symlink_to(outside)

    mtime, images = dashboard_store.scan_scene_images(www, "scenic_zha/scenes")
    assert mtime is not None
    assert set(images) == {"relax", "read"}
    assert images["relax"].startswith("/local/scenic_zha/scenes/relax.webp?v=")
    assert images["read"].startswith("/local/scenic_zha/scenes/Read.PNG?v=")
    assert dashboard_store.scan_scene_images(www, "missing") == (None, {})


async def test_scene_images_in_dashboard_payloads(
    hass: HomeAssistant, loaded: MockConfigEntry, tmp_path: Path
) -> None:
    """Configured scene images attach to config, library, and subscribe payloads."""
    www = tmp_path / "www"
    folder = www / "scenic_zha" / "scenes"
    folder.mkdir(parents=True)
    (folder / "relax.webp").write_bytes(b"webp")
    (folder / "adrift.jpg").write_bytes(b"jpg")

    with patch.object(hass.config, "path", return_value=str(www)):
        hass.config_entries.async_update_entry(
            loaded, options={**loaded.options, CONF_SCENE_IMAGES_PATH: "scenic_zha/scenes"}
        )
        manager = loaded.runtime_data
        await manager.async_refresh_scene_images(notify=True)
        await hass.async_block_till_done()

        cfg = call_ws(hass, dashboard.websocket_config).send_result.call_args.args[1]
        cfg_scenes = {s["key"]: s for s in cfg["zones"][0]["scenes"]}
        assert cfg_scenes["relax"]["image"].startswith("/local/scenic_zha/scenes/relax.webp?v=")
        assert "image" not in cfg_scenes.get("read", {})

        lib = call_ws(hass, dashboard.websocket_library).send_result.call_args.args[1]
        lib_scenes = {s["key"]: s for s in lib["scenes"]}
        assert lib_scenes["adrift"]["image"].startswith("/local/scenic_zha/scenes/adrift.jpg?v=")

        with subscribed(hass) as conn:
            events = await ws_pushed(hass, conn)
            sub_scenes = {s["key"]: s for s in events[-1]["zone_scenes"][ZONE_ID]}
            assert sub_scenes["relax"]["image"].startswith("/local/scenic_zha/scenes/relax.webp?v=")

        # Clearing the option removes image URLs.
        hass.config_entries.async_update_entry(
            loaded,
            options={k: v for k, v in loaded.options.items() if k != CONF_SCENE_IMAGES_PATH},
        )
        await manager.async_refresh_scene_images(notify=True)
        await hass.async_block_till_done()
        cfg2 = call_ws(hass, dashboard.websocket_config).send_result.call_args.args[1]
        assert "image" not in {s["key"]: s for s in cfg2["zones"][0]["scenes"]}["relax"]


async def test_scene_images_auto_refresh_overwrite_and_inflight_race(
    hass: HomeAssistant, loaded: MockConfigEntry, tmp_path: Path
) -> None:
    """Subscription updates trigger rescans on edits, in-place overwrites, and in-flight races."""
    www = tmp_path / "www"
    folder_a = www / "folder_a"
    folder_b = www / "folder_b"
    folder_a.mkdir(parents=True)
    folder_b.mkdir(parents=True)
    relax_a = folder_a / "relax.webp"
    relax_a.write_bytes(b"v1")
    (folder_b / "read.webp").write_bytes(b"b1")

    manager = loaded.runtime_data
    with (
        patch.object(hass.config, "path", return_value=str(www)),
        subscribed(hass) as conn,
    ):
        # 1. Option change triggers automatic refresh via _handle_entry_changed (no manual call).
        hass.config_entries.async_update_entry(
            loaded, options={**loaded.options, CONF_SCENE_IMAGES_PATH: "folder_a"}
        )
        await hass.async_block_till_done()
        events = await ws_pushed(hass, conn)
        first_url = {s["key"]: s for s in events[-1]["zone_scenes"][ZONE_ID]}["relax"]["image"]
        assert first_url.startswith("/local/folder_a/relax.webp?v=")

        # 2. In-place file overwrite (directory mtime unchanged) still updates ?v=.
        st = relax_a.stat()
        os.utime(relax_a, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
        manager.schedule_scene_images_refresh()
        await hass.async_block_till_done()
        events = await ws_pushed(hass, conn)
        second_url = {s["key"]: s for s in events[-1]["zone_scenes"][ZONE_ID]}["relax"]["image"]
        assert second_url != first_url
        assert second_url.startswith("/local/folder_a/relax.webp?v=")

        # 3. Changing folder while a scan is in flight queues a follow-up scan for folder_b.
        entered = threading.Event()
        release = threading.Event()
        real_scan = dashboard_store.scan_scene_images

        def _gated_scan(root: Path, rel: str) -> tuple[int | None, dict[str, str]]:
            if rel == "folder_a":
                entered.set()
                release.wait(timeout=5)
            return real_scan(root, rel)

        with patch(
            "custom_components.scenic_zha.manager.scan_scene_images", side_effect=_gated_scan
        ):
            manager.schedule_scene_images_refresh()
            assert await hass.async_add_executor_job(entered.wait, 5)
            hass.config_entries.async_update_entry(
                loaded, options={**loaded.options, CONF_SCENE_IMAGES_PATH: "folder_b"}
            )
            release.set()
            await hass.async_block_till_done()

        assert set(manager.scene_images) == {"read"}
        assert manager.scene_images["read"].startswith("/local/folder_b/read.webp?v=")


async def test_scene_image_key_normalization_colon_and_case(
    hass: HomeAssistant, loaded: MockConfigEntry, tmp_path: Path
) -> None:
    """Scene image lookup maps colon and mixed-case keys like `candle:2` and `custom:01ARZ...`."""
    www = tmp_path / "www"
    folder = www / "scenes"
    folder.mkdir(parents=True)
    (folder / "candle_2.webp").write_bytes(b"candle")
    (folder / "custom_01arz123.webp").write_bytes(b"custom")
    manager = loaded.runtime_data
    manager.async_update_palettes([palette("custom:01ARZ123")])
    manager.zones[ZONE_ID].palettes = [*manager.zones[ZONE_ID].palettes, "custom:01ARZ123"]
    await manager.async_save_custom_effect(
        ZONE_ID,
        EffectScene(
            key="candle:2",
            base="candle",
            name="Warm Candle",
            source=PaletteSource.CUSTOM,
        ),
        add_to_zone=True,
    )

    with patch.object(hass.config, "path", return_value=str(www)):
        hass.config_entries.async_update_entry(
            loaded, options={**loaded.options, CONF_SCENE_IMAGES_PATH: "scenes"}
        )
        await manager.async_refresh_scene_images(notify=True)
        await hass.async_block_till_done()
        cfg = call_ws(hass, dashboard.websocket_config).send_result.call_args.args[1]
        by_key = {s["key"]: s for s in cfg["zones"][0]["scenes"]}
        assert by_key["candle:2"]["image"].startswith("/local/scenes/candle_2.webp?v=")
        assert by_key["custom:01ARZ123"]["image"].startswith(
            "/local/scenes/custom_01arz123.webp?v="
        )


async def test_zone_payload_inherits_single_shared_lamp_area(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    area_registry: ar.AreaRegistry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """A group zone without an area_id falls back to its member lamps' single shared area."""
    office = area_registry.async_create("Office", icon="mdi:desk")
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    for idx in range(1, 5):
        _register_lamp(
            hass,
            zha_entry,
            device_registry,
            entity_registry,
            lamp(idx),
            name=f"Lamp {idx}",
            area_id=office.id,
        )

    cfg = call_ws(hass, dashboard.websocket_config).send_result.call_args.args[1]
    assert cfg["zones"][0]["area_id"] == office.id
    assert cfg["zones"][0]["area_name"] == "Office"
    assert cfg["zones"][0]["area_icon"] == "mdi:desk"


async def test_subscribe_cache_separates_admin_and_cleans_up(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Shared subscribe cache reuses matching role payloads, separates admin, and cleans up."""
    auto = entity_registry.async_get_or_create(
        "automation", "automation", "cache_uid", suggested_object_id="cache_auto"
    )
    entity_registry.async_update_entity(auto.entity_id, labels={"scenic_cache"})
    hass.config_entries.async_update_entry(
        loaded, options={**loaded.options, CONF_AUTOMATIONS_LABEL: "scenic_cache"}
    )
    await hass.async_block_till_done()

    real_build = dashboard._subscribe_payload
    with (
        patch.object(dashboard, "_subscribe_payload", wraps=real_build) as spy,
        subscribed(hass, admin=True) as admin_a,
        subscribed(hass, admin=True) as admin_b,
        subscribed(hass, admin=False) as reader,
    ):
        assert spy.call_count == 2
        assert "config_id" in ws_events(admin_a)[0]["automations"][0]
        assert "config_id" in ws_events(admin_b)[0]["automations"][0]
        assert "config_id" not in ws_events(reader)[0]["automations"][0]
        assert dashboard.DATA_SUBSCRIBE_CACHE in hass.data

        # No-op playback signal is deduplicated by _last and sends no duplicate frame.
        async_dispatcher_send(hass, SIGNAL_PLAYBACK_UPDATED)
        assert len(await ws_pushed(hass, admin_a)) == 1
        assert len(await ws_pushed(hass, reader)) == 1

    assert dashboard.DATA_SUBSCRIBE_CACHE not in hass.data
