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
import { live } from "lit/directives/live.js";
import { repeat } from "lit/directives/repeat.js";
import { styleMap } from "lit/directives/style-map.js";
import {
  CT_MAX_KELVIN,
  CT_MIN_KELVIN,
  cloneColorTemp,
  colorTempFromScene,
  hex,
  kelvinToRgb,
  rgbOf,
  sceneBrightness,
  sceneRgbColors,
  shiftHue,
} from "./colors.ts";
import { DOMAIN } from "./constants.ts";
import { t, type TranslationKey } from "./i18n.ts";
import {
  DEFAULT_SMART_TRANSITION,
  DEFAULT_SPEED,
  DYNAMIC_SPEED_STEPS,
  EFFECT_SPEED_STEPS,
  cloneColourStop,
  defaultDynamicStops,
  defaultSmartSlots,
  defaultStaticColour,
  dynamicSpeedFromStep,
  effectColourPayload,
  effectSpeedFromStep,
  effectSpeedRange,
  filterEffectPresets,
  formatSlotTime,
  indexLibraryEffects,
  isBuiltinScene,
  isEffectPresetActive,
  isValidFixedSlotTime,
  nearestDynamicSpeedStep,
  nearestEffectSpeedStep,
  normalizeSmartSlot,
  paletteStopsFromScene,
  parseSlotTime,
  smartFixedMinGapSeconds,
  smartSlotNominalMinutes,
  smartSlotsFromScene,
  sortSmartSlots,
} from "./library.ts";
import { confirmAction, openSheet, sheetFooter, textButton } from "./sheet.ts";
import { shared } from "./state.ts";
import { activeZoneScene, errorText, findZone, lastSetup, roomSceneKeys, toast, waitForZoneScene } from "./store.ts";
import { CHIP_CSS, RANGE_SLIDER_CSS } from "./styles.ts";
import type {
  ColorTemperature,
  ColourStop,
  EffectBaseKey,
  EffectSceneEntry,
  HomeAssistant,
  LampEntry,
  RgbTuple,
  SceneEntry,
  SheetLike,
  SmartSceneSlot,
  SmartSolarSlot,
  SmartTimeSlot,
  WsSmartSlot,
  XyTuple,
} from "./types.ts";

export type EditorKind = "static" | "dynamic" | "smart" | "effect" | "saved";
export type EditorMode = "new" | "add" | "edit";
export type EditorScope = "zone" | "global";

export interface SceneEditorRoom {
  zone_id: string | number;
  name?: string;
}

export interface OpenSceneEditorOptions {
  scene?: SceneEntry | null;
  kind?: EditorKind | null;
  back?: (() => void) | null;
  mode?: EditorMode | null;
  library?: SceneEntry[] | { scenes?: SceneEntry[] } | null;
  onSheet?: ((sheet: SheetLike) => void) | null;
  isAlive?: (() => boolean) | null;
}

export interface EditorFooterRefs {
  buttons: HTMLButtonElement[];
  saveBtn: HTMLButtonElement;
  resetBtn?: HTMLButtonElement | null;
}

export interface SceneEditorFormState {
  name: string;
  colours: ColourStop[];
  speed: number;
  slots: SmartSceneSlot[];
  transition: number;
  base: EffectBaseKey;
  bri: number;
}

export interface EffectEditorState {
  white: boolean;
  kelvin: number;
  rgb: RgbTuple | null;
  xy: XyTuple | null;
}

interface SlotRowState {
  id: number;
  slot: SmartSceneSlot;
  timeText: string;
  offsetText: string;
}

interface RangeSliderTemplateOptions {
  min: number;
  max: number;
  step: number;
  value: number;
  ariaLabel: string;
  disabled?: boolean;
  ticks?: number;
  onInput: (value: number) => void;
}

type PreviewMessage = {
  type: string;
  zone_id: string;
  [key: string]: unknown;
};

let pendingEditorOpen: object | null = null;

const NEW_TITLE_KEYS: Record<EditorKind, TranslationKey> = {
  dynamic: "editor_new_dynamic",
  static: "editor_new_static",
  smart: "editor_new_smart",
  effect: "editor_new_effect",
  saved: "editor_new_saved",
};

/**
 * Modal editor sheet element for creating, adding, editing, and previewing static,
 * dynamic, effect, saved, and 24hr scenes across room or global scope.
 */
class ScenicZhaSceneEditor extends LitElement {
  static override properties: PropertyDeclarations = {
    scope: { state: true },
    busy: { state: true },
    _rev: { state: true },
  };

  static override styles: CSSResultGroup = [
    CHIP_CSS,
    RANGE_SLIDER_CSS,
    css`
      :host { display: block; }
      [hidden] { display: none !important; }
      .f { display: flex; flex-direction: column; gap: 12px; padding: 8px 24px 12px; }
      .r { display: flex; align-items: center; gap: 10px; min-height: 40px; font-size: 14px; }
      .r > span:first-child { flex: none; width: 84px; color: var(--secondary-text-color); }
      .r-lbl { display: flex; flex-direction: column; gap: 1px; line-height: 1.2; }
      .r-sub { font-size: 11.5px; opacity: 0.72; }
      .presets { flex: 1; display: flex; flex-wrap: wrap; gap: 6px; min-width: 0;
                 --chip-h: 30px; --chip-pad: 4px 12px; --chip-r: 15px; --chip-w: 400; --chip-on-bg: transparent; }
      input, select { font: inherit; font-size: 14px; color: var(--primary-text-color); background: transparent; box-sizing: border-box;
                      min-width: 0; padding: 8px 10px; border: 1px solid var(--divider-color); border-radius: 8px; }
      select option { background: var(--card-background-color); }
      @media (pointer: coarse) { input:not([type="range"]):not([type="color"]), select { font-size: 16px; } }
      input[type="color"] { flex: none; width: 40px; height: 36px; padding: 2px; cursor: pointer; }
      .grow { flex: 1; }
      .stops { flex: 1; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; min-width: 0; }
      .stop-wrap { position: relative; display: inline-flex; padding: 2px; border-radius: 10px; border: 2px solid transparent; cursor: pointer; }
      .stop-wrap[data-active="true"] { border-color: var(--primary-color); }
      .stop-btn { width: 32px; height: 32px; padding: 0; border: 1px solid var(--divider-color); border-radius: 8px; background: none;
                  color: var(--primary-text-color); font: inherit; font-size: 18px; line-height: 1; cursor: pointer;
                  display: grid; place-items: center; }
      .stop-btn:disabled { opacity: 0.35; cursor: default; }
      .val-lbl { flex: none; min-width: 56px; text-align: right; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
      .slots { display: flex; flex-direction: column; gap: 12px; }
      .slot { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
      .slot .sc { flex: 1 1 130px; }
      .slot input[type="number"] { width: 72px; }
      .slot button { border: 0; background: none; padding: 4px; cursor: pointer; color: var(--secondary-text-color); }
      .seg { flex: 1; display: grid; grid-template-columns: 1fr 1fr; gap: 4px; padding: 3px;
             border-radius: 10px; background: var(--secondary-background-color); border: 1px solid var(--divider-color); }
      .seg-btn { border: 0; border-radius: 7px; padding: 6px 10px; font: inherit; font-size: 13px; font-weight: 500;
                 background: transparent; color: var(--secondary-text-color); cursor: pointer; }
      .seg-btn[aria-checked="true"] { background: var(--card-background-color); color: var(--primary-text-color);
                                      box-shadow: 0 1px 2px rgba(0, 0, 0, 0.16); }
      .txt-btn { border: 0; background: none; font: inherit; font-weight: 500; font-size: 14px; padding: 8px 12px;
                 border-radius: 18px; cursor: pointer; color: var(--primary-color); }
      input:disabled { opacity: 0.6; cursor: default; }
      .presets .chip:disabled { opacity: 0.72; cursor: default; }
    `,
  ];

