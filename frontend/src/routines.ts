import { css, html, nothing, type CSSResultGroup, type PropertyValues, type TemplateResult } from "lit";
import { ScenicZhaCard } from "./base-card.ts";
import { PENDING_MS, mk } from "./constants.ts";
import { t } from "./i18n.ts";
import {
  automationIcon,
  controlWidgetKind,
  entityDomain,
  extractDateYYYYMMDD,
  extractTimeHHMM,
  formatClockTime,
  formatLastTriggered,
  formatRoutineSummary,
  formatSolarOffset,
  formatWeekdays,
  makeRoutineControl,
  mergeAutomationOrder,
  parseNumState,
  roomAutomationsFor,
  routineOn,
  routinePending,
  summaryHelperIds,
  todayYYYYMMDD,
  toggleRoutine,
  type ControlWidgetKind,
  type HaSwitchElement,
  type RoutineControlElement,
  type RoutinePendingEntry,
} from "./routines-logic.ts";
import { openRoutineSheets, shared } from "./state.ts";
import { unwatchShared, watchShared } from "./store.ts";
import { HA_SW_CSS, ICON_BADGE_CSS, RUN_BTN_CSS, TACTILE_CSS } from "./styles.ts";
import type { HomeAssistant, RoomAutomation, RoutineCardConfig, RoutineCardLike } from "./types.ts";
import { makeHaSwitch, openHaEditor } from "./ui.ts";

type ControlInputElement = HTMLInputElement | HTMLSelectElement | HaSwitchElement;

interface ControlNode {
  ctrlId: string;
  row: HTMLDivElement;
  label: HTMLSpanElement;
  widget: HTMLDivElement;
  kind: ControlWidgetKind | null;
  input: ControlInputElement | null;
  readout: HTMLSpanElement | null;
  optionsKey: string;
  dragging: boolean;
  dragTimer: ReturnType<typeof setTimeout> | null;
  pendingVal: string | number | boolean | null;
  pendingTimer: ReturnType<typeof setTimeout> | null;
}

interface RoutineElements {
  badge: HTMLElement;
  icon: HTMLElement;
  name: HTMLElement;
  summary: HTMLElement | null;
  ctrl: RoutineControlElement;
  pen: HTMLButtonElement;
  rows: HTMLElement;
  last: HTMLElement;
}

// One routine's panel: its header (native ha-switch toggles an automation while the icon
// badge is decorative, and the pencil opens it in Home Assistant) and a card of rows:
// its helpers, then when it last ran.
class ScenicZhaRoutine extends ScenicZhaCard {
  static override styles: CSSResultGroup = [
    TACTILE_CSS,
    ICON_BADGE_CSS,
    RUN_BTN_CSS,
    HA_SW_CSS,
    css`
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
    `,
  ];

  _nodes: Map<string, ControlNode>;
  _el: RoutineElements | null;

  constructor() {
    super();
    this._nodes = new Map();
    this._el = null;
  }

  private get _routineConfig(): RoutineCardConfig | null {
    return this._config as RoutineCardConfig | null;
  }

  protected override _validate(config: Record<string, unknown>): void {
    if (!config?.entity_id || typeof config.entity_id !== "string") {
      throw new Error("entity_id is required");
    }
  }

  override getCardSize(): number {
    return 3;
  }

  protected override _onHass(hass: HomeAssistant | null, prev: HomeAssistant | null): void {
    if (!prev && hass && this._config && this.isConnected) {
      watchShared(hass, this);
    }
  }

  override connectedCallback(): void {
    super.connectedCallback();
    if (this._hass && this._config) watchShared(this._hass, this);
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    openRoutineSheets.delete(this as unknown as RoutineCardLike);
    unwatchShared(this);
    for (const node of this._nodes.values()) this._cleanupControlNode(node);
  }

  _item(): RoomAutomation | undefined {
    const id = this._routineConfig?.entity_id;
    if (!id) return undefined;
    return (Array.isArray(shared.data?.room_automations) ? shared.data.room_automations : []).find(
      (a) => a.entity_id === id,
    );
  }

