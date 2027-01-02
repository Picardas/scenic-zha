"""Start colours, lazy scene slots and LRU eviction, standard scenes and their correction."""

import asyncio
from dataclasses import replace
import json
import struct
from unittest.mock import AsyncMock, Mock, patch

import pytest

from custom_components.scenic_zha.engine import (
    FIRST_SCENE_ID,
    LAST_SCENE_ID,
    SCENE_TRANSITION,
    LampTarget,
    SceneCache,
    SceneEngine,
    assign_targets,
    corrected_mireds,
)
from custom_components.scenic_zha.models import (
    SCENE_GROUP,
    Lamp,
    LampKind,
    PaletteColor,
    ZoneConfig,
)
from custom_components.scenic_zha.protocol import (
    CLUSTER_LEVEL,
    CLUSTER_SCENES,
    CMD_ADD_HUE_SCENE,
    CMD_ADD_SCENE,
    CMD_ENHANCED_ADD_SCENE,
    CMD_MOVE_TO_LEVEL,
    CMD_RECALL_SCENE,
    CMD_REMOVE_SCENE,
    CMD_STORE_SCENE,
    STATUS_INSUFFICIENT_SPACE,
    STATUS_INVALID_FIELD,
    STATUS_SUCCESS,
    STATUS_UNSUP_CLUSTER_COMMAND,
    STATUS_UNSUP_MANUF_CLUSTER_COMMAND,
    STATUS_UNSUPPORTED_CLUSTER,
    GradientSceneContent,
    SceneContent,
    StaticSceneContent,
    add_empty_scene_payload,
    add_scene_payload,
    add_standard_empty_scene_payload,
    add_static_scene_payload,
    dynamic_palette_payload,
    gradient_scene_payload,
    hue_recall_payload,
    move_to_level_payload,
    recall_scene_payload,
    remove_scene_payload,
    store_scene_payload,
)

from .common import (
    BLUE,
    FEATURES_COLOR,
    FEATURES_GRADIENT,
    GREEN,
    GROUP,
    PALETTE_GRADIENT,
    RED,
    FakeTransport,
    Setter,
    lamp,
    make_engine,
    palette,
)

ZONE = ZoneConfig(group_id=GROUP, entity_id="light.zone_group")
OTHER_ZONE = ZoneConfig(group_id=0x0001, entity_id="light.other_group")
LIGHT_ZONE = ZoneConfig(group_id=None, entity_id="light.lamp_01", ieee=lamp(1).ieee)
CONTENT_A = SceneContent(level=200, x=20000, y=20000)
CONTENT_B = SceneContent(level=100, x=30000, y=10000)
GRADIENT_A = GradientSceneContent(level=200, points=((0.6, 0.3), (0.2, 0.7)))
WHITE = StaticSceneContent(level=143, mireds=447)
LEVEL_ONLY = StaticSceneContent(level=143, mireds=None)
# saved scenes: a lamp in a colour and a lamp that is off
COLOR = StaticSceneContent(level=200, mireds=None, xy=(0.5, 0.4))
OFF = StaticSceneContent(level=254, mireds=None, on=False)
# a lamp that is not a Hue lamp, like a GLEDOPTO LED controller
OTHER = lamp(5, LampKind.COLOR_TEMP, signify=False, max_mireds=495)
# a relay that only switches on and off
RELAY = lamp(6, LampKind.ON_OFF, signify=False, max_mireds=None)


def test_assign_colours_and_white_lamps() -> None:
    lamps = [lamp(4), lamp(2), lamp(1), lamp(3)]
    targets = assign_targets(lamps, [], palette())
    assert [targets[lamp(n).ieee].xy for n in (1, 2, 3, 4)] == [
        RED.xy,
        GREEN.xy,
        BLUE.xy,
        RED.xy,
    ]
    assert targets[lamp(2).ieee] == LampTarget(
        xy=GREEN.xy, brightness=70.0, gradient=PALETTE_GRADIENT, mirek=400, ct_brightness=50.0
    )

    mixed = [
        lamp(1, LampKind.COLOR_TEMP),
        lamp(2, LampKind.PLAIN),
        lamp(3, LampKind.ON_OFF),
        lamp(4, LampKind.COLOR),
        lamp(5, LampKind.DYNAMIC),
    ]
    mixed_targets = assign_targets(mixed, [], palette())
    assert [mixed_targets[lamp(n).ieee].xy for n in (4, 5)] == [RED.xy, GREEN.xy]
    for n in (1, 2, 3):
        assert mixed_targets[lamp(n).ieee] == LampTarget(
            xy=RED.xy, brightness=80.0, gradient=PALETTE_GRADIENT, mirek=400, ct_brightness=50.0
        )


@pytest.mark.parametrize(
    ("lamps", "clusters", "expected_xy"),
    [
        (
            [lamp(1, LampKind.COLOR_TEMP), lamp(2, LampKind.COLOR), lamp(3), lamp(4)],
            [[lamp(1).ieee, lamp(2).ieee]],
            [RED.xy, RED.xy, GREEN.xy, BLUE.xy],
        ),
        # a cluster of white lamps does not advance the colours
        (
            [lamp(1, LampKind.COLOR_TEMP), lamp(2, LampKind.PLAIN), lamp(3), lamp(4)],
            [[lamp(1).ieee, lamp(2).ieee]],
            [RED.xy, RED.xy, RED.xy, GREEN.xy],
        ),
        # ignores unknown and duplicate cluster members
        (
            [lamp(1), lamp(2)],
            [["00:00:00:00:00:00:00:99", lamp(1).ieee], [lamp(1).ieee, lamp(2).ieee]],
            [RED.xy, GREEN.xy],
        ),
        # multiple clusters take the palette colours in turn
        (
            [lamp(n) for n in range(1, 6)],
            [[lamp(1).ieee, lamp(2).ieee], [lamp(3).ieee, lamp(4).ieee]],
            [RED.xy, RED.xy, GREEN.xy, GREEN.xy, BLUE.xy],
        ),
    ],
    ids=["mixed_cluster", "all_white_cluster", "unknown_and_dup", "multiple_clusters"],
)
def test_assign_clusters(
    lamps: list[Lamp],
    clusters: list[list[str]],
    expected_xy: list[tuple[float, float]],
) -> None:
    targets = assign_targets(lamps, clusters, palette())
    assert [targets[item.ieee].xy for item in lamps] == expected_xy
    assert {targets[item.ieee].gradient for item in lamps} == {PALETTE_GRADIENT}


@pytest.mark.parametrize(
    ("xs", "expected_xs"),
    [
        # takes the first five colours
        ([0.1 * n for n in range(1, 8)], [0.1 * n for n in range(1, 6)]),
        # runs from colour to nearest colour (Golden pond ordering)
        ([0.56, 0.5, 0.57, 0.48, 0.51], [0.57, 0.56, 0.51, 0.5, 0.48]),
    ],
    ids=["first_five", "nearest_order"],
)
def test_assign_palette_gradient(xs: list[float], expected_xs: list[float]) -> None:
    custom = palette()
    custom.colors = [PaletteColor(x, 0.4, 50.0) for x in xs]
    targets = assign_targets([lamp(1)], [], custom)
    assert targets[lamp(1).ieee].gradient == tuple((x, 0.4) for x in expected_xs)


async def test_first_start_writes_scene_then_skips_known_content() -> None:
    transport, cache, engine = make_engine()
    failed = await engine.async_start(
        ZONE,
        palette(),
        [(lamp(1), CONTENT_A), (lamp(2), CONTENT_B)],
        speed=0.5,
        brightness=100,
        transition=5,
    )
    assert failed == []
    assert sorted(transport.requests) == sorted(
        [
            (lamp(1).ieee, CMD_ENHANCED_ADD_SCENE, add_scene_payload(0, 0x80, CONTENT_A, 4)),
            (lamp(2).ieee, CMD_ENHANCED_ADD_SCENE, add_scene_payload(0, 0x80, CONTENT_B, 4)),
        ]
    )
    colors = [RED.xy, GREEN.xy, BLUE.xy]
    assert transport.groupcasts == [
        (
            GROUP,
            dynamic_palette_payload(0, 0x80, colors, speed=0.5, brightness=100, transition=5),
        )
    ]
    assert cache.stored(lamp(1).ieee, 0, 0x80) == CONTENT_A

    # Known content is not rewritten; changed content rewrites only that lamp.
    transport.requests.clear()
    await engine.async_start(
        ZONE, palette(), [(lamp(1), CONTENT_A), (lamp(2), CONTENT_B)], speed=0.5
    )
    assert transport.requests == []
    await engine.async_start(
        ZONE, palette(), [(lamp(1), CONTENT_B), (lamp(2), CONTENT_B)], speed=0.5
    )
    assert [r[0] for r in transport.requests] == [lamp(1).ieee]
    assert cache.stored(lamp(1).ieee, 0, 0x80) == CONTENT_B
    assert len(transport.groupcasts) == 3


