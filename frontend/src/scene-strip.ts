import { DOMAIN, haIcon, mk } from "./constants.ts";
import { sceneOrder, stripRows, stripSizes } from "./library.ts";
import { openSceneEditor } from "./scene-editor.ts";
import { confirmAction } from "./sheet.ts";
import { catchToast, roomSceneKeys, setScenes } from "./store.ts";
import { STRIP_CSS } from "./styles.ts";
import type { HomeAssistant, SceneEntry, SceneLayout, SceneTileConfig, SheetLike } from "./types.ts";
import { freeScroll, makeGripHandle, onActivate, sortable } from "./ui.ts";

export interface SceneTileElement extends HTMLElement {
  scene: SceneEntry;
  setConfig(config: SceneTileConfig): void;
  refreshShared?(): void;
  _marked?(): boolean;
}

export interface SceneStripHolder {
  _hass: HomeAssistant | null;
  isConnected: boolean;
  _card(config: SceneTileConfig): SceneTileElement;
  _forget(card: HTMLElement): void;
  _trackSheet?(sheet: SheetLike | null): void;
}

export interface SceneStripOptions {
  zoneId: string | number;
  roomName?: string;
  selectEntityId?: string | null;
  roomLight?: string | null;
  memberEntities?: string[] | null;
  dynamicSwitch?: string | null;
  admin?: boolean;
}

export interface StripGridElement extends HTMLDivElement {
  _syncScrollNav?: () => void;
}

interface StripTile {
  id: string;
  sceneJson: string;
  card: SceneTileElement;
  controls: HTMLElement[] | null;
}

interface SortableHandle {
  isDragging(): boolean;
  sync(): void;
  destroy(): void;
}

class SceneStrip {
  holder: SceneStripHolder;
  zoneId: string;
  roomName: string;
  selectEntityId: string | null;
  roomLight: string | null;
  memberEntities: string[] | null;
  dynamicSwitch: string | null;
  admin: boolean;
  tiles: StripTile[];
  editing: boolean;
  grid: StripGridElement;
  sorter: SortableHandle;
  _last: [SceneEntry[], SceneLayout | null | undefined] | null;
  _width: number | undefined;
  _memo: { map: Map<string, number>; key: string } | null;
  _restored: boolean;

  constructor(
    holder: SceneStripHolder,
    {
      zoneId,
      roomName = "",
      selectEntityId = null,
      roomLight = null,
      memberEntities = null,
      dynamicSwitch = null,
      admin = false,
    }: SceneStripOptions,
  ) {
    this.holder = holder;
    this.zoneId = String(zoneId);
    this.roomName = roomName;
    this.selectEntityId = selectEntityId;
    this.roomLight = roomLight;
    this.memberEntities = memberEntities;
    this.dynamicSwitch = dynamicSwitch;
    this.admin = admin;
    this.tiles = [];
    this.editing = false;
    this._last = null;
    this._width = undefined;
    this._memo = null;
    this._restored = false;
    this.grid = mk("div", { className: "strip" }) as StripGridElement;
    freeScroll(this.grid, { skip: () => this.editing });
    this.grid.addEventListener("scroll", () => {
      this._memo?.map.set(this._memo.key, this.grid.scrollLeft);
    });
    this.sorter = sortable(
      this.grid,
      () => [...this.grid.children] as HTMLElement[],
      () => this.editing,
      (order: string[]) => {
        if (this.holder._hass) setScenes(this.holder._hass, this.zoneId, { order });
      },
      {
        autoScroll: true,
        onDrop: () => {
          if (this._last) this.sync(...this._last);
        },
      },
    );
  }

  // Manage: each tile gets its edit/remove controls and drag grip.
  setEditing(on: boolean): void {
    this.editing = on;
    this.grid.toggleAttribute("managing", on);
    this.sorter.sync();
    if (this._last) this.sync(...this._last);
  }

  destroy(): void {
    this.sorter.destroy();
  }

