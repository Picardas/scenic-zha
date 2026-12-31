import { PENDING_MS } from "./constants.ts";
import { t, type LangSource } from "./i18n.ts";
import { isLampUnresponsive, isLightOffline, isStateUnavailable } from "./offline.ts";
import type { HassEntity, LightBarConfig } from "./types.ts";

export const PROP_TOLERANCE = 4;
export const DRAG_STRAGGLER_MS = 800;

export interface ProportionalBriEntry {
  id: string;
  baseBri: number;
  minBri: number;
}

export interface RoomSubtitleInput {
  unavailable?: boolean;
  unresponsive?: boolean;
  useGroupCounts?: boolean;
  offlineCount?: number;
  shownOn?: boolean;
  dragged?: number | null;
  pct?: number;
  scene?: { name?: string } | null;
  onCount?: number;
  availCount?: number;
}

export interface LightSnapshot {
  entityState: HassEntity | undefined;
  memberStates: HassEntity[];
  availableMembers: HassEntity[];
  useGroupCounts: boolean;
  onMembers: HassEntity[];
  unavailable: boolean;
  unresponsive: boolean;
  offlineCount: number;
  totalCount: number;
  actualOn: boolean;
}

export interface PropBaseState {
  baseline: Map<string, number>;
  minBris: Map<string, number>;
  sent: Map<string, number>;
  prior: Map<string, number[]>;
  reported: Set<string>;
  selectState: string | null;
  at: number;
}

export type GroupBrightnessPlan =
  | { kind: "noop"; propBase?: PropBaseState | null }
  | {
      kind: "single";
      clampedPct: number;
      entityId: string;
      brightness: number;
      watch: string[];
      watchTargets: Map<string, number>;
      propBase: PropBaseState | null;
    }
  | {
      kind: "grouped";
      clampedPct: number;
      ids: string[];
      targets: Map<string, number>;
      groups: Array<{ brightness: number; entityIds: string[] }>;
      propBase: PropBaseState | null;
    };

export function pctToBri(pct: number, signify: boolean): number {
  const clamped = Math.max(1, Math.min(100, Math.round(pct)));
  if (clamped <= 1 && signify) return 2;
  const minBri = signify ? 2 : 3;
  return Math.max(minBri, Math.min(255, Math.round((clamped * 255) / 100)));
}

/**
 * Scales each dimmable lamp in `entries` (`{ id, baseBri, minBri }`) proportionally
 * so the group mean reaches `targetPct`, using water-filling around 255 caps and
 * per-lamp minimum collars.
 */
export function scaleBrightnessProportional(
  entries: readonly ProportionalBriEntry[],
  targetPct: number,
): Map<string, number> {
  const out = new Map<string, number>();
  if (!entries.length) return out;
  const clampedPct = Math.max(1, Math.min(100, Math.round(targetPct)));
  if (clampedPct <= 1) {
    for (const entry of entries) out.set(entry.id, entry.minBri);
    return out;
  }
  if (clampedPct >= 100) {
    for (const entry of entries) out.set(entry.id, 255);
    return out;
  }
  const items: Array<{ id: string; minBri: number; base: number; pinned: number | null }> = entries.map(
    ({ id, baseBri, minBri }) => ({
      id,
      minBri,
      base: Math.max(minBri, Math.min(255, Number.isFinite(baseBri) ? baseBri : minBri)),
      pinned: null,
    }),
  );
  const minSum = items.reduce((sum, item) => sum + item.minBri, 0);
  const maxSum = items.length * 255;
  const baseSum = items.reduce((sum, item) => sum + item.base, 0);
  const targetSum = Math.max(minSum, Math.min(maxSum, (items.length * clampedPct * 255) / 100));
  const scalingUp = targetSum >= baseSum;
  let remTarget = targetSum;
  let remBase = baseSum;
  for (let iter = 0; iter <= items.length; iter++) {
    let pinnedSum = 0;
    let freeBaseSum = 0;
    const free: Array<{ id: string; minBri: number; base: number; pinned: number | null }> = [];
    for (const item of items) {
      if (item.pinned != null) {
        pinnedSum += item.pinned;
      } else {
        freeBaseSum += item.base;
        free.push(item);
      }
    }
    remTarget = targetSum - pinnedSum;
    remBase = freeBaseSum;
    if (!free.length || freeBaseSum <= 0) break;
    let changed = false;
    for (const item of free) {
      const scaled = (remTarget * item.base) / remBase;
      if (scalingUp && scaled >= 255) {
        item.pinned = 255;
        changed = true;
      } else if (!scalingUp && scaled <= item.minBri) {
        item.pinned = item.minBri;
        changed = true;
      }
    }
    if (!changed) break;
  }
  for (const item of items) {
    const raw =
      item.pinned != null ? item.pinned : remBase > 0 ? (remTarget * item.base) / remBase : item.minBri;
    out.set(item.id, Math.max(item.minBri, Math.min(255, Math.round(raw))));
  }
  return out;
}