  // Rows below the name: the helpers found in the automation or script.
  _rowIds(): string[] {
    return [...new Set(this._item()?.helpers ?? [])];
  }

  protected override _watching(): string[] {
    const id = this._routineConfig?.entity_id;
    return [...new Set([...(id ? [id] : []), ...this._rowIds(), ...summaryHelperIds(this._item()?.summary)])];
  }

  _sharedChanged(): void {
    if (this._routineConfig?.sheet && shared.data && !this._item()) {
      this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
      return;
    }
    this._watchIds = null;
    this._seen = null;
    this.requestUpdate();
  }

  private _onCloseClick = (): void => {
    this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
  };

  private _onPenClick = (): void => {
    const id = this._routineConfig?.entity_id;
    const configId = this._item()?.config_id;
    if (!id || !configId) return;
    if (this._routineConfig?.sheet) {
      this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
    }
    openHaEditor(entityDomain(id), configId);
  };

  protected override render(): TemplateResult {
    const inSheet = Boolean(this._routineConfig?.sheet);
    const editHaLabel = t("routine_edit_ha", this._hass);
    return html`
      <div class="top">
        <span class="badge auto-ic"><ha-icon></ha-icon></span>
        <div class="name"></div>
        <button
          type="button"
          class="ib pen"
          title=${editHaLabel}
          aria-label=${editHaLabel}
          @click=${this._onPenClick}
        >
          <ha-icon icon="mdi:pencil"></ha-icon>
        </button>
        ${inSheet
          ? html`<button type="button" class="ib close" aria-label=${t("common_close", this._hass)} @click=${this._onCloseClick}>
              <ha-icon icon="mdi:close"></ha-icon>
            </button>`
          : nothing}
      </div>
      <div class="summary" hidden></div>
      <div class="rows">
        <div class="row last"><span class="lb">${t("routine_last_ran", this._hass)}</span><span class="val"></span></div>
      </div>
    `;
  }

  protected override firstUpdated(): void {
    this._rebuildChrome();
  }

  protected override updated(changed: PropertyValues): void {
    if (changed.has("_config")) {
      if (this._hass && this._config && this.isConnected) {
        watchShared(this._hass, this);
      }
      if (this._el) {
        this._rebuildChrome();
      }
    }
    this._update();
  }

  _rebuildChrome(): void {
    const cfg = this._routineConfig;
    if (!cfg) return;
    const id = cfg.entity_id;
    const isScript = entityDomain(id) === "script";
    const inSheet = Boolean(cfg.sheet);
    this.toggleAttribute("sheet", inSheet);
    for (const node of this._nodes.values()) this._cleanupControlNode(node);
    this._nodes.clear();
    this._el?.ctrl.remove();
    const root = this.renderRoot;
    const $ = (sel: string): HTMLElement | null => root.querySelector(sel);
    const pen = $(".pen") as HTMLButtonElement | null;
    const badge = $(".badge");
    const icon = $(".badge ha-icon");
    const name = $(".name");
    const summary = $(".summary");
    const rows = $(".rows");
    const last = $(".last");
    if (!pen || !badge || !icon || !name || !rows || !last) return;
    const ctrl = makeRoutineControl({ id, isScript, getHass: () => this._hass, lang: this._hass });
    pen.before(ctrl);
    this._el = { badge, icon, name, summary, ctrl, pen, rows, last };
  }

