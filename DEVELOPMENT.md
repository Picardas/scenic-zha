# Development

How the integration works, for contributors. Usage is in the [README](README.md).

## How Hue starts a dynamic scene

Hue colour lamps start a palette via a Signify manufacturer-specific Scenes command (manufacturer `0x100B`,
command `0x00`) naming a stored scene, the palette colours, speed, and optional brightness/transition. Each
lamp applies the stored scene first, then animates starting at the palette colour nearest its stored colour:

- The referenced scene must exist in the lamp or the command is ignored.
- Lamps storing the same colour start in sync; different colours spread the palette across the room.

Gradient lamps (e.g. Signe) use the same command, with a stored scene holding up to five gradient colours and
a style via Signify Scenes command `0x02`.

## Concepts

- **Smart scene**: a 24-hour schedule (`SmartSceneSchedule`) of fixed local clock and solar (`sunrise`/`sunset`
  + offset) slots (`SmartSceneSlot`). Three built-ins ship in `SMART_SCENES` (`natural_light`, `golden_hours`,
  `natures_colours`). `ZoneConfig.smart_scenes` defaults empty in the dataclass and is omitted when empty;
  `_sync_rooms` initializes new rooms with `DEFAULT_ZONE_SCENES` (below). Custom 24hr scenes live in
  `.storage/scenic_zha` under `smart_scenes`.
- **Standard scene**: one of the ten Hue white presets (`STANDARD_SCENE_KEYS`: `dimmed`, `relax`, `read`,
  `bright`, `nightlight`, `concentrate`, `energize`, `rest`, `cool_bright`, `daylight_bright`) with fixed
  brightness and colour temperature (plus CIE xy for `nightlight` and `rest` on colour lamps).
- **Palette** (dynamic scene in the UI): CIE xy stops with brightness, speed, and optional colour temperature
  for white-only lamps. Built-in (`palettes.json`) or custom (`palettes` in `.storage/scenic_zha`).
- **Saved scene**: captured state of a zone's lamps stored in entry options (`captured_scenes`).
- **Hue effect**: one of the ten native `0xFC03` firmware effects (`EFFECT_KEYS`: `candle`, `fire`, `glisten`,
  `sparkle`, `underwater`, `cosmos`, `sunbeam`, `enchant`, `prism`, `opal`), each with 1–4 Bridge-captured
  colour presets (`BUILTIN_EFFECT_SCENES`, keyed `<base>` for preset 1 and `<base>:<n>` for `2..N`). Shared
  custom effects (`effect:<ulid>`) live in `.storage/scenic_zha` under `custom_effects`.
- **Zone** (room): discovered from ZHA, never created manually. Either a ZHA group with a light group entity
  (id = group id, groupcast) or a standalone light in no room group (id = IEEE, unicast, no clusters).
- **Cluster**: lamps in a zone that share a start colour (e.g. a pair flanking a door); every other lamp is
  its own cluster.

## Layout

