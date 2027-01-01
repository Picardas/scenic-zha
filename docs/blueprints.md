# Blueprints

Eleven automation blueprints are included for remotes, detached and bound switches, and lighting routines.

## Installing blueprints

- **Badges:** Use the import buttons below (or in the README).
- **Manual:** Copy `blueprints/automation/scenic_zha/*.yaml` into `<config>/blueprints/automation/scenic_zha/` and reload automations.

## Remote blueprints

Dimmer Switch, Tap Dial, Detached Switch, and Bound Switch Sync automations appear under their room's **Accessories** automatically (Bound Switch Sync merges into a switch card sharing the same trigger device, or shows on its own; see [Showing automations, scripts & plugs](dashboard.md#showing-automations-scripts--plugs)).

### Scenic-ZHA: Dimmer Switch (`dimmer_switch.yaml`)

- Supports Philips Hue Dimmer switches (`RWL020`, `RWL021`, `RWL022`) on ZHA.
- **Scene cycle button** (`cycle_button`): **On button** (default) or **Off / Hue button (bound RWL022)** when a bound `RWL022`'s On button toggles its group.
- Press to step through the room's scenes, or up to 10 from `sensor.scenic_zha_scenes` (via `scenic_zha.activate_scene`). Hold for the first scene.
- Bind the dimmer to the room's ZHA group for hardware **Off** and dimming.

