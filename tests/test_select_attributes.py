"""Tests for metadata attributes exposed by ZoneSceneSelect."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.scenic_zha.builtin import HUE_EFFECTS, STANDARD_SCENES
from custom_components.scenic_zha.const import (
    ATTR_BRIGHTNESS_SCALE,
    ATTR_COLOR_PRESET,
    ATTR_DYNAMIC,
    ATTR_SCENE,
    ATTR_SCENE_KEY,
    ATTR_SPEED,
    CONF_ZONES,
    DOMAIN,
    SERVICE_ACTIVATE,
    SERVICE_ACTIVATE_SCENE,
)
from custom_components.scenic_zha.models import CapturedScene, Lamp, LampKind, LampState
from custom_components.scenic_zha.protocol import (
    CLUSTER_HUE_EFFECTS,
    CLUSTER_SCENES,
    CMD_HUE_EFFECT,
    CMD_RECALL_SCENE,
    EFFECT_CANDLE,
    hue_effect_payload,
    hue_recall_payload,
    level_from_percent,
    recall_scene_payload,
)
from custom_components.scenic_zha.select import (
    ATTR_ACTIVE_SCENE,
    ATTR_LIGHT_ENTITY_ID,
    ATTR_PREVIOUS_OPTION,
    ATTR_SCENE_ENTITIES,
    ATTR_SCENE_ENTITIES_BY_NAME,
    ZoneSceneSelect,
)

from .common import (
    GROUP_TWO,
    INTEGRATION,
    SELECT,
    ZONE_TWO_ID,
    FakeTransport,
    palette,
    setup_two_zones,
)
from .conftest import GROUP, ZONE_ID

GROUP_LIGHT = "light.zone_group"


async def test_select_exposes_light_scene_key_and_scene_entities(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """Select exposes light_entity_id, scene_entities, and language-independent scene_key."""

    assert ATTR_SCENE_ENTITIES in ZoneSceneSelect._unrecorded_attributes
    assert ATTR_SCENE_ENTITIES_BY_NAME in ZoneSceneSelect._unrecorded_attributes

    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_LIGHT_ENTITY_ID] == GROUP_LIGHT
    assert ATTR_SCENE_KEY not in state.attributes
    assert ATTR_ACTIVE_SCENE not in state.attributes

    scene_entities = state.attributes[ATTR_SCENE_ENTITIES]
    for key in STANDARD_SCENES:
        assert scene_entities[key] == f"scene.zone_group_{key}"
    assert scene_entities["custom:a"] == "scene.zone_group_custom_a"
    assert scene_entities["custom:b"] == "scene.zone_group_custom_b"
    by_name = state.attributes[ATTR_SCENE_ENTITIES_BY_NAME]
    assert by_name["Relax"] == "scene.zone_group_relax"
    assert by_name["custom:a"] == "scene.zone_group_custom_a"
    assert by_name["custom:b"] == "scene.zone_group_custom_b"

    # Activating a scene populates scene_key; switching updates it and previous_option.
    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: "scene.zone_group_relax"}, blocking=True
    )
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == "Relax"
    assert state.attributes[ATTR_SCENE_KEY] == "relax"
    assert state.attributes[ATTR_ACTIVE_SCENE] == "Relax"

    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: "scene.zone_group_custom_a"}, blocking=True
    )
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == "custom:a"
    assert state.attributes[ATTR_SCENE_KEY] == "custom:a"
    assert state.attributes[ATTR_ACTIVE_SCENE] == "custom:a"
    assert state.attributes[ATTR_PREVIOUS_OPTION] == "Relax"

    # Clearing the zone omits scene_key and active_scene while retaining other metadata.
    loaded.runtime_data.async_clear_zone(ZONE_ID)
    await hass.async_block_till_done()
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert ATTR_SCENE_KEY not in state.attributes
    assert ATTR_ACTIVE_SCENE not in state.attributes
    assert state.attributes[ATTR_PREVIOUS_OPTION] == "custom:a"
    assert state.attributes[ATTR_LIGHT_ENTITY_ID] == GROUP_LIGHT
    assert "relax" in state.attributes[ATTR_SCENE_ENTITIES]


async def test_scene_key_stays_canonical_under_non_english_locale(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """scene_key exposes the canonical key even when the select option is translated."""
    hass.config.language = "nl"
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: "scene.zone_group_relax"}, blocking=True
    )
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == "Ontspannen"
    assert state.attributes[ATTR_SCENE_KEY] == "relax"
    assert state.attributes[ATTR_ACTIVE_SCENE] == "Ontspannen"

    # Enabling `natural_light` and `nightlight` exposes Dutch labels and English fallback aliases.
    await loaded.runtime_data.async_set_zone_scenes(
        ZONE_ID, ["natural_light", "nightlight", "relax"]
    )
    await hass.async_block_till_done()
    state = hass.states.get(SELECT)
    assert state is not None
    scene_entities = state.attributes[ATTR_SCENE_ENTITIES]
    expected_nl_scene = scene_entities["natural_light"]
    expected_nightlight_scene = scene_entities["nightlight"]
    by_name = state.attributes[ATTR_SCENE_ENTITIES_BY_NAME]
    assert by_name["Natuurlijk licht"] == expected_nl_scene
    assert by_name["Natural light"] == expected_nl_scene
    assert by_name["Nachtlampje"] == expected_nightlight_scene
    assert by_name["Nightlight"] == expected_nightlight_scene


async def test_scene_registry_rename_and_new_scene_sync(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Renaming, adding, or removing scene entities keeps scene_entities in sync."""
    # Renaming an existing scene entity updates scene_entities immediately.
    entity_registry.async_update_entity(
        "scene.zone_group_relax", new_entity_id="scene.living_room_cozy"
    )
    await hass.async_block_till_done()

    state = hass.states.get(SELECT)
    assert state is not None
    assert state.attributes[ATTR_SCENE_ENTITIES]["relax"] == "scene.living_room_cozy"
    assert state.attributes[ATTR_SCENE_ENTITIES_BY_NAME]["Relax"] == "scene.living_room_cozy"

    # Adding a newly offered palette adds its scene entity to scene_entities.
    manager = loaded.runtime_data
    manager.async_update_palettes([palette("custom:a"), palette("custom:b"), palette("custom:c")])
    zone = {**loaded.options[CONF_ZONES][0], "palettes": ["custom:a", "custom:b", "custom:c"]}
    hass.config_entries.async_update_entry(loaded, options={CONF_ZONES: [zone]})
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(SELECT)
    assert state is not None
    assert state.attributes[ATTR_SCENE_ENTITIES]["custom:c"] == "scene.zone_group_custom_c"

    # Removing a scene from the registry drops it from scene_entities.
    entity_registry.async_remove("scene.zone_group_custom_c")
    await hass.async_block_till_done()

    state = hass.states.get(SELECT)
    assert state is not None
    assert "custom:c" not in state.attributes[ATTR_SCENE_ENTITIES]


