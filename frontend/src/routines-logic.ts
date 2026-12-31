import { PENDING_MS, haIcon, mk } from "./constants.ts";
import { isStateUnavailable } from "./offline.ts";
import { shared } from "./state.ts";
import { catchToast, notifySharedCards } from "./store.ts";
import type {
  HassEntity,
  HomeAssistant,
  RoomAutomation,
  RoutineSummary,
  SummaryValueDescriptor,
} from "./types.ts";
import { applyEntityOrder, makeHaSwitch } from "./ui.ts";

export type ControlWidgetKind =
  | "missing"
  | "datetime_time"
  | "date"
  | "time"
  | "box"
  | "range"
  | "select"
  | "toggle";

export interface RoutinePendingEntry {
  value: boolean;
  timer: ReturnType<typeof setTimeout> | null;
}

export type HaSwitchElement = (HTMLElement & { checked: boolean; disabled: boolean }) | HTMLInputElement;
export type RoutineControlElement = HTMLButtonElement | HaSwitchElement;

export function entityDomain(entityId: string | null | undefined): string {
  if (typeof entityId !== "string") return "";
  const dot = entityId.indexOf(".");
  return dot > 0 ? entityId.slice(0, dot) : "";
}

const BLUEPRINT_ICONS: Record<string, string> = {
  wake_up: "mdi:weather-sunset-up",
  evening_lights: "mdi:weather-sunset",
  bedtime: "mdi:weather-night",
  nightlight: "mdi:weather-night",
  coming_home: "mdi:home-import-outline",
  leaving_home: "mdi:home-export-outline",
  away: "mdi:shield-home-outline",
};

const WEEKDAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
const WEEKDAY_LABELS: Record<string, string> = {
  mon: "Mon",
  tue: "Tue",
  wed: "Wed",
  thu: "Thu",
  fri: "Fri",
  sat: "Sat",
  sun: "Sun",
};
const _clockFmtCache = new Map<string, Intl.DateTimeFormat>();

export function automationIcon(
  entityId: string | null | undefined,
  state: HassEntity | null | undefined,
  summary: RoutineSummary | null = null,
): string {
  const custom = state?.attributes?.icon;
  if (typeof custom === "string" && custom.trim()) return custom.trim();
  if (summary?.kind && BLUEPRINT_ICONS[summary.kind]) return BLUEPRINT_ICONS[summary.kind];
  const haystack = `${entityId || ""} ${state?.attributes?.friendly_name || ""}`.toLowerCase();
  if (haystack.includes("wake")) return "mdi:weather-sunset-up";
  if (haystack.includes("evening") || haystack.includes("sunset")) return "mdi:weather-sunset";
  if (haystack.includes("night") || haystack.includes("bed")) return "mdi:weather-night";
  if (haystack.includes("coming") || haystack.includes("arriv")) return "mdi:home-import-outline";
  if (haystack.includes("leav")) return "mdi:home-export-outline";
  if (haystack.includes("away")) return "mdi:shield-home-outline";
  if (haystack.includes("dial")) return "mdi:knob";
  if (haystack.includes("dimmer") || haystack.includes("switch")) return "mdi:light-switch";
  return entityDomain(entityId) === "script" ? "mdi:script-text-outline" : "mdi:robot-outline";
}

export function mergeAutomationOrder(
  current: readonly string[] | null | undefined,
  subset: readonly string[] | null | undefined,
  baseline: readonly string[] = [],
): string[] {
  const cleaned = [...new Set((Array.isArray(subset) ? subset : []).filter((id): id is string => typeof id === "string" && Boolean(id)))];
  if (!cleaned.length) return [];
  const seeded = [
    ...new Set([
      ...(Array.isArray(current) ? current : []),
      ...(Array.isArray(baseline) ? baseline : []),
      ...cleaned,
    ]),
  ];
  const subsetSet = new Set(cleaned);
  let idx = 0;
  return seeded.map((id) => (subsetSet.has(id) ? cleaned[idx++] : id));
}

