import { PENDING_MS, haIcon, mk } from "./constants.js";
import { openRoutineSheets, shared } from "./state.js";
import { ScenicZhaCard, catchToast, notifySharedCards, unwatchShared, watchShared } from "./store.js";
import { HA_SW_CSS, ICON_BADGE_CSS, RUN_BTN_CSS, TACTILE_CSS, applyEntityOrder, makeHaSwitch, openHaEditor, statesChanged } from "./ui.js";

function entityDomain(entityId) {
  if (typeof entityId !== "string") return "";
  const dot = entityId.indexOf(".");
  return dot > 0 ? entityId.slice(0, dot) : "";
}

const BLUEPRINT_ICONS = {
  wake_up: "mdi:weather-sunset-up",
  evening_lights: "mdi:weather-sunset",
  bedtime: "mdi:weather-night",
  nightlight: "mdi:weather-night",
  coming_home: "mdi:home-import-outline",
  leaving_home: "mdi:home-export-outline",
  away: "mdi:shield-home-outline",
};
const WEEKDAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const WEEKDAY_LABELS = { mon: "Mon", tue: "Tue", wed: "Wed", thu: "Thu", fri: "Fri", sat: "Sat", sun: "Sun" };
const _clockFmtCache = new Map();

function automationIcon(entityId, state, summary = null) {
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

function mergeAutomationOrder(current, subset, baseline = []) {
  const cleaned = [...new Set((Array.isArray(subset) ? subset : []).filter((id) => typeof id === "string" && id))];
  if (!cleaned.length) return [];
  const seeded = [...new Set([...(Array.isArray(current) ? current : []), ...(Array.isArray(baseline) ? baseline : []), ...cleaned])];
  const subsetSet = new Set(cleaned);
  let idx = 0;
  return seeded.map((id) => (subsetSet.has(id) ? cleaned[idx++] : id));
}

function formatClockTime(hhmm, hass = null) {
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
      const opts = { hour: hour12 === false ? "2-digit" : "numeric", minute: "2-digit", timeZone: "UTC" };
      if (hour12 !== undefined) opts.hour12 = hour12;
      fmt = new Intl.DateTimeFormat(lang, opts);
      _clockFmtCache.set(cacheKey, fmt);
    }
    return fmt.format(new Date(Date.UTC(2026, 0, 1, hour, minute, 0)));
  } catch {
    return `${m[1]}:${m[2]}`;
  }
}

