import {
  LitElement,
  css,
  html,
  nothing,
  type CSSResultGroup,
  type PropertyDeclarations,
  type PropertyValues,
  type TemplateResult,
} from "lit";
import { keyed } from "lit/directives/keyed.js";
import { ref } from "lit/directives/ref.js";
import { repeat } from "lit/directives/repeat.js";
import { ScenicZhaCard } from "./base-card.ts";
import { CARD_RETRY_S } from "./constants.ts";
import { t } from "./i18n.ts";
import { renderEditRow, watchRoomEntities, type RoomWatchHost } from "./room.ts";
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
  SharedCard,
  ZoneEntry,
} from "./types.ts";
import {
  applyEntityOrder,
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

type NoteKind = "starting" | "not_set_up" | "no_rooms" | null;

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
  static override properties: PropertyDeclarations = {
    _setup: { state: true },
    _order: { state: true },
    _houses: { state: true },
    _editing: { state: true },
    _cur: { state: true },
    _two: { state: true },
    _noteKind: { state: true },
    _sortGen: { state: true },
  };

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

  declare _setup: ConfigPayload | null;
  declare _order: ZoneEntry[];
  declare _houses: number;
  declare _editing: boolean;
  declare _cur: { kind: "room"; id: string } | null;
  declare _two: boolean | undefined;
  declare _noteKind: NoteKind;
  declare _sortGen: number;

  _retryTimer: ReturnType<typeof setTimeout> | null;
  _overviewSorter: SortableHandle | null;
  _tries: number;
  _token: object | null;
  _built: string | null;
  _shown: string | null | undefined;
  _ro: ResizeObserver | null;
  _roomsAreasRef: Record<string, HassArea | undefined> | null;
  _roomsStateTracker: { _seen: (HassState | undefined)[] | null } | null;
  _roomsWatchIds: string[] | null;
  _overviewScroll: number | null;
  _scrollTarget: Element | null;
  _swipe: SwipeState | null;
  private _left: HTMLDivElement | null;
  private _right: HTMLDivElement | null;
  private _roomsListEl: HTMLDivElement | null;
  private _roomTileCfgs: Map<string, Record<string, unknown>>;
  private _detailCfgKey: string | null;
  private _detailCfg: Record<string, unknown> | null;
  private _appliedCfg: WeakMap<HTMLElement, unknown>;
  private _pendingFocusPen: boolean;
  private _pendingFocusRoomId: string | null;

  constructor() {
    super();
    this._setup = null;
    this._order = [];
    this._houses = 0;
    this._editing = false;
    this._cur = null;
    this._two = undefined;
    this._noteKind = null;
    this._sortGen = 0;
    this._retryTimer = null;
    this._overviewSorter = null;
    this._tries = 0;
    this._token = null;
    this._built = null;
    this._shown = undefined;
    this._ro = null;
    this._roomsAreasRef = null;
    this._roomsStateTracker = { _seen: null };
    this._roomsWatchIds = null;
    this._overviewScroll = null;
    this._scrollTarget = null;
    this._swipe = null;
    this._left = null;
    this._right = null;
    this._roomsListEl = null;
    this._roomTileCfgs = new Map();
    this._detailCfgKey = null;
    this._detailCfg = null;
    this._appliedCfg = new WeakMap();
    this._pendingFocusPen = false;
    this._pendingFocusRoomId = null;
  }

  private _resetState(): void {
    if (this._retryTimer != null) clearTimeout(this._retryTimer);
    this._retryTimer = null;
    this._overviewSorter?.destroy();
    this._overviewSorter = null;
    this._roomsListEl = null;
    this._tries = 0;
    this._token = null;
    this._setup = null;
    this._built = null;
    this._shown = undefined;
    this._cur = null;
    this._order = [];
    this._houses = 0;
    this._editing = false;
    this._noteKind = null;
    this._roomTileCfgs.clear();
    this._detailCfgKey = null;
    this._detailCfg = null;
    this._appliedCfg = new WeakMap();
    this._pendingFocusPen = false;
    this._pendingFocusRoomId = null;
    this._roomsAreasRef = null;
    this._roomsStateTracker = { _seen: null };
    this._roomsWatchIds = null;
    this._overviewScroll = null;
    this._scrollTarget = null;
    this._swipe = null;
  }

  override setConfig(config: Record<string, unknown>): void {
    super.setConfig(config);
    if (this.hasUpdated) {
      this._resetState();
      if (this._hass) void this._load();
    }
  }

  protected override firstUpdated(_changed: PropertyValues): void {
    const appEl = this.renderRoot.querySelector<HTMLDivElement>(".app");
    const colEl = this.renderRoot.querySelector<HTMLDivElement>(".col");
    this._left = this.renderRoot.querySelector<HTMLDivElement>(".left");
    this._right = this.renderRoot.querySelector<HTMLDivElement>(".right");
    appEl?.addEventListener("scenic-zha-open", (ev: Event) => {
      ev.preventDefault();
      const detail = (ev as CustomEvent<{ id?: string | number }>).detail;
      if (detail?.id != null) this._open(String(detail.id));
    });
    colEl?.addEventListener("scenic-zha-back", (ev: Event) => {
      ev.stopPropagation();
      this._back();
    });
    // Touch events, not pointer events: a browser cancels the pointer when it
    // starts scrolling, but a touch still ends with touchend.
    this._right?.addEventListener("touchstart", this._swipeStart, { passive: true });
    this._right?.addEventListener("touchend", this._swipeEnd, { passive: true });
    this._right?.addEventListener("touchcancel", () => { this._swipe = null; }, { passive: true });
    if (this._hass && this._config) void this._load();
  }

  protected override updated(_changed: PropertyValues): void {
    this._overviewSorter?.sync();
    if (this._pendingFocusPen) {
      this._pendingFocusPen = false;
      this._left?.querySelector<HTMLElement>(".head .pen")?.focus();
    }
    if (this._pendingFocusRoomId && this._roomsListEl) {
      const id = this._pendingFocusRoomId;
      this._pendingFocusRoomId = null;
      const match = [...this._roomsListEl.children].find(
        (node): node is HTMLElement => (node as HTMLElement).dataset?.id === id,
      );
      match?.focus();
    }
    if (this._setup) {
      const cur = this._current();
      const detailKey = cur ? `room:${cur.id}:${Boolean(this._two)}` : null;
      if (detailKey !== this._shown) {
        this._shown = detailKey;
        if (this._right) this._right.scrollTop = 0;
        if (cur) {
          if (!this._two) {
            const scroller = this._scrollTarget || scrollingAncestor(this._right);
            if (scroller) scroller.scrollTop = 0;
          }
        } else if (!this._two && this._overviewScroll != null) {
          const top = this._overviewScroll;
          const scroller = this._scrollTarget || scrollingAncestor(this._left);
          this._overviewScroll = null;
          const restore = (): void => { if (scroller) scroller.scrollTop = top; };
          restore();
          if (typeof requestAnimationFrame === "function") requestAnimationFrame(restore);
        }
      }
    }
  }

  protected override _onHass(hass: HomeAssistant | null, prev: HomeAssistant | null): void {
    if (!prev && hass && this._config && this.hasUpdated) void this._load();
    for (const tile of this.renderRoot?.querySelectorAll<ChildCard>("scenic-zha-room-tile") ?? []) {
      tile.hass = hass;
    }
    const detail = this.renderRoot?.querySelector<ChildCard>("scenic-zha-room");
    if (detail) detail.hass = hass;
    if (hass) {
      for (const picker of openPickers) picker.setHass(hass);
      for (const routine of openRoutineSheets) routine.hass = hass;
    }
    this._maybeCheckRooms(hass);
    if (prev && hass && (hass.language !== prev.language || hass.locale?.language !== prev.locale?.language)) {
      this.requestUpdate();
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
      const hadFocus = Boolean(this._left?.contains(this.shadowRoot?.activeElement ?? null));
      this._editing = false;
      if (hadFocus) this._pendingFocusPen = true;
    }
  };

  override connectedCallback(): void {
    super.connectedCallback();
    this._ro?.disconnect();
    this._ro = new ResizeObserver(() => {
      const two = this.clientWidth >= 870;
      if (two === this._two) return;
      this._two = two;
    });
    this._ro.observe(this);
    window.addEventListener("popstate", this._pop);
    window.addEventListener("keydown", this._editEsc);
    if (!this.hasUpdated || !this._hass || !this._config) return;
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
    this._roomsListEl = null;
    closeAllSheets();
    unwatchShared(this);
    this._ro?.disconnect();
    window.removeEventListener("popstate", this._pop);
    window.removeEventListener("keydown", this._editEsc);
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
      this._noteKind = this._hass?.config?.state !== "RUNNING" ? "starting" : "not_set_up";
    });
  }

  // Rooms are found automatically: when they change, checkRooms loads a fresh setup.
  _sharedChanged(): void {
    if (!this._setup) return;
    if (this._overviewSorter?.isDragging()) return;
    if (lastSetup && lastSetup !== this._setup) {
      this._setup = lastSetup;
      this._built = null;
      this._roomsWatchIds = null;
      this._roomsStateTracker = { _seen: null };
    } else if (!shared.data) return;
    this._build();
    for (const tile of this.renderRoot?.querySelectorAll<ChildCard>("scenic-zha-room-tile") ?? []) {
      tile.refreshShared?.();
    }
  }

  _build(): void {
    if (!this._setup) return;
    const zones = this._setup.zones || [];
    this._noteKind = zones.length ? null : "no_rooms";
    const rooms = applyEntityOrder(defaultRoomOrder(zones), shared.data?.room_order, (z) => String(z.zone_id));
    const houses = zones.filter((z) => z.umbrella);
    const ordered = [...houses, ...rooms];
    if (this._cur && !ordered.some((z) => String(z.zone_id) === this._cur!.id)) this._cur = null;
    const key = ordered.map((z) => z.zone_id).join();
    if (key === this._built) return;
    this._built = key;
    const counts = areaCounts(zones);
    this._roomTileCfgs.clear();
    for (const zone of ordered) {
      const zid = String(zone.zone_id);
      this._roomTileCfgs.set(zid, zoneHead(zone, zoneDisplay(zone, counts), zones) as unknown as Record<string, unknown>);
    }
    this._appliedCfg = new WeakMap();
    this._order = ordered;
    this._houses = houses.length;
  }

  _isAdmin(): boolean {
    return Boolean(this._hass?.user?.is_admin);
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

  private _getDetailCfg(cur: { kind: "room"; id: string }): Record<string, unknown> {
    const key = `${cur.id}:${Boolean(this._two)}`;
    if (this._detailCfgKey === key && this._detailCfg) return this._detailCfg;
    const cfg: Record<string, unknown> = {
      type: "custom:scenic-zha-room",
      zone_id: cur.id,
      back: !this._two,
    };
    this._detailCfgKey = key;
    this._detailCfg = cfg;
    return cfg;
  }

  private _bindRoomsList = (el: Element | undefined): void => {
    const list = (el as HTMLDivElement | undefined) ?? null;
    if (list === this._roomsListEl) return;
    this._overviewSorter?.destroy();
    this._overviewSorter = null;
    this._roomsListEl = list;
    if (!list) return;
    this._overviewSorter = sortable(
      list,
      () => [...list.children] as HTMLElement[],
      () => Boolean(this._isAdmin() && this._editing),
      (ids: string[]) => {
        const active = this.shadowRoot?.activeElement;
        const focusedId =
          this._editing && active && list.contains(active)
            ? active.closest?.<HTMLElement>("[data-id]")?.dataset.id ?? null
            : null;
        if (focusedId) this._pendingFocusRoomId = focusedId;
        if (this._hass) {
          const order = [...this._order.slice(0, this._houses).map((z) => String(z.zone_id)), ...ids];
          changeShared(this._hass, { type: "set_room_order", order }, (data) => {
            data.room_order = order;
          });
        }
        this._sortGen += 1;
      },
      {
        handle: ".handle",
        onDrop: () => {
          this._sortGen += 1;
        },
      },
    );
    this._overviewSorter.sync();
  };

  private _onPenClick = (ev: MouseEvent): void => {
    const hadFocus = this.shadowRoot?.activeElement === ev.currentTarget;
    this._editing = !this._editing;
    if (hadFocus) this._pendingFocusPen = true;
  };

  // What the right pane (or the phone's full screen) shows: the opened
  // page, or on desktop the first room until another is picked.
  _current(): { kind: "room"; id: string } | null {
    const first = this._order?.[0];
    return this._cur || (this._two && first ? { kind: "room", id: String(first.zone_id) } : null);
  }

  // On a phone the room page gets its own history entry, so the system back gesture returns to the overview.
  _open(id: string): void {
    if (!this._two) {
      const prevState = history.state && typeof history.state === "object" ? history.state as Record<string, unknown> : {};
      const nextState = {
        ...prevState,
        scenicZha: true,
        room: String(id),
      };
      if (!this._cur) {
        const scroller = scrollingAncestor(this._left);
        this._scrollTarget = scroller;
        this._overviewScroll = scroller ? scroller.scrollTop : (window.scrollY || 0);
        history.pushState(nextState, "");
      } else {
        history.replaceState(nextState, "");
      }
    }
    this._cur = { kind: "room", id: String(id) };
  }

  _back(): void {
    const st = history.state as { scenicZha?: boolean } | null;
    if (!this._two && st?.scenicZha) {
      history.back();
      return;
    }
    this._cur = null;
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
    const touch = ev.touches[0];
    this._swipe = { x: touch.clientX, y: touch.clientY, t: ev.timeStamp };
  };

  _swipeEnd = (ev: TouchEvent): void => {
    const s = this._swipe;
    this._swipe = null;
    const touch = ev.changedTouches[0];
    const col = this.renderRoot?.querySelector<HTMLElement>(".col");
    if (!s || !touch || ev.touches.length || !col) return;
    const dx = touch.clientX - s.x;
    if (dx < 72 || Math.abs(touch.clientY - s.y) > dx / 2 || ev.timeStamp - s.t > 600) return;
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
    find(col)?.click();
  };

  // Handle Room -> Overview back navigation and close open sheets.
  _pop = (): void => {
    closeAllSheets();
    const st = history.state as { scenicZha?: boolean; room?: unknown } | null;
    if (st?.scenicZha) {
      if (st.room != null && (!this._cur || this._cur.kind !== "room" || this._cur.id !== String(st.room))) {
        this._cur = { kind: "room", id: String(st.room) };
      }
      return;
    }
    if (!this._cur) return;
    this._cur = null;
  };

  private _renderNote(): TemplateResult {
    const kind = this._noteKind;
    if (!kind) return html`<div class="note" hidden></div>`;
    const text = kind === "starting"
      ? t("app_starting", this._hass)
      : kind === "not_set_up"
        ? t("app_not_set_up", this._hass)
        : t("app_no_rooms", this._hass);
    const links: ReadonlyArray<readonly [string, string]> = kind === "starting"
      ? []
      : kind === "not_set_up"
        ? [[t("app_open_integration", this._hass), "/config/integrations/integration/scenic_zha"]]
        : [
            [t("app_configure_zha_groups", this._hass), "/config/zha/groups"],
            [t("app_open_integration", this._hass), "/config/integrations/integration/scenic_zha"],
          ];
    return html`
      <div class="note">
        <div>${text}</div>
        ${links.length
          ? html`<div class="note-links">
              ${links.map(
                ([label, path]) => html`<a
                  href=${path}
                  @click=${(ev: MouseEvent) => {
                    ev.preventDefault();
                    navigateHa(path);
                  }}
                >${label}</a>`,
              )}
            </div>`
          : nothing}
      </div>
    `;
  }

  private _renderOverviewTile(zone: ZoneEntry, editing: boolean, withHandle: boolean, selId: string | null): TemplateResult {
    const zid = String(zone.zone_id);
    const cfg = this._roomTileCfgs.get(zid) ?? null;
    if (editing) {
      const barCfg = cfg as LightBarConfig | null;
      return renderEditRow({
        id: zone.zone_id,
        icon: barCfg?.icon || "mdi:lightbulb-group",
        name: barCfg?.name || "",
        handleTitle: t("room_drag_to_reorder", this._hass),
        lang: this._hass,
        withHandle,
        focusable: withHandle,
      });
    }
    return html`<scenic-zha-room-tile
      ?house=${Boolean(zone.umbrella)}
      ?sel=${Boolean(selId && selId === zid)}
      ${ref((el) => this._applyCardConfig(el, cfg))}
    ></scenic-zha-room-tile>`;
  }

  protected override render(): TemplateResult {
    const note = this._noteKind;
    const setup = this._setup;
    const admin = this._isAdmin();
    const editing = admin && this._editing;
    const cur = setup ? this._current() : null;
    const selId = this._two && cur ? cur.id : null;
    const houses = this._order.slice(0, this._houses);
    const rooms = this._order.slice(this._houses);
    const penLabel = t(editing ? "app_done_editing_order" : "app_edit_order", this._hass);

    return html`
      ${this._renderNote()}
      <div class=${this._two ? "app two" : "app"} ?hidden=${Boolean(note)}>
        <div class="left" ?hidden=${!this._two && Boolean(this._cur)}>
          ${setup
            ? html`
                ${houses.length
                  ? html`<div class="house">
                      ${repeat(
                        houses,
                        (zone) => String(zone.zone_id),
                        (zone) => this._renderOverviewTile(zone, editing, false, selId),
                      )}
                    </div>`
                  : nothing}
                <div class="head">
                  <h2>${t("app_rooms", this._hass)}</h2>
                  ${admin
                    ? html`<button
                        type="button"
                        class=${editing ? "pen done" : "pen"}
                        title=${penLabel}
                        aria-label=${penLabel}
                        @click=${this._onPenClick}
                      >
                        ${editing ? penLabel : html`<ha-icon icon="mdi:pencil"></ha-icon>`}
                      </button>`
                    : nothing}
                </div>
                <div class="rooms" ${ref(this._bindRoomsList)}>
                  ${keyed(
                    this._sortGen,
                    repeat(
                      rooms,
                      (zone) => String(zone.zone_id),
                      (zone) => this._renderOverviewTile(zone, editing, true, selId),
                    ),
                  )}
                </div>
              `
            : nothing}
        </div>
        <div class="right" ?hidden=${!this._two && !this._cur}>
          <div class="col">
            ${cur
              ? keyed(
                  `${cur.id}:${Boolean(this._two)}`,
                  html`<scenic-zha-room
                    ${ref((el) => this._applyCardConfig(el, this._getDetailCfg(cur)))}
                  ></scenic-zha-room>`,
                )
              : nothing}
          </div>
        </div>
      </div>
    `;
  }
}