  declare scope: EditorScope;
  declare busy: boolean;
  declare _rev: number;

  hass!: HomeAssistant;
  zid: string;
  scene: SceneEntry | null;
  back: (() => void) | null;
  own: boolean;
  mode: EditorMode;
  isBuiltinEdit: boolean;
  defaultName: string;
  _zoneName: string;
  _hasAnyOverride: boolean;
  hasLights: boolean;
  zoneLamps: LampEntry[];
  excludedLights: Set<string>;
  selectEntityId: string | null;
  hasColor: boolean;
  ctMin: number;
  ctMax: number;
  hasCt: boolean;
  lib: SceneEntry[];
  _initialLib: SceneEntry[];
  _initialSig: string | null;
  onSheet: ((sheet: SheetLike) => void) | null;
  isAlive: (() => boolean) | null;
  previewed: boolean;
  previewPromise: Promise<unknown> | null;
  tried: string | null;
  timer: ReturnType<typeof setTimeout> | null;
  buttons: HTMLButtonElement[];
  saveBtn: HTMLButtonElement | null;
  resetBtn: HTMLButtonElement | null;
  sheet: SheetLike | null;
  _prepared: boolean;
  selectedStop: number;
  _savedOrDeleted: boolean;
  _cancelledViaBtn: boolean;
  kind: EditorKind;
  f: SceneEditorFormState;
  ct: ColorTemperature | null;
  fx: EffectEditorState;
  bases: Map<string, EffectSceneEntry> | null;
  presetsByBase: Map<string, EffectSceneEntry[]> | null;
  options: Array<[string, string]>;
  sheetTitle: string;
  saveLabel: string;
  private _slotRows: SlotRowState[];
  private _nextSlotId: number;
  private _slotVisualOrder: boolean;

  constructor() {
    super();
    this.scope = "zone";
    this.busy = false;
    this._rev = 0;
    this.zid = "";
    this.scene = null;
    this.back = null;
    this.own = false;
    this.mode = "new";
    this.isBuiltinEdit = false;
    this.defaultName = "";
    this._zoneName = "";
    this._hasAnyOverride = false;
    this.hasLights = false;
    this.zoneLamps = [];
    this.excludedLights = new Set();
    this.selectEntityId = null;
    this.hasColor = true;
    this.ctMin = CT_MIN_KELVIN;
    this.ctMax = CT_MAX_KELVIN;
    this.hasCt = false;
    this.lib = [];
    this._initialLib = [];
    this._initialSig = null;
    this.onSheet = null;
    this.isAlive = null;
    this.previewed = false;
    this.previewPromise = null;
    this.tried = null;
    this.timer = null;
    this.buttons = [];
    this.saveBtn = null;
    this.resetBtn = null;
    this.sheet = null;
    this._prepared = false;
    this.selectedStop = 0;
    this._savedOrDeleted = false;
    this._cancelledViaBtn = false;
    this.kind = "dynamic";
    this.f = {
      name: "",
      colours: [],
      speed: DEFAULT_SPEED,
      slots: [],
      transition: DEFAULT_SMART_TRANSITION,
      base: "candle",
      bri: 100,
    };
    this.ct = null;
    this.fx = { white: false, kelvin: 2700, rgb: [255, 170, 90], xy: null };
    this.bases = null;
    this.presetsByBase = null;
    this.options = [];
    this.sheetTitle = "";
    this.saveLabel = "Save";
    this._slotRows = [];
    this._nextSlotId = 1;
    this._slotVisualOrder = false;
  }

  private _touch(): void {
    this._rev += 1;
  }

  private _smartMaxTransition(): number {
    const gap = smartFixedMinGapSeconds(this.f.slots);
    return gap == null ? 1800 : Math.min(1800, Math.max(0, gap - 1));
  }

  private _clampSmartTransition(): void {
    const maxSec = this._smartMaxTransition();
    this.f.transition = Math.max(0, Math.min(maxSec, Math.round(Number(this.f.transition) || 0)));
  }

  private _initSlotRows(slots: SmartSceneSlot[]): void {
    sortSmartSlots(slots);
    this._slotVisualOrder = false;
    this._slotRows = slots.map((slot) => ({
      id: this._nextSlotId++,
      slot,
      timeText: slot.kind === "time" ? formatSlotTime(slot.hour, slot.minute) : "",
      offsetText: slot.kind === "time" ? "" : String(slot.offset_minutes),
    }));
  }

  private _syncSlotRowsOrder(): void {
    sortSmartSlots(this.f.slots);
    this._slotRows.sort((a, b) => this.f.slots.indexOf(a.slot) - this.f.slots.indexOf(b.slot));
    this._slotVisualOrder = false;
  }

  configure(
    hass: HomeAssistant,
    room: SceneEditorRoom,
    scene: SceneEntry | null = null,
    kind: EditorKind | null = null,
    back: (() => void) | null = null,
    opts: Omit<OpenSceneEditorOptions, "scene" | "kind" | "back"> = {},
  ): void {
    const zid = String(room.zone_id);
    const zone = findZone(lastSetup, { zone_id: zid });
    const own = Boolean(scene && (scene.source === "custom" || scene.kind === "saved"));
    const mode: EditorMode = opts.mode || (scene ? "edit" : "new");
    const isBuiltinEdit = Boolean(isBuiltinScene(scene) && (mode === "add" || mode === "edit"));
    const defaultName = scene?.default_name || scene?.name || scene?.key || "";
    const zoneName = scene?.name || scene?.key || "";
    const scope: EditorScope = isBuiltinEdit && !scene?.customized && scene?.global_customized ? "global" : "zone";
    const hasAnyOverride = Boolean(isBuiltinEdit && (scene?.customized || scene?.global_customized));
    const rawLib = opts.library;
    const initialLib: SceneEntry[] = Array.isArray(rawLib)
      ? rawLib
      : Array.isArray(rawLib?.scenes)
        ? rawLib.scenes
        : [];
    const zoneLamps = Array.isArray(zone?.lamps) ? zone.lamps : [];
    const validIds = new Set(zoneLamps.map((l) => l.entity_id));
    const rawExcluded = Array.isArray(scene?.excluded_lights)
      ? scene.excluded_lights.filter((id) => validIds.has(id))
      : [];

    this.hass = hass;
    this.zid = zid;
    this.scene = scene;
    this.back = back;
    this.own = own;
    this.mode = mode;
    this.isBuiltinEdit = isBuiltinEdit;
    this.defaultName = defaultName;
    this._zoneName = zoneName;
    this.scope = scope;
    this._hasAnyOverride = hasAnyOverride;
    this.hasLights = Boolean(zoneLamps.length || zone?.light_entity_id);
    this.zoneLamps = zoneLamps;
    this.excludedLights = new Set(rawExcluded.length < zoneLamps.length ? rawExcluded : []);
    this.selectEntityId = zone?.select_entity_id || null;
    this.hasColor = zone ? Boolean(zone.has_color) : true;
    this.ctMin = zone?.ct_min_kelvin ?? CT_MIN_KELVIN;
    this.ctMax = zone?.ct_max_kelvin ?? CT_MAX_KELVIN;
    this.hasCt = zone?.ct_min_kelvin != null && zone?.ct_max_kelvin != null;
    this.lib = initialLib;
    this._initialLib = initialLib;
    this._initialSig = null;
    this.onSheet = opts.onSheet || null;
    this.isAlive = opts.isAlive || null;
    this.busy = false;
    this.previewed = false;
    this.previewPromise = null;
    this.tried = null;
    this.timer = null;
    this.selectedStop = 0;
    this._savedOrDeleted = false;
    this._cancelledViaBtn = false;
    this._slotRows = [];
    this._slotVisualOrder = false;

    const stops = scene ? paletteStopsFromScene(scene) : [];
    const resolvedKind: EditorKind = !scene
      ? (kind ?? "dynamic")
      : scene.kind === "effect"
        ? "effect"
        : scene.kind === "saved" || scene.kind === "smart"
          ? scene.kind
          : scene.kind === "standard" || stops.length <= 1
            ? "static"
            : "dynamic";
    this.kind = resolvedKind;
    const name = scene?.name || scene?.key || "";
    this.f = {
      name,
      colours: [],
      speed: DEFAULT_SPEED,
      slots: [],
      transition: DEFAULT_SMART_TRANSITION,
      base: "candle",
      bri: 100,
    };
    this.sheetTitle = mode === "new"
      ? t(NEW_TITLE_KEYS[resolvedKind], hass)
      : mode === "add"
        ? t("editor_add_name", hass, { name })
        : t("editor_change_name", hass, { name });
    this.saveLabel = mode === "add" ? t("common_add", hass) : t("common_save", hass);
    if (this.kind === "static" || this.kind === "dynamic") {
      this.f.colours = scene
        ? stops.slice(0, this.kind === "static" ? 1 : 9)
        : this.kind === "static"
          ? [defaultStaticColour()]
          : defaultDynamicStops();
      // Preserve untouched off-step defaults; only overwrite inside the speed slider's oninput.
      const sceneSpeed = scene && "speed" in scene ? scene.speed : undefined;
      this.f.speed = typeof sceneSpeed === "number" ? Math.min(1, Math.max(0, sceneSpeed)) : DEFAULT_SPEED;
      this.ct = colorTempFromScene(scene);
      if (!scene && this.kind === "static" && !this.hasColor && this.hasCt) {
        const k = Math.min(this.ctMax, Math.max(this.ctMin, 2700));
        this.ct = { kelvin: k, brightness: 75 };
        this.f.colours[0] = { rgb: kelvinToRgb(k) ?? [255, 178, 94], brightness: 75 };
      }
      this.selectedStop = Math.max(0, Math.min(this.f.colours.length - 1, this.selectedStop));
    }
    if (this.kind === "smart") {
      this.f.slots = scene ? smartSlotsFromScene(scene) : defaultSmartSlots();
      this._initSlotRows(this.f.slots);
      const transition = scene && "transition" in scene ? scene.transition : undefined;
      this.f.transition =
        typeof transition === "number" ? Math.max(0, Math.min(1800, Math.round(transition))) : DEFAULT_SMART_TRANSITION;
      this._clampSmartTransition();
    }
    if (this.kind === "effect" && initialLib.length) this._initEffect();
    this._initialSig = this._stateSignature();
    this._touch();
  }

