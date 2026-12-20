# Scenic-ZHA

Originally based on [ZHA Scenes](https://github.com/marcelveldt/zha-scenes) by Marcel van der Veldt. Changes are entirely vibe coded to create a Hue-like experience.

<!-- ha-marketplace:exclude-start -->
[![Open your Home Assistant instance and show Scenic-ZHA in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Picardas&repository=scenic-zha&category=integration)
<!-- ha-marketplace:exclude-end -->

<p><img width="200" src="docs/images/overview-dark.png" alt="Overview, dark"> <img width="200" src="docs/images/room-dark.png" alt="Room, dark"> <img width="200" src="docs/images/light-dark.png" alt="Light, dark"> <img width="200" src="docs/images/room-light.png" alt="Room, light"></p>

Moved your Philips Hue lamps from the Hue bridge to ZHA? Scenic-ZHA brings back the scenes you know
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
  **Scenic-ZHA Light** card (`custom:scenic-zha-light-card`), with rooms, scenes in each room's order, light
  tiles you drag to dim, switches and plugs, an in-dashboard scene editor with live preview, and linked
  automations and scripts you can enable and tweak.

## Why scenes in the lamps

Scenic-ZHA stores every scene in the lamps themselves, just like a Hue bridge does:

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
   `https://github.com/Picardas/scenic-zha` as a custom repository of type *Integration*.
2. Download **Scenic-ZHA** and restart Home Assistant.

Without the Marketplace, copy `custom_components/scenic_zha` into the `custom_components` folder of your
configuration and restart Home Assistant.

## Moving from ZHA Scenes

1. Delete the old **Lights** dashboard. If it stays, `/lights` is taken and the new one lands on
   `/scenic-zha-lights`.
2. Remove the **ZHA Scenes** integration (this cleans up `.storage/zha_scenes` while it is still loaded).
3. Update to **Scenic-ZHA** in the Marketplace. If no update shows, remove the custom repository, add
   `https://github.com/Picardas/scenic-zha` and download it.
4. Delete the folder `custom_components/zha_scenes` if it is still present, then restart Home Assistant.
5. Add **Scenic-ZHA** and set up rooms and scenes again.
6. Import all eight blueprints from the new badges and choose **Override** when asked:
   - **Wake Up**, **Evening Lights**, **Coming Home**, **Leaving Home**, **Bedtime** and **Tap Dial** keep
     their file names and input keys, so existing automations carry over automatically.
   - **Away** keeps its file name (`away.yaml`) but renames its inputs, so re-pick its **Rooms** and
     **Stop time** (or recreate the automation) — otherwise it will quietly do nothing.
   - **Dimmer Switch** is now `dimmer_switch.yaml`, so recreate Dimmer automations (or update their
     `path:` in YAML) and delete the old "ZHA Scenes: Hue Dimmer switch" blueprint.
7. Update your own automations, scripts and cards to the new names:
   - the `scenic_zha.*` actions;
   - the `scenic_zha_routine` event and its `routine` values `evening_lights`, `coming_home`,
     `leaving_home` and `bedtime`;
   - the Auto start and end event names, which follow each automation's name;
   - the `sensor.scenic_zha_*` sensors;
   - `custom:scenic-zha-light-card`.

## Getting started

1. Go to **Settings > Devices & services > Add integration** and pick **Scenic-ZHA**.
2. Rooms appear by themselves. Each ZHA group with two or more lights is a room. Each light that is in no
   room group is a room of its own. A group that holds all the lights of another room, or every light, is
   the Whole House: it stays a room, but lights only in it are rooms of their own. Make groups in ZHA to
   make rooms.
3. Choose and start scenes on the **Lights** dashboard. You can also use a room's **Scene** select, or its
   scene entities in an automation or a voice assistant. Use the room's **Dynamic playback** switch to
   pause a running dynamic scene on its start colours and play it again.

The first start of a scene stores it in the lamps, which takes a moment. After that it starts right
away.

Rooms follow ZHA. When you change a ZHA group or light, Scenic-ZHA reloads after 5 seconds and updates its
rooms. A room that is still found keeps its scenes. A room that is gone is removed with its saved scenes.

## Configure

Select **Configure** on Scenic-ZHA. Scenes are not set here: choose, save, edit and make them on the
dashboard. Every screen saves when you select **Submit** and goes back.

- **Default Scenes:** the scenes new rooms start with.
  - **Edit Default Scenes:** choose the 24hr scenes, standard scenes, Hue effects and dynamic scenes, and
    their order.
  - **Reset a Room:** give one room the default scenes again.
  - **Reset to App Defaults:** put the default scenes back to those of the app.
- **Matched Lights:** pick a room, then the lights that always share the same colour in a dynamic scene,
  for example the two lamps on either side of a door.
- **Light Correction:** some LED controllers show warm white colder than asked. Enter the warmest white
  such a light really shows, and the colour-temperature standard scenes look right on it.
- **Add Lights Dashboard:** shown only when the **Lights** dashboard was added and then deleted. Select it
  to add the dashboard again. It appears the next time the page loads.

## Lights dashboard

When Scenic-ZHA is set up, an administrator opening Home Assistant automatically gets a **Lights** dashboard in the sidebar (at
`/lights`, or `/scenic-zha-lights` if another panel or dashboard already uses `lights`). It is built around
scenes: a room is first of all its scenes. On a phone it shows one page at a time with a back arrow; on a
desktop the overview sits on the left and the open room on the right.

- **Overview:** **Whole House** comes first, then the **Rooms** heading and the other rooms, one per row in
  one order shared by every user. Each room tile has the room's brightness slider beside its name; it works
  like the slider on the room page, and using it doesn't open the room (a room without a dimmable light has
  none). Tap a room's icon to switch its lights on or off, or tap the tile to open the room. A lit room is
  tinted with the colours of its running scene. Below the rooms, the **Automations** section shows the linked
  automations and scripts, one per row. Tap an icon to enable or disable an automation, or tap the tile to
  open it. On a touch screen, swipe right on a page to go back.
- **Room page:** the header has the room's icon (tap to switch the room on or off) and a brightness slider.
  Moving it scales the lit dimmable lights proportionally: the average follows the slider, the lights keep
  their differences, and any light that hits 100% or its 1% floor stays pinned there. Lights that are off,
  on/off-only lights and plugs are left alone. Below it:
  - **Scenes:** one strip in the room's order. Press a scene to start it on every light in the room. The
    running scene is ringed, and a 24hr scene shows its current step under its name. Starting a scene on Whole House (or any room containing other rooms) shows it as running in the rooms inside it that offer it; the others show none. A running dynamic scene has a pause button: tap it to hold the lights
    still, and tap play to set them moving again (this is the room's **Dynamic Playback** switch, which stays
    available as an entity).
  - **Lights:** shown when the room has more than one light. Each tile fills to the light's brightness in its
    colour. Drag a tile up or down to dim it, tap the icon to switch it, or tap the tile to open the light.
  - **Accessories:** the room's Dimmer Switch and Tap Dial switches (tap one to see the scenes it steps through
    or the scene on each button) and its plugs (tap to switch on or off). A plug in the room's ZHA group goes
    on and off with the room and comes on with any room scene.