// ---- Light card, for any dashboard ---------------------------------------

class ScenicZhaLightCard extends ScenicZhaCard implements RetryableCard {
  static override properties: PropertyDeclarations = {
    _zoneId: { state: true },
    _errorKey: { state: true },
  };

  static override styles: CSSResultGroup = css`:host { display: block; }`;

  declare _zoneId: string | null;
  declare _errorKey: "app_room_not_found" | "app_not_set_up" | null;

  _retryTimer: ReturnType<typeof setTimeout> | null;
  _token: object | null;
  _tries: number;
  private _roomCfgZoneId: string | null;
  private _roomCfg: Record<string, unknown> | null;
  private _appliedCfg: WeakMap<HTMLElement, unknown>;

  constructor() {
    super();
    this._zoneId = null;
    this._errorKey = null;
    this._retryTimer = null;
    this._token = null;
    this._tries = 0;
    this._roomCfgZoneId = null;
    this._roomCfg = null;
    this._appliedCfg = new WeakMap();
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
    this._zoneId = null;
    this._errorKey = null;
    this._roomCfgZoneId = null;
    this._roomCfg = null;
    this._appliedCfg = new WeakMap();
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
    const inner = this.renderRoot?.querySelector<ChildCard>("scenic-zha-room");
    if (inner) inner.hass = hass;
    else if (!this._token && !this._zoneId) void this._build();
  }