async def test_light_entity_rename_and_removal_updates_attribute(
    hass: HomeAssistant,
    zha: None,
    group_device: object,
    entity_registry: er.EntityRegistry,
) -> None:
    """Renaming or removing the zone's light entity updates light_entity_id."""
    light_entry = entity_registry.async_get(GROUP_LIGHT)
    assert light_entry is not None

    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": GROUP,
                    # Reference the light by its registry UUID, as the config flow stores it.
                    "entity_id": light_entry.id,
                    "clusters": [],
                    "palettes": [],
                }
            ]
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(SELECT)
    assert state is not None
    assert state.attributes[ATTR_LIGHT_ENTITY_ID] == GROUP_LIGHT

    entity_registry.async_update_entity(GROUP_LIGHT, new_entity_id="light.lounge_group")
    await hass.async_block_till_done()

    state = hass.states.get(SELECT)
    assert state is not None
    assert state.attributes[ATTR_LIGHT_ENTITY_ID] == "light.lounge_group"

    entity_registry.async_remove("light.lounge_group")
    await hass.async_block_till_done()

    state = hass.states.get(SELECT)
    assert state is not None
    assert ATTR_LIGHT_ENTITY_ID not in state.attributes

    # Disabling a scene removes it from scene_entities; re-enabling restores it.
    entity_registry.async_update_entity(
        "scene.zone_group_read", disabled_by=er.RegistryEntryDisabler.USER
    )
    await hass.async_block_till_done()
    state = hass.states.get(SELECT)
    assert state is not None
    assert "read" not in state.attributes[ATTR_SCENE_ENTITIES]
    assert "Read" not in state.attributes[ATTR_SCENE_ENTITIES_BY_NAME]

    entity_registry.async_update_entity("scene.zone_group_read", disabled_by=None)
    await hass.async_block_till_done()
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.attributes[ATTR_SCENE_ENTITIES]["read"] == "scene.zone_group_read"
    assert state.attributes[ATTR_SCENE_ENTITIES_BY_NAME]["Read"] == "scene.zone_group_read"


