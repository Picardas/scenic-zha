import {
  css,
  html,
  nothing,
  type CSSResultGroup,
  type PropertyDeclarations,
  type PropertyValues,
  type TemplateResult,
} from "lit";
import { keyed } from "lit/directives/keyed.js";
import { live } from "lit/directives/live.js";
import { ref } from "lit/directives/ref.js";
import { repeat } from "lit/directives/repeat.js";
import { styleMap } from "lit/directives/style-map.js";
import { TRIO_GRADIENTS, addSceneSheet } from "./add-scene.ts";
import { ScenicZhaCard } from "./base-card.ts";
import { sceneColours, sceneLook } from "./colors.ts";
import { haIcon, mk } from "./constants.ts";
import { t, type LangSource } from "./i18n.ts";
import { sceneImageUrl } from "./images.ts";
import { stripSizes } from "./library.ts";
import { openLightPicker } from "./light-picker.ts";
import {
  automationIcon,
  entityDomain,
  formatRoutineSummary,
  mergeAutomationOrder,
  roomAutomationsFor,
  routineOn,
  routinePending,
  summaryHelperIds,
  type HaSwitchElement,
} from "./routines.ts";
import { runRoutine, toggleRoutine } from "./routines-logic.ts";
import { STRIP_CSS, SceneStrip, type SceneStripHolder, type SceneTileElement } from "./scene-strip.ts";
import { openSheet, penButton, sheetFooter, textButton } from "./sheet.ts";
import { openPickers, openRoutineSheets, openSheets, shared } from "./state.ts";
import {
  areaCounts,
  changeShared,
  checkRooms,
  findZone,
  lastSetup,
  loadSetup,
  mergeZonePlugs,
  setRoomsHass,
  unwatchShared,
  watchShared,
  zoneDisplay,
  zoneHead,
} from "./store.ts";
import {
  AUTO_EDIT_ROW_CSS,
  EDIT_ROW_CSS,
  FOCUS_CSS,
  HA_SW_CSS,
  HEAD_PEN_CSS,
  ICON_BADGE_CSS,
  RUN_BTN_CSS,
  TACTILE_CSS,
  TILE_CSS,
} from "./styles.ts";
import type {
  HassArea,
  HassState,
  HomeAssistant,
  LightBarConfig,
  PlugEntry,
  RoomCardConfig,
  RoutineCardLike,
  SceneTileConfig,
  SharedCard,
  SheetLike,
  SwitchEntry,
  ZoneEntry,
} from "./types.ts";
import {
  applyEntityOrder,
  attachScrollButtons,
  freeScroll,
  openHaEditor,
  sortable,
  statesChanged,
  type SortableHandle,
} from "./ui.ts";

export interface RoomWatchHost {
  _roomsAreasRef?: Record<string, HassArea | undefined> | null;
  _roomsWatchIds?: string[] | null;
  _roomsStateTracker?: { _seen: (HassState | undefined)[] | null } | null;
}

export interface MakeEditRowOptions {
  id: string | number;
  icon: string;
  name: string;
  badgeClass?: string;
  handleTitle?: string;
  lang?: LangSource;
  withHandle?: boolean;
  focusable?: boolean;
}

type ChildCard = HTMLElement & {
  setConfig(config: Record<string, unknown>): void;
  hass: HomeAssistant | null;
  refreshShared?(): void;
};

type StripRowElement = HTMLDivElement & {
  _syncScrollNav?: () => void;
};

interface AutomationRowModel {
  id: string;
  name: string;
  icon: string;
  on: boolean;
  off: boolean;
  script: boolean;
  subText: string;
}

type AccessoryItem =
  | { kind: "switch"; id: string; sw: SwitchEntry }
  | { kind: "plug"; id: string; plug: PlugEntry };

function watchRoomEntities(
  host: RoomWatchHost,
  hass: HomeAssistant | null | undefined,
  getIds: () => string[],
  ready: boolean,
): void {
  const areas = hass?.areas ?? null;
  if (!hass || !ready) {
    host._roomsAreasRef = areas;
    return;
  }
  const areasChanged = areas !== host._roomsAreasRef;
  host._roomsAreasRef = areas;
  const ids = (host._roomsWatchIds = host._roomsWatchIds || getIds());
  host._roomsStateTracker = host._roomsStateTracker || { _seen: null };
  if (areasChanged || statesChanged(host._roomsStateTracker, hass, ids)) checkRooms(hass);
}

function renderGripHandle(title?: string, lang: LangSource = "en"): TemplateResult {
  return html`<span
    class="handle"
    title=${title ?? t("ui_hold_drag_move", lang)}
    aria-hidden="true"
  ><svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="9" cy="6" r="1.7"/><circle cx="15" cy="6" r="1.7"/><circle cx="9" cy="12" r="1.7"/><circle cx="15" cy="12" r="1.7"/><circle cx="9" cy="18" r="1.7"/><circle cx="15" cy="18" r="1.7"/></svg></span>`;
}

function renderEditRow({
  id,
  icon,
  name,
  badgeClass = "badge",
  handleTitle,
  lang = "en",
  withHandle = true,
  focusable = true,
}: MakeEditRowOptions): TemplateResult {
  return html`<div
    class="tl edit"
    data-id=${String(id)}
    tabindex=${focusable ? "0" : nothing}
  >
    <span class=${badgeClass}><ha-icon class="room-ic" icon=${icon}></ha-icon></span>
    <span class="name">${name}</span>
    ${withHandle ? renderGripHandle(handleTitle ?? t("room_drag_to_reorder", lang), lang) : nothing}
  </div>`;
}

// ---- Room page -----------------------------------------------------------

// One room: its header, scenes, lights and accessories.
class ScenicZhaRoom extends ScenicZhaCard implements SceneStripHolder, SharedCard, RoomWatchHost {
  static override properties: PropertyDeclarations = {
    _zone: { state: true },
    _managing: { state: true },
    _sharedRev: { state: true },
    _autoRev: { state: true },
    _accSortGen: { state: true },
    _autoSortGen: { state: true },
  };

