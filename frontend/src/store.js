import { CARD_RETRY_S, CARD_TRIES, DOMAIN, SHARED_RETRY_S, SHARED_TRIES } from "./constants.js";
import { preloadSceneImages } from "./images.js";
import { reconcileUnresponsive } from "./offline.js";
import { lightBars, pickedTiles, shared } from "./state.js";
import { statesChanged } from "./ui.js";

// ---- Setup & zone helpers ------------------------------------------------

let setupAsked = null;
let lastSetup = null;
let setupSeq = 0;
let setupPreloaded = false;
let preloadWanted = false;

function loadSetup(hass, force = false, { preload = true } = {}) {
  if (hass) roomsHass = hass;
  if (preload) preloadWanted = true;
  if (force || !setupAsked) {
    const seq = ++setupSeq;
    setupPreloaded = false;
    const revBefore = shared.data?.config_revision ?? null;
    const req = hass.callWS({ type: `${DOMAIN}/config` }).then((setup) => {
      if (seq !== setupSeq) return lastSetup || setup;
      const fresh = Boolean(lastSetup);
      lastSetup = setup;
      if (preloadWanted) {
        setupPreloaded = true;
        preloadSceneImages((setup?.zones || []).flatMap((z) => z.scenes || []));
      }
      roomNames = setupNames(hass, setup);
      if (revBefore != null && lastConfigRevision == null) lastConfigRevision = revBefore;
      if (fresh) notifySharedCards(); // the open cards take the new setup
      return setup;
    }).catch((err) => {
      if (setupAsked === req) setupAsked = null;
      throw err;
    });
    setupAsked = req;
  } else if (preloadWanted && lastSetup && !setupPreloaded) {
    setupPreloaded = true;
    preloadSceneImages((lastSetup?.zones || []).flatMap((z) => z.scenes || []));
  }
  return setupAsked;
}

// Rooms change while a page is open: Scenic-ZHA finds rooms added or removed (the zone ids
// it pushes, see subscribeShared), group members change (config_revision), and rooms, lamps,
// plugs and areas get renamed in Home Assistant. Either way the setup is loaded afresh,
// once for all cards, and they rebuild from it.
let roomNames = null; // the names the setup was loaded with
let roomIdsTried = null;
let roomsHass = null; // the newest hass a room or the app was given
let lastConfigRevision = null;
const setupNames = (hass, setup) => JSON.stringify((setup?.zones ?? []).map((z) => [
  hass?.states?.[z.light_entity_id]?.attributes?.friendly_name ?? null,
  hass?.areas?.[z.area_id]?.name ?? null,
  ...(z.lamps ?? []).map((l) => hass?.states?.[l.entity_id]?.attributes?.friendly_name ?? null),
  ...(z.plugs ?? []).map((p) => hass?.states?.[p.entity_id]?.attributes?.friendly_name ?? null),
]));

function checkRooms(hass = roomsHass) {
  roomsHass = hass;
  if (!hass || !lastSetup) return;
  const ids = shared.data && Object.keys(shared.data.zone_scenes || {}).sort().join();
  // Ids that never match (a zone without a light isn't in the setup) are tried once.
  const newIds = ids && ids !== lastSetup.zones.map((z) => String(z.zone_id)).sort().join() && ids !== roomIdsTried;
  const rev = shared.data?.config_revision ?? null;
  if (rev != null && lastConfigRevision == null) lastConfigRevision = rev;
  const revChanged = rev != null && lastConfigRevision != null && rev !== lastConfigRevision;
  const names = setupNames(hass, lastSetup);
  if (!newIds && !revChanged && names === roomNames) return;
  const prevIds = roomIdsTried;
  const prevRev = lastConfigRevision;
  const prevNames = roomNames;
  if (newIds) roomIdsTried = ids;
  if (revChanged) lastConfigRevision = rev;
  roomNames = names; // asked once per change, restored if the load fails
  loadSetup(hass, true).catch(() => {
    if (newIds && roomIdsTried === ids) roomIdsTried = prevIds;
    if (revChanged && lastConfigRevision === rev) lastConfigRevision = prevRev;
    if (roomNames === names) roomNames = prevNames;
  });
}

// Count non-umbrella zones per non-null area_id.
function areaCounts(zones) {
  const counts = new Map();
  for (const z of zones || []) {
    if (!z.umbrella && z.area_id) {
      counts.set(z.area_id, (counts.get(z.area_id) || 0) + 1);
    }
  }
  return counts;
}