async def test_unrelated_registry_updates_do_not_write_select_state(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Registry events for unrelated domains or other zones' scenes do not write state."""
    with patch.object(ZoneSceneSelect, "async_write_ha_state") as mock_write:
        entity_registry.async_get_or_create("sensor", "test", "unrelated_temp")
        await hass.async_block_till_done()
        entity_registry.async_update_entity(
            "sensor.test_unrelated_temp", new_entity_id="sensor.unrelated_renamed"
        )
        await hass.async_block_till_done()
        entity_registry.async_remove("sensor.unrelated_renamed")
        await hass.async_block_till_done()

        # Other-integration scenes and other-zone scenic_zha scenes are ignored too.
        other_plat = entity_registry.async_get_or_create(
            "scene", "hue", "other_bridge_scene", suggested_object_id="other_bridge_scene"
        )
        await hass.async_block_till_done()
        entity_registry.async_update_entity(
            other_plat.entity_id, new_entity_id="scene.other_bridge_renamed"
        )
        await hass.async_block_till_done()
        entity_registry.async_remove("scene.other_bridge_renamed")
        await hass.async_block_till_done()

        other_zone = entity_registry.async_get_or_create(
            "scene", DOMAIN, "other_zone_uid_relax", suggested_object_id="other_zone_relax"
        )
        await hass.async_block_till_done()
        entity_registry.async_update_entity(
            other_zone.entity_id, new_entity_id="scene.other_zone_relax_renamed"
        )
        await hass.async_block_till_done()
        entity_registry.async_remove("scene.other_zone_relax_renamed")
        await hass.async_block_till_done()

    mock_write.assert_not_called()


async def test_activate_scene_service_plays_unoffered_and_offered_scenes(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    """activate_scene plays any library scene on a room even when not offered in its options."""

    # Unoffered built-in palette by display name with dynamic=False and brightness/transition.
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {
            ATTR_ENTITY_ID: SELECT,
            ATTR_SCENE: "Blossom",
            "brightness": 120,
            "transition": 2,
            ATTR_DYNAMIC: False,
        },
        blocking=True,
    )
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_SCENE_KEY] == "blossom"
    assert state.attributes[ATTR_ACTIVE_SCENE] == "Blossom"
    assert transport.groupcasts == [
        (GROUP, hue_recall_payload(0, 0x80, brightness=120, transition=20))
    ]

    # Unoffered Hue effect by canonical key with speed and colour preset overrides.
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {
            ATTR_ENTITY_ID: SELECT,
            ATTR_SCENE: "candle",
            ATTR_SPEED: 0.4,
            ATTR_COLOR_PRESET: 2,
        },
        blocking=True,
    )
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_SCENE_KEY] == "candle"
    assert state.attributes[ATTR_ACTIVE_SCENE] == "Candle"

    # Case-insensitive and whitespace-trimmed library name lookup.
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {ATTR_ENTITY_ID: SELECT, ATTR_SCENE: "  savanna sunset  "},
        blocking=True,
    )
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_SCENE_KEY] == "savanna_sunset"
    assert state.attributes[ATTR_ACTIVE_SCENE] == "Savanna sunset"

    # Offered scene updates both select state and active_scene.
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {ATTR_ENTITY_ID: SELECT, ATTR_SCENE: "custom:a"},
        blocking=True,
    )
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == "custom:a"
    assert state.attributes[ATTR_SCENE_KEY] == "custom:a"
    assert state.attributes[ATTR_ACTIVE_SCENE] == "custom:a"

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_ACTIVATE_SCENE,
            {ATTR_ENTITY_ID: SELECT, ATTR_SCENE: "Missing Scene"},
            blocking=True,
        )


