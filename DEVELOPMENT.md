# Development

How the integration works, for contributors. Usage is in the [README](README.md).

## How Hue starts a dynamic scene

Hue lamps (colour lamps with current firmware) start a palette on a Signify manufacturer specific command
of the Scenes cluster (manufacturer `0x100B`, command `0x00`). The command names a scene that is stored in
the lamp, plus the palette colours, the speed and optionally a brightness and transition. Each lamp first
applies the stored scene (on, level, colour) and then animates the palette, starting at the palette colour
nearest to the stored colour.

That gives two properties this integration builds on:

- The referenced scene must exist in the lamp. Lamps without it ignore the command.
- The stored colour decides where a lamp starts. Lamps that store the same colour and start together stay
  in sync; different colours spread the palette over the room, like Hue does.

Gradient lamps (for example the Signe gradient) start from the same command, but their stored scene holds a
gradient: up to five colours along the lamp with a style (Hue's `gradient.mode`). The Hue bridge stores it
with another Signify Scenes command (`0x02`) that carries on, level, transition and the gradient.

## Concepts

- **Smart scene**: a 24-hour time-of-day schedule (`SmartSceneSchedule`) made of fixed local clock slots
  and solar (`sunrise`/`sunset` + offset) slots (`SmartSceneSlot`). Three built-in Hue schedules ship in
  `SMART_SCENES` (`natural_light`, `golden_hours`, `natures_colours`), offered per zone through
  `ZoneConfig.smart_scenes` (empty by default and omitted when empty). Custom 24hr scenes are shared by
  all rooms and stored in `.storage/scenic_zha` under `smart_scenes`.
- **Standard scene**: one of the ten whites of the Hue app (Dimmed, Relax, Read, Bright, Nightlight,
  Concentrate, Energize, Rest, Cool bright, Daylight bright) with a fixed brightness and colour temperature
  (or CIE xy on colour lamps for warm scenes such as Nightlight and Rest). A zone offers the ones chosen
  for it, all of them unless chosen otherwise.
- **Palette**: colours (CIE xy with a brightness), a speed and an optional colour temperature for lamps
  without colour. A palette is built-in (see below) or custom, stored in `.storage/scenic_zha`. The user interface
  calls palettes dynamic scenes.
- **Saved scene**: the state of a zone's lamps saved in the options, a static scene of that zone (see
  below).
- **Hue effect**: one of the ten native firmware effects on Signify's `0xFC03` cluster (Candle, Fireplace,
  Glisten, Sparkle, Underwater, Cosmos, Sunbeam, Enchant, Prism, Opal), each with a default brightness and
  1 to 4 Bridge-captured colour presets (CIE xy or colour temperature in mired). A zone offers the ones
  chosen for it (`ZoneConfig.effects`, empty by default and omitted when empty).
- **Zone** (a room in the app): found from ZHA, never made by hand. It is a ZHA group with a light group
  entity, and its id is the group id. A start is one groupcast to the group, so all lamps start at the same
  moment. A zone can also be a single ZHA light that is in no room group: its id is the lamp's IEEE, its
  starts are unicasts to the lamp, and it has no clusters. A zone offers the standard scenes and palettes
  chosen for it, and its saved scenes.
- **Cluster**: lamps of a zone that must share a start colour, for example a pair of lamps on both sides
  of a door. Every other lamp is a cluster of its own.

## Layout

```
custom_components/scenic_zha/
  __init__.py         integration setup, unload, entry removal, and room/scene-loss listeners
  const.py            domain, config/storage keys, service/signal names, and palette/effect limits
  protocol.py         ZCL frame encoding, stdlib-only (no Home Assistant or zigpy imports)
  schedule.py         pure 24-hour smart scene schedule math (DST, solar clamping, lead-in), stdlib-only
  engine.py           start colours, scene cache, palette start, recall and removal of standard and saved
                      scenes over a transport, lamp correction, activation outcomes
  zigbee.py           ZHA access: zone lamps, lamp capabilities, frames through ZHA's zigpy application
  library.py          pure library parsing, built-in settings lookup, scene ordering, and label helpers
  preview.py          live palette and Hue effect previewing with snapshot restore
  manager.py          runtime: palette library, zones, activation lifecycle (Zigbee and plain light calls),
                      zone records, scene order, lamp states for saved scenes
  smart_scenes.py     runtime scheduler for smart scenes: UTC boundary timers, catch-up restore, teardown
  tracker.py          whether zones still show their scene: lamp states, light service calls, overlaps
  builtin.py          the built-in smart scenes, palettes (palettes.json), standard scenes, Hue effects
                      and their translated names
  models.py           palettes, smart/standard/saved scenes, Hue effects, zones, zone records, lamps,
                      stdlib-only (no Home Assistant or zigpy imports)
  config_flow.py      setup and the options flow (Configure): default scenes, matched lights, light
                      corrections, Home Assistant options (card recolouring, Overview redirect,
                      automations label, scene images folder), adding the dashboard
  scene.py            one scene entity per smart/standard/saved scene, effect and palette offered
  select.py           one select entity per zone
  sensor.py           hub enum catalog sensors (`sensor.scenic_zha_scenes` for scenes offered across
                      rooms and `sensor.scenic_zha_library` for the full library)
  switch.py           one dynamic playback switch per zone
  routines.py         reads the Scenic-ZHA blueprint automations (names, zone selects, entities)
  services.py         `activate` on scene entities, `activate_scene` and `rewrite_scenes` on select
                      entities, `fire_routine_event`
  dashboard_store.py  store key `dashboard` layout/order parsing and `scan_scene_images` -> `dict[str, str]`
  dashboard_state.py  dashboard persistence state, async scene-image scanning, and registry/routine listeners
  dashboard.py        static frontend assets, umbrella detection, WS API
  icons.json          entity and service icon mappings
  brand/              integration icon assets
  frontend/           zero-build ES loader (`scenic-zha-loader.js`) and Lovelace dashboard (`scenic-zha.js`)
blueprints/automation/scenic_zha/
  dimmer_switch.yaml, tap_dial.yaml, wake_up.yaml, evening_lights.yaml,
  coming_home.yaml, bedtime.yaml, leaving_home.yaml, away.yaml
tools/
  scene_images.py     standalone PEP-723 CLI (`fetch`, `convert`, `status`) for 512x320 WebP scene tiles
```

Dependencies point inwards: `protocol` and `models` are stdlib-only (no Home Assistant or zigpy imports),
`schedule` imports only `models`, `dashboard_store` imports only stdlib modules (holding store parsing and
`scan_scene_images(www_root, rel_path) -> dict[str, str]`), `dashboard_state` manages dashboard state and
registry listeners, `library` holds pure library parsing and ordering helpers, `preview` manages live
palette/effect previews, `engine` only knows `protocol` and `models`, `zigbee` is the only module that
touches ZHA and zigpy, and `manager` wires them together.

## Rooms

Rooms are not edited. `zigbee.async_find_rooms` finds them: each ZHA group with a light group entity (two or
more lights) is a room, and each light in no room group is a room of its own. A group that holds all the
lights of another room group, or every light ZHA has, is the Whole House: it stays a room, but lights only
in it are rooms of their own. `ScenicZhaManager._sync_rooms` merges them into `zones` at every setup
through `merge_rooms`: a found room keeps its data, and any other zone is dropped, hand-made ones included,
with its saved scenes. The scan also returns the `known` set: the groups and lights ZHA has, found or not. A room in `known` that is not
found yet is kept, because its Home Assistant entity may still be loading at startup. Without it a restart
would drop the room and its saved scenes. `async_listen_room_changes` watches ZHA group and device changes, light entities added to, removed from, or
changing area in the registry, and switch entities created, removed, or toggled `disabled_by`. Five seconds
after the last one, `async_check_rooms` reloads the entry if the rooms no longer fit `zones`, or increments
`ScenicZhaManager.config_revision` and pushes `SIGNAL_DASHBOARD_UPDATED` without reloading when only lamp or
plug membership inside existing zones changed. `zigbee.async_zone_plugs` also picks up deduplicated ZHA
`Switch` plugs for single-light zones from any ZHA group whose sole `BaseLight` member is that light (never
from multi-light or umbrella groups).

