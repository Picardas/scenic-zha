# Backlog

## Open

- **Warn when a routine targets a scene missing from a selected room/zone**
  Surface a clear warning (e.g., Home Assistant log warning / Repair issue, and/or an inline warning
  indicator on the dashboard Automations section) whenever an automation created from a ZHA Scenes
  blueprint (`At sunset`, `Coming home`, `Mimic presence`, `Wake up with light`, `Go to sleep`)
  references a scene key (such as `natural_light`, `nightlight`, `rest`, `relax`, or `energize`)
  that is not currently enabled on one or more of its configured rooms/zones, instead of silently
  skipping those rooms.

- **GUI-friendly routine tracking for smart plugs & other automations (no manual event typing)**
  Allow users to tie smart plugs, switches, or follow-up automations to ZHA Scenes routines purely
  through Home Assistant GUI dropdowns without typing `zha_scenes_routine` event YAML. Options to
  evaluate/implement:
  1. Native `event.zha_scenes_routine` entity exposed by `zha_scenes` with selectable event types
     (`at_sunset`, `coming_home`, `leaving_home`, `goodnight_started`, `goodnight_lights_off`, etc.).
  2. Optional switches/plugs picker directly inside the routine blueprints (`At sunset`,
     `Coming home`, `Leaving home`, `Go to sleep`).
  3. Companion "Follow a routine" blueprint with dropdown selectors for the routine and target
     switches/actions.