  bindFooter({ buttons, saveBtn, resetBtn = null }: EditorFooterRefs): void {
    this.buttons = buttons;
    this.saveBtn = saveBtn;
    this.resetBtn = resetBtn;
    this.sync();
  }

  async prepare(): Promise<boolean> {
    if (this._prepared) return false;
    this._prepared = true;
    const token = (pendingEditorOpen = {});
    const { kind } = this;
    if (kind === "smart" || kind === "effect") {
      if (!this._initialLib.length) {
        try {
          const res = await this.hass.callWS({ type: `${DOMAIN}/library`, zone_id: this.zid });
          if (pendingEditorOpen !== token) return false;
          this.lib = res?.scenes ?? [];
        } catch (err) {
          if (pendingEditorOpen === token) {
            pendingEditorOpen = null;
            toast(errorText(err, this.hass));
          }
          return false;
        }
      }
    }
    if (pendingEditorOpen !== token) return false;
    pendingEditorOpen = null;
    if (this.isAlive && !this.isAlive()) return false;
    if (kind === "smart") {
      const byKey = new Map<string, SceneEntry>();
      for (const sc of [...this.lib, ...(shared.data?.zone_scenes?.[this.zid] ?? [])]) {
        if ((sc.kind === "standard" || sc.kind === "palette") && !byKey.has(sc.key)) byKey.set(sc.key, sc);
      }
      this.options = [...byKey.values()].map((sc): [string, string] => [sc.key, sc.name || sc.key]);
    }
    if (kind === "effect") this._initEffect();
    this._initialSig = this._stateSignature();
    this._touch();
    return true;
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    if (this.timer !== null) {
      clearTimeout(this.timer);
      this.timer = null;
    }
  }

  protected override updated(_changed: PropertyValues): void {
    this.sync();
  }

  _excludedLightsPayload(): { excluded_lights?: string[] } {
    if (this.zoneLamps.length <= 1 || (this.isBuiltinEdit && this.scope === "global")) return {};
    return { excluded_lights: [...this.excludedLights].sort() };
  }

  _stateSignature(): string {
    const { kind, f } = this;
    const excluded = [...this.excludedLights].sort();
    if (kind === "static" || kind === "dynamic") {
      return JSON.stringify({ name: f.name.trim(), colours: f.colours, speed: f.speed, ct: this.ct, excluded });
    }
    if (kind === "effect") {
      return JSON.stringify({ name: f.name.trim(), base: f.base, bri: f.bri, speed: f.speed, fx: this.fx, excluded });
    }
    if (kind === "smart") {
      return JSON.stringify({ name: f.name.trim(), slots: f.slots, transition: f.transition, excluded });
    }
    return JSON.stringify({ name: f.name.trim(), excluded });
  }

  _isDirty(): boolean {
    return this._initialSig != null && this._stateSignature() !== this._initialSig;
  }

  _initEffect(): void {
    const { f, scene: s } = this;
    const effectPresets = s?.kind === "effect" && Array.isArray(s.presets) ? s.presets : [];
    const sourceList: SceneEntry[] = [...this.lib, ...effectPresets];
    const { basesByKey, presetsByBase } = indexLibraryEffects(sourceList);
    this.bases = basesByKey;
    this.presetsByBase = presetsByBase;
    const baseFromScene = s?.kind === "effect" ? s.base : undefined;
    f.base = (baseFromScene || ([...basesByKey.keys()][0] ?? "candle")) as EffectBaseKey;
    f.bri = 100;
    this._applyEffectSource(s ?? basesByKey.get(f.base) ?? null);
    const sceneSpeed = s?.kind === "effect" && typeof s.speed === "number" ? s.speed : undefined;
    f.speed = typeof sceneSpeed === "number" ? Math.min(1, Math.max(0, sceneSpeed)) : this.range().def;
  }

  _applyEffectSource(src: SceneEntry | null | undefined, fallbackRgb: RgbTuple = [255, 170, 90]): void {
    const { f } = this;
    const ct = colorTempFromScene(src ?? null);
    const rgb = src ? sceneRgbColors(src)[0] : undefined;
    const xy = src && "xy_colors" in src ? src.xy_colors?.[0] : undefined;
    const bri = src ? Number(sceneBrightness(src)[0]) : Number.NaN;
    const ctOnlyCandleDefault = !this.hasColor && this.hasCt && !ct && f.base === "candle";
    const useWhite = !ctOnlyCandleDefault && (Boolean(ct) || (!this.hasColor && this.hasCt));
    const fallbackKelvin = f.base === "candle" ? 2000 : 2700;
    const kelvin = ct
      ? Math.min(this.ctMax, Math.max(this.ctMin, Math.round(ct.kelvin)))
      : Math.min(this.ctMax, Math.max(this.ctMin, fallbackKelvin));
    const nextRgb: RgbTuple | null = ctOnlyCandleDefault
      ? null
      : Array.isArray(rgb) && rgb.length >= 3
        ? [
            Math.max(0, Math.min(255, Math.round(Number(rgb[0]) || 0))),
            Math.max(0, Math.min(255, Math.round(Number(rgb[1]) || 0))),
            Math.max(0, Math.min(255, Math.round(Number(rgb[2]) || 0))),
          ]
        : useWhite
          ? (kelvinToRgb(kelvin) ?? [...fallbackRgb])
          : [...fallbackRgb];
    const baseXy = this.bases?.get(f.base)?.xy_colors?.[0];
    const defaultXy: XyTuple | null =
      Array.isArray(xy) && xy.length === 2
        ? [xy[0], xy[1]]
        : Array.isArray(baseXy) && baseXy.length === 2
          ? [baseXy[0], baseXy[1]]
          : null;
    this.fx = {
      white: useWhite,
      kelvin,
      rgb: useWhite && ct ? (kelvinToRgb(kelvin) ?? nextRgb) : nextRgb,
      xy: ctOnlyCandleDefault ? defaultXy : !useWhite && Array.isArray(xy) && xy.length === 2 ? [xy[0], xy[1]] : null,
    };
    if (Number.isFinite(bri) && bri >= 1) f.bri = Math.min(100, Math.round(bri));
  }