## Entities

Every zone has, on the device of its ZHA group (or of its single light), a select entity with the
smart scenes, standard scenes, saved scenes, Hue effects and palettes it offers, a **Dynamic playback**
switch, and a scene entity per offered scene. Both the select and scene entities follow
`ScenicZhaManager.zone_ordered_scenes`: smart scenes in the order of `SMART_SCENE_KEYS`, then standard
scenes in the order of the Hue app, then saved scenes, then Hue effects in the order of `EFFECT_KEYS`,
then palettes by name; the options flow lists the library in the same order through
`available_scene_options`. Smart scenes, standard scenes, Hue effects and built-in palettes take their
names from the translations, a custom palette or saved scene its own name,
which no other scene may have since the select lists them by name. Should two names still clash (ignoring
case), each gets its kind appended, like `Evening (saved)`, so the select drops none. The keys of the
standard scenes and Hue effects never match a palette id or the key of a saved scene (`captured:<ulid>`),
since they make up the unique ids. `scene.turn_on` starts the scene with its own brightness (and a
palette with its own speed animating according to the zone's **Dynamic playback** switch, or a Hue effect
with its firmware default speed and preset 1); the `activate` service can override brightness and
transition, a palette or effect's speed, `dynamic` for a palette (without changing the switch), and an
effect's `color_preset` (1 to 4). The scene entities follow the library and the zone setup: scene entities
of scenes a zone no longer offers are removed, also from the entity registry. Every `ZoneScene`
(`scene.py`) exposes an unrecorded `scene_key` attribute so routine blueprints can resolve custom
scenes across all selected zones. Each zone's `ZoneSceneSelect`
(`select.py`) also exposes read-only metadata attributes so routine and remote blueprints only need a
single `select` entity per zone: `light_entity_id` (resolved from `ScenicZhaManager.zone_light_entity_id`,
omitted when `None`), `scene_key` (canonical language-independent `ZoneStateRecord.active_key`, omitted
when `None`), `active_scene` (display name of `ZoneStateRecord.active_key`, even when unoffered and the
select state is `unknown`), and `scene_entities` (`{key: entity_id}` mapping built from the entity registry
for offered enabled scenes, omitting disabled entities, omitted when empty and listed in
`_unrecorded_attributes` to avoid Recorder bloat), plus `scene_entities_by_name` (`{label: entity_id}`
mapping for name-based lookup, also unrecorded). The select listens to `entity_registry_updated` scoped to this zone's own
`scenic_zha` scene entities (by cached entity ID or `{unique_id}_` unique-id prefix) and the zone's
light entity so renames, enable/disable toggles and platform setup stay current without writing state for
unrelated domains or other zones. The **Dynamic playback**
switch is the zone's pause state: on unless `manager.is_paused` (a palette of two or more colours with
`ZoneStateRecord.dynamic` False; no `RestoreEntity`, so it persists across reloads through the store).
Starting any dynamic scene plays it and so turns the switch on; turning it off with no moving scene does
nothing. `async_set_playing` on a running palette with dynamic lamps on re-applies the palette
statically or dynamically (unicasting when only some dynamic lamps are on so off lamps stay off),
keeping a uniform dimmed brightness when lamps were dimmed and preserving per-stop brightnesses
otherwise.

## Built-in palettes