async def test_activate_scene_service_locale_aliases_and_saved_scene_scoping(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """activate_scene resolves translated names, English aliases, and zone-scoped saved scenes."""
    hass.config.language = "nl"
    entry, z1, z2 = await setup_two_zones(hass, device_registry, entity_registry, FakeTransport())
    manager = entry.runtime_data
    manager.async_save_captured_scene(
        ZONE_TWO_ID,
        CapturedScene(
            key="captured:01Z2",
            name="Zone Two Look",
            scene_id=32,
            lamps={z2[0].ieee: LampState(on=True, level=200, mireds=370)},
        ),
        is_new=True,
    )
    await hass.async_block_till_done()

    zone_one_select = entity_registry.async_get_entity_id("select", DOMAIN, f"{GROUP:04x}")
    zone_two_select = entity_registry.async_get_entity_id("select", DOMAIN, f"{GROUP_TWO:04x}")
    assert zone_one_select is not None
    assert zone_two_select is not None

    with (
        patch(
            f"{INTEGRATION}.manager.async_zone_lamps",
            side_effect=lambda _hass, zone, **_kwargs: z1 if zone.group_id == GROUP else z2,
        ),
    ):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_ACTIVATE_SCENE,
            {ATTR_ENTITY_ID: zone_one_select, ATTR_SCENE: "Ontspannen"},
            blocking=True,
        )
        state = hass.states.get(zone_one_select)
        assert state is not None
        assert state.attributes[ATTR_SCENE_KEY] == "relax"
        assert state.attributes[ATTR_ACTIVE_SCENE] == "Ontspannen"

        await hass.services.async_call(
            DOMAIN,
            SERVICE_ACTIVATE_SCENE,
            {ATTR_ENTITY_ID: zone_one_select, ATTR_SCENE: "Natural light"},
            blocking=True,
        )
        state = hass.states.get(zone_one_select)
        assert state is not None
        assert state.attributes[ATTR_SCENE_KEY] == "natural_light"
        assert state.attributes[ATTR_ACTIVE_SCENE] == "Natuurlijk licht"

        # A saved scene belongs to its own zone and is rejected on another room.
        await hass.services.async_call(
            DOMAIN,
            SERVICE_ACTIVATE_SCENE,
            {ATTR_ENTITY_ID: zone_two_select, ATTR_SCENE: "Zone Two Look"},
            blocking=True,
        )
        assert hass.states.get(zone_two_select).attributes[ATTR_SCENE_KEY] == "captured:01Z2"

        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_ACTIVATE_SCENE,
                {ATTR_ENTITY_ID: zone_one_select, ATTR_SCENE: "Zone Two Look"},
                blocking=True,
            )