```
custom_components/scenic_zha/
  __init__.py         setup, unload, entry removal, room and scene-loss listeners
  const.py            domain, config/storage keys, service/signal names, palette/effect limits
  manifest.json       integration metadata, dependencies, version
  services.yaml       service schemas for activate, activate_scene, rewrite_scenes
  palettes.json       133 built-in Hue palettes (read once, never written to storage)
  translations/       en.json and nl.json (must share identical key sets)
  icons.json          entity and service icon mappings
  brand/              integration icon assets
  protocol.py         ZCL frame encoding, stdlib-only
  models.py           data models and constants, stdlib-only
  schedule.py         pure 24hr schedule math (DST, solar clamping, lead-in); imports only .models
  engine.py           start colours, scene cache, palette/effect/standard/saved dispatch; imports .protocol/.models
  zha_compat.py       guarded adapter isolating private ZHA Light internals and runtime compat probes
  zigbee.py           ZHA/zigpy access: rooms, plugs, capabilities, raw frame transport
  builtin.py          built-in smart/standard scenes, Hue effects, palettes.json loader, categories
  library.py          pure overlay helpers, public parse_* functions, scene ordering, labels, merge_rooms
  preview.py          live palette/effect previewing with owner-scoped snapshot restore
  smart_scenes.py     runtime 24hr scheduler: UTC timers, deferred restore catch-up, power recovery
  tracker.py          active-scene tracking (events, service calls, grace period) and FadePoller
  health.py           LampHealthTracker: runtime unresponsive lamps and ZDO/state recovery
  dispatcher.py       SceneDispatcher and pure dispatch/brightness helpers; zero imports from manager
  lamp_scenes.py      LampSceneController: Own Scenes, targeted unicast starts, single-lamp effects
  scene_editor.py     SceneEditor: custom CRUD, built-in overrides, zone scene offerings/resets
  storage.py          ScenicStore: .storage/scenic_zha persistence, serialization, zone records
  catalog.py          SceneCatalog: scene kind/key/name resolution, override lookups, ordering
  activation.py       ActivationCoordinator: zone locks, dispatch hooks, mirroring, tracker sync
  manager.py          lifecycle/wiring facade over storage, catalog, activation; never imports .dashboard*
  config_flow.py      setup and Configure options flow
  diagnostics.py      redacted Home Assistant diagnostics (compat probes, zone/cache/library counts)
  issues.py           HA-native non-fixable Repairs sync and compat degradation listeners
  scene.py            scene entity per offered smart/standard/saved scene, effect preset, and palette
  select.py           per-zone select entity with blueprint/state metadata attributes
  sensor.py           diagnostic enums (sensor.scenic_zha_scenes, sensor.scenic_zha_library, sensor.scenic_zha_health)
  switch.py           per-zone dynamic playback switch
  routine_summaries.py  compact dashboard routine summaries and shared config-parsing helpers
  routines.py         reads labelled automations/scripts and standalone plugs, switches, scene_users, format_entity_list_label
  services.py         activate, activate_scene, rewrite_scenes
  dashboard_store.py  stdlib-only store normalization (layouts, orders) and scan_scene_images
  dashboard_state.py  dashboard state, async scene-image refresh (5 s cooldown), registry/routine listeners
  dashboard_payloads.py  thin raw config/library/subscribe payloads and umbrella detection (no swatches/scene icons)
  dashboard_ws.py     shared WS error codes, probatio schemas, auth/target helpers, forward sRGB D65 rgb_to_xy, manager decorators
  dashboard_editor.py 12 WS commands for scene editing, custom CRUD, and live preview
  dashboard.py        static frontend registration, subscriptions, 15 core/layout/lamp WS commands (27 total)
  frontend/           scenic-zha-loader.js (ES module) and committed esbuild bundle scenic-zha.js
frontend/
  build.mjs           esbuild bundler (frontend/src/index.ts -> custom_components/scenic_zha/frontend/scenic-zha.js, production)
  src/                31 acyclic strict erasable TypeScript + Lit 3 modules authoring the Lights dashboard (zero build for HACS users)
blueprints/automation/scenic_zha/
  dimmer_switch.yaml, tap_dial.yaml, detached_switch.yaml, bound_switch_sync.yaml, wake_up.yaml,
  evening_lights.yaml, coming_home.yaml, bedtime.yaml, nightlight.yaml, leaving_home.yaml, away.yaml
tools/
  scene_images.py     standalone PEP-723 CLI (fetch, convert, status) for 512×320 WebP scene tiles
```

Layering rules: `protocol.py`, `models.py`, and `dashboard_store.py` are stdlib-only; `schedule.py` imports
only `.models`; `zha_compat.py` isolates private ZHA `Light` accesses with zero imports from `manager` or
`.dashboard*`; `library.py` holds pure built-in overlay helpers (`apply_*_settings`, `builtin_settings_map`,
`builtin_override_map`, `effect_signature`, `strip_zone_non_name_override`, `drop_zone_attr_key`,
`zone_stored_scene_ids`) and public `parse_*` loaders; `routine_summaries.py` sits below `routines.py`
(importing `routines` only under `TYPE_CHECKING`); `dispatcher.py`, `storage.py`, and `catalog.py` have
zero imports from `manager.py`; `activation.py` imports `manager` only under `TYPE_CHECKING`;
`manager.py` never imports `.dashboard*`; `dashboard_payloads.py` -> `dashboard_ws.py` ->
`dashboard_editor.py` -> `dashboard.py` form a strictly acyclic chain importing `manager` only under
`TYPE_CHECKING`; `health.py` (`LampHealthTracker`) tracks runtime unresponsive lamps and ZDO/state recovery
outside `manager.py`; `diagnostics.py` and `issues.py` sit at the top integration layer alongside
`__init__.py` (lower modules `zha_compat.py`, `dashboard.py`, and `routines.py` expose listener callbacks
and never import `issues.py`).

## Rooms

`zigbee.async_find_rooms` discovers each ZHA group with a light group entity (≥ 2 lights) and each light in
no room group. A group holding all lights of another room group (or every ZHA light) is an umbrella (Whole
House); lights only in it become single-light rooms. `ScenicZhaManager._sync_rooms` merges discoveries via
`merge_rooms`: existing rooms keep their data, rooms in `known` (present in ZHA but whose HA entity is still
loading) are preserved, and unknown/removed rooms are dropped with their saved scenes. Newly discovered rooms
are initialized with `default_zone_scenes()` (`DEFAULT_ZONE_SCENES`: `natural_light` plus `cool_bright`,
`read`, `concentrate`, `energize`, `relax`, `rest`, `nightlight`), and when custom `CONF_DEFAULT_SCENES` is
configured, `_seed_default_layouts` seeds the room's dashboard layout order.

`async_listen_room_changes` watches ZHA group/device events, light add/remove/area changes, and switch
create/remove/`disabled_by` changes. After a 5 s debounce, `async_check_rooms` reloads the entry if the room
set changed, or increments `config_revision` and pushes `SIGNAL_DASHBOARD_UPDATED` without reloading when only
lamp or plug membership changed. `zigbee.async_zone_plugs` picks up deduplicated ZHA `Switch` plugs for
single-light zones from any ZHA group whose sole `BaseLight` member is that light.