async def test_started_lamps_are_shown_on_at_the_scene_level() -> None:
    transport, cache, engine = make_engine()
    transport.answers[lamp(2).ieee] = [None]
    contents = [(lamp(1), CONTENT_A), (lamp(2), CONTENT_B)]

    assert await engine.async_start(ZONE, palette(), contents, speed=0.5) == [lamp(2)]
    assert cache.stored(lamp(2).ieee, 0, 0x80) is None
    # the lamp without the scene is set through Home Assistant
    assert transport.assumed == {lamp(1).ieee: CONTENT_A.level}
    assert transport.assumed_colors == {
        lamp(1).ieee: ((CONTENT_A.x / 65536, CONTENT_A.y / 65536), None)
    }

    await engine.async_start(ZONE, palette(), contents, speed=0.5, brightness=100)
    assert transport.assumed == {lamp(1).ieee: 100, lamp(2).ieee: 100}
    assert transport.assumed_colors[lamp(2).ieee] == (
        (CONTENT_B.x / 65536, CONTENT_B.y / 65536),
        None,
    )


async def test_lamps_that_should_be_on_after_a_groupcast() -> None:
    transport, _, engine = make_engine()
    transport.answers[lamp(2).ieee] = [None]
    await engine.async_start(
        ZONE, palette(), [(lamp(1), CONTENT_A), (lamp(2), CONTENT_B)], speed=0.5
    )

    transport.answers[lamp(2).ieee] = [None]
    await engine.async_start(
        ZONE, palette(), [(lamp(1), CONTENT_A), (lamp(2), CONTENT_B)], speed=0.5, dynamic=False
    )
    transport.answers[lamp(2).ieee] = [None]
    await engine.async_start(
        ZONE,
        palette(),
        [(lamp(1), CONTENT_A), (lamp(2), CONTENT_B)],
        speed=0.5,
        brightness=100,
        dynamic=False,
    )

    transport.answers[lamp(4).ieee] = [STATUS_INSUFFICIENT_SPACE] * 3
    contents = [
        (lamp(1), WHITE),
        (lamp(2), OFF),
        (OTHER, WHITE),
        (lamp(4), WHITE),
        (RELAY, WHITE),
    ]
    await engine.async_recall(ZONE, 0x20, contents, Setter(transport))
    await engine.async_recall(ZONE, 0x20, contents, Setter(transport))
    await engine.async_recall(ZONE, 0x20, contents, Setter(transport), brightness=100)

    # First recall stores scene 0x21 on OTHER (already set); second sends Recall + Move to Level.
    await engine.async_recall(ZONE, 0x21, [(OTHER, WHITE)], Setter(transport))
    await engine.async_recall(ZONE, 0x21, [(OTHER, WHITE)], Setter(transport), brightness=100)
    await engine.async_start_effect(
        ZONE,
        [(lamp(1), b"\x01"), (lamp(2), b"\x01")],
        {lamp(1).ieee: 150, lamp(2).ieee: 150},
    )

    assert transport.expected_on == [
        # dynamic start: not the lamp that could not store the scene
        [lamp(1)],
        # static palette ZCL recall and Hue recall: not the lamp that failed store
        [lamp(1)],
        [lamp(1)],
        # recall: not the lamp that could not store, is off, is on/off, or was just set to store
        [lamp(1)],
        # the other lamp only gets the recall now
        [lamp(1), OTHER],
        # Hue recall groupcast: not the other lamp, which gets unicasts
        [lamp(1)],
        # non-Hue recall with brightness: Recall Scene gets OTHER; follow-up Move to Level does not
        [OTHER],
        # Hue effect groupcast
        [lamp(1), lamp(2)],
    ]


async def test_gradient_content_store_cache_and_rewrite() -> None:
    transport, cache, engine = make_engine()
    failed = await engine.async_start(
        ZONE, palette(), [(lamp(1), GRADIENT_A), (lamp(2), CONTENT_A)], speed=0.5
    )
    assert failed == []
    assert transport.signify_requests == [
        (lamp(1).ieee, CMD_ADD_HUE_SCENE, gradient_scene_payload(0, 0x80, GRADIENT_A, 4))
    ]
    assert transport.requests == [
        (lamp(2).ieee, CMD_ENHANCED_ADD_SCENE, add_scene_payload(0, 0x80, CONTENT_A, 4))
    ]
    assert cache.stored(lamp(1).ieee, 0, 0x80) == GRADIENT_A
    assert transport.assumed_colors == {
        lamp(1).ieee: (GRADIENT_A.points[0], None),
        lamp(2).ieee: ((CONTENT_A.x / 65536, CONTENT_A.y / 65536), None),
    }
    assert len(transport.groupcasts) == 1

    # Cache survives reload; unchanged gradient skips write, changed points or level rewrites.
    engine = SceneEngine(transport, SceneCache(cache.as_dict(), Mock()))
    await engine.async_start(ZONE, palette(), [(lamp(1), GRADIENT_A)], speed=0.5)
    assert len(transport.signify_requests) == 1
    for changed in (
        GradientSceneContent(level=200, points=((0.6, 0.3), (0.2, 0.6))),
        GradientSceneContent(level=150, points=((0.6, 0.3), (0.2, 0.7))),
    ):
        await engine.async_start(ZONE, palette(), [(lamp(1), changed)], speed=0.5)
        assert transport.signify_requests[-1][2] == gradient_scene_payload(0, 0x80, changed, 4)
    assert len(transport.signify_requests) == 3


async def test_gradient_support_caching_and_unreadable_retry() -> None:
    transport, cache, engine = make_engine()
    transport.features[lamp(1).ieee] = None
    assert await engine.async_gradient_lamps([lamp(1)]) == set()
    assert cache.gradient(lamp(1).ieee) is None

    # unreadable lamp is queried again; once read, cached across restarts until forgotten
    transport.features[lamp(1).ieee] = FEATURES_GRADIENT
    lamps = [lamp(1), lamp(2)]
    assert await engine.async_gradient_lamps(lamps) == {lamp(1).ieee}
    assert sorted(transport.feature_reads) == [lamp(1).ieee, lamp(1).ieee, lamp(2).ieee]

    transport.feature_reads.clear()
    restored = SceneEngine(transport, SceneCache(cache.as_dict(), Mock()))
    assert await restored.async_gradient_lamps(lamps) == {lamp(1).ieee}
    assert transport.feature_reads == []

    # rewriting a zone's scenes does not forget what the lamps are
    cache.forget_zone(ZONE.zone_id)
    cache.forget_lamp(lamp(1).ieee)
    transport.features[lamp(1).ieee] = FEATURES_COLOR
    assert await engine.async_gradient_lamps(lamps) == set()
    assert transport.feature_reads == [lamp(1).ieee]


async def test_each_palette_and_zone_gets_its_own_scene_id() -> None:
    transport, cache, engine = make_engine()
    await engine.async_start(ZONE, palette("custom:a"), [(lamp(1), CONTENT_A)], speed=0.5)
    await engine.async_start(ZONE, palette("custom:b"), [(lamp(1), CONTENT_A)], speed=0.5)
    await engine.async_start(OTHER_ZONE, palette("custom:b"), [(lamp(1), CONTENT_A)], speed=0.5)
    assert cache.slot(ZONE.zone_id, "custom:a") == 0x80
    assert cache.slot(ZONE.zone_id, "custom:b") == 0x81
    # all scenes live in group 0x0000, so a lamp in two zones needs distinct ids
    assert cache.slot(OTHER_ZONE.zone_id, "custom:b") == 0x82
    assert len(transport.requests) == 3

    # forgetting one zone clears only its stored scenes, leaving other zones intact
    cache.forget_zone(ZONE.zone_id)
    assert cache.stored(lamp(1).ieee, 0, 0x80) is None
    assert cache.stored(lamp(1).ieee, 0, 0x81) is None
    assert cache.stored(lamp(1).ieee, 0, 0x82) == CONTENT_A