  _controls(scene: SceneEntry): HTMLElement[] {
    const control = (cls: string, icon: string, label: string, fn: () => void | Promise<void>): HTMLButtonElement => {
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
        void openSceneEditor(hass, { zone_id: this.zoneId, name: this.roomName }, {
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
        catchToast(
          hass.callWS(
            saved
              ? { type: `${DOMAIN}/delete_captured_scene`, zone_id: this.zoneId, scene_key: scene.key }
              : {
                  type: `${DOMAIN}/set_zone_scenes`,
                  zone_id: this.zoneId,
                  scenes: roomSceneKeys(this.zoneId).filter((key: string) => key !== scene.key),
                },
          ),
        );
      }),
      makeGripHandle(),
    ];
  }

  // How many tiles show.
  get count(): number {
    return this.grid.children.length;
  }

  sync(zoneScenes: SceneEntry[] | null | undefined, layout?: SceneLayout | null): void {
    if (!Array.isArray(zoneScenes)) return;
    this._last = [zoneScenes, layout];
    if (this.sorter.isDragging()) return;
    const incoming = new Set(zoneScenes.map((s) => s.key));
    for (const tile of this.tiles.filter((t) => !incoming.has(t.id))) this.holder._forget(tile.card);
    const known = new Map(this.tiles.map((t) => [t.id, t]));
    this.tiles = zoneScenes.map((scene) => {
      const config: SceneTileConfig = {
        type: "custom:scenic-zha-scene-tile",
        zone_id: this.zoneId,
        scene,
        select_entity_id: this.selectEntityId,
        room_light: this.roomLight,
        ...(Array.isArray(this.memberEntities) && this.memberEntities.length
          ? { member_entities: this.memberEntities }
          : {}),
        dynamic_switch: this.dynamicSwitch,
        target: { kind: "room" },
      };
      const tile = known.get(scene.key);
      const sceneJson = JSON.stringify(scene);
      if (!tile) {
        const card = this.holder._card(config);
        card.dataset.id = scene.key;
        return { id: scene.key, sceneJson, card, controls: null };
      }
      if (sceneJson !== tile.sceneJson) {
        tile.sceneJson = sceneJson;
        tile.card.setConfig(config);
        tile.controls = null;
      }
      return tile;
    });
    const { order } = sceneOrder(
      this.tiles.map((t) => t.id),
      layout,
    );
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
    const shown = order.map((id) => cards.get(id)).filter((el): el is SceneTileElement => Boolean(el));
    if (shown.length !== this.count || shown.some((el, i) => el !== this.grid.children[i])) {
      this.grid.replaceChildren(...shown);
    }
    this.size();
  }

  // Tile size from the width the strip shows; rows capped at 2 (Hue-style).
  size(width: number | undefined = this._width): void {
    if (!(width !== undefined && width > 0)) return;
    this._width = width;
    const n = this.count;
    const rows = stripRows(n);
    const { cw, rh } = stripSizes(width);
    this.grid.style.setProperty("--rows", String(rows));
    this.grid.style.setProperty("--cw", `${cw}px`);
    this.grid.style.setProperty("--rh", `${rh}px`);
    this.grid.classList.toggle("scrolls", Math.ceil(n / rows) > 3);
    if (this._memo && !this._restored) this._restore();
    this.grid._syncScrollNav?.();
  }

  // The first time a strip shows, the running scene is scrolled into view;
  // after that it keeps its place (in `map`, under `key`).
  restoreScroll(map: Map<string, number>, key: string): void {
    this._memo = { map, key };
    this._restored = false;
    if (this._width) this._restore();
  }

  _restore(): void {
    const { grid } = this;
    if (!grid.isConnected || !this._memo) return;
    const { map, key } = this._memo;
    this._restored = true;
    if (map.has(key)) {
      grid.scrollLeft = map.get(key) ?? 0;
      return;
    }
    const run = ([...grid.children] as SceneTileElement[]).find((card) => card._marked?.());
    const first = grid.firstElementChild as HTMLElement | null;
    if (run && first && run.offsetLeft + run.offsetWidth > grid.clientWidth) {
      grid.scrollLeft = run.offsetLeft - first.offsetLeft;
    }
    map.set(key, grid.scrollLeft);
    grid._syncScrollNav?.();
  }
}

export { STRIP_CSS, SceneStrip };