  static override styles: CSSResultGroup = [
    TACTILE_CSS,
    ICON_BADGE_CSS,
    RUN_BTN_CSS,
    HA_SW_CSS,
    FOCUS_CSS,
    STRIP_CSS,
    TILE_CSS,
    css`
      :host { display: block; --pad: var(--scenic-zha-pad, 16px); }
      .body { padding: 0 var(--pad) 32px; }
      [hidden] { display: none !important; }
      .head { display: flex; align-items: center; gap: 6px; margin: 20px 0 6px; min-height: 28px; }
      .head h2 { flex: 1; margin: 0; font-size: 12px; font-weight: 600; line-height: 18px; letter-spacing: 0.08em;
                 text-transform: uppercase; color: var(--secondary-text-color); }
      .slot { display: inline-flex; align-items: center; gap: 8px; }
      .snav-slot { display: contents; }
    `,
    HEAD_PEN_CSS,
    css`
      .scene-actions { display: flex; align-items: center; gap: 8px; margin-top: 2px; padding-left: 4px; }
      .sc-gal, .sc-add { border: 0; cursor: pointer; background: var(--tt-card); color: var(--primary-text-color);
                         box-shadow: var(--tt-rim), var(--tt-raise); -webkit-tap-highlight-color: transparent;
                         transition: translate 80ms, box-shadow 120ms, background-color 150ms; }
      .sc-gal:hover, .sc-add:hover { box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--primary-color) 45%, var(--divider-color)), var(--tt-raise); }
      .sc-gal:active, .sc-add:active { translate: 0 1px; box-shadow: var(--tt-rim), var(--tt-sink); }
      .sc-gal:focus { outline: none; }
      .sc-gal:focus-visible, .sc-add:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
      .sc-add:focus { outline: none; }
      .sc-gal { height: 36px; border-radius: 999px; padding: 0 14px 0 6px; display: inline-flex; align-items: center; gap: 8px;
                font: inherit; font-size: 13px; font-weight: 600; }
      .sc-gal .trio { display: inline-flex; align-items: center; }
      .sc-gal .disc { position: relative; width: 22px; height: 22px; border-radius: 50%; overflow: hidden; flex: none;
                      box-shadow: 0 0 0 1.5px var(--tt-card), 0 1px 3px rgba(0, 0, 0, 0.22); }
      .sc-gal .disc + .disc { margin-left: -6px; }
      .sc-add { position: relative; width: 36px; height: 36px; padding: 0; border-radius: 50%; display: grid; place-items: center;
                --mdc-icon-size: 20px; }
      .sc-add::before { content: ""; position: absolute; inset: -4px; border-radius: 50%; }
      /* A switch or remote: matches a scene card's centered medallion and 2-line label. */
      .sw { position: relative; box-sizing: border-box; height: 100%; border-radius: 16px; border: 0; cursor: pointer;
            padding: 12px 8px 10px; container-type: inline-size;
            display: flex; flex-direction: column; align-items: center; justify-content: flex-start; gap: 8px;
            text-align: center; background: var(--tt-card); box-shadow: var(--tt-rim), var(--tt-raise);
            color: var(--primary-text-color); font: inherit;
            user-select: none; -webkit-user-select: none; -webkit-tap-highlight-color: transparent;
            transition: translate 120ms, scale 120ms, box-shadow 160ms; }
      .sw:focus { outline: none; }
      .sw:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
      .sw:not([editing]):active { translate: 0 2px; scale: 0.985;
           box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.08), var(--tt-sink); }
      .sw .si { position: relative; width: 56px; height: 56px; border-radius: 50%; flex: none;
                display: grid; place-items: center; --mdc-icon-size: 26px;
                background: color-mix(in srgb, var(--primary-text-color) 7%, var(--tt-card));
                color: color-mix(in srgb, var(--primary-text-color) 82%, transparent);
                box-shadow: 0 3px 10px rgba(0, 0, 0, 0.16), inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 12%, transparent); }
      .sw .swn { width: 100%; font-size: 13px; font-weight: 500; line-height: 16px;
                 display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden;
                 overflow-wrap: break-word; color: var(--primary-text-color); }
      @container (max-width: 108px) {
        .sw .si { width: 50px; height: 50px; }
        .sw .swn { font-size: 12px; line-height: 15px; }
      }
      @media (prefers-reduced-motion: reduce) { .sw { transition: none !important; } }
      .sw[editing] { cursor: grab; gap: 6px; padding-top: 10px; box-shadow: var(--tt-rim), var(--tt-raise);
                     -webkit-touch-callout: none; }
      .sw[editing] .swn { display: block; white-space: nowrap; text-overflow: ellipsis; }
      .sw.dragging { cursor: grabbing; scale: 1.04; box-shadow: var(--tt-rim), 0 12px 28px -8px rgba(0, 0, 0, 0.45); }
      /* Full-width room automations rows; .handle is strictly scoped to .auto-list so .sw remote handles stay intact. */
      .auto-list { display: grid; grid-template-columns: 1fr; gap: 8px; }
      .auto-list .tl { display: flex; align-items: center; gap: 10px; min-height: 56px; padding: 8px 14px; }
      .auto-list .tl.on { background: color-mix(in srgb, var(--primary-color) 9%, var(--tt-card)); }
      .auto-list .tl.on .sub { color: color-mix(in srgb, var(--primary-color) 60%, var(--primary-text-color)); }
      .auto-list .tl:not(.on) .sub { opacity: 0.78; }
      .auto-list .tl.unavailable :is(.run-btn, .ha-sw) { pointer-events: none; }
      .auto-list .tl.edit { padding: 0 14px; }
    `,
    AUTO_EDIT_ROW_CSS,
  ];

  declare _zone: ZoneEntry | null;
  declare _managing: boolean;
  declare _sharedRev: number;
  declare _autoRev: number;
  declare _accSortGen: number;
  declare _autoSortGen: number;

  _roomsAreasRef: Record<string, HassArea | undefined> | null;
  _roomsWatchIds: string[] | null;
  _roomsStateTracker: { _seen: (HassState | undefined)[] | null } | null;
  _body: HTMLDivElement | null;
  _ro: ResizeObserver | null;
  _width: number;
  _token: object | null;
  _display: { name: string; icon: string };
  _strip: SceneStrip | null;
  _stripCards: ChildCard[];
  _scroll: Map<string, number>;
  _ownedSheets: Set<SheetLike>;
  private _headCfg: Record<string, unknown> | null;
  private _headCfgBack: boolean;
  private _lampCfgs: Map<string, Record<string, unknown>>;
  private _plugCfgs: Map<string, { sig: string; cfg: Record<string, unknown> }>;
  private _appliedCfg: WeakMap<HTMLElement, unknown>;
  private _freeScrollAttached: WeakSet<HTMLElement>;
  private _scrollNavMeta: WeakMap<HTMLSpanElement, { target: Element; lang: string; label: string }>;
  private _scenesNavSlot: HTMLSpanElement | null;
  private _lightsNavSlot: HTMLSpanElement | null;
  private _lightsRow: StripRowElement | null;
  private _accNavSlot: HTMLSpanElement | null;
  private _accRow: StripRowElement | null;
  private _accListEl: StripRowElement | null;
  private _accSorter: SortableHandle | null;
  private _accScrollRestore: number | null;
  private _pendingFocusAccId: string | null;
  private _autoListEl: HTMLDivElement | null;
  private _autoSorter: SortableHandle | null;
  private _pendingFocusAutoId: string | null;
  private _autoTracker: { _seen: (HassState | undefined)[] | null };
  private _autoPendingKey: string | null;
  private _autoLocaleKey: string | null;
  private _autoSig: string | null;