`palettes.json` holds the 133 palettes of the Hue gallery (44 Bridge-captured presets plus 89 gallery
presets derived from [hass-scene_presets](https://github.com/Hypfer/hass-scene_presets), Apache-2.0): per
palette an id, the English name, the colours (CIE xy with a brightness in percent), the speed and
optionally a colour temperature for lamps without colour. The names shown in Home Assistant come from the
translations (`entity.scene.<palette id>.name`), so every palette needs a name in each translation file; a
test checks that. The file is read once and never stored: the Home Assistant storage holds only the custom
palettes, the scene cache and the optional zone records, and the palette ids in a zone refer to either kind.

## Activating a palette

1. `zigbee` resolves the zone's ZHA group (or its single light) to its available lights and classifies
   each one: a Signify colour lamp with the Hue effects cluster (`0xFC03`) on its light endpoint animates
   (`dynamic`); other lights are colour, colour temperature, plain or on/off lights.
2. `engine.assign_targets` gives every cluster with a colour lamp the next palette colour as start colour,
   and gradient lamps the first five palette colours as gradient. Clusters of colour temperature, plain and
   on/off lamps do not advance the colour stops, so the colour lamps spread over the whole palette. The
   result only depends on the zone and the palette, so a lamp starts with the same colour every time.
3. For the dynamic lamps, `SceneEngine` makes sure the palette's scene is stored: it gives the palette a
   scene id and writes the scene only to lamps whose stored content is unknown or different, with a unicast
   Enhanced Add Scene (on, level, xy) or, for gradient lamps, the Signify command (on, level, gradient).
   Whether a lamp shows gradients is read once from the Hue effects cluster (manufacturer specific
   attribute `0x0001`, bit `0x08`). Then, when `dynamic` is True, it sends the dynamic palette command
   once to the zone's group, or as a unicast to the lamp of a single-light zone. When `dynamic` is False,
   it recalls the stored scene statically instead: a standard Recall Scene (`CLUSTER_SCENES` /
   `CMD_RECALL_SCENE`) when no brightness override is given, or the Signify recall command without a
   palette (`hue_recall_payload`) when a brightness is given (or when a transition is given for a ZLL
   lamp, since ZLL ignores ZCL rev 7's Recall Scene transition field).
4. The other lights get a plain `light.turn_on` with their start colour or the palette's colour
   temperature; colour temperature and plain lamps use the brightness of the palette's colour
   temperature when it has one. A dynamic lamp that could not store the scene gets the same treatment,
   a gradient lamp with the first colour of its gradient.

Brightness percentages become levels the way the Hue bridge maps them,
`1 + floor(percent * 253 / 100 + 0.5)`, so a percentage gives the same level as under the bridge.

Home Assistant's `light.turn_on` is sent a brightness of at least `2` (`MIN_LIGHT_TURN_ON_BRIGHTNESS`):
brightness `1` becomes a Move to Level with On/Off that shuts Hue `LCA008` lamps off. Direct Zigbee scene
and level frames keep level `1` (non-Signify lamps set through Home Assistant before `Store Scene` store
the clamped level `2`).

## Activation lifecycle

Every start goes through `ScenicZhaManager._async_activate_locked`, under the zone's lock
(`async_activate` takes it): it resolves the key to a `SceneKind`, sends the start, records it on the
zone and sends `SIGNAL_ZONE_ACTIVATED` with the started key and the context of the start (a new one when
the caller gave none). A start owned by another scene, like a smart scene starting one of its scenes,
passes `owner_key` and `owner_kind`: the zone then shows the owner, and `emit_activated=False` leaves the
signal out. The start returns an `ActivationOutcome` (`engine.py`): the palette start states or static
scene contents by IEEE, the lamps that animate and the dynamic lamps that could not store the scene;
`expected_levels` gives the level each lamp switched on should show.

What a zone shows is kept as a `ZoneStateRecord` (`models.py`): the active key and kind, whether its lamps
animate, the previous key, speed, brightness and when it changed. Lamps do not report what they run, so
this is what the zone's select shows. `async_clear_zone` moves the active key to the previous one. The
records are stored next to the scene cache under the optional key `zones`, at storage minor version
2; a record holding only defaults is not stored, and a store without the key loads as zones that show
nothing known. Records of deleted zones are dropped on load; on setup `async_restore` clears zones whose
scene no longer exists and fills missing scene kinds when the key still resolves, without sending
anything to the lamps. `async_shutdown` runs after the entry's platforms have unloaded (and before the
store is saved): it waits up to `SHUTDOWN_DRAIN` seconds for the starts in flight (taking their zone
locks), then closes the manager. A closed manager starts, records, arms and saves nothing, so a start
that outlives a reload or removal cannot overwrite the new manager's storage or keep a timer running.

## Active scene tracking

`ZoneStateTracker` (`tracker.py`) decides when a zone stops showing its scene and then calls
`async_clear_zone`, which clears the record and sends `SIGNAL_ZONE_CLEARED` with the context of the
change; the select shows no option then, and its `previous_option` attribute the label of the record's
`previous_key` while the zone still offers it.

- **Start.** `_before_dispatch` marks the zone in flight with the start's context id, and
  `_finish_dispatch` always ends that, so nothing the start does itself (light calls, state reports)
  counts. The rooms inside the zone that will mirror the start are marked in flight with it, unless they
  run a start of their own. `_after_dispatch` passes the lamps (unavailable ones included) and the
  `ActivationOutcome` to `record_activation`: it clears every other watched zone that shares a lamp, then keeps per zone the
  lamps the scene switched on, the lamps that animate and the colour each other lamp should show (a
  colour temperature clamped to the lamp's range, or a colour). Lamps report their state up to a few
  seconds late, so reports are ignored for the transition (0.4 s by default) plus 3 seconds. An unknown
  key fails with `KeyError` before the zone is marked in flight.
- **Light service calls.** One `call_service` listener (attached only while at least one zone is watched)
  looks at `light.turn_on` and `light.toggle` calls that set a colour, colour temperature,
  white, profile or effect. The targets are resolved like Home Assistant does (`entity_id` as a list or
  comma separated, `all`, devices, areas, floors, labels) and matched against the zone's lamps and its
  group or single light; for `light.toggle`, entities whose current state is already `on` are skipped since
  toggling switches them off rather than applying colour. Only the zone's own start in flight is skipped, by
  context id; a later call in the same context (a script that starts a scene and then sets a colour) clears
  the zone.
- **Lamp states.** Leaving `on` counts at once, even in the grace period: the zone clears when at least
  one lamp the scene switched on is off and none is on (`zone_is_definitely_off`), so `[off, on]`
  transitioning to `[off, unavailable]` clears consistently with restart while unavailable lamps alone tell
  nothing. Colour reports count after the grace period, between two `on` states,
  and only when the colour mode, colour temperature or colour changed: right after a ZCL scene recall ZHA
  reports the new brightness with the colour attributes of before the recall until its next poll, which
  live tests on an `LCA008` and an `LCT015` showed. A lamp that animates a palette clears the zone only
  when it drops from a colour to a colour temperature (effects with a colour-temperature preset may stay in
  `color_temp` mode and do not clear on mode changes). A colour temperature may be off by 15 mired. A colour
  is compared with the first colour the lamp reports, which is adopted as the scene's colour, since lamps
  clamp colours to their gamut (a saved green `[0.10, 0.85]` reads back as `(0.17, 0.70)` on Hue); after
  that it may drift 0.02 in CIE xy. A trade-off is that the first manual colour-to-colour change after a
  live start (before the lamp has reported its recalled colour) may be adopted as the baseline rather than
  detected. A colour temperature where a colour is expected clears at once.
- **Restart.** `async_restore` watches the zones whose record still holds a scene, from the scene's
  definition and without sending anything: a zone whose lamps were all switched off meanwhile is cleared,
  expected colours stay un-adopted so each lamp adopts its first changed colour report (including ZHA's
  first poll after a reload), and dynamic lamps animate unless the record says the
  palette did not. A zone whose lamps cannot be resolved (ZHA not ready, group gone) keeps its scene
  unwatched.
- **Remotes.** Remotes bound to a lamp or group act without Home Assistant; their switching off and
  colour changes are seen through the lamps' reports only, and a scene recalled by a remote is not
  known.

## Smart scenes

`schedule.py` (pure Python, no Home Assistant or zigpy imports) resolves a `SmartSceneSchedule` over a
3-day local timeline (`day - 1`, `day`, `day + 1`):

- **DST handling.** Fixed local wall times pick the first occurrence (`fold=0`) on fall-back folds and
  snap to the exact transition instant on spring-forward gaps so wall-clock order stays monotonic.
- **Solar slots and clamping.** Sunrise and sunset slots apply `offset_minutes`, are skipped when the
  solar lookup returns `None` (polar days/nights), and are clamped bidirectionally to the nearest
  preceding and following fixed slots on the day so an early sunset or late sunrise never overtakes
  neighboring fixed boundaries. Exact UTC collisions drop the earlier zero-length slot.
- **Lead-in transitions.** Each boundary starts early by `lead = min(schedule.transition, prev_gap_seconds)`
  at `fire_utc = slot.start_utc - timedelta(seconds=lead)`. At `now_utc >= fire_utc` the boundary has
  already been crossed, so the transitioned-to slot is active and the next slot follows.

`SmartSceneRunner` (`smart_scenes.py`) runs active schedules via `async_track_point_in_utc_time` using
`homeassistant.helpers.sun.get_astral_event_date`. Its public seams `resolve_schedule` and
`async_apply_slot` enforce the closed slot target union (`STANDARD | PALETTE`) and always recall
palette slots statically (`dynamic=False`). Activating a smart scene applies the current slot with
`emit_activated=True`, arms the next boundary timer and sends `SIGNAL_SMART_SCENE_SLOT` so the zone's
select exposes `smart_scene_slot` (resolved via `ScenicZhaManager.scene_label` even when the slot scene
is not individually offered on the zone).
A 24hr scene can also be a lamp's Own Scene: `start_lamp`/`stop_lamp` keep one boundary timer per lamp IEEE
that catches only that lamp up to the new slot by unicast; restore re-arms the timers without catching up.

Boundary ticks run under the zone lock with `brightness=None` (resetting to the slot's native level),
`transition=lead` and `emit_activated=False` (leaving scene entity timestamps untouched), emit
`SIGNAL_SMART_SCENE_SLOT` on success, skip missing/disallowed or failed slots with a warning while
keeping the schedule alive. Any successful non-smart activation in `_after_dispatch`,
or `async_clear_zone`, stops the zone's smart scene timer and clears `smart_scene_slot`; a failed
replacement activation leaves the smart scene running.

Smart state persists solely in `ZoneStateRecord` (`active_kind="smart"`, `active_key`,
`smart_slot_scene`). On restart `async_restore` sends zero Zigbee frames synchronously: `_restored_outcome`
rebuilds the slot's expected lamp state (statically for palette slots) for `ZoneStateTracker`, and
`restore_zone` either arms the next boundary timer directly (when the slot still matches) or schedules a
cancelable deferred catch-up callback (`async_call_later(..., 0, ...)`) to run asynchronously once the
setup tick yields (typically during platform forwarding).

Slots of built-in and custom 24hr scenes may only target `STANDARD | PALETTE` scenes. Delete guards
(`scene_in_use`) block removing a custom palette a custom 24hr scene uses, `zone_stored_scene_ids`
retains referenced standard scenes in the lamps and `restore_zone`'s deferred catch-up applies edits to an
active smart scene automatically.

Scenes in use: `routines.scene_users` names the Hue Dimmer or Tap Dial automations (and, for delete or
rename, the four scene-using routines) that use a scene. `dashboard._refuse_in_use` turns that into
`scene_in_use` ("Bedtime uses Nightlight") when deleting or renaming; removing a scene from a room is refused
only when a switch in that room uses it. A dimmer without a scene list uses none, so it never blocks.

While a smart scene is active (after activation or `restore_zone`), `SmartSceneRunner` also attaches
per-zone lamp power-recovery listeners for the zone's lamps (`include_unavailable=True`): ZDO
`device_announce` callbacks via `zigbee.async_listen_device_announces` and Home Assistant
`unavailable -> on` state transitions as a fallback (reloading ZHA produces `unavailable` with
`ATTR_RESTORED`, which skips catch-up and re-binds ZDO listeners to the fresh zigpy devices). When a
lamp triggers recovery, the runner synchronously suppresses colour-drift clearing for that entity
(`ZoneStateTracker.suppress_lamp`, 5 s, keeping `STATE_OFF` detection active) before any `await` or
lock, applies a 10 s leading-edge `dt_util.utcnow()` debounce per `(zone_id, ieee)` (triggers inside
that window are dropped even after a double failure), and dispatches a tracked single-lamp catch-up
task under the zone lock (`ScenicZhaManager.async_catchup_lamp_locked`, 1 s transition, forwarding the
active `record.brightness` without calling `record_activation`). Catch-up uses unicast-only helpers
(`SceneEngine.async_start_single_lamp` statically over full-zone `assign_targets` without zone cache
eviction for palette slots, `SceneEngine.async_recall_single_lamp` for standard slots, and
`light.turn_on` for non-dynamic or store-fallback lamps), and runs `ZoneStateTracker.check_zone_off` after
`end_activation` in case all lamps went off mid-catch-up. If the first attempt fails, the task sleeps 3 s
outside the zone lock and tracker `_in_flight`, then retries once against the latest
`smart_slot_scene`; a second failure calls `ZoneStateTracker.clear_lamp_expectation` so the unrecovered
lamp's safety power-on state cannot clear the zone. Listeners cover lamps present at activation or restore (not lamps added later), an announce
without power loss switches the lamp on, and palette catch-up
can temporarily duplicate a sibling's colour on a lamp that was unavailable at slot start until the next
boundary. `stop_zone` and `async_stop` (called via `async_stop_tracking` on unload/shutdown) unsubscribe
all boundary timers, deferred catch-ups and recovery listeners and cancel any in-flight recovery tasks.

## Native Hue effects

Signify lamps exposing the Hue effects cluster (`0xFC03`) play firmware effects via manufacturer specific
command `0x00` (manufacturer `0x100B`). The payload starts with a little-endian 16-bit flags bitmap
followed by fields in fixed bit order: on (`0x0001`, 1 byte), brightness (`0x0002`, 1 byte clamped
`1..254`), colour temperature in mired (`0x0004`, `<H`), CIE xy scaled to `0xFFFF` (`0x0008`, `<HH`),
fade in 1/10 s (`0x0010`, `<H`), effect id (`0x0020`, 1 byte) and effect speed (`0x0080`, 1 byte
`0..255`). Normal activations always send `_STATE_EFFECT_SPEED` (`0x0080`) — resolving explicit `speed`
(`0..1`) first, then per-zone `ZoneConfig.effect_settings` (built-in) or custom `EffectScene.speed`,
then `HueEffect.default_speed` (`DEFAULT_EFFECT_SPEED = 0.5`,
encoded as `0x80` to match the Hue Bridge midpoint rather than letting the lamp stay unthrottled); low-level
`hue_effect_payload(..., speed=None)` still omits `0x0080` when called directly.

Each built-in effect defines 1 to 4 Bridge-captured colour presets (`HUE_EFFECTS` / `BUILTIN_EFFECT_SCENES`
in `builtin.py`, keyed `<base>` for preset `1` and `<base>:<n>` for `2..N`), while `scenic_zha.activate`
still accepts optional `color_preset` (remapping `<base>` to `<base>:<n>` when that preset is offered on the
zone, or applying that chip directly when unoffered; rejected with `invalid_color_preset` on custom
effects). Shared custom effects (`effect:<ulid>` in `ScenicZhaManager.effects`) carry a custom `xy` or `mireds`
colour, brightness, and explicit speed.
Colour-temperature-only Hue lamps receive `mireds` presets and omit colour on xy-only presets; plain dimmable Hue lamps omit colour altogether.
Zone overrides in `ZoneConfig.effect_settings` (and companion `ZoneConfig.*_settings` records for built-in
palettes, standard scenes, and smart scenes) are pruned automatically when a built-in scene is removed in
`set_zone_scenes` or the options flow, and can be updated without reloading via `scenic_zha/save_zone_scene`
(preserving any uniform manual dim brightness when re-applying an already active effect).
When a group zone's Hue effects lamps share one identical payload, `SceneEngine.async_start_effect` sends
one groupcast; otherwise it unicasts per lamp. Lamps without `0xFC03` fall back to static `light.turn_on`.

Running effect lamps are tracked per IEEE (`effect_lamps` in storage) so switching to another scene
first stops them with a best-effort unicast `200000` (`_STATE_EFFECT_TYPE` with `EFFECT_NONE = 0x00`) in
`_before_dispatch`; a lamp whose stop unicast fails is logged and untracked rather than retried so it never
blocks switching scenes. Validation of unknown keys and out-of-range `color_preset` happens before
`_before_dispatch` so invalid calls never interrupt a running effect. When a subsequent dispatch succeeds on a
shared lamp, `ZoneStateTracker` clears the overlapped zone, except the zones whose lamps all lie inside the started one and that offer the scene: `_after_dispatch` mirrors the start into their records (`_nested_zones`, `_mirror_start`; the tracker `keep` argument) without sending anything, and every slot change of a 24hr scene, partial start and pause repeats it for the rooms that still show the scene (a slot change or pause sends no `SIGNAL_ZONE_ACTIVATED` to them either). Only the outermost zone that shows a 24hr scene runs its timer (`_sync_smart_timers`, on restore and whenever a zone showing a 24hr scene clears; of zones with the same lamps the first one): when a room inside it changes scene or a lamp is changed by hand, the bigger zone clears and the rooms that still show the scene take its timer over without sending anything; if a dispatch fails after stopping all effect
lamps of an `EFFECT` zone (or an unwatched zone loses all of its effect lamps), `_finish_dispatch` clears the
affected zone record.

## Standard scenes

A standard scene is a plain ZCL scene with a fixed id (`10`-`19`, in the order of the concepts above),
stored in the lamps under the zone's own group; a single-light zone stores it under group `0x0000`. The
zone's group gives every zone the same fixed ids without clashes between zones that share a lamp, and lamps
of any brand recall it. Activating one is a Recall Scene groupcast to the zone's group (a unicast for a
single light), with the transition when one is given. A brightness follows as a Move to Level (without
on/off) to the same group, in the same transition.

Hue lamps would first show the scene's own level that way, a visible flash when they already are at the
brightness. Signify lamps with the Hue effects cluster (`0xFC03`) therefore get a brightness in one step:
the Signify command that starts a palette, without palette and speed, recalls the stored scene at that
level (group, scene, flags `0x01` transition and `0x02` brightness, the transition, the level). ZLL lamps
with `0xFC03` also use that command for recalls with a transition and no brightness override (flags `0x01`
only), since ZLL ignores ZCL rev 7's Recall Scene transition field. A lamp
that stores the scene as off stays off. The other lamps of such a zone get the Recall Scene (and Move to
Level when a brightness is given) as unicasts, so the Hue lamps do not get them too; one they cannot be
sent to is set instead.

Like palettes, standard scenes are written when they are activated, and only to lamps whose stored content
is unknown or different:

- **Signify lamps** take it silently with an Enhanced Add Scene: on, level and, for lamps with colour
  temperature, the colour set the way Hue lamps report their stored scenes: x, y, enhanced hue, saturation,
  colour loop active, direction and time, colour temperature (13 bytes). Colour lamps get x and y 0 for
  colour-temperature scenes (with x and y filled in they would recall the scene in xy mode); for
  `Nightlight` and `Rest` they store the 4-byte x/y colour set instead, without a colour temperature.
  Lamps with colour temperature only get the colour temperature's point on the Planckian locus as x and y:
  older ones (Hue LTC001, LTW013) store x and y but not the colour temperature.
- **Other lamps** do not all take that set; a GLEDOPTO LED controller stores only a colour temperature and
  recalls the 13-byte set as its coldest white. They get an Enhanced Add Scene without state, are set to the
  scene through Home Assistant (`light.turn_on` without transition, which is their activation) and store
  their state with Store Scene a second later.
- **On/off lights** (no brightness, like a relay) store nothing: they often hold only a few scenes, which
  switches bound to the group use. After every recall they are switched through Home Assistant: on in the
  scenes at 100 % brightness, off in the others, whatever brightness is given.

A lamp without room for the scene (a GLEDOPTO holds 8 scenes) is skipped with a warning; nothing is evicted
for a standard scene. A lamp that could not store the scene is set through Home Assistant instead, with the
zone's brightness and transition.

### Lamp correction

Some LED controllers assume warmer LEDs than the strip has, so warm whites look too cold. Configure takes
per lamp the warmest white it really shows, in Kelvin (`corrections` in the entry options, by IEEE). The
manager reads it live from the options, so a change needs no reload. It
only changes the colour temperature of the standard scenes on that lamp (colour lamps still store their xy
colour for `Nightlight` and `Rest`). With W that white and M the lamp's
warmest setting (ZHA's `max_mireds`), both in mired, and the pivot P = 300 mired, a colour temperature m
becomes

- m <= P: m
- m > P: min(M, P + (m - P) * (M - P) / (W - P))

so W maps to M and colder whites stay as they are. W lies between P and M. A changed correction changes
what the lamp should store, so its standard scenes are written again on their next activation.

## Saved scenes

A saved scene holds, per lamp IEEE, the state Home Assistant showed for the lamp when it was saved: off, or
on with its level and, by its colour mode, a colour temperature or a CIE xy colour. On/off lights are only
on or off; lamps that were unavailable have no state and are left alone. The zone keeps its saved scenes
in the entry options (`captured_scenes`), for example `{"key": "captured:<ulid>", "name": "Evening",
"scene_id": 32, "lamps": {"00:17:88:01:00:00:00:01": {"on": true, "level": 143, "xy": [0.5, 0.41]},
"00:17:88:01:00:00:00:02": {"on": false}}}`.

A saved scene is a plain ZCL scene like a standard scene, with an id from `0x20`-`0x7F` (the lowest one the
zone does not use when the scene is saved) under the zone's group, or group `0x0000` for a single light.
It is written and recalled like a standard scene. Signify lamps store a lamp that is off as on/off 0 only,
a colour as on, level, x and y (the colour set of the palette scenes) and a colour temperature like a
standard scene. A gradient lamp shows one colour. Saved values get no lamp correction: they are what the
lamp showed. Replacing the state of a saved scene keeps its id; the lamps get the new content on its next
activation.

Standard and saved scenes a zone no longer offers are removed from its lamps with a Remove Scene when the
zone is saved; a lamp that does not answer is logged and may keep the scene. Scene ids `0`-`9` are never
used, so switches bound to the zone's group can keep their own scenes there.

## Scene slots and the cache

Scenes are written lazily: a palette gets a scene id (`0x80`-`0xFE`) the first time it is started in a
zone, and a lamp is written only when what it should store differs from what it is known to store. After
the first start, starting a palette or standard scene costs one groupcast (a unicast for a single light)
and no flash writes in the lamps.

Like the Hue bridge, palette scenes are stored in group `0x0000`; the zone's group only addresses the
groupcast, so a single light needs no group. Scenes of a real group would be deleted when a lamp leaves
that group or receives a Remove All Scenes for it. Since a lamp can be in several zones, palette scene ids
are unique over all zones; when all are taken, the least recently used one is reused.

The cache of slots, stored contents and which lamps show gradients is kept in Home Assistant storage
(`.storage/scenic_zha`), next to the custom palettes. Stored contents are keyed by lamp IEEE and by
`<group id>:<scene id>`, both decimal. A standard scene's content is `{"level": <1..254>, "mireds": <mired
or null>}` (plus `"xy": [x, y]` when a colour lamp stores it as xy), so lamps that already hold a standard
scene can be seeded, for example
`"scenes": {"00:17:88:01:00:00:00:01": {"56722:11": {"level": 143, "mireds": 447}}}`. A saved scene's
content has the same form, with `"xy": [x, y]` for a colour and `"on": false` for a lamp that is off.

The cache is cleared for a lamp when ZHA reports it joined with a new address (a reset lamp does) or was
removed, and for a group's standard and saved scenes when a lamp leaves that group. The `rewrite_scenes`
service clears a zone's scenes by hand, for scenes removed by other means. Each is written again on its
next activation.

When a lamp's scene table is full, the zone's least recently used palette slot is removed from its lamps
and the write is retried once.

## Design choices

- **Transport through ZHA's zigpy application.** The dynamic command reuses the id of Add Scene and the
  gradient scene command that of Remove Scene, so ZHA's cluster command service would encode them as those
  standard commands. Frames are therefore built here and sent raw: the unicasts through the zigpy endpoint
  (so ZHA's request handling, retries and response matching apply) and the groupcast through the zigpy
  group, like ZHA's own group commands. A failed send is tried again after a short pause, so a busy
  channel can clear: the unicasts through those retries, the groupcast here.
- **No polling (except long fades).** State tracking is event-driven from Home Assistant and ZHA events
  rather than polling lamps. Lamps can also report that they are on up to 15 minutes late. The lamps a
  scene started on are therefore shown on at its level right away, like ZHA does for the members of a
  group; the next report or poll of a lamp corrects it. The one deliberate exception is long scene fades
  (`transition >= 30 s`) on ZLL dimmable lamps (`lamp.zll`): `FadePoller` (`tracker.py`) reads only
  `LevelControl.current_level` sequentially with `retries=0` (at `+2 s`, every `15–60 s` scaled to
  duration, and at `T + 2 s`) because Zigbee 3.0 lamps already report live fade brightness through ZHA
  attribute reporting. Polling stops immediately on off/unavailable/error, manual light calls, scene
  changes, stall, or unload.
- **No Hue bridge needed.** The built-in palettes ship with the integration; nothing is read from or
  written to a bridge.

## Lights dashboard

The Lovelace dashboard is served as two zero-build JavaScript modules registered by
[`dashboard.py`](custom_components/scenic_zha/dashboard.py) on `async_setup`:

- **Static modules & loader:** `custom_components/scenic_zha/frontend/scenic-zha-loader.js`
  (`ll-strategy-dashboard-scenic-zha`) is registered as an extra JS module URL with a content-hash `?v=`
  query string derived from `scenic-zha-loader.js` and `scenic-zha.js`, added in `async_setup_entry` and removed on unload.
  `scenic-zha.js` is one classic script (an IIFE, no build step) holding the whole frontend. The Sections
  strategy `custom:scenic-zha` (`ScenicZhaStrategy`) declares `static registryDependencies = []` so Home
  Assistant does not regenerate and reset the dashboard on entity or registry changes; it returns one panel
  view holding `custom:scenic-zha-app`, which loads `scenic_zha/config` every time, so new rooms and scenes
  appear without editing anything.
- **Elements:**
  - `scenic-zha-app` (`ScenicZhaApp`): the dashboard. Overview of Whole House and room tiles beside the open room
    (one pane at a time on a phone, with a back arrow, and an adaptive selected rim on the open row). Holds the
    admin-only inline Edit pencil on the `ROOMS` heading for drag-and-drop room ordering (without a separate top
    `penRow` / `PEN_CSS`).
  - `scenic-zha-room-tile` (`ScenicZhaRoomTile`): extends `ScenicZhaLightBar` as a compact two-row HA-native room card in
    the overview, tinted by its running scene (left clickable circular `ICON_BADGE_CSS` icon toggles it, tapping the
    title/card opens the room, bottom full-width slider dims it proportionally).
  - `scenic-zha-room` (`ScenicZhaRoom`): a room page (no separate light page). Header bar, Scenes (a `SceneStrip`
    plus offset `.scene-actions` below the strip holding the **Scene gallery** pill and **+** button), Lights row
    (shown whenever `lamps.length > 0`, including single-light rooms), Accessories row (remote `.sw` cards read from
    `subscribe.switches` and plug tiles from `config.zones[].plugs`; `stripSizes()` returns `{ cw, rh }` only, and
    Lights, Scenes, remote `.sw` cards, and plugs share the same `rh` medallion card height), and room Automations
    (full-width rows with native `<ha-switch>` toggles / shared `.run-btn` play buttons, Manage drag-reorder persisted
    per room via `set_zone_automation_order`, and tapping a row opens the routine's modal sheet).
  - `scenic-zha-light-bar`: tinted rounded room header card with clickable circular `ICON_BADGE_CSS` icon toggle,
    room name, and 8 px brightness slider. Multi-lamp rooms scale lit dimmable lamps with `scaleBrightnessProportional`
    (active-set water-filling with a 255 cap, per-lamp floors, baseline preservation across clips, and a single-groupcast
    fast path when all available members are on and share a brightness).
  - `scenic-zha-light-tile` (`ScenicZhaLightTile`): centered lamp card (or, with `plug: true`, a plug tile) with a
    central circular `ICON_BADGE_CSS` bulb bubble toggle matching Scene and Accessory cards (no bottom `.tray`).
    Tapping the bubble switches on/off, dragging up or down sets brightness with live fill, and tapping the card
    outside the bubble opens `LightPickerSheet` via `openLightPicker`.
  - `scenic-zha-scene-tile` (`ScenicZhaSceneTile`): Hue-style elevated card with a centered circular medallion
    (scene images from `image` fill the medallion while the active wash stays generated via `sceneLook`,
    `shownColour`, `effectStops`; `natural_light` uses `mdi:sun-clock`). A running dynamic scene overlays a
    centered semi-opaque pause/play button directly over the medallion (`56px`, `50px` under `108px`, hiding the
    underlying `.icon` outside Manage mode so photos and gradients stay visible underneath).
    A room's button switches `config.zones[].dynamic_switch_entity_id` (`switch.turn_on` / `turn_off`, state read
    from HA); for a single lamp inside `LightPickerSheet` it sends `set_playing` for that lamp, and tapping a scene
    sends `start_lamp_scene`.
  - `SceneStrip`: horizontal scene strip capped at 2 rows (drag-scroll with a mouse, free momentum scroll),
    with a clean **SCENES** heading holding only desktop `< >` scroll arrows and the admin Manage pencil (while
    `.scene-actions` sits below the strip). In Manage it adds hold-and-drag reorder (with a borderless 6-dot grip),
    bottom-right pencil, and top-right cross. Section headers show desktop-only (`@media (hover: hover) and
    (pointer: fine)`) left/right scroll buttons for overflowing strips (`Scenes`, `Lights`, `Accessories`).
  - `scenic-zha-routine`: one labelled room automation or script opened in a modal sheet from a room's Automations
    section. Decorative circular `ICON_BADGE_CSS` status badge on the left, native `<ha-switch>` (automations) or
    shared `.run-btn` play button (scripts) on the right, its found helpers with native HA widgets, Last ran, and an
    admin-only pencil to the HA editor.
  - `scenic-zha-light-card` (`ScenicZhaLightCard` + `ScenicZhaLightCardEditor`): one room for any dashboard (mounts
    `scenic-zha-room` with `embedded: true`, hiding `.scene-actions` unless Manage is active on the card).
  - `scenic-zha-sheet`: the dialog (a bottom sheet on a phone) behind `openSheet`, `confirmAction`
    (question, the action and Cancel), and the three-view Hue-style Add a scene flow (`hub`: **Add a scene**,
    `gallery`: **Scene gallery** with categorized 1-or-2-row horizontal `16:10` carousels, centered static/effect
    icons, native 4-strip slanted 24hr cards, collapsible search, type tabs including an **Effects** chip, and
    scrollable **Dynamic** sub-category pills, `effects`: **Effects** grouped by category with preset colour dots and
    **New effect**), plus quick-create cards (**New dynamic**, **New static**, **New effect**, **New 24hr**,
    **Save current lights**).
  - `LightPickerSheet` (`openLightPicker`): modal sheet opened from a light tile with clickable circular
    `ICON_BADGE_CSS` header icon toggle, brightness bar (hidden for non-dimmable lights), Colour wheel, perceptually
    scaled wide-Kelvin (`1000–20000 K`) Temperature slider, native Hue Effects for `lamps[].hue_effects` bulbs
    (calling `scenic_zha/set_lamp_effect` and reading live active bases from `subscribe.lamp_effects`), Own Scenes tab
    (room scenes on single-light rooms), and an Entity settings gear opening HA `more-info`.
  - `SceneEditor`: one unified editor class supporting `mode: "new" | "add" | "edit"` across `static`,
    `dynamic`, `smart` (24hr), `effect`, and `saved` scenes. Includes live preview (`preview_palette`,
    `preview_effect`, `end_preview`), a Hue 12-step dynamic speed slider (`DYNAMIC_SPEED_STEPS` in
    `scenic-zha.js`, preserving untouched off-step built-in speeds), effect preset chips (filtering XY-only
    presets on CT-only rooms while keeping `Candle` default), capability-clamped wide-Kelvin (`1000–20000 K`)
    **White** sliders, activation on save/add, and a Delete button whenever `mode !== "new"` for custom/saved
    scenes (`this.own`, allowing custom scene deletion directly from **Scene gallery** and **Effects** as well as room
    edit). Built-in scenes in pre-add (`"add"`) or room edit (`"edit"`) show an **Applies to: This room /
    All rooms** segmented toggle and save via `scenic_zha/save_zone_scene` (`scope: "zone"` writes
    `ZoneConfig.*_settings` diffed against the effective global base; `scope: "global"` writes
    `Store["builtin_overrides"]` diffed against raw built-in defaults and keeps canonical names so routine
    blueprints stay valid). A **Reset** / **Reset to built-in** button clears the active scope's override
    (`reset: true`). Shared custom scenes in `"add"` mode link via `set_zone_scenes` when unmodified or save
    with `add_to_zone: true` when modified. A saved scene has Update to current lights (`save_captured_scene`
    with `replace`).
- **Shared state:** one `scenic_zha/subscribe` stream feeds every element. The frontend reads `config_revision`,
  `layouts`, `smart_slots`, `zone_scenes`, `room_automations` (including optional non-admin-safe `summary`
  descriptors for Scenic-ZHA routine blueprints and pure `time`/`sun` automations), `automation_order`,
  `zone_accessory_orders`,
  `room_order`, `lamp_scenes` (`{entity_id: {zone_id, key, paused, can_pause}}`), `lamp_effects` (`{entity_id: base}`)
  and `switches` (`[{entity_id, name, kind, config_id?, zone_ids, scenes}]`), each with a safe default when missing.
  When `config_revision` increments, clients re-fetch `scenic_zha/config` live without needing a config entry reload.
  A separate `scenic_zha/ui_options` stream carries `recolour_light_cards`, `redirect_overview_lights`, and
  `dashboard_path`. `scenic_zha/config` gives the zones, including `lamps[].hue_effects`, `plugs` (including plugs
  from 1-light ZHA groups on single-light zones), `dynamic_switch_entity_id`, `umbrella`, and optional `image` URLs on
  scenes (populated from `scan_scene_images`, which returns `dict[str, str]`). Changes go through `changeShared`,
  which updates the shared data at once and undoes it with the backend's message in a toast if the command fails.
- **Commands the frontend sends:** see the WebSocket API table below (25 commands in total; Manage commands
  require admin, and per-lamp commands check room and entity control permissions).
- **Admin gating:** Manage, Edit, room order and the HA-editor pencils show only when
  `hass.user.is_admin`; the backend refuses the same commands from non-admins.
- **Colour temperature of scenes:** the scene editor preserves a scene's own `color_temperature` (for
  white-only lamps and dual-mode scenes such as `Nightlight` and `Rest`) across brightness changes (updating
  `brightness` while keeping `kelvin`), clears it to `null` when a colour picker changes, and lets the user
  pick any Kelvin within the room's `ct_min_kelvin..ct_max_kelvin` capability bounds (wide-Kelvin
  `1000–20000 K`). New static scenes on CT-only rooms default to clamped `2700 K`.
- **Harness:** open [`tests/harness/index.html`](tests/harness/index.html) (see Tests and checks) to run the dashboard
  against a mock `hass` without Home Assistant.
- **Storage & options:** `.storage/scenic_zha` gains the additive `dashboard` key (`{"added": bool,
  "layouts": {zone_id: {"order": [...]}}, "room_order"?: [zone_id], "automation_order"?: [entity_id],
  "zone_accessory_orders"?: {zone_id: [entity_id]}}`),
  pruned to live zones on load and omitted when empty, `smart_scenes` storing up to 50 shared custom 24-hour smart scene schedules
  (`key`, `name`, `transition`, `slots`), and `custom_effects` storing up to 50 shared custom Hue effects
  (`EffectScene` records with `key`, `base`, `xy`/`mireds`, `brightness`, `speed`, `name`), `builtin_overrides`
  (`{"smart_scenes", "standard_scenes", "effects", "palettes"}` global overlays layered beneath `ZoneConfig.*_settings`,
  with custom names stripped and omitted when empty), and optional `effect_bases`
  (`lamp IEEE -> Hue effect base`) paired with `effect_lamps` so active single-lamp effects survive reloads. Configure's **Add Lights Dashboard** is shown only when `added`
  is set and the dashboard is gone; it calls `reset_dashboard_added()`, and the frontend loader then adds
  the dashboard on the next page load.
- **Umbrella detection:** a ZHA group zone is marked `umbrella: True` (Whole House) when it has at least
  2 lamps and its lamp IEEE set contains another configured zone's non-empty IEEE set plus at least one extra
  lamp. Areas play no part. Sole zones in an area inherit the area's name and icon.
- **WebSocket API (`scenic_zha/*`):**

| Command | Auth | Purpose | Notes |
|---|---|---|---|
| `scenic_zha/config` | Any user | Return `add_dashboard`, zones, lamps, and scenes | Includes `lamps[].hue_effects`, `ct_min_kelvin`/`ct_max_kelvin`/`has_color`, `plugs`, `dynamic_switch_entity_id`, `umbrella`, and scene `image` URLs |
| `scenic_zha/library` | Any user | Return selectable scene catalog | Optional `zone_id`; returns 26 `palette_categories`, 5 `effect_categories` (CT-filtered if needed), and `smart`→`standard`→`effect`→`palette` entries |
| `scenic_zha/subscribe` | Any user | Stream shared dashboard state | Pushes `config_revision`, `layouts`, `room_order`, `smart_slots`, `zone_scenes`, `lamp_scenes`, `lamp_effects`, `switches`, `room_automations`, `automation_order`, `zone_accessory_orders` |
| `scenic_zha/ui_options` | Any user | Stream global HA UI options | Pushes `recolour_light_cards`, `redirect_overview_lights`, `dashboard_path` |
| `scenic_zha/claim_dashboard` | Admin | Claim/release one-time dashboard creation | Supports `release=True` rollback |
| `scenic_zha/set_scenes` | Admin | Save per-zone tile layout | Normalized `{"order": [...]}` capped at `MAX_LAYOUTS` |
| `scenic_zha/set_room_order` | Admin | Save shared room order | `order: [zone_id]`; unknown ids return `not_found` |
| `scenic_zha/set_automation_order` | Admin | Merge a reordered slice into the shared **Automations** order | `order: [entity_id]` (`automation.*`/`script.*`, capped at `MAX_AUTOMATION_ORDER`); preserves unseen rooms' items via default usefulness baseline; empty clears back to default; registry renames/removals sync automatically |
| `scenic_zha/set_zone_accessory_order` | Admin | Save room **Accessories** order | `automation.*`/`switch.*`; registry renames/removals sync automatically |
| `scenic_zha/set_zone_scenes` | Admin | Replace a zone's offered library scenes | Preserves saved scenes, enforces `scene_in_use`, propagates additions one hop via `zones_sharing_lamps`, appends new scenes to layout |
| `scenic_zha/start_lamp_scene` | Room + light control | Start a lamp's **Own Scene** | Unicast-only; checks `_may_control_zone` and `POLICY_CONTROL` on `entity_id`; stored in `lamp_scenes` |
| `scenic_zha/set_playing` | Room + light control | Pause/play a lamp's moving **Own Scene** | Checks `_may_control_zone` (and owning zone if different) plus `POLICY_CONTROL` on `entity_id` |
| `scenic_zha/set_lamp_effect` | Room + light control | Start or stop a native Hue effect on one lamp | Unicast-only (`base` or `None`); optional `xy`/`rgb`/`kelvin`, `brightness`, `speed`; checks `_may_control_zone` and `POLICY_CONTROL` on `entity_id` |
| `scenic_zha/save_zone_scene` | Admin | Save or reset per-room or global overrides for a built-in scene | Optional `scope: "zone" | "global"` (default `"zone"`) and `reset: bool` (default `false`); global overrides live in `Store["builtin_overrides"]` and forbid custom `name`; adds scene on save if absent; returns `{ scene_key }` |
| `scenic_zha/save_palette` | Admin | Create or edit a custom dynamic palette | Stored in `.storage/scenic_zha`; optional `add_to_zone: bool`; max `MAX_CUSTOM_PALETTES` (50) |
| `scenic_zha/delete_palette` | Admin | Delete a custom dynamic palette | Enforces smart-schedule `scene_in_use` guard |
| `scenic_zha/save_custom_effect` | Admin | Create or edit a custom Hue effect | Stored in `.storage/scenic_zha`; `brightness` optional; optional `add_to_zone: bool`; max `MAX_CUSTOM_EFFECTS` (50) |
| `scenic_zha/delete_custom_effect` | Admin | Delete a custom Hue effect | Removes from library and all zones |
| `scenic_zha/save_smart_scene` | Admin | Create or edit a custom 24hr smart scene | Stored in `.storage/scenic_zha`; optional `add_to_zone: bool`; max `MAX_CUSTOM_SMART_SCENES` (50) |
| `scenic_zha/delete_smart_scene` | Admin | Delete a custom 24hr smart scene | Removes from library and all zones |
| `scenic_zha/preview_palette` | Admin | Preview palette colours live on a zone | Delegates to `preview.py`; connection-owned snapshot |
| `scenic_zha/preview_effect` | Admin | Preview a Hue effect live on a zone | Delegates to `preview.py`; connection-owned snapshot |
| `scenic_zha/end_preview` | Admin | End live preview and restore prior state | Stops tracked `0xFC03` effect lamps before restoring non-scene snapshots |
| `scenic_zha/save_captured_scene` | Admin | Save, rename, or replace a room's saved scene | Stored in `captured_scenes` option; supports `replace` |
| `scenic_zha/delete_captured_scene` | Admin | Delete a saved scene from a zone | Best-effort removes from lamps outside the lock |

  - **Subscription & room automations (`CONF_AUTOMATIONS_LABEL`):** `subscribe` feeds `room_automations` from
    `routines.collect_room_automations` -> `list[RoomAutomation]` (every enabled, non-restored `automation.*` and
    `script.*` entry carrying `automations_label`, excluding `switches`, matched to `RoomTarget` rooms by own
    entities, non-umbrella lamps/plugs — with umbrella fallback only for lamps/plugs not in any non-umbrella room —
    devices, target `area_id`, or own-area fallback, with Hue-style propagation: direct umbrella matches propagate
    to all inner rooms, `>= 2` inner-room matches propagate to the umbrella, single-room/lamp/plug matches stay in
    that room only, and unlinked routines are omitted). `config_id` is sent to admins only. `helpers` are recomputed
    on every push via `routines.routine_helpers` (blueprint table `_BLUEPRINT_HELPER_INPUTS`, then `raw_config`
    appearance order, then remaining references). Each automation may also include a non-admin-safe `summary`
    descriptor (`wake_up`, `evening_lights`, `bedtime`, `coming_home`, `leaving_home`, `away`, or pure `time`/`sun`
    `schedule`) with `{value, helper?}` bindings resolved live from `hass.states` on the frontend. Default ordering
    sorts by daily usefulness tier; shared cross-room drag order is published via `automation_order` (migrating
    legacy `zone_automation_orders` on load).
    Legacy `"automations"` and `"zone_automation_orders"` keys in `.storage/scenic_zha` are omitted on save.
  - **Subscription triggers:** layout changes, library/entry/options changes, ZHA member changes (`config_revision`),
    automation reloads, script add/remove/reload/`ATTR_RESTORED` transitions, light/switch/automation/script entity
    registry updates and light/switch device area updates (sensor/script-only device area updates are ignored),
    `SIGNAL_SMART_SCENE_SLOT`, `SIGNAL_PLAYBACK_UPDATED`, zone activation/clear, and a timer at the earliest inactive
    smart-scene boundary across zones.
  - **Own Scenes:** `async_start_lamp_scene` clears every room holding the lamp, stops any running Hue effect
    on it, and sends the scene by unicast only (palettes use `_async_start` with `only_dynamic=[lamp]`,
    `groupcast=False`). `lamp_scenes` records are dropped on load when the room or scene is gone and cleared
    by `_after_dispatch` when a room scene starts.
  - **Library guards & room reset:** library scene names are checked against every zone's saved scenes. The options
    flow resets a room through `async_reset_zone_scenes`, which partitions strictly `default_zone_scenes()` onto the
    zone (without re-attaching other shared custom scenes), clears per-zone `*_settings` overrides and custom layout,
    refreshes any active default smart scenes, and preserves `captured_scenes`.
  - **Scene images CLI (`tools/scene_images.py`):** standalone PEP-723 script (`pillow>=11`, lazy-imported only for
    encoding) providing `fetch` (68 `palettes.json` `image_source` entries across Unsplash, Pexels with 404 download
    fallback, and Flickr oEmbed, plus `--extra-sources`), `convert` (local folders to `512×320` metadata-stripped
    `.webp`, skipping built-in static and 24hr keys unless `--include-builtin-static`), and `status`.

## Routine events

- **Custom routine events (`services.py`):** `scenic_zha.fire_routine_event` validates custom event names
  (`_validate_routine_event_type`, rejecting invalid slugs and reserved Home Assistant event names/prefixes)
  before firing user-configured **Start event** / **End event** notifications from the routine blueprints.
- **Routine & remote blueprints:** `ScenicZhaCatalogSensor` (`sensor.scenic_zha_scenes` in `sensor.py`) collects only
  scenes offered across rooms (plus saved scenes, falling back to `DEFAULT_ZONE_SCENES` when empty). `dimmer_switch`,
  `evening_lights`, `coming_home`, `away`, and `bedtime` pick from `sensor.scenic_zha_scenes` and call
  `scenic_zha.activate_scene` (with `continue_on_error: true` on routines) on the room selects with the chosen scene
  name (preserving transitions, custom schedules, and library fallback across rooms while keeping room-only Saved
  scenes isolated; `wake_up` retains direct sunrise-step access). Coming Home also supports
  optional mid-fade catch-up (`brightness_scale` plus remaining transition) and late-night scene/skip behaviour from
  `late_start` until sunrise; `routines.py` lists its three helpers (`sunset_minutes_helper`, `fade_in_helper`,
  `late_start_helper`) and counts `late_scene_key` in `scene_users` when `late_night_mode` is `scene`. `routines.py`
  only reads these automations; the manager sends `SIGNAL_DASHBOARD_UPDATED` when automations reload, Home Assistant
  starts, or a relevant registry entry changes.

## Tests and checks

```bash
uv venv && uv pip install -r requirements_test.txt
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy
.venv/bin/pytest -q
# Optional (CI only; locally on macOS use JavaScriptCore `jsc` for syntax and harness checks):
node --check custom_components/scenic_zha/frontend/scenic-zha.js && node --check custom_components/scenic_zha/frontend/scenic-zha-loader.js
```

Open [`tests/harness/index.html`](tests/harness/index.html) from a local HTTP server at the repo root (supports `?dark`, `?phone`, `?readonly`, `?empty`, `?editor`, and `?shot=overview|room|light`) to test the frontend without Home Assistant.

**Frontend tests:** [`tests/js/test_frontend.js`](tests/js/test_frontend.js) tests the dashboard script's helpers (colours,
routine controls, the scene editor, recolouring Home Assistant's light cards, the Overview Lights redirect, the shared subscription) with
stand-ins for the browser; it reaches them through `globalThis.__scenicZhaTest`, which the script fills in only
when the test sets it. Run it from the repo root with `node tests/js/test_frontend.js` (CI does), or on macOS with
`/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc tests/js/test_frontend.js`.