export function formatClockTime(
  hhmm: string | null | undefined,
  hass: Pick<HomeAssistant, "locale"> | null = null,
): string {
  const m = typeof hhmm === "string" ? hhmm.match(/^(\d{2}):(\d{2})$/) : null;
  if (!m) return "";
  const hour = Number(m[1]);
  const minute = Number(m[2]);
  if (hour > 23 || minute > 59) return "";
  const lang = hass?.locale?.language || undefined;
  const tf = hass?.locale?.time_format || "";
  const hour12 = tf === "12" ? true : tf === "24" ? false : undefined;
  const cacheKey = `${lang || ""}|${tf}`;
  try {
    let fmt = _clockFmtCache.get(cacheKey);
    if (!fmt) {
      const opts: Intl.DateTimeFormatOptions = {
        hour: hour12 === false ? "2-digit" : "numeric",
        minute: "2-digit",
        timeZone: "UTC",
      };
      if (hour12 !== undefined) opts.hour12 = hour12;
      fmt = new Intl.DateTimeFormat(lang, opts);
      _clockFmtCache.set(cacheKey, fmt);
    }
    return fmt.format(new Date(Date.UTC(2026, 0, 1, hour, minute, 0)));
  } catch {
    return `${m[1]}:${m[2]}`;
  }
}

export function formatSolarOffset(event: string, offsetSec: number | null | undefined): string {
  const base = event === "sunrise" ? "Sunrise" : "Sunset";
  const totalMin = Math.round((Number(offsetSec) || 0) / 60);
  if (!totalMin) return base;
  const sign = totalMin < 0 ? "\u2212" : "+";
  const abs = Math.abs(totalMin);
  const h = Math.floor(abs / 60);
  const m = abs % 60;
  const dur = h && m ? `${h}h ${m}m` : h ? `${h}h` : `${m}m`;
  return `${base} ${sign}${dur}`;
}

export function formatWeekdays(days: readonly string[] | null | undefined): string {
  const set = new Set((Array.isArray(days) ? days : []).filter((d) => Boolean(WEEKDAY_LABELS[d])));
  const idxs = WEEKDAY_ORDER.map((d, i) => (set.has(d) ? i : -1)).filter((i) => i >= 0);
  if (!idxs.length) return "No days";
  if (idxs.length === 7) return "Every day";
  if (idxs.length === 5 && idxs.every((i, n) => i === n)) return "Weekdays";
  if (idxs.length === 2 && idxs[0] === 5 && idxs[1] === 6) return "Weekends";
  if (idxs.length >= 3) {
    const missing: number[] = [];
    for (let i = 0; i < 7; i++) if (!set.has(WEEKDAY_ORDER[i])) missing.push(i);
    // Single contiguous missing arc mod 7 means the selected days form one cyclic run (e.g. Sun–Thu).
    let gapStart = -1;
    let contiguous = true;
    for (let k = 0; k < missing.length; k++) {
      if ((missing[(k + 1) % missing.length] - missing[k] + 7) % 7 !== 1) {
        if (gapStart !== -1) contiguous = false;
        gapStart = k;
      }
    }
    if (missing.length === 1 || contiguous) {
      const lastGap = missing.length === 1 ? missing[0] : missing[gapStart];
      const start = (lastGap + 1) % 7;
      const end = (start + idxs.length - 1) % 7;
      return `${WEEKDAY_LABELS[WEEKDAY_ORDER[start]]}–${WEEKDAY_LABELS[WEEKDAY_ORDER[end]]}`;
    }
  }
  const parts: string[] = [];
  for (let i = 0; i < idxs.length; ) {
    let j = i;
    while (j + 1 < idxs.length && idxs[j + 1] === idxs[j] + 1) j++;
    if (j - i >= 2) {
      parts.push(`${WEEKDAY_LABELS[WEEKDAY_ORDER[idxs[i]]]}–${WEEKDAY_LABELS[WEEKDAY_ORDER[idxs[j]]]}`);
    } else {
      for (let k = i; k <= j; k++) parts.push(WEEKDAY_LABELS[WEEKDAY_ORDER[idxs[k]]]);
    }
    i = j + 1;
  }
  return parts.join(", ");
}