  override getCardSize(): number {
    return 6;
  }

  private _getRoomCfg(zoneId: string): Record<string, unknown> {
    if (this._roomCfgZoneId === zoneId && this._roomCfg) return this._roomCfg;
    const cfg: Record<string, unknown> = {
      type: "custom:scenic-zha-room",
      zone_id: zoneId,
      embedded: true,
    };
    this._roomCfgZoneId = zoneId;
    this._roomCfg = cfg;
    return cfg;
  }

  private _applyRoomConfig = (el: Element | undefined): void => {
    if (!el || !this._zoneId) return;
    const card = el as ChildCard;
    const cfg = this._getRoomCfg(this._zoneId);
    if (this._appliedCfg.get(card) !== cfg) {
      this._appliedCfg.set(card, cfg);
      card.setConfig(cfg);
      if (this._hass) card.hass = this._hass;
    }
  };

  protected override render(): TemplateResult | typeof nothing {
    if (this._zoneId) {
      return html`${keyed(
        this._zoneId,
        html`<scenic-zha-room ${ref(this._applyRoomConfig)}></scenic-zha-room>`,
      )}`;
    }
    if (this._errorKey) {
      return html`<ha-card style="padding: 16px;">${t(this._errorKey, this._hass)}</ha-card>`;
    }
    return nothing;
  }

  _build(): Promise<void> {
    return retryLoad(this, (setup) => {
      const zone = setup && this._config
        ? findZone(setup, this._config as { zone_id?: string | number | null; entity?: string | null })
        : null;
      if (!zone) return false;
      this._errorKey = null;
      this._zoneId = String(zone.zone_id);
      return true;
    }, (setup) => {
      this._zoneId = null;
      this._errorKey = setup ? "app_room_not_found" : "app_not_set_up";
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