  constructor() {
    super();
    this._zone = null;
    this._managing = false;
    this._sharedRev = 0;
    this._autoRev = 0;
    this._accSortGen = 0;
    this._autoSortGen = 0;
    this._roomsAreasRef = null;
    this._roomsWatchIds = null;
    this._roomsStateTracker = null;
    this._body = null;
    this._ro = null;
    this._width = 0;
    this._token = null;
    this._display = { name: "", icon: "mdi:lightbulb-group" };
    this._strip = null;
    this._stripCards = [];
    this._scroll = new Map();
    this._ownedSheets = new Set();
    this._headCfg = null;
    this._headCfgBack = false;
    this._lampCfgs = new Map();
    this._plugCfgs = new Map();
    this._appliedCfg = new WeakMap();
    this._freeScrollAttached = new WeakSet();
    this._scrollNavMeta = new WeakMap();
    this._scenesNavSlot = null;
    this._lightsNavSlot = null;
    this._lightsRow = null;
    this._accNavSlot = null;
    this._accRow = null;
    this._accListEl = null;
    this._accSorter = null;
    this._accScrollRestore = null;
    this._pendingFocusAccId = null;
    this._autoListEl = null;
    this._autoSorter = null;
    this._pendingFocusAutoId = null;
    this._autoTracker = { _seen: null };
    this._autoPendingKey = null;
    this._autoLocaleKey = null;
    this._autoSig = null;
  }

  private get _roomConfig(): RoomCardConfig | null {
    return this._config as RoomCardConfig | null;
  }

  protected override _validate(config: Record<string, unknown>): void {
    const cfg = config as Partial<RoomCardConfig> | null | undefined;
    if (cfg?.zone_id == null || cfg.zone_id === "") throw new Error("zone_id is required");
  }

  override setConfig(config: Record<string, unknown>): void {
    super.setConfig(config);
    if (this._body) {
      this._resetState();
      if (this._hass) this._start();
    }
  }

  override getCardSize(): number {
    return 8;
  }

  private _forwardHass(hass: HomeAssistant | null): void {
    for (const card of this._stripCards) card.hass = hass;
    for (const el of this.renderRoot?.querySelectorAll<ChildCard>("scenic-zha-light-bar, scenic-zha-light-tile") ?? []) {
      el.hass = hass;
    }
  }

  protected override _onHass(hass: HomeAssistant | null, prev: HomeAssistant | null): void {
    if (hass) setRoomsHass(hass);
    if (!prev && hass && this._config && this._body) this._start();
    this._forwardHass(hass);
    if (hass) {
      for (const picker of openPickers) picker.setHass(hass);
      for (const routine of openRoutineSheets) routine.hass = hass;
    }
    const localeChanged = Boolean(
      prev &&
        hass &&
        (hass.language !== prev.language ||
          hass.locale?.language !== prev.locale?.language ||
          hass.locale?.time_format !== prev.locale?.time_format),
    );
    this._checkAutomationsChanged(hass, localeChanged);
    this._maybeCheckRooms(hass);
    if (localeChanged && this._zone) {
      this._sharedRev += 1;
    }
  }

  _maybeCheckRooms(hass: HomeAssistant | null): void {
    watchRoomEntities(
      this,
      hass,
      () => {
        const z = this._zone;
        if (!z) return [];
        return [
          ...new Set(
            [
              z.light_entity_id,
              ...(z.lamps ?? []).map((l) => l.entity_id),
              ...(z.plugs ?? []).map((p) => p.entity_id),
            ].filter(Boolean),
          ),
        ];
      },
      Boolean(this._zone),
    );
  }

  _resetRoomWatch(): void {
    this._roomsWatchIds = null;
    this._roomsStateTracker = { _seen: null };
    this._roomsAreasRef = this._hass?.areas ?? null;
  }

  _trackSheet(sheet: SheetLike | null | undefined): SheetLike | null {
    if (!sheet) return null;
    if (!this.isConnected) {
      sheet.close?.();
      return null;
    }
    if (!this._ownedSheets) this._ownedSheets = new Set();
    this._ownedSheets.add(sheet);
    sheet.addEventListener?.("close", () => this._ownedSheets?.delete(sheet), { once: true });
    return sheet;
  }

  _manageEsc = (ev: KeyboardEvent): void => {
    if (ev.key === "Escape" && this._managing && !openSheets.size) {
      this._managing = false;
    }
  };

  override connectedCallback(): void {
    super.connectedCallback();
    if (this._body) this._ro?.observe(this._body);
    window.addEventListener("keydown", this._manageEsc);
    if (this._hass && this._config) watchShared(this._hass, this);
  }

  _destroyBuilt(): void {
    this._strip?.destroy();
    this._accSorter?.destroy();
    this._accSorter = null;
    this._accListEl = null;
    this._autoSorter?.destroy();
    this._autoSorter = null;
    this._autoListEl = null;
  }

  private _resetState(): void {
    this._destroyBuilt();
    this._strip = null;
    this._stripCards = [];
    this._zone = null;
    this._managing = false;
    this._headCfg = null;
    this._headCfgBack = false;
    this._lampCfgs.clear();
    this._plugCfgs.clear();
    this._appliedCfg = new WeakMap();
    this._autoTracker = { _seen: null };
    this._autoPendingKey = null;
    this._autoLocaleKey = null;
    this._autoSig = null;
    this._pendingFocusAccId = null;
    this._pendingFocusAutoId = null;
    this._accScrollRestore = null;
    this._ownedSheets = new Set();
    this._resetRoomWatch();
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    window.removeEventListener("keydown", this._manageEsc);
    unwatchShared(this);
    this._ro?.disconnect();
    this._destroyBuilt();
    const sheets = [...(this._ownedSheets || [])];
    this._ownedSheets?.clear();
    for (const sheet of sheets) sheet.close?.();
  }

