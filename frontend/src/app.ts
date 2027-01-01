import { LitElement, css, html, nothing, type CSSResultGroup, type PropertyDeclarations, type PropertyValues, type TemplateResult } from "lit";
import { ScenicZhaCard } from "./base-card.ts";
import { CARD_RETRY_S, mk } from "./constants.ts";
import { t } from "./i18n.ts";
import { makeEditRow, watchRoomEntities, type RoomWatchHost } from "./room.ts";
import { closeAllSheets } from "./sheet.ts";
import { openPickers, openRoutineSheets, openSheets, shared } from "./state.ts";
import {
  areaCounts,
  changeShared,
  defaultRoomOrder,
  findZone,
  lastSetup,
  loadSetup,
  retryLoad,
  setRoomsHass,
  unwatchShared,
  watchShared,
  zoneDisplay,
  zoneHead,
  type RetryableCard,
} from "./store.ts";
import { BADGE_BASE_CSS, EDIT_ROW_CSS, FOCUS_CSS, HEAD_PEN_CSS, TACTILE_CSS } from "./styles.ts";
import type {
  ConfigPayload,
  HassArea,
  HassState,
  HomeAssistant,
  LightBarConfig,
  LightCardConfig,
  RoomCardConfig,
  SharedCard,
  ZoneEntry,
} from "./types.ts";
import {
  applyEntityOrder,
  keepFocus,
  makeEditPenButton,
  navigateHa,
  scrollingAncestor,
  sortable,
  type SortableHandle,
} from "./ui.ts";

type ChildCard = HTMLElement & {
  _config?: Record<string, unknown> | null;
  setConfig(config: Record<string, unknown>): void;
  hass: HomeAssistant | null;
  refreshShared?(): void;
};

interface AppElements {
  note: HTMLDivElement;
  app: HTMLDivElement;
  left: HTMLDivElement;
  right: HTMLDivElement;
  col: HTMLDivElement;
}

interface SwipeState {
  x: number;
  y: number;
  t: number;
}

interface HaFormSchemaField {
  name: string;
  selector: Record<string, unknown>;
}

interface HaFormElement extends HTMLElement {
  hass?: HomeAssistant | null;
  schema?: HaFormSchemaField[];
  data?: Record<string, unknown>;
  computeLabel?: (field: HaFormSchemaField) => string;
}

class ScenicZhaApp extends ScenicZhaCard implements SharedCard, RoomWatchHost, RetryableCard {
  static override styles: CSSResultGroup = [
    css`
      :host { display: block; }
      [hidden] { display: none !important; }
      .note { padding: 16px; color: var(--secondary-text-color); }
      .note-links { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 12px; }
      .note-links a { color: var(--primary-color); font-weight: 500; text-decoration: none; }
      .note-links a:hover { text-decoration: underline; }
      .app { display: flex; }
      .app.two { height: calc(100vh - var(--header-height, 56px)); height: calc(100dvh - var(--header-height, 56px) - var(--safe-area-inset-top, 0px)); }
      .left { box-sizing: border-box; flex: 1; min-width: 0; padding: 16px; }
      .two .left { flex: none; width: 400px; padding: 24px; overflow-y: auto; border-right: 1px solid var(--divider-color); }
      .right { flex: 1; min-width: 0; }
      .two .right { overflow-y: auto; }
      /* on a phone an open page fills the screen, so a swipe anywhere below it still goes back */
      .app:not(.two) .right { min-height: calc(100vh - var(--header-height, 56px)); min-height: calc(100dvh - var(--header-height, 56px) - var(--safe-area-inset-top, 0px)); }
      .col { --scenic-zha-pad: 16px; }
      .two .col { max-width: 648px; padding-top: 24px; --scenic-zha-pad: 24px; }
      .house { display: grid; gap: 8px; margin-bottom: 0; }
      .rooms { display: grid; grid-template-columns: 1fr; gap: 8px; }
    `,
    TACTILE_CSS,
    BADGE_BASE_CSS,
    FOCUS_CSS,
    EDIT_ROW_CSS,
    HEAD_PEN_CSS,
    css`
      .head { display: flex; align-items: center; gap: 6px; margin: 24px 0 10px; min-height: 28px; }
      .left > .head:first-child { margin-top: 0; }
      h2 { flex: 1; margin: 0; font-size: 12px; font-weight: 600; line-height: 18px; letter-spacing: 0.08em;
           text-transform: uppercase; color: var(--secondary-text-color); }
    `,
  ];

