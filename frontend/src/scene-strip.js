import { DOMAIN, haIcon, mk } from "./constants.js";
import { sceneOrder, stripRows, stripSizes } from "./library.js";
import { openSceneEditor } from "./scene-editor.js";
import { confirmAction } from "./sheet.js";
import { catchToast, roomSceneKeys, setScenes } from "./store.js";
import { SNAV_CSS, freeScroll, makeGripHandle, onActivate, sortable } from "./ui.js";

const STRIP_CSS = `
  .strip { position: relative; display: grid; grid-auto-flow: column; grid-template-rows: repeat(var(--rows, 1), var(--rh, 120px));
           grid-auto-columns: var(--cw, 108px); gap: 10px; overflow-x: auto; overflow-y: hidden; margin: 0 calc(-1 * var(--pad));
           padding: 6px var(--pad) 10px; scrollbar-width: none; overscroll-behavior-x: contain; user-select: none; -webkit-user-select: none; }
  .strip::-webkit-scrollbar { display: none; }
  .strip.scrolls { cursor: grab; }
  .strip > * { min-width: 0; }
  .strip > .dragging { z-index: 5; }
  /* Manage: small round buttons sitting on the tile, in the card's colour. */
  .eb { position: absolute; z-index: 5; width: 28px; height: 28px; padding: 0; border: 0; border-radius: 50%; display: grid;
        place-items: center; --mdc-icon-size: 16px; cursor: pointer;
        background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color);
        box-shadow: 0 0 0 1px var(--divider-color), 0 1px 2px rgba(0, 0, 0, 0.14);
        -webkit-tap-highlight-color: transparent; transition: translate 80ms, box-shadow 120ms; }
  .eb:active { translate: 0 1px; box-shadow: 0 0 0 1px var(--divider-color), inset 0 1px 2px rgba(0, 0, 0, 0.2); }
  .rm { top: 5px; right: 5px; }
  .eb.pen { right: 5px; bottom: 5px; }
  .eb::before { content: ""; position: absolute; inset: -8px; border-radius: 50%; }
  .handle { position: absolute; z-index: 4; left: 7px; bottom: 7px; width: 24px; height: 24px; display: grid;
            place-items: center; color: var(--primary-text-color); opacity: 0.55; cursor: grab; }
  .handle svg { display: block; width: 16px; height: 16px; }
  .strip > .dragging .handle { cursor: grabbing; }
  .strip { -webkit-tap-highlight-color: transparent; }
  ${SNAV_CSS}`;

// Desktop-only left/right arrows mounted in a section header slot for an overflowing strip.

class SceneStrip {
  constructor(holder, { zoneId, roomName = "", selectEntityId = null, roomLight = null, memberEntities = null, dynamicSwitch = null, target = { kind: "room" }, admin = false }) {
    Object.assign(this, { holder, zoneId: String(zoneId), roomName, selectEntityId, roomLight, memberEntities, dynamicSwitch, target, admin });
    this.tiles = [];
    this.editing = false;
    this.grid = mk("div", { className: "strip" });
    freeScroll(this.grid, { skip: () => this.editing });
    this.grid.addEventListener("scroll", () => this._memo?.map.set(this._memo.key, this.grid.scrollLeft));
    this.sorter = sortable(
      this.grid,
      () => [...this.grid.children],
      () => this.editing,
      (order) => setScenes(this.holder._hass, this.zoneId, { order }),
      { autoScroll: true, onDrop: () => { if (this._last) this.sync(...this._last); } },
    );
  }

  // Manage: each tile gets its edit/remove controls and drag grip.
  setEditing(on) {
    this.editing = on;
    this.grid.toggleAttribute("managing", on);
    this.sorter.sync();
    if (this._last) this.sync(...this._last);
  }

  destroy() {
    this.sorter.destroy();
  }

  _controls(scene) {
    const control = (cls, icon, label, fn) => {
      const el = mk("button", { type: "button", className: `eb ${cls}`, title: label }, haIcon(`mdi:${icon}`));
      el.setAttribute("aria-label", label);
      onActivate(el, fn);
      return el;
    };
    const saved = scene.kind === "saved";
    return [
      control("pen", "pencil-outline", `Change ${scene.name || scene.key}`, () => {
        const hass = this.holder._hass;
        if (!hass) return;
        openSceneEditor(hass, { zone_id: this.zoneId, name: this.roomName }, {
          scene,
          onSheet: (sheet) => this.holder._trackSheet?.(sheet),
          isAlive: () => Boolean(this.holder.isConnected),
        });
      }),
      control("rm", "close", `${saved ? "Delete" : "Remove"} ${scene.name}`, async () => {
        const hass = this.holder._hass;
        if (!hass) return;
        const ask = saved ? `Delete ${scene.name}?` : `Remove ${scene.name} from ${this.roomName}?`;
        if (!(await confirmAction(ask, saved ? "Delete" : "Remove"))) return;
        // A saved scene belongs to this room alone, so it is deleted; the others leave the room.
        catchToast(hass.callWS(saved
          ? { type: `${DOMAIN}/delete_captured_scene`, zone_id: this.zoneId, scene_key: scene.key }
          : { type: `${DOMAIN}/set_zone_scenes`, zone_id: this.zoneId, scenes: roomSceneKeys(this.zoneId).filter((key) => key !== scene.key) },
        ));
      }),
      makeGripHandle(),
    ];
  }

