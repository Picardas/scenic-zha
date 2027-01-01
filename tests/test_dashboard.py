"""Tests for the Scenic-ZHA dashboard backend."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
import os
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

from freezegun.api import FrozenDateTimeFactory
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
from homeassistant.util.color import color_temperature_mired_to_kelvin
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from custom_components.scenic_zha import (
    dashboard,
    dashboard_editor,
    dashboard_store,
)
from custom_components.scenic_zha.builtin import HUE_EFFECTS, STANDARD_SCENES
from custom_components.scenic_zha.const import (
    CONF_RECOLOUR_LIGHT_CARDS,
    CONF_REDIRECT_OVERVIEW_LIGHTS,
    CONF_SCENE_IMAGES_PATH,
    CONF_ZONES,
    DOMAIN,
    SIGNAL_PLAYBACK_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
)
from custom_components.scenic_zha.engine import TransportError
from custom_components.scenic_zha.manager import STORE_KEY_DASHBOARD
from custom_components.scenic_zha.models import (
    CapturedScene,
    EffectScene,
    Lamp,
    LampKind,
    LampState,
    PaletteSource,
    SceneKind,
    ZoneConfig,
)
from custom_components.scenic_zha.services import _ACTIVATE_OVERRIDE_SCHEMA

from .common import (
    GROUP,
    INTEGRATION,
    ZONE_ID,
    FakeTransport,
    call_ws,
    lamp,
    palette,
    register_zha_lamps,
    set_palettes,
    stored_data,
    subscribed,
    ws_events,
    ws_ok,
    ws_pushed,
)


def _smart_scene(event: dict[str, Any], zone_id: str, key: str = "natural_light") -> dict[str, Any]:
    """Return the smart scene entry `key` from a subscribe event's `zone_scenes`."""
    return next(s for s in event["zone_scenes"][zone_id] if s["key"] == key)


def _last_result(conn: Mock) -> Any:
    """Return the payload passed to the most recent `send_result` call."""
    assert conn.send_result.call_count >= 1
    args = conn.send_result.call_args.args
    return args[1] if len(args) > 1 else None


