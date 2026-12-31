import { CARD_RETRY_S, mk } from "./constants.js";
import { EDIT_ROW_CSS, makeEditRow, watchRoomEntities } from "./room.js";
import { closeAllSheets } from "./sheet.js";
import { openPickers, openRoutineSheets, openSheets, shared } from "./state.js";
import { ScenicZhaCard, areaCounts, changeShared, defaultRoomOrder, findZone, lastSetup, loadSetup, retryLoad, setRoomsHass, unwatchShared, watchShared, zoneDisplay, zoneHead } from "./store.js";
import { BADGE_BASE_CSS, FOCUS_CSS, HEAD_PEN_CSS, TACTILE_CSS, keepFocus, makeEditPenButton, navigateHa, scrollingAncestor, sortable } from "./ui.js";

class ScenicZhaApp extends ScenicZhaCard {
  _render() {
    clearTimeout(this._retryTimer);
    this._overviewSorter?.destroy();
    this._overviewSorter = null;
    this._tries = 0;
    this._token = null;
    this._setup = null;
    this._built = null;
    this._shown = undefined;
    this._cur = null;
    this._tiles = [];
    this._editing = false;
    this._detail = null;
    this._roomsAreasRef = null;
    this._roomsStateTracker = { _seen: null };
    this._roomsWatchIds = null;
    this._overviewScroll = null;
    this._scrollTarget = null;
    this._root.innerHTML = `
      <style>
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
        ${TACTILE_CSS}
        ${BADGE_BASE_CSS}
        ${FOCUS_CSS}
        ${EDIT_ROW_CSS}
        ${HEAD_PEN_CSS}
        .head { display: flex; align-items: center; gap: 6px; margin: 24px 0 10px; min-height: 28px; }
        .left > .head:first-child { margin-top: 0; }
        h2 { flex: 1; margin: 0; font-size: 12px; font-weight: 600; line-height: 18px; letter-spacing: 0.08em;
             text-transform: uppercase; color: var(--secondary-text-color); }
      </style>
      <div class="note" hidden></div>
      <div class="app" hidden><div class="left"></div><div class="right"><div class="col"></div></div></div>`;
    const $ = (sel) => this._root.querySelector(sel);
    this._el = { note: $(".note"), app: $(".app"), left: $(".left"), right: $(".right"), col: $(".col") };
    this._el.app.addEventListener("scenic-zha-open", (ev) => {
      ev.preventDefault();
      this._open(ev.detail.id);
    });
    this._el.col.addEventListener("scenic-zha-back", (ev) => {
      ev.stopPropagation();
      this._back();
    });
    // Touch events, not pointer events: a browser cancels the pointer when it
    // starts scrolling, but a touch still ends with touchend.
    this._el.right.addEventListener("touchstart", this._swipeStart, { passive: true });
    this._el.right.addEventListener("touchend", this._swipeEnd, { passive: true });
    this._el.right.addEventListener("touchcancel", () => (this._swipe = null), { passive: true });
    if (this._hass) this._load();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first && this._config) this._load();
    for (const child of [...(this._tiles || []), this._detail]) if (child) child.hass = hass;
    for (const picker of openPickers) picker.setHass(hass);
    for (const routine of openRoutineSheets) routine.hass = hass;
    this._maybeCheckRooms(hass);
  }

  _maybeCheckRooms(hass) {
    if (hass) setRoomsHass(hass);
    watchRoomEntities(this, hass, () => [...new Set(lastSetup.zones.flatMap((z) => [
      z.light_entity_id,
      ...(z.lamps ?? []).map((l) => l.entity_id),
      ...(z.plugs ?? []).map((p) => p.entity_id),
    ]).filter(Boolean))], Boolean(lastSetup));
  }

  _editEsc = (ev) => {
    if (ev.key === "Escape" && this._editing && !openSheets.size) {
      const hadFocus = Boolean(this._el.left?.contains(this._root?.activeElement));
      this._editing = false;
      this._renderOverview();
      if (hadFocus) this._el.left.querySelector(".head .pen")?.focus();
    }
  };

  connectedCallback() {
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
    if (!this._hass || !this._config) return;
    if (this._setup) watchShared(this._hass, this);
    else if (!this._token) this._load();
  }

  disconnectedCallback() {
    clearTimeout(this._retryTimer);
    this._token = null;
    this._overviewSorter?.destroy();
    this._overviewSorter = null;
    closeAllSheets();
    unwatchShared(this);
    this._ro?.disconnect();
    window.removeEventListener("popstate", this._pop);
    window.removeEventListener("keydown", this._editEsc);
  }

  _note(text = "", links = []) {
    const nodes = [];
    if (text) nodes.push(mk("div", { textContent: text }));
    if (links.length) {
      nodes.push(mk("div", { className: "note-links" }, ...links.map(([label, path]) => {
        const a = mk("a", { href: path, textContent: label });
        a.addEventListener("click", (ev) => { ev.preventDefault(); navigateHa(path); });
        return a;
      })));
    }
    this._el.note.replaceChildren(...nodes);
    this._el.note.hidden = !text;
    this._el.app.hidden = Boolean(text);
  }

  _load() {
    return retryLoad(this, (setup) => {
      if (!setup) return false;
      this._setup = setup;
      this._built = null;
      this._roomsWatchIds = null;
      this._roomsStateTracker = { _seen: null };
      if (this.isConnected !== false) watchShared(this._hass, this);
      this._build();
      return true;
    }, () => {
      const starting = this._hass.config?.state !== "RUNNING";
      this._note(
        starting ? "Scenic-ZHA is starting…" : "Scenic-ZHA isn't set up.",
        starting ? [] : [["Open Scenic-ZHA integration", "/config/integrations/integration/scenic_zha"]],
      );
    });
  }

  // Rooms are found automatically: when they change, checkRooms loads a fresh setup.
  _sharedChanged() {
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

  _build() {
    const zones = this._setup.zones || [];
    this._note(
      zones.length ? "" : "No rooms yet. Create a ZHA group or configure Scenic-ZHA to add rooms.",
      zones.length ? [] : [
        ["Configure ZHA groups", "/config/zha/groups"],
        ["Open Scenic-ZHA integration", "/config/integrations/integration/scenic_zha"],
      ],
    );
    const rooms = defaultRoomOrder(zones);
    const order = shared.data?.room_order;
    if (Array.isArray(order) && order.length) {
      const at = (z) => {
        const i = order.indexOf(String(z.zone_id));
        return i < 0 ? order.length : i;
      };
      rooms.sort((a, b) => at(a) - at(b));
    }
    const houses = zones.filter((z) => z.umbrella);
    const ordered = [...houses, ...rooms];
    if (this._cur && !ordered.some((z) => String(z.zone_id) === this._cur.id)) this._cur = null;
    const key = ordered.map((z) => z.zone_id).join();
    if (key === this._built) return;
    this._built = key;
    const counts = areaCounts(zones);
    this._tiles = ordered.map((zone) => {
      const tile = document.createElement("scenic-zha-room-tile");
      tile.toggleAttribute("house", Boolean(zone.umbrella));
      tile.setConfig(zoneHead(zone, zoneDisplay(zone, counts), zones));
      if (this._hass) tile.hass = this._hass;
      return tile;
    });
    this._order = ordered;
    this._renderOverview(houses.length);
    this._show();
  }

  _isAdmin() {
    return Boolean(this._hass?.user?.is_admin);
  }

  // Whole House first, then the Rooms heading (an admin gets inline Edit/Done) and the
  // rooms; every tile is one full-width row. Edit swaps in flat grip tiles so rooms
  // drag by their handle.
  _renderOverview(houseCount = this._houses) {
    this._houses = houseCount;
    const admin = this._isAdmin();
    const editing = admin && this._editing;
    let tiles = this._tiles;
    if (editing) {
      tiles = this._tiles.map((tile, i) => makeEditRow({
        id: this._order[i].zone_id,
        icon: tile._config.icon,
        name: tile._config.name,
        withHandle: i >= houseCount,
        focusable: i >= houseCount,
      }));
    }
    this._overviewSorter?.destroy();
    this._overviewSorter = null;
    const rooms = mk("div", { className: "rooms" }, ...tiles.slice(houseCount));
    if (editing) {
      this._overviewSorter = sortable(rooms, () => [...rooms.children], () => this._editing, (ids) => {
        const order = [...this._order.slice(0, houseCount).map((z) => String(z.zone_id)), ...ids];
        changeShared(this._hass, { type: "set_room_order", order }, (data) => { data.room_order = order; });
      }, { handle: ".handle" });
      this._overviewSorter.sync();
    }
    const head = mk("div", { className: "head" }, mk("h2", { textContent: "Rooms" }));
    if (admin) {
      const penBtn = makeEditPenButton(editing, { editLabel: "Edit order", doneLabel: "Done editing order" });
      penBtn.addEventListener("click", () => {
        const hadFocus = this._root?.activeElement === penBtn;
        this._toggleEdit();
        if (hadFocus) this._el.left.querySelector(".head .pen")?.focus();
      });
      head.append(penBtn);
    }
    // A room moved with the arrow keys re-renders the list: its new row keeps the focus.
    keepFocus(this, editing, ".left > .rooms", () => {
      this._el.left.replaceChildren(
        ...(houseCount ? [mk("div", { className: "house" }, ...tiles.slice(0, houseCount))] : []),
        head,
        rooms,
      );
      return rooms;
    });
  }

  _toggleEdit() {
    this._editing = !this._editing;
    this._renderOverview();
  }

  // What the right pane (or the phone's full screen) shows: the opened
  // page, or on desktop the first room until another is picked.
  _current() {
    const first = this._order?.[0];
    return this._cur || (this._two && first ? { kind: "room", id: String(first.zone_id) } : null);
  }

  // The open room's tile gets the outline, on desktop.
  _mark() {
    const cur = this._two && this._current();
    for (const tile of this._tiles) {
      tile.toggleAttribute("sel", Boolean(cur && cur.id === tile._config.zone_id));
    }
  }

  _show() {
    if (!this._setup || !this._el) return;
    const { app, left, right, col } = this._el;
    const cur = this._current();
    app.classList.toggle("two", Boolean(this._two));
    left.hidden = !this._two && Boolean(this._cur);
    right.hidden = !this._two && !this._cur;
    this._mark();
    const key = cur && `room:${cur.id}:${Boolean(this._two)}`;
    if (key === this._shown) return;
    this._shown = key;
    this._detail = null;
    col.replaceChildren();
    right.scrollTop = 0;
    if (cur) {
      const page = document.createElement("scenic-zha-room");
      page.setConfig({
        type: "custom:scenic-zha-room",
        zone_id: cur.id,
        back: !this._two,
      });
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
      const restore = () => { if (scroller) scroller.scrollTop = top; };
      restore();
      if (typeof requestAnimationFrame === "function") requestAnimationFrame(restore);
    }
  }

  // On a phone the room page gets its own history entry, so the system back gesture returns to the overview.
  _open(id) {
    if (!this._two) {
      const nextState = {
        ...history.state,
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

  _back() {
    if (!this._two && history.state?.scenicZha) {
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
  _swipeStart = (ev) => {
    const skip = ".strip[managing], input, textarea, select, ha-textfield, ha-select, .handle";
    this._swipe = null;
    if (ev.touches.length !== 1 || this._editing || document.querySelector("scenic-zha-sheet")) return;
    const path = ev.composedPath();
    if (path.some((n) => n.matches?.(skip))) return;
    if (path.find((n) => n.matches?.(".strip"))?.scrollLeft > 0) return;
    const t = ev.touches[0];
    this._swipe = { x: t.clientX, y: t.clientY, t: ev.timeStamp };
  };

  _swipeEnd = (ev) => {
    const s = this._swipe;
    this._swipe = null;
    const t = ev.changedTouches[0];
    if (!s || !t || ev.touches.length) return;
    const dx = t.clientX - s.x;
    if (dx < 72 || Math.abs(t.clientY - s.y) > dx / 2 || ev.timeStamp - s.t > 600) return;
    // The first back arrow that is shown (a hidden one has no box).
    const find = (root) => {
      for (const node of root.querySelectorAll("*")) {
        const hit = node.matches(".back") && node.getClientRects().length ? node : node.shadowRoot && find(node.shadowRoot);
        if (hit) return hit;
      }
      return null;
    };
    find(this._el.col)?.click();
  };

  // Handle Room -> Overview back navigation and close open sheets.
  _pop = () => {
    closeAllSheets();
    const st = history.state;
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

class ScenicZhaLightCard extends ScenicZhaCard {
  setConfig(config) {
    if (!config?.zone_id && !config?.entity) {
      throw new Error("Choose a Scenic-ZHA room or light entity");
    }
    clearTimeout(this._retryTimer);
    this._retryTimer = null;
    this._config = config;
    this._inner = null;
    this._token = null;
    this._tries = 0;
    this._build();
  }

  disconnectedCallback() {
    clearTimeout(this._retryTimer);
    this._retryTimer = null;
    this._token = null;
  }

  set hass(hass) {
    this._hass = hass;
    if (this._inner) this._inner.hass = hass;
    else if (!this._token) this._build();
  }

  getCardSize() {
    return 6;
  }

  _build() {
    return retryLoad(this, (setup) => {
      const zone = setup && findZone(setup, this._config);
      if (!zone) return false;
      this._inner = document.createElement("scenic-zha-room");
      this._inner.setConfig({ type: "custom:scenic-zha-room", zone_id: String(zone.zone_id), embedded: true });
      this._inner.hass = this._hass;
      this.replaceChildren(this._inner);
      return true;
    }, (setup) => {
      this.replaceChildren(mk("ha-card", {
        style: "padding: 16px;",
        textContent: setup ? "Scenic-ZHA room not found." : "Scenic-ZHA isn't set up.",
      }));
    });
  }

  static async getStubConfig(hass) {
    const setup = lastSetup || (hass ? await loadSetup(hass).catch(() => null) : null);
    if (setup?.zones?.length) {
      const zone = setup.zones.find((z) => !z.umbrella) || setup.zones[0];
      return { zone_id: String(zone.zone_id) };
    }
    const light = Object.keys(hass?.states || {}).find((id) => id.startsWith("light."));
    return { entity: light || "" };
  }

  static getConfigElement() {
    return document.createElement("scenic-zha-light-card-editor");
  }
}

class ScenicZhaLightCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._render();
  }

  disconnectedCallback() {
    clearTimeout(this._zoneRetryTimer);
    this._zoneRetryTimer = null;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._zonesLoaded && !this._loadingZones && !this._zoneRetryTimer && (this._zoneLoadTries || 0) < 3) {
      this._loadZones();
    }
    this._render();
  }

  async _loadZones() {
    if (!this._hass || this._loadingZones) return;
    this._loadingZones = true;
    const force = !this._refreshedOnce;
    this._refreshedOnce = true;
    try {
      const setup = await loadSetup(this._hass, force);
      this._zones = setup?.zones || [];
      this._zonesLoaded = true;
      this._zoneLoadTries = 0;
      this._render();
    } catch (err) {
      this._zonesLoaded = false;
      this._zoneLoadTries = (this._zoneLoadTries || 0) + 1;
      if (this._zoneLoadTries < 3) {
        this._zoneRetryTimer = setTimeout(() => {
          this._zoneRetryTimer = null;
          if (this.isConnected && !this._zonesLoaded && !this._loadingZones) this._loadZones();
        }, CARD_RETRY_S * 1000);
      }
    } finally {
      this._loadingZones = false;
    }
  }

  _schema() {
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

  _formData() {
    if (this._zones?.length) {
      const matched = findZone({ zones: this._zones }, this._config);
      return { zone_id: matched ? String(matched.zone_id) : (this._config.zone_id ?? "") };
    }
    return { entity: this._config.entity ?? "" };
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      const labels = { zone_id: "Room", entity: "Light" };
      this._form.computeLabel = (field) => labels[field.name] || field.name;
      this._form.addEventListener("value-changed", (ev) => {
        const value = ev.detail.value || {};
        const { zone_id: _zoneId, entity: _entity, ...rest } = this._config || {};
        const config = { ...rest, type: this._config.type };
        if (value.zone_id) config.zone_id = value.zone_id;
        else if (value.entity) config.entity = value.entity;
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    const schemaKey = this._zones?.length ? `zones:${this._zones.map((z) => z.zone_id).join(",")}` : "entity";
    if (this._schemaKey !== schemaKey) {
      this._schemaKey = schemaKey;
      this._form.schema = this._schema();
    }
    const data = this._formData();
    const dataKey = JSON.stringify(data);
    if (this._dataKey !== dataKey) {
      this._dataKey = dataKey;
      this._form.data = data;
    }
  }
}

export { ScenicZhaApp, ScenicZhaLightCard, ScenicZhaLightCardEditor };