- **Light page:** that light's brightness slider and the same scene strip. A scene pressed here is the
  light's **Own Scene**: it runs on that light only (a dynamic one moves too, with its own pause button) until
  the next room scene press. Giving a light its own scene clears the room's running scene.
- **Manage (administrators only):** the small pencil just above **Scenes** (a tick while managing). Drag a tile to move it, tap the eye to hide or show
  it, the pencil to change it, or the cross to remove it from the room (your own saved scene is deleted
  instead). A built-in scene opens as a copy that takes the original's place in the room. A built-in effect
  opens its speed for that room. The **+** tile opens **Add To \<Room\>**, with search, type chips and the
  library scenes the room lacks, plus **New Dynamic**, **New Static**, **New 24hr**, **New Effect** and
  **Save Current Lights**. The editors show a live preview on the room's lights; a saved scene also has
  **Update To Current Lights**. A scene that a switch or routine uses can't be removed, deleted or renamed.
- **Automation page:** the time, number, list and toggle helpers the automation uses (found by themselves, for
  example a wake-up time or the minutes before sunset; anyone can change them, each with its normal Home
  Assistant control) in the automation's own order, then any helpers an administrator linked by hand,
  then when it last ran. A helper used by several linked automations shows on each of them.
- **Edit (administrators only):** the small pencil just above **Rooms** on the overview (a tick while editing). Reorder the rooms for everyone, and link any automation or
  script, with the helpers you want beside it, to the **Automations** section. Dimmer Switch and Tap Dial
  automations aren't offered: they show under their room's **Accessories**.