// If exactly one non-umbrella zone occupies an area with an area_name, use
// the area's display name and icon; otherwise use the zone's own name/icon.
function zoneDisplay(zone, counts) {
  if (!zone.umbrella && zone.area_id && counts.get(zone.area_id) === 1 && zone.area_name) {
    return {
      name: zone.area_name,
      icon: zone.area_icon || zone.icon || "mdi:lightbulb-group",
    };
  }
  return {
    name: zone.name,
    icon: zone.icon || (zone.umbrella ? "mdi:home" : "mdi:lightbulb-group"),
  };
}

function mergeZonePlugs(zonePlugs, labelledPlugs) {
  const seen = new Set();
  const out = [];
  for (const plug of [...(zonePlugs ?? []), ...(labelledPlugs ?? [])]) {
    if (!plug?.entity_id || seen.has(plug.entity_id)) continue;
    seen.add(plug.entity_id);
    out.push(plug);
  }
  return out;
}

// The light bar config for a room's header: its light, and its lamps when it has several.
function zoneHead(zone, display, allZones = lastSetup?.zones) {
  const lamps = Array.isArray(zone.lamps) ? zone.lamps : [];
  const lampIds = lamps.map((l) => l.entity_id).filter(Boolean);
  const hasMembers = lampIds.length > 1 || (zone.is_group && lampIds.length === 1 && lampIds[0] !== zone.light_entity_id);
  let plugEntities = [];
  if (!zone.is_group) {
    plugEntities = [...new Set((zone.plugs || []).map((p) => p.entity_id).filter(Boolean))];
  } else if (zone.umbrella && Array.isArray(allZones)) {
    const zoneLampIds = new Set(lampIds);
    const seen = new Set();
    for (const z of allZones) {
      if (z.is_group || !z.plugs?.length) continue;
      const innerMatch = (z.light_entity_id && zoneLampIds.has(z.light_entity_id))
        || (Array.isArray(z.lamps) && z.lamps.some((l) => l.entity_id && zoneLampIds.has(l.entity_id)));
      if (!innerMatch) continue;
      for (const p of z.plugs) {
        if (p?.entity_id && !seen.has(p.entity_id)) {
          seen.add(p.entity_id);
          plugEntities.push(p.entity_id);
        }
      }
    }
  }
  return {
    type: "custom:scenic-zha-light-bar",
    entity: zone.light_entity_id,
    ...(hasMembers ? {
      member_entities: lampIds,
      member_meta: Object.fromEntries(
        lamps
          .filter((l) => l.entity_id)
          .map((l) => [l.entity_id, { signify: Boolean(l.signify), dimmable: l.kind !== "on_off" }]),
      ),
    } : {}),
    ...(plugEntities.length ? { plug_entities: plugEntities } : {}),
    name: display.name,
    icon: display.icon,
    zone_id: String(zone.zone_id),
    select_entity_id: zone.select_entity_id || null,
    scenes: zone.scenes || [],
    has_signify: Boolean(zone.has_signify),
    umbrella: Boolean(zone.umbrella),
  };
}

function findZone(setup, config) {
  const zones = setup?.zones || [];
  if (config.zone_id != null && config.zone_id !== "") {
    const want = String(config.zone_id);
    return zones.find((z) => String(z.zone_id) === want) || null;
  }
  if (config.entity) {
    return zones.find((z) => z.light_entity_id === config.entity) || null;
  }
  return null;
}

// The rooms (not Whole House) in their usual order: by floor, then name.
function defaultRoomOrder(zones) {
  const counts = areaCounts(zones);
  return (zones || []).filter((z) => !z.umbrella).sort((a, b) => {
    const fa = a.floor_level ?? Infinity;
    const fb = b.floor_level ?? Infinity;
    if (fa !== fb) return fa - fb;
    return zoneDisplay(a, counts).name.localeCompare(zoneDisplay(b, counts).name);
  });
}

// ---- Dashboard strategy --------------------------------------------------

// The Lights dashboard is one panel view holding the app; the app loads
// the setup itself and retries while Home Assistant starts.
class ScenicZhaStrategy extends HTMLElement {
  // generate() always returns the same static panel view and scenic-zha-app
  // handles live updates itself, so registry/entity changes must not reset it.
  static registryDependencies = [];

  static async generate() {
    return {
      views: [{
        title: "Lights", path: "lights", icon: "mdi:lamps", panel: true,
        cards: [{ type: "custom:scenic-zha-app" }],
      }],
    };
  }
}


async function retryLoad(el, onReady, onMiss) {
  if (!el._hass || !el._config) return;
  const token = (el._token = {});
  const setup = await loadSetup(el._hass, el._tries > 0).catch(() => null);
  if (token !== el._token) return;
  if (onReady(setup)) return;
  onMiss(setup);
  if (++el._tries < CARD_TRIES) {
    el._retryTimer = setTimeout(() => {
      if (token !== el._token) return;
      el._token = null;
      retryLoad(el, onReady, onMiss);
    }, CARD_RETRY_S * 1000);
  }
}