async def test_insufficient_space_evicts_lru_or_fails_lamp_without_victim() -> None:
    transport, cache, engine = make_engine()
    contents = [(lamp(1), CONTENT_A), (lamp(2), CONTENT_A)]
    transport.answers[lamp(1).ieee] = [STATUS_INSUFFICIENT_SPACE]
    failed = await engine.async_start(ZONE, palette("custom:a"), contents, speed=0.5)
    assert failed == [lamp(1)]
    assert cache.stored(lamp(1).ieee, 0, 0x80) is None
    assert cache.stored(lamp(2).ieee, 0, 0x80) == CONTENT_A
    assert len(transport.groupcasts) == 1

    await engine.async_start(ZONE, palette("custom:b"), contents, speed=0.5)
    await engine.async_start(ZONE, palette("custom:a"), contents, speed=0.5)
    transport.requests.clear()

    transport.answers[lamp(1).ieee] = [STATUS_INSUFFICIENT_SPACE]
    failed = await engine.async_start(ZONE, palette("custom:c"), contents, speed=0.5)
    assert failed == []
    # b (0x81) is the least recently used: removed from every lamp of the zone
    removes = [r for r in transport.requests if r[1] == CMD_REMOVE_SCENE]
    assert sorted(removes) == sorted(
        (ieee, CMD_REMOVE_SCENE, remove_scene_payload(0, 0x81))
        for ieee in (lamp(1).ieee, lamp(2).ieee)
    )
    adds = [r[0] for r in transport.requests if r[1] == CMD_ENHANCED_ADD_SCENE]
    assert sorted(adds) == sorted([lamp(1).ieee, lamp(1).ieee, lamp(2).ieee])
    assert cache.slot(ZONE.zone_id, "custom:b") is None
    assert cache.slot(ZONE.zone_id, "custom:c") == 0x82
    assert cache.stored(lamp(1).ieee, 0, 0x81) is None
    assert cache.stored(lamp(1).ieee, 0, 0x82) == CONTENT_A


@pytest.mark.parametrize("cross_zone", [False, True], ids=["same_zone", "other_zone"])
def test_allocate_reuses_least_recently_used_id(cross_zone: bool) -> None:
    if cross_zone:
        slots = {
            f"custom:{scene_id}": {"scene_id": scene_id, "used": scene_id}
            for scene_id in range(FIRST_SCENE_ID, LAST_SCENE_ID)
        }
        other = {"custom:old": {"scene_id": LAST_SCENE_ID, "used": 0}}
        data = {"slots": {str(GROUP): slots, "1": other}}
        victim_zone, victim_key = "1", "custom:old"
    else:
        slots = {
            f"custom:{scene_id}": {"scene_id": scene_id, "used": 1000 - scene_id}
            for scene_id in range(FIRST_SCENE_ID, LAST_SCENE_ID + 1)
        }
        data = {
            "slots": {str(GROUP): slots},
            "scenes": {lamp(1).ieee: {f"0:{LAST_SCENE_ID}": [1, 2, 3]}},
        }
        victim_zone, victim_key = ZONE.zone_id, f"custom:{LAST_SCENE_ID}"

    cache = SceneCache(data, Mock())
    assert cache.allocate(ZONE.zone_id, "custom:new") == LAST_SCENE_ID
    assert cache.slot(victim_zone, victim_key) is None
    assert cache.stored(lamp(1).ieee, 0, LAST_SCENE_ID) is None


def test_cache_state_round_trips_and_saves() -> None:
    save = Mock()
    cache = SceneCache({}, save)
    cache.allocate(ZONE.zone_id, "custom:a")
    cache.set_stored(lamp(1).ieee, 0, 0x80, CONTENT_A)
    cache.set_stored(lamp(2).ieee, 0, 0x80, GRADIENT_A)
    cache.set_gradient(lamp(2).ieee, gradient=True)
    cache.set_stored(lamp(1).ieee, GROUP, 10, WHITE)
    cache.set_stored(lamp(2).ieee, GROUP, 10, LEVEL_ONLY)
    cache.set_stored(lamp(1).ieee, GROUP, 0x20, COLOR)
    cache.set_stored(lamp(2).ieee, GROUP, 0x20, OFF)
    assert save.call_count == 8
    # colour and off only when set, so a standard scene keeps its form
    assert cache.as_dict()["scenes"][lamp(1).ieee]["56722:10"] == {"level": 143, "mireds": 447}
    assert cache.as_dict()["scenes"][lamp(1).ieee]["56722:32"] == {
        "level": 200,
        "mireds": None,
        "xy": [0.5, 0.4],
    }
    assert cache.as_dict()["scenes"][lamp(2).ieee]["56722:10"] == {"level": 143, "mireds": None}
    assert cache.as_dict()["scenes"][lamp(2).ieee]["56722:32"] == {
        "level": 254,
        "mireds": None,
        "on": False,
    }
    raw = json.loads(json.dumps(cache.as_dict()))
    raw["scenes"][lamp(1).ieee]["0:129"] = {"level": 100}
    restored = SceneCache(raw, Mock())
    assert restored.slot(ZONE.zone_id, "custom:a") == 0x80
    assert restored.stored(lamp(1).ieee, 0, 0x80) == CONTENT_A
    assert restored.stored(lamp(1).ieee, 0, 0x81) is None
    assert restored.stored(lamp(2).ieee, 0, 0x80) == GRADIENT_A
    assert restored.stored(lamp(1).ieee, GROUP, 10) == WHITE
    assert restored.stored(lamp(2).ieee, GROUP, 10) == LEVEL_ONLY
    assert restored.stored(lamp(1).ieee, GROUP, 0x20) == COLOR
    assert restored.stored(lamp(2).ieee, GROUP, 0x20) == OFF
    assert restored.gradient(lamp(2).ieee) is True
    assert restored.gradient(lamp(1).ieee) is None


@pytest.mark.parametrize(
    ("mireds", "max_mireds", "shown_max", "expected"),
    [
        # a GLEDOPTO controller whose warmest setting (495 mired) shows as 2237 K
        (447, 495, 1_000_000 / 2237, 495),
        (370, 495, 1_000_000 / 2237, 393),
        (300, 495, 1_000_000 / 2237, 300),
        # shown_max at or below the pivot clamps without dividing by zero
        (500, 495, 300, 495),
        # extended-range lamp (max_mireds=1000) caps stretch ceiling at 500 mired
        (447, 1000, 1_000_000 / 2237, 500),
        # explicit >500 mired bypasses warm-stretch and clamps only to max_mireds
        (1000, 1000, 1_000_000 / 2237, 1000),
    ],
)
def test_corrected_mireds(mireds: int, max_mireds: int, shown_max: float, expected: int) -> None:
    assert corrected_mireds(mireds, max_mireds, shown_max) == expected


async def test_wide_range_color_temp_uses_store_scene_not_fill_xy() -> None:
    transport, cache, engine = make_engine()
    setter = Setter(transport)
    wide = lamp(1, LampKind.COLOR_TEMP, signify=True, min_mireds=50, max_mireds=1000)

    for mireds in (1000, 50):
        transport.requests.clear()
        setter.calls.clear()
        content = StaticSceneContent(level=128, mireds=mireds)
        await engine.async_recall(ZONE, 0x20, [(wide, content)], setter)
        assert transport.requests == [
            (wide.ieee, CMD_ENHANCED_ADD_SCENE, add_empty_scene_payload(GROUP, 0x20, 4)),
            (wide.ieee, CMD_STORE_SCENE, store_scene_payload(GROUP, 0x20)),
        ]
        assert setter.calls == [(wide.ieee, content, 0, 1)]
        assert cache.stored(wide.ieee, GROUP, 0x20) == replace(content, stored_state=True)

    transport.requests.clear()
    setter.calls.clear()
    classic = StaticSceneContent(level=128, mireds=500)
    await engine.async_recall(ZONE, 0x21, [(wide, classic)], setter)
    assert transport.requests == [
        (
            wide.ieee,
            CMD_ENHANCED_ADD_SCENE,
            add_static_scene_payload(GROUP, 0x21, classic, 4, fill_xy=True),
        )
    ]
    assert setter.calls == []
    assert cache.stored(wide.ieee, GROUP, 0x21) == classic


async def test_hue_lamps_store_the_standard_scene_silently_then_recall_it() -> None:
    transport, cache, engine = make_engine()
    setter = Setter(transport)
    white = lamp(2, LampKind.PLAIN, max_mireds=None)
    contents = [(lamp(1), WHITE), (white, LEVEL_ONLY)]
    await engine.async_recall(ZONE, 11, contents, setter)

    assert transport.requests == [
        (
            lamp(1).ieee,
            CMD_ENHANCED_ADD_SCENE,
            add_static_scene_payload(GROUP, 11, WHITE, 4),
        ),
        (
            white.ieee,
            CMD_ENHANCED_ADD_SCENE,
            add_static_scene_payload(GROUP, 11, LEVEL_ONLY, 4),
        ),
    ]
    recall = (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 11))
    assert transport.group_commands == [recall]
    assert setter.calls == []
    # stored under the zone's group, not under group 0x0000 like the palettes
    assert cache.stored(lamp(1).ieee, GROUP, 11) == WHITE
    assert cache.stored(lamp(1).ieee, 0, 11) is None

    # the cache survives a restart: known content is only recalled
    engine = SceneEngine(transport, SceneCache(cache.as_dict(), Mock()))
    transport.requests.clear()
    await engine.async_recall(ZONE, 11, contents, setter)
    assert transport.requests == []
    assert transport.group_commands == [recall, recall]

    # other content, like a changed lamp correction, is written again
    corrected = StaticSceneContent(level=143, mireds=495)
    await engine.async_recall(ZONE, 11, [(lamp(1), corrected), (white, LEVEL_ONLY)], setter)
    assert transport.requests == [
        (
            lamp(1).ieee,
            CMD_ENHANCED_ADD_SCENE,
            add_static_scene_payload(GROUP, 11, corrected, 4),
        )
    ]