  _update(): void {
    const cfg = this._routineConfig;
    if (!this._el || !cfg) return;
    const id = cfg.entity_id;
    const st = this._hass?.states?.[id];
    const item = this._item();
    const admin = Boolean(this._hass?.user?.is_admin);
    const unavailable = !st || st.state === "unavailable";
    const { badge, icon, name, summary, ctrl, pen, rows, last } = this._el;
    const label = st?.attributes?.friendly_name || id;
    const on = routineOn(id, st);
    icon.setAttribute("icon", automationIcon(id, st, item?.summary));
    name.textContent = label;
    const summaryText = formatRoutineSummary(item, { hass: this._hass, zoneId: cfg.zone_id, lang: this._hass });
    if (summary) {
      summary.textContent = summaryText;
      summary.hidden = !summaryText;
    }
    badge.classList.toggle("on", on);
    ctrl.disabled = unavailable;
    if (entityDomain(id) === "script") {
      ctrl.classList.toggle("on", on);
      ctrl.title = t("common_run", this._hass);
      ctrl.setAttribute("aria-label", t("routine_run_name", this._hass, { name: label }));
    } else {
      (ctrl as HaSwitchElement).checked = on;
      ctrl.setAttribute("aria-label", t("routine_toggle_name", this._hass, { name: label }));
    }
    pen.hidden = !(admin && item?.config_id);
    const lastVal = last.querySelector(".val");
    if (lastVal) lastVal.textContent = formatLastTriggered(st?.attributes?.last_triggered, this._hass);
    const rowIds = this._rowIds();
    for (const [ctrlId, node] of this._nodes) {
      if (!rowIds.includes(ctrlId)) {
        this._cleanupControlNode(node);
        this._nodes.delete(ctrlId);
      }
    }
    for (const ctrlId of rowIds) {
      let node = this._nodes.get(ctrlId);
      if (!node) {
        node = this._createControlRow(ctrlId);
        this._nodes.set(ctrlId, node);
      }
      this._updateControlRow(node, ctrlId);
    }
    const want: HTMLElement[] = [
      ...rowIds.map((ctrlId) => this._nodes.get(ctrlId)!.row),
      last,
    ];
    if (rows.children.length !== want.length || want.some((el, i) => rows.children[i] !== el)) {
      rows.replaceChildren(...want);
    }
  }

  _createControlRow(ctrlId: string): ControlNode {
    const label = mk("span", { className: "lb" });
    const widget = mk("div", { className: "ctrl-widget" });
    const row = mk("div", { className: "row" }, label, widget);
    return {
      ctrlId,
      row,
      label,
      widget,
      kind: null,
      input: null,
      readout: null,
      optionsKey: "",
      dragging: false,
      dragTimer: null,
      pendingVal: null,
      pendingTimer: null,
    };
  }

  _isFocused(el: HTMLElement | null): boolean {
    const root = this.shadowRoot;
    return Boolean(el && (document.activeElement === el || root?.activeElement === el));
  }

  _clearControlPending(node: ControlNode | null | undefined): void {
    if (!node) return;
    if (node.pendingTimer) {
      clearTimeout(node.pendingTimer);
      node.pendingTimer = null;
    }
    node.pendingVal = null;
  }

  _setControlPending(node: ControlNode | null | undefined, ctrlId: string, expectedVal: string | number | boolean): void {
    if (!node) return;
    this._clearControlPending(node);
    node.pendingVal = expectedVal;
    node.pendingTimer = setTimeout(() => {
      node.pendingTimer = null;
      node.pendingVal = null;
      this._syncControlValue(node, ctrlId, { force: true });
    }, PENDING_MS);
  }

  _cleanupControlNode(node: ControlNode | null | undefined): void {
    if (!node) return;
    if (node.dragTimer) {
      clearTimeout(node.dragTimer);
      node.dragTimer = null;
    }
    node.dragging = false;
    this._clearControlPending(node);
  }

