// Shared live singleton registries across dashboard modules.

import type {
  HassEntity,
  PickedTileEntry,
  PickerLike,
  Refreshable,
  RoutineCardLike,
  SharedState,
  SheetLike,
} from "./types.ts";

export const lightBars = new Set<Refreshable>();
export const sceneTiles = new Set<Refreshable>();

// Local immediate unresponsive marks (entity_id -> hass.states[id] reference at failure),
// layered with backend-synced `shared.data.unresponsive_lamps`. Cleared automatically
// if the entity's HA state object changes, or when a ping/command succeeds.
export const localUnresponsive = new Map<string, HassEntity>();

// The tile last tapped per zone_id, shown optimistically until the select
// entity reports it or PENDING_MS elapses.
export const pickedTiles = new Map<string, PickedTileEntry>();

// ---- Shared settings -----------------------------------------------------

// Shared across every dashboard via `scenic_zha/subscribe`:
//   layouts:                { "<zone_id>": { order: [...] } }
//   room_order:             [ "<zone_id>", ... ]
//   zone_scenes:            { "<zone_id>": [ { key, kind, name, ... }, ... ] }
//   lamp_scenes:            { "<entity_id>": { ... } }
//   lamp_effects:           { "<entity_id>": string }
//   switches:               [ { entity_id, name, kind, zone_ids: [...], scenes: [...], config_id? }, ... ]
//   room_automations:       [ { entity_id, helpers: [...], zone_ids: [...], config_id? }, ... ]
//   automation_order:       [entity_id, ...]
//   zone_accessory_orders:  { "<zone_id>": [entity_id, ...] }
//   config_revision:        number
export const shared: SharedState = {
  data: null,
  cards: new Set(),
  listeners: new Set(),
  connection: null,
  onReady: null,
  unsub: null,
  generation: 0,
  retry: null,
  onWake: null,
};

export const openRoutineSheets = new Set<RoutineCardLike>();

export const openSheets = new Set<SheetLike>();

export const openPickers = new Set<PickerLike>();