async def test_hue_white_ambiance_lamps_also_store_the_colour_temperature_as_xy() -> None:
    transport, _, engine = make_engine()
    ambiance = lamp(2, LampKind.COLOR_TEMP)
    color = lamp(3, LampKind.COLOR)
    contents = [(lamp(1), WHITE), (ambiance, WHITE), (color, WHITE)]
    await engine.async_recall(ZONE, 11, contents, Setter(transport))

    # the colour set: x, y, enhanced hue, saturation, loop fields, colour temperature
    colours = {
        ieee: struct.unpack("<HHHBBBHH", payload[-13:]) for ieee, _, payload in transport.requests
    }
    # 447 mired is x 0.5016 and y 0.4153 on the Planckian locus; colour lamps keep x and y 0
    assert colours == {
        lamp(1).ieee: (0, 0, 0, 0, 0, 0, 0, 447),
        ambiance.ieee: (0x806C, 0x6A4F, 0, 0, 0, 0, 0, 447),
        color.ieee: (0, 0, 0, 0, 0, 0, 0, 447),
    }


async def test_other_lamp_is_set_to_the_scene_and_stores_its_state() -> None:
    transport, cache, engine = make_engine()
    setter = Setter(transport)
    await engine.async_recall(ZONE, 10, [(lamp(1), WHITE), (OTHER, WHITE)], setter)

    # Hue lamps take the scene silently; the other lamp gets an empty scene, is set to the
    # scene without transition and then stores its state
    assert transport.requests == [
        (
            lamp(1).ieee,
            CMD_ENHANCED_ADD_SCENE,
            add_static_scene_payload(GROUP, 10, WHITE, 4),
        ),
        (OTHER.ieee, CMD_ENHANCED_ADD_SCENE, add_empty_scene_payload(GROUP, 10, 4)),
        (OTHER.ieee, CMD_STORE_SCENE, store_scene_payload(GROUP, 10)),
    ]
    # set once, between the adds and the store, and not set back afterwards
    assert setter.calls == [(OTHER.ieee, WHITE, 0, 2)]
    assert cache.stored(OTHER.ieee, GROUP, 10) == WHITE
    assert transport.group_commands == [
        (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 10))
    ]

    transport.requests.clear()
    await engine.async_recall(ZONE, 10, [(lamp(1), WHITE), (OTHER, WHITE)], setter)
    assert transport.requests == []
    assert len(setter.calls) == 1


async def test_on_off_lights_store_nothing_and_are_set_after_the_recall() -> None:
    transport, cache, engine = make_engine()
    setter = Setter(transport)
    full = StaticSceneContent(level=254, mireds=None)
    for _ in range(2):
        await engine.async_recall(
            ZONE, 12, [(lamp(1), WHITE), (RELAY, full)], setter, brightness=100
        )

    assert [(ieee, command) for ieee, command, _ in transport.requests] == [
        (lamp(1).ieee, CMD_ENHANCED_ADD_SCENE)
    ]
    assert cache.stored(RELAY.ieee, GROUP, 12) is None
    # at every recall, with the scene's level instead of the zone's brightness
    assert setter.calls == [(RELAY.ieee, full, 4, 1), (RELAY.ieee, full, 4, 1)]
    assert len(transport.groupcasts) == 2

    # a single on/off light gets no Scenes or Level command at all
    transport.requests.clear()
    relay_zone = ZoneConfig(group_id=None, entity_id=RELAY.entity_id, ieee=RELAY.ieee)
    await engine.async_recall(relay_zone, 12, [(RELAY, full)], setter, brightness=100)
    assert transport.requests == []
    assert transport.commands == []
    assert setter.calls[-1] == (RELAY.ieee, full, 4, 0)


async def test_recalled_lamps_are_shown_in_their_scene_state() -> None:
    transport, _, engine = make_engine()
    transport.answers[lamp(3).ieee] = [STATUS_INSUFFICIENT_SPACE]
    contents = [(lamp(1), WHITE), (lamp(2), OFF), (lamp(3), WHITE), (RELAY, WHITE)]

    await engine.async_recall(ZONE, 0x20, contents, Setter(transport))
    # the lamp that stored nothing and the on/off light are set through Home Assistant
    assert transport.assumed == {lamp(1).ieee: WHITE.level, lamp(2).ieee: None}
    assert transport.assumed_colors == {lamp(1).ieee: (None, WHITE.mireds)}

    await engine.async_recall(ZONE, 0x20, contents, Setter(transport), brightness=100)
    # a lamp that is off in the scene stays off
    assert transport.assumed[lamp(1).ieee] == 100
    assert transport.assumed[lamp(2).ieee] is None
    assert lamp(2).ieee not in transport.assumed_colors

    # recalling a colour saved scene propagates xy rather than mireds
    transport.assumed_colors.clear()
    await engine.async_recall(ZONE, 0x21, [(lamp(1), COLOR)], Setter(transport))
    assert transport.assumed_colors == {lamp(1).ieee: (COLOR.xy, None)}


@pytest.mark.parametrize(
    "case",
    ["other_only", "hue_only", "mixed"],
)
async def test_group_recall_brightness_and_transition(case: str) -> None:
    transport, _, engine = make_engine()
    setter = Setter(transport)
    plain = lamp(4, LampKind.COLOR, hue_effects=False)
    if case == "other_only":
        await engine.async_recall(ZONE, 12, [(OTHER, WHITE)], setter, brightness=100, transition=15)
        await engine.async_recall(ZONE, 12, [(OTHER, WHITE)], setter, brightness=200)
        assert transport.group_commands == [
            (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 12, 15)),
            (GROUP, CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, move_to_level_payload(100, 15)),
            (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 12)),
            (GROUP, CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, move_to_level_payload(200, 4)),
        ]
    elif case == "hue_only":
        contents = [(lamp(1), WHITE), (lamp(2, LampKind.COLOR_TEMP), WHITE)]
        await engine.async_recall(ZONE, 12, contents, setter, brightness=100, transition=15)
        await engine.async_recall(ZONE, 12, contents, setter, brightness=200)
        assert transport.groupcasts == [
            (GROUP, hue_recall_payload(GROUP, 12, brightness=100, transition=15)),
            (GROUP, hue_recall_payload(GROUP, 12, brightness=200)),
        ]
        assert transport.group_commands == []
        assert transport.commands == []
        await engine.async_recall(ZONE, 12, contents, setter)
        assert transport.group_commands == [
            (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 12))
        ]
    else:
        contents = [(lamp(1), WHITE), (OTHER, WHITE), (plain, WHITE)]
        await engine.async_recall(ZONE, 12, contents, setter, brightness=100)
        assert transport.groupcasts == [(GROUP, hue_recall_payload(GROUP, 12, brightness=100))]
        # unicasts, so the Hue lamp does not get the Recall Scene
        assert transport.commands == [
            (OTHER.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 12)),
            (OTHER.ieee, CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, move_to_level_payload(100, 4)),
            (plain.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 12)),
            (plain.ieee, CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, move_to_level_payload(100, 4)),
        ]
        assert transport.group_commands == []
        transport.commands.clear()
        await engine.async_recall(ZONE, 12, contents, setter)
        assert transport.group_commands == [
            (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 12))
        ]
        assert transport.commands == []


@pytest.mark.parametrize("hue_effects", [False, True], ids=["plain_hue", "hue_effects"])
async def test_single_light_recall_brightness(hue_effects: bool) -> None:
    transport, cache, engine = make_engine()
    setter = Setter(transport)
    target = lamp(1) if hue_effects else lamp(1, LampKind.COLOR, hue_effects=False)
    await engine.async_recall(LIGHT_ZONE, 13, [(target, WHITE)], setter, brightness=50)

    assert transport.requests == [
        (lamp(1).ieee, CMD_ENHANCED_ADD_SCENE, add_static_scene_payload(0, 13, WHITE, 4))
    ]
    assert transport.group_commands == []
    assert transport.groupcasts == []
    if hue_effects:
        assert transport.unicasts == [(lamp(1).ieee, hue_recall_payload(0, 13, brightness=50))]
        assert transport.commands == []
    else:
        assert transport.commands == [
            (lamp(1).ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 13)),
            (lamp(1).ieee, CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, move_to_level_payload(50, 4)),
        ]
        assert transport.unicasts == []
    assert cache.stored(lamp(1).ieee, 0, 13) == WHITE