  // How many tiles show.
  get count() {
    return this.grid.children.length;
  }

  sync(zoneScenes, layout) {
    if (!Array.isArray(zoneScenes)) return;
    this._last = [zoneScenes, layout];
    if (this.sorter.isDragging()) return;
    const incoming = new Set(zoneScenes.map((s) => s.key));
    for (const tile of this.tiles.filter((t) => !incoming.has(t.id))) this.holder._forget(tile.card);
    const known = new Map(this.tiles.map((t) => [t.id, t]));
    this.tiles = zoneScenes.map((scene) => {
      const config = {
        type: "custom:scenic-zha-scene-tile",
        zone_id: this.zoneId,
        scene,
        select_entity_id: this.selectEntityId,
        room_light: this.roomLight,
        ...(Array.isArray(this.memberEntities) && this.memberEntities.length ? { member_entities: this.memberEntities } : {}),
        dynamic_switch: this.dynamicSwitch,
        target: this.target,
      };
      const tile = known.get(scene.key);
      const sceneJson = JSON.stringify(scene);
      if (!tile) {
        const card = this.holder._card(config);
        card.dataset.id = scene.key;
        return { id: scene.key, config, sceneJson, card, controls: null };
      }
      if (sceneJson !== tile.sceneJson) {
        tile.config = config;
        tile.sceneJson = sceneJson;
        tile.card.setConfig(config);
        tile.controls = null;
      }
      return tile;
    });
    const { order } = sceneOrder(this.tiles.map((t) => t.id), layout);
    const cards = new Map(this.tiles.map((t) => [t.id, t.card]));
    for (const tile of this.tiles) {
      const { card } = tile;
      const wasEditing = card.hasAttribute("editing");
      card.toggleAttribute("editing", this.editing);
      if (wasEditing !== this.editing) card.refreshShared?.();
      if (this.editing) {
        if (!tile.controls) tile.controls = this._controls(card.scene);
        const ctrls = tile.controls;
        if (card.children.length !== ctrls.length || ctrls.some((el, i) => card.children[i] !== el)) {
          card.replaceChildren(...ctrls);
        }
      } else if (card.children.length) {
        card.replaceChildren();
      }
    }
    const shown = order.map((id) => cards.get(id));
    if (shown.length !== this.count || shown.some((el, i) => el !== this.grid.children[i])) {
      this.grid.replaceChildren(...shown);
    }
    this.size();
  }

  // Tile size from the width the strip shows; rows capped at 2 (Hue-style).
  size(width = this._width) {
    if (!(width > 0)) return;
    this._width = width;
    const n = this.count;
    const rows = stripRows(n);
    const { cw, rh } = stripSizes(width);
    this.grid.style.setProperty("--rows", rows);
    this.grid.style.setProperty("--cw", `${cw}px`);
    this.grid.style.setProperty("--rh", `${rh}px`);
    this.grid.classList.toggle("scrolls", Math.ceil(n / rows) > 3);
    if (this._memo && !this._restored) this._restore();
    this.grid._syncScrollNav?.();
  }

  // The first time a strip shows, the running scene is scrolled into view;
  // after that it keeps its place (in `map`, under `key`).
  restoreScroll(map, key) {
    this._memo = { map, key };
    this._restored = false;
    if (this._width) this._restore();
  }

  _restore() {
    const { grid } = this;
    if (!grid.isConnected) return;
    const { map, key } = this._memo;
    this._restored = true;
    if (map.has(key)) {
      grid.scrollLeft = map.get(key);
      return;
    }
    const run = [...grid.children].find((card) => card._marked?.());
    if (run && run.offsetLeft + run.offsetWidth > grid.clientWidth) grid.scrollLeft = run.offsetLeft - grid.firstElementChild.offsetLeft;
    map.set(key, grid.scrollLeft);
    grid._syncScrollNav?.();
  }
}

export { STRIP_CSS, SceneStrip };