async def test_brightness_scale_across_scene_types_and_precedence(
    hass: HomeAssistant, loaded: MockConfigEntry, lamps: list[Lamp], transport: FakeTransport
) -> None:
    """brightness_scale scales each scene kind without overwriting caches or pinning brightness."""
    manager = loaded.runtime_data
    relax_level = level_from_percent(STANDARD_SCENES["relax"].brightness)
    assert relax_level == 143

    # Standard scene via activate_scene: half of Relax (72), record.brightness stays None.
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {ATTR_ENTITY_ID: SELECT, ATTR_SCENE: "Relax", ATTR_BRIGHTNESS_SCALE: 0.5, "transition": 5},
        blocking=True,
    )
    assert manager.zone_record(ZONE_ID).brightness is None
    assert (
        GROUP,
        hue_recall_payload(GROUP, STANDARD_SCENES["relax"].scene_id, brightness=72, transition=50),
    ) in transport.groupcasts

    # Standard scene via activate service: explicit brightness overrides brightness_scale.
    transport.groupcasts.clear()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE,
        {
            ATTR_ENTITY_ID: "scene.zone_group_relax",
            "brightness": 200,
            ATTR_BRIGHTNESS_SCALE: 0.2,
            "transition": 2,
        },
        blocking=True,
    )
    assert transport.groupcasts == [
        (
            GROUP,
            hue_recall_payload(
                GROUP, STANDARD_SCENES["relax"].scene_id, brightness=200, transition=20
            ),
        )
    ]
    assert manager.zone_record(ZONE_ID).brightness == 200

    # brightness_scale=1.0 takes the unscaled recall path.
    transport.groupcasts.clear()
    transport.group_commands.clear()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {ATTR_ENTITY_ID: SELECT, ATTR_SCENE: "Relax", ATTR_BRIGHTNESS_SCALE: 1.0},
        blocking=True,
    )
    assert transport.groupcasts == []
    assert transport.group_commands == [
        (
            GROUP,
            CLUSTER_SCENES,
            CMD_RECALL_SCENE,
            recall_scene_payload(GROUP, STANDARD_SCENES["relax"].scene_id),
        )
    ]

    # Smart scene: scales active slot without pinning record.brightness.
    transport.groupcasts.clear()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {
            ATTR_ENTITY_ID: SELECT,
            ATTR_SCENE: "Natural light",
            ATTR_BRIGHTNESS_SCALE: 0.5,
            "transition": 5,
        },
        blocking=True,
    )
    assert manager.zone_record(ZONE_ID).brightness is None
    slot_key = manager.zone_record(ZONE_ID).smart_slot_scene
    assert slot_key is not None
    expected_slot = round(level_from_percent(STANDARD_SCENES[slot_key].brightness) * 0.5)
    assert (
        GROUP,
        hue_recall_payload(
            GROUP, STANDARD_SCENES[slot_key].scene_id, brightness=expected_slot, transition=50
        ),
    ) in transport.groupcasts

    # Palette (dynamic + static lamps): scales dynamic recall and static light.turn_on.
    light_calls = async_mock_service(hass, "light", SERVICE_TURN_ON)
    transport.groupcasts.clear()
    blossom = manager.palettes["blossom"]
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {
            ATTR_ENTITY_ID: SELECT,
            ATTR_SCENE: "Blossom",
            ATTR_DYNAMIC: False,
            ATTR_BRIGHTNESS_SCALE: 0.5,
            "transition": 3,
        },
        blocking=True,
    )
    assert manager.zone_record(ZONE_ID).brightness is None
    ct_lamp = next(item for item in lamps if item.kind is LampKind.COLOR_TEMP)
    ct_call = next(c for c in light_calls if c.data[ATTR_ENTITY_ID] == ct_lamp.entity_id)
    assert blossom.color_temperature is not None
    assert ct_call.data["brightness"] == round(
        level_from_percent(blossom.color_temperature.brightness) * 0.5
    )
    expected_dyn = round(level_from_percent(blossom.colors[0].brightness) * 0.5)
    assert transport.groupcasts == [
        (GROUP, hue_recall_payload(0, 0x80, brightness=expected_dyn, transition=30))
    ]
    # Subsequent unscaled palette recall uses unscaled stored scene (no brightness byte override).
    transport.groupcasts.clear()
    transport.group_commands.clear()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {ATTR_ENTITY_ID: SELECT, ATTR_SCENE: "Blossom", ATTR_DYNAMIC: False},
        blocking=True,
    )
    assert transport.groupcasts == []
    assert transport.group_commands == [
        (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80))
    ]

    # Hue effect: scales effect.brightness (mixed lamp kinds -> unicast per lamp).
    transport.signify_commands.clear()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {ATTR_ENTITY_ID: SELECT, ATTR_SCENE: "candle", ATTR_BRIGHTNESS_SCALE: 0.5},
        blocking=True,
    )
    candle = HUE_EFFECTS["candle"]
    expected_effect = round(level_from_percent(candle.default_brightness) * 0.5)
    assert (
        lamps[0].ieee,
        CLUSTER_HUE_EFFECTS,
        CMD_HUE_EFFECT,
        hue_effect_payload(
            EFFECT_CANDLE,
            brightness=expected_effect,
            xy=candle.chips[0].xy,
            speed=candle.default_speed,
        ),
    ) in transport.signify_commands
    assert (
        lamps[2].ieee,
        CLUSTER_HUE_EFFECTS,
        CMD_HUE_EFFECT,
        hue_effect_payload(
            EFFECT_CANDLE,
            brightness=expected_effect,
            speed=candle.default_speed,
        ),
    ) in transport.signify_commands