function formatSolarOffset(event, offsetSec) {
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

function formatWeekdays(days) {
  const set = new Set((Array.isArray(days) ? days : []).filter((d) => WEEKDAY_LABELS[d]));
  const idxs = WEEKDAY_ORDER.map((d, i) => (set.has(d) ? i : -1)).filter((i) => i >= 0);
  if (!idxs.length) return "No days";
  if (idxs.length === 7) return "Every day";
  if (idxs.length === 5 && idxs.every((i, n) => i === n)) return "Weekdays";
  if (idxs.length === 2 && idxs[0] === 5 && idxs[1] === 6) return "Weekends";
  if (idxs.length >= 3) {
    const missing = [];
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
  const parts = [];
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

function summaryHelperIds(summary) {
  if (!summary || typeof summary !== "object") return [];
  const ids = [];
  for (const key of ["time", "offset_sec", "stop_time", "auto_off", "auto_off_minutes"]) {
    if (summary[key]?.helper) ids.push(summary[key].helper);
  }
  if (Array.isArray(summary.triggers)) {
    for (const trig of summary.triggers) {
      if (trig?.helper) ids.push(trig.helper);
    }
  }
  return [...new Set(ids)];
}

function _resolveSummaryTime(spec, states) {
  if (!spec) return "";
  if (spec.helper) {
    const live = extractTimeHHMM(states[spec.helper]?.state);
    if (live) return live;
  }
  return spec.value || "";
}

function _resolveSummaryBool(spec, states) {
  if (spec?.helper) {
    const st = states[spec.helper]?.state;
    if (st === "on") return true;
    if (st === "off") return false;
  }
  return Boolean(spec?.value);
}

function _resolveSummarySunsetOffset(spec, states) {
  if (typeof spec === "number") return spec;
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
function formatRoutineSummary(item, { hass = null, zoneId = null } = {}) {
  const s = item?.summary;
  if (!s || typeof s !== "object") return "";
  const states = hass?.states ?? {};
  const zid = zoneId == null ? null : String(zoneId);
  if (s.kind === "wake_up") {
    const t = formatClockTime(_resolveSummaryTime(s.time, states), hass);
    return t ? `${t} · ${formatWeekdays(s.weekdays)}` : formatWeekdays(s.weekdays);
  }
  if (s.kind === "bedtime") {
    const t = formatClockTime(_resolveSummaryTime(s.time, states), hass);
    return [t, formatWeekdays(s.weekdays)].filter(Boolean).join(" · ");
  }
  if (s.kind === "nightlight") {
    const sceneLabel = s.scene?.label
      ? ((zid != null && s.scene.by_zone?.[zid]) || s.scene.label)
      : "Nightlight";
    const autoOff = _resolveSummaryBool(s.auto_off, states);
    if (!autoOff) return sceneLabel;
    const liveMins = s.auto_off_minutes?.helper ? parseNumState(states[s.auto_off_minutes.helper]) : null;
    const mins = Math.max(0, Math.round(liveMins != null ? liveMins : (Number(s.auto_off_minutes?.value) || 0)));
    return mins > 0 ? `${sceneLabel} · ${mins} min` : sceneLabel;
  }
  if (s.kind === "evening_lights") {
    return `${formatSolarOffset("sunset", _resolveSummarySunsetOffset(s.offset_sec, states))} · Every day`;
  }
  if (s.kind === "coming_home") {
    return `After ${formatSolarOffset("sunset", _resolveSummarySunsetOffset(s.offset_sec, states)).toLowerCase()}`;
  }
  if (s.kind === "leaving_home") {
    return s.target_label ? `Turn off ${s.target_label}` : "Turn off lights";
  }
  if (s.kind === "away") {
    const start = formatSolarOffset("sunset", s.offset_sec);
    const stop = formatClockTime(_resolveSummaryTime(s.stop_time, states), hass);
    return stop ? `${start}–${stop}` : start;
  }
  if (s.kind === "schedule") {
    const parts = (Array.isArray(s.triggers) ? s.triggers : []).map((trig) => (
      trig.kind === "sun"
        ? formatSolarOffset(trig.event, trig.offset_sec)
        : formatClockTime(_resolveSummaryTime(trig, states), hass)
    )).filter(Boolean);
    if (!parts.length) return "";
    const dayLabel = Array.isArray(s.weekdays)
      ? formatWeekdays(s.weekdays)
      : s.workday === "on" ? "Workdays" : s.workday === "off" ? "Days off" : "Every day";
    return `${parts.join(", ")} · ${dayLabel}`;
  }
  return "";
}

function extractTimeHHMM(raw) {
  if (typeof raw !== "string") return "";
  const match = raw.match(/(?:^|[\sT])(\d{2}:\d{2})(?::\d{2})?/);
  return match ? match[1] : "";
}

function extractDateYYYYMMDD(raw) {
  if (typeof raw !== "string") return "";
  const match = raw.match(/^(\d{4}-\d{2}-\d{2})/);
  return match ? match[1] : "";
}

function todayYYYYMMDD() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function formatLastTriggered(raw) {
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

function controlWidgetKind(entityId, state) {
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

function parseNumState(st) {
  const raw = st?.state;
  const ok = raw != null && raw !== "" && raw !== "unknown" && raw !== "unavailable" && Number.isFinite(Number(raw));
  return ok ? Number(raw) : null;
}

function roomAutomationsFor(zoneId) {
  const zid = String(zoneId);
  const all = Array.isArray(shared.data?.room_automations) ? shared.data.room_automations : [];
  const matched = all.filter((a) => (a.zone_ids ?? []).map(String).includes(zid));
  return applyEntityOrder(matched, shared.data?.automation_order, (a) => a.entity_id);
}



// A tap on a routine's icon shows at once: the expected state is held until
// Home Assistant reports it or PENDING_MS passes.
const routinePending = new Map();

function routineOn(entityId, state) {
  if (!state || state.state === "unavailable" || state.state === "unknown") return false;
  const actual = state.state === "on";
  const pending = routinePending.get(entityId);
  if (!pending) return actual;
  if (pending.value !== actual) return pending.value;
  clearTimeout(pending.timer);
  routinePending.delete(entityId);
  return actual;
}

function toggleRoutine(hass, entityId, next = null) {
  const state = hass?.states?.[entityId];
  if (!state || state.state === "unavailable" || state.state === "unknown") return false;
  const on = routineOn(entityId, state);
  const want = typeof next === "boolean" ? next : !on;
  const entry = { value: want, timer: null };
  const settle = () => {
    if (routinePending.get(entityId) !== entry) return;
    clearTimeout(entry.timer);
    routinePending.delete(entityId);
    notifySharedCards();
  };
  clearTimeout(routinePending.get(entityId)?.timer);
  entry.timer = setTimeout(settle, PENDING_MS);
  routinePending.set(entityId, entry);
  notifySharedCards();
  catchToast(hass.callService("automation", want ? "turn_on" : "turn_off", {}, { entity_id: entityId }), settle);
  return true;
}

function runRoutine(hass, entityId) {
  if (!hass || !entityId) return;
  const isScript = entityDomain(entityId) === "script";
  const call = isScript
    ? hass.callService("script", "turn_on", {}, { entity_id: entityId })
    : hass.callService("automation", "trigger", {}, { entity_id: entityId });
  catchToast(call);
}

function makeRoutineControl({ id, isScript, getHass, title = isScript ? "Run" : undefined }) {
  if (isScript) {
    const btn = mk("button", { type: "button", className: "run-btn", title }, haIcon("mdi:play"));
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (!btn.disabled) runRoutine(getHass(), id);
    });
    return btn;
  }
  const sw = makeHaSwitch("ha-sw");
  sw.addEventListener("click", (ev) => ev.stopPropagation());
  sw.addEventListener("change", () => {
    const hass = getHass();
    if (sw.disabled || !toggleRoutine(hass, id, sw.checked)) {
      sw.checked = routineOn(id, hass?.states?.[id]);
    }
  });
  return sw;
}

// One routine's panel: its header (native ha-switch toggles an automation while the icon
// badge is decorative, and the pencil opens it in Home Assistant) and a card of rows:
// its helpers, then when it last ran.
class ScenicZhaRoutine extends ScenicZhaCard {
  _validate(config) {
    if (!config?.entity_id) throw new Error("entity_id is required");
  }

  getCardSize() {
    return 3;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (!this._config) return;
    if (first && this.isConnected) watchShared(hass, this);
    const ids = (this._watchIds = this._watchIds || this._watching());
    if (statesChanged(this, hass, ids)) this._update();
  }

  connectedCallback() {
    if (this._hass && this._config) watchShared(this._hass, this);
  }

  disconnectedCallback() {
    openRoutineSheets.delete(this);
    unwatchShared(this);
    for (const node of this._nodes?.values() ?? []) this._cleanupControlNode(node);
  }

  _item() {
    const id = this._config.entity_id;
    return (Array.isArray(shared.data?.room_automations) ? shared.data.room_automations : [])
      .find((a) => a.entity_id === id);
  }

  // Rows below the name: the helpers found in the automation or script.
  _rowIds() {
    return [...new Set(this._item()?.helpers ?? [])];
  }

  _watching() {
    return [...new Set([this._config.entity_id, ...this._rowIds(), ...summaryHelperIds(this._item()?.summary)])];
  }

  _sharedChanged() {
    if (this._config?.sheet && shared.data && !this._item()) {
      this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
      return;
    }
    this._watchIds = null;
    this._seen = null;
    this._update();
  }

  _render() {
    const id = this._config.entity_id;
    const isScript = entityDomain(id) === "script";
    const inSheet = Boolean(this._config?.sheet);
    this.toggleAttribute("sheet", inSheet);
    for (const node of this._nodes?.values() ?? []) this._cleanupControlNode(node);
    this._nodes = new Map();
    this._root.innerHTML = `
      <style>
        ${TACTILE_CSS}
        ${ICON_BADGE_CSS}
        ${RUN_BTN_CSS}
        ${HA_SW_CSS}
        :host { display: block; padding: 0 var(--scenic-zha-pad, 16px) 32px; }
        :host([sheet]) { padding: 4px 20px calc(24px + var(--safe-area-inset-bottom, 0px)); }
        [hidden] { display: none !important; }
        .top { display: flex; align-items: center; gap: 12px; height: 56px; }
        .ib { flex: none; width: 44px; height: 44px; border: 0; border-radius: 50%; background: none; cursor: pointer;
              display: grid; place-items: center; color: var(--primary-text-color); --mdc-icon-size: 24px;
              -webkit-tap-highlight-color: transparent; transition: background-color 150ms; }
        .ib:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06); }
        .ib:active { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.12); }
        .pen { margin-right: -10px; color: var(--secondary-text-color); }
        :host([sheet]) .pen { margin-right: -4px; }
        .close { margin-right: -10px; }
        .name { flex: 1; min-width: 0; font-size: 22px; font-weight: 500; line-height: 28px; letter-spacing: -0.01em; color: var(--primary-text-color);
                white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .summary { margin-top: 2px; font-size: 13px; color: var(--secondary-text-color);
                   white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .rows { margin-top: 16px; border-radius: var(--ha-card-border-radius, 12px); border: 1px solid var(--divider-color);
                background: var(--ha-card-background, var(--card-background-color, #fff)); }
        .row { display: flex; align-items: center; gap: 12px; min-height: 56px; padding: 0 16px; font-size: 14px;
               color: var(--primary-text-color); }
        .row + .row { border-top: 1px solid var(--divider-color); }
        .row.missing, .row.unavailable { opacity: 0.6; }
        .lb { flex: 0 1 45%; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .val { margin-left: auto; color: var(--secondary-text-color); }
        .ctrl-widget { flex: 1; min-width: 0; display: flex; align-items: center; justify-content: flex-end; gap: 8px; }
        .ctrl-time, .ctrl-date, .ctrl-number, .ctrl-select {
          font: inherit; font-size: 14px; color: var(--primary-text-color); min-height: 40px;
          background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.05);
          border: 1px solid var(--divider-color); border-radius: 10px; padding: 6px 12px; max-width: 100%; box-sizing: border-box;
        }
        /* A phone zooms the page into a field with smaller text: 16 px keeps it still. */
        @media (pointer: coarse) { .ctrl-time, .ctrl-date, .ctrl-number, .ctrl-select { font-size: 16px; } }
        .ctrl-time:focus, .ctrl-date:focus, .ctrl-number:focus, .ctrl-select:focus {
          outline: none; border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color);
        }
        .ctrl-number { width: 76px; text-align: right; font-variant-numeric: tabular-nums; }
        .ctrl-select { min-width: 110px; max-width: 180px; cursor: pointer; }
        .ctrl-select option { background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color); }
        .ctrl-range { flex: 1; min-width: 72px; height: 40px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
        input.ctrl-toggle { width: 20px; height: 20px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
        .ctrl-val, .ctrl-unit { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; font-variant-numeric: tabular-nums; flex: none; }
        .ctrl-missing { font-size: 12px; color: var(--secondary-text-color); font-style: italic; }
      </style>
      <div class="top">
        <span class="badge auto-ic"><ha-icon></ha-icon></span>
        <div class="name"></div>
        <button type="button" class="ib pen" title="Edit in Home Assistant" aria-label="Edit in Home Assistant"><ha-icon icon="mdi:pencil"></ha-icon></button>
        ${inSheet ? `<button type="button" class="ib close" aria-label="Close"><ha-icon icon="mdi:close"></ha-icon></button>` : ""}
      </div>
      <div class="summary" hidden></div>
      <div class="rows">
        <div class="row last"><span class="lb">Last ran</span><span class="val"></span></div>
      </div>`;
    const $ = (sel) => this._root.querySelector(sel);
    const pen = $(".pen");
    const ctrl = makeRoutineControl({ id, isScript, getHass: () => this._hass });
    pen.before(ctrl);
    this._el = {
      badge: $(".badge"), icon: $(".badge ha-icon"), name: $(".name"), summary: $(".summary"), ctrl, pen, rows: $(".rows"),
      last: $(".last"),
    };
    $(".close")?.addEventListener("click", () => {
      this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
    });
    this._el.pen.addEventListener("click", () => {
      const configId = this._item()?.config_id;
      if (!configId) return;
      if (inSheet) {
        this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
      }
      openHaEditor(entityDomain(id), configId);
    });
  }

  _update() {
    if (!this._el) return;
    const id = this._config.entity_id;
    const st = this._hass?.states?.[id];
    const item = this._item();
    const admin = Boolean(this._hass?.user?.is_admin);
    const unavailable = !st || st.state === "unavailable";
    const { badge, icon, name, summary, ctrl, pen, rows, last } = this._el;
    const label = st?.attributes?.friendly_name || id;
    const on = routineOn(id, st);
    icon.setAttribute("icon", automationIcon(id, st, item?.summary));
    name.textContent = label;
    const summaryText = formatRoutineSummary(item, { hass: this._hass, zoneId: this._config?.zone_id });
    if (summary) {
      summary.textContent = summaryText;
      summary.hidden = !summaryText;
    }
    badge.classList.toggle("on", on);
    ctrl.disabled = unavailable;
    if (entityDomain(id) === "script") {
      ctrl.classList.toggle("on", on);
      ctrl.setAttribute("aria-label", `Run ${label}`);
    } else {
      ctrl.checked = on;
      ctrl.setAttribute("aria-label", `Toggle ${label}`);
    }
    pen.hidden = !(admin && item?.config_id);
    last.querySelector(".val").textContent = formatLastTriggered(st?.attributes?.last_triggered);
    const rowIds = this._rowIds();
    for (const [ctrlId, node] of this._nodes) {
      if (!rowIds.includes(ctrlId)) {
        this._cleanupControlNode(node);
        this._nodes.delete(ctrlId);
      }
    }
    for (const ctrlId of rowIds) {
      let node = this._nodes.get(ctrlId);
      if (!node) this._nodes.set(ctrlId, (node = this._createControlRow(ctrlId)));
      this._updateControlRow(node, ctrlId);
    }
    const want = [
      ...rowIds.map((ctrlId) => this._nodes.get(ctrlId).row),
      last,
    ];
    if (rows.children.length !== want.length || want.some((el, i) => rows.children[i] !== el)) rows.replaceChildren(...want);
  }

  _createControlRow(ctrlId) {
    const label = mk("span", { className: "lb" });
    const widget = mk("div", { className: "ctrl-widget" });
    const row = mk("div", { className: "row" }, label, widget);
    return {
      ctrlId, row, label, widget,
      kind: null, input: null, readout: null, optionsKey: "",
      dragging: false, dragTimer: null, pendingVal: null, pendingTimer: null,
    };
  }

  _isFocused(el) {
    return Boolean(el && (document.activeElement === el || this._root?.activeElement === el));
  }

  _clearControlPending(node) {
    if (!node) return;
    if (node.pendingTimer) {
      clearTimeout(node.pendingTimer);
      node.pendingTimer = null;
    }
    node.pendingVal = null;
  }

  _setControlPending(node, ctrlId, expectedVal) {
    if (!node) return;
    this._clearControlPending(node);
    node.pendingVal = expectedVal;
    node.pendingTimer = setTimeout(() => {
      node.pendingTimer = null;
      node.pendingVal = null;
      this._syncControlValue(node, ctrlId, { force: true });
    }, PENDING_MS);
  }

  _cleanupControlNode(node) {
    if (!node) return;
    if (node.dragTimer) {
      clearTimeout(node.dragTimer);
      node.dragTimer = null;
    }
    node.dragging = false;
    this._clearControlPending(node);
  }

  _buildControlWidget(node, ctrlId, kind) {
    this._cleanupControlNode(node);
    node.kind = kind;
    node.input = null;
    node.readout = null;
    node.optionsKey = "";
    node.widget.replaceChildren();
    const domain = entityDomain(ctrlId);
    const resync = () => this._syncControlValue(node, ctrlId, { force: true });
    const blurSync = () => this._syncControlValue(node, ctrlId, { ignoreFocus: true });
    const send = (val, callFn) => {
      this._setControlPending(node, ctrlId, val);
      Promise.resolve(callFn()).catch(resync);
    };

    if (kind === "missing") {
      node.widget.appendChild(mk("span", { className: "ctrl-missing", textContent: "Missing" }));
      return;
    }

    if (kind === "time" || kind === "datetime_time") {
      const input = mk("input", { type: "time", className: "ctrl-time" });
      input.addEventListener("change", () => {
        if (!this._hass) return;
        const val = String(input.value || "").trim();
        if (!/^\d{2}:\d{2}/.test(val)) return resync();
        const hhmm = val.slice(0, 5);
        const timeStr = `${hhmm}:00`;
        send(hhmm, () => {
          if (domain === "time") {
            return this._hass.callService("time", "set_value", { time: timeStr }, { entity_id: ctrlId });
          }
          if (kind === "datetime_time") {
            const datePrefix = extractDateYYYYMMDD(this._hass.states?.[ctrlId]?.state) || todayYYYYMMDD();
            return this._hass.callService("input_datetime", "set_datetime", { datetime: `${datePrefix} ${timeStr}` }, { entity_id: ctrlId });
          }
          return this._hass.callService("input_datetime", "set_datetime", { time: timeStr }, { entity_id: ctrlId });
        });
      });
      input.addEventListener("blur", blurSync);
      node.input = input;
      node.widget.appendChild(input);
      return;
    }

    if (kind === "date") {
      const input = mk("input", { type: "date", className: "ctrl-date" });
      input.addEventListener("change", () => {
        if (!this._hass) return;
        if (!input.value) return resync();
        send(input.value, () => this._hass.callService("input_datetime", "set_datetime", { date: input.value }, { entity_id: ctrlId }));
      });
      input.addEventListener("blur", blurSync);
      node.input = input;
      node.widget.appendChild(input);
      return;
    }

    if (kind === "toggle") {
      const input = makeHaSwitch("ctrl-toggle");
      input.addEventListener("change", () => {
        if (!this._hass) return;
        send(input.checked, () => this._hass.callService(entityDomain(ctrlId), input.checked ? "turn_on" : "turn_off", {}, { entity_id: ctrlId }));
      });
      node.input = input;
      node.widget.appendChild(input);
      return;
    }

    if (kind === "range") {
      const input = mk("input", { type: "range", className: "ctrl-range" });
      const valEl = mk("span", { className: "ctrl-val" });
      const clearDragTimer = () => {
        if (node.dragTimer) {
          clearTimeout(node.dragTimer);
          node.dragTimer = null;
        }
      };
      const endDragLater = () => {
        clearDragTimer();
        node.dragTimer = setTimeout(() => {
          node.dragTimer = null;
          node.dragging = false;
          blurSync();
        }, 0);
      };
      input.addEventListener("pointerdown", () => {
        clearDragTimer();
        node.dragging = true;
      });
      input.addEventListener("pointerup", endDragLater);
      input.addEventListener("pointercancel", endDragLater);
      input.addEventListener("input", () => {
        const unit = this._hass?.states?.[ctrlId]?.attributes?.unit_of_measurement || "";
        valEl.textContent = unit ? `${input.value} ${unit}` : String(input.value);
      });
      input.addEventListener("change", () => {
        clearDragTimer();
        node.dragging = false;
        if (!this._hass) return;
        const num = Number(input.value);
        if (!Number.isFinite(num)) return resync();
        send(num, () => this._hass.callService(domain, "set_value", { value: num }, { entity_id: ctrlId }));
      });
      input.addEventListener("blur", () => {
        clearDragTimer();
        node.dragging = false;
        blurSync();
      });
      node.input = input;
      node.readout = valEl;
      node.widget.append(input, valEl);
      return;
    }

    if (kind === "box") {
      const input = mk("input", { type: "number", className: "ctrl-number" });
      const unitEl = mk("span", { className: "ctrl-unit" });
      input.addEventListener("change", () => {
        if (!this._hass) return;
        const raw = String(input.value ?? "").trim();
        if (!raw) return resync();
        const num = Number(raw);
        const attrs = this._hass.states?.[ctrlId]?.attributes || {};
        const min = attrs.min != null ? Number(attrs.min) : null;
        const max = attrs.max != null ? Number(attrs.max) : null;
        if (
          !Number.isFinite(num)
          || (min != null && Number.isFinite(min) && num < min)
          || (max != null && Number.isFinite(max) && num > max)
        ) {
          return resync();
        }
        send(num, () => this._hass.callService(domain, "set_value", { value: num }, { entity_id: ctrlId }));
      });
      input.addEventListener("blur", blurSync);
      node.input = input;
      node.readout = unitEl;
      node.widget.append(input, unitEl);
      return;
    }

    if (kind === "select") {
      const select = mk("select", { className: "ctrl-select" });
      select.addEventListener("change", () => {
        if (!this._hass) return;
        send(select.value, () => this._hass.callService(domain, "select_option", { option: select.value }, { entity_id: ctrlId }));
      });
      node.input = select;
      node.widget.appendChild(select);
    }
  }

  _syncControlValue(node, ctrlId, { force = false, ignoreFocus = false } = {}) {
    const st = this._hass?.states?.[ctrlId] || null;
    const kind = node?.kind;
    if (!st || !node?.input || !kind || kind === "missing") return;
    const unavailable = st.state === "unavailable";
    const attrs = st.attributes || {};
    if (force || unavailable || st.state === "unknown") {
      this._clearControlPending(node);
    }

    if (kind === "time" || kind === "datetime_time" || kind === "date") {
      const realVal = kind === "date" ? extractDateYYYYMMDD(st.state) : extractTimeHHMM(st.state);
      if (!force && node.pendingVal !== null) {
        if (realVal === node.pendingVal) this._clearControlPending(node);
        else return;
      }
      if (force || ignoreFocus || !this._isFocused(node.input)) {
        node.input.value = realVal;
      }
    } else if (kind === "range" || kind === "box") {
      const unit = typeof attrs.unit_of_measurement === "string" ? attrs.unit_of_measurement : "";
      const num = parseNumState(st);
      const validNum = num !== null;
      if (kind === "range") {
        if (!force && node.pendingVal !== null) {
          if (validNum && num === node.pendingVal) {
            this._clearControlPending(node);
          } else {
            if (node.readout) {
              const shown = node.dragging ? String(node.input.value) : String(node.pendingVal);
              node.readout.textContent = unit ? `${shown} ${unit}` : shown;
            }
            return;
          }
        }
        if (force || !node.dragging) {
          node.input.value = validNum ? String(num) : "";
          if (node.readout) {
            node.readout.textContent = validNum ? (unit ? `${num} ${unit}` : String(num)) : "—";
          }
        } else if (node.readout) {
          node.readout.textContent = unit ? `${node.input.value} ${unit}` : String(node.input.value);
        }
      } else {
        if (node.readout) {
          node.readout.textContent = unit;
          node.readout.hidden = !unit;
        }
        if (!force && node.pendingVal !== null) {
          if (num === node.pendingVal) this._clearControlPending(node);
          else return;
        }
        if (force || ignoreFocus || !this._isFocused(node.input)) {
          node.input.value = validNum ? String(num) : "";
        }
      }
    } else if (kind === "toggle") {
      const realVal = st.state === "on";
      if (!force && node.pendingVal !== null) {
        if (realVal === node.pendingVal) this._clearControlPending(node);
        else return;
      }
      node.input.checked = realVal;
    } else if (kind === "select") {
      const realVal = typeof st.state === "string" ? st.state : null;
      if (!force && node.pendingVal !== null) {
        if (realVal === node.pendingVal) this._clearControlPending(node);
        else return;
      }
      if (realVal !== null) {
        node.input.value = realVal;
      }
    }
  }

  _updateControlRow(node, ctrlId) {
    const st = this._hass?.states?.[ctrlId] || null;
    const missing = !st;
    const unavailable = !missing && st.state === "unavailable";
    const label = st?.attributes?.friendly_name || ctrlId;
    node.label.textContent = label;
    node.label.title = label;
    node.row.classList.toggle("missing", missing);
    node.row.classList.toggle("unavailable", unavailable);

    const kind = controlWidgetKind(ctrlId, st);
    if (node.kind !== kind) this._buildControlWidget(node, ctrlId, kind);
    if (kind === "missing" || !node.input) return;

    node.input.disabled = unavailable;
    node.input.setAttribute("aria-label", label);
    const attrs = st.attributes || {};

    if (kind === "range" || kind === "box") {
      const min = attrs.min != null ? attrs.min : 0;
      const max = attrs.max != null ? attrs.max : 100;
      const step = attrs.step != null ? attrs.step : 1;
      node.input.min = String(min);
      node.input.max = String(max);
      node.input.step = String(step);
    } else if (kind === "select") {
      const options = Array.isArray(attrs.options) ? attrs.options.map((o) => String(o)) : [];
      const optionsKey = JSON.stringify(options);
      if (node.optionsKey !== optionsKey) {
        node.optionsKey = optionsKey;
        node.input.replaceChildren(...options.map((opt) => mk("option", { value: opt, textContent: opt })));
      }
    }
    this._syncControlValue(node, ctrlId);
  }
}

export { ScenicZhaRoutine, automationIcon, controlWidgetKind, entityDomain, formatClockTime, formatRoutineSummary, formatSolarOffset, formatWeekdays, makeRoutineControl, mergeAutomationOrder, roomAutomationsFor, routineOn, routinePending, summaryHelperIds, toggleRoutine };
