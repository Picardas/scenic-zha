"""Tests for metadata attributes exposed by ZoneSceneSelect."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.const import ATTR_ENTITY_ID, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.zha_scenes.builtin import STANDARD_SCENES
from custom_components.zha_scenes.const import (
    ATTR_COLOR_PRESET,
    ATTR_DYNAMIC,
    ATTR_SCENE,
    ATTR_SCENE_KEY,
    ATTR_SPEED,
    CONF_ZONES,
    DOMAIN,
    SERVICE_ACTIVATE_SCENE,
)
from custom_components.zha_scenes.models import CapturedScene, LampState
from custom_components.zha_scenes.protocol import hue_recall_payload
from custom_components.zha_scenes.select import (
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
    fake_astral,
    palette,
    setup_two_zones,
)
from .conftest import GROUP, ZONE_ID

GROUP_LIGHT = "light.zone_group"


async def test_select_exposes_light_scene_key_and_scene_entities(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """Select exposes light_entity_id, scene_entities, and language-independent scene_key."""
    async_mock_service(hass, "light", "turn_on")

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
    async_mock_service(hass, "light", "turn_on")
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

        # Other-integration scenes and other-zone zha_scenes scenes are ignored too.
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
    async_mock_service(hass, "light", "turn_on")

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
    async_mock_service(hass, "light", "turn_on")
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
        patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral),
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
