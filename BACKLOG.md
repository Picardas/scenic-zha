# Backlog

## Open

_None._

## Done

- **Warn when a routine targets a scene missing from a selected room/zone**
  Implemented proactive inspection of ZHA Scenes routine blueprints (`At sunset`, `Coming home`,
  `Mimic presence`, `Wake up with light`, `Go to sleep`) with inline amber warning banners on the
  dashboard Automations card, auto-clearing Home Assistant Repairs issues, and runtime
  `system_log.write` warnings (`custom_components.zha_scenes.blueprints`).

- **GUI-friendly routine tracking for smart plugs & other automations (no manual event typing)**
  Implemented the native `event.zha_scenes_routine` Home Assistant `EventEntity` (12 typed
  milestones pickable with the **Event received** UI trigger) and an optional **Switches / plugs
  (optional)** picker directly inside **At sunset**, **Coming home**, **Leaving home**, and
  **Go to sleep**.