class ScenicZhaCard extends HTMLElement {
  setConfig(config) {
    this._validate(config);
    this._config = config;
    this._seen = null;
    this._watchIds = null;
    this._root = this._root || this.attachShadow({ mode: "open" });
    this._render();
    this._update();
  }

  _validate() {}

  getGridOptions() {
    return { columns: "full", rows: "auto" };
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config) return;
    const ids = (this._watchIds = this._watchIds || this._watching());
    if (statesChanged(this, hass, ids)) this._update();
  }

  _watching() {
    return [];
  }

  _update() {}
}


function refreshBars(zoneId) {
  const want = zoneId != null ? String(zoneId) : "";
  for (const bar of lightBars) {
    if (!want || String(bar._config?.zone_id ?? "") === want || String(bar._config?.entity ?? "") === want) {
      bar.refreshShared();
    }
  }
}

function activeZoneScene(hass, zoneId, selectEntityId, fallbackScenes = null) {
  const zid = zoneId != null && zoneId !== "" ? String(zoneId) : "";
  const scenes = (zid && shared.data?.zone_scenes?.[zid])
    || (zid && findZone(lastSetup, { zone_id: zid })?.scenes)
    || fallbackScenes
    || [];
  const pickedKey = String(zoneId ?? selectEntityId ?? "");
  const picked = pickedKey ? pickedTiles.get(pickedKey) : null;
  if (picked) return scenes.find((s) => s.key === picked.scene?.key) || picked.scene || null;
  if (!selectEntityId) return null;
  const selectEntity = hass?.states?.[selectEntityId] || null;
  if (!selectEntity || selectEntity.state === "unknown" || selectEntity.state === "unavailable") return null;
  return scenes.find((s) => s.name === selectEntity.state || s.key === selectEntity.state) || null;
}


function lampScene(entityId) {
  const own = shared.data?.lamp_scenes?.[entityId];
  return own ? shared.data?.zone_scenes?.[own.zone_id]?.find((s) => s.key === own.key) || null : null;
}

// A light (or, with `plug: true`, a plug) in the Lights and Accessories rows.
// It fills from the bottom to its brightness. The central circular bubble
// switches it, tapping the card opens the Light Picker (or Home Assistant's
// entity dialog for plugs), and dragging a light up or down sets brightness.


function clearSharedWake() {
  if (!shared.onWake) return;
  if (typeof window !== "undefined") window.removeEventListener?.("online", shared.onWake);
  if (typeof document !== "undefined") document.removeEventListener?.("visibilitychange", shared.onWake);
  shared.onWake = null;
}

function notifySharedCards() {
  for (const c of [...shared.cards]) {
    c._sharedChanged();
  }
}

// Stops listening: a subscription still on its way unsubscribes itself (its generation is old).
function dropShared() {
  clearTimeout(shared.retry);
  clearSharedWake();
  shared.generation += 1;
  if (shared.onReady) shared.connection?.removeEventListener?.("ready", shared.onReady);
  if (shared.unsub) Promise.resolve().then(shared.unsub).catch(() => {});
  Object.assign(shared, { connection: null, onReady: null, unsub: null });
}

function ensureSharedConnection(hass) {
  if (!hass?.connection || shared.connection === hass.connection) return;
  dropShared();
  shared.connection = hass.connection;
  shared.onReady = () => { shared.unsub = null; subscribeShared(hass.connection); };
  subscribeShared(hass.connection);
  hass.connection.addEventListener?.("ready", shared.onReady);
}

/**
 * Registers `card` for live `scenic_zha/subscribe` updates, ensuring the shared
 * websocket subscription is active and delivering cached data immediately if present.
 */
function watchShared(hass, card) {
  shared.cards.add(card);
  if (shared.data) card._sharedChanged();
  ensureSharedConnection(hass);
}

// The last card gone (and not just moved: that reconnects it at once), stop listening;
// the next card to come subscribes afresh.
function unwatchShared(card) {
  shared.cards.delete(card);
  Promise.resolve().then(() => {
    if (shared.cards.size || !shared.connection) return;
    dropShared();
    shared.data = null;
  });
}

