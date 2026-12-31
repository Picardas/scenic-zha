# Scenic-ZHA

Originally based on [ZHA Scenes](https://github.com/marcelveldt/zha-scenes) by Marcel van der Veldt. Changes are entirely vibe coded to create a Hue-like experience.

<!-- ha-marketplace:exclude-start -->
[![Open your Home Assistant instance and show Scenic-ZHA in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Picardas&repository=scenic-zha&category=integration)
<!-- ha-marketplace:exclude-end -->

<p><img width="200" src="docs/images/overview-dark.png" alt="Overview, dark"> <img width="200" src="docs/images/room-dark.png" alt="Room, dark"> <img width="200" src="docs/images/light-dark.png" alt="Light, dark"> <img width="200" src="docs/images/room-light.png" alt="Room, light"></p>

## Features

- **Scenes stored in the lamps:** Recalls a room with one Zigbee group command and runs dynamic animations directly on Hue colour lamps.
- **24-hour schedules:** Three built-in schedules (**Natural light**, **Golden hours**, **Nature's colours**) plus custom schedules with automatic catch-up when a lamp powers back on.
- **Standard scenes & native Hue effects:** Ten white scenes on any ZHA light, plus the ten firmware effects on Signify's `0xFC03` cluster.
- **Dynamic & custom scenes:** 133 gallery scenes, saved room states, and custom static or dynamic scenes with a 12-step speed slider and wide-Kelvin (`1000–20000 K`) white support.
- **Lights dashboard & card:** Sidebar dashboard (`/lights`, or `/scenic-zha-lights` if taken) and `custom:scenic-zha-light-card` for all users, with admin-only editing.
- **Blueprints:** Four switch blueprints (Dimmer Switch, Tap Dial, Detached Switch, Bound Switch Sync) and seven routine blueprints (Wake Up, Evening Lights, Coming Home, Bedtime, Nightlight, Leaving Home, Away).

## Requirements

- Home Assistant 2026.11 or newer, with ZHA.
- Standard and saved scenes work on ZHA lights that support scenes (in standard scenes, on/off lights turn on for 100%-brightness scenes and off for dimmer ones).
- Dynamic scenes and native effects need Hue colour lamps with up-to-date firmware; other lights in the same room get a static colour or white.

## Installation

1. Select the Marketplace button above, or add `https://github.com/Picardas/scenic-zha` under **Settings > Marketplace** as a custom *Integration* repository.
2. Download **Scenic-ZHA** and restart Home Assistant. (Manual install: copy `custom_components/scenic_zha` into `<config>/custom_components/` and restart.)

## Getting started

1. Go to **Settings > Devices & services > Add integration** and add **Scenic-ZHA**.
2. Rooms come from ZHA automatically (groups of two or more lights, plus standalone lights; groups containing other rooms stay as **Whole House**). Adding or removing rooms reloads Scenic-ZHA after 5 seconds while keeping existing scenes; membership changes inside existing rooms update live.
3. Open the **Lights** dashboard, or use each room's **Scene** select and `scene.*` entities.
4. *(Optional)* Set **Dashboard label** or **Scene images folder** under **Configure > Home Assistant** (see [docs/dashboard.md](https://github.com/Picardas/scenic-zha/blob/main/docs/dashboard.md)).

## Blueprints

| Blueprint | Purpose | Import |
|---|---|---|
| **Dimmer Switch** | Cycle room or selected scenes on `RWL020`/`RWL021`/`RWL022`. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/dimmer_switch.yaml) |
| **Tap Dial** | Assign a scene, brightness, and/or turn-off targets to each button on `RDM002`. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/tap_dial.yaml) |
| **Detached Switch** | Toggle a room (or specific lights) off or on to a chosen scene from any detached switch. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/detached_switch.yaml) |
| **Bound Switch Sync** | Poll directly bound non-reporting lights (e.g. Hue `LCT015`) after a switch fires. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/bound_switch_sync.yaml) |
| **Wake Up** | Sunrise fade finishing at wake-up time (default `07:00`, Mon–Fri). | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/wake_up.yaml) |
| **Evening Lights** | Turn unlit rooms/lights and plugs on around sunset (default `30 min` fade). | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/evening_lights.yaml) |
| **Coming Home** | Turn unlit rooms/lights and plugs on when someone arrives after dark. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/coming_home.yaml) |
| **Bedtime** | Fade lights and plugs off to finish at bedtime; emits events for nightlights. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/bedtime.yaml) |
| **Nightlight** | Start a nightlight scene on rooms/lights from any trigger and optionally auto-turn off. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/nightlight.yaml) |
| **Leaving Home** | Turn lights and plugs off after everyone leaves. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/leaving_home.yaml) |
| **Away** | Rotate one room at a time while empty in the evening. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/away.yaml) |

## Automations

Use `scene.turn_on`, `scenic_zha.activate`, or `scenic_zha.activate_scene` (any scene by name on a room's `select` entity, with optional brightness, transition, speed, dynamic, and colour preset overrides):

```yaml
action: scenic_zha.activate_scene
target:
  entity_id: select.living_room_scene
data:
  scene: Savanna sunset
  transition: 2
```

## Documentation

- [Lights dashboard & configuration](https://github.com/Picardas/scenic-zha/blob/main/docs/dashboard.md)
- [Blueprints & routine events](https://github.com/Picardas/scenic-zha/blob/main/docs/blueprints.md)
- [Actions & state tracking](https://github.com/Picardas/scenic-zha/blob/main/docs/automations.md)
- [Development & architecture](https://github.com/Picardas/scenic-zha/blob/main/DEVELOPMENT.md)

## License

Inspired by [hass-scene_presets](https://github.com/Hypfer/hass-scene_presets) (Apache-2.0), which also provided the expanded Hue gallery palette presets. [Apache-2.0](https://github.com/Picardas/scenic-zha/blob/main/LICENSE). Scenic-ZHA is an independent project, not affiliated with Signify or Philips Hue.
