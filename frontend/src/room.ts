import { css, html, type CSSResultGroup, type PropertyValues, type TemplateResult } from "lit";
import { addSceneSheet, makeTrioDiscs } from "./add-scene.ts";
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
  makeRoutineControl,
  mergeAutomationOrder,
  roomAutomationsFor,
  routineOn,
  routinePending,
  summaryHelperIds,
  type HaSwitchElement,
} from "./routines.ts";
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
  keepFocus,
  makeEditPenButton,
  makeGripHandle,
  openHaEditor,
  sortable,
  statesChanged,
  syncEditPenButton,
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

interface AccessoriesState {
  section: HTMLElement;
  row: StripRowElement;
  key: string | null;
  cards: ChildCard[];
  sorter: SortableHandle;
}

interface AutomationsState {
  section: HTMLElement;
  list: HTMLDivElement;
  sig: string | null;
  sorter: SortableHandle;
  pendingKey: string | null;
  localeKey: string | null;
  tracker: { _seen: (HassState | undefined)[] | null };
}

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

function makeEditRow({
  id,
  icon,
  name,
  badgeClass = "badge",
  handleTitle,
  lang = "en",
  withHandle = true,
  focusable = true,
}: MakeEditRowOptions): HTMLDivElement {
  const ic = haIcon(icon);
  ic.classList.add("room-ic");
  const row = mk(
    "div",
    { className: "tl edit" },
    mk("span", { className: badgeClass }, ic),
    mk("span", { className: "name", textContent: name }),
  );
  row.dataset.id = String(id);
  if (focusable) row.tabIndex = 0;
  if (withHandle) row.append(makeGripHandle(handleTitle ?? t("room_drag_to_reorder", lang), lang));
  return row;
}

// ---- Room page -----------------------------------------------------------

// One room: its header, scenes, lights and accessories.
class ScenicZhaRoom extends ScenicZhaCard implements SceneStripHolder, SharedCard, RoomWatchHost {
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

  _roomsAreasRef: Record<string, HassArea | undefined> | null;
  _roomsWatchIds: string[] | null;
  _roomsStateTracker: { _seen: (HassState | undefined)[] | null } | null;
  _body: HTMLDivElement | null;
  _ro: ResizeObserver | null;
  _width: number;
  _token: object | null;
  _zone: ZoneEntry | null;
  _display: { name: string; icon: string };
  _children: ChildCard[];
  _strips: SceneStrip[];
  _rows: StripRowElement[];
  _scroll: Map<string, number>;
  _scenes: HTMLElement | null;
  _acc: AccessoriesState | null;
  _autos: AutomationsState | null;
  _penBtn: HTMLButtonElement | null;
  _sceneActions: HTMLDivElement | null;
  _managing: boolean;
  _ownedSheets: Set<SheetLike>;

