import { PENDING_MS, haIcon, mk } from "./constants.ts";
import { t, type LangSource, type TranslationKey } from "./i18n.ts";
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
const WEEKDAY_KEYS: Record<string, TranslationKey> = {
  mon: "routine_day_mon",
  tue: "routine_day_tue",
  wed: "routine_day_wed",
  thu: "routine_day_thu",
  fri: "routine_day_fri",
  sat: "routine_day_sat",
  sun: "routine_day_sun",
};
const MONTH_KEYS: readonly TranslationKey[] = [
  "routine_month_jan",
  "routine_month_feb",
  "routine_month_mar",
  "routine_month_apr",
  "routine_month_may",
  "routine_month_jun",
  "routine_month_jul",
  "routine_month_aug",
  "routine_month_sep",
  "routine_month_oct",
  "routine_month_nov",
  "routine_month_dec",
];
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

export function formatSolarOffset(
  event: string,
  offsetSec: number | null | undefined,
  lang: LangSource = "en",
): string {
  const base = event === "sunrise" ? t("routine_sunrise", lang) : t("routine_sunset", lang);
  const totalMin = Math.round((Number(offsetSec) || 0) / 60);
  if (!totalMin) return base;
  const sign = totalMin < 0 ? "\u2212" : "+";
  const abs = Math.abs(totalMin);
  const h = Math.floor(abs / 60);
  const m = abs % 60;
  const dur = h && m
    ? t("routine_dur_hm", lang, { h, m })
    : h
      ? t("routine_dur_h", lang, { h })
      : t("routine_dur_m", lang, { m });
  return `${base} ${sign}${dur}`;
}

