// Shared live singleton registries across dashboard modules.

const lightBars = new Set();
const sceneTiles = new Set();

// Local immediate unresponsive marks (entity_id -> hass.states[id] reference at failure),
// layered with backend-synced `shared.data.unresponsive_lamps`. Cleared automatically
// if the entity's HA state object changes, or when a ping/command succeeds.
const localUnresponsive = new Map();

// The tile last tapped per zone_id, shown optimistically until the select
// entity reports it or PENDING_MS elapses.
const pickedTiles = new Map();


// ---- Shared settings -----------------------------------------------------

// Shared across every dashboard via `scenic_zha/subscribe`:
//   layouts:                { "<zone_id>": { order: [...] } }
//   room_order:             [ "<zone_id>", ... ]
//   smart_slots:            { "<zone_id>": { "<smart_key>": { slot_key, slot_label, rgb_colors } } }
//   zone_scenes:            { "<zone_id>": [ { key, kind, name, icon, ... }, ... ] }
//   lamp_scenes:            { "<entity_id>": { ... } }
//   lamp_effects:           { "<entity_id>": string }
//   switches:               [ { entity_id, name, kind, zone_ids: [...], scenes: [...], config_id? }, ... ]
//   room_automations:       [ { entity_id, helpers: [...], zone_ids: [...], config_id? }, ... ]
//   automation_order: [entity_id, ...]
//   zone_accessory_orders:  { "<zone_id>": [entity_id, ...] }
//   config_revision:        number
const shared = { data: null, cards: new Set(), listeners: new Set(), connection: null, onReady: null, unsub: null, generation: 0, retry: null, onWake: null };

const openRoutineSheets = new Set();

const openSheets = new Set();

const openPickers = new Set();

export { lightBars, localUnresponsive, openPickers, openRoutineSheets, openSheets, pickedTiles, sceneTiles, shared };