async def test_register_retries_and_unloads_script(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """Registration registers static paths once, retries after failure, and unloads cleanly."""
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

    # If static path registration raises, DATA_URL stays unset so a retry succeeds.
    hass.data.pop(dashboard.DATA_URL, None)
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


async def test_config_multi_lamp_room_and_single_light(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    area_registry: ar.AreaRegistry,
    floor_registry: fr.FloorRegistry,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
) -> None:
    """Config resolves rooms, single lights, area/floor metadata, lamp sorting and capabilities."""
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

    ent_a, ent_b, ent_c = register_zha_lamps(
        hass,
        device_registry,
        entity_registry,
        [lamp_a, lamp_b, lamp_c],
        zha_entry=zha_entry,
        areas={lamp_a.ieee: living.id, lamp_c.ieee: study.id},
    )
    hass.states.async_set(ent_a.entity_id, "on", {"friendly_name": "Zebra Lamp"})
    entity_registry.async_update_entity(ent_b.entity_id, area_id=living.id, name="Alpha Lamp")
    device_registry.async_update_device(ent_c.device_id, name="Desk Lamp")

    def zone_lamps(
        _hass: HomeAssistant, zone: ZoneConfig, *, include_unavailable: bool = False
    ) -> list[Lamp]:
        if zone.group_id == GROUP:
            return [lamp_a, lamp_b]
        if zone.ieee == lamp_c.ieee:
            return [lamp_c]
        raise HomeAssistantError("missing")

    missing_light = entity_registry.async_get_or_create(
        "light", "zha", "missing_grp", suggested_object_id="missing_group", config_entry=zha_entry
    )
    entry = make_entry(
        zones=[
            {"group_id": GROUP, "entity_id": group_light.id, "standard_scenes": ["relax"]},
            {
                "group_id": None,
                "entity_id": ent_c.id,
                "ieee": lamp_c.ieee,
                "standard_scenes": ["read"],
            },
            {"group_id": 0x9999, "entity_id": missing_light.id, "standard_scenes": ["bright"]},
        ]
    )

    with (
        patch(f"{INTEGRATION}.manager.async_zone_lamps", side_effect=zone_lamps),
        patch(
            f"{INTEGRATION}.manager.async_zone_plugs",
            side_effect=lambda _hass, zone: (
                ["switch.living_plug"] if zone.group_id == GROUP else []
            ),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        hass.states.async_set("switch.living_plug", "off", {"friendly_name": "Living Plug"})
        result = _last_result(call_ws(hass, dashboard.websocket_config))

    assert result["add_dashboard"] is True
    room_zone, single_zone, missing_zone = result["zones"]
    assert (room_zone["zone_id"], room_zone["is_group"], room_zone["umbrella"]) == (
        ZONE_ID,
        True,
        False,
    )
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
    assert (room_zone["has_color"], room_zone["has_signify"]) == (True, True)
    assert [item["name"] for item in room_zone["lamps"]] == ["Alpha Lamp", "Zebra Lamp"]
    assert room_zone["plugs"] == [{"entity_id": "switch.living_plug", "name": "Living Plug"}]
    assert room_zone["lamps"][0] == {
        "entity_id": lamp_b.entity_id,
        "name": "Alpha Lamp",
        "kind": "color_temp",
        "signify": False,
        "hue_effects": False,
    }
    assert room_zone["lamps"][1]["hue_effects"] is True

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
    assert (single_zone["has_color"], single_zone["has_signify"]) == (False, False)
    assert (
        missing_zone["lamps"],
        missing_zone["has_color"],
        missing_zone["has_signify"],
        missing_zone["umbrella"],
    ) == ([], True, False, False)


async def test_config_umbrella_detection_subset(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    area_registry: ar.AreaRegistry,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
) -> None:
    """Umbrella detection flags only groups strictly containing another zone, which shows the plugs
    of the rooms inside it; the live payload holds the same rooms as the config.
    """
    area_1 = area_registry.async_create("Living", icon="mdi:sofa")
    area_2 = area_registry.async_create("Kitchen")

    l1, l2, l3, l4, l5 = lamp(1), lamp(2), lamp(3), lamp(4), lamp(5)
    register_zha_lamps(
        hass,
        device_registry,
        entity_registry,
        [l1, l2, l3, l4],
        areas={l1.ieee: area_1.id, l2.ieee: area_2.id, l3.ieee: area_1.id, l4.ieee: area_1.id},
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

    entry = make_entry(
        zones=[
            {"group_id": 0x1001, "entity_id": "light.whole_house", "standard_scenes": ["relax"]},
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
    )

    with (
        patch(f"{INTEGRATION}.manager.async_zone_lamps", side_effect=zone_lamps),
        patch(
            f"{INTEGRATION}.manager.async_zone_plugs",
            side_effect=lambda _hass, zone: [f"switch.plug_{zone.zone_id}"],
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        result = _last_result(call_ws(hass, dashboard.websocket_config))
        with subscribed(hass) as sub:
            (live,) = ws_events(sub)

    by_id = {zone["zone_id"]: zone for zone in result["zones"]}
    assert by_id[str(0x1001)]["umbrella"] is False
    assert by_id[str(0x1001)]["area_id"] is None
    assert by_id[str(0x1001)]["icon"] == "mdi:lamps"
    assert (
        by_id[str(0x1002)]["umbrella"],
        by_id[str(0x1002)]["icon"],
        by_id[str(0x1002)]["area_id"],
        by_id[str(0x1002)]["area_name"],
        by_id[str(0x1002)]["area_icon"],
    ) == (True, "mdi:home", area_1.id, "Living", "mdi:sofa")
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
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
    hass_storage: dict[str, Any],
) -> None:
    """Default order: umbrella, floor of most lamps, name, no floor last; set_room_order shares."""
    ground_area = area_registry.async_create(
        "Ground area", floor_id=floor_registry.async_create("Ground", level=0).floor_id
    )
    upper_area = area_registry.async_create(
        "Upper area", floor_id=floor_registry.async_create("Upper", level=1).floor_id
    )
    lamps = [lamp(n) for n in range(1, 9)]
    areas_by_ieee = {
        item.ieee: area.id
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
        )
        if area is not None
    }
    register_zha_lamps(hass, device_registry, entity_registry, lamps, areas=areas_by_ieee)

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

    entry = make_entry(zones=zones)
    with patch(
        f"{INTEGRATION}.manager.async_zone_lamps",
        side_effect=lambda _hass, zone, **_kw: groups[zone.group_id][1],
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


async def test_config_all_five_scene_kinds_and_swatches(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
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
    entry = make_entry(
        smart_scenes=["natural_light"],
        standard_scenes=["relax", "nightlight"],
        captured_scenes=[saved_active.to_dict(), saved_dark.to_dict()],
        effects=["candle", "sparkle"],
        palettes=["savanna_sunset", "custom:a"],
    )

    with patch(
        f"{INTEGRATION}.smart_scenes.dt_util.utcnow",
        return_value=datetime(2026, 4, 15, 8, 30, tzinfo=UTC),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        set_palettes(entry.runtime_data, [palette("custom:a", name="Mine")])
        await hass.async_block_till_done()
        result = _last_result(call_ws(hass, dashboard.websocket_config))

    (zone,) = result["zones"]
    scenes = {scene["key"]: scene for scene in zone["scenes"]}
    assert list(scenes) == [
        "natural_light",
        "relax",
        "nightlight",
        "captured:movie",
        "captured:all_off",
        "candle",
        "sparkle",
        "custom:a",
        "savanna_sunset",
    ]

    smart = scenes["natural_light"]
    assert (smart["kind"], smart["slot_key"], smart["slot_label"]) == (
        SceneKind.SMART.value,
        "energize",
        "Energize",
    )
    assert smart["slot_swatch"] == {
        "brightness": [100],
        "color_temperature": {
            "kelvin": color_temperature_mired_to_kelvin(STANDARD_SCENES["energize"].mireds),
            "brightness": 100,
        },
    }
    assert smart["scene_entity_id"] is not None

    assert (
        scenes["relax"]["kind"],
        scenes["relax"]["brightness"],
        scenes["relax"]["color_temperature"],
    ) == (
        SceneKind.STANDARD.value,
        [round(STANDARD_SCENES["relax"].brightness)],
        {
            "kelvin": color_temperature_mired_to_kelvin(STANDARD_SCENES["relax"].mireds),
            "brightness": round(STANDARD_SCENES["relax"].brightness),
        },
    )
    assert "xy_colors" not in scenes["relax"]
    assert (
        scenes["nightlight"]["xy_colors"],
        scenes["nightlight"]["brightness"],
        scenes["nightlight"]["color_temperature"],
    ) == (
        [[0.561, 0.4042]],
        [10],
        {
            "kelvin": color_temperature_mired_to_kelvin(STANDARD_SCENES["nightlight"].mireds),
            "brightness": 10,
        },
    )

    movie = scenes["captured:movie"]
    assert (movie["kind"], movie["name"], movie["lamps"]) == (
        SceneKind.SAVED.value,
        "Movie night",
        [{"brightness": 50, "xy": [0.68, 0.31]}, {"brightness": 100, "mireds": 400}],
    )
    assert scenes["captured:all_off"]["lamps"] == []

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
        candle["xy_colors"],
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
        [[0.49, 0.41]],
        [26],
    )
    assert "chips" not in candle
    assert "color_preset" not in candle

    custom = scenes["custom:a"]
    assert (custom["kind"], custom["source"], custom["speed"], custom["brightness"]) == (
        SceneKind.PALETTE.value,
        "custom",
        0.5,
        [80, 70, 60],
    )
    assert custom["xy_colors"] == [[0.68, 0.31], [0.17, 0.7], [0.15, 0.06]]
    assert (scenes["savanna_sunset"]["source"], scenes["savanna_sunset"]["categories"]) == (
        "builtin",
        ["Cosy", "Summer Glow"],
    )
    assert "category" not in scenes["savanna_sunset"]
    assert "categories" not in custom
    assert len(scenes["savanna_sunset"]["xy_colors"]) == len(
        entry.runtime_data.palettes["savanna_sunset"].colors
    )
    assert len(scenes["savanna_sunset"]["brightness"]) == len(scenes["savanna_sunset"]["xy_colors"])

    for scene in scenes.values():
        assert "icon" not in scene
        assert "rgb_colors" not in scene
        if scene["kind"] == SceneKind.SMART.value:
            assert "brightness" not in scene
            swatch = scene["slot_swatch"]
            assert all(isinstance(b, int) and 1 <= b <= 100 for b in swatch["brightness"])
        elif scene["kind"] == SceneKind.SAVED.value:
            assert "brightness" not in scene
            for entry_lamp in scene["lamps"]:
                assert "ieee" not in entry_lamp
                assert isinstance(entry_lamp["brightness"], int)
                assert 1 <= entry_lamp["brightness"] <= 100
        else:
            assert scene["brightness"]
            assert all(isinstance(b, int) and 1 <= b <= 100 for b in scene["brightness"])
            if "xy_colors" in scene:
                assert len(scene["xy_colors"]) == len(scene["brightness"])


async def test_subscribe_initial_and_live_updates(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
    group_device: dr.DeviceEntry,
) -> None:
    """Subscribe sends initial state, pushes layout/library/slot/lamp updates, and cleans up."""
    entry = make_entry(
        smart_scenes=["natural_light"],
        standard_scenes=["relax", "read", "bright"],
        palettes=["custom:a", "custom:b"],
    )

    with patch(
        f"{INTEGRATION}.smart_scenes.dt_util.utcnow",
        return_value=datetime(2026, 4, 15, 8, 30, tzinfo=UTC),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        manager = entry.runtime_data
        set_palettes(manager, [palette("custom:a"), palette("custom:b")])
        await hass.async_block_till_done()

        with subscribed(hass) as sub:
            sub.send_result.assert_called_once_with(1)
            (initial,) = ws_events(sub)
            assert (
                initial["config_revision"],
                initial["layouts"],
                initial["switches"],
                initial["room_automations"],
                initial["automation_order"],
                initial["lamp_scenes"],
                initial["lamp_effects"],
            ) == (0, {}, [], [], [], {}, {})
            assert "automations" not in initial
            slot = _smart_scene(initial, ZONE_ID)
            assert (slot["slot_key"], slot["slot_label"]) == ("energize", "Energize")
            assert slot["slot_swatch"] == {
                "brightness": [100],
                "color_temperature": {
                    "kelvin": color_temperature_mired_to_kelvin(STANDARD_SCENES["energize"].mireds),
                    "brightness": 100,
                },
            }

            call_ws(
                hass,
                dashboard.websocket_set_scenes,
                {"zone_id": ZONE_ID, "scenes": {"order": ["bright", "relax", "custom:a", "relax"]}},
            )
            assert (await ws_pushed(hass, sub))[-1]["layouts"][ZONE_ID] == {
                "order": ["bright", "relax", "custom:a"]
            }

            manager.palettes.pop("custom:b", None)
            manager.library_updated()
            assert len(await ws_pushed(hass, sub)) == 3
            assert ws_events(sub)[-1]["layouts"][ZONE_ID] == {
                "order": ["bright", "relax", "custom:a"]
            }

            # Coalesced smart slot + playback signals push once.
            record = manager._ensure_record(ZONE_ID)
            record.active_key, record.active_kind, record.smart_slot_scene = (
                "natural_light",
                SceneKind.SMART,
                "relax",
            )
            async_dispatcher_send(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID), "relax")
            async_dispatcher_send(hass, SIGNAL_PLAYBACK_UPDATED)
            assert len(await ws_pushed(hass, sub)) == 4
            slot = _smart_scene(ws_events(sub)[-1], ZONE_ID)
            assert (slot["slot_key"], slot["slot_label"]) == ("relax", "Relax")
            assert slot["slot_swatch"] == {
                "brightness": [round(STANDARD_SCENES["relax"].brightness)],
                "color_temperature": {
                    "kelvin": color_temperature_mired_to_kelvin(STANDARD_SCENES["relax"].mireds),
                    "brightness": round(STANDARD_SCENES["relax"].brightness),
                },
            }

            entry.runtime_data.dashboard_state.set_layout(ZONE_ID, None)
            assert (await ws_pushed(hass, sub))[-1]["layouts"] == {}

            await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, "light.lamp_01", "relax")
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

            for base, expected in (
                ("candle", {"light.lamp_01": "candle"}),
                ("fire", {"light.lamp_01": "fire"}),
                (None, {}),
            ):
                await manager.lamp_controller.async_set_lamp_effect(ZONE_ID, "light.lamp_01", base)
                assert (await ws_pushed(hass, sub))[-1]["lamp_effects"] == expected

        count_after_unsub = len(ws_events(sub))
        async_dispatcher_send(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID), None)
        entry.runtime_data.dashboard_state.set_layout(ZONE_ID, {"order": ["relax"]})
        assert len(ws_events(sub)) == count_after_unsub


async def test_subscribe_rebinds_slot_listeners_across_zone_changes(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
    group_device: dr.DeviceEntry,
) -> None:
    """Adding or removing a zone via options reload binds new slot listeners and drops old ones."""
    entry = make_entry(smart_scenes=["natural_light"], standard_scenes=["relax"])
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
        assert zone2_id in ws_events(sub)[-1]["zone_scenes"]

        record2 = entry.runtime_data._ensure_record(zone2_id)
        current_slot = _smart_scene(ws_events(sub)[-1], zone2_id)["slot_key"]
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
        assert zone2_id not in ws_events(sub)[-1]["zone_scenes"]

        record2 = entry.runtime_data._ensure_record(zone2_id)
        record2.active_key = "natural_light"
        record2.active_kind = SceneKind.SMART
        record2.smart_slot_scene = "nightlight"
        async_dispatcher_send(hass, SIGNAL_SMART_SCENE_SLOT.format(zone2_id), "nightlight")
        assert len(ws_events(sub)) == count_after_remove_reload


async def test_subscribe_pushes_on_inactive_smart_scene_boundary(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
    group_device: dr.DeviceEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Inactive smart scenes still push updated slot metadata across time boundaries."""
    entry = make_entry(smart_scenes=["natural_light"], standard_scenes=["nightlight", "energize"])
    freezer.move_to(datetime(2026, 4, 15, 6, 58, tzinfo=UTC))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    with subscribed(hass) as sub:
        assert len(ws_events(sub)) == 1
        assert _smart_scene(ws_events(sub)[0], ZONE_ID)["slot_key"] == "nightlight"

        # Crossing 06:59 UTC (07:00 - 60s lead-in) updates the inactive smart slot live.
        after = datetime(2026, 4, 15, 6, 59, 5, tzinfo=UTC)
        freezer.move_to(after)
        async_fire_time_changed(hass, after)
        await hass.async_block_till_done()

        assert len(ws_events(sub)) == 2
        slot = _smart_scene(ws_events(sub)[-1], ZONE_ID)
        assert (slot["slot_key"], slot["slot_label"]) == ("energize", "Energize")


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
    assert loaded.runtime_data.dashboard_state.added is True

    # The options offer to add the dashboard only when it was added and is missing.
    for exists, offered in ((True, False), (False, True)):
        with patch(
            f"{INTEGRATION}.config_flow.async_dashboard_path",
            return_value="/lights" if exists else None,
        ):
            flow = await hass.config_entries.options.async_init(loaded.entry_id)
        assert ("add_dashboard" in flow["menu_options"]) is offered
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "add_dashboard"}
    )
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "confirm_add_dashboard"}
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert loaded.runtime_data.dashboard_state.added is False
    assert _last_result(call_ws(hass, dashboard.websocket_config))["add_dashboard"] is True


async def test_ui_options_stream_updates_on_option_change_and_unload(
    hass: HomeAssistant, loaded: MockConfigEntry, direct_ws_clients: dict[str, Any]
) -> None:
    """ui_options streams recolour, redirect and dashboard_path live across updates and unload."""
    scenic_dash = Mock()
    scenic_dash.async_load = AsyncMock(return_value={"strategy": {"type": "custom:scenic-zha"}})
    other_dash = Mock()
    other_dash.async_load = AsyncMock(return_value={"views": []})
    lovelace = Mock(dashboards={None: other_dash, "other": other_dash, "lights": scenic_dash})

    client = direct_ws_clients["admin"]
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


async def test_ui_options_ignores_unloaded_config_entry(
    hass: HomeAssistant, loaded: MockConfigEntry, direct_ws_clients: dict[str, Any]
) -> None:
    """websocket_ui_options skips unloaded config entries whose runtime_data is unset."""
    unloaded = MockConfigEntry(domain=DOMAIN, unique_id="unloaded-extra")
    unloaded.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        loaded, options={**loaded.options, CONF_RECOLOUR_LIGHT_CARDS: True}
    )
    client = direct_ws_clients["admin"]
    await ws_ok(client, "ui_options")
    assert (await client.receive_json())["event"] == {
        CONF_RECOLOUR_LIGHT_CARDS: True,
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
    assert manager.dashboard_state.added is True
    assert manager.dashboard_state.layouts == {ZONE_ID: {"order": ["relax"]}}
    assert manager.dashboard_state.room_order == [ZONE_ID]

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
    manager.dashboard_state.claim(release=True)
    manager.dashboard_state.set_layout(ZONE_ID, None)
    manager.dashboard_state.set_room_order([])
    await manager.async_save()
    assert STORE_KEY_DASHBOARD not in hass_storage[DOMAIN]["data"]

    # Malformed store blobs safely fall back to defaults; hidden layout key is stripped.
    assert dashboard_store.parse_dashboard_store("bad", {ZONE_ID}) == (False, {}, [])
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

    images = dashboard_store.scan_scene_images(www, "scenic_zha/scenes")
    assert set(images) == {"relax", "read"}
    assert images["relax"].startswith("/local/scenic_zha/scenes/relax.webp?v=")
    assert images["read"].startswith("/local/scenic_zha/scenes/Read.PNG?v=")
    assert dashboard_store.scan_scene_images(www, "missing") == {}


async def test_scene_images_payloads_and_auto_refresh(
    hass: HomeAssistant, loaded: MockConfigEntry, tmp_path: Path
) -> None:
    """Scene images attach, normalize keys, clear cleanly, and refresh on overwrites/races."""
    www = tmp_path / "www"
    folder_a, folder_b = www / "folder_a", www / "folder_b"
    folder_a.mkdir(parents=True)
    folder_b.mkdir(parents=True)
    relax_a = folder_a / "relax.webp"
    relax_a.write_bytes(b"v1")
    (folder_a / "adrift.jpg").write_bytes(b"jpg")
    (folder_a / "candle_2.webp").write_bytes(b"candle")
    (folder_a / "custom_01arz123.webp").write_bytes(b"custom")
    (folder_b / "read.webp").write_bytes(b"b1")

    manager = loaded.runtime_data
    set_palettes(manager, [palette("custom:01ARZ123")])
    manager.zones[ZONE_ID].palettes = [*manager.zones[ZONE_ID].palettes, "custom:01ARZ123"]
    await manager.editor.async_save_custom_effect(
        ZONE_ID,
        EffectScene(key="candle:2", base="candle", name="Warm Candle", source=PaletteSource.CUSTOM),
        add_to_zone=True,
    )

    with (
        patch.object(hass.config, "path", return_value=str(www)),
        subscribed(hass) as conn,
    ):
        hass.config_entries.async_update_entry(
            loaded, options={**loaded.options, CONF_SCENE_IMAGES_PATH: "folder_a"}
        )
        await hass.async_block_till_done()
        events = await ws_pushed(hass, conn)
        first_url = {s["key"]: s for s in events[-1]["zone_scenes"][ZONE_ID]}["relax"]["image"]
        assert first_url.startswith("/local/folder_a/relax.webp?v=")

        cfg_scenes = {
            s["key"]: s
            for s in _last_result(call_ws(hass, dashboard.websocket_config))["zones"][0]["scenes"]
        }
        assert cfg_scenes["relax"]["image"] == first_url
        assert "image" not in cfg_scenes.get("read", {})
        assert cfg_scenes["candle:2"]["image"].startswith("/local/folder_a/candle_2.webp?v=")
        assert cfg_scenes["custom:01ARZ123"]["image"].startswith(
            "/local/folder_a/custom_01arz123.webp?v="
        )

        lib_scenes = {
            s["key"]: s for s in _last_result(call_ws(hass, dashboard.websocket_library))["scenes"]
        }
        assert lib_scenes["adrift"]["image"].startswith("/local/folder_a/adrift.jpg?v=")

        st = relax_a.stat()
        os.utime(relax_a, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
        manager.dashboard_state.schedule_scene_images_refresh(force=True)
        await hass.async_block_till_done()
        last_scenes = (await ws_pushed(hass, conn))[-1]["zone_scenes"][ZONE_ID]
        second_url = {s["key"]: s for s in last_scenes}["relax"]["image"]
        assert second_url != first_url
        assert second_url.startswith("/local/folder_a/relax.webp?v=")

        hass.config_entries.async_update_entry(
            loaded,
            options={k: v for k, v in loaded.options.items() if k != CONF_SCENE_IMAGES_PATH},
        )
        await manager.dashboard_state.async_refresh_scene_images(notify=True)
        await hass.async_block_till_done()
        cfg2 = _last_result(call_ws(hass, dashboard.websocket_config))
        assert "image" not in {s["key"]: s for s in cfg2["zones"][0]["scenes"]}["relax"]


async def test_effect_scene_image_base_fallback(
    hass: HomeAssistant, loaded: MockConfigEntry, tmp_path: Path
) -> None:
    """Effect presets and custom effects fall back to base effect image when exact key is absent."""
    www = tmp_path / "www"
    folder = www / "fx"
    folder.mkdir(parents=True)
    (folder / "candle.webp").write_bytes(b"candle-base")
    (folder / "candle_2.webp").write_bytes(b"candle-2")
    (folder / "fire.webp").write_bytes(b"fire-base")
    (folder / "custom_effect_exact1.webp").write_bytes(b"custom-exact")

    manager = loaded.runtime_data
    await manager.editor.async_save_custom_effect(
        ZONE_ID,
        EffectScene(
            key="custom_effect:FALLBACK1",
            base="fire",
            name="Purple Blaze",
            source=PaletteSource.CUSTOM,
        ),
        add_to_zone=True,
    )
    await manager.editor.async_save_custom_effect(
        ZONE_ID,
        EffectScene(
            key="custom_effect:EXACT1",
            base="fire",
            name="Custom Blaze",
            source=PaletteSource.CUSTOM,
        ),
        add_to_zone=True,
    )
    await manager.editor.async_save_custom_effect(
        ZONE_ID,
        EffectScene(
            key="custom_effect:NONE1",
            base="prism",
            name="Plain Prism",
            source=PaletteSource.CUSTOM,
        ),
        add_to_zone=True,
    )
    # Also offer built-in candle:2 and fire:2 in the zone
    zone = manager.zones[ZONE_ID]
    zone.effects = [*zone.effects, "candle:2", "fire:2"]

    with patch.object(hass.config, "path", return_value=str(www)):
        hass.config_entries.async_update_entry(
            loaded, options={**loaded.options, CONF_SCENE_IMAGES_PATH: "fx"}
        )
        await manager.dashboard_state.async_refresh_scene_images(notify=False)

        cfg_scenes = {
            s["key"]: s
            for s in _last_result(call_ws(hass, dashboard.websocket_config))["zones"][0]["scenes"]
        }
        lib_scenes = {
            s["key"]: s for s in _last_result(call_ws(hass, dashboard.websocket_library))["scenes"]
        }

        for source_name, scenes in (("config", cfg_scenes), ("library", lib_scenes)):
            assert scenes["candle:2"]["image"].startswith("/local/fx/candle_2.webp?v="), source_name
            assert scenes["fire:2"]["image"].startswith("/local/fx/fire.webp?v="), source_name
            assert scenes["custom_effect:FALLBACK1"]["image"].startswith(
                "/local/fx/fire.webp?v="
            ), source_name
            assert scenes["custom_effect:EXACT1"]["image"].startswith(
                "/local/fx/custom_effect_exact1.webp?v="
            ), source_name
            assert "image" not in scenes["custom_effect:NONE1"], source_name
        assert "image" not in lib_scenes["prism"]


async def test_scene_images_refresh_cooldown_and_bypasses(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """S4: duplicate scans are suppressed within 5 s unless forced or the path changes."""
    manager = loaded.runtime_data
    now = [100.0]
    scan = Mock(side_effect=lambda _root, rel: {rel: f"/local/{rel}/relax.webp?v=1"})
    hass.config_entries.async_update_entry(
        loaded, options={**loaded.options, CONF_SCENE_IMAGES_PATH: "folder_a"}
    )

    with (
        patch("custom_components.scenic_zha.dashboard_state.scan_scene_images", scan),
        patch(
            "custom_components.scenic_zha.dashboard_state.time.monotonic",
            side_effect=lambda: now[0],
        ),
    ):
        await manager.dashboard_state.async_refresh_scene_images()
        assert scan.call_count == 1

        now[0] = 102.0
        manager.dashboard_state.schedule_scene_images_refresh()
        await hass.async_block_till_done()
        assert scan.call_count == 1

        manager.dashboard_state.schedule_scene_images_refresh(force=True)
        await hass.async_block_till_done()
        assert scan.call_count == 2

        now[0] = 103.0
        hass.config_entries.async_update_entry(
            loaded, options={**loaded.options, CONF_SCENE_IMAGES_PATH: "folder_b"}
        )
        manager.dashboard_state.schedule_scene_images_refresh()
        await hass.async_block_till_done()
        assert scan.call_count == 3

        now[0] = 109.0
        manager.dashboard_state.schedule_scene_images_refresh()
        await hass.async_block_till_done()
        assert scan.call_count == 4


async def test_async_check_rooms_bumps_config_revision_on_member_changes(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
    group_device: dr.DeviceEntry,
    area_registry: ar.AreaRegistry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Member, area, and entity-id changes bump config_revision without reloading."""
    del zha
    living = area_registry.async_create("Living")
    kitchen = area_registry.async_create("Kitchen")
    zone_ent = entity_registry.async_get("light.zone_group")
    assert zone_ent is not None
    lamp_entries = register_zha_lamps(hass, device_registry, entity_registry, [lamp(1), lamp(2)])
    assert lamp_entries[0].device_id is not None
    zone_cfg = ZoneConfig(group_id=GROUP, entity_id=zone_ent.id)
    config_entry = make_entry(zones=[zone_cfg.to_dict()])
    current_lamps = [lamp(1), lamp(2)]
    current_plugs: list[str] = []
    unchanged_scan = ({ZONE_ID: zone_cfg}, frozenset({ZONE_ID}))

    with (
        patch(f"{INTEGRATION}.manager.async_zha_ready", return_value=True),
        patch(
            f"{INTEGRATION}.manager.async_zone_lamps",
            side_effect=lambda _hass, _zone, **_kw: list(current_lamps),
        ),
        patch(
            f"{INTEGRATION}.manager.async_zone_plugs",
            side_effect=lambda _hass, _zone: list(current_plugs),
        ),
        patch(f"{INTEGRATION}.manager.async_find_rooms", return_value=unchanged_scan),
        patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload,
    ):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        manager = config_entry.runtime_data

        with subscribed(hass) as sub:

            async def _check(expected_events: int, expected_rev: int) -> None:
                manager.async_check_rooms()
                assert len(await ws_pushed(hass, sub)) == expected_events
                assert manager.config_revision == expected_rev
                assert ws_events(sub)[-1]["config_revision"] == expected_rev

            assert ws_events(sub)[0]["config_revision"] == 0
            # No membership change -> no bump, no push, no reload.
            await _check(1, 0)
            # Adding a lamp or plug bumps config_revision without reloading.
            current_lamps.append(lamp(3))
            await _check(2, 1)
            current_plugs.append("switch.living_plug")
            await _check(3, 2)
            # Missing baseline records baseline only on first check.
            manager._membership_signature = None
            await _check(3, 2)
            current_plugs.clear()
            await _check(4, 3)
            # Zone device area, lamp device area, and zone entity_id rename bump config_revision.
            device_registry.async_update_device(group_device.id, area_id=living.id)
            await _check(5, 4)
            device_registry.async_update_device(lamp_entries[0].device_id, area_id=kitchen.id)
            await _check(6, 5)
            entity_registry.async_update_entity(
                zone_ent.entity_id, new_entity_id="light.zone_group_renamed"
            )
            await _check(7, 6)

        schedule_reload.assert_not_called()


async def test_umbrella_zone_switches_on_inner_single_lamp_plugs(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
    group_device: dr.DeviceEntry,
) -> None:
    """Activating an umbrella zone switches on off plugs from inner 1-light-group zones."""
    del zha, group_device
    umbrella = {
        "group_id": GROUP,
        "entity_id": "light.zone_group",
        "clusters": [],
        "palettes": [],
    }
    broken_inner = {
        "group_id": None,
        "entity_id": "light.lamp_02",
        "ieee": lamp(2).ieee,
        "clusters": [],
        "palettes": [],
    }
    inner_zone = {
        "group_id": None,
        "entity_id": "light.lamp_01",
        "ieee": lamp(1).ieee,
        "clusters": [],
        "palettes": [],
    }
    outer_single = {
        "group_id": None,
        "entity_id": "light.lamp_05",
        "ieee": lamp(5).ieee,
        "clusters": [],
        "palettes": [],
    }
    config_entry = make_entry(zones=[umbrella, broken_inner, inner_zone, outer_single])
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    manager = config_entry.runtime_data

    hass.states.async_set("switch.umbrella_plug", "off")
    hass.states.async_set("switch.inner_plug", "off")
    hass.states.async_set("switch.inner_plug_on", "on")
    hass.states.async_set("switch.outer_plug", "off")
    turn_on_calls = async_mock_service(hass, "switch", "turn_on")

    def _plugs(_hass: HomeAssistant, zone: ZoneConfig) -> list[str]:
        if zone.group_id == GROUP:
            return ["switch.umbrella_plug"]
        if zone.ieee == lamp(1).ieee:
            return ["switch.umbrella_plug", "switch.inner_plug", "switch.inner_plug_on"]
        if zone.ieee == lamp(2).ieee:
            raise HomeAssistantError("broken inner zone")
        return ["switch.outer_plug"]

    with patch(f"{INTEGRATION}.manager.async_zone_plugs", side_effect=_plugs):
        await manager.async_activate(ZONE_ID, "relax")
        await hass.async_block_till_done()

    assert [call.data["entity_id"] for call in turn_on_calls] == [
        ["switch.umbrella_plug", "switch.inner_plug"]
    ]


async def test_unresponsive_lamps_report_ping_and_recovery(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
) -> None:
    """Unresponsive lamps push over subscribe, ignore assumed state, and recover on real traffic."""
    manager = loaded.runtime_data
    hass.states.async_set("light.lamp_01", "off")
    last_seen: dict[str, float | None] = {lamp(1).ieee: 100.0}
    announce_cb: list[Callable[[str], None]] = []

    def _listen_announces(
        _hass: HomeAssistant,
        ieees: Any,
        on_announce: Callable[[str], None],
    ) -> Callable[[], None]:
        assert lamp(1).ieee in ieees
        announce_cb.append(on_announce)
        return lambda: None

    with (
        patch(
            f"{INTEGRATION}.health.device_last_seen",
            side_effect=lambda _hass, ieee: last_seen.get(ieee),
        ),
        patch(
            f"{INTEGRATION}.health.async_listen_device_announces",
            side_effect=_listen_announces,
        ),
        subscribed(hass) as sub,
    ):
        assert ws_events(sub)[-1]["unresponsive_lamps"] == []

        # Report delivery failure -> pushes unresponsive_lamps.
        call_ws(
            hass,
            dashboard.websocket_report_lamp_unresponsive,
            {"entity_id": "light.lamp_01"},
        )
        assert (await ws_pushed(hass, sub))[-1]["unresponsive_lamps"] == ["light.lamp_01"]

        # Synthetic ZHA group assumed-state update does not advance last_seen -> stays unresponsive.
        hass.states.async_set("light.lamp_01", "on", {"brightness": 200})
        assert (await ws_pushed(hass, sub))[-1]["unresponsive_lamps"] == ["light.lamp_01"]

        # Real Zigbee report advances last_seen -> clears unresponsive and pushes [].
        last_seen[lamp(1).ieee] = 105.0
        hass.states.async_set("light.lamp_01", "off")
        assert (await ws_pushed(hass, sub))[-1]["unresponsive_lamps"] == []

        # ZDO device_announce immediately clears unresponsive.
        manager.report_lamp_unresponsive("light.lamp_01")
        assert (await ws_pushed(hass, sub))[-1]["unresponsive_lamps"] == ["light.lamp_01"]
        assert announce_cb
        announce_cb[-1](lamp(1).ieee)
        assert (await ws_pushed(hass, sub))[-1]["unresponsive_lamps"] == []

        # Transitioning to HA unavailable clears the unresponsive override, and reporting while
        # unavailable or unknown is ignored.
        manager.report_lamp_unresponsive("light.lamp_01")
        assert (await ws_pushed(hass, sub))[-1]["unresponsive_lamps"] == ["light.lamp_01"]
        hass.states.async_set("light.lamp_01", "unavailable")
        assert (await ws_pushed(hass, sub))[-1]["unresponsive_lamps"] == []
        manager.report_lamp_unresponsive("light.lamp_01")
        assert manager.unresponsive_lamp_entity_ids() == []
        hass.states.async_set("light.lamp_01", "unknown")
        manager.report_lamp_unresponsive("light.lamp_01")
        assert manager.unresponsive_lamp_entity_ids() == []

        # Ping returning TransportError marks unresponsive and replies reachable: False.
        hass.states.async_set("light.lamp_01", "on")
        with patch.object(
            transport, "async_ping", side_effect=TransportError("MAC_NO_ACK")
        ) as fail_ping:
            ping_fail = call_ws(hass, dashboard.websocket_ping_lamp, {"entity_id": "light.lamp_01"})
            await hass.async_block_till_done()
            assert fail_ping.call_count == 1
        assert _last_result(ping_fail) == {"reachable": False}
        assert (await ws_pushed(hass, sub))[-1]["unresponsive_lamps"] == ["light.lamp_01"]

        # Successful ping clears unresponsive and replies reachable: True.
        ping_ok = call_ws(hass, dashboard.websocket_ping_lamp, {"entity_id": "light.lamp_01"})
        await hass.async_block_till_done()
        assert _last_result(ping_ok) == {"reachable": True}
        assert transport.pings == [lamp(1).ieee]
        assert (await ws_pushed(hass, sub))[-1]["unresponsive_lamps"] == []


async def test_group_scene_activation_skips_unresponsive_and_marks_failed_fallback(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
) -> None:
    """Group scenes skip known-unresponsive lamps and mark lamps whose fallback turn_on fails."""
    manager = loaded.runtime_data
    for n in range(1, 5):
        hass.states.async_set(f"light.lamp_0{n}", "on")

    # Baseline palette colours for lamp 4 before lamp 2 becomes unresponsive.
    turn_on_calls = async_mock_service(hass, "light", "turn_on")
    await manager.async_activate(ZONE_ID, "custom:a")
    await hass.async_block_till_done()
    baseline_lamp4_xy = next(
        call.data.get("xy_color")
        for call in turn_on_calls
        if call.data.get("entity_id") == "light.lamp_04"
    )

    # Mark lamp 2 unresponsive before activating a group scene.
    manager.record_dispatch_health((lamp(2).ieee,))
    transport.clear()
    await manager.async_activate(ZONE_ID, "relax")
    await hass.async_block_till_done()

    # Lamp 2 was excluded from activation targets and groupcast was disabled.
    assert (
        transport.group_commands,
        transport.groupcasts,
        transport.signify_group_commands,
    ) == ([], [], [])
    assert lamp(2).ieee not in {ieee for ieee, _, _, _ in transport.commands}
    assert lamp(2).ieee not in {ieee for ieee, _, _ in transport.requests}
    assert lamp(1).ieee in {ieee for ieee, _, _, _ in transport.commands}
    assumed_ieees = set(transport.assumed)
    assert lamp(2).ieee not in assumed_ieees
    assert lamp(1).ieee in assumed_ieees
    assert "light.lamp_02" in manager.unresponsive_lamp_entity_ids()

    # Palette colour for online lamp 4 stays unchanged when lamp 2 is skipped via unicast.
    turn_on_calls.clear()
    transport.clear()
    await manager.async_activate(ZONE_ID, "custom:a")
    await hass.async_block_till_done()
    assert (transport.groupcasts, transport.group_commands) == ([], [])
    assert lamp(2).ieee not in {ieee for ieee, _ in transport.unicasts}
    assert lamp(2).ieee not in {ieee for ieee, _, _ in transport.requests}
    assert lamp(1).ieee in {ieee for ieee, _ in transport.unicasts}
    partial_lamp4_xy = next(
        call.data.get("xy_color")
        for call in turn_on_calls
        if call.data.get("entity_id") == "light.lamp_04"
    )
    assert partial_lamp4_xy == baseline_lamp4_xy

    # Native Hue effect skips lamp 2 via unicast and never records it as running an effect.
    transport.clear()
    await manager.async_activate(ZONE_ID, "candle")
    await hass.async_block_till_done()
    assert transport.signify_group_commands == []
    assert lamp(2).ieee not in {ieee for ieee, _, _, _ in transport.signify_commands}
    assert lamp(2).ieee not in manager._active_effect_lamps
    assert lamp(1).ieee in {ieee for ieee, _, _, _ in transport.signify_commands}
    assert lamp(1).ieee in manager._active_effect_lamps

    # When fallback light.turn_on fails for a lamp (e.g. lamp 3), it is marked unresponsive.
    async def _fail_lamp3(call: Any) -> None:
        if call.data.get("entity_id") == "light.lamp_03":
            raise HomeAssistantError("Failed to deliver message: MAC_NO_ACK")

    hass.services.async_register("light", "turn_on", _fail_lamp3)
    await manager.async_activate(ZONE_ID, "custom:a")
    await hass.async_block_till_done()
    assert "light.lamp_03" in manager.unresponsive_lamp_entity_ids()

    # When ALL lamps in a group are marked unresponsive, dispatch still attempts recovery.
    manager.record_dispatch_health(lamp(n).ieee for n in range(1, 5))
    transport.clear()
    await manager.async_activate(ZONE_ID, "relax")
    await hass.async_block_till_done()
    assert set(transport.assumed) != set()


async def test_activate_lamps_partial_failure_preserves_unresponsive_mark(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
) -> None:
    """Partial async_activate_lamps failure keeps failed sibling marked and clears succeeded."""
    manager = loaded.runtime_data
    for n in range(1, 5):
        hass.states.async_set(f"light.lamp_0{n}", "on")
    manager.record_dispatch_health((lamp(2).ieee,))

    async def _fail_lamp1_turn_on(call: Any) -> None:
        if call.data.get("entity_id") == "light.lamp_01":
            raise HomeAssistantError("MAC_NO_ACK")

    hass.services.async_register("light", "turn_on", _fail_lamp1_turn_on)

    orig_async_command = transport.async_command

    async def _fail_lamp1(
        target: Any, cluster_id: int, command_id: int, payload: bytes, **kwargs: Any
    ) -> None:
        if target.ieee == lamp(1).ieee:
            raise TransportError("no ack")
        await orig_async_command(target, cluster_id, command_id, payload, **kwargs)

    with patch.object(transport, "async_command", side_effect=_fail_lamp1):
        await manager.lamp_controller.async_activate_lamps(
            ZONE_ID, ["light.lamp_01", "light.lamp_02"], "relax"
        )
        await hass.async_block_till_done()

    assert "light.lamp_01" in manager.unresponsive_lamp_entity_ids()
    assert "light.lamp_02" not in manager.unresponsive_lamp_entity_ids()


async def test_dashboard_state_notifies_on_area_floor_and_light_name_updates(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """Area, floor, and light device name_by_user updates push dashboard updates."""
    area_reg = ar.async_get(hass)
    floor_reg = fr.async_get(hass)
    device_reg = dr.async_get(hass)
    entity_reg = er.async_get(hass)
    lamp_entries = register_zha_lamps(hass, device_reg, entity_reg, [lamp(1)])
    assert lamp_entries[0].device_id is not None
    device_id = lamp_entries[0].device_id

    area = area_reg.async_create("Test Area")
    floor = floor_reg.async_create("Test Floor")
    await hass.async_block_till_done()
    manager = loaded.runtime_data
    with patch.object(manager._dashboard, "notify") as spy_notify:
        area_reg.async_update(area.id, name="Area 2")
        floor_reg.async_update(floor.floor_id, name="Floor 2")
        device_reg.async_update_device(device_id, name_by_user="Sofa Lamp")
        await hass.async_block_till_done()
    assert spy_notify.call_count >= 3


async def test_concurrent_preview_failure_does_not_end_newer_preview(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """If preview call 1 fails while call 2 succeeds on the same connection, call 2 stays live."""
    manager = loaded.runtime_data
    conn = Mock(subscriptions={})
    release_first = asyncio.Event()

    async def _fail_first() -> None:
        await release_first.wait()
        raise HomeAssistantError("first failed")

    async def _succeed_second() -> None:
        manager._previews.snapshots[ZONE_ID] = Mock(owner=conn)

    t1 = hass.async_create_task(
        dashboard_editor._async_run_preview(
            conn, {"id": 1, "zone_id": ZONE_ID}, manager, _fail_first()
        )
    )
    await asyncio.sleep(0)
    await dashboard_editor._async_run_preview(
        conn, {"id": 2, "zone_id": ZONE_ID}, manager, _succeed_second()
    )
    release_first.set()
    await t1

    assert manager.previews.has_preview(ZONE_ID, owner=conn)
    assert (DOMAIN, "preview", ZONE_ID) in conn.subscriptions
    conn.send_result.assert_called_once_with(2)
    conn.send_error.assert_called_once()
    await manager.previews.async_end_preview(ZONE_ID, restore=False, owner=conn)


def test_service_activate_rejects_non_finite_floats_and_bools() -> None:
    """services._ACTIVATE_OVERRIDE_SCHEMA rejects bool, NaN, and Inf numeric overrides."""
    schema = probatio.Schema(_ACTIVATE_OVERRIDE_SCHEMA)
    for field in ("speed", "brightness_scale", "transition"):
        for bad in (True, False, float("nan"), float("inf"), float("-inf")):
            with pytest.raises(probatio.Invalid):
                schema({field: bad})
    assert schema({"speed": 0.5, "brightness_scale": 0.5, "transition": 1.5}) == {
        "speed": 0.5,
        "brightness_scale": 0.5,
        "transition": 1.5,
    }


async def test_async_dashboard_path_handles_malformed_lovelace_data(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Malformed LOVELACE_DATA returns None, logs once per reason, and sets degraded flag."""
    dashboard.reset_lovelace_compat()
    try:
        # Missing `dashboards` mapping.
        with (
            caplog.at_level("WARNING"),
            patch.dict(hass.data, {LOVELACE_DATA: Mock(dashboards="not-a-mapping")}),
        ):
            assert await dashboard.async_dashboard_path(hass) is None
            assert await dashboard.async_dashboard_path(hass) is None
        assert dashboard.lovelace_compat_degraded() is True
        assert sum(1 for r in caplog.records if "missing dashboards mapping" in r.message) == 1

        # Non-callable `async_load` and non-mapping config / strategy are skipped cleanly.
        dashboard.reset_lovelace_compat()
        caplog.clear()
        no_loader = Mock(async_load="not-callable")
        bad_config = Mock(async_load=AsyncMock(return_value="bad-config"))
        bad_strategy = Mock(async_load=AsyncMock(return_value={"strategy": "bad-strategy"}))
        good_dash = Mock(
            async_load=AsyncMock(return_value={"strategy": {"type": "custom:scenic-zha"}})
        )
        lovelace = Mock(
            dashboards={
                "broken": no_loader,
                "bad_cfg": bad_config,
                "bad_strat": bad_strategy,
                "lights": good_dash,
            }
        )
        with caplog.at_level("WARNING"), patch.dict(hass.data, {LOVELACE_DATA: lovelace}):
            assert await dashboard.async_dashboard_path(hass) == "/lights"
        assert dashboard.lovelace_compat_degraded() is True
        assert sum(1 for r in caplog.records if "missing async_load" in r.message) == 1
    finally:
        dashboard.reset_lovelace_compat()
