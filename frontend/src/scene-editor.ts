import { LitElement, css, html, type CSSResultGroup, type PropertyDeclarations, type PropertyValues, type TemplateResult } from "lit";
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
import { DOMAIN, mk } from "./constants.ts";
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
  smartSlotsFromScene,
  sortSmartSlots,
} from "./library.ts";
import { chipButton, confirmAction, openSheet, sheetFooter, textButton } from "./sheet.ts";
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
import { makeRangeSlider } from "./ui.ts";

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

interface SlotRowEntry {
  slot: SmartSceneSlot;
  el: HTMLDivElement;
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
      input:disabled { opacity: 0.6; cursor: default; }
      .presets .chip:disabled { opacity: 0.72; cursor: default; }
    `,
  ];

  declare scope: EditorScope;
  declare busy: boolean;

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
  private _formEl: HTMLDivElement | null;

  constructor() {
    super();
    this.scope = "zone";
    this.busy = false;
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
    this._formEl = null;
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
    }
    if (this.kind === "smart") {
      this.f.slots = scene ? smartSlotsFromScene(scene) : defaultSmartSlots();
      const transition = scene && "transition" in scene ? scene.transition : undefined;
      this.f.transition =
        typeof transition === "number" ? Math.max(0, Math.min(1800, Math.round(transition))) : DEFAULT_SMART_TRANSITION;
    }
    if (this.kind === "effect" && initialLib.length) this._initEffect();
    this._initialSig = this._stateSignature();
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
    return true;
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    if (this.timer !== null) {
      clearTimeout(this.timer);
      this.timer = null;
    }
  }

  protected override render(): TemplateResult {
    return html`<div class="f"></div>`;
  }

  protected override firstUpdated(): void {
    this._formEl = this.renderRoot.querySelector(".f") as HTMLDivElement | null;
    this.renderForm();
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

  renderForm(): void {
    if (!this._formEl) return;
    const { f, kind } = this;
    const row = (label: string, ...kids: Array<Node | string>): HTMLLabelElement =>
      mk("label", { className: "r" }, mk("span", { textContent: label }), ...kids);
    const whiteRow = (initialK: number | undefined, onChange: (k: number) => void): HTMLLabelElement => {
      const clampedK = Math.min(this.ctMax, Math.max(this.ctMin, Math.round(initialK ?? 2700)));
      const readout = mk("span", { className: "val-lbl", textContent: `${clampedK} K` });
      const { wrap } = makeRangeSlider({
        min: this.ctMin,
        max: this.ctMax,
        step: 100,
        value: clampedK,
        ariaLabel: t("editor_white_temp", this.hass),
        onInput: (k: number) => {
          onChange(k);
          readout.textContent = `${k} K`;
          this.queuePreview();
        },
      });
      return row(t("editor_white", this.hass), wrap, readout);
    };
    const select = (
      items: ReadonlyArray<readonly [string, string]>,
      value: string,
      onchange: (val: string) => void,
      className = "",
    ): HTMLSelectElement =>
      mk(
        "select",
        {
          className,
          onchange: (e: Event) => onchange((e.target as HTMLSelectElement).value),
        },
        ...items.map(([v, label]) => mk("option", { value: v, textContent: label, selected: v === value })),
      );
    const isGlobal = this.isBuiltinEdit && this.scope === "global";
    const rows: HTMLElement[] = [
      row(
        t("editor_name", this.hass),
        mk("input", {
          className: "grow",
          value: isGlobal ? this.defaultName : f.name,
          maxLength: 50,
          autocomplete: "off",
          disabled: isGlobal,
          title: isGlobal ? t("editor_builtin_name_hint", this.hass) : "",
          oninput: (e: Event) => {
            f.name = (e.target as HTMLInputElement).value;
            if (this.saveBtn) {
              this.saveBtn.disabled = this.busy || (this.scope !== "global" && !f.name.trim());
            }
          },
        }),
      ),
    ];
    if (this.zoneLamps.length > 1 && !isGlobal) {
      const includedCount = this.zoneLamps.filter((l) => !this.excludedLights.has(l.entity_id)).length;
      const chips = this.zoneLamps.map((lamp) => {
        const included = !this.excludedLights.has(lamp.entity_id);
        const chip = chipButton(
          lamp.name || lamp.entity_id,
          () => {
            if (included) {
              if (includedCount <= 1) return;
              this.excludedLights.add(lamp.entity_id);
            } else {
              this.excludedLights.delete(lamp.entity_id);
            }
            this.renderForm();
            this.queuePreview();
          },
          { pressed: included },
        );
        if (included && includedCount <= 1) chip.disabled = true;
        return chip;
      });
      rows.push(
        mk("div", { className: "r" }, mk("span", { textContent: t("editor_lights", this.hass) }), mk("div", { className: "presets" }, ...chips)),
      );
    }
    if (this.isBuiltinEdit) {
      const scopeOptions: ReadonlyArray<readonly [EditorScope, string]> = [
        ["zone", t("editor_this_room", this.hass)],
        ["global", t("editor_all_rooms", this.hass)],
      ];
      const appliesToLabel = t("editor_applies_to", this.hass);
      const seg = mk(
        "div",
        { className: "seg", role: "radiogroup", ariaLabel: appliesToLabel },
        ...scopeOptions.map(([val, label]) => {
          const btn = mk("button", {
            type: "button",
            className: "seg-btn",
            role: "radio",
            textContent: label,
            onclick: () => {
              if (this.scope === val) return;
              if (val === "global") {
                this._zoneName = this.f.name;
                this.f.name = this.defaultName;
              } else {
                this.f.name = this._zoneName;
              }
              this.scope = val;
              this.renderForm();
              this.queuePreview();
            },
          });
          btn.setAttribute("aria-checked", String(this.scope === val));
          return btn;
        }),
      );
      seg.setAttribute("aria-label", appliesToLabel);
      rows.unshift(mk("div", { className: "r" }, mk("span", { textContent: appliesToLabel }), seg));
    }
    if (kind === "static" || kind === "dynamic") {
      const showColor = kind === "dynamic" || this.hasColor;
      if (kind === "dynamic") {
        this.selectedStop = Math.max(0, Math.min(f.colours.length - 1, this.selectedStop || 0));
      }
      let dynBriSub: HTMLSpanElement | null = null;
      let dynBriInput: HTMLInputElement | null = null;
      let dynBriSync: ((val: number) => void) | null = null;
      let dynBriReadout: HTMLSpanElement | null = null;
      let stopWraps: HTMLSpanElement[] = [];
      const syncSelectedStop = (idx: number): void => {
        this.selectedStop = Math.max(0, Math.min(f.colours.length - 1, idx));
        stopWraps.forEach((w, j) => w.setAttribute("data-active", String(j === this.selectedStop)));
        const stop = f.colours[this.selectedStop];
        if (dynBriSub) dynBriSub.textContent = t("editor_colour_n", this.hass, { n: this.selectedStop + 1 });
        if (dynBriInput) {
          dynBriInput.value = String(stop.brightness);
          dynBriInput.setAttribute("aria-label", t("editor_brightness_of_colour", this.hass, { n: this.selectedStop + 1 }));
        }
        dynBriSync?.(stop.brightness);
        if (dynBriReadout) dynBriReadout.textContent = `${stop.brightness}%`;
      };
      const colorInputs: HTMLInputElement[] = showColor
        ? f.colours.map((c, i) => {
            const label = t("editor_colour_n", this.hass, { n: i + 1 });
            const inp = mk("input", {
              type: "color",
              value: hex(c.rgb),
              ariaLabel: label,
              onfocus: () => {
                if (kind === "dynamic" && this.selectedStop !== i) syncSelectedStop(i);
              },
              oninput: (e: Event) => {
                c.rgb = rgbOf((e.target as HTMLInputElement).value);
                delete c.xy;
                this.ct = null;
                if (kind === "dynamic" && this.selectedStop !== i) syncSelectedStop(i);
                this.queuePreview();
              },
            });
            inp.setAttribute("aria-label", label);
            return inp;
          })
        : [];
      if (showColor) {
        if (kind === "dynamic") {
          stopWraps = colorInputs.map((inp, i) => {
            const wrap = mk("span", { className: "stop-wrap" }, inp);
            wrap.setAttribute("data-active", String(i === this.selectedStop));
            wrap.addEventListener("click", () => {
              if (this.selectedStop !== i) syncSelectedStop(i);
            });
            return wrap;
          });
          const removeStopAria = t("editor_remove_selected_colour_stop", this.hass);
          const minusBtn = mk("button", {
            type: "button",
            className: "stop-btn",
            textContent: "−",
            title: t("editor_remove_selected_stop", this.hass),
            ariaLabel: removeStopAria,
            disabled: f.colours.length <= 1,
            onclick: () => {
              if (f.colours.length <= 1) return;
              f.colours.splice(this.selectedStop, 1);
              this.selectedStop = Math.max(0, Math.min(f.colours.length - 1, this.selectedStop));
              this.ct = null;
              this.renderForm();
              this.queuePreview();
            },
          });
          minusBtn.setAttribute("aria-label", removeStopAria);
          const addStopLabel = t("editor_add_colour_stop", this.hass);
          const plusBtn = mk("button", {
            type: "button",
            className: "stop-btn",
            textContent: "+",
            title: addStopLabel,
            ariaLabel: addStopLabel,
            disabled: f.colours.length >= 9,
            onclick: () => {
              if (f.colours.length >= 9) return;
              const ref = f.colours[this.selectedStop] || defaultStaticColour();
              f.colours.push({ rgb: shiftHue(ref.rgb, 36), brightness: ref.brightness });
              this.selectedStop = f.colours.length - 1;
              this.ct = null;
              this.renderForm();
              this.queuePreview();
            },
          });
          plusBtn.setAttribute("aria-label", addStopLabel);
          rows.push(
            mk(
              "div",
              { className: "r" },
              mk("span", { textContent: t(f.colours.length > 1 ? "editor_colours" : "editor_colour", this.hass) }),
              mk("div", { className: "stops" }, ...stopWraps, minusBtn, plusBtn),
            ),
          );
        } else {
          rows.push(row(t("editor_colour", this.hass), ...colorInputs));
        }
      }
      // Select the dynamic Speed slider by `ariaLabel === "Speed"` in tests,
      // and never call queuePreview() from Speed changes.
      if (kind === "static") {
        const briReadout = mk("span", { className: "val-lbl", textContent: `${f.colours[0].brightness}%` });
        const { wrap } = makeRangeSlider({
          min: 1,
          max: 100,
          step: 1,
          value: f.colours[0].brightness,
          ariaLabel: t("editor_brightness", this.hass),
          onInput: (v: number) => {
            f.colours[0].brightness = v;
            if (this.ct) this.ct = { kelvin: this.ct.kelvin, brightness: v };
            briReadout.textContent = `${v}%`;
            this.queuePreview();
          },
        });
        rows.push(row(t("editor_brightness", this.hass), wrap, briReadout));
      } else {
        const stop = f.colours[this.selectedStop];
        let dynBriLabel: HTMLSpanElement;
        if (f.colours.length > 1) {
          dynBriSub = mk("span", { className: "r-sub", textContent: t("editor_colour_n", this.hass, { n: this.selectedStop + 1 }) });
          dynBriLabel = mk("span", { className: "r-lbl" }, mk("span", { textContent: t("editor_brightness", this.hass) }), dynBriSub);
        } else {
          dynBriLabel = mk("span", { textContent: t("editor_brightness", this.hass) });
        }
        const readoutEl = mk("span", { className: "val-lbl", textContent: `${stop.brightness}%` });
        dynBriReadout = readoutEl;
        const {
          wrap: briWrap,
          input: briInput,
          sync: briSync,
        } = makeRangeSlider({
          min: 1,
          max: 100,
          step: 1,
          value: stop.brightness,
          ariaLabel: t("editor_brightness_of_colour", this.hass, { n: this.selectedStop + 1 }),
          onInput: (v: number) => {
            const cur = f.colours[this.selectedStop];
            cur.brightness = v;
            readoutEl.textContent = `${v}%`;
            this.queuePreview();
          },
        });
        dynBriInput = briInput;
        dynBriSync = briSync;
        rows.push(mk("label", { className: "r" }, dynBriLabel, briWrap, readoutEl));

        const stepCount = DYNAMIC_SPEED_STEPS.length;
        const initialStep = nearestDynamicSpeedStep(f.speed);
        const speedReadout = mk("span", { className: "val-lbl", textContent: `${initialStep} / ${stepCount}` });
        const { wrap } = makeRangeSlider({
          min: 1,
          max: stepCount,
          step: 1,
          value: initialStep,
          ariaLabel: t("editor_speed", this.hass),
          ticks: stepCount,
          onInput: (v: number) => {
            f.speed = dynamicSpeedFromStep(v);
            speedReadout.textContent = `${v} / ${stepCount}`;
          },
        });
        rows.push(row(t("editor_speed", this.hass), wrap, speedReadout));
      }
      if (kind === "static" && this.hasCt) {
        rows.push(
          whiteRow(this.ct?.kelvin, (k: number) => {
            this.ct = { kelvin: k, brightness: f.colours[0].brightness };
            f.colours[0].rgb = kelvinToRgb(k) ?? f.colours[0].rgb;
            delete f.colours[0].xy;
            if (colorInputs[0]) colorInputs[0].value = hex(f.colours[0].rgb);
          }),
        );
      }
    }
    if (kind === "effect") {
      const fx = this.fx;
      if (!this.scene || this.scene.source === "custom") {
        const baseItems: Array<[string, string]> = this.bases
          ? [...this.bases].map(([base, sc]) => [base, sc.name || base])
          : [];
        rows.push(
          row(
            t("editor_effect", this.hass),
            select(
              baseItems,
              f.base,
              (base: string) => {
                f.base = base as EffectBaseKey;
                f.speed = this.range().def;
                if (!this.scene) {
                  f.bri = 100;
                  this._applyEffectSource(this.bases?.get(f.base));
                }
                this.renderForm();
                this.queuePreview();
              },
              "grow",
            ),
          ),
        );
      }
      const presets = filterEffectPresets(this.presetsByBase?.get(f.base), f.base, this.hasColor);
      const presetButtons = presets.map((p) =>
        chipButton(
          p.chip_name || p.name || t("common_default", this.hass),
          () => {
            this._applyEffectSource(p, this.fx.rgb ?? undefined);
            this.renderForm();
            this.queuePreview();
          },
          { pressed: this._isPresetActive(p) },
        ),
      );
      if (presetButtons.length) {
        rows.push(
          mk("div", { className: "r" }, mk("span", { textContent: t("editor_presets", this.hass) }), mk("div", { className: "presets" }, ...presetButtons)),
        );
      }
      const syncPresetActive = (): void => {
        presetButtons.forEach((btn, i) => btn.setAttribute("aria-pressed", String(this._isPresetActive(presets[i]))));
      };
      let colorInput: HTMLInputElement | null = null;
      if (this.hasColor) {
        const initialRgb: RgbTuple = (fx.white ? kelvinToRgb(fx.kelvin) : fx.rgb) ?? [255, 170, 90];
        const colourLabel = t("editor_colour", this.hass);
        colorInput = mk("input", {
          type: "color",
          value: hex(initialRgb),
          ariaLabel: colourLabel,
          oninput: (e: Event) => {
            Object.assign(fx, { white: false, xy: null, rgb: rgbOf((e.target as HTMLInputElement).value) });
            syncPresetActive();
            this.queuePreview();
          },
        });
        colorInput.setAttribute("aria-label", colourLabel);
        rows.push(row(colourLabel, colorInput));
      }
      if (this.hasCt) {
        rows.push(
          whiteRow(fx.kelvin, (k: number) => {
            Object.assign(fx, { white: true, kelvin: k, xy: null, rgb: kelvinToRgb(k) ?? fx.rgb });
            if (colorInput && fx.rgb) colorInput.value = hex(fx.rgb);
            syncPresetActive();
          }),
        );
      }
      const briReadout = mk("span", { className: "val-lbl", textContent: `${f.bri}%` });
      const { wrap: briWrap } = makeRangeSlider({
        min: 1,
        max: 100,
        step: 1,
        value: f.bri,
        ariaLabel: t("editor_brightness", this.hass),
        onInput: (v: number) => {
          f.bri = v;
          briReadout.textContent = `${v}%`;
          this.queuePreview();
        },
      });
      rows.push(row(t("editor_brightness", this.hass), briWrap, briReadout));
      const range = this.range();
      const initialStep = nearestEffectSpeedStep(f.speed, range);
      const speedReadout = mk("span", { className: "val-lbl", textContent: `${initialStep} / ${EFFECT_SPEED_STEPS}` });
      const { wrap } = makeRangeSlider({
        min: 1,
        max: EFFECT_SPEED_STEPS,
        step: 1,
        value: initialStep,
        ariaLabel: t("editor_speed", this.hass),
        ticks: EFFECT_SPEED_STEPS,
        onInput: (step: number) => {
          f.speed = effectSpeedFromStep(step, range);
          speedReadout.textContent = `${step} / ${EFFECT_SPEED_STEPS}`;
          this.queuePreview();
        },
      });
      rows.push(row(t("editor_speed", this.hass), wrap, speedReadout));
    }
    if (kind === "saved" && this.scene) {
      const savedScene = this.scene;
      rows.push(
        mk(
          "div",
          {},
          textButton(t("editor_update_current_lights", this.hass), () => {
            void this.send({
              type: `${DOMAIN}/save_captured_scene`,
              zone_id: this.zid,
              scene_key: savedScene.key,
              name: f.name.trim() || savedScene.name,
              replace: true,
              ...this._excludedLightsPayload(),
            });
          }),
        ),
      );
    }
    if (kind === "smart") this._renderSlots(rows, select);
    this._formEl.replaceChildren(...rows);
    this.sync();
  }

  _preparedSlots(): { slots: SmartSceneSlot[]; transition: number } {
    const { f } = this;
    const slots = sortSmartSlots(f.slots.map(normalizeSmartSlot));
    const gap = smartFixedMinGapSeconds(slots);
    return { slots, transition: gap == null ? f.transition : Math.min(f.transition, Math.max(0, gap - 1)) };
  }

  _renderSlots(
    rows: HTMLElement[],
    select: (
      items: ReadonlyArray<readonly [string, string]>,
      value: string,
      onchange: (val: string) => void,
      className?: string,
    ) => HTMLSelectElement,
  ): void {
    const { slots } = this.f;
    sortSmartSlots(slots);
    const fmtTransition = (sec: number): string => {
      if (sec <= 0) return t("editor_instant", this.hass);
      if (sec < 60) return t("editor_sec", this.hass, { n: sec });
      const m = sec / 60;
      return t("editor_min", this.hass, { n: Number.isInteger(m) ? m : m.toFixed(1) });
    };
    const computeMax = (): number => {
      const gap = smartFixedMinGapSeconds(slots);
      return gap == null ? 1800 : Math.min(1800, Math.max(0, gap - 1));
    };
    let maxSec = computeMax();
    this.f.transition = Math.max(0, Math.min(maxSec, Math.round(Number(this.f.transition) || 0)));
    const tReadout = mk("span", { className: "val-lbl", textContent: fmtTransition(this.f.transition) });
    const {
      wrap: tWrap,
      input: tSlider,
      sync: tSync,
    } = makeRangeSlider({
      min: 0,
      max: maxSec,
      step: maxSec >= 60 ? 5 : 1,
      value: this.f.transition,
      ariaLabel: t("editor_transition_duration", this.hass),
      disabled: maxSec === 0,
      onInput: (raw: number) => {
        const v = Math.max(0, Math.min(maxSec, Math.round(raw || 0)));
        this.f.transition = v;
        tReadout.textContent = fmtTransition(v);
      },
    });
    const syncTransitionBounds = (): void => {
      maxSec = computeMax();
      this.f.transition = Math.max(0, Math.min(maxSec, Math.round(Number(this.f.transition) || 0)));
      tSlider.max = String(maxSec);
      tSlider.step = String(maxSec >= 60 ? 5 : 1);
      tSlider.disabled = maxSec === 0;
      tSlider.value = String(this.f.transition);
      tSync(this.f.transition, 0, maxSec, maxSec === 0);
      tReadout.textContent = fmtTransition(this.f.transition);
    };
    rows.push(mk("label", { className: "r" }, mk("span", { textContent: t("editor_transition", this.hass) }), tWrap, tReadout));
    rows.push(mk("div", { className: "r" }, mk("span", { textContent: t("editor_times", this.hass) })));
    const slotsWrap = mk("div", { className: "slots" });
    const rowEntries: SlotRowEntry[] = [];
    // Keep slot row DOM nodes in insertion order while editing via CSS flex `order`
    // so inputs never lose focus during oninput/onchange; commit DOM order on focusout.
    const syncSlotOrder = (syncDom = false, movedEl: HTMLDivElement | null = null): void => {
      sortSmartSlots(slots);
      rowEntries.sort((a, b) => slots.indexOf(a.slot) - slots.indexOf(b.slot));
      if (syncDom && slotsWrap.insertBefore) {
        const place = (idx: number): void => {
          const { el } = rowEntries[idx];
          const expectedNext = rowEntries[idx + 1]?.el ?? null;
          if (el.nextSibling !== expectedNext) slotsWrap.insertBefore(el, expectedNext);
        };
        if (movedEl) {
          const movedIdx = rowEntries.findIndex((r) => r.el === movedEl);
          if (movedIdx >= 0) place(movedIdx);
        }
        for (let i = rowEntries.length - 1; i >= 0; i--) place(i);
        for (const { el } of rowEntries) {
          if (el.style) el.style.order = "";
        }
      } else {
        rowEntries.forEach(({ el }, idx) => {
          if (el.style) el.style.order = String(idx);
        });
      }
    };
    slots.forEach((slot) => {
      const items: Array<[string, string]> = this.options.some(([key]) => key === slot.scene_key)
        ? this.options
        : [...this.options, [slot.scene_key, slot.scene_key]];
      const when = select(
        [
          ["time", t("editor_clock", this.hass)],
          ["sunrise", t("editor_sunrise", this.hass)],
          ["sunset", t("editor_sunset", this.hass)],
        ],
        slot.kind,
        (nextKind: string) => {
          const idx = slots.indexOf(slot);
          if (idx < 0) return;
          const base: WsSmartSlot = {
            ...(slot.kind === "time" ? { hour: slot.hour, minute: slot.minute } : { offset_minutes: slot.offset_minutes }),
            hour: slot.kind === "time" ? slot.hour : 12,
            scene_key: slot.scene_key,
            kind: nextKind as SmartSceneSlot["kind"],
          };
          slots[idx] = normalizeSmartSlot(base);
          this.renderForm();
        },
      );
      const onTime = (e: Event): void => {
        if (slot.kind !== "time") return;
        const t = parseSlotTime((e.target as HTMLInputElement).value);
        if (t && (t.hour !== slot.hour || t.minute !== slot.minute)) {
          slot.hour = t.hour;
          slot.minute = t.minute;
          syncTransitionBounds();
          syncSlotOrder();
        }
      };
      const commitOffset = (e: Event): void => {
        if (slot.kind === "time") return;
        const inputEl = e.target as HTMLInputElement;
        const raw = String(inputEl.value ?? "").trim();
        const num = raw === "" ? 0 : Number(raw);
        const next = Number.isFinite(num) ? Math.max(-720, Math.min(720, Math.trunc(num))) : slot.offset_minutes;
        inputEl.value = String(next);
        if (next !== slot.offset_minutes) {
          slot.offset_minutes = next;
          syncSlotOrder();
        }
      };
      const timeLabel = t("editor_time", this.hass);
      const offsetLabel = t("editor_offset_minutes", this.hass);
      const at: HTMLElement[] =
        slot.kind === "time"
          ? [
              (() => {
                const inp = mk("input", {
                  type: "time",
                  value: formatSlotTime(slot.hour, slot.minute),
                  ariaLabel: timeLabel,
                  oninput: onTime,
                  onchange: onTime,
                  onblur: (e: Event) => {
                    const inputEl = e.target as HTMLInputElement;
                    if (!parseSlotTime(inputEl.value)) inputEl.value = formatSlotTime(slot.hour, slot.minute);
                  },
                });
                inp.setAttribute("aria-label", timeLabel);
                return inp;
              })(),
            ]
          : [
              (() => {
                const inp = mk("input", {
                  type: "number",
                  step: "5",
                  min: "-720",
                  max: "720",
                  value: String(slot.offset_minutes),
                  ariaLabel: offsetLabel,
                  oninput: (e: Event) => {
                    const raw = String((e.target as HTMLInputElement).value ?? "").trim();
                    if (raw === "") return;
                    const num = Number(raw);
                    if (!Number.isFinite(num)) return;
                    const next = Math.max(-720, Math.min(720, Math.trunc(num)));
                    if (next !== slot.offset_minutes) {
                      slot.offset_minutes = next;
                      syncSlotOrder();
                    }
                  },
                  onchange: commitOffset,
                  onblur: commitOffset,
                });
                inp.setAttribute("aria-label", offsetLabel);
                return inp;
              })(),
              mk("span", { textContent: t("editor_min_unit", this.hass) }),
            ];
      const removeTimeLabel = t("editor_remove_time", this.hass);
      const removeBtn =
        slots.length > 2
          ? [
              (() => {
                const btn = mk("button", {
                  type: "button",
                  title: removeTimeLabel,
                  ariaLabel: removeTimeLabel,
                  innerHTML: `<ha-icon icon="mdi:close"></ha-icon>`,
                  onclick: () => {
                    const idx = slots.indexOf(slot);
                    if (idx >= 0) slots.splice(idx, 1);
                    this.renderForm();
                  },
                });
                btn.setAttribute("aria-label", removeTimeLabel);
                return btn;
              })(),
            ]
          : [];
      const rowEl = mk(
        "div",
        { className: "slot" },
        when,
        ...at,
        select(items, slot.scene_key, (key: string) => {
          slot.scene_key = key;
        }, "sc"),
        ...removeBtn,
      );
      rowEl.addEventListener("focusout", (e: FocusEvent) => {
        const related = e.relatedTarget as Node | null;
        if (!related || rowEl.contains?.(related)) return;
        syncSlotOrder(true, rowEl);
      });
      rowEntries.push({ slot, el: rowEl });
      slotsWrap.append(rowEl);
    });
    rows.push(slotsWrap);
    if (slots.length < 24) {
      rows.push(
        mk(
          "div",
          {},
          textButton(t("editor_add_time", this.hass), () => {
            const used = new Set(slots.filter((s): s is SmartTimeSlot => isValidFixedSlotTime(s)).map((s) => s.hour));
            let hour = 12;
            while (used.has(hour) && used.size < 24) hour = (hour + 1) % 24;
            const newSlot: SmartTimeSlot = { kind: "time", scene_key: this.options[0]?.[0] ?? "relax", hour, minute: 0 };
            slots.push(newSlot);
            this.renderForm();
          }),
        ),
      );
    }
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
        const live = activeZoneScene(this.hass, zid, this.selectEntityId)?.key === s.key;
        const apply = mode === "edit" && this.hasLights && live && !this.previewed;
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
    const live = activeZoneScene(this.hass, this.zid, this.selectEntityId)?.key === s.key;
    const msg: PreviewMessage = {
      type: `${DOMAIN}/save_zone_scene`,
      zone_id: this.zid,
      scene_key: s.key,
      scope: this.scope,
      reset: true,
      ...(this.kind === "effect" ? { apply: this.hasLights && live && !this.previewed } : {}),
    };
    void this.send(msg, live && this.kind !== "smart" && !(this.kind === "effect" && !this.previewed));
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
        if (targetKey) await this.start(targetKey, msg.name ?? this.f.name.trim());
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
  async start(key: string, name: string): Promise<void> {
    const entityId = (await waitForZoneScene(this.zid, key, 1500))?.scene_entity_id;
    try {
      if (entityId) await this.hass.callService("scene", "turn_on", {}, { entity_id: entityId });
      else if (this.selectEntityId) {
        await this.hass.callService("select", "select_option", { option: name }, { entity_id: this.selectEntityId });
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