  protected override firstUpdated(_changed: PropertyValues): void {
    this._body = this.renderRoot.querySelector<HTMLDivElement>(".body");
    if (!this._body) return;
    this._body.addEventListener("scenic-zha-open-light", (ev: Event) => {
      ev.stopPropagation();
      const detail = (ev as CustomEvent<{ entity_id?: string }>).detail;
      const lamps = Array.isArray(this._zone?.lamps) ? this._zone.lamps : [];
      const lamp = lamps.find((l) => l.entity_id === detail?.entity_id);
      if (lamp && this._hass) {
        this._trackSheet(openLightPicker(this._hass, this._zone, lamp, { host: this })?.sheet ?? null);
      }
    });
    this._ro?.disconnect();
    this._ro = new ResizeObserver(() => {
      if (!this._body) return;
      const pad = parseFloat(getComputedStyle(this._body).paddingLeft) || 0;
      this._width = this._body.clientWidth - pad;
      this._size();
    });
    if (this.isConnected) this._ro.observe(this._body);
    if (this._hass && this._config) this._start();
  }

  private _applyZone(zone: ZoneEntry, allZones: readonly ZoneEntry[]): void {
    this._strip?.destroy();
    this._stripCards = [];
    this._zone = zone;
    this._resetRoomWatch();
    this._display = zoneDisplay(zone, areaCounts(allZones));
    const back = Boolean(this._roomConfig?.back);
    this._headCfgBack = back;
    this._headCfg = {
      ...zoneHead(zone, this._display, allZones),
      ...(back ? { back: true } : {}),
    };
    this._lampCfgs.clear();
    for (const l of Array.isArray(zone.lamps) ? zone.lamps : []) {
      this._lampCfgs.set(l.entity_id, {
        type: "custom:scenic-zha-light-tile",
        entity: l.entity_id,
        ...(l.name ? { name: l.name } : {}),
        has_signify: Boolean(l.signify),
        member_meta: { [l.entity_id]: { signify: Boolean(l.signify), dimmable: l.kind !== "on_off" } },
      });
    }
    this._plugCfgs.clear();
    this._appliedCfg = new WeakMap();
    const lamps = Array.isArray(zone.lamps) ? zone.lamps : [];
    const zid = String(zone.zone_id);
    const strip = new SceneStrip(this, {
      zoneId: zid,
      roomName: this._display.name,
      selectEntityId: zone.select_entity_id,
      roomLight: zone.light_entity_id,
      memberEntities: lamps.map((l) => l.entity_id).filter(Boolean),
      dynamicSwitch: zone.dynamic_switch_entity_id || null,
      admin: Boolean(this._hass?.user?.is_admin),
    });
    strip.restoreScroll(this._scroll, `R:${zid}`);
    this._strip = strip;
    this._autoTracker = { _seen: null };
    this._autoPendingKey = null;
    this._autoLocaleKey = null;
    this._autoSig = null;
    this._sharedRev += 1;
  }

  _start(): void {
    if (!this._hass) return;
    if (this.isConnected !== false) watchShared(this._hass, this);
    void this._load();
  }

  async _load(): Promise<void> {
    if (!this._hass || !this._roomConfig) return;
    const token = (this._token = {});
    const setup = lastSetup || (await loadSetup(this._hass).catch(() => null));
    const zone = token === this._token && setup ? findZone(setup, this._roomConfig) : null;
    if (!zone || !setup) return;
    this._applyZone(zone, setup.zones);
  }

  _card(config: SceneTileConfig): SceneTileElement;
  _card(config: LightBarConfig | Record<string, unknown>): ChildCard;
  _card(config: SceneTileConfig | LightBarConfig | Record<string, unknown>): ChildCard | SceneTileElement {
    const tag = String(config.type ?? "").replace(/^custom:/, "");
    const card = document.createElement(tag) as ChildCard;
    card.setConfig(config as unknown as Record<string, unknown>);
    if (this._hass) card.hass = this._hass;
    this._stripCards.push(card);
    return card;
  }

  _forget(card: HTMLElement): void {
    this._stripCards = this._stripCards.filter((c) => c !== card);
  }

  _size(): void {
    if (!(this._width > 0)) return;
    const { cw, rh } = stripSizes(this._width);
    this._strip?.size(this._width);
    for (const row of [this._lightsRow, this._accRow]) {
      if (!row) continue;
      row.style.setProperty("--cw", `${cw}px`);
      row.style.setProperty("--rh", `${rh}px`);
      row._syncScrollNav?.();
    }
  }

  _sharedChanged(): void {
    const zone = this._zone;
    if (!zone) return;
    const fresh = this._roomConfig ? findZone(lastSetup, this._roomConfig) : null;
    if (fresh && fresh !== zone && lastSetup) {
      this._applyZone(fresh, lastSetup.zones);
      return;
    }
    this._checkAutomationsChanged(this._hass, true);
    if (!this._accSorter?.isDragging()) {
      this._sharedRev += 1;
    } else if (this._strip) {
      const zid = String(zone.zone_id);
      const zoneScenes = shared.data?.zone_scenes?.[zid] ?? zone.scenes;
      this._strip.sync(zoneScenes, shared.data?.layouts?.[zid]);
    }
    for (const child of this._stripCards) child.refreshShared?.();
    for (const el of this.renderRoot?.querySelectorAll<ChildCard>("scenic-zha-light-bar, scenic-zha-light-tile") ?? []) {
      el.refreshShared?.();
    }
  }

  private _computeAccessories(zone: ZoneEntry): AccessoryItem[] {
    const zid = String(zone.zone_id);
    const switches = (shared.data?.switches ?? []).filter((sw) => (sw.zone_ids ?? []).map(String).includes(zid));
    const plugs = mergeZonePlugs(zone.plugs, shared.data?.labelled_plugs?.[zid]);
    return applyEntityOrder(
      [
        ...switches.map((sw): AccessoryItem => ({ kind: "switch", id: sw.entity_id, sw })),
        ...plugs.map((plug): AccessoryItem => ({ kind: "plug", id: plug.entity_id, plug })),
      ],
      shared.data?.zone_accessory_orders?.[zid],
      (item) => item.id,
    );
  }

  private _getPlugCfg(plug: PlugEntry): Record<string, unknown> {
    const sig = JSON.stringify([plug.entity_id, plug.name || ""]);
    const cached = this._plugCfgs.get(plug.entity_id);
    if (cached && cached.sig === sig) return cached.cfg;
    const cfg: Record<string, unknown> = {
      type: "custom:scenic-zha-light-tile",
      entity: plug.entity_id,
      ...(plug.name ? { name: plug.name } : {}),
      plug: true,
    };
    this._plugCfgs.set(plug.entity_id, { sig, cfg });
    return cfg;
  }