export function summaryHelperIds(summary: RoutineSummary | null | undefined): string[] {
  if (!summary || typeof summary !== "object") return [];
  const ids: string[] = [];
  if ("time" in summary && summary.time?.helper) ids.push(summary.time.helper);
  if ("offset_sec" in summary && typeof summary.offset_sec === "object" && summary.offset_sec?.helper) {
    ids.push(summary.offset_sec.helper);
  }
  if ("stop_time" in summary && summary.stop_time?.helper) ids.push(summary.stop_time.helper);
  if ("auto_off" in summary && summary.auto_off?.helper) ids.push(summary.auto_off.helper);
  if ("auto_off_minutes" in summary && summary.auto_off_minutes?.helper) {
    ids.push(summary.auto_off_minutes.helper);
  }
  if ("triggers" in summary && Array.isArray(summary.triggers)) {
    for (const trig of summary.triggers) {
      if (trig.kind === "time" && trig.helper) ids.push(trig.helper);
    }
  }
  return [...new Set(ids)];
}

export function extractTimeHHMM(raw: unknown): string {
  if (typeof raw !== "string") return "";
  const match = raw.match(/(?:^|[\sT])(\d{2}:\d{2})(?::\d{2})?/);
  return match ? match[1] : "";
}

export function extractDateYYYYMMDD(raw: unknown): string {
  if (typeof raw !== "string") return "";
  const match = raw.match(/^(\d{4}-\d{2}-\d{2})/);
  return match ? match[1] : "";
}