async def test_lamps_without_room_are_skipped_and_set_instead(
    caplog: pytest.LogCaptureFixture,
) -> None:
    transport, cache, engine = make_engine()
    setter = Setter(transport)
    # palette slots of the zone are never evicted for a standard scene
    await engine.async_start(ZONE, palette(), [(lamp(1), CONTENT_A)], speed=0.5)
    transport.requests.clear()
    transport.answers[lamp(1).ieee] = [STATUS_INSUFFICIENT_SPACE]
    transport.answers[OTHER.ieee] = [STATUS_INSUFFICIENT_SPACE]

    await engine.async_recall(
        ZONE, 18, [(lamp(1), WHITE), (OTHER, WHITE), (lamp(2), WHITE)], setter, brightness=200
    )

    assert [(ieee, command) for ieee, command, _ in transport.requests] == [
        (lamp(1).ieee, CMD_ENHANCED_ADD_SCENE),
        (lamp(2).ieee, CMD_ENHANCED_ADD_SCENE),
        (OTHER.ieee, CMD_ENHANCED_ADD_SCENE),
    ]
    assert cache.slot(ZONE.zone_id, "custom:a") == 0x80
    assert cache.stored(lamp(1).ieee, GROUP, 18) is None
    assert cache.stored(OTHER.ieee, GROUP, 18) is None
    assert cache.stored(lamp(2).ieee, GROUP, 18) == WHITE
    # after the recall, with the zone's brightness and the stored transition
    dimmed = StaticSceneContent(level=200, mireds=447)
    assert sorted(setter.calls) == sorted(
        [(lamp(1).ieee, dimmed, 4, 3), (OTHER.ieee, dimmed, 4, 3)]
    )
    assert transport.groupcasts[-1] == (GROUP, hue_recall_payload(GROUP, 18, brightness=200))
    # the other lamp has no scene to recall
    assert transport.commands == []
    assert "light.lamp_01 could not store scene 0x12 of zone 56722 (status 0x89)" in caplog.text
    assert "light.lamp_05 could not store scene 0x12 of zone 56722 (status 0x89)" in caplog.text


@pytest.mark.parametrize("failure", ["store_unanswered", "store_full"])
async def test_other_lamp_store_failures_fallback_and_retry(failure: str) -> None:
    transport, cache, engine = make_engine()
    if failure == "store_unanswered":
        setter = Setter(transport)
        transport.answers[OTHER.ieee] = [STATUS_SUCCESS, None]
        await engine.async_recall(ZONE, 14, [(OTHER, WHITE)], setter)
        assert cache.stored(OTHER.ieee, GROUP, 14) is None
        transport.requests.clear()
        await engine.async_recall(ZONE, 14, [(OTHER, WHITE)], setter)
        assert [command for _, command, _ in transport.requests] == [
            CMD_ENHANCED_ADD_SCENE,
            CMD_STORE_SCENE,
        ]
        assert cache.stored(OTHER.ieee, GROUP, 14) == WHITE
    else:
        setter = Setter(transport)
        transport.answers[OTHER.ieee] = [STATUS_SUCCESS, STATUS_INSUFFICIENT_SPACE]
        await engine.async_recall(
            ZONE, 15, [(OTHER, WHITE)], setter, brightness=50, groupcast=False
        )
        assert setter.calls == [
            (OTHER.ieee, WHITE, 0, 1),
            (OTHER.ieee, replace(WHITE, level=50), 4, 2),
        ]
        assert cache.stored(OTHER.ieee, GROUP, 15) is None
        assert transport.commands == []
        assert OTHER.ieee not in transport.assumed


def test_forget_scenes_of_a_group() -> None:
    cache = SceneCache({}, Mock())
    for ieee in (lamp(1).ieee, lamp(2).ieee):
        cache.set_stored(ieee, GROUP, 10, WHITE)
        cache.set_stored(ieee, 0, 10, WHITE)
    cache.set_stored(lamp(1).ieee, 0, 0x80, CONTENT_A)

    # a single light: its own scenes in group 0x0000 only
    cache.forget_scenes(0, [10, 11], lamp(1).ieee)
    assert cache.stored(lamp(1).ieee, 0, 10) is None
    assert cache.stored(lamp(2).ieee, 0, 10) == WHITE
    assert cache.stored(lamp(1).ieee, 0, 0x80) == CONTENT_A

    cache.forget_scenes(GROUP, [10, 11])
    assert cache.stored(lamp(1).ieee, GROUP, 10) is None
    assert cache.stored(lamp(2).ieee, GROUP, 10) is None
    assert cache.stored(lamp(2).ieee, 0, 10) == WHITE


async def test_remove_scenes_from_the_lamps_of_a_zone(caplog: pytest.LogCaptureFixture) -> None:
    transport, cache, engine = make_engine()
    for ieee in (lamp(1).ieee, lamp(2).ieee):
        cache.set_stored(ieee, GROUP, 11, WHITE)
        cache.set_stored(ieee, GROUP, 0x20, COLOR)
        cache.set_stored(ieee, 0, 0x80, CONTENT_A)
    transport.answers[lamp(2).ieee] = [STATUS_SUCCESS, None]

    await engine.async_remove(ZONE, {0x20, 11}, [lamp(1), lamp(2), RELAY])

    # on/off lights store none of them
    assert transport.requests == [
        (ieee, CMD_REMOVE_SCENE, remove_scene_payload(GROUP, scene_id))
        for ieee in (lamp(1).ieee, lamp(2).ieee)
        for scene_id in (11, 0x20)
    ]
    for ieee in (lamp(1).ieee, lamp(2).ieee):
        assert cache.stored(ieee, GROUP, 11) is None
        assert cache.stored(ieee, GROUP, 0x20) is None
        assert cache.stored(ieee, 0, 0x80) == CONTENT_A
    assert "light.lamp_02 did not answer the removal of scene 0x20 of zone 56722" in caplog.text
    assert "scene 0x0b" not in caplog.text

    # a single light stores them in group 0x0000
    transport.requests.clear()
    await engine.async_remove(LIGHT_ZONE, [0x20], [lamp(1)])
    assert transport.requests == [(lamp(1).ieee, CMD_REMOVE_SCENE, remove_scene_payload(0, 0x20))]


async def test_static_palette_start_recalls_the_stored_scene() -> None:
    transport, cache, engine = make_engine()
    transport.answers[lamp(2).ieee] = [None]
    contents = [(lamp(1), CONTENT_A), (lamp(2), CONTENT_B)]

    failed = await engine.async_start(
        ZONE, palette(), contents, speed=0.5, transition=5, dynamic=False
    )

    assert failed == [lamp(2)]
    assert cache.stored(lamp(1).ieee, 0, 0x80) == CONTENT_A
    assert transport.group_commands == [
        (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80, transition=5))
    ]
    assert transport.groupcasts == []
    assert transport.assumed == {lamp(1).ieee: CONTENT_A.level}

    # with a brightness, a Signify recall
    transport.assumed.clear()
    assert (
        await engine.async_start(
            ZONE, palette(), contents, speed=0.5, brightness=120, transition=8, dynamic=False
        )
        == []
    )
    assert transport.groupcasts == [
        (GROUP, hue_recall_payload(0, 0x80, brightness=120, transition=8))
    ]
    assert transport.assumed == {lamp(1).ieee: 120, lamp(2).ieee: 120}

    # Without groupcast, only the given lamp receives dynamic or static unicasts.
    transport.unicasts.clear()
    transport.commands.clear()
    transport.groupcasts.clear()
    transport.group_commands.clear()
    contents = [(lamp(1), CONTENT_A)]

    assert (
        await engine.async_start(
            ZONE, palette(), contents, speed=0.5, dynamic=True, groupcast=False
        )
        == []
    )
    assert transport.unicasts == [
        (lamp(1).ieee, dynamic_palette_payload(0, 0x80, [RED.xy, GREEN.xy, BLUE.xy], speed=0.5))
    ]

    transport.unicasts.clear()
    assert (
        await engine.async_start(
            ZONE, palette(), contents, speed=0.5, dynamic=False, groupcast=False
        )
        == []
    )
    assert transport.commands == [
        (lamp(1).ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80))
    ]
    assert transport.groupcasts == []
    assert transport.group_commands == []
    assert transport.unicasts == []