## Entities

Each zone exposes a select entity, a **Dynamic playback** switch, and one scene entity per offered scene on
the group or single-light device. `ordered_zone_scenes` (`library.py`) orders them as: built-in smart
(`SMART_SCENE_KEYS`), custom smart by name, standard (`STANDARD_SCENES`), saved (`zone.captured_scenes`),
built-in effects (`BUILTIN_EFFECT_KEYS`, including `base:2..N`), custom effects by name, and palettes by
label. `available_scene_options` uses the same order without saved scenes. Clashing labels (case-insensitive)
get their kind appended (e.g. `Evening (saved)`). Removed scenes are deleted from the entity registry.

- **`scene.turn_on`**: always animates dynamic palettes (`dynamic=True` default, independent of the playback
  switch) and turns the switch on. Normal effect activations send `_STATE_EFFECT_SPEED` (`0x0080`) using
  explicit `speed`, per-zone `ZoneConfig.effect_settings` / custom `EffectScene.speed`, or
  `DEFAULT_EFFECT_SPEED = 0.5` (`0x80`). Built-in effect presets `2..N` are separate `scene.*` entities
  (`candle:2`, etc.); `scenic_zha.activate` also accepts `color_preset` (`1..4`, rejected on custom effects
  with `invalid_color_preset`), `brightness`, `brightness_scale`, `transition`, `speed`, and `dynamic`.
- **`ZoneScene` (`scene.py`)**: exposes unrecorded `scene_key` for direct inspection.
- **`ZoneSceneSelect` (`select.py`)**: exposes read-only `light_entity_id`, `scene_key`, `active_scene`,
  `previous_option`, `smart_scene_slot`, and unrecorded `lamp_entity_ids` / `lamp_scenes` /
  `scene_entities` / `scene_entities_by_name` maps (omitting disabled entities), refreshed via
  `SIGNAL_ZONE_LAMPS_UPDATED`, and `entity_registry_updated` scoped to the
  zone's own scene and light entities.
- **`ZoneDynamicSwitch` (`switch.py`)**: on unless `manager.is_paused` (palette of ≥ 2 colours with
  `ZoneStateRecord.dynamic` False; persisted in storage, no `RestoreEntity`). `async_set_playing` re-applies
  running palettes statically or dynamically (unicasting when only some dynamic lamps are on).

## Built-in palettes