export function todayYYYYMMDD(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function formatLastTriggered(raw: string | null | undefined): string {
  const dt = new Date(raw || NaN);
  if (Number.isNaN(dt.getTime())) return "Never";
  const diffMs = Date.now() - dt.getTime();
  if (diffMs >= 0 && diffMs < 60000) return "Just now";
  if (diffMs >= 0 && diffMs < 3600000) return `${Math.floor(diffMs / 60000)}m ago`;
  const hh = String(dt.getHours()).padStart(2, "0");
  const mm = String(dt.getMinutes()).padStart(2, "0");
  if (diffMs >= 0 && diffMs < 86400000) return `${hh}:${mm}`;
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${months[dt.getMonth()]} ${dt.getDate()}`;
}

export function parseNumState(st: HassEntity | null | undefined): number | null {
  const raw = st?.state;
  const ok = raw != null && raw !== "" && raw !== "unknown" && raw !== "unavailable" && Number.isFinite(Number(raw));
  return ok ? Number(raw) : null;
}

function resolveSummaryTime(
  spec: { value?: string; helper?: string } | null | undefined,
  states: Record<string, HassEntity | undefined>,
): string {
  if (!spec) return "";
  if (spec.helper) {
    const live = extractTimeHHMM(states[spec.helper]?.state);
    if (live) return live;
  }
  return spec.value || "";
}

function resolveSummaryBool(
  spec: SummaryValueDescriptor<boolean> | null | undefined,
  states: Record<string, HassEntity | undefined>,
): boolean {
  if (spec?.helper) {
    const st = states[spec.helper]?.state;
    if (st === "on") return true;
    if (st === "off") return false;
  }
  return Boolean(spec?.value);
}

function resolveSummarySunsetOffset(
  spec: SummaryValueDescriptor<number> | null | undefined,
  states: Record<string, HassEntity | undefined>,
): number {
  if (spec?.helper) {
    const num = parseNumState(states[spec.helper]);
    if (num != null) return -Math.max(0, num) * 60;
  }
  return Number(spec?.value) || 0;
}

/**
 * Formats a compact one-line schedule summary for a room routine,
 * resolving live helper overrides from `hass.states` when available.
 */
export function formatRoutineSummary(
  item: { summary?: RoutineSummary | null } | null | undefined,
  {
    hass = null,
    zoneId = null,
  }: { hass?: Pick<HomeAssistant, "states" | "locale"> | null; zoneId?: string | number | null } = {},
): string {
  const s = item?.summary;
  if (!s || typeof s !== "object") return "";
  const states = hass?.states ?? {};
  const zid = zoneId == null ? null : String(zoneId);
  if (s.kind === "wake_up") {
    const t = formatClockTime(resolveSummaryTime(s.time, states), hass);
    return t ? `${t} · ${formatWeekdays(s.weekdays)}` : formatWeekdays(s.weekdays);
  }
  if (s.kind === "bedtime") {
    const t = formatClockTime(resolveSummaryTime(s.time, states), hass);
    return [t, formatWeekdays(s.weekdays)].filter(Boolean).join(" · ");
  }
  if (s.kind === "nightlight") {
    const sceneLabel = s.scene?.label
      ? (zid != null && s.scene.by_zone?.[zid]) || s.scene.label
      : "Nightlight";
    const autoOff = resolveSummaryBool(s.auto_off, states);
    if (!autoOff) return sceneLabel;
    const liveMins = s.auto_off_minutes?.helper ? parseNumState(states[s.auto_off_minutes.helper]) : null;
    const mins = Math.max(0, Math.round(liveMins != null ? liveMins : Number(s.auto_off_minutes?.value) || 0));
    return mins > 0 ? `${sceneLabel} · ${mins} min` : sceneLabel;
  }
  if (s.kind === "evening_lights") {
    return `${formatSolarOffset("sunset", resolveSummarySunsetOffset(s.offset_sec, states))} · Every day`;
  }
  if (s.kind === "coming_home") {
    return `After ${formatSolarOffset("sunset", resolveSummarySunsetOffset(s.offset_sec, states)).toLowerCase()}`;
  }
  if (s.kind === "leaving_home") {
    return s.target_label ? `Turn off ${s.target_label}` : "Turn off lights";
  }
  if (s.kind === "away") {
    const start = formatSolarOffset("sunset", s.offset_sec);
    const stop = formatClockTime(resolveSummaryTime(s.stop_time, states), hass);
    return stop ? `${start}–${stop}` : start;
  }
  if (s.kind === "schedule") {
    const parts = (Array.isArray(s.triggers) ? s.triggers : [])
      .map((trig) =>
        trig.kind === "sun"
          ? formatSolarOffset(trig.event, trig.offset_sec)
          : formatClockTime(resolveSummaryTime(trig, states), hass),
      )
      .filter(Boolean);
    if (!parts.length) return "";
    const dayLabel = Array.isArray(s.weekdays)
      ? formatWeekdays(s.weekdays)
      : s.workday === "on"
        ? "Workdays"
        : s.workday === "off"
          ? "Days off"
          : "Every day";
    return `${parts.join(", ")} · ${dayLabel}`;
  }
  return "";
}

export function controlWidgetKind(entityId: string, state: HassEntity | null | undefined): ControlWidgetKind {
  if (!state) return "missing";
  const domain = entityDomain(entityId);
  if (domain === "input_datetime") {
    const hasDate = Boolean(state.attributes?.has_date);
    const hasTime = Boolean(state.attributes?.has_time);
    if (hasDate && hasTime) return "datetime_time";
    if (hasDate && !hasTime) return "date";
    return "time";
  }
  if (domain === "time") return "time";
  if (domain === "input_number") {
    const mode = state.attributes?.mode;
    if (mode === "box") return "box";
    if (mode === "slider") return "range";
    const min = Number(state.attributes?.min ?? 0);
    const max = Number(state.attributes?.max ?? 100);
    const step = Number(state.attributes?.step ?? 1);
    if (Number.isFinite(min) && Number.isFinite(max) && Number.isFinite(step) && step > 0) {
      return (max - min) / step <= 256 ? "range" : "box";
    }
    return "box";
  }
  if (domain === "input_select") return "select";
  if (domain === "input_boolean") return "toggle";
  return "missing";
}

export function roomAutomationsFor(zoneId: string | number): RoomAutomation[] {
  const zid = String(zoneId);
  const all: RoomAutomation[] = Array.isArray(shared.data?.room_automations) ? shared.data.room_automations : [];
  const matched = all.filter((a: RoomAutomation) => (a.zone_ids ?? []).map(String).includes(zid));
  return applyEntityOrder(matched, shared.data?.automation_order, (a: RoomAutomation) => a.entity_id);
}

// A tap on a routine's icon shows at once: the expected state is held until
// Home Assistant reports it or PENDING_MS passes.
export const routinePending = new Map<string, RoutinePendingEntry>();

export function routineOn(entityId: string, state: HassEntity | null | undefined): boolean {
  if (!state || isStateUnavailable(state)) return false;
  const actual = state.state === "on";
  const pending = routinePending.get(entityId);
  if (!pending) return actual;
  if (pending.value !== actual) return pending.value;
  if (pending.timer !== null) clearTimeout(pending.timer);
  routinePending.delete(entityId);
  return actual;
}

export function toggleRoutine(
  hass: HomeAssistant | null | undefined,
  entityId: string,
  next: boolean | null = null,
): boolean {
  const state = hass?.states?.[entityId];
  if (!hass || isStateUnavailable(state)) return false;
  const on = routineOn(entityId, state);
  const want = typeof next === "boolean" ? next : !on;
  const entry: RoutinePendingEntry = { value: want, timer: null };
  const settle = () => {
    if (routinePending.get(entityId) !== entry) return;
    if (entry.timer !== null) clearTimeout(entry.timer);
    routinePending.delete(entityId);
    notifySharedCards();
  };
  const prevTimer = routinePending.get(entityId)?.timer;
  if (prevTimer != null) clearTimeout(prevTimer);
  entry.timer = setTimeout(settle, PENDING_MS);
  routinePending.set(entityId, entry);
  notifySharedCards();
  catchToast(
    hass.callService("automation", want ? "turn_on" : "turn_off", {}, { entity_id: entityId }),
    settle,
  );
  return true;
}

export function runRoutine(hass: HomeAssistant | null | undefined, entityId: string): void {
  if (!hass || !entityId) return;
  catchToast(hass.callService("script", "turn_on", {}, { entity_id: entityId }));
}

export function makeRoutineControl({
  id,
  isScript,
  getHass,
  title = isScript ? "Run" : undefined,
}: {
  id: string;
  isScript: boolean;
  getHass: () => HomeAssistant | null | undefined;
  title?: string;
}): RoutineControlElement {
  if (isScript) {
    const btn: HTMLButtonElement = mk(
      "button",
      { type: "button", className: "run-btn", ...(title !== undefined ? { title } : {}) },
      haIcon("mdi:play"),
    );
    btn.addEventListener("click", (ev: Event) => {
      ev.stopPropagation();
      if (!btn.disabled) runRoutine(getHass(), id);
    });
    return btn;
  }
  const sw = makeHaSwitch("ha-sw") as HaSwitchElement;
  sw.addEventListener("click", (ev: Event) => ev.stopPropagation());
  sw.addEventListener("change", () => {
    const hass = getHass();
    if (sw.disabled || !toggleRoutine(hass, id, sw.checked)) {
      sw.checked = routineOn(id, hass?.states?.[id]);
    }
  });
  return sw;
}