  _retryTimer: ReturnType<typeof setTimeout> | null;
  _overviewSorter: SortableHandle | null;
  _tries: number;
  _token: object | null;
  _setup: ConfigPayload | null;
  _built: string | null;
  _shown: string | null | undefined;
  _cur: { kind: "room"; id: string } | null;
  _tiles: ChildCard[];
  _order: ZoneEntry[];
  _houses: number;
  _editing: boolean;
  _detail: ChildCard | null;
  _two: boolean | undefined;
  _ro: ResizeObserver | null;
  _roomsAreasRef: Record<string, HassArea | undefined> | null;
  _roomsStateTracker: { _seen: (HassState | undefined)[] | null } | null;
  _roomsWatchIds: string[] | null;
  _overviewScroll: number | null;
  _scrollTarget: Element | null;
  _swipe: SwipeState | null;
  _el: AppElements | null;

  constructor() {
    super();
    this._retryTimer = null;
    this._overviewSorter = null;
    this._tries = 0;
    this._token = null;
    this._setup = null;
    this._built = null;
    this._shown = undefined;
    this._cur = null;
    this._tiles = [];
    this._order = [];
    this._houses = 0;
    this._editing = false;
    this._detail = null;
    this._two = undefined;
    this._ro = null;
    this._roomsAreasRef = null;
    this._roomsStateTracker = { _seen: null };
    this._roomsWatchIds = null;
    this._overviewScroll = null;
    this._scrollTarget = null;
    this._swipe = null;
    this._el = null;
  }

  private _resetState(): void {
    if (this._retryTimer != null) clearTimeout(this._retryTimer);
    this._retryTimer = null;
    this._overviewSorter?.destroy();
    this._overviewSorter = null;
    this._tries = 0;
    this._token = null;
    this._setup = null;
    this._built = null;
    this._shown = undefined;
    this._cur = null;
    this._tiles = [];
    this._order = [];
    this._houses = 0;
    this._editing = false;
    this._detail = null;
    this._roomsAreasRef = null;
    this._roomsStateTracker = { _seen: null };
    this._roomsWatchIds = null;
    this._overviewScroll = null;
    this._scrollTarget = null;
    this._swipe = null;
  }

  override setConfig(config: Record<string, unknown>): void {
    super.setConfig(config);
    if (this._el) {
      this._resetState();
      if (this._hass) void this._load();
    }
  }

  protected override shouldUpdate(): boolean {
    return !this.hasUpdated;
  }

  protected override render(): TemplateResult {
    return html`<div class="note" hidden></div><div class="app" hidden><div class="left"></div><div class="right"><div class="col"></div></div></div>`;
  }

  protected override firstUpdated(_changed: PropertyValues): void {
    const $ = <T extends HTMLElement>(sel: string): T => this.renderRoot.querySelector<T>(sel) as T;
    const el: AppElements = {
      note: $(".note"),
      app: $(".app"),
      left: $(".left"),
      right: $(".right"),
      col: $(".col"),
    };
    this._el = el;
    el.app.addEventListener("scenic-zha-open", (ev: Event) => {
      ev.preventDefault();
      const detail = (ev as CustomEvent<{ id?: string | number }>).detail;
      if (detail?.id != null) this._open(String(detail.id));
    });
    el.col.addEventListener("scenic-zha-back", (ev: Event) => {
      ev.stopPropagation();
      this._back();
    });
    // Touch events, not pointer events: a browser cancels the pointer when it
    // starts scrolling, but a touch still ends with touchend.
    el.right.addEventListener("touchstart", this._swipeStart, { passive: true });
    el.right.addEventListener("touchend", this._swipeEnd, { passive: true });
    el.right.addEventListener("touchcancel", () => { this._swipe = null; }, { passive: true });
    if (this._hass && this._config) void this._load();
  }

  protected override _onHass(hass: HomeAssistant | null, prev: HomeAssistant | null): void {
    if (!prev && hass && this._config && this._el) void this._load();
    for (const child of [...(this._tiles || []), this._detail]) {
      if (child) child.hass = hass;
    }
    if (hass) {
      for (const picker of openPickers) picker.setHass(hass);
      for (const routine of openRoutineSheets) routine.hass = hass;
    }
    this._maybeCheckRooms(hass);
    if (prev && hass && (hass.language !== prev.language || hass.locale?.language !== prev.locale?.language) && this._el) {
      if (this._setup) {
        if (!(this._setup.zones || []).length) this._build();
        this._renderOverview();
      } else if (!this._el.note.hidden) {
        const starting = hass.config?.state !== "RUNNING";
        this._note(
          t(starting ? "app_starting" : "app_not_set_up", hass),
          starting ? [] : [[t("app_open_integration", hass), "/config/integrations/integration/scenic_zha"]],
        );
      }
    }
  }