  _buildControlWidget(node: ControlNode, ctrlId: string, kind: ControlWidgetKind): void {
    this._cleanupControlNode(node);
    node.kind = kind;
    node.input = null;
    node.readout = null;
    node.optionsKey = "";
    node.widget.replaceChildren();
    const domain = entityDomain(ctrlId);
    const resync = (): void => this._syncControlValue(node, ctrlId, { force: true });
    const blurSync = (): void => this._syncControlValue(node, ctrlId, { ignoreFocus: true });
    const send = (val: string | number | boolean, callFn: () => Promise<unknown>): void => {
      this._setControlPending(node, ctrlId, val);
      Promise.resolve(callFn()).catch(resync);
    };

    if (kind === "missing") {
      node.widget.appendChild(mk("span", { className: "ctrl-missing", textContent: t("routine_missing", this._hass) }));
      return;
    }

    if (kind === "time" || kind === "datetime_time") {
      const input = mk("input", { type: "time", className: "ctrl-time" });
      input.addEventListener("change", () => {
        const hass = this._hass;
        if (!hass) return;
        const val = String(input.value || "").trim();
        if (!/^\d{2}:\d{2}/.test(val)) return resync();
        const hhmm = val.slice(0, 5);
        const timeStr = `${hhmm}:00`;
        send(hhmm, () => {
          if (domain === "time") {
            return hass.callService("time", "set_value", { time: timeStr }, { entity_id: ctrlId });
          }
          if (kind === "datetime_time") {
            const datePrefix = extractDateYYYYMMDD(hass.states?.[ctrlId]?.state) || todayYYYYMMDD();
            return hass.callService(
              "input_datetime",
              "set_datetime",
              { datetime: `${datePrefix} ${timeStr}` },
              { entity_id: ctrlId },
            );
          }
          return hass.callService("input_datetime", "set_datetime", { time: timeStr }, { entity_id: ctrlId });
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
        const hass = this._hass;
        if (!hass) return;
        if (!input.value) return resync();
        send(input.value, () =>
          hass.callService("input_datetime", "set_datetime", { date: input.value }, { entity_id: ctrlId }),
        );
      });
      input.addEventListener("blur", blurSync);
      node.input = input;
      node.widget.appendChild(input);
      return;
    }

    if (kind === "toggle") {
      const input = makeHaSwitch("ctrl-toggle") as HaSwitchElement;
      input.addEventListener("change", () => {
        const hass = this._hass;
        if (!hass) return;
        send(input.checked, () =>
          hass.callService(domain, input.checked ? "turn_on" : "turn_off", {}, { entity_id: ctrlId }),
        );
      });
      node.input = input;
      node.widget.appendChild(input);
      return;
    }

    if (kind === "range") {
      const input = mk("input", { type: "range", className: "ctrl-range" });
      const valEl = mk("span", { className: "ctrl-val" });
      const clearDragTimer = (): void => {
        if (node.dragTimer) {
          clearTimeout(node.dragTimer);
          node.dragTimer = null;
        }
      };
      const endDragLater = (): void => {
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
        const hass = this._hass;
        if (!hass) return;
        const num = Number(input.value);
        if (!Number.isFinite(num)) return resync();
        send(num, () => hass.callService(domain, "set_value", { value: num }, { entity_id: ctrlId }));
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
        const hass = this._hass;
        if (!hass) return;
        const raw = String(input.value ?? "").trim();
        if (!raw) return resync();
        const num = Number(raw);
        const attrs = hass.states?.[ctrlId]?.attributes || {};
        const min = attrs.min != null ? Number(attrs.min) : null;
        const max = attrs.max != null ? Number(attrs.max) : null;
        if (
          !Number.isFinite(num) ||
          (min != null && Number.isFinite(min) && num < min) ||
          (max != null && Number.isFinite(max) && num > max)
        ) {
          return resync();
        }
        send(num, () => hass.callService(domain, "set_value", { value: num }, { entity_id: ctrlId }));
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
        const hass = this._hass;
        if (!hass) return;
        send(select.value, () => hass.callService(domain, "select_option", { option: select.value }, { entity_id: ctrlId }));
      });
      select.addEventListener("blur", blurSync);
      node.input = select;
      node.widget.appendChild(select);
    }
  }

  _syncControlValue(
    node: ControlNode | null | undefined,
    ctrlId: string,
    { force = false, ignoreFocus = false }: { force?: boolean; ignoreFocus?: boolean } = {},
  ): void {
    const st = this._hass?.states?.[ctrlId] || null;
    const kind = node?.kind;
    if (!st || !node?.input || !kind || kind === "missing") return;
    const unavailable = st.state === "unavailable";
    const attrs = st.attributes || {};
    if (force || unavailable || st.state === "unknown") {
      this._clearControlPending(node);
    }

    if (kind === "time" || kind === "datetime_time" || kind === "date") {
      const inputEl = node.input as HTMLInputElement;
      const realVal = kind === "date" ? extractDateYYYYMMDD(st.state) : extractTimeHHMM(st.state);
      if (!force && node.pendingVal !== null) {
        if (realVal === node.pendingVal) this._clearControlPending(node);
        else return;
      }
      if (force || ignoreFocus || !this._isFocused(inputEl)) {
        inputEl.value = realVal;
      }
    } else if (kind === "range" || kind === "box") {
      const inputEl = node.input as HTMLInputElement;
      const unit = typeof attrs.unit_of_measurement === "string" ? attrs.unit_of_measurement : "";
      const num = parseNumState(st);
      const validNum = num !== null;
      if (kind === "range") {
        if (!force && node.pendingVal !== null) {
          if (validNum && num === node.pendingVal) {
            this._clearControlPending(node);
          } else {
            if (node.readout) {
              const shown = node.dragging ? String(inputEl.value) : String(node.pendingVal);
              node.readout.textContent = unit ? `${shown} ${unit}` : shown;
            }
            return;
          }
        }
        if (force || !node.dragging) {
          inputEl.value = validNum ? String(num) : "";
          if (node.readout) {
            node.readout.textContent = validNum ? (unit ? `${num} ${unit}` : String(num)) : "—";
          }
        } else if (node.readout) {
          node.readout.textContent = unit ? `${inputEl.value} ${unit}` : String(inputEl.value);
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
        if (force || ignoreFocus || !this._isFocused(inputEl)) {
          inputEl.value = validNum ? String(num) : "";
        }
      }
    } else if (kind === "toggle") {
      const toggleEl = node.input as HaSwitchElement;
      const realVal = st.state === "on";
      if (!force && node.pendingVal !== null) {
        if (realVal === node.pendingVal) this._clearControlPending(node);
        else return;
      }
      toggleEl.checked = realVal;
    } else if (kind === "select") {
      const selectEl = node.input as HTMLSelectElement;
      const realVal = typeof st.state === "string" ? st.state : null;
      if (!force && node.pendingVal !== null) {
        if (realVal === node.pendingVal) this._clearControlPending(node);
        else return;
      }
      if (realVal !== null && (force || ignoreFocus || !this._isFocused(selectEl))) {
        selectEl.value = realVal;
      }
    }
  }

  _updateControlRow(node: ControlNode, ctrlId: string): void {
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
    if (kind === "missing") {
      const missingEl = node.widget.querySelector(".ctrl-missing");
      if (missingEl) missingEl.textContent = t("routine_missing", this._hass);
    }
    if (!st || kind === "missing" || !node.input) return;

    node.input.disabled = unavailable;
    node.input.setAttribute("aria-label", label);
    const attrs = st.attributes || {};

    if (kind === "range" || kind === "box") {
      const inputEl = node.input as HTMLInputElement;
      const min = attrs.min != null ? attrs.min : 0;
      const max = attrs.max != null ? attrs.max : 100;
      const step = attrs.step != null ? attrs.step : 1;
      inputEl.min = String(min);
      inputEl.max = String(max);
      inputEl.step = String(step);
    } else if (kind === "select") {
      const selectEl = node.input as HTMLSelectElement;
      const options = Array.isArray(attrs.options) ? attrs.options.map((o) => String(o)) : [];
      const optionsKey = JSON.stringify(options);
      if (node.optionsKey !== optionsKey) {
        node.optionsKey = optionsKey;
        selectEl.replaceChildren(...options.map((opt) => mk("option", { value: opt, textContent: opt })));
      }
    }
    this._syncControlValue(node, ctrlId);
  }
}

export {
  ScenicZhaRoutine,
  automationIcon,
  controlWidgetKind,
  entityDomain,
  formatClockTime,
  formatRoutineSummary,
  formatSolarOffset,
  formatWeekdays,
  makeRoutineControl,
  mergeAutomationOrder,
  roomAutomationsFor,
  routineOn,
  routinePending,
  summaryHelperIds,
  toggleRoutine,
};
export type { ControlWidgetKind, HaSwitchElement, RoutineControlElement, RoutinePendingEntry };