  private _computeAutomations(zone: ZoneEntry): { list: AutomationRowModel[]; sig: string } {
    const zid = String(zone.zone_id);
    const states = this._hass?.states ?? {};
    const items = roomAutomationsFor(zid);
    const managing = Boolean(this._managing && this._hass?.user?.is_admin);
    const list: AutomationRowModel[] = items.map((item) => {
      const id = item.entity_id;
      const st = states[id];
      const off = !st || st.state === "unavailable";
      const on = routineOn(id, st);
      const script = entityDomain(id) === "script";
      const running = !off && !script && on && Number(st?.attributes?.current) > 0;
      const summaryText = formatRoutineSummary(item, { hass: this._hass, zoneId: zid, lang: this._hass });
      const subText = off
        ? t("state_unavailable", this._hass)
        : script
          ? t(on ? "routine_running" : "routine_script", this._hass)
          : summaryText
            ? (running ? t("routine_running_summary", this._hass, { summary: summaryText }) : summaryText)
            : t(running ? "routine_running" : (on ? "state_on" : "state_off"), this._hass);
      return {
        id,
        name: st?.attributes?.friendly_name || id,
        icon: automationIcon(id, st, item.summary),
        on,
        off,
        script,
        subText,
      };
    });
    const sig = JSON.stringify(
      managing ? [true, list.map(({ id, name, icon }) => [id, name, icon])] : [false, list],
    );
    return { list, sig };
  }

  private _checkAutomationsChanged(hass: HomeAssistant | null, force = false): void {
    const zone = this._zone;
    if (!zone || this._autoSorter?.isDragging()) return;
    const zid = String(zone.zone_id);
    const items = roomAutomationsFor(zid);
    const ids = items.map((a) => a.entity_id);
    const watchIds = [...new Set([...ids, ...items.flatMap((a) => summaryHelperIds(a.summary))])];
    const pendingKey = ids.map((id) => `${id}:${routinePending.get(id)?.value ?? ""}`).join(",");
    const localeKey = `${hass?.language || ""}|${hass?.locale?.language || ""}|${hass?.locale?.time_format || ""}`;
    const changed = !hass || statesChanged(this._autoTracker, hass, watchIds);
    if (!force && this._autoPendingKey === pendingKey && this._autoLocaleKey === localeKey && !changed) return;
    this._autoPendingKey = pendingKey;
    this._autoLocaleKey = localeKey;
    const { sig } = this._computeAutomations(zone);
    if (sig !== this._autoSig) {
      this._autoSig = sig;
      this._autoRev += 1;
    }
  }

  protected override willUpdate(changed: PropertyValues): void {
    if (changed.has("_accSortGen") && this._accRow) {
      this._accScrollRestore = this._accRow.scrollLeft;
    }
    const zone = this._zone;
    if (!zone) return;
    const back = Boolean(this._roomConfig?.back);
    if (this._headCfg && this._headCfgBack !== back) {
      this._headCfgBack = back;
      const next: Record<string, unknown> = { ...this._headCfg };
      if (back) next.back = true;
      else delete next.back;
      this._headCfg = next;
    }
    const strip = this._strip;
    if (strip) {
      const admin = Boolean(this._hass?.user?.is_admin);
      strip.admin = admin;
      if (!admin && this._managing) this._managing = false;
      if (strip.editing !== this._managing) strip.setEditing(this._managing);
      const zid = String(zone.zone_id);
      const zoneScenes = shared.data?.zone_scenes?.[zid] ?? zone.scenes;
      strip.sync(zoneScenes, shared.data?.layouts?.[zid]);
    }
    this._autoSig = this._computeAutomations(zone).sig;
  }

  protected override updated(_changed: PropertyValues): void {
    this._accSorter?.sync();
    this._autoSorter?.sync();
    if (this._accScrollRestore !== null && this._accRow) {
      this._accRow.scrollLeft = this._accScrollRestore;
      this._accScrollRestore = null;
    }
    if (this._pendingFocusAccId && this._accRow) {
      const id = this._pendingFocusAccId;
      this._pendingFocusAccId = null;
      const match = [...this._accRow.children].find((node): node is HTMLElement => (node as HTMLElement).dataset?.id === id);
      match?.focus();
    }
    if (this._pendingFocusAutoId && this._autoListEl) {
      const id = this._pendingFocusAutoId;
      this._pendingFocusAutoId = null;
      const match = [...this._autoListEl.children].find((node): node is HTMLElement => (node as HTMLElement).dataset?.id === id);
      match?.focus();
    }
    if (this._zone) {
      this._syncScrollNav(this._scenesNavSlot, this._strip?.grid ?? null, t("room_scenes", this._hass));
      this._syncScrollNav(this._lightsNavSlot, this._lightsRow, t("room_lights", this._hass));
      this._syncScrollNav(this._accNavSlot, this._accRow, t("room_accessories", this._hass));
      this._size();
    }
  }

  private _syncScrollNav(slot: HTMLSpanElement | null, target: StripRowElement | null, label: string): void {
    if (!slot || !target) return;
    const langKey = `${this._hass?.language || ""}|${this._hass?.locale?.language || ""}`;
    const prev = this._scrollNavMeta.get(slot);
    if (prev && prev.target === target && prev.lang === langKey && prev.label === label) {
      target._syncScrollNav?.();
      return;
    }
    slot.replaceChildren();
    attachScrollButtons(target, slot, label, this._hass);
    this._scrollNavMeta.set(slot, { target, lang: langKey, label });
  }

  private _applyCardConfig(el: Element | undefined, cfg: Record<string, unknown> | null): void {
    if (!el || !cfg) return;
    const card = el as ChildCard;
    if (this._appliedCfg.get(card) !== cfg) {
      this._appliedCfg.set(card, cfg);
      card.setConfig(cfg);
      if (this._hass) card.hass = this._hass;
    }
  }

  private _bindHeadBar = (el: Element | undefined): void => {
    this._applyCardConfig(el, this._headCfg);
  };

  private _bindScenesNavSlot = (el: Element | undefined): void => {
    this._scenesNavSlot = (el as HTMLSpanElement | undefined) ?? null;
  };

  private _bindLightsNavSlot = (el: Element | undefined): void => {
    this._lightsNavSlot = (el as HTMLSpanElement | undefined) ?? null;
  };

  private _bindLightsRow = (el: Element | undefined): void => {
    const row = (el as StripRowElement | undefined) ?? null;
    this._lightsRow = row;
    if (row && !this._freeScrollAttached.has(row)) {
      this._freeScrollAttached.add(row);
      freeScroll(row, { skip: () => Boolean(this._managing) });
    }
  };

  private _bindAccNavSlot = (el: Element | undefined): void => {
    this._accNavSlot = (el as HTMLSpanElement | undefined) ?? null;
  };