`palettes.json` holds 133 Hue gallery palettes (44 Bridge-captured + 89 from
[hass-scene_presets](https://github.com/Hypfer/hass-scene_presets), Apache-2.0): id, English name, CIE xy +
brightness stops, speed, and optional CT for white-only lamps. Display names come from `translations/*.json`
(`entity.scene.<palette id>.name`), checked by tests. The file is read once and never written to storage.

## Activating a palette

1. `zigbee` classifies available zone lights: Signify colour lamps with `0xFC03` on the light endpoint are
   `dynamic`; others are colour, colour temperature, plain, or on/off.
2. `engine.assign_targets` assigns each colour cluster the next palette stop (CT/plain/on-off clusters do not
   advance stops) and gives gradient lamps (attribute `0x0001`, bit `0x08` on `0xFC03`) the first five stops.
3. For dynamic lamps, `SceneEngine` lazily stores the palette scene in group `0x0000` (unicast Enhanced Add
   Scene, or Signify `0x02` for gradients) only when unknown or changed. With `dynamic=True`, it sends the
   Signify dynamic command once to the zone group (or unicast for single-light zones). With `dynamic=False`,
   it recalls statically via `Recall Scene`, or `hue_recall_payload` when a brightness override is given (or a
   transition for ZLL lamps, which ignore ZCL rev 7 Recall Scene transitions).
4. Non-dynamic lights (and dynamic lamps that failed to store) get `light.turn_on` with their start colour or
   the palette's CT.

Brightness percentages map to Zigbee levels via `1 + floor(percent * 253 / 100 + 0.5)`. Home Assistant
`light.turn_on` clamps brightness to `MIN_LIGHT_TURN_ON_BRIGHTNESS = 2` (level `1` sends Move to Level with
On/Off, shutting Hue `LCA008` lamps off); raw Zigbee frames keep level `1`.

## Activation lifecycle

Every start passes through `ScenicZhaManager.async_activate_locked` under the zone lock: resolve key to
`SceneKind`, dispatch, record state, and send `SIGNAL_ZONE_ACTIVATED` with the start context. Owned starts
(e.g. smart-scene slots) pass `owner_key`/`owner_kind` and optional `emit_activated=False`. Dispatches return
`ActivationOutcome` (`engine.py`) with start states, animating lamps, store-fallback lamps, and expected
levels.

Zone state lives in `ZoneStateRecord` (`models.py`: active key/kind, `dynamic`, `previous_key`, `speed`,
`brightness`, timestamp, `smart_slot_scene`; no `ActivationSource` or `ZoneActiveState.key`). Non-default
records persist under `zones` at storage minor version 2; deleted zones are dropped on load. On setup,
`async_restore` drops missing scenes and fills missing kinds without sending Zigbee frames. `async_shutdown`
waits up to `SHUTDOWN_DRAIN` (10 s) for in-flight starts, then marks the manager closed so late tasks cannot
start, arm timers, or save.

## Active scene tracking

`ZoneStateTracker` (`tracker.py`) clears a zone via `async_clear_zone` (`SIGNAL_ZONE_CLEARED`) when it stops
showing its scene:

- **In-flight & grace.** `_before_dispatch` marks the zone (and mirrored inner zones) in flight by context
  id; `_after_dispatch` clears overlapping zones (except nested zones keeping the scene via `keep`), records
  expected on/animating/colour state, and ignores colour reports for `transition (0.4 s default) + 3.0 s`
  (`GRACE_MARGIN_SECONDS`). Unknown keys raise `KeyError` before dispatch.
- **Light service calls.** One `call_service` listener (attached only while watching a zone) catches
  `light.turn_on`/`light.toggle` calls setting colour, CT, white, profile, or effect (skipping already-on
  entities on toggle, and matching entity/device/area/floor/label targets). Only the exact in-flight start
  context is ignored.
- **Lamp states.** Off transitions count immediately: the zone clears once `zone_is_definitely_off` (≥ 1
  expected lamp off and none on). Colour changes count after grace between two `on` states when mode, CT, or
  xy changes. Dynamic lamps clear only when dropping from colour to CT. CT tolerance is `max(15, 3%)`
  (`MIRED_TOLERANCE = 15`, `MIRED_RELATIVE_TOLERANCE = 0.03`). The first reported xy is adopted as baseline
  (handling gamut clamping) and then allowed `XY_TOLERANCE = 0.02`; CT where colour is expected clears
  immediately.
- **Restart & remotes.** `async_restore` re-arms tracking from scene definitions (clearing zones already
  all-off, leaving xy baselines un-adopted). Remotes bound directly to lamps are observed only through state
  reports.

## Smart scenes

`schedule.py` (imports only `.models`) resolves `SmartSceneSchedule` over a 3-day local timeline: fixed
times pick `fold=0` on fall-back DST folds and snap to the transition instant on spring-forward gaps; solar
slots apply `offset_minutes`, skip polar `None` results, and clamp bidirectionally to neighboring fixed
slots; exact UTC collisions drop the earlier slot. Each boundary leads by `min(transition, prev_gap_seconds)`.

`SmartSceneRunner` (`smart_scenes.py`) schedules UTC boundaries via `async_track_point_in_utc_time` and
`get_astral_event_date`. Slots may only target `STANDARD | PALETTE` scenes; palette slots always recall
statically (`dynamic=False`). Activation applies the current slot (`emit_activated=True`), arms the next
boundary, and emits `SIGNAL_SMART_SCENE_SLOT`. Boundary ticks run with `brightness=None`, `transition=lead`,
and `emit_activated=False`, skipping failed/missing slots without stopping the schedule. A lamp's Own Scene
uses `start_lamp`/`stop_lamp` for per-IEEE unicast timers. Non-smart activations or `async_clear_zone` stop
the zone's timer; failed replacements leave it running. On restore, `restore_zone` sends zero Zigbee frames
synchronously and schedules a cancelable deferred catch-up (`async_call_later(..., 0, ...)`) when the stored
`smart_slot_scene` is stale. Delete guards (`scene_in_use`) protect palettes used by custom 24hr scenes, and
`zone_stored_scene_ids` retains referenced standard scenes in lamps.

For power recovery on active smart-scene zones, `SmartSceneRunner` watches ZDO `device_announce` events and
`unavailable -> on` transitions (ignoring `ATTR_RESTORED` on ZHA reload), synchronously calling
`suppress_lamp` (`5 s`, keeping off detection active), debouncing `10 s` per `(zone_id, ieee)`, and running
`async_catchup_lamp_locked` (unicast `async_start_single_lamp` / `async_recall_single_lamp` / `light.turn_on`,
`1 s` transition, then `check_zone_off`). One retry runs after `3 s` outside the lock; a second failure calls
`clear_lamp_expectation`. `stop_zone` and `async_stop` tear down all timers, listeners, and in-flight tasks.

## Native Hue effects

Signify lamps with `0xFC03` play firmware effects via manufacturer command `0x00` (`0x100B`): 16-bit flags
bitmap followed by on (`0x0001`), brightness (`0x0002`, `1..254`), mired CT (`0x0004`), scaled CIE xy
(`0x0008`), fade in 1/10 s (`0x0010`), effect id (`0x0020`), and speed (`0x0080`, `0..255`). Normal
activations always send `_STATE_EFFECT_SPEED` (`0x0080`), resolving explicit `speed`, then
`ZoneConfig.effect_settings` or custom `EffectScene.speed`, then `HueEffect.default_speed`
(`DEFAULT_EFFECT_SPEED = 0.5`, encoded as `0x80`); low-level `hue_effect_payload(..., speed=None)` still omits
it. CT-only Hue lamps receive `mireds` presets and omit colour on xy-only presets; plain Hue lamps omit
colour. Group zones with identical payloads send one groupcast; otherwise unicasts. Lamps without `0xFC03`
fall back to `light.turn_on`.

`effect_lamps` (and `effect_bases`) track active effect lamps per IEEE in storage. Before dispatching another
scene, `_before_dispatch` sends a best-effort stop unicast (`EFFECT_NONE = 0x00`); failed stops are logged and
untracked so switches never block. Validation happens before `_before_dispatch`. On overlapping lamps,
`_after_dispatch` mirrors the start into inner zones that offer the scene (`_nested_zones`, `_mirror_start`,
tracker `keep`), and only the outermost zone showing a 24hr scene holds its timer (`_sync_smart_timers`),
handing it back to inner rooms if the outer zone clears. Per-zone overrides (`ZoneConfig.*_settings`) are
pruned when built-ins are removed and updated live via `scenic_zha/save_zone_scene`.

## Standard and saved scenes

Standard scenes use fixed ZCL scene ids `10`–`19` under the zone's group (`0x0000` for single lights). Recall
is a groupcast (or unicast), followed by Move to Level when brightness is given. Signify lamps with `0xFC03`
receive brightness (and ZLL transitions) in one step via `hue_recall_payload`, while non-Signify lamps get
unicast recalls so Hue lamps aren't hit twice. Writes happen lazily: Signify lamps take Enhanced Add Scene
(13-byte colour set with x=y=0 for CT scenes, 4-byte xy for `nightlight`/`rest`, Planckian xy for CT-only
Hue lamps); other lamps get empty Enhanced Add Scene + `light.turn_on` + `Store Scene` after 1 s; on/off
relays store nothing and switch on at 100 % scenes / off otherwise. Full scene tables skip with a warning
(no eviction) and fall back to `light.turn_on`.

**Lamp correction:** `corrections` in entry options maps lamp IEEE to its warmest real white `W` (Kelvin,
read live without reload). Standard-scene CT `m` above pivot `P = 300` mired maps to
`min(M, P + (m - P) * (M - P) / (W - P))` (where `M` is `max_mireds`); `m <= P` and xy scenes are unchanged.

**Saved scenes:** captured HA lamp states (`captured_scenes` option) use ZCL ids `0x20`–`0x7F` under the zone
group (`0x0000` for single lights), without lamp correction. Replacing keeps the scene id and rewrites lazily.
Removed standard/saved scenes are deleted via Remove Scene when saved. Ids `0`–`9` are reserved for bound
switches.

## Scene slots and the cache

Palette scenes lazily claim ids `0x80`–`0xFE` in group `0x0000` (global across zones; LRU-reused when full).
`.storage/scenic_zha` stores `palettes` (custom only), `scenes` (lamp IEEE → `<decimal group>:<id>` → stored
content), `gradients`, `zones` (non-default `ZoneStateRecord`s), `smart_scenes`, `custom_effects`,
`builtin_overrides`, `effect_lamps`, `effect_bases`, `lamp_scenes`, and `dashboard`, plus optional
`scene_mode` and `scene_limits` (omitted when empty). On a full scene table (or proactively on new slots
that would exceed a known `scene_limits` cap), the zone's LRU palette slot is evicted and the write retried
once. The cache clears on ZHA rejoin/removal (and per-group on leave); `async_rewrite_zone`
(`rewrite_scenes`) also calls `forget_capabilities` for the zone's lamps so capability fallbacks re-probe.

**Multi-vendor Zigbee resilience (`protocol.py` / `engine.py` / `models.py`):**
- `Lamp.scenes_cluster` (`models.py`) gates ZCL Scenes usage (`zigbee.py` checks `0x0005` on the endpoint);
  lamps without it skip scene storage/recall and use direct `light.turn_on` fallback.
- For non-Signify lamps, `engine.py` downgrades scene writes through `CMD_ENHANCED_ADD_SCENE` ->
  whole-second `CMD_ADD_SCENE` (`"standard"` mode in `protocol.py`) -> `"direct"` fallback (`scene_mode`),
  while unsupported Signify gradient writes fall back once via `SceneContent.from_xy_level`.
- Redacted capability counts (`standard_add_lamps`, `direct_fallback_lamps`, `limited_table_lamps`) are
  exposed in `diagnostics.py` and `sensor.scenic_zha_health`.

## Design choices

- **Raw frames via ZHA's zigpy application.** Signify's dynamic (`0x00`) and gradient (`0x02`) commands reuse
  Add Scene / Remove Scene ids, so frames are built in `protocol.py` and sent raw through the zigpy endpoint
  (unicasts) or group (groupcast) with retry on send failure.
- **Unconfirmed groupcasts are checked.** Lamps do not answer a groupcast; the radio only hears other
  devices repeat it. When a groupcast takes at least `GROUPCAST_CONFIRM_TIME` (1 s) to send instead of a
  fraction of one, one lamp expected to be on is read once (`OnOff.on_off`, `retries=0`), and the command
  is sent again (up to `SEND_RETRIES` times) while that lamp stays off.
- **No polling (except ZLL long fades).** Tracking is event-driven, and newly started lamps show on at their
  scene level immediately since lamps can report up to 15 min late. For transitions ≥ 30 s on ZLL dimmable
  lamps, `FadePoller` (`tracker.py`) reads `LevelControl.current_level` sequentially (`retries=0`, at `+2 s`,
  every `15–60 s`, and `T + 2 s`), stopping on off/unavailable/error, manual call, scene change, stall, or unload.
- **No Hue bridge needed.** Everything ships locally.

## Lights dashboard

The Lights dashboard is authored as 31 strict erasable TypeScript + Lit 3 modules under `frontend/src/`
(`tsconfig.json`: `strict`, `erasableSyntaxOnly`, `verbatimModuleSyntax`, `allowImportingTsExtensions`; Lit
elements use `static override properties` with `declare` fields initialized in constructors, no decorators)
and bundled with `conditions: ["production"]` into the committed classic IIFE
`custom_components/scenic_zha/frontend/scenic-zha.js` via `npm run build:frontend` (dev/CI only; HACS installs
require zero build). `dashboard.py` registers `scenic-zha-loader.js` and `scenic-zha.js` with a content-hash
`?v=` query string on entry setup and removes them on unload.
14 pure zero-`lit` core/math modules (`constants.ts`, `colors.ts`, `state.ts`, `images.ts`, `offline.ts`,
`library.ts`, `store.ts`, `ha-integration.ts`, `ui.ts`, `i18n.ts` for `en`/`nl` localization,
`light-bar-math.ts`, `light-picker-math.ts`, `routines-logic.ts`, `add-scene-logic.ts`) stay separated from
Lit components (`types.ts`, `styles.ts`, `base-card.ts`, `light-tile.ts`, `room-tile.ts`,
`light-picker-panels.ts`, etc.).
`ScenicZhaStrategy` (`ll-strategy-dashboard-scenic-zha`, `custom:scenic-zha`) sets
`static registryDependencies: string[] = []` and renders one `custom:scenic-zha-app` panel backed by
`scenic_zha/config`.

**Elements (14 registered in `frontend/src/index.ts` -> `scenic-zha.js`):**
- `ll-strategy-dashboard-scenic-zha` (`ScenicZhaStrategy`): dashboard strategy entry point.
- `scenic-zha-app` (`ScenicZhaApp`): room overview beside the open room (single pane on phones) with
  admin-only inline Edit pencil (`HEAD_PEN_CSS`, morphing to a Done pill) for drag-and-drop room ordering.
- `scenic-zha-room-tile` (`ScenicZhaRoomTile`, `room-tile.ts`): overview room card extending
  `ScenicZhaLightBar` (toggle icon, open room, proportional dimmer).
- `scenic-zha-room` (`ScenicZhaRoom`): header bar (`scenic-zha-light-bar` using `light-bar-math.ts` /
  `scaleBrightnessProportional` water-filling dimmer), `SceneStrip` (≤ 2 rows, drag-reorder in Manage,
  `.scene-actions` below with **Scene gallery** and **+**), Lights row, Accessories row (`.sw` remote cards +
  plugs; `stripSizes()` returns `{ cw, rh }`), and Automations (native toggles / `.run-btn`, drag-reorder saved
  via shared cross-room `scenic_zha/set_automation_order`).
- `scenic-zha-light-bar` (`ScenicZhaLightBar`): zone or lamp water-filling dimmer bar.
- `scenic-zha-light-tile` (`ScenicZhaLightTile`, `light-tile.ts`): lamp or plug card; bubble toggles, vertical
  drag dims lights, card tap opens `scenic-zha-light-picker` (or HA `more-info` for plugs).
- `scenic-zha-scene-tile` (`ScenicZhaSceneTile`): circular medallion (image or generated wash; dynamic
  pause/play overlay uses `dynamic_switch_entity_id` for rooms or `set_playing` for single lamps).
- `scenic-zha-routine` (`ScenicZhaRoutine`): modal sheet for a labelled automation/script with native helper
  controls (`routines-logic.ts`), Last ran, and admin editor link.
- `scenic-zha-light-card` (`ScenicZhaLightCard`) & `scenic-zha-light-card-editor` (`ScenicZhaLightCardEditor`):
  embeddable single-room card (`embedded: true`) and its Lovelace card editor.
- `scenic-zha-sheet` (`ScenicZhaSheet`, `openSheet`, `confirmAction`): modal/bottom sheet hosting:
  - `scenic-zha-add-scene` (`ScenicZhaAddScene`, `add-scene-logic.ts`): Add a scene flow (`hub`, `gallery`,
    `effects`).
  - `scenic-zha-light-picker` (`ScenicZhaLightPicker` / `LightPickerSheet`, `light-picker-math.ts`,
    `light-picker-panels.ts`): **Colour**, **Temp**, **Effects**, **Scenes** tabs; wide-Kelvin `1000–20000 K`
    slider, Hue effects via `set_lamp_effect`, Own Scenes via `start_lamp_scene`.
  - `scenic-zha-scene-editor` (`ScenicZhaSceneEditor`): unified editor (`new | add | edit`,
    `DYNAMIC_SPEED_STEPS`, live preview, **Applies to: This room / All rooms** for built-ins, Reset, Delete,
    Replace on saved scenes).

**Shared state, permissions & storage:** one `scenic_zha/subscribe` stream pushes `config_revision`,
`layouts`, `room_order`, `smart_slots`, `zone_scenes`, `lamp_scenes`, `lamp_effects`, `unresponsive_lamps`,
`switches`, `room_automations` (with non-admin-safe `summary` descriptors; `config_id` admin-only),
`labelled_plugs`, `automation_order`, and `zone_accessory_orders`; `scenic_zha/ui_options` streams
`recolour_light_cards`, `redirect_overview_lights`, and `dashboard_path`. `dashboard_payloads.py` emits thin
data-only payloads: scene entries omit `rgb_colors` and `icon` (derived client-side via `sceneRgbColors`,
`sceneBrightness`, and `isDynamicScene` in `colors.ts` and `sceneIcon` in `constants.ts`); `SAVED` carries
IEEE-free `lamps`, `SMART` carries `slot_swatch`, and `STANDARD`/`EFFECT`/`PALETTE` carry `brightness`.
`_zone_payload` exposes `area_id`, `area_name`, `area_icon` (zone `icon` remains server-side),
`lamps[].hue_effects`, `ct_min_kelvin`/`ct_max_kelvin`/`has_color`, `plugs`, `dynamic_switch_entity_id`,
`umbrella`, and scene `image` URLs — never `lamp.ieee`, `lamp.area_id`, `zone.unique_id`, or `zone.has_dynamic`.
Mutations go through optimistic `changeShared` with rollback on error. Manage commands require admin;
per-lamp commands check `_may_control_zone` and `POLICY_CONTROL`. `DashboardState` serializes `dashboard`
(`added`, `layouts`, `room_order`, `automation_order`, `zone_accessory_orders`; migrating legacy
`zone_automation_orders` on load via `dashboard_store`); `builtin_overrides` stores global built-in diffs
layered beneath `ZoneConfig.*_settings` without custom names. Umbrella zones are groups with ≥ 2 lamps strictly
containing another zone's lamps.

**Subscription triggers:** `_DashboardSubscription` listens to `SIGNAL_DASHBOARD_UPDATED`,
`SIGNAL_LIBRARY_UPDATED`, `SIGNAL_PLAYBACK_UPDATED`, `SIGNAL_CONFIG_ENTRY_CHANGED`, per-zone
`SIGNAL_SMART_SCENE_SLOT`, and the earliest smart-scene boundary timer (`next_smart_slot_boundary()`). It
does not subscribe directly to `SIGNAL_ZONE_ACTIVATED`/`SIGNAL_ZONE_CLEARED`. `DashboardState` listens to
entity/device/area/floor registry updates (light/switch area and `name`/`name_by_user` changes, switch
entity/device label updates, routine/select updates), `SIGNAL_CONFIG_ENTRY_CHANGED` (coalesced scene-image
refresh), automation reloads, script add/remove/`ATTR_RESTORED` transitions, and `EVENT_HOMEASSISTANT_STARTED`,
refreshing scene images with a 5 s monotonic cooldown (`SCENE_IMAGES_REFRESH_COOLDOWN = 5.0`, bypassed by
`force=True` or path change).

**WebSocket API (`scenic_zha/*`, 27 commands across `dashboard.py` and `dashboard_editor.py`):**

| Command | Auth | Purpose / key notes |
|---|---|---|
| `config` | Any | `add_dashboard`, zones, lamps, scenes (`lamps[].hue_effects`, `plugs`, `umbrella`, `image`) |
| `library` | Any | Optional `zone_id`; 26 `palette_categories`, 5 `effect_categories` (CT-filtered for CT-only zones), ordered scenes |
| `subscribe` | Any | Stream shared live state listed above |
| `ui_options` | Any | Stream `recolour_light_cards`, `redirect_overview_lights`, `dashboard_path` |
| `claim_dashboard` | Admin | Claim/release (`release=True`) one-time dashboard creation |
| `set_scenes` | Admin | Save normalized zone tile layout (max `MAX_LAYOUTS = 500`) |
| `set_room_order` | Admin | Save shared `room_order` |
| `set_automation_order` | Admin | Merge a reordered slice into shared cross-room `automation_order` (max `MAX_LAYOUTS = 500`) |
| `set_zone_accessory_order` | Admin | Save per-room **Accessories** order |
| `set_zone_scenes` | Admin | Replace offered library scenes; enforces `scene_in_use`, propagates 1 hop via `zones_sharing_lamps` |
| `start_lamp_scene` | Room + light | Unicast Own Scene (`lamp_scenes`); clears overlapping rooms and stops effects |
| `set_playing` | Room + light | Pause/play a lamp's moving Own Scene |
| `set_lamp_effect` | Room + light | Unicast Hue effect (`base` or `None`) with optional colour, brightness, speed |
| `report_lamp_unresponsive` | Room + light | Mark a zone lamp unresponsive after a failed dashboard command |
| `ping_lamp` | Room + light | Probe a zone lamp via Zigbee ping (`reachable`) and update health |
| `save_zone_scene` | Admin | Save/reset (`reset=True`) built-in override (`scope: "zone" \| "global"`, global forbids `name`) |
| `save_palette` | Admin | Create/edit custom palette (max `MAX_CUSTOM_PALETTES = 50`) |
| `delete_palette` | Admin | Delete custom palette; `dashboard_editor._resolve_custom_delete_target` checks smart schedules + switch/routine `scene_in_use` |
| `save_custom_effect` | Admin | Create/edit custom Hue effect (max `MAX_CUSTOM_EFFECTS = 50`) |
| `delete_custom_effect` | Admin | Delete custom Hue effect; enforces switch/routine `scene_in_use` via `_resolve_custom_delete_target` |
| `save_smart_scene` | Admin | Create/edit custom 24hr smart scene (max `MAX_CUSTOM_SMART_SCENES = 50`) |
| `delete_smart_scene` | Admin | Delete custom 24hr smart scene; enforces switch/routine `scene_in_use` via `_resolve_custom_delete_target` |
| `preview_palette` | Admin | Connection-owned live palette preview (`preview.py`) |
| `preview_effect` | Admin | Connection-owned live Hue effect preview (`preview.py`) |
| `end_preview` | Admin | End preview and restore snapshot; enforces `owner=connection` |
| `save_captured_scene` | Admin | Save, rename, or replace (`replace=True`) a room's saved scene |
| `delete_captured_scene` | Admin | Delete saved scene; enforces switch/routine `scene_in_use` via `_resolve_custom_delete_target` |

**Library guards & room reset:** library names are checked against saved scenes; `async_reset_zone_scenes`
applies strictly `default_zone_scenes()`, clears per-zone `*_settings` and custom layout, refreshes active
default smart scenes, and preserves `captured_scenes`.

**Scene images CLI (`tools/scene_images.py`):** standalone PEP-723 script (`pillow>=11`) with `fetch`
(68 `palettes.json` `image_source` entries across Unsplash, Pexels, and Flickr oEmbed, plus `--extra-sources`),
`convert` (`512×320` metadata-stripped `.webp`), and `status`. Enforces a 25 MiB download cap
(`MAX_DOWNLOAD_BYTES`), `staticflickr.com` host validation for Flickr image URLs, root-contained symlink
checks (`_is_within_root`), and atomic writes (`_write_bytes_atomic`) for tiles and attribution JSON.

## Routine events & blueprints

Routine blueprints emit `scenic_zha_routine` bus events (`routine`, `phase`, `reason`, `source`, `zones`).
`ScenicZhaCatalogSensor` (`sensor.scenic_zha_scenes`) lists
scenes offered across rooms (falling back to `DEFAULT_ZONE_SCENES`), and `ScenicZhaHealthSensor`
(`sensor.scenic_zha_health`, `sensor.py`) exposes a diagnostic enum (`healthy` / `lamps_unresponsive` /
`compat_degraded`) along with redacted cache capability stats. Routine and remote blueprints pick from
`sensor.scenic_zha_scenes` and call `scenic_zha.activate_scene` on room `select` entities (reading the
select's `scene_key` only for active-state checks). `routines.py` reads these automations (never modifying them), exports `format_entity_list_label`, computes
helpers internally (`_routine_helpers_from_config`; `routine_helpers` removed), and implements `scene_users`
for `dashboard_ws.refuse_in_use`.

## Tests and checks

```bash
uv venv && uv pip install -r requirements_test.txt
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy                 # checks custom_components/scenic_zha and tools/
.venv/bin/pytest -n auto -q    # omit -n auto for single-file/targeted runs
npm ci
npm run build:frontend           # rebuild scenic-zha.js after editing frontend/src/
npm run check:frontend           # verify committed bundle matches frontend/src/
npm run typecheck                # strict tsc --noEmit on frontend/src/**/*.ts
npm run test:frontend            # check_syntax.js (stripTypeScriptTypes) + pure zero-lit .ts unit tests
npm run test:e2e                 # Playwright Chromium E2E suite (optional PLAYWRIGHT_CHROME_PATH override)
```

Open [`tests/harness/index.html`](tests/harness/index.html) over HTTP from the repo root
(`?dark`, `?phone`, `?readonly`, `?empty`, `?editor`, `?lang=nl`, `?shot=overview|room|light`) to test the UI
without Home Assistant.