async def test_brightness_scale_saved_scenes_and_validation(
    hass: HomeAssistant, loaded: MockConfigEntry, lamps: list[Lamp], transport: FakeTransport
) -> None:
    """Mixed Saved scenes scale via unicast, uniform via groupcast, and bad scales fail."""
    manager = loaded.runtime_data
    # Mixed Saved scene uses unicast per lamp so distinct levels scale proportionally.
    manager.async_save_captured_scene(
        ZONE_ID,
        CapturedScene(
            key="captured:01MIX",
            name="Mixed",
            scene_id=32,
            lamps={
                lamps[0].ieee: LampState(on=True, level=200, mireds=370),
                lamps[1].ieee: LampState(on=True, level=200, mireds=370),
                lamps[2].ieee: LampState(on=True, level=100, mireds=370),
                lamps[3].ieee: LampState(on=True, level=100, mireds=370),
            },
        ),
        is_new=True,
    )
    await hass.async_block_till_done()
    transport.groupcasts.clear()
    transport.unicasts.clear()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {ATTR_ENTITY_ID: SELECT, ATTR_SCENE: "Mixed", ATTR_BRIGHTNESS_SCALE: 0.5, "transition": 4},
        blocking=True,
    )
    assert transport.groupcasts == []
    unicast_by_ieee = dict(transport.unicasts)
    assert unicast_by_ieee[lamps[0].ieee] == hue_recall_payload(
        GROUP, 32, brightness=100, transition=40
    )
    assert unicast_by_ieee[lamps[2].ieee] == hue_recall_payload(
        GROUP, 32, brightness=50, transition=40
    )

    # Uniform Saved scene still uses a single groupcast.
    manager.async_save_captured_scene(
        ZONE_ID,
        CapturedScene(
            key="captured:01UNI",
            name="Uniform",
            scene_id=33,
            lamps={lamp.ieee: LampState(on=True, level=200, mireds=370) for lamp in lamps},
        ),
        is_new=True,
    )
    await hass.async_block_till_done()
    transport.groupcasts.clear()
    transport.unicasts.clear()
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        {
            ATTR_ENTITY_ID: SELECT,
            ATTR_SCENE: "Uniform",
            ATTR_BRIGHTNESS_SCALE: 0.5,
            "transition": 4,
        },
        blocking=True,
    )
    assert transport.groupcasts == [
        (GROUP, hue_recall_payload(GROUP, 33, brightness=100, transition=40))
    ]
    assert transport.unicasts == []

    # Out-of-range brightness_scale values are rejected by service schema.
    for bad in (0, 1.5):
        with pytest.raises(probatio.Invalid):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_ACTIVATE_SCENE,
                {ATTR_ENTITY_ID: SELECT, ATTR_SCENE: "Relax", ATTR_BRIGHTNESS_SCALE: bad},
                blocking=True,
            )


async def test_select_off_option_state_transitions_and_turn_off(
    hass: HomeAssistant, loaded: MockConfigEntry, lamps: list[Lamp]
) -> None:
    """Scene select shows off when light is off, turns off on select, and keeps unknown on."""
    manager = loaded.runtime_data
    off_calls = async_mock_service(hass, "light", SERVICE_TURN_OFF)

    # Light off with no active scene -> select shows `off`; sensors do not include `off`.
    hass.states.async_set(GROUP_LIGHT, STATE_OFF)
    await hass.async_block_till_done()
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == STATE_OFF
    assert state.attributes["options"][-1] == STATE_OFF
    assert STATE_OFF not in hass.states.get("sensor.scenic_zha_scenes").attributes["options"]
    assert STATE_OFF not in hass.states.get("sensor.scenic_zha_library").attributes["options"]

    # Manual light on (no active scene) -> select shows unknown; back off -> shows `off`.
    hass.states.async_set(GROUP_LIGHT, STATE_ON)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == STATE_UNKNOWN
    hass.states.async_set(GROUP_LIGHT, STATE_OFF)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == STATE_OFF

    # Activating a scene sets the scene label; clearing while light is off shows `off`
    # and keeps previous_option pointing at the last scene (not `off`).
    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: "scene.zone_group_relax"}, blocking=True
    )
    assert hass.states.get(SELECT).state == "Relax"
    manager.async_clear_zone(ZONE_ID)
    await hass.async_block_till_done()
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == STATE_OFF
    assert state.attributes[ATTR_PREVIOUS_OPTION] == "Relax"

    # Selecting `off` turns the room's light off and clears any active scene.
    hass.states.async_set(GROUP_LIGHT, STATE_ON)
    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: "scene.zone_group_relax"}, blocking=True
    )
    assert hass.states.get(SELECT).state == "Relax"
    await hass.services.async_call(
        "select",
        "select_option",
        {ATTR_ENTITY_ID: SELECT, "option": STATE_OFF},
        blocking=True,
    )
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: GROUP_LIGHT}
    assert manager.zone_record(ZONE_ID).active_key is None
    assert hass.states.get(SELECT).attributes[ATTR_PREVIOUS_OPTION] == "Relax"

    # A saved scene literally named "Off" takes precedence without adding a duplicate `off`.
    manager.async_save_captured_scene(
        ZONE_ID,
        CapturedScene(
            key="captured:01OFF",
            name="Off",
            scene_id=34,
            lamps={lamps[0].ieee: LampState(on=True, level=100, mireds=370)},
        ),
        is_new=True,
    )
    await hass.async_block_till_done()
    options = hass.states.get(SELECT).attributes["options"]
    assert "Off" in options
    assert STATE_OFF not in options
