# ZHA Scenes

Hue scenes for lamps on ZHA, without a Hue bridge.

> Fork of [marcelveldt/zha-scenes](https://github.com/marcelveldt/zha-scenes) with event-driven active scene state tracking.

<!-- ha-marketplace:exclude-start -->
[![Open your Home Assistant instance and show ZHA Scenes in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Picardas&repository=zha-scenes&category=integration)
<!-- ha-marketplace:exclude-end -->

Moved your Philips Hue lamps from the Hue bridge to ZHA? ZHA Scenes brings back the scenes you know
from the Hue app:

- **Smart scenes:** the three built-in 24-hour Hue schedules (**Natural light**, **Golden hours** and
  **Nature's colours**) that automatically transition through time-of-day and sunrise/sunset slots with a
  configurable lead-in transition (60 seconds by default), show the active slot in the select's
  `smart_scene_slot` attribute, and catch up any lamp that powers back on (for example via a wall switch)
  to the active slot without disturbing other lamps. Each zone can customize its smart-scene slots and
  transition duration in the options.
- **Standard scenes:** the ten whites of the Hue app, like Relax, Read, Concentrate, Nightlight and
  Daylight bright, on any ZHA light (including legacy ZLL Philips Hue bulbs).
- **Native Hue effects:** the ten firmware effects on Signify's `0xFC03` cluster (Candle, Fireplace, Glisten,
  Sparkle, Underwater, Cosmos, Sunbeam, Enchant, Prism and Opal), each with its Hue colour presets. Other
  lights in the zone get a static colour or white from the chosen preset.
- **Dynamic scenes:** 133 animated scenes from the Hue gallery, like Golden pond and Rolling hills. They
  play on Hue colour lamps (with Hue Gamut C vivid-colour boost matching the Hue bridge); other lights get
  a fixed colour or white from the scene. Gradient lamps, like the Signe, show the colours along the lamp.
- **Your own scenes:** set the lights the way you like and save that as a scene, or make a dynamic scene
  from your own colours.
- **Lights dashboard:** an automatic **Lights** dashboard in the Home Assistant sidebar and a reusable
  **ZHA Scenes light** card (`custom:zha-scenes-light-card`), with collapsible room blocks, live colour and
  gradient tiles, per-room scene ordering, an in-dashboard palette and saved-scene editor with live
  preview, and a configurable **Automations & scripts** card for toggling routines, editing inline helpers,
  and running scripts.

## Why scenes in the lamps

ZHA Scenes stores every scene in the lamps themselves, just like a Hue bridge does:

- **One command starts a scene.** Home Assistant sends a single Zigbee command to the whole zone, and
  every lamp switches at the same moment. Storing a scene in the lamps (on its first start or after a
  change) and lights that cannot store it take a few more.
- **The lamps play the animation.** Once started, a dynamic scene runs on the lamps on its own, without
  any further Zigbee traffic. Integrations that animate colours from Home Assistant send every lamp a
  new colour every few seconds: with ten lamps that is easily over ten thousand commands an hour, which
  can slow down the rest of your Zigbee network.
- **Easy to use.** Pick a scene instead of setting the brightness and colour of every lamp. Each scene is
  a regular scene entity for dashboards, automations and voice assistants.

## Requirements

- Home Assistant 2026.11 or newer, with ZHA.
- Standard and saved scenes work on every ZHA light that supports scenes. A light that only switches
  on and off is on in the standard scenes at full brightness and off in the others, and a saved scene
  keeps it the way you saved it.
- Dynamic scenes need Hue colour lamps with up-to-date firmware. Other lights in the same zone get a
  fixed colour or white from the scene.

## Installation

1. Select the button above, or open **Settings > Marketplace** and add
   `https://github.com/Picardas/zha-scenes` as a custom repository of type *Integration*.
2. Download **ZHA Scenes** and restart Home Assistant.

Without the Marketplace, copy `custom_components/zha_scenes` into the `custom_components` folder of your
configuration and restart Home Assistant.

## Getting started

1. Go to **Settings > Devices & services > Add integration** and pick **ZHA Scenes**.
2. Select **Configure** on ZHA Scenes, then **Add a room**. A room is a ZHA group whose lights change
   scene together, or a single ZHA light.
3. Choose the scenes the room offers and select **Save**. A new room has all ten standard scenes; add the
   dynamic scenes you like. Existing rooms that saved a standard scenes list keep it and can opt into
   **Daylight bright** under **Edit a room > Choose the scenes**.
4. Start a scene with the room's **Scene** select, or with its scene entities from a dashboard, an
   automation or a voice assistant. Use the room's **Dynamic playback** switch to choose whether
   dynamic scenes animate or recall their start colours statically.

The first start of a scene stores it in the lamps, which takes a moment. After that it starts right
away.

## Managing a room

Select **Configure > Edit a room**, make your changes and select **Save**:

- **Choose the scenes:** untick the standard scenes a room never uses, and add or remove 24hr scenes,
  Hue effects or dynamic scenes. Standard scenes you untick are also removed from the lamps when you save
  the room (unless still referenced by an enabled 24hr scene). Here you also choose whether to
  **Clear scene on manual change** (on by default, see below).
- **Save lights as a scene:** set the lights the way you like first. Every lamp keeps its
  on or off state, brightness and colour. Rename, update or delete it later with **Edit a saved scene**
  (saved scenes and custom dynamic scenes referenced by a customized 24hr scene cannot be deleted
  until repointed or reset).
- **Edit a 24hr scene:** available when a room offers at least one 24hr scene. Customize the fade
  duration (0 to 1800 seconds, shorter than the smallest gap between timed steps), edit, add or remove
  fixed-time and sunrise/sunset steps targeting standard, saved or dynamic scenes (minimum two steps), or
  reset back to the built-in Hue default. Saving changes while a 24hr scene is running reloads the
  integration and automatically catches up if the active step changed.
- **Matched lights:** lamps that always share the same colour in a dynamic scene, for example the two lamps on
  either side of a door.

In the main **Configure** menu:

- **Custom scenes:** make a static or dynamic scene from your own colours, or build a 24hr scene, and optionally assign it across multiple rooms at once.
- **Default scenes:** choose which 24hr scenes, standard scenes, Hue effects and dynamic scenes newly added or reset rooms offer by default, change their default order, or reset to app defaults.
- **Lamp correction:** some LED controllers show warm white colder than asked. Enter the warmest white
  such a light really shows, and the colour-temperature standard scenes look right on it.
- **Dashboard:** control whether ZHA Scenes adds the **Lights** dashboard to the sidebar for admins.

## Lights dashboard

When ZHA Scenes is set up (with **Add Lights dashboard** enabled in **Configure > Dashboard**), an
administrator opening Home Assistant automatically gets a **Lights** dashboard in the sidebar (at
`/lights`, or `/zha-scenes-lights` if another panel or dashboard already uses `lights`):

- **Umbrella and room blocks:** umbrella zones (ZHA groups spanning multiple areas or strictly containing
  another zone's lights) pin to the top of the view without inline sub-lights. Multi-lamp rooms expand to
  compact controls for each lamp; when the zone has dynamic Hue lamps and an active dynamic scene
  (palette), a **Dynamic playback** play/pause button also appears on the bar (defaulting to on; standalone
  `custom:zha-scenes-light-bar` cards configured with `dynamic_switch` and no `select_entity_id`, or zone
  bars without a select entity, always show it). When an effect or multi-colour scene is active in a room, the
  room bar blends a Hue-style gradient across the room card tint, icon swatch, and brightness slider; single-light
  rooms show scenes directly under their bar.
  Dragging the brightness slider on **Whole House** or any multi-lamp room scales currently-on dimmable
  lights proportionally (leaving off lights and on/off relays untouched), pinning any light that hits 100% or
  its 1% collar while continuing to scale the remaining lights to the target level and preserving the
  original balance when dragging back from a clip. When a native Hue effect is active in a zone, an inline
  effect bar appears below the light bars with colour preset chips, a speed slider (`0%`–`100%` of each effect's Hue speed window) and reset,
  saving your preferences per zone without reloading. Rooms can be collapsed or reordered per user, and
  active smart scenes show their current schedule slot live.
- **Edit scenes:** drag scene tiles to reorder them, drag past **More** to move infrequently used scenes into
  the two-row fold, hide/show tiles (persisted per zone across users), or reset back to your configured default scenes and order.
- **In-dashboard scene editor:** select **Manage scenes** in **Edit scenes** to open a four-tab dialog
  defaulting to **Hue scenes** (browse ZHA Scenes' library split into **Dynamic** — grouped by the 21 Philips
  Hue Scene Gallery categories plus **Effects** and **Custom** — **Static**, **24hr**, and **Selected**, with global search
  across all three types, updating ZHA Scenes configuration, Home Assistant scene and select entities, dashboard
  tiles and stored lamp scenes without reloading), or switch to **Custom scene**, **24hr scene** or **Save lights**;
  click the pencil icon on a palette, Hue effect, saved scene or custom 24hr scene to adjust effect
  preset/speed or edit, copy, replace or delete it (with 1 to 9 colour stops, CIE xy preservation, brightness,
  speed for multi-colour palettes and live **Preview on lights**), or on a built-in 24hr or standard
  scene to copy it as a custom scene.
- **Automations card:** lets an administrator link routine automations, Bedtime scripts and inline helpers
  by hand (**Edit → Add automation or script**) onto the **Lights** dashboard so you can toggle routines,
  adjust wake-up or bedtime schedules, see proactive missing-scene warning banners, and run scripts without
  leaving the dashboard.
- **Light card for any dashboard:** add the **ZHA Scenes light** card (`custom:zha-scenes-light-card`) from
  the Lovelace card picker to place a single room's bar, sub-lights and scene grid on any view.

Deleting the sidebar dashboard keeps it deleted; turn **Configure > Dashboard** off and on again to
add it back.

## Automations

Every scene is a scene entity, so `scene.turn_on` works everywhere (Hue effects default to Hue's midpoint speed `0.5` plus any zone preset/speed saved on the dashboard). The **Activate** action can also
set the brightness, the transition, the speed of a dynamic scene or Hue effect, whether a dynamic scene
animates, and the colour preset (`1` to `4`, where supported) of a Hue effect:

```yaml
action: zha_scenes.activate
target:
  entity_id: scene.living_room_golden_pond
data:
  brightness: 150 # 1 to 255, for all lights of the zone
  transition: 2 # seconds
  speed: 0.4 # 0 to 1, dynamic scenes and Hue effects only
  dynamic: false # recall start colours statically without changing the zone's switch
  color_preset: 2 # 1 to 4, Hue effects only
```

To start any ZHA Scenes library or room scene by name on a room's `select` entity — even if that scene is not added to the room — use **Activate scene**:

```yaml
action: zha_scenes.activate_scene
target:
  entity_id: select.living_room_scene
data:
  scene: Savanna sunset
  transition: 2
```

Turn a zone's **Dynamic playback** switch off to recall dynamic scenes statically by default, or
toggle it while a dynamic scene is playing to switch between static and animated playback while
keeping a uniformly dimmed brightness. Dimming and switching the ZHA group work as usual, and a
dynamic scene keeps playing.

### Which scene a zone shows

The zone's **Scene** select shows the scene that was started last. With **Track manual changes** on, it
becomes unknown once the zone no longer shows that scene:

- all lamps the scene switched on are off. Unavailable lamps, for example behind a wall switch or while
  ZHA reloads, do not count, and a lamp that is off in a saved scene may stay off;
- a `light.turn_on` or `light.toggle` call gives a lamp of the zone, its ZHA group, its area or all
  lights another colour, colour temperature, white, profile or effect. Dimming, transitions and
  switching on or off are no change;
- a lamp reports a colour temperature more than 15 mired from the scene's, a colour of its own after
  the first report (lamps show colours outside their gamut as the nearest colour they can, so the first
  report counts as the scene's colour), or a lamp that animated a dynamic scene drops to a colour
  temperature;
- another zone starts a scene on lamps this zone shares, like a single light inside a grouped zone.

Reports of the lamps in the first seconds after a start (and during its transition) are ignored, as are
the colours ZHA keeps reporting from before a scene recall until it polls the lamp again. When a smart
scene is running, the select's `smart_scene_slot` attribute shows the name of the active schedule scene
and updates on each slot transition; switching to any other scene or clearing the zone stops the
schedule. The scene the zone showed before stays available in the select's `previous_option` attribute,
for example to go back to it in an automation:

```yaml
action: select.select_option
target:
  entity_id: select.living_room_scene
data:
  option: "{{ state_attr('select.living_room_scene', 'previous_option') }}"
```

Remotes bound directly to a lamp or the zone's ZHA group switch and dim without Home Assistant. Home
Assistant only sees their effect when the lamps report it, and a scene a remote recalls itself is not
known to the integration. Turn **Track manual changes** off for a zone whose select should simply keep the
last scene started.

### ZHA Scenes: Hue Dimmer switch

Pairs a Hue Dimmer switch (`RWL020`, `RWL021` or `RWL022`) on ZHA with any room: **On** cycles
through every scene configured on the room (or up to 10 scenes picked from the full ZHA Scenes
library via **1st press** to **10th press**, playing even scenes not added to the room), and holding
**On** jumps back to the first scene. The room's light is resolved automatically from the scene select
entity; bind the dimmer to the room's ZHA group in ZHA for hardware **Off** and **Up** / **Down**
dimming.

[![Open your Home Assistant instance and show the blueprint import dialog with the ZHA Scenes: Hue Dimmer switch blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/zha-scenes/blob/main/blueprints/automation/zha_scenes/hue_dimmer.yaml)

### ZHA Scenes: Hue Tap Dial

Gives each of the four buttons of a Hue Tap Dial (`RDM002`) a scene with its own brightness. Bind the dial to the
room's ZHA group, so dimming and switching off also work without Home Assistant.

[![Open your Home Assistant instance and show the blueprint import dialog with the ZHA Scenes: Hue Tap Dial blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/zha-scenes/blob/main/blueprints/automation/zha_scenes/tap_dial.yaml)

### Routine blueprints

Six native Home Assistant automation blueprints cover everyday Hue-style lighting routines (and adapt
across timezone/DST changes). Each routine targets your rooms' ZHA Scenes `select` entities, sets schedule
times directly with a clock picker (optional dashboard time helpers live under **Advanced**), includes a
**Switches / plugs (optional)** selector under **Advanced** on **ZHA Scenes: Evening**, **ZHA Scenes: Coming home**,
**ZHA Scenes: Leaving home**, and **ZHA Scenes: Bedtime fade** so smart plugs or switch entities can follow
directly without a second automation, and can fire optional custom Home Assistant events (configured via
**Start event** / **End event** under **Advanced**, alongside internal `zha_scenes_routine` bus events) for
follow-up automations.

**Scenes in routines:** **ZHA Scenes: Evening**, **ZHA Scenes: Coming home**, **ZHA Scenes: Away presence**,
and **ZHA Scenes: Bedtime fade** (**Nightlight scene**)
use a single scene dropdown (`sensor.zha_scenes_scenes`) listing all your offered and custom ZHA Scenes scenes
by name (without room prefixes), including custom 24hr scenes, gallery or custom dynamic scenes, Hue effects,
and saved scenes, and activate the chosen scene across every selected room that offers it.

**Missing-scene warnings:** if a routine targets a room that is missing a required scene (for example
the chosen **Nightlight scene** for *ZHA Scenes: Bedtime fade*, or the selected scene for
*ZHA Scenes: Evening*, *ZHA Scenes: Coming home* or *ZHA Scenes: Away presence*), ZHA Scenes flags it
proactively with a warning banner on the **Lights** dashboard, a Home Assistant **Repairs** issue
(**Settings > System > Repairs**), and a runtime `system_log` warning (`custom_components.zha_scenes.blueprints`)
when the routine runs while still activating all eligible rooms.

**Manual installation:** if you install manually instead of importing via the badges below (for example by
copying `custom_components/zha_scenes`), also copy the YAML files from `blueprints/automation/zha_scenes/`
into `<config>/blueprints/automation/zha_scenes/` on your Home Assistant instance, then reload automations
(or restart Home Assistant). Home Assistant loads blueprints from `<config>/blueprints/`, not from inside
`custom_components/`.

#### ZHA Scenes: Wake up

Fades one or more off rooms simultaneously through a Hue-matched sunrise (`Nightlight` at raw
brightness `2` → `Rest` at 14% → `Relax` at 40% → `Bright` at 80% → a final 20% lift into your chosen
**Finish scene**: `Bright`, `Read`, `Cool bright` by default, `Concentrate`, `Energize`, or
`Daylight bright`), played directly via `zha_scenes.activate_scene` without needing any of those scenes
added to each room. Includes a direct wake-up time picker and an explicit **Turn off afterwards** toggle
+ delay (with optional dashboard helper, `Starting brightness`, and `Only when someone is home` under
**Advanced**), handles midnight wraparound, skips already-on rooms, and cancels automatically if you
switch off or change scenes mid-fade.

[![Open your Home Assistant instance and show the blueprint import dialog with the ZHA Scenes: Wake up blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/zha-scenes/blob/main/blueprints/automation/zha_scenes/wake_up.yaml)

#### ZHA Scenes: Evening

Turns currently-off rooms and **Switches / plugs (optional)** on at a configurable offset
around sunset (optionally gated under **Advanced** on someone being home), and emits `evening/started`.
Leave **Rooms** empty to control only switches or use it purely as an event source.

[![Open your Home Assistant instance and show the blueprint import dialog with the ZHA Scenes: Evening blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/zha-scenes/blob/main/blueprints/automation/zha_scenes/evening_lights.yaml)

#### ZHA Scenes: Coming home

Turns currently-off rooms and **Switches / plugs (optional)** on when someone arrives
home from your sunset offset through the night (with presence zone and transition under **Advanced**) and
emits `evening/started`. Leave **Rooms** empty to control only switches or act as an event source.
The Coming home automation has its own independent toggle on the Lights dashboard.

[![Open your Home Assistant instance and show the blueprint import dialog with the ZHA Scenes: Coming home blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/zha-scenes/blob/main/blueprints/automation/zha_scenes/coming_home.yaml)

#### ZHA Scenes: Bedtime fade

Fades normal lights (or a group such as Whole House) off over a configurable duration so
they finish turning off at your chosen **Bedtime** (starting **Fade-off duration** earlier), turns off any
currently-on **Switches / plugs (optional)** right at Bedtime once the fade finishes (before
`goodnight/lights_off`), and switches currently-on nightlight rooms to your chosen **Nightlight scene**
(default `Nightlight`), optionally fading them off after **Nightlight time** when **Turn off nightlight
rooms afterwards** is on (and only if they are still on that scene), or leaving them on when toggled off. Runs on
schedule on selected nights (times before `05:00` count toward the previous evening's weekday, so `00:30`
Saturday matches Friday night; emits `reason: schedule`), or anytime from the dashboard's **Run now**
button (`reason: manual`), with fade/hold durations, presence gating, and an optional **Bedtime helper**
under **Advanced**.

[![Open your Home Assistant instance and show the blueprint import dialog with the ZHA Scenes: Bedtime fade blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/zha-scenes/blob/main/blueprints/automation/zha_scenes/bedtime.yaml)

#### ZHA Scenes: Leaving home

Waits a short delay after everyone leaves the presence zone, turns off selected lights and any currently-on
**Switches / plugs (optional)**, and emits a `leaving` routine event so other automations can switch off too
(`Presence zone` and `Transition` live under **Advanced**).

[![Open your Home Assistant instance and show the blueprint import dialog with the ZHA Scenes: Leaving home blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/zha-scenes/blob/main/blueprints/automation/zha_scenes/leaving_home.yaml)

#### ZHA Scenes: Away presence

After the home has been empty for the delay after leaving during the evening window,
rotates **one room at a time** at random intervals to simulate presence while saving power,
resumes after Home Assistant restarts, leaves the lit room on if someone comes home, and fades
everything off at **Stop time** (**Scene**, `+1h` sunset offset, `23:00` **Stop time**, `10 min` delay
after leaving, rotation intervals, Stop-time helper, and presence zone live under **Advanced**).

[![Open your Home Assistant instance and show the blueprint import dialog with the ZHA Scenes: Away presence blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/zha-scenes/blob/main/blueprints/automation/zha_scenes/away.yaml)

### Routine events

For smart plugs and accent switches, the simplest option is the **Switches / plugs (optional)** picker under
**Advanced** on **ZHA Scenes: Evening**, **ZHA Scenes: Coming home**, **ZHA Scenes: Leaving home**, and **ZHA Scenes: Bedtime fade**.

For any other follow-up automation, all six routine blueprints provide a **Start event** selector under
**Advanced** — and **ZHA Scenes: Wake up**, **ZHA Scenes: Bedtime fade**, and **ZHA Scenes: Away presence**
also provide an **End event** selector — with three options:

- **Off** (default): no extra custom event is fired.
- **Auto**: fires `<automation_name>_started` / `<automation_name>_ended` derived
  from the automation's name (for example `evening_started` or `bedtime_fade_ended`).
- **Custom name**: type any lowercase slug (`[a-z0-9][a-z0-9_]*`, max 64 characters; reserved Home
  Assistant event names are rejected by `zha_scenes.fire_routine_event`).

Each custom event carries `{ source, automation, phase, reason }` in `event_data`. Under the hood, every
routine blueprint also continues firing internal `zha_scenes_routine` bus events (`routine`, `phase`,
`reason`, `source`, `zones`).

#### Example: linking a smart plug or accent lamp

Enable **Auto** for **Start event** on your *Evening* automation (producing
`evening_started`) and for **End event** on *Bedtime fade* (`bedtime_fade_ended`), plus **Start event**
on *Leaving home* (`leaving_home_started`), then listen for those events:

```yaml
alias: Accent plug follows lighting routines
triggers:
  - trigger: event
    event_type: evening_started
    id: turn_on
  - trigger: event
    event_type: bedtime_fade_ended
    id: turn_off
  - trigger: event
    event_type: leaving_home_started
    id: turn_off
actions:
  - if:
      - condition: trigger
        id: turn_on
    then:
      - action: switch.turn_on
        target:
          entity_id: switch.accent_lamp
    else:
      - action: switch.turn_off
        target:
          entity_id: switch.accent_lamp
```

## Good to know

- Lights of other brands switch to a scene without a transition the first time it starts.
- Were the scenes wiped from the lamps, for example by a factory reset? Run the **Rewrite scenes**
  action on the room's Scene select, and each scene is stored again on its next start.

## How it works

[DEVELOPMENT.md](https://github.com/Picardas/zha-scenes/blob/main/DEVELOPMENT.md) explains the Zigbee
commands, the design and how to run the tests. Inspired by
[hass-scene_presets](https://github.com/Hypfer/hass-scene_presets) (Apache-2.0), which also provided the
expanded Hue gallery palette presets.

## License

[Apache-2.0](https://github.com/Picardas/zha-scenes/blob/main/LICENSE). ZHA Scenes is an independent
project, not affiliated with Signify or Philips Hue.