  private _bindAccList = (el: Element | undefined): void => {
    const row = (el as StripRowElement | undefined) ?? null;
    this._accRow = row;
    if (row && !this._freeScrollAttached.has(row)) {
      this._freeScrollAttached.add(row);
      freeScroll(row, { skip: () => Boolean(this._managing) });
    }
    if (row === this._accListEl) return;
    this._accSorter?.destroy();
    this._accSorter = null;
    this._accListEl = row;
    if (!row) return;
    this._accSorter = sortable(
      row,
      () => [...row.children] as HTMLElement[],
      () => Boolean(this._managing),
      (order: string[]) => {
        const active = this.shadowRoot?.activeElement;
        const focusedId =
          this._managing && active && row.contains(active)
            ? active.closest?.<HTMLElement>("[data-id]")?.dataset.id ?? null
            : null;
        if (focusedId) this._pendingFocusAccId = focusedId;
        const zid = this._zone ? String(this._zone.zone_id) : null;
        if (this._hass && zid) {
          changeShared(this._hass, { type: "set_zone_accessory_order", zone_id: zid, order }, (data) => {
            data.zone_accessory_orders = { ...(data.zone_accessory_orders || {}), [zid]: order };
          });
        }
        this._accSortGen += 1;
      },
      {
        autoScroll: true,
        onDrop: () => {
          this._accSortGen += 1;
        },
      },
    );
    this._accSorter.sync();
  };

  private _bindAutoList = (el: Element | undefined): void => {
    const list = (el as HTMLDivElement | undefined) ?? null;
    if (list === this._autoListEl) return;
    this._autoSorter?.destroy();
    this._autoSorter = null;
    this._autoListEl = list;
    if (!list) return;
    this._autoSorter = sortable(
      list,
      () => [...list.children] as HTMLElement[],
      () => Boolean(this._managing),
      (order: string[]) => {
        const active = this.shadowRoot?.activeElement;
        const focusedId =
          this._managing && active && list.contains(active)
            ? active.closest?.<HTMLElement>("[data-id]")?.dataset.id ?? null
            : null;
        if (focusedId) this._pendingFocusAutoId = focusedId;
        if (this._hass) {
          changeShared(this._hass, { type: "set_automation_order", order }, (data) => {
            const baseline = (data.room_automations ?? []).map((a) => a.entity_id);
            data.automation_order = mergeAutomationOrder(data.automation_order ?? [], order, baseline);
          });
        }
        this._autoSortGen += 1;
      },
      {
        handle: ".handle",
        onDrop: () => {
          this._autoSortGen += 1;
        },
      },
    );
    this._autoSorter.sync();
  };

  private _onPenClick = (): void => {
    this._managing = !this._managing;
  };

  private _openGallery = (): void => {
    if (!this._hass || !this._zone) return;
    const zid = String(this._zone.zone_id);
    this._trackSheet(
      addSceneSheet(
        this._hass,
        { zone_id: zid, name: this._display.name },
        {
          view: "gallery",
          rootView: "gallery",
          onSheet: (sheet) => {
            this._trackSheet(sheet);
          },
          isAlive: () => Boolean(this.isConnected),
        },
      ),
    );
  };

  private _openAddScene = (): void => {
    if (!this._hass || !this._zone) return;
    const zid = String(this._zone.zone_id);
    this._trackSheet(
      addSceneSheet(
        this._hass,
        { zone_id: zid, name: this._display.name },
        {
          view: "hub",
          rootView: "hub",
          onSheet: (sheet) => {
            this._trackSheet(sheet);
          },
          isAlive: () => Boolean(this.isConnected),
        },
      ),
    );
  };

  private _renderAutomationRow(r: AutomationRowModel, managing: boolean, isHaSwitch: boolean): TemplateResult {
    if (managing) {
      return renderEditRow({
        id: r.id,
        icon: r.icon,
        name: r.name,
        badgeClass: "badge auto-ic",
        lang: this._hass,
      });
    }
    const openLabel = t("routine_open_name", this._hass, { name: r.name });
    return html`<div
      class=${`tl${r.on ? " on" : ""}${r.off ? " unavailable" : ""}`}
      data-id=${r.id}
      @click=${(ev: MouseEvent) => {
        if ((ev.target as Element | null)?.closest(".ha-sw, .run-btn")) return;
        ev.stopPropagation();
        this._openRoutine(r.id);
      }}
    >
      <button
        type="button"
        class="open"
        aria-label=${openLabel}
        @click=${(ev: Event) => {
          ev.stopPropagation();
          this._openRoutine(r.id);
        }}
      >
        <span class="badge auto-ic"><ha-icon class="room-ic" icon=${r.icon}></ha-icon></span>
        <span class="meta">
          <span class="name">${r.name}</span>
          <span class="sub">${r.subText}</span>
        </span>
      </button>
      ${r.script
        ? html`<button
            type="button"
            class="run-btn"
            title=${t("routine_run_name", this._hass, { name: r.name })}
            aria-label=${t("routine_run_name", this._hass, { name: r.name })}
            ?disabled=${r.off}
            @click=${(ev: Event) => {
              ev.stopPropagation();
              if (!r.off) runRoutine(this._hass, r.id);
            }}
          >
            <ha-icon icon="mdi:play"></ha-icon>
          </button>`
        : isHaSwitch
          ? html`<ha-switch
              class="ha-sw"
              aria-label=${t("routine_toggle_name", this._hass, { name: r.name })}
              .checked=${live(r.on)}
              .disabled=${r.off}
              ?disabled=${r.off}
              @click=${(ev: Event) => ev.stopPropagation()}
              @change=${(ev: Event) => {
                const sw = ev.currentTarget as HaSwitchElement;
                if (sw.disabled || !toggleRoutine(this._hass, r.id, sw.checked)) {
                  sw.checked = routineOn(r.id, this._hass?.states?.[r.id]);
                }
              }}
            ></ha-switch>`
          : html`<input
              type="checkbox"
              class="ha-sw"
              aria-label=${t("routine_toggle_name", this._hass, { name: r.name })}
              .checked=${live(r.on)}
              ?disabled=${r.off}
              @click=${(ev: Event) => ev.stopPropagation()}
              @change=${(ev: Event) => {
                const sw = ev.currentTarget as HTMLInputElement;
                if (sw.disabled || !toggleRoutine(this._hass, r.id, sw.checked)) {
                  sw.checked = routineOn(r.id, this._hass?.states?.[r.id]);
                }
              }}
            />`}
    </div>`;
  }