export function roomTileSubtitle(
  s: RoomSubtitleInput | null | undefined,
  { house = false, lang = "en" }: { house?: boolean; lang?: LangSource } = {},
): string {
  if (s?.unavailable) return s.unresponsive ? t("state_not_responding", lang) : t("state_unavailable", lang);
  const offlineCount = s?.offlineCount ?? 0;
  const offlineNote =
    s?.useGroupCounts && offlineCount > 0 ? t("state_n_offline", lang, { n: offlineCount }) : null;
  if (!s?.shownOn) {
    const base = house && s?.useGroupCounts ? t("state_all_lights_off", lang) : t("state_off", lang);
    return [base, offlineNote].filter(Boolean).join(" · ");
  }
  const level = s.dragged != null ? s.dragged : s.pct;
  const onCount = s.onCount ?? 0;
  const availCount = s.availCount ?? 0;
  const prefix =
    house && s.useGroupCounts && !s.scene
      ? onCount > 0 && availCount > 0
        ? t("state_n_of_total_on", lang, { n: onCount, total: availCount })
        : t("state_on", lang)
      : s.scene?.name || null;
  const main = [prefix, level ? `${level}%` : null].filter(Boolean).join(" · ") || t("state_on", lang);
  return [main, offlineNote].filter(Boolean).join(" · ");
}

export function memberSignify(
  config: Pick<LightBarConfig, "member_meta" | "has_signify">,
  id: string,
): boolean {
  const meta = config.member_meta;
  if (meta && Object.prototype.hasOwnProperty.call(meta, id)) return Boolean(meta[id]?.signify);
  return Boolean(config.has_signify);
}

export function memberDimmable(
  config: Pick<LightBarConfig, "member_meta">,
  id: string,
  state: HassEntity | null | undefined,
): boolean {
  const meta = config.member_meta;
  if (meta && Object.prototype.hasOwnProperty.call(meta, id) && !meta[id]?.dimmable) return false;
  if (state?.state === "on") return typeof state.attributes?.brightness === "number";
  const modes = state?.attributes?.supported_color_modes;
  if (Array.isArray(modes) && modes.length && modes.every((m) => m === "onoff")) return false;
  return true;
}

export function memberMinBri(
  config: Pick<LightBarConfig, "member_meta" | "has_signify">,
  id: string,
  baseBri: number,
): number {
  if (memberSignify(config, id)) return 2;
  return Math.min(3, Math.max(1, Math.round(Number.isFinite(baseBri) ? baseBri : 3)));
}