function subscribeShared(connection, tries = 0) {
  clearTimeout(shared.retry);
  clearSharedWake();
  const generation = ++shared.generation;
  const current = () => generation === shared.generation;
  connection.subscribeMessage((data) => {
    if (!current()) return;
    const prev = shared.data;
    shared.data = data;
    reconcileUnresponsive(prev, data);
    preloadSceneImages(Object.values(data?.zone_scenes || {}).flat());
    notifySharedCards();
    checkRooms();
    for (const fn of [...shared.listeners]) fn(data);
  }, { type: `${DOMAIN}/subscribe` }, { resubscribe: false }).then(
    (unsubscribe) => {
      if (!current()) Promise.resolve().then(unsubscribe).catch(() => {});
      else shared.unsub = unsubscribe;
    },
    () => {
      if (!current()) return;
      if (tries < SHARED_TRIES) {
        shared.retry = setTimeout(() => subscribeShared(connection, tries + 1), SHARED_RETRY_S * 1000);
        return;
      }
      const wake = (ev) => {
        if (ev?.type === "visibilitychange" && typeof document !== "undefined" && document.visibilityState !== "visible") return;
        clearSharedWake();
        if (current() && shared.cards.size && shared.connection === connection) {
          subscribeShared(connection, 0);
        }
      };
      shared.onWake = wake;
      if (typeof window !== "undefined") window.addEventListener?.("online", wake);
      if (typeof document !== "undefined") document.addEventListener?.("visibilitychange", wake);
    },
  );
}

/**
 * Optimistically mutates a cloned `shared.data` snapshot via `apply` and sends a
 * websocket command, rolling back only if no newer mutation or push replaced it.
 */
function changeShared(hass, { type, ...message }, apply) {
  const prev = shared.data;
  const next = prev && structuredClone(prev);
  if (next) {
    apply(next);
    shared.data = next;
    notifySharedCards();
  }
  hass.callWS({ type: `${DOMAIN}/${type}`, ...message }).catch((err) => {
    if (next && shared.data === next) {
      shared.data = prev;
      notifySharedCards();
    }
    toast(`Couldn't save that: ${errorText(err)}`);
  });
}

function waitForZoneScene(zoneId, sceneKey, timeoutMs = 1500) {
  const id = String(zoneId);
  const findMatch = (data) => {
    const list = data?.zone_scenes?.[id];
    return Array.isArray(list) ? list.find((s) => s.key === sceneKey && s.scene_entity_id) || null : null;
  };
  const existing = findMatch(shared.data);
  if (existing) return Promise.resolve(existing);
  if (!shared.connection) return Promise.resolve(null);
  return new Promise((resolve) => {
    let done = false;
    let timer = null;
    const onUpdate = (data) => {
      const match = findMatch(data);
      if (match) finish(match);
    };
    const finish = (value) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      shared.listeners.delete(onUpdate);
      resolve(value);
    };
    shared.listeners.add(onUpdate);
    timer = setTimeout(() => finish(null), timeoutMs);
  });
}

const ERROR_MESSAGES = {
  name_taken: "A scene with that name already exists",
  too_many: "Scene limit reached. Delete one first.",
  scene_in_use: "This scene is in use",
  unknown_scene: "One of those scenes is no longer available",
  unauthorized: "You can't edit these scenes",
  not_found: "Room or scene not found",
  not_loaded: "Scenic-ZHA isn't loaded right now",
};
const errorText = (err) => err?.message || ERROR_MESSAGES[err?.code] || err?.code || String(err);

function toast(message) {
  document.querySelector("home-assistant")?.dispatchEvent(
    new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }),
  );
}

function catchToast(promise, onErr) {
  return Promise.resolve(promise).catch((err) => {
    onErr?.(err);
    toast(errorText(err));
  });
}

function setScenes(hass, zoneId, scenes) {
  changeShared(hass, { type: "set_scenes", zone_id: zoneId, scenes }, (data) => {
    data.layouts = data.layouts || {};
    if (scenes) data.layouts[zoneId] = scenes;
    else delete data.layouts[zoneId];
  });
}


// The library scenes a room offers now (saved scenes belong to the room and aren't part of the list sent).
const roomSceneKeys = (zoneId) => (shared.data?.zone_scenes?.[zoneId] ?? []).filter((s) => s.kind !== "saved").map((s) => s.key);


function setRoomsHass(hass) {
  roomsHass = hass;
}

export { ScenicZhaCard, ScenicZhaStrategy, activeZoneScene, areaCounts, catchToast, changeShared, checkRooms, defaultRoomOrder, dropShared, errorText, findZone, lampScene, lastSetup, loadSetup, mergeZonePlugs, notifySharedCards, refreshBars, retryLoad, roomSceneKeys, setRoomsHass, setScenes, subscribeShared, toast, unwatchShared, waitForZoneScene, watchShared, zoneDisplay, zoneHead };