async def test_eviction_loops_and_release_preserves_unremoved_lamps() -> None:
    transport, cache, engine = make_engine()
    # lamp(1) stores palette a (0x80), lamp(2) stores palette b (0x81), lamp(3) also holds b
    await engine.async_start(OTHER_ZONE, palette("custom:a"), [(lamp(1), CONTENT_A)], speed=0.5)
    await engine.async_start(
        OTHER_ZONE, palette("custom:b"), [(lamp(2), CONTENT_A), (lamp(3), CONTENT_A)], speed=0.5
    )
    transport.requests.clear()

    # both lamps report full until their own victim is evicted (CMD_REMOVE_SCENE consumes an answer)
    transport.answers[lamp(1).ieee] = [
        STATUS_INSUFFICIENT_SPACE,
        STATUS_SUCCESS,  # CMD_REMOVE_SCENE for custom:a
        STATUS_SUCCESS,  # retry ADD succeeds
    ]
    transport.answers[lamp(2).ieee] = [
        STATUS_INSUFFICIENT_SPACE,
        STATUS_SUCCESS,  # CMD_REMOVE_SCENE for custom:a
        STATUS_INSUFFICIENT_SPACE,  # retry ADD still full until custom:b is evicted
        STATUS_SUCCESS,  # CMD_REMOVE_SCENE for custom:b
        STATUS_SUCCESS,  # second retry ADD succeeds
    ]
    failed = await engine.async_start(
        ZONE, palette("custom:c"), [(lamp(1), CONTENT_B), (lamp(2), CONTENT_B)], speed=0.5
    )
    assert failed == []
    assert cache.slot(OTHER_ZONE.zone_id, "custom:a") is None
    assert cache.slot(OTHER_ZONE.zone_id, "custom:b") is None
    # lamp(3) was not in ZONE, so its cached scene entry for 0x81 was not dropped
    assert cache.stored(lamp(1).ieee, 0, 0x80) is None
    assert cache.stored(lamp(2).ieee, 0, 0x81) is None
    assert cache.stored(lamp(3).ieee, 0, 0x81) == CONTENT_A


async def test_async_release_tolerates_concurrent_eviction() -> None:
    """B6: async_release skips slots evicted mid-loop without raising KeyError."""
    cache = SceneCache({}, Mock())

    class EvictingTransport(FakeTransport):
        evicted = False

        async def async_scene_request(
            self,
            target: Lamp,
            command_id: int,
            payload: bytes,
            *,
            manufacturer: int | None = None,
        ) -> int:
            if not self.evicted and command_id == CMD_REMOVE_SCENE:
                self.evicted = True
                cache.release(ZONE.zone_id, "custom:b")
            return await super().async_scene_request(
                target, command_id, payload, manufacturer=manufacturer
            )

    transport = EvictingTransport()
    engine = SceneEngine(transport, cache)
    for key in ("custom:a", "custom:b", "custom:c"):
        scene_id = cache.allocate(ZONE.zone_id, key)
        cache.set_stored(lamp(1).ieee, 0, scene_id, CONTENT_A)

    await engine.async_release(ZONE.zone_id, [lamp(1)])
    assert cache.slots(ZONE.zone_id) == {}
    assert [payload for _, cmd, payload in transport.requests if cmd == CMD_REMOVE_SCENE] == [
        remove_scene_payload(0, 0x80),
        remove_scene_payload(0, 0x82),
    ]


async def test_partial_unicast_transport_error_in_start_and_recall() -> None:
    """B7: partial unicast failures record failed lamps and skip assume_state/move_to_level."""
    transport, _, engine = make_engine()
    transport.unreachable.add(lamp(1).ieee)
    failed = await engine.async_start(
        ZONE,
        palette(),
        [(lamp(1), CONTENT_A), (lamp(2), CONTENT_B)],
        speed=0.5,
        groupcast=False,
    )
    assert failed == [lamp(1)]
    assert transport.assumed == {lamp(2).ieee: CONTENT_B.level}

    transport, cache, engine = make_engine()
    other2 = lamp(4, LampKind.COLOR_TEMP, signify=False, max_mireds=495)
    cache.set_stored(OTHER.ieee, GROUP, 12, WHITE)
    cache.set_stored(other2.ieee, GROUP, 12, WHITE)
    setter = Setter(transport)
    transport.unreachable.add(OTHER.ieee)
    await engine.async_recall(
        ZONE, 12, [(OTHER, WHITE), (other2, WHITE)], setter, brightness=100, groupcast=False
    )
    assert setter.calls == [(OTHER.ieee, replace(WHITE, level=100), 4, 0)]
    assert transport.commands == [
        (OTHER.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 12)),
        (other2.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 12)),
        (other2.ieee, CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, move_to_level_payload(100, 4)),
    ]


async def test_heterogeneous_lamp_brightness_without_transition_skips_unmapped_hue_lamp() -> None:
    transport, _, engine = make_engine()
    setter = Setter(transport)
    off_hue = StaticSceneContent(0, None, on=False)
    contents = [(lamp(1), COLOR), (lamp(2), WHITE), (lamp(3), off_hue)]

    failed = await engine.async_recall(
        ZONE,
        0x20,
        contents,
        setter,
        lamp_brightness={lamp(1).ieee: 100, lamp(2).ieee: 50},
        transition=None,
    )
    assert failed == []
    assert transport.groupcasts == []
    assert transport.group_commands == []
    assert transport.unicasts == [
        (lamp(1).ieee, hue_recall_payload(GROUP, 0x20, brightness=100)),
        (lamp(2).ieee, hue_recall_payload(GROUP, 0x20, brightness=50)),
    ]
    assert transport.commands == [
        (lamp(3).ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 0x20))
    ]


async def test_engine_guards_transitions_and_passes_transition_to_assume_state() -> None:
    transport, _, engine = make_engine()
    observed_guards: list[list[str] | None] = []

    def _spy(name: str, *, is_async: bool) -> None:
        orig = getattr(transport, name)
        if is_async:

            async def _wrapped(*args: object, **kwargs: object) -> object:
                observed_guards.append(transport.active_guard)
                return await orig(*args, **kwargs)
        else:

            def _wrapped(*args: object, **kwargs: object) -> object:  # type: ignore[misc]
                observed_guards.append(transport.active_guard)
                return orig(*args, **kwargs)

        setattr(transport, name, _wrapped)

    _spy("async_start_dynamic", is_async=True)
    _spy("async_group_command", is_async=True)
    _spy("assume_state", is_async=False)

    await engine.async_start(ZONE, palette(), [(lamp(1), CONTENT_A)], speed=0.5, transition=15)
    assert transport.guard_calls == [([lamp(1).ieee], 1.5)]
    assert transport.assumed_transitions == {lamp(1).ieee: 1.5}
    assert observed_guards == [[lamp(1).ieee], [lamp(1).ieee]]
    assert transport.active_guard is None

    observed_guards.clear()
    await engine.async_recall(
        ZONE, 11, [(lamp(1), WHITE), (RELAY, WHITE)], Setter(transport), transition=20
    )
    assert transport.guard_calls[-1] == ([lamp(1).ieee], 2.0)
    assert transport.assumed_transitions == {lamp(1).ieee: 2.0}
    assert observed_guards == [[lamp(1).ieee], [lamp(1).ieee]]
    assert transport.active_guard is None

    observed_guards.clear()
    await engine.async_start_effect(
        ZONE, [(lamp(1), b"\x01")], {lamp(1).ieee: 150}, transition=None
    )
    assert transport.guard_calls[-1] == ([lamp(1).ieee], 0.4)
    assert transport.assumed_transitions == {lamp(1).ieee: 0.4}
    assert observed_guards == [[lamp(1).ieee], [lamp(1).ieee]]
    assert transport.active_guard is None

    await engine.async_start_effect(ZONE, [(lamp(1), b"\x01")], {lamp(1).ieee: 150}, transition=25)
    assert transport.guard_calls[-1] == ([lamp(1).ieee], 2.5)
    assert transport.assumed_transitions == {lamp(1).ieee: 2.5}