- **Light card for any dashboard:** add the **Scenic-ZHA Light** card (`custom:scenic-zha-light-card`) from
  the Lovelace card picker to place a single room's bar and scenes on any view.
- **Same colours in Home Assistant's own cards:** turn on the **Recolour Home Assistant light cards** switch
  (on the Scenic-ZHA integration page, under Configuration) to show lights in Home Assistant's tile cards
  and in the brightness slider of a light's dialog with the dashboard's colours: whites tinted by temperature
  instead of grey, and similar oranges spread apart. It is off by default. A tile with its own colour set
  keeps it, and if a Home Assistant update changes how it colours lights, the cards go back to Home
  Assistant's own colours by themselves.

Deleting the sidebar dashboard keeps it deleted; use **Configure > Add Lights Dashboard** to add it back.

## Automations

Every scene is a scene entity, so `scene.turn_on` works everywhere (Hue effects default to Hue's midpoint speed `0.5` plus any per-room speed saved on the dashboard; built-in colour presets are separate scenes). The **Activate** action can also
set the brightness, the transition, the speed of a dynamic scene or Hue effect, whether a dynamic scene
animates, and the colour preset (`1` to `4`, where supported) of a Hue effect:

```yaml
action: scenic_zha.activate
target:
  entity_id: scene.living_room_golden_pond
data:
  brightness: 150 # 1 to 255, for all lights of the zone
  transition: 2 # seconds
  speed: 0.4 # 0 to 1, dynamic scenes and Hue effects only
  dynamic: false # recall start colours statically without changing the zone's switch
  color_preset: 2 # 1 to 4, Hue effects only
```

To start any Scenic-ZHA library or room scene by name on a room's `select` entity — even if that scene is not added to the room — use **Activate scene**:

```yaml
action: scenic_zha.activate_scene
target:
  entity_id: select.living_room_scene
data:
  scene: Savanna sunset
  transition: 2
```

Turn a zone's **Dynamic playback** switch off to pause the dynamic scene it runs on its start
colours, and on to play it again, keeping a uniformly dimmed brightness. Starting a dynamic scene
plays it and turns the switch on. Dimming and switching the ZHA group work as usual, and a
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

### Scenic-ZHA: Dimmer Switch

Pairs a Philips Hue Dimmer switch (`RWL020`, `RWL021` or `RWL022`) on ZHA with any room: **On** cycles
through every scene configured on the room (or up to 10 scenes picked from the full Scenic-ZHA
library via **1st press** to **10th press**, playing even scenes not added to the room), and holding
**On** jumps back to the first scene. The room's light is resolved automatically from the scene select
entity; bind the dimmer to the room's ZHA group in ZHA for hardware **Off** and **Up** / **Down**
dimming.

[![Open your Home Assistant instance and show the blueprint import dialog with the Scenic-ZHA: Dimmer Switch blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/dimmer_switch.yaml)

### Scenic-ZHA: Tap Dial

Gives each of the four buttons of a Philips Hue Tap Dial (`RDM002`) a scene with its own brightness. Bind the dial to the
room's ZHA group, so dimming and switching off also work without Home Assistant.

[![Open your Home Assistant instance and show the blueprint import dialog with the Scenic-ZHA: Tap Dial blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/tap_dial.yaml)

### Routine blueprints

Six native Home Assistant automation blueprints cover everyday Hue-style lighting routines (and adapt
across timezone/DST changes). Each routine targets your rooms' Scenic-ZHA `select` entities, sets schedule
times directly with a clock picker (optional dashboard time helpers live under **Advanced**). **Scenic-ZHA: Bedtime** also has an optional
**Turn off nightlight rooms afterwards helper** (a toggle helper) and **Nightlight time helper**, and **Scenic-ZHA: Evening Lights** and **Scenic-ZHA: Coming Home** each an optional
**Minutes before sunset helper** (a number helper, minutes before sunset, 0 or more); **Scenic-ZHA: Evening Lights**
also has an optional **Fade-in time helper** (a number helper in minutes, replacing **Transition**). **Scenic-ZHA: Wake Up** also has an optional **Turn off afterwards helper** (a toggle helper) and **Turn off after helper**
(a number helper in minutes), next to its **Wake-up time helper**. Each overrides the
typed value while set, so you can change it from the dashboard, includes a
**Switches / plugs (optional)** selector under **Advanced** on **Scenic-ZHA: Evening Lights**, **Scenic-ZHA: Coming Home**,
**Scenic-ZHA: Leaving Home**, and **Scenic-ZHA: Bedtime** so smart plugs or switch entities can follow
directly without a second automation, and can fire optional custom Home Assistant events (configured via
**Start event** / **End event** under **Advanced**, alongside internal `scenic_zha_routine` bus events) for
follow-up automations.

**Scenes in routines:** **Scenic-ZHA: Evening Lights**, **Scenic-ZHA: Coming Home**, **Scenic-ZHA: Away**,
and **Scenic-ZHA: Bedtime** (**Nightlight scene**)
use a single scene dropdown (`sensor.scenic_zha_scenes`) listing all your offered and custom Scenic-ZHA scenes
by name (without room prefixes), including custom 24hr scenes, gallery or custom dynamic scenes, Hue effects,
and saved scenes, and activate the chosen scene in every selected room (via the `scenic_zha.activate_scene` action).

**Manual installation:** if you install manually instead of importing via the badges below (for example by
copying `custom_components/scenic_zha`), also copy the YAML files from `blueprints/automation/scenic_zha/`
into `<config>/blueprints/automation/scenic_zha/` on your Home Assistant instance, then reload automations
(or restart Home Assistant). Home Assistant loads blueprints from `<config>/blueprints/`, not from inside
`custom_components/`.

#### Scenic-ZHA: Wake Up

Fades one or more off rooms simultaneously through a Hue-matched sunrise (`Nightlight` at raw
brightness `2` → `Rest` at 14% → `Relax` at 40% → `Bright` at 80% → a final lift into your chosen
**Finish scene**: `Bright`, `Read`, `Cool bright`, `Concentrate`, `Energize` by default, or
`Daylight bright`), played directly via `scenic_zha.activate_scene` without needing any of those scenes
added to each room. Defaults to `07:00`, Monday–Friday, a `30 min` fade, and **Turn off afterwards** on
(`60 min` delay; optional dashboard helpers, `Starting brightness`, and `Only when someone is home` live
under **Advanced**). Handles midnight wraparound, skips already-on rooms, and cancels automatically if you
switch off or change scenes mid-fade.

[![Open your Home Assistant instance and show the blueprint import dialog with the Scenic-ZHA: Wake Up blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/wake_up.yaml)

#### Scenic-ZHA: Evening Lights

Turns currently-off rooms and **Switches / plugs (optional)** on at a configurable offset
around sunset (default `-1h`, `1800 s` / 30 min fade-in, gated by default under **Advanced** on someone
being home), and emits `evening_lights/started`. Leave **Rooms** empty to control only switches or use it
purely as an event source.

[![Open your Home Assistant instance and show the blueprint import dialog with the Scenic-ZHA: Evening Lights blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/evening_lights.yaml)

#### Scenic-ZHA: Coming Home

Turns currently-off rooms and **Switches / plugs (optional)** on when someone arrives
home from your sunset offset through the night (with presence zone and transition under **Advanced**) and
emits `coming_home/started`. Leave **Rooms** empty to control only switches or act as an event source.
The Coming Home automation has its own independent toggle on the Lights dashboard.

[![Open your Home Assistant instance and show the blueprint import dialog with the Scenic-ZHA: Coming Home blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/coming_home.yaml)

#### Scenic-ZHA: Bedtime

Fades normal lights (or a group such as Whole House) off over a configurable duration so
they finish turning off at your chosen **Bedtime** (starting **Fade-off duration** earlier), turns off any
currently-on **Switches / plugs (optional)** right at Bedtime once the fade finishes (before
`bedtime/lights_off`), and switches currently-on nightlight rooms to your chosen **Nightlight scene**
(default `Nightlight`), optionally fading them off after **Nightlight time** when **Turn off nightlight
rooms afterwards** is on (and only if they are still on that scene), or leaving them on when toggled off. Runs on
schedule on selected nights (times before `05:00` count toward the previous evening's weekday, so `00:30`
Saturday matches Friday night; emits `reason: schedule`), with fade/hold durations, presence gating, and an optional **Bedtime helper**
under **Advanced**.

[![Open your Home Assistant instance and show the blueprint import dialog with the Scenic-ZHA: Bedtime blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/bedtime.yaml)

#### Scenic-ZHA: Leaving Home

Waits a short delay after everyone leaves the presence zone, turns off selected lights and any currently-on
**Switches / plugs (optional)** (default `5 s` fade-off), and emits a `leaving_home` routine event so
other automations can switch off too (`Presence zone` and `Transition` live under **Advanced**).

[![Open your Home Assistant instance and show the blueprint import dialog with the Scenic-ZHA: Leaving Home blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/leaving_home.yaml)

#### Scenic-ZHA: Away

After the home has been empty for the delay after leaving during the evening window,
rotates **one room at a time** at random intervals to simulate presence while saving power,
resumes after Home Assistant restarts, leaves the lit room on if someone comes home, and fades
everything off at **Stop time** (**Scene**, `0` sunset offset, `23:00` **Stop time**, `10 min` delay
after leaving, `20–60 min` rotation intervals, Stop-time helper, and presence zone live under **Advanced**).

[![Open your Home Assistant instance and show the blueprint import dialog with the Scenic-ZHA: Away blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/away.yaml)

### Routine events

For smart plugs and accent switches, the simplest option is the **Switches / plugs (optional)** picker under
**Advanced** on **Scenic-ZHA: Evening Lights**, **Scenic-ZHA: Coming Home**, **Scenic-ZHA: Leaving Home**, and **Scenic-ZHA: Bedtime**.

For any other follow-up automation, all six routine blueprints provide a **Start event** selector under
**Advanced** — and **Scenic-ZHA: Wake Up**, **Scenic-ZHA: Bedtime**, and **Scenic-ZHA: Away**
also provide an **End event** selector — with three options:

- **Off** (default): no extra custom event is fired.
- **Auto**: fires `<automation_name>_started` / `<automation_name>_ended` derived
  from the automation's name (for example `evening_lights_started` or `bedtime_ended`).
- **Custom name**: type any lowercase slug (`[a-z0-9][a-z0-9_]*`, max 64 characters; reserved Home
  Assistant event names are rejected by `scenic_zha.fire_routine_event`).

`scenic_zha.fire_routine_event` is admin-only, like Home Assistant's own event firing. Automations,
including these blueprints, are fine, but a script run by a non-admin user that calls it is refused.

Each custom event carries `{ source, automation, phase, reason }` in `event_data`. Under the hood, every
routine blueprint also continues firing internal `scenic_zha_routine` bus events (`routine`, `phase`,
`reason`, `source`, `zones`).

#### Example: linking a smart plug or accent lamp

Enable **Auto** for **Start event** on your *Evening Lights* automation (producing
`evening_lights_started`) and for **End event** on *Bedtime* (`bedtime_ended`), plus **Start event**
on *Leaving Home* (`leaving_home_started`), then listen for those events:

```yaml
alias: Accent plug follows lighting routines
triggers:
  - trigger: event
    event_type: evening_lights_started
    id: turn_on
  - trigger: event
    event_type: bedtime_ended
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

[DEVELOPMENT.md](https://github.com/Picardas/scenic-zha/blob/main/DEVELOPMENT.md) explains the Zigbee
commands, the design and how to run the tests. Inspired by
[hass-scene_presets](https://github.com/Hypfer/hass-scene_presets) (Apache-2.0), which also provided the
expanded Hue gallery palette presets.

## License

[Apache-2.0](https://github.com/Picardas/scenic-zha/blob/main/LICENSE). Scenic-ZHA is an independent
project, not affiliated with Signify or Philips Hue.