  protected override render(): TemplateResult {
    const zone = this._zone;
    const cfg = this._roomConfig;
    return html`<div class="body">${zone && cfg ? this._renderBody(zone, cfg) : nothing}</div>`;
  }

  private _renderBody(zone: ZoneEntry, cfg: RoomCardConfig): TemplateResult {
    const admin = Boolean(this._hass?.user?.is_admin);
    const managing = admin && this._managing;
    const strip = this._strip;
    const lamps = Array.isArray(zone.lamps) ? zone.lamps : [];
    const accessories = this._computeAccessories(zone);
    const { list: automations } = this._computeAutomations(zone);
    const isHaSwitch = Boolean(typeof customElements !== "undefined" && customElements.get("ha-switch"));
    const manageLabel = t(managing ? "room_manage_done" : "room_manage", this._hass);
    const addLabel = t("room_create_or_add_scene", this._hass);
    const scenesHidden = !strip || (!strip.count && !strip.admin);

    return html`
        <scenic-zha-light-bar ${ref(this._bindHeadBar)}></scenic-zha-light-bar>
        <section ?hidden=${scenesHidden}>
          <div class="head">
            <h2>${t("room_scenes", this._hass)}</h2>
            <span class="slot">
              <span class="snav-slot" ${ref(this._bindScenesNavSlot)}></span>
              ${admin
                ? html`<button
                    type="button"
                    class=${managing ? "pen done" : "pen"}
                    title=${manageLabel}
                    aria-label=${manageLabel}
                    @click=${this._onPenClick}
                  >
                    ${managing ? manageLabel : html`<ha-icon icon="mdi:pencil"></ha-icon>`}
                  </button>`
                : nothing}
            </span>
          </div>
          ${strip ? strip.grid : nothing}
          ${admin
            ? html`<div class="scene-actions" ?hidden=${Boolean(cfg.embedded) && !managing}>
                <button type="button" class="sc-gal" @click=${this._openGallery}>
                  <span class="trio">
                    ${TRIO_GRADIENTS.map((bg) => html`<span class="disc" style=${styleMap({ background: bg })}></span>`)}
                  </span>
                  <span>${t("room_scene_gallery", this._hass)}</span>
                </button>
                <button
                  type="button"
                  class="sc-add"
                  title=${addLabel}
                  aria-label=${addLabel}
                  @click=${this._openAddScene}
                >
                  <ha-icon icon="mdi:plus"></ha-icon>
                </button>
              </div>`
            : nothing}
        </section>
        ${lamps.length > 0
          ? html`<section>
              <div class="head">
                <h2>${t("room_lights", this._hass)}</h2>
                <span class="slot">
                  <span class="snav-slot" ${ref(this._bindLightsNavSlot)}></span>
                </span>
              </div>
              <div class="strip" ${ref(this._bindLightsRow)}>
                ${repeat(
                  lamps,
                  (l) => l.entity_id,
                  (l) => {
                    const lampCfg = this._lampCfgs.get(l.entity_id) ?? null;
                    return html`<scenic-zha-light-tile
                      ${ref((el) => this._applyCardConfig(el, lampCfg))}
                    ></scenic-zha-light-tile>`;
                  },
                )}
              </div>
            </section>`
          : nothing}
        <section ?hidden=${!accessories.length}>
          <div class="head">
            <h2>${t("room_accessories", this._hass)}</h2>
            <span class="slot">
              <span class="snav-slot" ${ref(this._bindAccNavSlot)}></span>
            </span>
          </div>
          <div class="strip" ?managing=${managing} ${ref(this._bindAccList)}>
            ${keyed(
              this._accSortGen,
              repeat(
                accessories,
                (item) => item.id,
                (item) => {
                  if (item.kind === "switch") {
                    const sw = item.sw;
                    return html`<button
                      type="button"
                      class="sw"
                      data-id=${sw.entity_id}
                      ?editing=${managing}
                      @click=${() => {
                        if (!this._managing) this._openSwitch(sw);
                      }}
                    >
                      <span class="si"><ha-icon icon=${sw.kind === "tap_dial" ? "mdi:knob" : "mdi:light-switch"}></ha-icon></span>
                      <span class="swn">${sw.name}</span>
                      ${managing ? renderGripHandle(undefined, this._hass) : nothing}
                    </button>`;
                  }
                  const plug = item.plug;
                  const plugCfg = this._getPlugCfg(plug);
                  return html`<scenic-zha-light-tile
                    data-id=${plug.entity_id}
                    ?editing=${managing}
                    tabindex=${managing ? "0" : "-1"}
                    ${ref((el) => this._applyCardConfig(el, plugCfg))}
                  >${managing ? renderGripHandle(undefined, this._hass) : nothing}</scenic-zha-light-tile>`;
                },
              ),
            )}
          </div>
        </section>
        <section ?hidden=${!automations.length}>
          <div class="head">
            <h2>${t("room_automations", this._hass)}</h2>
            <span class="slot"></span>
          </div>
          <div class="auto-list" ?managing=${managing} ${ref(this._bindAutoList)}>
            ${keyed(
              this._autoSortGen,
              repeat(
                automations,
                (r) => r.id,
                (r) => this._renderAutomationRow(r, managing, isHaSwitch),
              ),
            )}
          </div>
        </section>
    `;
  }