async def test_cross_zone_eviction_skips_busy_zone_and_does_not_deadlock() -> None:
    """Concurrent cross-zone eviction skips locked peers and never deadlocks."""
    transport, cache, engine = make_engine()
    await engine.async_start(OTHER_ZONE, palette("custom:a"), [(lamp(1), CONTENT_A)], speed=0.5)
    await engine.async_start(ZONE, palette("custom:b"), [(lamp(2), CONTENT_A)], speed=0.5)
    transport.requests.clear()

    # Busy peer OTHER_ZONE holds its lock -> ZONE skips OTHER_ZONE's slot and evicts its own.
    transport.answers[lamp(1).ieee] = [STATUS_INSUFFICIENT_SPACE]
    async with engine._locks[OTHER_ZONE.zone_id]:
        failed = await asyncio.wait_for(
            engine.async_start(ZONE, palette("custom:c"), [(lamp(1), CONTENT_B)], speed=0.5),
            timeout=1.0,
        )
    assert failed == []
    assert cache.slot(OTHER_ZONE.zone_id, "custom:a") is not None
    assert cache.slot(ZONE.zone_id, "custom:b") is None

    # Free peer slot is evicted cleanly under its zone lock when no own slot remains.
    transport.answers[lamp(1).ieee] = [STATUS_INSUFFICIENT_SPACE, STATUS_SUCCESS, STATUS_SUCCESS]
    failed = await asyncio.wait_for(
        engine.async_start(ZONE, palette("custom:d"), [(lamp(1), CONTENT_B)], speed=0.5),
        timeout=1.0,
    )
    assert failed == []
    assert cache.slot(OTHER_ZONE.zone_id, "custom:a") is None


@pytest.mark.parametrize(
    "status",
    [
        STATUS_UNSUP_CLUSTER_COMMAND,
        STATUS_UNSUP_MANUF_CLUSTER_COMMAND,
        STATUS_INVALID_FIELD,
    ],
)
async def test_non_signify_enhanced_add_downgrades_to_standard_and_persists(status: int) -> None:
    transport, cache, engine = make_engine()
    setter = Setter(transport)
    transition_s = round(SCENE_TRANSITION / 10)
    transport.answers[OTHER.ieee] = [status, STATUS_SUCCESS, STATUS_SUCCESS]

    failed = await engine.async_recall(ZONE, 10, [(OTHER, WHITE)], setter)

    assert failed == []
    assert transport.requests == [
        (OTHER.ieee, CMD_ENHANCED_ADD_SCENE, add_empty_scene_payload(GROUP, 10, SCENE_TRANSITION)),
        (
            OTHER.ieee,
            CMD_ADD_SCENE,
            add_standard_empty_scene_payload(GROUP, 10, transition_s),
        ),
        (OTHER.ieee, CMD_STORE_SCENE, store_scene_payload(GROUP, 10)),
    ]
    assert setter.calls == [(OTHER.ieee, WHITE, 0, 2)]
    assert cache.scene_mode(OTHER.ieee) == "standard"
    assert cache.stored(OTHER.ieee, GROUP, 10) == WHITE

    # Persisted across reloads: subsequent recalls skip CMD_ENHANCED_ADD_SCENE.
    transport.clear()
    setter.calls.clear()
    reloaded = SceneEngine(transport, SceneCache(json.loads(json.dumps(cache.as_dict())), Mock()))
    assert await reloaded.async_recall(ZONE, 11, [(OTHER, WHITE)], setter) == []
    assert transport.requests == [
        (
            OTHER.ieee,
            CMD_ADD_SCENE,
            add_standard_empty_scene_payload(GROUP, 11, transition_s),
        ),
        (OTHER.ieee, CMD_STORE_SCENE, store_scene_payload(GROUP, 11)),
    ]


@pytest.mark.parametrize(
    ("answers", "expected_cmds"),
    [
        (
            [STATUS_UNSUP_CLUSTER_COMMAND, STATUS_UNSUP_CLUSTER_COMMAND],
            [CMD_ENHANCED_ADD_SCENE, CMD_ADD_SCENE],
        ),
        (
            [STATUS_UNSUPPORTED_CLUSTER],
            [CMD_ENHANCED_ADD_SCENE],
        ),
        (
            [STATUS_SUCCESS, STATUS_INVALID_FIELD],
            [CMD_ENHANCED_ADD_SCENE, CMD_STORE_SCENE],
        ),
        (
            [STATUS_SUCCESS, STATUS_UNSUP_CLUSTER_COMMAND],
            [CMD_ENHANCED_ADD_SCENE, CMD_STORE_SCENE],
        ),
    ],
    ids=[
        "add_scene_unsupported",
        "enhanced_unsupported_cluster",
        "store_invalid_field",
        "store_unsupported",
    ],
)
async def test_non_signify_downgrades_to_direct_and_skips_scenes(
    answers: list[int], expected_cmds: list[int]
) -> None:
    transport, cache, engine = make_engine()
    setter = Setter(transport)
    transport.answers[OTHER.ieee] = list(answers)

    failed = await engine.async_recall(ZONE, 10, [(OTHER, WHITE)], setter, brightness=120)

    assert failed == []
    assert [cmd for _, cmd, _ in transport.requests] == expected_cmds
    assert cache.scene_mode(OTHER.ieee) == "direct"
    assert cache.stored(OTHER.ieee, GROUP, 10) is None
    assert setter.calls[-1] == (
        OTHER.ieee,
        replace(WHITE, level=120),
        SCENE_TRANSITION,
        len(expected_cmds),
    )

    # Subsequent recalls skip SETTLE_TIME and Zigbee scene writes, going straight to set_lamp.
    transport.clear()
    setter.calls.clear()
    with patch(
        "custom_components.scenic_zha.engine.asyncio.sleep", new_callable=AsyncMock
    ) as sleep:
        failed = await engine.async_recall(
            ZONE, 11, [(lamp(1), WHITE), (OTHER, WHITE)], setter, brightness=150
        )
    assert failed == []
    sleep.assert_not_awaited()
    assert [ieee for ieee, _, _ in transport.requests] == [lamp(1).ieee]
    assert [ieee for ieee, _, _, _ in transport.commands] == []
    assert setter.calls == [(OTHER.ieee, replace(WHITE, level=150), SCENE_TRANSITION, 1)]

    # async_remove skips direct-mode lamps.
    transport.clear()
    await engine.async_remove(ZONE, [10, 11], [OTHER, lamp(1)])
    assert [ieee for ieee, _, _ in transport.requests] == [lamp(1).ieee, lamp(1).ieee]


async def test_non_signify_without_scenes_cluster_uses_direct_and_skips_remove() -> None:
    no_scenes = replace(OTHER, scenes_cluster=False)
    transport, cache, engine = make_engine()
    setter = Setter(transport)

    with patch(
        "custom_components.scenic_zha.engine.asyncio.sleep", new_callable=AsyncMock
    ) as sleep:
        failed = await engine.async_recall(ZONE, 10, [(no_scenes, WHITE)], setter, brightness=100)

    assert failed == []
    sleep.assert_not_awaited()
    assert transport.requests == []
    assert transport.commands == []
    assert transport.group_commands == []
    assert setter.calls == [(no_scenes.ieee, replace(WHITE, level=100), SCENE_TRANSITION, 0)]
    assert cache.scene_mode(no_scenes.ieee) is None

    await engine.async_remove(ZONE, [10, 11], [no_scenes])
    assert transport.requests == []


@pytest.mark.parametrize(
    ("initial_mode", "answers", "expected_mode"),
    [
        (None, [None], None),
        (None, [STATUS_INSUFFICIENT_SPACE], None),
        (None, [STATUS_UNSUP_CLUSTER_COMMAND, None], "standard"),
        (None, [STATUS_UNSUP_CLUSTER_COMMAND, STATUS_INSUFFICIENT_SPACE], "standard"),
        (None, [STATUS_SUCCESS, None], None),
        (None, [STATUS_SUCCESS, STATUS_INSUFFICIENT_SPACE], None),
        ("standard", [None], "standard"),
        ("standard", [STATUS_INSUFFICIENT_SPACE], "standard"),
        ("standard", [STATUS_SUCCESS, None], "standard"),
        ("standard", [STATUS_SUCCESS, STATUS_INSUFFICIENT_SPACE], "standard"),
    ],
)
async def test_transient_none_and_insufficient_space_never_set_direct_mode(
    initial_mode: str | None,
    answers: list[int | None],
    expected_mode: str | None,
) -> None:
    transport, cache, engine = make_engine()
    if initial_mode is not None:
        cache.set_scene_mode(OTHER.ieee, initial_mode)
    transport.answers[OTHER.ieee] = list(answers)

    await engine.async_recall(ZONE, 10, [(OTHER, WHITE)], Setter(transport))

    assert cache.scene_mode(OTHER.ieee) == expected_mode
    assert cache.scene_mode(OTHER.ieee) != "direct"