export function computeLightSnapshot(
  entityId: string,
  memberIds: readonly string[] | null,
  states: Record<string, HassEntity | undefined> | undefined,
  isUnresponsive: (id: string, state: HassEntity | undefined) => boolean = isLampUnresponsive,
): LightSnapshot {
  const entityState = states?.[entityId];
  const memberEntries = memberIds
    ? memberIds.map((id) => {
        const state = states?.[id];
        const unavail = isStateUnavailable(state);
        const unresp = !unavail && isUnresponsive(id, state);
        return { id, state, unavailable: unavail, unresponsive: unresp, offline: unavail || unresp };
      })
    : [];
  const memberStates = memberEntries.map((m) => m.state).filter((s): s is HassEntity => Boolean(s));
  const useGroupCounts = memberIds !== null && memberStates.length > 0;
  const availableMembers = useGroupCounts
    ? memberEntries.filter((m) => !m.offline).map((m) => m.state).filter((s): s is HassEntity => Boolean(s))
    : [];
  const offlineMembers = useGroupCounts ? memberEntries.filter((m) => m.offline) : [];
  const entityUnavail = isStateUnavailable(entityState);
  const entityUnresp = !entityUnavail && !useGroupCounts && isUnresponsive(entityId, entityState);
  const onMembers = useGroupCounts
    ? availableMembers.filter((s) => s.state === "on")
    : !entityUnavail && !entityUnresp && entityState?.state === "on" && entityState
      ? [entityState]
      : [];
  const unavailable = useGroupCounts ? availableMembers.length === 0 || entityUnavail : entityUnavail || entityUnresp;
  const unresponsive = useGroupCounts
    ? unavailable && !entityUnavail && offlineMembers.length > 0 && offlineMembers.every((m) => m.unresponsive)
    : entityUnresp;
  const actualOn = !unavailable && (useGroupCounts ? onMembers.length > 0 : entityState?.state === "on");
  return {
    entityState,
    memberStates,
    availableMembers,
    useGroupCounts,
    onMembers,
    unavailable,
    unresponsive,
    offlineCount: useGroupCounts ? offlineMembers.length : unavailable ? 1 : 0,
    totalCount: useGroupCounts ? memberEntries.length : 1,
    actualOn,
  };
}

function canReusePropBase(
  prop: PropBaseState | null | undefined,
  onDim: ReadonlyArray<{ id: string; bri: number }>,
  selectState: string | null,
  now: number,
): boolean {
  if (!prop || prop.selectState !== selectState) return false;
  if (prop.baseline.size !== onDim.length || !onDim.every(({ id }) => prop.baseline.has(id))) return false;
  const fresh = now - prop.at <= PENDING_MS;
  for (const { id, bri } of onDim) {
    const want = prop.sent.get(id);
    if (want !== undefined && Math.abs(bri - want) <= PROP_TOLERANCE) continue;
    const prior = prop.prior.get(id) || [];
    if (!prop.reported.has(id) && fresh && prior.some((v) => Math.abs(bri - v) <= PROP_TOLERANCE)) continue;
    return false;
  }
  return true;
}

function bucketByBri(ids: readonly string[], targets: ReadonlyMap<string, number>): Array<{ brightness: number; entityIds: string[] }> {
  const byBri = new Map<number, string[]>();
  for (const id of ids) {
    const brightness = targets.get(id);
    if (brightness === undefined) continue;
    let bucket = byBri.get(brightness);
    if (!bucket) {
      bucket = [];
      byBri.set(brightness, bucket);
    }
    bucket.push(id);
  }
  return [...byBri.entries()].map(([brightness, entityIds]) => ({ brightness, entityIds }));
}