  _maybeCheckRooms(hass: HomeAssistant | null): void {
    if (hass) setRoomsHass(hass);
    watchRoomEntities(
      this,
      hass,
      () => [...new Set((lastSetup?.zones ?? []).flatMap((z) => [
        z.light_entity_id,
        ...(z.lamps ?? []).map((l) => l.entity_id),
        ...(z.plugs ?? []).map((p) => p.entity_id),
      ]).filter(Boolean))],
      Boolean(lastSetup),
    );
  }

  _editEsc = (ev: KeyboardEvent): void => {
    if (ev.key === "Escape" && this._editing && !openSheets.size) {
      const hadFocus = Boolean(this._el?.left?.contains(this.shadowRoot?.activeElement ?? null));
      this._editing = false;
      this._renderOverview();
      if (hadFocus) this._el?.left.querySelector<HTMLElement>(".head .pen")?.focus();
    }
  };

  override connectedCallback(): void {
    super.connectedCallback();
    this._ro?.disconnect();
    this._ro = new ResizeObserver(() => {
      const two = this.clientWidth >= 870;
      if (two === this._two) return;
      this._two = two;
      this._show();
    });
    this._ro.observe(this);
    window.addEventListener("popstate", this._pop);
    window.addEventListener("keydown", this._editEsc);
    if (!this._el || !this._hass || !this._config) return;
    if (this._setup) watchShared(this._hass, this);
    else if (!this._token) void this._load();
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    if (this._retryTimer != null) clearTimeout(this._retryTimer);
    this._retryTimer = null;
    this._token = null;
    this._overviewSorter?.destroy();
    this._overviewSorter = null;
    closeAllSheets();
    unwatchShared(this);
    this._ro?.disconnect();
    window.removeEventListener("popstate", this._pop);
    window.removeEventListener("keydown", this._editEsc);
  }

  _note(text = "", links: ReadonlyArray<readonly [string, string]> = []): void {
    if (!this._el) return;
    const nodes: HTMLElement[] = [];
    if (text) nodes.push(mk("div", { textContent: text }));
    if (links.length) {
      nodes.push(mk("div", { className: "note-links" }, ...links.map(([label, path]) => {
        const a = mk("a", { href: path, textContent: label });
        a.addEventListener("click", (ev: MouseEvent) => { ev.preventDefault(); navigateHa(path); });
        return a;
      })));
    }
    this._el.note.replaceChildren(...nodes);
    this._el.note.hidden = !text;
    this._el.app.hidden = Boolean(text);
  }

  _load(): Promise<void> {
    return retryLoad(this, (setup) => {
      if (!setup) return false;
      this._setup = setup;
      this._built = null;
      this._roomsWatchIds = null;
      this._roomsStateTracker = { _seen: null };
      if (this.isConnected !== false && this._hass) watchShared(this._hass, this);
      this._build();
      return true;
    }, () => {
      const starting = this._hass?.config?.state !== "RUNNING";
      this._note(
        t(starting ? "app_starting" : "app_not_set_up", this._hass),
        starting ? [] : [[t("app_open_integration", this._hass), "/config/integrations/integration/scenic_zha"]],
      );
    });
  }

  // Rooms are found automatically: when they change, checkRooms loads a fresh setup.
  _sharedChanged(): void {
    if (!this._setup) return;
    if (lastSetup && lastSetup !== this._setup) {
      this._setup = lastSetup;
      this._built = null;
      this._roomsWatchIds = null;
      this._roomsStateTracker = { _seen: null };
    } else if (!shared.data) return;
    this._build();
    for (const tile of this._tiles || []) tile.refreshShared?.();
  }