  constructor() {
    super();
    this._roomsAreasRef = null;
    this._roomsWatchIds = null;
    this._roomsStateTracker = null;
    this._body = null;
    this._ro = null;
    this._width = 0;
    this._token = null;
    this._zone = null;
    this._display = { name: "", icon: "mdi:lightbulb-group" };
    this._children = [];
    this._strips = [];
    this._rows = [];
    this._scroll = new Map();
    this._scenes = null;
    this._acc = null;
    this._autos = null;
    this._penBtn = null;
    this._sceneActions = null;
    this._managing = false;
    this._ownedSheets = new Set();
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
      this._body.replaceChildren();
      if (this._hass) this._start();
    }
  }

  override getCardSize(): number {
    return 8;
  }

  protected override _onHass(hass: HomeAssistant | null, prev: HomeAssistant | null): void {
    if (hass) setRoomsHass(hass);
    if (!prev && hass && this._config && this._body) this._start();
    for (const child of this._children) child.hass = hass;
    if (hass) {
      for (const picker of openPickers) picker.setHass(hass);
      for (const routine of openRoutineSheets) routine.hass = hass;
    }
    this._syncAutomations();
    this._maybeCheckRooms(hass);
    if (prev && hass && (hass.language !== prev.language || hass.locale?.language !== prev.locale?.language) && this._zone && this._body) {
      this._show();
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
      this._setManaging(false);
      this._syncManageBtn();
    }
  };

  override connectedCallback(): void {
    super.connectedCallback();
    if (this._body) this._ro?.observe(this._body);
    window.addEventListener("keydown", this._manageEsc);
    if (this._hass && this._config) watchShared(this._hass, this);
  }

  _destroyBuilt(): void {
    for (const strip of this._strips || []) strip.destroy?.();
    this._acc?.sorter?.destroy?.();
    this._autos?.sorter?.destroy?.();
  }

  private _resetState(): void {
    this._destroyBuilt();
    this._children = [];
    this._strips = [];
    this._rows = [];
    this._zone = null;
    this._scenes = null;
    this._acc = null;
    this._autos = null;
    this._penBtn = null;
    this._sceneActions = null;
    this._managing = false;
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

  protected override shouldUpdate(): boolean {
    return !this.hasUpdated;
  }

  protected override render(): TemplateResult {
    return html`<div class="body"></div>`;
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
    this._zone = zone;
    this._resetRoomWatch();
    this._display = zoneDisplay(zone, areaCounts(setup.zones));
    this._show();
  }

  _card(config: SceneTileConfig): SceneTileElement;
  _card(config: LightBarConfig | Record<string, unknown>): ChildCard;
  _card(config: SceneTileConfig | LightBarConfig | Record<string, unknown>): ChildCard | SceneTileElement {
    const tag = String(config.type ?? "").replace(/^custom:/, "");
    const card = document.createElement(tag) as ChildCard;
    card.setConfig(config as unknown as Record<string, unknown>);
    if (this._hass) card.hass = this._hass;
    this._children.push(card);
    return card;
  }

  _forget(card: HTMLElement): void {
    this._children = this._children.filter((c) => c !== card);
  }

  _section(title: string, content: HTMLElement): HTMLElement {
    const slot = mk("span", { className: "slot" });
    const head = mk("div", { className: "head" }, mk("h2", { textContent: title }), slot);
    if (content.classList?.contains("strip")) attachScrollButtons(content, slot, title, this._hass);
    return mk("section", {}, head, content);
  }

  _size(): void {
    if (!(this._width > 0)) return;
    const { cw, rh } = stripSizes(this._width);
    for (const strip of this._strips) strip.size(this._width);
    for (const row of this._rows) {
      row.style.setProperty("--cw", `${cw}px`);
      row.style.setProperty("--rh", `${rh}px`);
      row._syncScrollNav?.();
    }
  }

  _syncManageBtn(): void {
    if (!this._penBtn) return;
    syncEditPenButton(this._penBtn, this._managing, {
      editLabel: t("room_manage", this._hass),
      doneLabel: t("room_manage_done", this._hass),
      lang: this._hass,
    });
  }

  _show(): void {
    const zone = this._zone;
    const cfg = this._roomConfig;
    if (!zone || !cfg || !this._body) return;
    const lamps = Array.isArray(zone.lamps) ? zone.lamps : [];
    const zid = String(zone.zone_id);
    this._destroyBuilt();
    this._children = [];
    this._strips = [];
    this._rows = [];
    this._acc = null;
    this._autos = null;
    this._penBtn = null;
    this._sceneActions = null;
    this._body.replaceChildren();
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
    this._strips.push(strip);
    this._scenes = this._section(t("room_scenes", this._hass), strip.grid);
    if (strip.admin) {
      if (this._managing) strip.setEditing(true);
      const slot = this._scenes.querySelector(".slot");
      const penBtn = makeEditPenButton(this._managing, {
        editLabel: t("room_manage", this._hass),
        doneLabel: t("room_manage_done", this._hass),
        lang: this._hass,
      });
      this._penBtn = penBtn;
      penBtn.addEventListener("click", () => {
        this._setManaging(!strip.editing);
        this._syncManageBtn();
      });
      slot?.append(penBtn);

      const trio = makeTrioDiscs("span");
      const onSheet = (sheet: SheetLike): void => {
        this._trackSheet(sheet);
      };
      const isAlive = (): boolean => Boolean(this.isConnected);
      const galBtn = mk("button", { type: "button", className: "sc-gal" }, trio, mk("span", { textContent: t("room_scene_gallery", this._hass) }));
      galBtn.addEventListener("click", () => {
        if (!this._hass) return;
        this._trackSheet(addSceneSheet(
          this._hass,
          { zone_id: zid, name: this._display.name },
          { view: "gallery", rootView: "gallery", onSheet, isAlive },
        ));
      });
      const addLabel = t("room_create_or_add_scene", this._hass);
      const addBtn = mk("button", { type: "button", className: "sc-add", title: addLabel }, haIcon("mdi:plus"));
      addBtn.setAttribute("aria-label", addLabel);
      addBtn.addEventListener("click", () => {
        if (!this._hass) return;
        this._trackSheet(addSceneSheet(
          this._hass,
          { zone_id: zid, name: this._display.name },
          { view: "hub", rootView: "hub", onSheet, isAlive },
        ));
      });
      const actions = mk("div", { className: "scene-actions" }, galBtn, addBtn);
      actions.hidden = Boolean(cfg.embedded) && !this._managing;
      this._sceneActions = actions;
      this._scenes.append(actions);
    } else {
      this._managing = false;
    }

    this._body.append(
      this._card({ ...zoneHead(zone, this._display, lastSetup?.zones), ...(cfg.back ? { back: true } : {}) }),
      this._scenes,
    );
    if (lamps.length > 0) {
      const row = this._row();
      for (const l of lamps) {
        row.append(this._card({
          type: "custom:scenic-zha-light-tile",
          entity: l.entity_id,
          ...(l.name ? { name: l.name } : {}),
          has_signify: Boolean(l.signify),
          member_meta: { [l.entity_id]: { signify: Boolean(l.signify), dimmable: l.kind !== "on_off" } },
        }));
      }
      this._body.append(this._section(t("room_lights", this._hass), row));
    }
    const row = this._row();
    const accSorter = sortable(
      row,
      () => [...row.children] as HTMLElement[],
      () => Boolean(this._managing),
      (order: string[]) => {
        if (!this._hass) return;
        changeShared(this._hass, { type: "set_zone_accessory_order", zone_id: zid, order }, (data) => {
          data.zone_accessory_orders = { ...(data.zone_accessory_orders || {}), [zid]: order };
        });
      },
      { autoScroll: true, onDrop: () => this._syncAccessories() },
    );
    this._acc = { section: this._section(t("room_accessories", this._hass), row), row, key: null, cards: [], sorter: accSorter };
    if (this._managing) {
      row.toggleAttribute("managing", true);
      accSorter.sync();
    }
    this._body.append(this._acc.section);
    const autoList = mk("div", { className: "auto-list" });
    const autoSorter = sortable(
      autoList,
      () => [...autoList.children] as HTMLElement[],
      () => Boolean(this._managing),
      (order: string[]) => {
        if (!this._hass) return;
        changeShared(this._hass, { type: "set_automation_order", order }, (data) => {
          const baseline = (data.room_automations ?? []).map((a) => a.entity_id);
          data.automation_order = mergeAutomationOrder(data.automation_order ?? [], order, baseline);
        });
      },
      { handle: ".handle", onDrop: () => this._syncAutomations(true) },
    );
    this._autos = {
      section: this._section(t("room_automations", this._hass), autoList),
      list: autoList,
      sig: null,
      sorter: autoSorter,
      pendingKey: null,
      localeKey: null,
      tracker: { _seen: null },
    };
    if (this._managing) {
      autoList.toggleAttribute("managing", true);
      autoSorter.sync();
    }
    this._body.append(this._autos.section);
    this._sharedChanged();
    this._size();
  }

  _setManaging(on: boolean): void {
    this._managing = Boolean(on);
    if (this._sceneActions) {
      this._sceneActions.hidden = Boolean(this._roomConfig?.embedded) && !this._managing;
    }
    this._strips[0]?.setEditing(this._managing);
    if (this._acc) {
      this._acc.row.toggleAttribute("managing", this._managing);
      this._acc.sorter.sync();
      this._syncAccessories();
    }
    if (this._autos) {
      this._autos.list.toggleAttribute("managing", this._managing);
      this._autos.sorter.sync();
      this._syncAutomations(true);
    }
  }

  // A one-row strip for lights and accessories.
  _row(): StripRowElement {
    const row = mk("div", { className: "strip" }) as StripRowElement;
    freeScroll(row, { skip: () => Boolean(this._managing) });
    this._rows.push(row);
    return row;
  }

  _sharedChanged(): void {
    const zone = this._zone;
    if (!zone || !this._body) return;
    const fresh = this._roomConfig ? findZone(lastSetup, this._roomConfig) : null;
    if (fresh && fresh !== zone && lastSetup) { // the setup was loaded afresh: lamps or names changed
      this._zone = fresh;
      this._resetRoomWatch();
      this._display = zoneDisplay(fresh, areaCounts(lastSetup.zones));
      this._show();
      return;
    }
    const zid = String(zone.zone_id);
    const zoneScenes = shared.data?.zone_scenes?.[zid] ?? zone.scenes;
    const [strip] = this._strips;
    strip?.sync(zoneScenes, shared.data?.layouts?.[zid]);
    // An admin keeps the section (and its Manage button) even with no scenes showing.
    if (this._scenes && strip) this._scenes.hidden = !strip.count && !strip.admin;
    if (this._acc) this._syncAccessories();
    if (this._autos) this._syncAutomations(true);
    for (const child of this._children) child.refreshShared?.();
  }

  _syncAccessories(): void {
    const zone = this._zone;
    const acc = this._acc;
    if (!zone || !acc || acc.sorter?.isDragging()) return;
    const zid = String(zone.zone_id);
    const managing = Boolean(this._managing);
    const switches = (shared.data?.switches ?? []).filter((sw) => (sw.zone_ids ?? []).map(String).includes(zid));
    const plugs = mergeZonePlugs(zone.plugs, shared.data?.labelled_plugs?.[zid]);
    const combined = applyEntityOrder(
      [
        ...switches.map((sw) => ({ kind: "switch" as const, id: sw.entity_id, sw })),
        ...plugs.map((plug) => ({ kind: "plug" as const, id: plug.entity_id, plug })),
      ],
      shared.data?.zone_accessory_orders?.[zid],
      (item) => item.id,
    );
    const key = JSON.stringify([managing, switches, plugs, combined.map((item) => item.id)]);
    if (key === acc.key) return;
    acc.key = key;
    for (const card of acc.cards) this._forget(card);
    acc.cards = [];
    const children: HTMLElement[] = combined.map((item) => {
      if (item.kind === "switch") {
        const sw = item.sw;
        const tile = mk(
          "button",
          { type: "button", className: "sw" },
          mk("span", { className: "si" }, haIcon(sw.kind === "tap_dial" ? "mdi:knob" : "mdi:light-switch")),
          mk("span", { className: "swn", textContent: sw.name }),
        );
        tile.dataset.id = sw.entity_id;
        tile.toggleAttribute("editing", managing);
        if (managing) tile.append(makeGripHandle(undefined, this._hass));
        tile.addEventListener("click", () => { if (!tile.hasAttribute("editing")) this._openSwitch(sw); });
        return tile;
      }
      const plug = item.plug;
      const card = this._card({
        type: "custom:scenic-zha-light-tile",
        entity: plug.entity_id,
        ...(plug.name ? { name: plug.name } : {}),
        plug: true,
      });
      card.dataset.id = plug.entity_id;
      card.toggleAttribute("editing", managing);
      card.tabIndex = managing ? 0 : -1;
      card.replaceChildren(...(managing ? [makeGripHandle(undefined, this._hass)] : []));
      acc.cards.push(card);
      return card;
    });
    keepFocus(this, managing, acc.row, () => {
      acc.row.replaceChildren(...children);
      return acc.row;
    });
    acc.section.hidden = !acc.row.children.length;
    acc.row._syncScrollNav?.();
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

  _syncAutomations(force = false): void {
    const box = this._autos;
    const zone = this._zone;
    if (!box || !zone || box.sorter?.isDragging()) return;
    const zid = String(zone.zone_id);
    const states = this._hass?.states ?? {};
    const items = roomAutomationsFor(zid);
    const ids = items.map((a) => a.entity_id);
    const watchIds = [...new Set([...ids, ...items.flatMap((a) => summaryHelperIds(a.summary))])];
    const pendingKey = ids.map((id) => `${id}:${routinePending.get(id)?.value ?? ""}`).join(",");
    const localeKey = `${this._hass?.language || ""}|${this._hass?.locale?.language || ""}|${this._hass?.locale?.time_format || ""}`;
    const changed = !this._hass || statesChanged(box.tracker, this._hass, watchIds);
    if (!force && box.pendingKey === pendingKey && box.localeKey === localeKey && !changed) return;
    box.pendingKey = pendingKey;
    box.localeKey = localeKey;
    const managing = Boolean(this._managing);
    const list = items.map((item) => {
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
    if (sig === box.sig) return;
    box.sig = sig;
    box.section.hidden = !list.length;
    const children: HTMLElement[] = managing
      ? list.map((r) => makeEditRow({ id: r.id, icon: r.icon, name: r.name, badgeClass: "badge auto-ic", lang: this._hass }))
      : list.map((r) => {
        const ic = haIcon(r.icon);
        ic.classList.add("room-ic");
        const badge = mk("span", { className: "badge auto-ic" }, ic);
        const meta = mk(
          "span",
          { className: "meta" },
          mk("span", { className: "name", textContent: r.name }),
          mk("span", { className: "sub", textContent: r.subText }),
        );
        const openBtn = mk("button", { type: "button", className: "open" }, badge, meta);
        openBtn.setAttribute("aria-label", t("routine_open_name", this._hass, { name: r.name }));
        openBtn.addEventListener("click", (ev: Event) => { ev.stopPropagation(); this._openRoutine(r.id); });
        const ctrl = makeRoutineControl({
          id: r.id,
          isScript: r.script,
          getHass: () => this._hass,
          ...(r.script ? { title: t("routine_run_name", this._hass, { name: r.name }) } : {}),
          lang: this._hass,
        });
        ctrl.setAttribute("aria-label", t(r.script ? "routine_run_name" : "routine_toggle_name", this._hass, { name: r.name }));
        if (!r.script) (ctrl as HaSwitchElement).checked = r.on;
        ctrl.disabled = r.off;
        const tile = mk("div", { className: `tl${r.on ? " on" : ""}${r.off ? " unavailable" : ""}` }, openBtn, ctrl);
        tile.dataset.id = r.id;
        tile.addEventListener("click", (ev: MouseEvent) => {
          if ((ev.target as Element | null)?.closest(".ha-sw, .run-btn")) return;
          ev.stopPropagation();
          this._openRoutine(r.id);
        });
        return tile;
      });
    keepFocus(this, managing, box.list, () => {
      box.list.replaceChildren(...children);
      return box.list;
    });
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

export { EDIT_ROW_CSS, ScenicZhaRoom, makeEditRow, watchRoomEntities };
