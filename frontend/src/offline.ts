import { DOMAIN } from "./constants.ts";
import { lightBars, localUnresponsive, openPickers, sceneTiles, shared } from "./state.ts";
import type { HaError, HassEntity, HomeAssistant, SubscribePayload } from "./types.ts";

const NON_DELIVERY_ERROR_CODES = new Set<string>([
  "unauthorized",
  "invalid",
  "invalid_format",
  "not_found",
  "not_loaded",
  "scene_in_use",
  "unknown_scene",
  "name_taken",
  "too_many",
  "service_validation_error",
]);

export function isStateUnavailable(state: HassEntity | null | undefined): boolean {
  return !state || state.state === "unavailable" || state.state === "unknown";
}

export function isLampUnresponsive(
  entityId: string | null | undefined,
  state: HassEntity | null | undefined,
): boolean {
  if (!entityId) return false;
  if (isStateUnavailable(state)) {
    if (localUnresponsive.has(entityId) && localUnresponsive.get(entityId) !== state) {
      localUnresponsive.delete(entityId);
    }
    return false;
  }
  if (localUnresponsive.has(entityId)) {
    if (localUnresponsive.get(entityId) === state) return true;
    localUnresponsive.delete(entityId);
  }
  const list = shared.data?.unresponsive_lamps;
  return Array.isArray(list) && list.includes(entityId);
}

export function isLightOffline(
  entityId: string | null | undefined,
  state: HassEntity | null | undefined,
): boolean {
  return isStateUnavailable(state) || isLampUnresponsive(entityId, state);
}

const DELIVERY_ERROR_RE =
  /failed to (?:deliver|send|issue cluster command)|device did not respond|no[_\s-]?ack|no[_\s-]?route|delivery[_\s-]?fail|request failed after|not responding|unreachable|timed?\s*out|could not (?:start the scene|set light\.|send)|kon niet worden gestart|device has left/i;

export function isDeliveryError(err: unknown): boolean {
  if (!err) return false;
  if (typeof err === "string") return Boolean(err && DELIVERY_ERROR_RE.test(err));
  const e = err as HaError;
  const code = typeof e.code === "string" ? e.code : "";
  if (code && NON_DELIVERY_ERROR_CODES.has(code)) return false;
  if (e.translation_key === "send_failed" || code === "timeout") return true;
  const msg = typeof e.message === "string" ? e.message : "";
  return Boolean(msg && DELIVERY_ERROR_RE.test(msg));
}

export function reconcileUnresponsive(
  prevData: SubscribePayload | null | undefined,
  nextData: SubscribePayload | null | undefined,
): void {
  if (!localUnresponsive.size) return;
  const prevSet = new Set(Array.isArray(prevData?.unresponsive_lamps) ? prevData.unresponsive_lamps : []);
  const nextSet = new Set(Array.isArray(nextData?.unresponsive_lamps) ? nextData.unresponsive_lamps : []);
  for (const id of [...localUnresponsive.keys()]) {
    // Drop optimistic local marks once backend confirms or explicitly clears them.
    if (nextSet.has(id) || (prevSet.has(id) && !nextSet.has(id))) {
      localUnresponsive.delete(id);
    }
  }
}

function refreshOfflineViews(): void {
  for (const bar of lightBars) bar.refreshShared();
  for (const tile of sceneTiles) tile.refreshShared();
  for (const picker of openPickers) picker._sync();
}

export function markLightUnresponsive(
  hass: HomeAssistant | null | undefined,
  entityId: string | null | undefined,
  { report = true }: { report?: boolean } = {},
): void {
  if (!entityId) return;
  const st = hass?.states?.[entityId];
  if (isStateUnavailable(st) || !st) return;
  const backendList = shared.data?.unresponsive_lamps;
  if (!(Array.isArray(backendList) && backendList.includes(entityId))) {
    localUnresponsive.set(entityId, st);
  }
  refreshOfflineViews();
  if (report && entityId.startsWith("light.") && typeof hass?.callWS === "function") {
    Promise.resolve(
      hass.callWS({ type: `${DOMAIN}/report_lamp_unresponsive`, entity_id: entityId }),
    ).catch(() => {});
  }
}

export function clearLocalUnresponsive(entityId: string | null | undefined): void {
  if (!entityId) return;
  if (localUnresponsive.delete(entityId)) refreshOfflineViews();
}