[![Import Scenic-ZHA: Dimmer Switch](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/dimmer_switch.yaml)

### Scenic-ZHA: Tap Dial (`tap_dial.yaml`)

- Supports Philips Hue Tap Dial (`RDM002`) on ZHA.
- Each button starts a scene (optional brightness), turns off `light.*` / `switch.*` targets, or both.
- Use **Turn off** on individual bulbs, groups, or plugs to leave excluded lights on.
- Bind the dial to the room's ZHA group for hardware **Off** and dimming.

[![Import Scenic-ZHA: Tap Dial](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/tap_dial.yaml)

### Scenic-ZHA: Detached Switch (`detached_switch.yaml`)

- Works with any smart wall switch in detached mode (Sonoff `ZBMINIR2`/`ZBM5`, Aqara, Shelly, Matter, ESPHome, etc.) via Home Assistant's trigger picker—ZHA device trigger, `zha_event`, `event.*`, or `binary_sensor.*` state change—including multiple triggers for multi-way switches.
- Turns the room (or specific **Lights** inside it, leaving other lamps untouched) off when on, or starts the chosen scene from `sensor.scenic_zha_scenes` when off (default `Natural light`; leave empty to restore the last state).
- Ignores `unknown`/`unavailable` startup or reconnect transitions on state triggers.
- Keep the relay switch out of the room's ZHA light group so Scenic-ZHA does not treat it as a plug and cut mains power to smart bulbs.

[![Import Scenic-ZHA: Detached Switch](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/detached_switch.yaml)

### Scenic-ZHA: Bound Switch Sync (`bound_switch_sync.yaml`)

- Polls directly bound ZHA lights (`homeassistant.update_entity`) after a short configurable delay (default `1 s`) whenever the bound switch or remote fires, keeping Home Assistant and the Scenic-ZHA dashboard in sync for bulbs that do not support Zigbee attribute reporting (such as older Hue ZLL bulbs like `LCT015`).
- Uses Home Assistant's trigger picker (ZHA device trigger, `zha_event`, `event.*`, or `binary_sensor.*` state change) and ignores `unknown`/`unavailable` startup or reconnect transitions on state triggers.
- Pick the individual bulb `light.*` entities rather than a ZHA light group so ZHA reads each bulb's state over Zigbee; any parent group and Scenic-ZHA room update automatically.
- Uses `mode: restart` so rapid flips wait once and poll after the final toggle.

[![Import Scenic-ZHA: Bound Switch Sync](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/bound_switch_sync.yaml)

## Routine blueprints

Shared conventions:

- **Leaving Home** and **Bedtime** fade off `light.*` entities.
- **Wake Up** finishes on one of 6 fixed whites (`Bright`, `Read`, `Cool bright`, `Concentrate`, `Energize`, `Daylight bright`) after `Nightlight` → `Rest` → `Relax` → `Bright`.
- **Evening Lights**, **Coming Home**, **Nightlight**, and **Away** pick from `sensor.scenic_zha_scenes` and call `scenic_zha.activate_scene` (room-only Saved scenes apply only to their own room).
- **Wake Up** accepts an optional **Lights** list to limit selected room(s) to specific bulbs (e.g. table/bedside lamps while leaving ceiling lights off); rooms with no listed light still act as whole rooms. **Evening Lights**, **Coming Home**, and **Nightlight** use per-room light exclusions configured in the scene editor (**Lights** chips).
- Safe across timezone and DST changes.
- **Wake Up**, **Evening Lights**, and **Bedtime** catch up after Home Assistant restarts if a scheduled start was missed within the last 15 minutes (scaling remaining fade time).
- Optional **Advanced** inputs add dashboard helpers (overriding typed values while set) and **Switches / plugs** (Evening Lights, Coming Home, Leaving Home, Bedtime).

### Scenic-ZHA: Wake Up (`wake_up.yaml`)

Fades unlit rooms through a sunrise, skipping already-on rooms and cancelling if changed mid-fade.

- **Defaults:** `07:00`, Mon–Fri, finish `Energize`, `30 min` fade, **Turn off afterwards** `on` (`60 min`), **Only when someone is home** `on`.
- **Helpers:** Wake-up time, Turn off afterwards, Turn off after.
- **Routine event:** `wake_up`.

[![Import Scenic-ZHA: Wake Up](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/wake_up.yaml)

### Scenic-ZHA: Evening Lights (`evening_lights.yaml`)

Turns unlit rooms and optional plugs on around sunset. Leave **Rooms** empty to control only plugs or emit events.

- **Defaults:** `Natural light`, `-1h` sunset offset, `1800 s` (`30 min`) fade-in, **Only when someone is home** `on`.
- **Helpers:** Minutes before sunset, Fade-in time (minutes).
- **Routine event:** `evening_lights`.

[![Import Scenic-ZHA: Evening Lights](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/evening_lights.yaml)

### Scenic-ZHA: Coming Home (`coming_home.yaml`)

Turns unlit rooms and optional plugs on when someone arrives between your sunset offset and sunrise. Leave **Rooms** empty for plugs or events only.

- **Defaults:** `Natural light`, `-1h` sunset offset, `5 s` fade-in, `0 min` fade-in duration, **Late-night behaviour** `Keep normal scene` (`Dimmed`, `00:00`).
- **Fade-in duration:** Share this helper with **Evening Lights** so arrivals join mid-fade via `brightness_scale` and finish over the remaining time.
- **Late-night behaviour:** **Keep normal scene**, **Use late-night scene**, or **Do nothing** until sunrise (before/after-midnight cutoffs work).
- **Helpers:** Minutes before sunset, Fade-in time (minutes), Late-night start.
- **Routine event:** `coming_home`.

[![Import Scenic-ZHA: Coming Home](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/coming_home.yaml)

### Scenic-ZHA: Bedtime (`bedtime.yaml`)

Fades lights off to finish at **Bedtime** (times before `05:00` count as the previous evening's weekday) and turns plugs off afterwards. Emits `scenic_zha_routine` events (`routine: bedtime`, `phase: started` after starting the fade and `phase: finished` when done) to chain one or more **Nightlight** automations. Create two automations for separate weekday and weekend times.

- **Defaults:** `23:00`, Mon–Sun, `15 min` fade-off, **Only when someone is home** `on`.
- **Helpers:** Bedtime.
- **Routine event:** `bedtime`.

[![Import Scenic-ZHA: Bedtime](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/bedtime.yaml)

### Scenic-ZHA: Nightlight (`nightlight.yaml`)

Starts a dim scene on selected rooms from any trigger (such as Bedtime's `scenic_zha_routine` event with `routine: bedtime` and `phase: started` or `finished`, a fixed time, or a switch) and optionally fades them off later if untouched. Create separate Nightlight automations when some lights should auto-turn off (e.g. upstairs landing) and others should stay on (e.g. a bedside lamp).

- **Defaults:** `Nightlight`, `5 s` fade, **Only if already on** `off`, **Turn off afterwards** `on` (`30 min`), **Only when someone is home** `on`.
- **Helpers:** Turn off afterwards, Nightlight time (minutes).
- **Routine event:** `nightlight`.

[![Import Scenic-ZHA: Nightlight](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/nightlight.yaml)

### Scenic-ZHA: Leaving Home (`leaving_home.yaml`)

Turns selected lights and currently-on plugs off after everyone leaves the presence zone.

- **Defaults:** `2 min` delay, `5 s` fade-off.
- **Routine event:** `leaving_home`.

[![Import Scenic-ZHA: Leaving Home](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/leaving_home.yaml)

### Scenic-ZHA: Away (`away.yaml`)

Rotates one room at a time at random intervals while nobody is home during the evening window, resumes after restarts, leaves the lit room on if someone returns, and fades everything off at **Stop time**.

- **Defaults:** `Natural light`, sunset (`0` offset), stop `23:00`, `10 min` delay after leaving, `20–60 min` per room.
- **Helpers:** Stop time.
- **Routine event:** `away`.

[![Import Scenic-ZHA: Away](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/away.yaml)

## Routine events

Every routine blueprint emits `scenic_zha_routine` bus events carrying `{ routine, phase, reason, source, zones }`:

- **`routine`:** `wake_up`, `evening_lights`, `coming_home`, `bedtime`, `nightlight`, `leaving_home`, or `away`.
- **`phase`:** `started`, `finished` (Wake Up, Bedtime, Nightlight, and Away when someone returns), `cancelled` (Wake Up), or `lights_off` (Away at **Stop time**).
- **`source`:** the automation entity ID (e.g. `automation.bedtime`).

### Example: linking a plug with `scenic_zha_routine`

```yaml
alias: Accent plug follows lighting routines
triggers:
  - trigger: event
    event_type: scenic_zha_routine
    event_data:
      routine: evening_lights
      phase: started
    id: turn_on
  - trigger: event
    event_type: scenic_zha_routine
    event_data:
      routine: bedtime
      phase: finished
    id: turn_off
  - trigger: event
    event_type: scenic_zha_routine
    event_data:
      routine: leaving_home
      phase: started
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