  _build(): void {
    if (!this._setup) return;
    const zones = this._setup.zones || [];
    this._note(
      zones.length ? "" : t("app_no_rooms", this._hass),
      zones.length ? [] : [
        [t("app_configure_zha_groups", this._hass), "/config/zha/groups"],
        [t("app_open_integration", this._hass), "/config/integrations/integration/scenic_zha"],
      ],
    );
    const rooms = applyEntityOrder(defaultRoomOrder(zones), shared.data?.room_order, (z) => String(z.zone_id));
    const houses = zones.filter((z) => z.umbrella);
    const ordered = [...houses, ...rooms];
    if (this._cur && !ordered.some((z) => String(z.zone_id) === this._cur!.id)) this._cur = null;
    const key = ordered.map((z) => z.zone_id).join();
    if (key === this._built) return;
    this._built = key;
    const counts = areaCounts(zones);
    this._tiles = ordered.map((zone) => {
      const tile = document.createElement("scenic-zha-room-tile") as ChildCard;
      tile.toggleAttribute("house", Boolean(zone.umbrella));
      tile.setConfig(zoneHead(zone, zoneDisplay(zone, counts), zones) as unknown as Record<string, unknown>);
      if (this._hass) tile.hass = this._hass;
      return tile;
    });
    this._order = ordered;
    this._renderOverview(houses.length);
    this._show();
  }

  _isAdmin(): boolean {
    return Boolean(this._hass?.user?.is_admin);
  }

  // Whole House first, then the Rooms heading (an admin gets inline Edit/Done) and the
  // rooms; every tile is one full-width row. Edit swaps in flat grip tiles so rooms
  // drag by their handle.
  _renderOverview(houseCount = this._houses): void {
    if (!this._el) return;
    const leftEl = this._el.left;
    this._houses = houseCount;
    const admin = this._isAdmin();
    const editing = admin && this._editing;
    let tiles: HTMLElement[] = this._tiles;
    if (editing) {
      tiles = this._tiles.map((tile, i) => {
        const cfg = tile._config as LightBarConfig | null | undefined;
        return makeEditRow({
          id: this._order[i].zone_id,
          icon: cfg?.icon || "mdi:lightbulb-group",
          name: cfg?.name || "",
          handleTitle: t("room_drag_to_reorder", this._hass),
          lang: this._hass,
          withHandle: i >= houseCount,
          focusable: i >= houseCount,
        });
      });
    }
    this._overviewSorter?.destroy();
    this._overviewSorter = null;
    const rooms = mk("div", { className: "rooms" }, ...tiles.slice(houseCount));
    if (editing) {
      this._overviewSorter = sortable(rooms, () => [...rooms.children] as HTMLElement[], () => this._editing, (ids: string[]) => {
        if (!this._hass) return;
        const order = [...this._order.slice(0, houseCount).map((z) => String(z.zone_id)), ...ids];
        changeShared(this._hass, { type: "set_room_order", order }, (data) => { data.room_order = order; });
      }, { handle: ".handle" });
      this._overviewSorter.sync();
    }
    const head = mk("div", { className: "head" }, mk("h2", { textContent: t("app_rooms", this._hass) }));
    if (admin) {
      const penBtn = makeEditPenButton(editing, {
        editLabel: t("app_edit_order", this._hass),
        doneLabel: t("app_done_editing_order", this._hass),
        lang: this._hass,
      });
      penBtn.addEventListener("click", () => {
        const hadFocus = this.shadowRoot?.activeElement === penBtn;
        this._toggleEdit();
        if (hadFocus) leftEl.querySelector<HTMLElement>(".head .pen")?.focus();
      });
      head.append(penBtn);
    }
    // A room moved with the arrow keys re-renders the list: its new row keeps the focus.
    keepFocus(this, editing, ".left > .rooms", () => {
      leftEl.replaceChildren(
        ...(houseCount ? [mk("div", { className: "house" }, ...tiles.slice(0, houseCount))] : []),
        head,
        rooms,
      );
      return rooms;
    });
  }

  _toggleEdit(): void {
    this._editing = !this._editing;
    this._renderOverview();
  }

  // What the right pane (or the phone's full screen) shows: the opened
  // page, or on desktop the first room until another is picked.
  _current(): { kind: "room"; id: string } | null {
    const first = this._order?.[0];
    return this._cur || (this._two && first ? { kind: "room", id: String(first.zone_id) } : null);
  }

  // The open room's tile gets the outline, on desktop.
  _mark(): void {
    const cur = this._two && this._current();
    for (const tile of this._tiles) {
      const cfg = tile._config as LightBarConfig | null | undefined;
      tile.toggleAttribute("sel", Boolean(cur && cur.id === cfg?.zone_id));
    }
  }