export function groupBrightnessTargets(
  config: Pick<LightBarConfig, "entity" | "member_entities" | "member_meta" | "has_signify" | "select_entity_id">,
  states: Record<string, HassEntity | undefined> | undefined,
  pct: number,
  options: {
    pending?: boolean;
    propBase?: PropBaseState | null;
    now?: number;
    isOffline?: (id: string, state: HassEntity | undefined) => boolean;
  } = {},
): GroupBrightnessPlan {
  const clampedPct = Math.max(1, Math.min(100, Math.round(pct)));
  const members = Array.isArray(config.member_entities) && config.member_entities.length ? config.member_entities : null;
  const offlineCheck = options.isOffline ?? isLightOffline;
  const now = options.now ?? Date.now();

  if (!members) {
    if (offlineCheck(config.entity, states?.[config.entity])) return { kind: "noop" };
    const brightness = pctToBri(clampedPct, Boolean(config.has_signify));
    return {
      kind: "single",
      clampedPct,
      entityId: config.entity,
      brightness,
      watch: [config.entity],
      watchTargets: new Map([[config.entity, brightness]]),
      propBase: null,
    };
  }

  const availableMembers = members.filter((id) => !offlineCheck(id, states?.[id]));
  if (!availableMembers.length) return { kind: "noop" };

  const onDim: Array<{ id: string; bri: number }> = [];
  for (const id of members) {
    const state = states?.[id];
    if (!offlineCheck(id, state) && state?.state === "on" && memberDimmable(config, id, state) && typeof state.attributes?.brightness === "number") {
      onDim.push({ id, bri: state.attributes.brightness });
    }
  }

  const selectState = config.select_entity_id ? (states?.[config.select_entity_id]?.state ?? null) : null;
  if (!options.pending && onDim.length > 0) {
    const reuse = canReusePropBase(options.propBase, onDim, selectState, now);
    const prevProp = reuse ? (options.propBase ?? null) : null;
    const baseline = prevProp ? prevProp.baseline : new Map(onDim.map(({ id, bri }) => [id, bri]));
    const minBris = prevProp
      ? prevProp.minBris
      : new Map(onDim.map(({ id, bri }) => [id, memberMinBri(config, id, bri)]));
    const entries: ProportionalBriEntry[] = onDim.map(({ id }) => ({
      id,
      baseBri: baseline.get(id) ?? minBris.get(id) ?? 3,
      minBri: minBris.get(id) ?? 3,
    }));
    const targets = scaleBrightnessProportional(entries, clampedPct);
    const alreadyAtTarget = (id: string, bri: number): boolean => {
      const target = targets.get(id);
      if (bri !== target) return false;
      if (!prevProp) return true;
      return prevProp.reported.has(id) || prevProp.sent.get(id) === target;
    };
    const prior = new Map<string, number[]>(
      onDim.map(({ id, bri }) => {
        const prevSent = prevProp?.sent.get(id);
        const vals = prevProp ? [...(prevProp.prior.get(id) || []), ...(prevSent !== undefined ? [prevSent] : []), bri] : [bri];
        return [id, [...new Set(vals)]];
      }),
    );
    const reported = new Set(onDim.filter(({ id, bri }) => alreadyAtTarget(id, bri)).map(({ id }) => id));
    const nextPropBase: PropBaseState = {
      baseline,
      minBris,
      sent: targets,
      prior,
      reported,
      selectState,
      at: now,
    };

    const changed = onDim.filter(({ id, bri }) => !alreadyAtTarget(id, bri));
    if (!changed.length) {
      return { kind: "noop", propBase: nextPropBase };
    }
    const uniqueTargets = new Set(targets.values());
    if (onDim.length === availableMembers.length && uniqueTargets.size === 1) {
      const brightness = [...uniqueTargets][0];
      return {
        kind: "single",
        clampedPct,
        entityId: config.entity,
        brightness,
        watch: [config.entity],
        watchTargets: new Map([[config.entity, brightness]]),
        propBase: nextPropBase,
      };
    }
    const ids = changed.map(({ id }) => id);
    return {
      kind: "grouped",
      clampedPct,
      ids,
      targets,
      groups: bucketByBri(ids, targets),
      propBase: nextPropBase,
    };
  }

  const availDim = availableMembers.filter((id) => memberDimmable(config, id, states?.[id]));
  if (availDim.length === availableMembers.length || !availDim.length) {
    const brightness = pctToBri(clampedPct, Boolean(config.has_signify));
    const watchTargets = availDim.length ? new Map([[config.entity, brightness]]) : new Map<string, number>();
    return {
      kind: "single",
      clampedPct,
      entityId: config.entity,
      brightness,
      watch: [config.entity],
      watchTargets,
      propBase: null,
    };
  }
  const targets = new Map(availDim.map((id) => [id, pctToBri(clampedPct, memberSignify(config, id))]));
  return {
    kind: "grouped",
    clampedPct,
    ids: availDim,
    targets,
    groups: bucketByBri(availDim, targets),
    propBase: null,
  };
}
