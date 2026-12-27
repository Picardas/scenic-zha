# Blueprints

Eight Home Assistant automation blueprints are included for remotes and lighting routines.

## Installing blueprints

- **Badges:** Use the import buttons below (or in the README).
- **Manual:** Copy the YAML files from `blueprints/automation/scenic_zha/` into `<config>/blueprints/automation/scenic_zha/` and reload automations (or restart Home Assistant).

## Remote blueprints

Dimmer Switch and Tap Dial automations appear under their room's **Accessories** on the **Lights** dashboard automatically (see [Lights dashboard: Showing automations & scripts](dashboard.md#showing-automations--scripts)).

### Scenic-ZHA: Dimmer Switch (`dimmer_switch.yaml`)

- Supports Philips Hue Dimmer switches (`RWL020`, `RWL021`, `RWL022`) on ZHA.
- **On** cycles through the room's scenes, or up to 10 scenes picked from `sensor.scenic_zha_scenes` (scenes added to your rooms, run via `scenic_zha.activate_scene` so transitions, custom schedules, and library fallback still work).
- Hold **On** to jump back to the first scene.
- Bind the dimmer to the room's ZHA group in ZHA for hardware **Off** and **Up** / **Down** dimming.

[![Import Scenic-ZHA: Dimmer Switch](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/dimmer_switch.yaml)

### Scenic-ZHA: Tap Dial (`tap_dial.yaml`)

- Supports Philips Hue Tap Dial (`RDM002`) on ZHA.
- Assigns a scene, optional brightness, and optional **Turn off** targets (`light.*` and `switch.*`, multi-select) to each of the four buttons — a button can start a scene, turn off selected lights/groups/plugs, or do both.
- Selecting individual rooms, bulbs, or plugs in **Turn off** lets you leave excluded lights on (for example, turning off every other room plus the bedroom ceiling light while leaving a bedside lamp on).
- Bind the dial to the room's ZHA group in ZHA for hardware dimming and **Off**.

[![Import Scenic-ZHA: Tap Dial](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/tap_dial.yaml)

## Routine blueprints

All six routines share the same conventions:

- **Leaving Home** and **Bedtime** fade-off target `light.*` entities; **Wake Up** picks its finish scene from 6 fixed whites (`Bright`, `Read`, `Cool bright`, `Concentrate`, `Energize`, `Daylight bright`) and retains direct sunrise-step access (`Nightlight` → `Rest` → `Relax` → `Bright` → **Finish scene**); the four scene routines (**Evening Lights**, **Coming Home**, **Bedtime** nightlight, and **Away**) pick from `sensor.scenic_zha_scenes` (scenes added to your rooms) and run them via `scenic_zha.activate_scene` (keeping transitions, custom schedules, and library fallback across rooms; room-only Saved scenes apply only to the room where they were saved).
- Safe across timezone and DST changes.
- Optional dashboard helpers live under **Advanced** and override the typed value while set.
- Optional **Switches / plugs** live under **Advanced** on **Evening Lights**, **Coming Home**, **Leaving Home**, and **Bedtime**.
- Optional **Start event** (and **End event** on Wake Up, Bedtime, and Away) live under **Advanced**.
- See [Lights dashboard: Showing automations & scripts](dashboard.md#showing-automations--scripts) to show routine automations and their helpers on the dashboard.

### Scenic-ZHA: Wake Up (`wake_up.yaml`)

Fades unlit rooms up through a sunrise (`Nightlight` → `Rest` → `Relax` → `Bright` → **Finish scene**), skipping already-on rooms and cancelling if a room is switched off or changed mid-fade.

- **Defaults:** `07:00`, Monday–Friday, finish `Energize`, `30 min` fade, **Turn off afterwards** `on` (`60 min`), **Only when someone is home** `on`.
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

Turns unlit rooms and optional plugs on when someone arrives home from your sunset offset through the night. Leave **Rooms** empty to control only plugs or emit events.

- **Defaults:** `Natural light`, `-1h` sunset offset, `5 s` fade-in, `0 min` fade-in duration (turn straight on), **Late-night behaviour** `Keep normal scene` (`Dimmed`, `00:00`).
- **Fade-in duration (optional):** Set **Fade-in duration** (or share the **Fade-in time helper** with **Evening Lights**) so arrivals during an evening fade join at the current brightness via `brightness_scale` and smoothly finish fading over the remaining time.
- **Late-night behaviour:** Choose **Keep normal scene**, **Use late-night scene** (switches to **Late-night scene** from **Late-night start** until sunrise), or **Do nothing** (skips arrivals between **Late-night start** and sunrise). Cutoffs before or after midnight (for example `23:00`, `00:00`, `01:00`) are supported.
- **Helpers:** Minutes before sunset, Fade-in time (minutes), Late-night start.
- **Routine event:** `coming_home`.

[![Import Scenic-ZHA: Coming Home](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/coming_home.yaml)

### Scenic-ZHA: Bedtime (`bedtime.yaml`)

Fades lights off to finish at **Bedtime** (times before `05:00` count toward the previous evening's weekday), turns off plugs once the fade finishes, and switches already-on nightlight rooms to your **Nightlight scene**. Create two automations if you want separate weekday and weekend times.

- **Defaults:** `23:00`, Monday–Sunday, `15 min` fade-off, `Nightlight`, **Turn off nightlight rooms afterwards** `on` (`30 min`).
- **Helpers:** Bedtime, Use nightlights, Turn off nightlight rooms afterwards, Nightlight time.
- **Routine event:** `bedtime`.

[![Import Scenic-ZHA: Bedtime](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/bedtime.yaml)

### Scenic-ZHA: Leaving Home (`leaving_home.yaml`)

Turns selected lights and currently-on plugs off after everyone leaves the presence zone.

- **Defaults:** `2 min` delay, `5 s` fade-off.
- **Routine event:** `leaving_home`.

[![Import Scenic-ZHA: Leaving Home](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/leaving_home.yaml)

### Scenic-ZHA: Away (`away.yaml`)

While nobody is home during the evening window, rotates one room at a time at random intervals, resumes after restarts, leaves the lit room on if someone returns, and fades everything off at **Stop time**.

- **Defaults:** `Natural light`, sunset (`0` offset), stop `23:00`, `10 min` delay after leaving, `20–60 min` per room.
- **Helpers:** Stop time.
- **Routine event:** `away`.

[![Import Scenic-ZHA: Away](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/away.yaml)

## Routine events

Each **Start event** / **End event** selector supports three modes:

- **Off** (default): no extra custom event is fired.
- **Auto:** fires `<automation_name>_started` / `<automation_name>_ended` derived from the automation's name (for example `evening_lights_started` or `bedtime_ended`).
- **Custom name:** any lowercase slug (`[a-z0-9][a-z0-9_]*`, max 64 characters; reserved Home Assistant names are rejected).

Custom events carry `{ source, automation, phase, reason }` in `event_data`. Every routine also emits internal `scenic_zha_routine` bus events (`routine`, `phase`, `reason`, `source`, `zones`). `scenic_zha.fire_routine_event` is admin-only (automations are allowed; scripts started by non-admin users are refused).

### Example: linking a plug with Auto events

Enable **Auto** for **Start event** on *Evening Lights* and *Leaving Home*, and for **End event** on *Bedtime*:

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