  _isPresetActive(p: EffectSceneEntry): boolean {
    return isEffectPresetActive(p, this.fx, { hasColor: this.hasColor, base: this.f.base });
  }

  range(): { min: number; max: number; def: number } {
    const fallback = this.scene?.kind === "effect" ? this.scene : null;
    return effectSpeedRange(this.bases?.get(this.f.base) ?? fallback);
  }

  colourPayload(): { kelvin?: number; xy?: XyTuple; rgb?: RgbTuple } {
    return effectColourPayload(this.fx);
  }

  previewMessage(): PreviewMessage | null {
    const { kind, f, zid } = this;
    if (kind === "static" || kind === "dynamic") {
      return {
        type: `${DOMAIN}/preview_palette`,
        zone_id: zid,
        colors: f.colours.map(cloneColourStop),
        color_temperature: cloneColorTemp(this.ct),
        ...this._excludedLightsPayload(),
      };
    }
    if (kind === "effect") {
      return {
        type: `${DOMAIN}/preview_effect`,
        zone_id: zid,
        base: f.base,
        brightness: f.bri,
        speed: f.speed,
        ...this.colourPayload(),
        ...this._excludedLightsPayload(),
      };
    }
    return null;
  }

  queuePreview(): void {
    const msg = this.hasLights ? this.previewMessage() : null;
    if (!msg) return;
    const key = JSON.stringify(msg);
    if (key === this.tried) return;
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      this.timer = null;
      this.tried = key;
      this.previewed = true;
      const p = Promise.resolve(this.hass.callWS(msg))
        .catch((err) => toast(errorText(err, this.hass)))
        .finally(() => {
          if (this.previewPromise === p) this.previewPromise = null;
        });
      this.previewPromise = p;
    }, 300);
  }

  async endPreview(restore: boolean): Promise<void> {
    if (this.timer !== null) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    const pending = this.previewPromise;
    this.previewPromise = null;
    if (pending) await pending;
    if (!this.previewed) return;
    this.previewed = false;
    await Promise.resolve(this.hass.callWS({ type: `${DOMAIN}/end_preview`, zone_id: this.zid, restore })).catch((err) =>
      toast(errorText(err, this.hass)),
    );
  }

  sync(): void {
    for (const b of this.buttons) b.disabled = this.busy;
    if (this.saveBtn) {
      this.saveBtn.disabled = this.busy || (this.scope !== "global" && !this.f.name.trim());
    }
    if (this.resetBtn) {
      const canReset =
        this.scope === "global"
          ? Boolean(this.scene?.global_customized)
          : Boolean(this.scene?.customized);
      this.resetBtn.hidden = !canReset;
      this.resetBtn.textContent = t(this.scope === "global" ? "editor_reset_to_builtin" : "common_reset", this.hass);
    }
  }

  private _renderRangeSlider({
    min,
    max,
    step,
    value,
    ariaLabel,
    disabled = false,
    ticks = 0,
    onInput,
  }: RangeSliderTemplateOptions): TemplateResult {
    const span = max - min;
    const frac = span > 0 ? Math.max(0, Math.min(1, (Number(value) - min) / span)) : 0;
    const activeIdx = ticks >= 2 ? Math.round(frac * (ticks - 1)) : -1;
    return html`
      <span
        class=${ticks >= 2 ? "rng stepped" : "rng"}
        style=${styleMap({ "--frac": String(frac) })}
        data-empty=${String(span <= 0 || frac <= 0)}
        data-full=${String(span > 0 && frac >= 1)}
        data-disabled=${String(Boolean(disabled))}
      >
        <span class="rng-track" aria-hidden="true">
          <span class="rng-fill"></span>
          ${ticks >= 2
            ? html`<span class="rng-ticks">
                ${Array.from(
                  { length: ticks },
                  (_, i) => html`
                    <span
                      class="rng-tick"
                      style=${styleMap({ left: `${(i / (ticks - 1)) * 100}%` })}
                      data-step=${String(i + 1)}
                      data-passed=${String(i < activeIdx)}
                      data-current=${String(i === activeIdx)}
                    ></span>
                  `,
                )}
              </span>`
            : nothing}
        </span>
        <input
          type="range"
          min=${String(min)}
          max=${String(max)}
          step=${String(step)}
          .value=${live(String(value))}
          aria-label=${ariaLabel}
          ?disabled=${disabled}
          @input=${(e: Event) => {
            onInput(Number((e.target as HTMLInputElement).value));
          }}
        />
      </span>
    `;
  }

  private _renderWhiteRow(initialK: number | undefined, onChange: (k: number) => void): TemplateResult {
    const clampedK = Math.min(this.ctMax, Math.max(this.ctMin, Math.round(initialK ?? 2700)));
    return html`
      <label class="r">
        <span>${t("editor_white", this.hass)}</span>
        ${this._renderRangeSlider({
          min: this.ctMin,
          max: this.ctMax,
          step: 100,
          value: clampedK,
          ariaLabel: t("editor_white_temp", this.hass),
          onInput: (k: number) => {
            onChange(k);
            this._touch();
            this.queuePreview();
          },
        })}
        <span class="val-lbl">${clampedK} K</span>
      </label>
    `;
  }

  private _renderSelect(
    items: ReadonlyArray<readonly [string, string]>,
    value: string,
    onChange: (val: string) => void,
    className = "",
  ): TemplateResult {
    return html`
      <select
        class=${className || nothing}
        .value=${live(value)}
        @change=${(e: Event) => onChange((e.target as HTMLSelectElement).value)}
      >
        ${items.map(([v, label]) => html`<option value=${v} ?selected=${v === value}>${label}</option>`)}
      </select>
    `;
  }

  private _renderScopeRow(): TemplateResult | typeof nothing {
    if (!this.isBuiltinEdit) return nothing;
    const scopeOptions: ReadonlyArray<readonly [EditorScope, string]> = [
      ["zone", t("editor_this_room", this.hass)],
      ["global", t("editor_all_rooms", this.hass)],
    ];
    const appliesToLabel = t("editor_applies_to", this.hass);
    return html`
      <div class="r">
        <span>${appliesToLabel}</span>
        <div class="seg" role="radiogroup" aria-label=${appliesToLabel}>
          ${scopeOptions.map(
            ([val, label]) => html`
              <button
                type="button"
                class="seg-btn"
                role="radio"
                aria-checked=${String(this.scope === val)}
                @click=${() => {
                  if (this.scope === val) return;
                  if (val === "global") {
                    this._zoneName = this.f.name;
                    this.f.name = this.defaultName;
                  } else {
                    this.f.name = this._zoneName;
                  }
                  this.scope = val;
                  this.queuePreview();
                }}
              >
                ${label}
              </button>
            `,
          )}
        </div>
      </div>
    `;
  }

  private _renderLightsRow(isGlobal: boolean): TemplateResult | typeof nothing {
    if (this.zoneLamps.length <= 1 || isGlobal) return nothing;
    const includedCount = this.zoneLamps.filter((l) => !this.excludedLights.has(l.entity_id)).length;
    return html`
      <div class="r">
        <span>${t("editor_lights", this.hass)}</span>
        <div class="presets">
          ${this.zoneLamps.map((lamp) => {
            const included = !this.excludedLights.has(lamp.entity_id);
            const locked = included && includedCount <= 1;
            return html`
              <button
                type="button"
                class="chip"
                aria-pressed=${String(included)}
                ?disabled=${locked}
                @click=${() => {
                  if (included) {
                    if (includedCount <= 1) return;
                    this.excludedLights.add(lamp.entity_id);
                  } else {
                    this.excludedLights.delete(lamp.entity_id);
                  }
                  this._touch();
                  this.queuePreview();
                }}
              >
                ${lamp.name || lamp.entity_id}
              </button>
            `;
          })}
        </div>
      </div>
    `;
  }

  private _renderPaletteRows(): TemplateResult {
    const { f, kind } = this;
    const showColor = kind === "dynamic" || this.hasColor;
    const activeIdx = Math.max(0, Math.min(f.colours.length - 1, this.selectedStop));
    const activeStop = f.colours[activeIdx];
    const stepCount = DYNAMIC_SPEED_STEPS.length;
    const currentStep = nearestDynamicSpeedStep(f.speed);

    return html`
      ${showColor
        ? kind === "dynamic"
          ? html`
              <div class="r">
                <span>${t(f.colours.length > 1 ? "editor_colours" : "editor_colour", this.hass)}</span>
                <div class="stops">
                  ${f.colours.map((c, i) => {
                    const label = t("editor_colour_n", this.hass, { n: i + 1 });
                    return html`
                      <span
                        class="stop-wrap"
                        data-active=${String(i === activeIdx)}
                        @click=${() => {
                          if (this.selectedStop !== i) {
                            this.selectedStop = i;
                            this._touch();
                          }
                        }}
                      >
                        <input
                          type="color"
                          .value=${live(hex(c.rgb))}
                          aria-label=${label}
                          @focus=${() => {
                            if (this.selectedStop !== i) {
                              this.selectedStop = i;
                              this._touch();
                            }
                          }}
                          @input=${(e: Event) => {
                            c.rgb = rgbOf((e.target as HTMLInputElement).value);
                            delete c.xy;
                            this.ct = null;
                            if (this.selectedStop !== i) this.selectedStop = i;
                            this._touch();
                            this.queuePreview();
                          }}
                        />
                      </span>
                    `;
                  })}
                  <button
                    type="button"
                    class="stop-btn"
                    title=${t("editor_remove_selected_stop", this.hass)}
                    aria-label=${t("editor_remove_selected_colour_stop", this.hass)}
                    ?disabled=${f.colours.length <= 1}
                    @click=${() => {
                      if (f.colours.length <= 1) return;
                      f.colours.splice(activeIdx, 1);
                      this.selectedStop = Math.max(0, Math.min(f.colours.length - 1, activeIdx));
                      this.ct = null;
                      this._touch();
                      this.queuePreview();
                    }}
                  >
                    −
                  </button>
                  <button
                    type="button"
                    class="stop-btn"
                    title=${t("editor_add_colour_stop", this.hass)}
                    aria-label=${t("editor_add_colour_stop", this.hass)}
                    ?disabled=${f.colours.length >= 9}
                    @click=${() => {
                      if (f.colours.length >= 9) return;
                      const ref = f.colours[activeIdx] || defaultStaticColour();
                      f.colours.push({ rgb: shiftHue(ref.rgb, 36), brightness: ref.brightness });
                      this.selectedStop = f.colours.length - 1;
                      this.ct = null;
                      this._touch();
                      this.queuePreview();
                    }}
                  >
                    +
                  </button>
                </div>
              </div>
            `
          : html`
              <label class="r">
                <span>${t("editor_colour", this.hass)}</span>
                ${f.colours.map((c, i) => html`
                  <input
                    type="color"
                    .value=${live(hex(c.rgb))}
                    aria-label=${t("editor_colour_n", this.hass, { n: i + 1 })}
                    @input=${(e: Event) => {
                      c.rgb = rgbOf((e.target as HTMLInputElement).value);
                      delete c.xy;
                      this.ct = null;
                      this._touch();
                      this.queuePreview();
                    }}
                  />
                `)}
              </label>
            `
        : nothing}
      ${kind === "static"
        ? html`
            <label class="r">
              <span>${t("editor_brightness", this.hass)}</span>
              ${this._renderRangeSlider({
                min: 1,
                max: 100,
                step: 1,
                value: f.colours[0].brightness,
                ariaLabel: t("editor_brightness", this.hass),
                onInput: (v: number) => {
                  f.colours[0].brightness = v;
                  if (this.ct) this.ct = { kelvin: this.ct.kelvin, brightness: v };
                  this._touch();
                  this.queuePreview();
                },
              })}
              <span class="val-lbl">${f.colours[0].brightness}%</span>
            </label>
            ${this.hasCt
              ? this._renderWhiteRow(this.ct?.kelvin, (k: number) => {
                  this.ct = { kelvin: k, brightness: f.colours[0].brightness };
                  f.colours[0].rgb = kelvinToRgb(k) ?? f.colours[0].rgb;
                  delete f.colours[0].xy;
                })
              : nothing}
          `
        : html`
            <label class="r">
              ${f.colours.length > 1
                ? html`<span class="r-lbl">
                    <span>${t("editor_brightness", this.hass)}</span>
                    <span class="r-sub">${t("editor_colour_n", this.hass, { n: activeIdx + 1 })}</span>
                  </span>`
                : html`<span>${t("editor_brightness", this.hass)}</span>`}
              ${this._renderRangeSlider({
                min: 1,
                max: 100,
                step: 1,
                value: activeStop.brightness,
                ariaLabel: t("editor_brightness_of_colour", this.hass, { n: activeIdx + 1 }),
                onInput: (v: number) => {
                  const cur = f.colours[Math.max(0, Math.min(f.colours.length - 1, this.selectedStop))];
                  cur.brightness = v;
                  this._touch();
                  this.queuePreview();
                },
              })}
              <span class="val-lbl">${activeStop.brightness}%</span>
            </label>
            <label class="r">
              <span>${t("editor_speed", this.hass)}</span>
              ${this._renderRangeSlider({
                min: 1,
                max: stepCount,
                step: 1,
                value: currentStep,
                ariaLabel: t("editor_speed", this.hass),
                ticks: stepCount,
                onInput: (v: number) => {
                  f.speed = dynamicSpeedFromStep(v);
                  this._touch();
                },
              })}
              <span class="val-lbl">${currentStep} / ${stepCount}</span>
            </label>
          `}
    `;
  }

  private _renderEffectRows(): TemplateResult {
    const { f, fx } = this;
    const baseItems: Array<[string, string]> = this.bases
      ? [...this.bases].map(([base, sc]) => [base, sc.name || base])
      : [];
    const presets = filterEffectPresets(this.presetsByBase?.get(f.base), f.base, this.hasColor);
    const displayRgb: RgbTuple = (fx.white ? kelvinToRgb(fx.kelvin) : fx.rgb) ?? [255, 170, 90];
    const colourLabel = t("editor_colour", this.hass);
    const range = this.range();
    const currentStep = nearestEffectSpeedStep(f.speed, range);

    return html`
      ${!this.scene || this.scene.source === "custom"
        ? html`
            <label class="r">
              <span>${t("editor_effect", this.hass)}</span>
              ${this._renderSelect(
                baseItems,
                f.base,
                (base: string) => {
                  f.base = base as EffectBaseKey;
                  f.speed = this.range().def;
                  if (!this.scene) {
                    f.bri = 100;
                    this._applyEffectSource(this.bases?.get(f.base));
                  }
                  this._touch();
                  this.queuePreview();
                },
                "grow",
              )}
            </label>
          `
        : nothing}
      ${presets.length
        ? html`
            <div class="r">
              <span>${t("editor_presets", this.hass)}</span>
              <div class="presets">
                ${presets.map(
                  (p) => html`
                    <button
                      type="button"
                      class="chip"
                      aria-pressed=${String(this._isPresetActive(p))}
                      @click=${() => {
                        this._applyEffectSource(p, this.fx.rgb ?? undefined);
                        this._touch();
                        this.queuePreview();
                      }}
                    >
                      ${p.chip_name || p.name || t("common_default", this.hass)}
                    </button>
                  `,
                )}
              </div>
            </div>
          `
        : nothing}
      ${this.hasColor
        ? html`
            <label class="r">
              <span>${colourLabel}</span>
              <input
                type="color"
                .value=${live(hex(displayRgb))}
                aria-label=${colourLabel}
                @input=${(e: Event) => {
                  Object.assign(fx, { white: false, xy: null, rgb: rgbOf((e.target as HTMLInputElement).value) });
                  this._touch();
                  this.queuePreview();
                }}
              />
            </label>
          `
        : nothing}
      ${this.hasCt
        ? this._renderWhiteRow(fx.kelvin, (k: number) => {
            Object.assign(fx, { white: true, kelvin: k, xy: null, rgb: kelvinToRgb(k) ?? fx.rgb });
          })
        : nothing}
      <label class="r">
        <span>${t("editor_brightness", this.hass)}</span>
        ${this._renderRangeSlider({
          min: 1,
          max: 100,
          step: 1,
          value: f.bri,
          ariaLabel: t("editor_brightness", this.hass),
          onInput: (v: number) => {
            f.bri = v;
            this._touch();
            this.queuePreview();
          },
        })}
        <span class="val-lbl">${f.bri}%</span>
      </label>
      <label class="r">
        <span>${t("editor_speed", this.hass)}</span>
        ${this._renderRangeSlider({
          min: 1,
          max: EFFECT_SPEED_STEPS,
          step: 1,
          value: currentStep,
          ariaLabel: t("editor_speed", this.hass),
          ticks: EFFECT_SPEED_STEPS,
          onInput: (step: number) => {
            f.speed = effectSpeedFromStep(step, range);
            this._touch();
            this.queuePreview();
          },
        })}
        <span class="val-lbl">${currentStep} / ${EFFECT_SPEED_STEPS}</span>
      </label>
    `;
  }

  private _renderSavedRows(): TemplateResult | typeof nothing {
    if (!this.scene) return nothing;
    const savedScene = this.scene;
    return html`
      <div>
        <button
          type="button"
          class="txt-btn"
          @click=${() => {
            void this.send({
              type: `${DOMAIN}/save_captured_scene`,
              zone_id: this.zid,
              scene_key: savedScene.key,
              name: this.f.name.trim() || savedScene.name,
              replace: true,
              ...this._excludedLightsPayload(),
            });
          }}
        >
          ${t("editor_update_current_lights", this.hass)}
        </button>
      </div>
    `;
  }

  private _formatTransition(sec: number): string {
    if (sec <= 0) return t("editor_instant", this.hass);
    if (sec < 60) return t("editor_sec", this.hass, { n: sec });
    const m = sec / 60;
    return t("editor_min", this.hass, { n: Number.isInteger(m) ? m : m.toFixed(1) });
  }

  private _renderSmartRows(): TemplateResult {
    const maxSec = this._smartMaxTransition();
    const transitionValue = Math.max(0, Math.min(maxSec, Math.round(Number(this.f.transition) || 0)));
    const visualIdx = new Map<number, number>();
    if (this._slotVisualOrder) {
      const sorted = [...this._slotRows].sort(
        (a, b) => smartSlotNominalMinutes(a.slot) - smartSlotNominalMinutes(b.slot),
      );
      sorted.forEach((entry, idx) => visualIdx.set(entry.id, idx));
    }
    const timeLabel = t("editor_time", this.hass);
    const offsetLabel = t("editor_offset_minutes", this.hass);
    const removeTimeLabel = t("editor_remove_time", this.hass);
    const kindItems: ReadonlyArray<readonly [string, string]> = [
      ["time", t("editor_clock", this.hass)],
      ["sunrise", t("editor_sunrise", this.hass)],
      ["sunset", t("editor_sunset", this.hass)],
    ];

    return html`
      <label class="r">
        <span>${t("editor_transition", this.hass)}</span>
        ${this._renderRangeSlider({
          min: 0,
          max: maxSec,
          step: maxSec >= 60 ? 5 : 1,
          value: transitionValue,
          ariaLabel: t("editor_transition_duration", this.hass),
          disabled: maxSec === 0,
          onInput: (raw: number) => {
            this.f.transition = Math.max(0, Math.min(maxSec, Math.round(raw || 0)));
            this._touch();
          },
        })}
        <span class="val-lbl">${this._formatTransition(transitionValue)}</span>
      </label>
      <div class="r"><span>${t("editor_times", this.hass)}</span></div>
      <div class="slots">
        ${repeat(
          this._slotRows,
          (row) => row.id,
          (row) => {
            const { slot } = row;
            const items: Array<[string, string]> = this.options.some(([key]) => key === slot.scene_key)
              ? this.options
              : [...this.options, [slot.scene_key, slot.scene_key]];
            const onTime = (e: Event): void => {
              if (slot.kind !== "time") return;
              const val = (e.target as HTMLInputElement).value;
              row.timeText = val;
              const parsed = parseSlotTime(val);
              if (parsed && (parsed.hour !== slot.hour || parsed.minute !== slot.minute)) {
                slot.hour = parsed.hour;
                slot.minute = parsed.minute;
                this._clampSmartTransition();
                this._slotVisualOrder = true;
                sortSmartSlots(this.f.slots);
              }
              this._touch();
            };
            const commitOffset = (e: Event): void => {
              if (slot.kind === "time") return;
              const raw = String((e.target as HTMLInputElement).value ?? "").trim();
              const num = raw === "" ? 0 : Number(raw);
              const next = Number.isFinite(num) ? Math.max(-720, Math.min(720, Math.trunc(num))) : slot.offset_minutes;
              row.offsetText = String(next);
              if (next !== slot.offset_minutes) {
                slot.offset_minutes = next;
                this._slotVisualOrder = true;
                sortSmartSlots(this.f.slots);
              }
              this._touch();
            };
            const rowStyle = this._slotVisualOrder ? { order: String(visualIdx.get(row.id) ?? 0) } : {};

            return html`
              <div
                class="slot"
                style=${styleMap(rowStyle)}
                @focusout=${(e: FocusEvent) => {
                  const related = e.relatedTarget as Node | null;
                  const rowEl = e.currentTarget as HTMLElement;
                  if (!related || rowEl.contains?.(related)) return;
                  if (this._slotVisualOrder) {
                    this._syncSlotRowsOrder();
                    this._touch();
                  }
                }}
              >
                ${this._renderSelect(kindItems, slot.kind, (nextKind: string) => {
                  const idx = this.f.slots.indexOf(slot);
                  if (idx < 0) return;
                  const base: WsSmartSlot = {
                    ...(slot.kind === "time"
                      ? { hour: slot.hour, minute: slot.minute }
                      : { offset_minutes: slot.offset_minutes }),
                    hour: slot.kind === "time" ? slot.hour : 12,
                    scene_key: slot.scene_key,
                    kind: nextKind as SmartSceneSlot["kind"],
                  };
                  const normalized = normalizeSmartSlot(base);
                  this.f.slots[idx] = normalized;
                  row.slot = normalized;
                  row.timeText = normalized.kind === "time" ? formatSlotTime(normalized.hour, normalized.minute) : "";
                  row.offsetText = normalized.kind === "time" ? "" : String(normalized.offset_minutes);
                  this._clampSmartTransition();
                  this._syncSlotRowsOrder();
                  this._touch();
                })}
                ${slot.kind === "time"
                  ? html`
                      <input
                        type="time"
                        .value=${live(row.timeText)}
                        aria-label=${timeLabel}
                        @input=${onTime}
                        @change=${onTime}
                        @blur=${() => {
                          if (!parseSlotTime(row.timeText)) {
                            row.timeText = formatSlotTime(slot.hour, slot.minute);
                            this._touch();
                          }
                        }}
                      />
                    `
                  : html`
                      <input
                        type="number"
                        step="5"
                        min="-720"
                        max="720"
                        .value=${live(row.offsetText)}
                        aria-label=${offsetLabel}
                        @input=${(e: Event) => {
                          const raw = String((e.target as HTMLInputElement).value ?? "");
                          row.offsetText = raw;
                          const trimmed = raw.trim();
                          if (trimmed !== "") {
                            const num = Number(trimmed);
                            if (Number.isFinite(num)) {
                              const next = Math.max(-720, Math.min(720, Math.trunc(num)));
                              if (next !== slot.offset_minutes) {
                                slot.offset_minutes = next;
                                this._slotVisualOrder = true;
                                sortSmartSlots(this.f.slots);
                              }
                            }
                          }
                          this._touch();
                        }}
                        @change=${commitOffset}
                        @blur=${commitOffset}
                      />
                      <span>${t("editor_min_unit", this.hass)}</span>
                    `}
                ${this._renderSelect(
                  items,
                  slot.scene_key,
                  (key: string) => {
                    slot.scene_key = key;
                    this._touch();
                  },
                  "sc",
                )}
                ${this._slotRows.length > 2
                  ? html`
                      <button
                        type="button"
                        title=${removeTimeLabel}
                        aria-label=${removeTimeLabel}
                        @click=${() => {
                          const idx = this.f.slots.indexOf(slot);
                          if (idx >= 0) this.f.slots.splice(idx, 1);
                          this._slotRows = this._slotRows.filter((entry) => entry.id !== row.id);
                          this._clampSmartTransition();
                          this._syncSlotRowsOrder();
                          this._touch();
                        }}
                      >
                        <ha-icon icon="mdi:close"></ha-icon>
                      </button>
                    `
                  : nothing}
              </div>
            `;
          },
        )}
      </div>
      ${this._slotRows.length < 24
        ? html`
            <div>
              <button
                type="button"
                class="txt-btn"
                @click=${() => {
                  const used = new Set(
                    this.f.slots.filter((s): s is SmartTimeSlot => isValidFixedSlotTime(s)).map((s) => s.hour),
                  );
                  let hour = 12;
                  while (used.has(hour) && used.size < 24) hour = (hour + 1) % 24;
                  const newSlot: SmartTimeSlot = {
                    kind: "time",
                    scene_key: this.options[0]?.[0] ?? "relax",
                    hour,
                    minute: 0,
                  };
                  this.f.slots.push(newSlot);
                  this._slotRows.push({
                    id: this._nextSlotId++,
                    slot: newSlot,
                    timeText: formatSlotTime(hour, 0),
                    offsetText: "",
                  });
                  this._clampSmartTransition();
                  this._syncSlotRowsOrder();
                  this._touch();
                }}
              >
                ${t("editor_add_time", this.hass)}
              </button>
            </div>
          `
        : nothing}
    `;
  }

  protected override render(): TemplateResult | typeof nothing {
    if (!this.hass) return nothing;
    const isGlobal = this.isBuiltinEdit && this.scope === "global";
    const { kind, f } = this;
    return html`
      <div class="f">
        ${this._renderScopeRow()}
        <label class="r">
          <span>${t("editor_name", this.hass)}</span>
          <input
            class="grow"
            .value=${live(isGlobal ? this.defaultName : f.name)}
            maxlength="50"
            autocomplete="off"
            ?disabled=${isGlobal}
            title=${isGlobal ? t("editor_builtin_name_hint", this.hass) : ""}
            @input=${(e: Event) => {
              f.name = (e.target as HTMLInputElement).value;
              if (this.saveBtn) {
                this.saveBtn.disabled = this.busy || (this.scope !== "global" && !f.name.trim());
              }
            }}
          />
        </label>
        ${this._renderLightsRow(isGlobal)}
        ${kind === "static" || kind === "dynamic" ? this._renderPaletteRows() : nothing}
        ${kind === "effect" ? this._renderEffectRows() : nothing}
        ${kind === "saved" ? this._renderSavedRows() : nothing}
        ${kind === "smart" ? this._renderSmartRows() : nothing}
      </div>
    `;
  }

  _preparedSlots(): { slots: SmartSceneSlot[]; transition: number } {
    const { f } = this;
    const slots = sortSmartSlots(f.slots.map(normalizeSmartSlot));
    const gap = smartFixedMinGapSeconds(slots);
    return { slots, transition: gap == null ? f.transition : Math.min(f.transition, Math.max(0, gap - 1)) };
  }

  save(): void {
    const { f, kind, scene: s, zid, mode } = this;
    const name = f.name.trim();
    const common = { zone_id: zid, name };
    if (s && isBuiltinScene(s) && (mode === "add" || mode === "edit")) {
      const msg: PreviewMessage = {
        type: `${DOMAIN}/save_zone_scene`,
        zone_id: zid,
        scene_key: s.key,
        scope: this.scope,
        ...(this.scope === "global" ? {} : { name }),
        ...this._excludedLightsPayload(),
      };
      if (kind === "static" || kind === "dynamic") {
        msg.colors = f.colours.map(cloneColourStop);
        msg.color_temperature = cloneColorTemp(this.ct);
        msg.speed = kind === "static" ? DEFAULT_SPEED : f.speed;
        void this.send(msg, true);
        return;
      }
      if (kind === "effect") {
        const liveScene = activeZoneScene(this.hass, zid, this.selectEntityId)?.key === s.key;
        const apply = mode === "edit" && this.hasLights && liveScene && !this.previewed;
        Object.assign(msg, {
          speed: f.speed,
          brightness: f.bri,
          ...this.colourPayload(),
          ...(mode === "edit" ? { apply } : {}),
        });
        void this.send(msg, !apply);
        return;
      }
      if (kind === "smart") {
        Object.assign(msg, this._preparedSlots());
        void this.send(msg, false);
        return;
      }
    }
    const addToZone = mode === "add" && s?.source === "custom";
    if (addToZone && s && this._stateSignature() === this._initialSig) {
      const nextKeys = [...new Set([...roomSceneKeys(zid), s.key])];
      void this.send({ type: `${DOMAIN}/set_zone_scenes`, zone_id: zid, scenes: nextKeys }, kind !== "smart", s.key);
      return;
    }
    const addFlag = addToZone ? { add_to_zone: true } : {};
    const excludedFlag = this._excludedLightsPayload();
    if (kind === "static" || kind === "dynamic") {
      void this.send(
        {
          type: `${DOMAIN}/save_palette`,
          ...common,
          colors: f.colours.map(cloneColourStop),
          color_temperature: cloneColorTemp(this.ct),
          speed: kind === "static" ? DEFAULT_SPEED : f.speed,
          ...(this.own && s ? { palette_id: s.key } : {}),
          ...addFlag,
          ...excludedFlag,
        },
        true,
      );
      return;
    }
    if (kind === "smart") {
      const { slots, transition } = this._preparedSlots();
      void this.send({
        type: `${DOMAIN}/save_smart_scene`,
        ...common,
        slots,
        transition,
        ...(this.own && s ? { scene_key: s.key } : {}),
        ...addFlag,
        ...excludedFlag,
      });
      return;
    }
    if (kind === "saved") {
      void this.send({
        type: `${DOMAIN}/save_captured_scene`,
        ...common,
        ...(s ? { scene_key: s.key } : {}),
        ...excludedFlag,
      });
      return;
    }
    const liveCustomEdit = mode === "edit" && !this.previewed && activeZoneScene(this.hass, zid, this.selectEntityId)?.key === s?.key;
    void this.send(
      {
        type: `${DOMAIN}/save_custom_effect`,
        ...common,
        ...(s ? { effect_key: s.key } : {}),
        base: f.base,
        brightness: f.bri,
        speed: f.speed,
        ...this.colourPayload(),
        ...addFlag,
        ...excludedFlag,
      },
      !liveCustomEdit,
    );
  }

  async resetOverride(): Promise<void> {
    const s = this.scene;
    if (!s) return;
    const isGlobal = this.scope === "global";
    const name = isGlobal ? this.defaultName : s.name || s.key;
    const question = isGlobal
      ? t("editor_reset_all_rooms_confirm", this.hass, { name })
      : s.global_customized
        ? t("editor_reset_to_global_confirm", this.hass, { name })
        : t("editor_reset_room_confirm", this.hass, { name });
    if (!(await confirmAction(question, t("common_reset", this.hass), { lang: this.hass }))) return;
    const liveScene = activeZoneScene(this.hass, this.zid, this.selectEntityId)?.key === s.key;
    const msg: PreviewMessage = {
      type: `${DOMAIN}/save_zone_scene`,
      zone_id: this.zid,
      scene_key: s.key,
      scope: this.scope,
      reset: true,
      ...(this.kind === "effect" ? { apply: this.hasLights && liveScene && !this.previewed } : {}),
    };
    void this.send(msg, liveScene && this.kind !== "smart" && !(this.kind === "effect" && !this.previewed));
  }

  async removeScene(): Promise<void> {
    const s = this.scene;
    if (!s) return;
    const name = s.name || s.key;
    const question = t(s.kind === "saved" ? "editor_delete_confirm" : "editor_delete_all_rooms_confirm", this.hass, { name });
    if (!(await confirmAction(question, t("common_delete", this.hass), { lang: this.hass }))) return;
    if (s.kind === "saved") {
      void this.send({ type: `${DOMAIN}/delete_captured_scene`, zone_id: this.zid, scene_key: s.key });
    } else if (s.kind === "smart") {
      void this.send({ type: `${DOMAIN}/delete_smart_scene`, zone_id: this.zid, scene_key: s.key });
    } else if (s.kind === "effect") {
      void this.send({ type: `${DOMAIN}/delete_custom_effect`, zone_id: this.zid, effect_key: s.key });
    } else {
      void this.send({ type: `${DOMAIN}/delete_palette`, zone_id: this.zid, palette_id: s.key });
    }
  }

  // Sends one command. On a failure the editor stays open and the message goes to a toast.
  async send(
    msg: { type: string; name?: string; [key: string]: unknown },
    startScene = false,
    explicitKey: string | null = null,
  ): Promise<void> {
    if (this.busy) return;
    this.busy = true;
    if (this.timer !== null) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    this.sync();
    try {
      const res = await this.hass.callWS<{ scene_key?: string; palette_id?: string; effect_key?: string } | null>(msg);
      if (startScene && this.hasLights) {
        if (this.previewed) await this.endPreview(false);
        const targetKey = explicitKey ?? res?.scene_key ?? res?.palette_id ?? res?.effect_key ?? this.scene?.key;
        if (targetKey) await this.start(targetKey);
      }
      this._savedOrDeleted = true;
      this.sheet?.close();
    } catch (err) {
      toast(errorText(err, this.hass));
      this.busy = false;
      this.sync();
    }
  }

  // After saving or adding a scene, start it deterministically on the room's lights.
  async start(key: string): Promise<void> {
    const entityId = (await waitForZoneScene(this.zid, key, 1500))?.scene_entity_id;
    try {
      if (entityId) await this.hass.callService("scene", "turn_on", {}, { entity_id: entityId });
      else if (this.selectEntityId) {
        await this.hass.callService(DOMAIN, "activate_scene", { scene: key }, { entity_id: this.selectEntityId });
      }
    } catch (err) {
      toast(errorText(err, this.hass));
    }
  }
}

