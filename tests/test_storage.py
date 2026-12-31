"""Unit tests for ScenicStore persistence and zone record ownership."""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.scenic_zha.engine import SceneCache
from custom_components.scenic_zha.models import (
    BuiltinSceneOverrides,
    EffectScene,
    LampScene,
    PaletteSource,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSlot,
    StandardSceneSettings,
    TimeSlotKind,
    ZoneStateRecord,
)
from custom_components.scenic_zha.storage import (
    SAVE_DELAY,
    STORE_KEY_BUILTIN_OVERRIDES,
    STORE_KEY_CUSTOM_EFFECTS,
    STORE_KEY_CUSTOM_SMART_SCENES,
    STORE_KEY_DASHBOARD,
    STORE_KEY_EFFECT_BASES,
    STORE_KEY_EFFECT_LAMPS,
    STORE_KEY_LAMP_SCENES,
    STORE_KEY_ZONES,
    ScenicStore,
)

from .common import lamp, palette


def _make_store(
    *, closed: bool = False
) -> tuple[ScenicStore, MagicMock, dict[str, ZoneStateRecord], list[bool]]:
    state = [closed]
    raw_store = MagicMock()
    raw_store.async_save = AsyncMock()
    records: dict[str, ZoneStateRecord] = {}
    scenic_store = ScenicStore(raw_store, records, is_closed=lambda: state[0])
    return scenic_store, raw_store, records, state


def _attach_minimal(scenic_store: ScenicStore) -> MagicMock:
    dashboard = MagicMock()
    dashboard.serialize.return_value = None
    scenic_store.attach(
        palettes={},
        custom_smart_scenes={},
        effects={},
        cache=SceneCache({}, lambda: None),
        active_effect_lamps={},
        active_effect_bases={},
        lamp_scenes={},
        dashboard=dashboard,
        global_overrides=BuiltinSceneOverrides(),
    )
    return dashboard


def test_record_returns_default_without_mutating() -> None:
    scenic_store, _raw, records, _state = _make_store()
    default = scenic_store.record("zone_1")
    assert default.is_default()
    assert "zone_1" not in records

    live = scenic_store.ensure_record("zone_1")
    live.active_key = "relax"
    assert scenic_store.record("zone_1").active_key == "relax"
    assert records["zone_1"] is live


def test_schedule_save_respects_closed_state() -> None:
    scenic_store, raw_store, _records, state = _make_store(closed=False)
    _attach_minimal(scenic_store)

    scenic_store.schedule_save()
    raw_store.async_delay_save.assert_called_once_with(scenic_store.data_to_save, SAVE_DELAY)

    raw_store.async_delay_save.reset_mock()
    state[0] = True
    scenic_store.schedule_save()
    raw_store.async_delay_save.assert_not_called()


def test_data_to_save_requires_attach() -> None:
    scenic_store, _raw, _records, _state = _make_store()
    with pytest.raises(RuntimeError, match="attach"):
        scenic_store.data_to_save()


async def test_data_to_save_schema_and_filtering() -> None:
    scenic_store, raw_store, records, _state = _make_store()
    custom_pal = palette("custom:a", name="Custom A")
    builtin_pal = replace(palette("builtin:b", name="Builtin B"), source=PaletteSource.BUILTIN)
    custom_smart = SmartSceneSchedule(
        key="smart:1",
        name="Workday",
        slots=(SmartSceneSlot(TimeSlotKind.TIME, "relax", hour=8, minute=0),),
        transition=60,
    )
    custom_effect = EffectScene(
        key="effect:1", name="Warm Candle", base="candle", source=PaletteSource.CUSTOM
    )
    builtin_effect = EffectScene(
        key="candle", name="Candle", base="candle", source=PaletteSource.BUILTIN
    )
    records["default_zone"] = ZoneStateRecord()
    records["active_zone"] = ZoneStateRecord(active_key="relax", active_kind=SceneKind.STANDARD)
    overrides = BuiltinSceneOverrides()
    overrides.standard_scenes["relax"] = StandardSceneSettings(brightness=40)
    dashboard = MagicMock()
    dashboard.serialize.return_value = {"room_order": ["active_zone"]}
    cache = SceneCache({}, lambda: None)

    scenic_store.attach(
        palettes={custom_pal.palette_id: custom_pal, builtin_pal.palette_id: builtin_pal},
        custom_smart_scenes={custom_smart.key: custom_smart},
        effects={custom_effect.key: custom_effect, builtin_effect.key: builtin_effect},
        cache=cache,
        active_effect_lamps={lamp(1).ieee: "active_zone"},
        active_effect_bases={lamp(1).ieee: "candle", lamp(2).ieee: "fire"},
        lamp_scenes={lamp(1).ieee: LampScene(zone_id="active_zone", key="relax")},
        dashboard=dashboard,
        global_overrides=overrides,
    )

    payload = scenic_store.data_to_save()
    assert payload["palettes"] == [custom_pal.to_dict()]
    assert payload["slots"] == {}
    assert payload["scenes"] == {}
    assert payload["gradient"] == {}
    assert payload[STORE_KEY_CUSTOM_SMART_SCENES] == [custom_smart.to_dict()]
    assert payload[STORE_KEY_CUSTOM_EFFECTS] == [custom_effect.to_dict()]
    assert set(payload[STORE_KEY_ZONES]) == {"active_zone"}
    assert payload[STORE_KEY_EFFECT_LAMPS] == {lamp(1).ieee: "active_zone"}
    assert payload[STORE_KEY_EFFECT_BASES] == {lamp(1).ieee: "candle"}
    assert set(payload[STORE_KEY_LAMP_SCENES]) == {lamp(1).ieee}
    assert payload[STORE_KEY_DASHBOARD] == {"room_order": ["active_zone"]}
    assert STORE_KEY_BUILTIN_OVERRIDES in payload

    await scenic_store.async_save()
    raw_store.async_save.assert_awaited_once_with(payload)


def test_data_to_save_omits_empty_optional_sections() -> None:
    scenic_store, _raw, _records, _state = _make_store()
    _attach_minimal(scenic_store)

    payload = scenic_store.data_to_save()
    assert set(payload) == {"palettes", "slots", "scenes", "gradient"}
    assert payload["palettes"] == []