  _show(): void {
    if (!this._setup || !this._el) return;
    const { app, left, right, col } = this._el;
    const cur = this._current();
    app.classList.toggle("two", Boolean(this._two));
    left.hidden = !this._two && Boolean(this._cur);
    right.hidden = !this._two && !this._cur;
    this._mark();
    const key = cur ? `room:${cur.id}:${Boolean(this._two)}` : null;
    if (key === this._shown) return;
    this._shown = key;
    this._detail = null;
    col.replaceChildren();
    right.scrollTop = 0;
    if (cur) {
      const page = document.createElement("scenic-zha-room") as ChildCard;
      const roomCfg: RoomCardConfig = {
        type: "custom:scenic-zha-room",
        zone_id: cur.id,
        back: !this._two,
      };
      page.setConfig(roomCfg as unknown as Record<string, unknown>);
      if (this._hass) page.hass = this._hass;
      col.append(page);
      this._detail = page;
      if (!this._two) {
        const scroller = this._scrollTarget || scrollingAncestor(right);
        if (scroller) scroller.scrollTop = 0;
      }
    } else if (!this._two && this._overviewScroll != null) {
      const top = this._overviewScroll;
      const scroller = this._scrollTarget || scrollingAncestor(left);
      this._overviewScroll = null;
      const restore = (): void => { if (scroller) scroller.scrollTop = top; };
      restore();
      if (typeof requestAnimationFrame === "function") requestAnimationFrame(restore);
    }
  }

  // On a phone the room page gets its own history entry, so the system back gesture returns to the overview.
  _open(id: string): void {
    if (!this._two && this._el) {
      const prevState = history.state && typeof history.state === "object" ? history.state as Record<string, unknown> : {};
      const nextState = {
        ...prevState,
        scenicZha: true,
        room: String(id),
      };
      if (!this._cur) {
        const scroller = scrollingAncestor(this._el.left);
        this._scrollTarget = scroller;
        this._overviewScroll = scroller ? scroller.scrollTop : (window.scrollY || 0);
        history.pushState(nextState, "");
      } else {
        history.replaceState(nextState, "");
      }
    }
    this._cur = { kind: "room", id: String(id) };
    this._show();
  }

  _back(): void {
    const st = history.state as { scenicZha?: boolean } | null;
    if (!this._two && st?.scenicZha) {
      history.back();
      return;
    }
    this._cur = null;
    this._show();
  }

  // A one-finger swipe to the right presses the page's visible back arrow. It
  // starts only on plain page or a strip scrolled to its start (light tiles
  // included: their brightness drag is up and down only), not on Manage
  // strips, sliders, drag handles, form fields or open sheets.
  _swipeStart = (ev: TouchEvent): void => {
    const skip = ".strip[managing], input, textarea, select, ha-textfield, ha-select, .handle";
    this._swipe = null;
    if (ev.touches.length !== 1 || this._editing || document.querySelector("scenic-zha-sheet")) return;
    const path = ev.composedPath();
    if (path.some((n) => Boolean((n as { matches?: (s: string) => boolean } | null)?.matches?.(skip)))) return;
    const strip = path.find((n) => Boolean((n as { matches?: (s: string) => boolean } | null)?.matches?.(".strip"))) as HTMLElement | undefined;
    if (strip && strip.scrollLeft > 0) return;
    const t = ev.touches[0];
    this._swipe = { x: t.clientX, y: t.clientY, t: ev.timeStamp };
  };

  _swipeEnd = (ev: TouchEvent): void => {
    const s = this._swipe;
    this._swipe = null;
    const t = ev.changedTouches[0];
    if (!s || !t || ev.touches.length || !this._el) return;
    const dx = t.clientX - s.x;
    if (dx < 72 || Math.abs(t.clientY - s.y) > dx / 2 || ev.timeStamp - s.t > 600) return;
    // The first back arrow that is shown (a hidden one has no box).
    const find = (root: ParentNode): HTMLElement | null => {
      for (const node of root.querySelectorAll<HTMLElement>("*")) {
        const hit = node.matches(".back") && node.getClientRects().length
          ? node
          : node.shadowRoot
            ? find(node.shadowRoot)
            : null;
        if (hit) return hit;
      }
      return null;
    };
    find(this._el.col)?.click();
  };