export function formatWeekdays(days: readonly string[] | null | undefined, lang: LangSource = "en"): string {
  const labelFor = (d: string): string => t(WEEKDAY_KEYS[d], lang);
  const set = new Set((Array.isArray(days) ? days : []).filter((d) => Boolean(WEEKDAY_KEYS[d])));
  const idxs = WEEKDAY_ORDER.map((d, i) => (set.has(d) ? i : -1)).filter((i) => i >= 0);
  if (!idxs.length) return t("routine_no_days", lang);
  if (idxs.length === 7) return t("routine_every_day", lang);
  if (idxs.length === 5 && idxs.every((i, n) => i === n)) return t("routine_weekdays", lang);
  if (idxs.length === 2 && idxs[0] === 5 && idxs[1] === 6) return t("routine_weekends", lang);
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
      return `${labelFor(WEEKDAY_ORDER[start])}–${labelFor(WEEKDAY_ORDER[end])}`;
    }
  }
  const parts: string[] = [];
  for (let i = 0; i < idxs.length; ) {
    let j = i;
    while (j + 1 < idxs.length && idxs[j + 1] === idxs[j] + 1) j++;
    if (j - i >= 2) {
      parts.push(`${labelFor(WEEKDAY_ORDER[idxs[i]])}–${labelFor(WEEKDAY_ORDER[idxs[j]])}`);
    } else {
      for (let k = i; k <= j; k++) parts.push(labelFor(WEEKDAY_ORDER[idxs[k]]));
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

export function formatLastTriggered(raw: string | null | undefined, lang: LangSource = "en"): string {
  const dt = new Date(raw || NaN);
  if (Number.isNaN(dt.getTime())) return t("routine_never", lang);
  const diffMs = Date.now() - dt.getTime();
  if (diffMs >= 0 && diffMs < 60000) return t("routine_just_now", lang);
  if (diffMs >= 0 && diffMs < 3600000) return t("routine_mins_ago", lang, { n: Math.floor(diffMs / 60000) });
  const hh = String(dt.getHours()).padStart(2, "0");
  const mm = String(dt.getMinutes()).padStart(2, "0");
  if (diffMs >= 0 && diffMs < 86400000) return `${hh}:${mm}`;
  return `${t(MONTH_KEYS[dt.getMonth()], lang)} ${dt.getDate()}`;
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
    lang,
  }: {
    hass?: Pick<HomeAssistant, "states" | "locale" | "language"> | null;
    zoneId?: string | number | null;
    lang?: LangSource;
  } = {},
): string {
  const s = item?.summary;
  if (!s || typeof s !== "object") return "";
  const resolvedLang: LangSource = lang !== undefined ? lang : hass;
  const states = hass?.states ?? {};
  const zid = zoneId == null ? null : String(zoneId);
  if (s.kind === "wake_up") {
    const clock = formatClockTime(resolveSummaryTime(s.time, states), hass);
    const days = formatWeekdays(s.weekdays, resolvedLang);
    return clock ? `${clock} · ${days}` : days;
  }
  if (s.kind === "bedtime") {
    const clock = formatClockTime(resolveSummaryTime(s.time, states), hass);
    return [clock, formatWeekdays(s.weekdays, resolvedLang)].filter(Boolean).join(" · ");
  }
  if (s.kind === "nightlight") {
    const sceneLabel = s.scene?.label
      ? (zid != null && s.scene.by_zone?.[zid]) || s.scene.label
      : t("routine_nightlight", resolvedLang);
    const autoOff = resolveSummaryBool(s.auto_off, states);
    if (!autoOff) return sceneLabel;
    const liveMins = s.auto_off_minutes?.helper ? parseNumState(states[s.auto_off_minutes.helper]) : null;
    const mins = Math.max(0, Math.round(liveMins != null ? liveMins : Number(s.auto_off_minutes?.value) || 0));
    return mins > 0 ? t("routine_nightlight_mins", resolvedLang, { label: sceneLabel, mins }) : sceneLabel;
  }
  if (s.kind === "evening_lights") {
    const solar = formatSolarOffset("sunset", resolveSummarySunsetOffset(s.offset_sec, states), resolvedLang);
    return t("routine_solar_every_day", resolvedLang, { solar });
  }
  if (s.kind === "coming_home") {
    const sun = formatSolarOffset("sunset", resolveSummarySunsetOffset(s.offset_sec, states), resolvedLang).toLowerCase();
    return t("routine_after_sun", resolvedLang, { sun });
  }
  if (s.kind === "leaving_home") {
    return s.target_label
      ? t("routine_turn_off_target", resolvedLang, { target: s.target_label })
      : t("routine_turn_off_lights", resolvedLang);
  }
  if (s.kind === "away") {
    const start = formatSolarOffset("sunset", s.offset_sec, resolvedLang);
    const stop = formatClockTime(resolveSummaryTime(s.stop_time, states), hass);
    return stop ? `${start}–${stop}` : start;
  }
  if (s.kind === "schedule") {
    const parts = (Array.isArray(s.triggers) ? s.triggers : [])
      .map((trig) =>
        trig.kind === "sun"
          ? formatSolarOffset(trig.event, trig.offset_sec, resolvedLang)
          : formatClockTime(resolveSummaryTime(trig, states), hass),
      )
      .filter(Boolean);
    if (!parts.length) return "";
    const dayLabel = Array.isArray(s.weekdays)
      ? formatWeekdays(s.weekdays, resolvedLang)
      : s.workday === "on"
        ? t("routine_workdays", resolvedLang)
        : s.workday === "off"
          ? t("routine_days_off", resolvedLang)
          : t("routine_every_day", resolvedLang);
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
  title,
  lang,
}: {
  id: string;
  isScript: boolean;
  getHass: () => HomeAssistant | null | undefined;
  title?: string;
  lang?: LangSource;
}): RoutineControlElement {
  if (isScript) {
    const resolvedTitle = title !== undefined ? title : t("common_run", lang !== undefined ? lang : getHass());
    const btn: HTMLButtonElement = mk(
      "button",
      { type: "button", className: "run-btn", ...(resolvedTitle !== undefined ? { title: resolvedTitle } : {}) },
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