  // A read-only panel: the scenes, turn-off targets, and state sync settings for a switch.
  _openSwitch(sw: SwitchEntry): void {
    const formatSyncDelay = (delay: number): string => {
      const d = Number(delay);
      if (!(d > 0)) return t("room_switch_immediately", this._hass);
      return t("room_switch_seconds", this._hass, { n: Number.isInteger(d) ? d : Number(d.toFixed(1)) });
    };
    const headingStyle = "font-size: 14px; font-weight: 500; color: var(--secondary-text-color);";
    const listStyle = "list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 10px;";
    const swatchIconStyle = "width: 28px; height: 28px; border-radius: 8px; flex: none; display: flex; align-items: center; justify-content: center; background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08); outline: 1px solid var(--divider-color); outline-offset: -1px;";
    const subStyle = "font-size: 12px; color: var(--secondary-text-color);";
    const isSyncOnly = sw.kind === "bound_switch_sync";
    const detached = sw.kind === "detached_switch";
    const targetLights = detached && Array.isArray(sw.lights) && sw.lights.length ? sw.lights.join(", ") : "";
    const syncs = Array.isArray(sw.sync) ? sw.sync : [];
    const sections: HTMLElement[] = [];
    const makeLabel = (label: string, sub = ""): HTMLElement => (sub
      ? mk("div", { style: "display: flex; flex-direction: column; gap: 2px; min-width: 0;" },
        mk("span", { textContent: label }),
        mk("span", { textContent: sub, style: subStyle }))
      : mk("span", { textContent: label }));

    if (!isSyncOnly) {
      const heading = mk("div", {
        textContent: t(sw.kind === "tap_dial" ? "room_switch_buttons" : detached ? "room_switch_toggles" : "room_switch_steps_through", this._hass),
        style: headingStyle,
      });
      const listEl = mk("ol", { style: listStyle });
      const items = sw.scenes ?? [];
      if (detached && !items.length) {
        const swatch = mk("span", { style: swatchIconStyle });
        const ic = haIcon("mdi:lightbulb-outline");
        ic.style.cssText = "color: var(--secondary-text-color); --mdc-icon-size: 16px;";
        swatch.append(ic);
        listEl.append(mk(
          "li",
          { style: "display: flex; align-items: center; gap: 12px; font-size: 14px;" },
          swatch,
          makeLabel(t("room_switch_last_state", this._hass), targetLights),
        ));
      }
      items.forEach((item, i) => {
        const swatch = mk("span", {
          style: "width: 28px; height: 28px; border-radius: 8px; flex: none; overflow: hidden; outline: 1px solid var(--divider-color); outline-offset: -1px;",
        });
        let label = t("room_switch_empty", this._hass);
        if (item && "kind" in item && item.kind === "off") {
          swatch.style.cssText += " display: flex; align-items: center; justify-content: center; background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08);";
          const ic = haIcon("mdi:power");
          ic.style.cssText = "color: var(--secondary-text-color); --mdc-icon-size: 16px;";
          swatch.append(ic);
          label = item.name;
        } else {
          const full = item && item.zone_id ? shared.data?.zone_scenes?.[item.zone_id]?.find((s) => s.key === item.key) : undefined;
          const wash = full ? sceneLook(sceneColours(full), { raw: full.kind === "effect" })["--wash"] : "none";
          swatch.style.background = `${wash}, var(--card-background-color)`;
          const swImgUrl = full ? sceneImageUrl(full) : null;
          if (swImgUrl) {
            const img = mk("img", {
              alt: "", loading: "lazy", decoding: "async", src: swImgUrl,
              style: "width: 100%; height: 100%; object-fit: cover; display: block;",
            });
            img.addEventListener("error", () => img.remove());
            swatch.append(img);
          }
          if (item && "off" in item && item.off) label = t("room_switch_off_target", this._hass, { name: item.name, off: item.off });
          else label = item?.name || t("room_switch_empty", this._hass);
        }
        listEl.append(mk(
          "li",
          { style: "display: flex; align-items: center; gap: 12px; font-size: 14px;" },
          ...(detached ? [] : [mk("span", { textContent: String(i + 1), style: "width: 20px; color: var(--secondary-text-color);" })]),
          swatch,
          makeLabel(label, detached ? targetLights : ""),
        ));
      });
      sections.push(heading, listEl);
    }

    let sheet: SheetLike | null = null;
    if (syncs.length) {
      sections.push(mk("div", {
        textContent: t("room_switch_state_sync", this._hass),
        style: `${sections.length ? "margin-top: 16px; " : ""}${headingStyle}`,
      }));
      const syncList = mk("ol", { style: listStyle });
      for (const item of syncs) {
        const swatch = mk("span", { style: swatchIconStyle });
        const ic = haIcon("mdi:sync");
        ic.style.cssText = "color: var(--secondary-text-color); --mdc-icon-size: 16px;";
        swatch.append(ic);
        const delayNum = Number(item.delay);
        const delayText = delayNum > 0
          ? t("room_switch_polls_after", this._hass, { delay: formatSyncDelay(delayNum) })
          : t("room_switch_polls_immediately", this._hass);
        const sub = !isSyncOnly && item.name && item.name !== sw.name ? `${item.name} · ${delayText}` : delayText;
        const primary = Array.isArray(item.lights) && item.lights.length ? item.lights.join(", ") : t("room_switch_bound_lights", this._hass);
        const textCol = mk(
          "div",
          { style: "flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px;" },
          mk("span", { textContent: primary }),
          mk("span", { textContent: sub, style: subStyle }),
        );
        const rowChildren: HTMLElement[] = [swatch, textCol];
        const itemConfigId = item.config_id;
        if (this._hass?.user?.is_admin && !isSyncOnly && itemConfigId) {
          const editSyncLabel = t("room_switch_edit_sync", this._hass);
          const editBtn = mk(
            "button",
            {
              type: "button",
              title: editSyncLabel,
              ariaLabel: editSyncLabel,
              style: "background: none; border: 0; padding: 6px; cursor: pointer; color: var(--secondary-text-color); border-radius: 50%; flex: none; display: inline-flex; align-items: center; justify-content: center;",
              onclick: () => {
                sheet?.close();
                openHaEditor("automation", itemConfigId);
              },
            },
            haIcon("mdi:pencil-outline"),
          );
          editBtn.setAttribute("aria-label", editSyncLabel);
          rowChildren.push(editBtn);
        }
        syncList.append(mk("li", { style: "display: flex; align-items: center; gap: 12px; font-size: 14px;" }, ...rowChildren));
      }
      sections.push(syncList);
    }

    const body = mk("div", { style: "padding: 8px 24px" }, ...sections);
    const swConfigId = sw.config_id;
    const footer = sheetFooter([
      this._hass?.user?.is_admin && swConfigId ? penButton(t("routine_edit_ha", this._hass), () => {
        sheet?.close();
        openHaEditor("automation", swConfigId);
      }) : null,
      textButton(t("common_close", this._hass), () => sheet?.close()),
    ]);
    sheet = openSheet({ title: sw.name, body, footer });
    this._trackSheet(sheet);
  }

  _openRoutine(entityId: string): void {
    if (!this._zone) return;
    const routine = document.createElement("scenic-zha-routine") as HTMLElement & RoutineCardLike & {
      setConfig(config: Record<string, unknown>): void;
    };
    routine.setConfig({ type: "custom:scenic-zha-routine", entity_id: entityId, zone_id: String(this._zone.zone_id), sheet: true });
    if (this._hass) routine.hass = this._hass;
    const label = this._hass?.states?.[entityId]?.attributes?.friendly_name || entityId;
    const sheet = openSheet({ title: "", label, body: routine });
    this._trackSheet(sheet);
    routine.addEventListener("scenic-zha-close", () => sheet.close());
    openRoutineSheets.add(routine);
    sheet.addEventListener("close", () => openRoutineSheets.delete(routine));
  }
}

export { EDIT_ROW_CSS, ScenicZhaRoom, renderEditRow, renderGripHandle, watchRoomEntities };
