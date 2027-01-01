import { CARD_RETRY_S, CARD_TRIES, DOMAIN, SHARED_RETRY_S, SHARED_TRIES } from "./constants.ts";
import { t, type LangSource, type TranslationKey } from "./i18n.ts";
import { preloadSceneImages } from "./images.ts";
import { isStateUnavailable, reconcileUnresponsive } from "./offline.ts";
import { lightBars, pickedTiles, shared } from "./state.ts";
import type {
  ConfigPayload,
  HaError,
  HassConnection,
  HomeAssistant,
  LightBarConfig,
  PlugEntry,
  SceneEntry,
  SceneLayout,
  SharedCard,
  SubscribePayload,
  ZoneEntry,
} from "./types.ts";

export interface RetryableCard {
  _hass: HomeAssistant | null;
  _config: unknown;
  _token?: object | null;
  _tries: number;
  _retryTimer?: ReturnType<typeof setTimeout> | null;
}

// ---- Setup & zone helpers ------------------------------------------------

let setupAsked: Promise<ConfigPayload> | null = null;
export let lastSetup: ConfigPayload | null = null;
let setupSeq = 0;
let setupPreloaded = false;
let preloadWanted = false;

export function loadSetup(
  hass: HomeAssistant,
  force = false,
  { preload = true }: { preload?: boolean } = {},
): Promise<ConfigPayload> {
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
    }).catch((err: unknown) => {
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
let roomNames: string | null = null; // the names the setup was loaded with
let roomIdsTried: string | null = null;
let roomsHass: HomeAssistant | null = null; // the newest hass a room or the app was given
let lastConfigRevision: number | null = null;
const setupNames = (hass: HomeAssistant | null | undefined, setup: ConfigPayload | null | undefined): string =>
  JSON.stringify((setup?.zones ?? []).map((z) => [
    hass?.states?.[z.light_entity_id]?.attributes?.friendly_name ?? null,
    (z.area_id ? hass?.areas?.[z.area_id]?.name : null) ?? null,
    ...(z.lamps ?? []).map((l) => hass?.states?.[l.entity_id]?.attributes?.friendly_name ?? null),
    ...(z.plugs ?? []).map((p) => hass?.states?.[p.entity_id]?.attributes?.friendly_name ?? null),
  ]));

export function checkRooms(hass: HomeAssistant | null = roomsHass): void {
  roomsHass = hass;
  const setup = lastSetup;
  if (!hass || !setup) return;
  const ids = shared.data && Object.keys(shared.data.zone_scenes || {}).sort().join();
  // Ids that never match (a zone without a light isn't in the setup) are tried once.
  const newIds = Boolean(
    ids && ids !== setup.zones.map((z) => String(z.zone_id)).sort().join() && ids !== roomIdsTried,
  );
  const rev = shared.data?.config_revision ?? null;
  if (rev != null && lastConfigRevision == null) lastConfigRevision = rev;
  const revChanged = rev != null && lastConfigRevision != null && rev !== lastConfigRevision;
  const names = setupNames(hass, setup);
  if (!newIds && !revChanged && names === roomNames) return;
  const prevIds = roomIdsTried;
  const prevRev = lastConfigRevision;
  const prevNames = roomNames;
  if (newIds && ids) roomIdsTried = ids;
  if (revChanged) lastConfigRevision = rev;
  roomNames = names; // asked once per change, restored if the load fails
  loadSetup(hass, true).catch(() => {
    if (newIds && roomIdsTried === ids) roomIdsTried = prevIds;
    if (revChanged && lastConfigRevision === rev) lastConfigRevision = prevRev;
    if (roomNames === names) roomNames = prevNames;
  });
}

// Count non-umbrella zones per non-null area_id.
export function areaCounts(zones: readonly ZoneEntry[] | null | undefined): Map<string, number> {
  const counts = new Map<string, number>();
  for (const z of zones || []) {
    if (!z.umbrella && z.area_id) {
      counts.set(z.area_id, (counts.get(z.area_id) || 0) + 1);
    }
  }
  return counts;
}

// If exactly one non-umbrella zone occupies an area with an area_name, use
// the area's display name and icon; otherwise use the zone's own name/icon.
export function zoneDisplay(
  zone: ZoneEntry,
  counts: ReadonlyMap<string, number>,
): { name: string; icon: string } {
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

export function mergeZonePlugs(
  zonePlugs: readonly PlugEntry[] | null | undefined,
  labelledPlugs: readonly PlugEntry[] | null | undefined,
): PlugEntry[] {
  const seen = new Set<string>();
  const out: PlugEntry[] = [];
  for (const plug of [...(zonePlugs ?? []), ...(labelledPlugs ?? [])]) {
    if (!plug?.entity_id || seen.has(plug.entity_id)) continue;
    seen.add(plug.entity_id);
    out.push(plug);
  }
  return out;
}

// The light bar config for a room's header: its light, and its lamps when it has several.
export function zoneHead(
  zone: ZoneEntry,
  display: { name: string; icon: string },
  allZones: readonly ZoneEntry[] | null | undefined = lastSetup?.zones,
): LightBarConfig {
  const lamps = Array.isArray(zone.lamps) ? zone.lamps : [];
  const lampIds = lamps.map((l) => l.entity_id).filter(Boolean);
  const hasMembers = lampIds.length > 1 || (zone.is_group && lampIds.length === 1 && lampIds[0] !== zone.light_entity_id);
  let plugEntities: string[] = [];
  if (!zone.is_group) {
    plugEntities = [...new Set((zone.plugs || []).map((p) => p.entity_id).filter(Boolean))];
  } else if (zone.umbrella && allZones?.length) {
    const zoneLampIds = new Set(lampIds);
    const seen = new Set<string>();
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

export function findZone(
  setup: ConfigPayload | null | undefined,
  config: { zone_id?: string | number | null; entity?: string | null },
): ZoneEntry | null {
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
export function defaultRoomOrder(zones: readonly ZoneEntry[] | null | undefined): ZoneEntry[] {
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
export class ScenicZhaStrategy extends HTMLElement {
  // generate() always returns the same static panel view and scenic-zha-app
  // handles live updates itself, so registry/entity changes must not reset it.
  static registryDependencies: string[] = [];

  static async generate(): Promise<{
    views: Array<{
      title: string;
      path: string;
      icon: string;
      panel: boolean;
      cards: Array<{ type: string }>;
    }>;
  }> {
    return {
      views: [{
        title: "Lights", path: "lights", icon: "mdi:lamps", panel: true,
        cards: [{ type: "custom:scenic-zha-app" }],
      }],
    };
  }
}

export async function retryLoad(
  el: RetryableCard,
  onReady: (setup: ConfigPayload | null) => boolean,
  onMiss: (setup: ConfigPayload | null) => void,
): Promise<void> {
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
      void retryLoad(el, onReady, onMiss);
    }, CARD_RETRY_S * 1000);
  }
}

export function refreshBars(zoneId?: string | number | null): void {
  const want = zoneId != null ? String(zoneId) : "";
  for (const bar of lightBars) {
    if (!want || String(bar._config?.zone_id ?? "") === want || String(bar._config?.entity ?? "") === want) {
      bar.refreshShared();
    }
  }
}

export function activeZoneScene(
  hass: HomeAssistant | null | undefined,
  zoneId: string | number | null | undefined,
  selectEntityId: string | null | undefined,
  fallbackScenes: readonly SceneEntry[] | null = null,
): SceneEntry | null {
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
  if (isStateUnavailable(selectEntity) || !selectEntity) return null;
  return scenes.find((s) => s.name === selectEntity.state || s.key === selectEntity.state) || null;
}

export function lampScene(entityId: string): SceneEntry | null {
  const own = shared.data?.lamp_scenes?.[entityId];
  return own ? shared.data?.zone_scenes?.[own.zone_id]?.find((s) => s.key === own.key) || null : null;
}

export function listenOnlineWake(onTrigger: () => void): () => void {
  let stopped = false;
  const stop = (): void => {
    if (stopped) return;
    stopped = true;
    if (typeof window !== "undefined") window.removeEventListener?.("online", onWake);
    if (typeof document !== "undefined") document.removeEventListener?.("visibilitychange", onWake);
  };
  const onWake = (ev?: Event): void => {
    if (ev?.type === "visibilitychange" && typeof document !== "undefined" && document.visibilityState !== "visible") return;
    stop();
    onTrigger();
  };
  if (typeof window !== "undefined") window.addEventListener?.("online", onWake);
  if (typeof document !== "undefined") document.addEventListener?.("visibilitychange", onWake);
  return stop;
}

function clearSharedWake(): void {
  shared.onWake?.();
  shared.onWake = null;
}

export function notifySharedCards(): void {
  for (const c of [...shared.cards]) {
    c._sharedChanged();
  }
}

// Stops listening: a subscription still on its way unsubscribes itself (its generation is old).
export function dropShared(): void {
  if (shared.retry != null) clearTimeout(shared.retry);
  clearSharedWake();
  shared.generation += 1;
  if (shared.onReady) shared.connection?.removeEventListener?.("ready", shared.onReady);
  if (shared.unsub) Promise.resolve().then(shared.unsub).catch(() => {});
  Object.assign(shared, { connection: null, onReady: null, unsub: null });
}

function ensureSharedConnection(hass: HomeAssistant): void {
  const conn = hass?.connection;
  if (!conn || shared.connection === conn) return;
  dropShared();
  shared.connection = conn;
  shared.onReady = () => { shared.unsub = null; subscribeShared(conn); };
  subscribeShared(conn);
  conn.addEventListener?.("ready", shared.onReady);
}

/**
 * Registers `card` for live `scenic_zha/subscribe` updates, ensuring the shared
 * websocket subscription is active and delivering cached data immediately if present.
 */
export function watchShared(hass: HomeAssistant, card: SharedCard): void {
  shared.cards.add(card);
  if (shared.data) card._sharedChanged();
  ensureSharedConnection(hass);
}

// The last card gone (and not just moved: that reconnects it at once), stop listening;
// the next card to come subscribes afresh.
export function unwatchShared(card: SharedCard): void {
  shared.cards.delete(card);
  Promise.resolve().then(() => {
    if (shared.cards.size || !shared.connection) return;
    dropShared();
    shared.data = null;
  });
}

export function subscribeShared(connection: HassConnection, tries = 0): void {
  if (shared.retry != null) clearTimeout(shared.retry);
  clearSharedWake();
  const generation = ++shared.generation;
  const current = (): boolean => generation === shared.generation;
  connection.subscribeMessage<SubscribePayload>((data) => {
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
      shared.onWake = listenOnlineWake(() => {
        shared.onWake = null;
        if (current() && shared.cards.size && shared.connection === connection) {
          subscribeShared(connection, 0);
        }
      });
    },
  );
}

/**
 * Optimistically mutates a cloned `shared.data` snapshot via `apply` and sends a
 * websocket command, rolling back only if no newer mutation or push replaced it.
 */
export function changeShared(
  hass: HomeAssistant,
  { type, ...message }: { type: string; [key: string]: unknown },
  apply: (data: SubscribePayload) => void,
): void {
  const prev = shared.data;
  const next = prev && structuredClone(prev);
  if (next) {
    apply(next);
    shared.data = next;
    notifySharedCards();
  }
  hass.callWS({ type: `${DOMAIN}/${type}`, ...message }).catch((err: unknown) => {
    if (next && shared.data === next) {
      shared.data = prev;
      notifySharedCards();
    }
    toast(t("err_could_not_save", hass, { error: errorText(err, hass) }));
  });
}

export function waitForZoneScene(
  zoneId: string | number,
  sceneKey: string,
  timeoutMs = 1500,
): Promise<SceneEntry | null> {
  const id = String(zoneId);
  const findMatch = (data: SubscribePayload | null): SceneEntry | null => {
    const list = data?.zone_scenes?.[id];
    return Array.isArray(list) ? list.find((s) => s.key === sceneKey && s.scene_entity_id) || null : null;
  };
  const existing = findMatch(shared.data);
  if (existing) return Promise.resolve(existing);
  if (!shared.connection) return Promise.resolve(null);
  return new Promise((resolve) => {
    let done = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const onUpdate = (data: SubscribePayload): void => {
      const match = findMatch(data);
      if (match) finish(match);
    };
    const finish = (value: SceneEntry | null): void => {
      if (done) return;
      done = true;
      if (timer != null) clearTimeout(timer);
      shared.listeners.delete(onUpdate);
      resolve(value);
    };
    shared.listeners.add(onUpdate);
    timer = setTimeout(() => finish(null), timeoutMs);
  });
}

const ERROR_KEYS: Record<string, TranslationKey> = {
  name_taken: "err_name_taken",
  too_many: "err_too_many",
  scene_in_use: "err_scene_in_use",
  unknown_scene: "err_unknown_scene",
  unauthorized: "err_unauthorized",
  not_found: "err_not_found",
  not_loaded: "err_not_loaded",
};

export const errorText = (err: unknown, lang: LangSource = "en"): string => {
  const e = err as HaError | null | undefined;
  const key = e?.code && Object.prototype.hasOwnProperty.call(ERROR_KEYS, e.code)
    ? ERROR_KEYS[e.code]
    : undefined;
  return e?.message || (key ? t(key, lang) : undefined) || e?.code || String(err);
};

export function toast(message: string): void {
  document.querySelector("home-assistant")?.dispatchEvent(
    new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }),
  );
}

export function catchToast<T>(
  promise: Promise<T> | T,
  onErr?: (err: unknown) => void,
): Promise<T | void> {
  return Promise.resolve(promise).catch((err: unknown) => {
    onErr?.(err);
    toast(errorText(err));
  });
}

export function setScenes(hass: HomeAssistant, zoneId: string, scenes: SceneLayout): void {
  changeShared(hass, { type: "set_scenes", zone_id: zoneId, scenes }, (data) => {
    data.layouts = data.layouts || {};
    data.layouts[zoneId] = scenes;
  });
}

// The library scenes a room offers now (saved scenes belong to the room and aren't part of the list sent).
export const roomSceneKeys = (zoneId: string): string[] =>
  (shared.data?.zone_scenes?.[zoneId] ?? []).filter((s) => s.kind !== "saved").map((s) => s.key);

export function setRoomsHass(hass: HomeAssistant | null): void {
  roomsHass = hass;
}