async def test_scene_limit_proactive_eviction_overwrite_and_clear() -> None:
    transport, cache, engine = make_engine()
    setter = Setter(transport)

    # 0x89 with stored_count == 0 never records scene_limit == 0.
    transport.answers[lamp(1).ieee] = [STATUS_INSUFFICIENT_SPACE]
    assert await engine.async_start(
        ZONE, palette("custom:a"), [(lamp(1), CONTENT_A)], speed=0.5, evict=False
    ) == [lamp(1)]
    assert cache.scene_limit(lamp(1).ieee) is None
    cache.record_scene_limit(lamp(1).ieee, 0)
    assert cache.scene_limit(lamp(1).ieee) is None

    # Store 2 palettes (0x80, 0x81); failing a 3rd without eviction records limit == 2.
    assert (
        await engine.async_start(ZONE, palette("custom:a"), [(lamp(1), CONTENT_A)], speed=0.5) == []
    )
    assert (
        await engine.async_start(ZONE, palette("custom:b"), [(lamp(1), CONTENT_A)], speed=0.5) == []
    )
    assert cache.stored_count(lamp(1).ieee) == 2

    transport.answers[lamp(1).ieee] = [STATUS_INSUFFICIENT_SPACE]
    assert await engine.async_start(
        ZONE, palette("custom:c"), [(lamp(1), CONTENT_A)], speed=0.5, evict=False
    ) == [lamp(1)]
    assert cache.scene_limit(lamp(1).ieee) == 2

    # In-place overwrite of an existing slot does NOT proactively evict when stored_count >= limit.
    transport.clear()
    assert (
        await engine.async_start(ZONE, palette("custom:a"), [(lamp(1), CONTENT_B)], speed=0.5) == []
    )
    assert [cmd for _, cmd, _ in transport.requests] == [CMD_ENHANCED_ADD_SCENE]
    assert cache.slot(ZONE.zone_id, "custom:b") == 0x81
    assert cache.stored(lamp(1).ieee, SCENE_GROUP, 0x81) == CONTENT_A

    # Standard/saved scenes never evict palette slots even when stored_count >= limit.
    transport.clear()
    transport.answers[lamp(1).ieee] = [STATUS_INSUFFICIENT_SPACE]
    await engine.async_recall(ZONE, 18, [(lamp(1), WHITE)], setter)
    assert [cmd for _, cmd, _ in transport.requests] == [CMD_ENHANCED_ADD_SCENE]
    assert cache.slot(ZONE.zone_id, "custom:a") == 0x80
    assert cache.slot(ZONE.zone_id, "custom:b") == 0x81

    # Subsequent new-slot palette write proactively evicts LRU palette slot (custom:b) first.
    transport.clear()
    assert (
        await engine.async_start(ZONE, palette("custom:d"), [(lamp(1), CONTENT_A)], speed=0.5) == []
    )
    assert [cmd for _, cmd, _ in transport.requests] == [
        CMD_REMOVE_SCENE,
        CMD_ENHANCED_ADD_SCENE,
    ]
    assert transport.requests[0][2] == remove_scene_payload(SCENE_GROUP, 0x81)
    assert cache.slot(ZONE.zone_id, "custom:b") is None
    assert cache.stored(lamp(1).ieee, SCENE_GROUP, 0x81) is None
    assert cache.scene_limit(lamp(1).ieee) == 2

    # clear_scene_limit_if_exceeded does not clear at == limit, clears once stored_count > limit.
    cache.clear_scene_limit_if_exceeded(lamp(1).ieee)
    assert cache.scene_limit(lamp(1).ieee) == 2

    await engine.async_recall(ZONE, 18, [(lamp(1), WHITE)], setter)
    assert cache.stored_count(lamp(1).ieee) == 3
    assert cache.scene_limit(lamp(1).ieee) is None


@pytest.mark.parametrize(
    "status",
    [
        STATUS_UNSUP_CLUSTER_COMMAND,
        STATUS_UNSUP_MANUF_CLUSTER_COMMAND,
        STATUS_UNSUPPORTED_CLUSTER,
        STATUS_INVALID_FIELD,
    ],
)
async def test_misreported_gradient_falls_back_to_xy_level_and_clears_flag(status: int) -> None:
    transport, cache, engine = make_engine()
    cache.set_gradient(lamp(1).ieee, gradient=True)
    content = GradientSceneContent(level=175, points=((0.6, 0.3), (0.2, 0.7)))
    expected_fallback = SceneContent.from_xy_level(content.points[0], content.level)
    assert expected_fallback.level == 175
    transport.answers[lamp(1).ieee] = [status, STATUS_SUCCESS]

    failed = await engine.async_start(ZONE, palette("custom:a"), [(lamp(1), content)], speed=0.5)

    assert failed == []
    assert cache.gradient(lamp(1).ieee) is False
    assert transport.signify_requests == [
        (
            lamp(1).ieee,
            CMD_ADD_HUE_SCENE,
            gradient_scene_payload(0, 0x80, content, SCENE_TRANSITION),
        )
    ]
    assert transport.requests == [
        (
            lamp(1).ieee,
            CMD_ENHANCED_ADD_SCENE,
            add_scene_payload(0, 0x80, expected_fallback, SCENE_TRANSITION),
        )
    ]
    assert cache.stored(lamp(1).ieee, SCENE_GROUP, 0x80) == expected_fallback

    # Subsequent gradient writes bypass CMD_ADD_HUE_SCENE directly.
    transport.clear()
    next_content = GradientSceneContent(level=123, points=((0.3, 0.4), (0.2, 0.7)))
    next_fallback = SceneContent.from_xy_level(next_content.points[0], next_content.level)
    assert (
        await engine.async_start(ZONE, palette("custom:b"), [(lamp(1), next_content)], speed=0.5)
        == []
    )
    assert transport.signify_requests == []
    assert transport.requests == [
        (
            lamp(1).ieee,
            CMD_ENHANCED_ADD_SCENE,
            add_scene_payload(0, 0x81, next_fallback, SCENE_TRANSITION),
        )
    ]


def test_cache_capabilities_serialization_stats_and_forget() -> None:
    save = Mock()
    cache = SceneCache({}, save)

    # Empty scene_mode and scene_limits are omitted from as_dict().
    assert "scene_mode" not in cache.as_dict()
    assert "scene_limits" not in cache.as_dict()
    assert cache.stats() == {
        "lamps": 0,
        "stored_scenes": 0,
        "gradient_lamps": 0,
        "standard_add_lamps": 0,
        "direct_fallback_lamps": 0,
        "limited_table_lamps": 0,
    }

    cache.set_stored(lamp(1).ieee, GROUP, 10, WHITE)
    cache.set_gradient(lamp(1).ieee, gradient=True)
    cache.set_scene_mode(lamp(1).ieee, "standard")
    cache.set_scene_mode(lamp(2).ieee, "direct")
    cache.set_scene_mode(lamp(3).ieee, "standard")
    cache.record_scene_limit(lamp(2).ieee, 4)
    cache.record_scene_limit(lamp(3).ieee, 8)
    # record_scene_limit keeps the lower positive limit and ignores non-positive values.
    cache.record_scene_limit(lamp(2).ieee, 6)
    cache.record_scene_limit(lamp(2).ieee, 0)
    assert cache.scene_limit(lamp(2).ieee) == 4

    data = cache.as_dict()
    assert data["scene_mode"] == {
        lamp(1).ieee: "standard",
        lamp(2).ieee: "direct",
        lamp(3).ieee: "standard",
    }
    assert data["scene_limits"] == {lamp(2).ieee: 4, lamp(3).ieee: 8}
    assert cache.stats() == {
        "lamps": 1,
        "stored_scenes": 1,
        "gradient_lamps": 1,
        "standard_add_lamps": 2,
        "direct_fallback_lamps": 1,
        "limited_table_lamps": 2,
    }

    restored = SceneCache(json.loads(json.dumps(data)), Mock())
    assert restored.stats() == cache.stats()
    assert restored.scene_mode(lamp(2).ieee) == "direct"
    assert restored.scene_limit(lamp(3).ieee) == 8

    # forget_capabilities clears scene_mode and scene_limits, keeping stored scenes and gradient.
    cache.forget_capabilities([lamp(1).ieee, lamp(2).ieee])
    assert cache.scene_mode(lamp(1).ieee) is None
    assert cache.scene_mode(lamp(2).ieee) is None
    assert cache.scene_limit(lamp(2).ieee) is None
    assert cache.stored(lamp(1).ieee, GROUP, 10) == WHITE
    assert cache.gradient(lamp(1).ieee) is True
    assert cache.scene_mode(lamp(3).ieee) == "standard"
    assert cache.scene_limit(lamp(3).ieee) == 8

    # forget_lamp clears scene_mode and scene_limits as well as scenes/gradient.
    cache.forget_lamp(lamp(3).ieee)
    assert cache.scene_mode(lamp(3).ieee) is None
    assert cache.scene_limit(lamp(3).ieee) is None
    assert "scene_mode" not in cache.as_dict()
    assert "scene_limits" not in cache.as_dict()
    assert cache.stats() == {
        "lamps": 1,
        "stored_scenes": 1,
        "gradient_lamps": 1,
        "standard_add_lamps": 0,
        "direct_fallback_lamps": 0,
        "limited_table_lamps": 0,
    }
