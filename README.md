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
- **Dynamic & custom scenes:** 133 gallery scenes (multi-category), plus saved states and custom static or dynamic scenes with a 12-step dynamic speed slider and wide-Kelvin (`1000–20000 K`) white support.
- **Lights dashboard & card:** Sidebar dashboard for all users and a `custom:scenic-zha-light-card` card, with sub-category browsing, pre-add configuration, per-room editing, and live preview for administrators.
- **Blueprints:** Two remote blueprints (Dimmer Switch, Tap Dial) and six routine blueprints (Wake Up, Evening Lights, Coming Home, Bedtime, Leaving Home, Away).

## Requirements

- Home Assistant 2026.11 or newer, with ZHA.
- Standard and saved scenes work on ZHA lights that support scenes (on/off lights turn on at full brightness in standard scenes and off in others).
- Dynamic scenes and native effects need Hue colour lamps with up-to-date firmware; other lights in the same room get a static colour or white.

## Installation

1. Select the Marketplace button above, or add `https://github.com/Picardas/scenic-zha` under **Settings > Marketplace** as a custom *Integration* repository.
2. Download **Scenic-ZHA** and restart Home Assistant.

Manual install: copy `custom_components/scenic_zha` into `<config>/custom_components/` and restart Home Assistant.

## Getting started

1. Go to **Settings > Devices & services > Add integration** and add **Scenic-ZHA**.
2. Rooms are detected automatically from ZHA (groups with two or more lights, plus single lights not in any room group; groups containing other rooms stay as **Whole House**).
3. Open the **Lights** dashboard, or use each room's **Scene** select and `scene.*` entities.
4. *(Optional)* To show automations or scripts on the **Lights** dashboard, choose a Home Assistant label under **Configure > Home Assistant > Automations label** and assign that label to the automations and scripts you want shown (leave empty to hide them). You can also set **Configure > Home Assistant > Scene images folder** to a `/config/www` subfolder of `<scene_key>.webp`/`.jpg`/`.png` images to replace generated tile washes.

When ZHA groups or lights change, Scenic-ZHA reloads after 5 seconds and keeps existing scenes for rooms that remain.

## Lights dashboard

A **Lights** dashboard is added automatically to the sidebar for all users (`/lights`, or `/scenic-zha-lights` if `lights` is already taken). Only the room and overview edit controls are admin-only.

Automations and scripts appear on Overview, Room, and Light pages only when they carry the Home Assistant label chosen in **Configure > Home Assistant > Automations label** (routed automatically with no duplicates; **Dimmer Switch** and **Tap Dial** automations appear under their room's **Accessories** without needing the label).

See [docs/dashboard.md](https://github.com/Picardas/scenic-zha/blob/main/docs/dashboard.md) for pages, editing, the `custom:scenic-zha-light-card` card, card recolouring, the automations label, and **Configure** options.

## Blueprints

| Blueprint | Purpose | Import |
|---|---|---|
| **Dimmer Switch** | Cycle room or library scenes on `RWL020`/`RWL021`/`RWL022`. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/dimmer_switch.yaml) |
| **Tap Dial** | Assign a scene and brightness to each button on `RDM002`. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/tap_dial.yaml) |
| **Wake Up** | Sunrise fade finishing at wake-up time (default `07:00`, Mon–Fri). | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/wake_up.yaml) |
| **Evening Lights** | Turn off rooms and plugs on around sunset (default `30 min` fade). | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/evening_lights.yaml) |
| **Coming Home** | Turn off rooms and plugs on when arriving after dark. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/coming_home.yaml) |
| **Bedtime** | Fade lights off at bedtime and optionally hold nightlight rooms. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/bedtime.yaml) |
| **Leaving Home** | Turn lights and plugs off after everyone leaves. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/leaving_home.yaml) |
| **Away** | Rotate one room at a time while empty in the evening. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https://github.com/Picardas/scenic-zha/blob/main/blueprints/automation/scenic_zha/away.yaml) |

See [docs/blueprints.md](https://github.com/Picardas/scenic-zha/blob/main/docs/blueprints.md) for defaults, dashboard helpers, manual installation, and routine events.

## Automations

Use `scene.turn_on`, `scenic_zha.activate` (overrides for brightness, `brightness_scale`, transition, speed, dynamic, or effect preset), or `scenic_zha.activate_scene` (any library or room scene by name on a room's `select` entity):

```yaml
action: scenic_zha.activate_scene
target:
  entity_id: select.living_room_scene
data:
  scene: Savanna sunset
  transition: 2
```

See [docs/automations.md](https://github.com/Picardas/scenic-zha/blob/main/docs/automations.md) for all actions, **Dynamic playback**, state tracking, and `previous_option`.

## Documentation

- [Lights dashboard & configuration](https://github.com/Picardas/scenic-zha/blob/main/docs/dashboard.md)
- [Blueprints & routine events](https://github.com/Picardas/scenic-zha/blob/main/docs/blueprints.md)
- [Actions & state tracking](https://github.com/Picardas/scenic-zha/blob/main/docs/automations.md)
- [Development & architecture](https://github.com/Picardas/scenic-zha/blob/main/DEVELOPMENT.md)

## License

Inspired by [hass-scene_presets](https://github.com/Hypfer/hass-scene_presets) (Apache-2.0), which also provided the expanded Hue gallery palette presets.

[Apache-2.0](https://github.com/Picardas/scenic-zha/blob/main/LICENSE). Scenic-ZHA is an independent project, not affiliated with Signify or Philips Hue.