  // Handle Room -> Overview back navigation and close open sheets.
  _pop = (): void => {
    closeAllSheets();
    const st = history.state as { scenicZha?: boolean; room?: unknown } | null;
    if (st?.scenicZha) {
      if (st.room != null && (!this._cur || this._cur.kind !== "room" || this._cur.id !== String(st.room))) {
        this._cur = { kind: "room", id: String(st.room) };
        this._show();
      }
      return;
    }
    if (!this._cur) return;
    this._cur = null;
    this._show();
  };
}

// ---- Light card, for any dashboard ---------------------------------------

class ScenicZhaLightCard extends ScenicZhaCard implements RetryableCard {
  static override styles: CSSResultGroup = css`:host { display: block; }`;

  _retryTimer: ReturnType<typeof setTimeout> | null;
  _inner: ChildCard | null;
  _token: object | null;
  _tries: number;

  constructor() {
    super();
    this._retryTimer = null;
    this._inner = null;
    this._token = null;
    this._tries = 0;
  }

  protected override _validate(config: Record<string, unknown>): void {
    const cfg = config as Partial<LightCardConfig> | null | undefined;
    if (!cfg?.zone_id && !cfg?.entity) {
      throw new Error(t("app_card_choose_error", this._hass));
    }
  }

  override setConfig(config: Record<string, unknown>): void {
    this._validate(config);
    if (this._retryTimer != null) clearTimeout(this._retryTimer);
    this._retryTimer = null;
    this._config = config;
    this._inner = null;
    this._token = null;
    this._tries = 0;
    this._seen = null;
    this._watchIds = null;
    void this._build();
    this.requestUpdate();
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    if (this._retryTimer != null) clearTimeout(this._retryTimer);
    this._retryTimer = null;
    this._token = null;
  }

  protected override _onHass(hass: HomeAssistant | null, _prev: HomeAssistant | null): void {
    if (this._inner) this._inner.hass = hass;
    else if (!this._token) void this._build();
  }

  override getCardSize(): number {
    return 6;
  }

  protected override shouldUpdate(): boolean {
    return !this.hasUpdated;
  }

  protected override render(): TemplateResult {
    return html`<slot></slot>`;
  }

  _build(): Promise<void> {
    return retryLoad(this, (setup) => {
      const zone = setup && this._config
        ? findZone(setup, this._config as { zone_id?: string | number | null; entity?: string | null })
        : null;
      if (!zone) return false;
      const inner = document.createElement("scenic-zha-room") as ChildCard;
      const roomCfg: RoomCardConfig = { type: "custom:scenic-zha-room", zone_id: String(zone.zone_id), embedded: true };
      inner.setConfig(roomCfg as unknown as Record<string, unknown>);
      inner.hass = this._hass;
      this._inner = inner;
      this.replaceChildren(inner);
      return true;
    }, (setup) => {
      this.replaceChildren(mk("ha-card", {
        style: "padding: 16px;",
        textContent: t(setup ? "app_room_not_found" : "app_not_set_up", this._hass),
      }));
    });
  }

  static async getStubConfig(hass?: HomeAssistant | null): Promise<LightCardConfig> {
    const setup = lastSetup || (hass ? await loadSetup(hass).catch(() => null) : null);
    if (setup?.zones?.length) {
      const zone = setup.zones.find((z) => !z.umbrella) || setup.zones[0];
      return { zone_id: String(zone.zone_id) };
    }
    const light = Object.keys(hass?.states || {}).find((id) => id.startsWith("light."));
    return { entity: light || "" };
  }

  static getConfigElement(): HTMLElement {
    return document.createElement("scenic-zha-light-card-editor");
  }
}

class ScenicZhaLightCardEditor extends LitElement {
  static override properties: PropertyDeclarations = {
    _config: { state: true },
    _zones: { state: true },
  };

  declare _config: LightCardConfig | null;
  declare _zones: ZoneEntry[] | null;

  _hass: HomeAssistant | null;
  _zonesLoaded: boolean;
  _loadingZones: boolean;
  _zoneRetryTimer: ReturnType<typeof setTimeout> | null;
  _zoneLoadTries: number;
  _refreshedOnce: boolean;
  _schemaKey: string | null;
  _cachedSchema: HaFormSchemaField[];
  _dataKey: string | null;
  _cachedData: Record<string, unknown>;