if (typeof customElements !== "undefined" && !customElements.get("scenic-zha-scene-editor")) {
  customElements.define("scenic-zha-scene-editor", ScenicZhaSceneEditor);
}

// Unified scene editor for new scenes ("new"), pre-add configuration ("add"), and room edits ("edit").
// The room's lights preview the scene while it is edited.
async function openSceneEditor(
  hass: HomeAssistant,
  room: SceneEditorRoom,
  { scene = null, kind = null, back = null, mode = null, library = null, onSheet = null, isAlive = null }: OpenSceneEditorOptions = {},
): Promise<SheetLike | null> {
  if (typeof customElements !== "undefined" && !customElements.get("scenic-zha-scene-editor")) {
    customElements.define("scenic-zha-scene-editor", ScenicZhaSceneEditor);
  }
  const editor = document.createElement("scenic-zha-scene-editor") as ScenicZhaSceneEditor;
  editor.configure(hass, room, scene, kind, back, { mode, library, onSheet, isAlive });
  if (!(await editor.prepare())) return null;

  const delBtn =
    editor.mode !== "new" && editor.own
      ? textButton(t("common_delete", hass), () => {
          void editor.removeScene();
        }, "var(--error-color, #db4437)")
      : null;
  if (delBtn) delBtn.style.marginRight = "auto";
  const resetBtn = editor._hasAnyOverride
    ? textButton("", () => {
        void editor.resetOverride();
      }, "var(--error-color, #db4437)")
    : null;
  if (resetBtn) resetBtn.style.marginRight = "auto";
  const cancelBtn = textButton(t("common_cancel", hass), async () => {
    if (editor.busy) return;
    if (editor._isDirty() && !(await confirmAction(t("editor_discard_confirm", hass), t("common_discard", hass), { lang: hass }))) return;
    editor._cancelledViaBtn = true;
    editor.sheet?.close();
    editor.back?.();
  });
  const saveBtn = textButton(editor.saveLabel, () => {
    editor.save();
  });
  const buttons = [delBtn, resetBtn, cancelBtn, saveBtn].filter((btn): btn is HTMLButtonElement => Boolean(btn));
  const footer = sheetFooter(buttons);
  editor.bindFooter({ buttons, saveBtn, resetBtn });

  const beforeClose = async (): Promise<boolean> => {
    if (editor.busy) return false;
    if (editor._isDirty()) return confirmAction(t("editor_discard_confirm", hass), t("common_discard", hass), { lang: hass });
    return true;
  };
  const sheet = openSheet({ title: editor.sheetTitle, body: editor, footer, wide: true, beforeClose });
  editor.sheet = sheet;
  onSheet?.(sheet);
  sheet.addEventListener("close", () => {
    void editor.endPreview(true);
    if (!editor._savedOrDeleted && !editor._cancelledViaBtn && sheet._dismissedByUser) editor.back?.();
  });
  editor.queuePreview();
  return sheet;
}

export { ScenicZhaSceneEditor, openSceneEditor };
export type { SmartSolarSlot, SmartTimeSlot };