  constructor() {
    super();
    this._config = null;
    this._zones = null;
    this._hass = null;
    this._zonesLoaded = false;
    this._loadingZones = false;
    this._zoneRetryTimer = null;
    this._zoneLoadTries = 0;
    this._refreshedOnce = false;
    this._schemaKey = null;
    this._cachedSchema = [];
    this._dataKey = null;
    this._cachedData = {};
  }

  setConfig(config: LightCardConfig): void {
    this._config = config;
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    if (this._zoneRetryTimer != null) clearTimeout(this._zoneRetryTimer);
    this._zoneRetryTimer = null;
  }

  get hass(): HomeAssistant | null {
    return this._hass;
  }

  set hass(hass: HomeAssistant | null) {
    const prev = this._hass;
    this._hass = hass;
    if (hass && !this._zonesLoaded && !this._loadingZones && !this._zoneRetryTimer && this._zoneLoadTries < 3) {
      void this._loadZones();
    }
    this.requestUpdate("hass", prev);
  }

  async _loadZones(): Promise<void> {
    if (!this._hass || this._loadingZones) return;
    this._loadingZones = true;
    const force = !this._refreshedOnce;
    this._refreshedOnce = true;
    try {
      const setup = await loadSetup(this._hass, force);
      this._zones = setup?.zones || [];
      this._zonesLoaded = true;
      this._zoneLoadTries = 0;
    } catch {
      this._zonesLoaded = false;
      this._zoneLoadTries = (this._zoneLoadTries || 0) + 1;
      if (this._zoneLoadTries < 3) {
        this._zoneRetryTimer = setTimeout(() => {
          this._zoneRetryTimer = null;
          if (this.isConnected && !this._zonesLoaded && !this._loadingZones) void this._loadZones();
        }, CARD_RETRY_S * 1000);
      }
    } finally {
      this._loadingZones = false;
    }
  }

  _schema(): HaFormSchemaField[] {
    if (this._zones?.length) {
      const counts = areaCounts(this._zones);
      const options = this._zones.map((z) => ({
        value: String(z.zone_id),
        label: zoneDisplay(z, counts).name,
      }));
      return [{
        name: "zone_id",
        selector: { select: { mode: "dropdown", options } },
      }];
    }
    return [{
      name: "entity",
      selector: { entity: { filter: { domain: "light" } } },
    }];
  }

  _formData(): Record<string, unknown> {
    if (!this._config) return {};
    if (this._zones?.length) {
      const matched = findZone({ add_dashboard: false, zones: this._zones }, this._config);
      return { zone_id: matched ? String(matched.zone_id) : (this._config.zone_id ?? "") };
    }
    return { entity: this._config.entity ?? "" };
  }

  private _computeLabel = (field: HaFormSchemaField): string => {
    const labels: Record<string, string> = {
      zone_id: t("app_card_editor_room", this._hass),
      entity: t("app_card_editor_light", this._hass),
    };
    return labels[field.name] || field.name;
  };

  private _onValueChanged = (ev: Event): void => {
    if (!this._config) return;
    const detail = (ev as CustomEvent<{ value?: { zone_id?: string; entity?: string } }>).detail;
    const value = detail?.value || {};
    const { zone_id: _zoneId, entity: _entity, ...rest } = this._config;
    const config: LightCardConfig = { ...rest, type: this._config.type };
    if (value.zone_id) config.zone_id = value.zone_id;
    else if (value.entity) config.entity = value.entity;
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
  };

  protected override willUpdate(_changed: PropertyValues): void {
    if (!this._hass || !this._config) return;
    const schemaKey = this._zones?.length ? `zones:${this._zones.map((z) => z.zone_id).join(",")}` : "entity";
    if (this._schemaKey !== schemaKey) {
      this._schemaKey = schemaKey;
      this._cachedSchema = this._schema();
    }
    const data = this._formData();
    const dataKey = JSON.stringify(data);
    if (this._dataKey !== dataKey) {
      this._dataKey = dataKey;
      this._cachedData = data;
    }
  }

  protected override render(): TemplateResult | typeof nothing {
    if (!this._hass || !this._config) return nothing;
    return html`
      <ha-form
        .hass=${this._hass}
        .computeLabel=${this._computeLabel}
        .schema=${this._cachedSchema}
        .data=${this._cachedData}
        @value-changed=${this._onValueChanged}
      ></ha-form>
    `;
  }
}

export { ScenicZhaApp, ScenicZhaLightCard, ScenicZhaLightCardEditor };
export type { HaFormElement, HaFormSchemaField };
