import {
  LitElement,
  css,
  html,
  nothing,
  unsafeCSS,
  type CSSResultGroup,
  type PropertyDeclarations,
  type PropertyValues,
  type TemplateResult,
} from "lit";
import { live } from "lit/directives/live.js";
import { styleMap } from "lit/directives/style-map.js";
import {
  AMBER,
  CT_MAX_KELVIN,
  CT_MIN_KELVIN,
  barColourState,
  colorTempFromScene,
  hsvToRgb,
  inkFor,
  kelvinToRgb,
  rgbToHsv,
  sceneRgbColors,
  shownColour,
  stateRgb,
} from "./colors.ts";
import { DOMAIN, sceneIcon } from "./constants.ts";
import { t, type TranslationKey } from "./i18n.ts";
import { decodedSceneImages, preloadSceneImages, sceneImageUrl } from "./images.ts";
import {
  effectColourPayload,
  effectSpeedFromStep,
  effectSpeedRange,
  filterEffectPresets,
  indexLibraryEffects,
  nearestEffectSpeedStep,
  sceneOrder,
} from "./library.ts";
import { pctToBri } from "./light-bar-math.ts";
import {
  ALL_EFFECT_KEYS,
  CT_ONLY_EFFECTS,
  EFFECT_META,
  ctDiscPointToKelvin,
  ctSliderFractionToKelvin,
  effectName,
  hsToWheelPct,
  initialPickerTab,
  kelvinQuickChips,
  kelvinToCtSliderFraction,
  lampCapabilities,
  makeThrottledControl,
  wheelPointToHs,
  type ColorQuickSwatch,
  type LampCapabilities,
  type PickerTab,
  type ThrottledControl,
} from "./light-picker-math.ts";
import {
  renderColorPanel,
  renderEffectsPanel,
  renderScenesPanel,
  renderTempPanel,
  type EffectButtonModel,
  type EffectDraft,
} from "./light-picker-panels.ts";
import {
  clearLocalUnresponsive,
  isDeliveryError,
  isLampUnresponsive,
  isLightOffline,
  isStateUnavailable,
  markLightUnresponsive,
} from "./offline.ts";
import type { ScenicZhaSceneTile } from "./scene-tile.ts";
import { openSheet } from "./sheet.ts";
import { openPickers, shared } from "./state.ts";
import {
  activeZoneScene,
  catchToast,
  errorText,
  findZone,
  lampScene,
  lastSetup,
  toast,
  unwatchShared,
  watchShared,
} from "./store.ts";
import { CHIP_CSS, ICON_BADGE_CSS, RANGE_SLIDER_CSS, SLIDER_CSS } from "./styles.ts";
import type {
  EffectBaseKey,
  EffectSceneEntry,
  HassEntity,
  HomeAssistant,
  LampEntry,
  PickerLike,
  RgbTuple,
  SceneEntry,
  SharedCard,
  SheetLike,
  WsCommandMap,
  XyTuple,
  ZoneEntry,
} from "./types.ts";

// ---- Light picker --------------------------------------------------------

interface PendingEffectState {
  base: EffectBaseKey | null;
  seq: number;
  timer: ReturnType<typeof setTimeout> | null;
}

const TAB_DEFS: ReadonlyArray<readonly [PickerTab, TranslationKey, string]> = [
  ["color", "picker_tab_color", "mdi:palette"],
  ["temp", "picker_tab_temp", "mdi:white-balance-sunny"],
  ["effects", "picker_tab_effects", "mdi:shimmer"],
  ["scenes", "picker_tab_scenes", "mdi:palette-swatch-outline"],
];

export function openLightPicker(
  hass: HomeAssistant,
  zone: ZoneEntry | null | undefined,
  lamp: LampEntry | null | undefined,
  { host = null }: { host?: HTMLElement | null } = {},
): ScenicZhaLightPicker {
  const picker =
    typeof customElements !== "undefined" && customElements.get("scenic-zha-light-picker")
      ? (document.createElement("scenic-zha-light-picker") as ScenicZhaLightPicker)
      : new ScenicZhaLightPicker();
  picker.configure(hass, zone ?? null, lamp ?? null, { host });
  picker.open();
  return picker;
}

/**
 * Bottom-sheet/dialog controller for an individual lamp: brightness, colour wheel,
 * colour temperature, Hue effects, and per-lamp scene tiles.
 */
export class ScenicZhaLightPicker extends LitElement implements PickerLike, SharedCard {
  static override styles: CSSResultGroup = [
    ICON_BADGE_CSS,
    SLIDER_CSS,
    CHIP_CSS,
    RANGE_SLIDER_CSS,
    css`
      :host {
        display: block;
      }
      .lp {
        --tt-card: var(--ha-card-background, var(--card-background-color, #fff));
        --tt-groove: inset 0 1px 2px rgba(0, 0, 0, 0.14);
        --light-rgb: ${unsafeCSS(AMBER.join(", "))};
        display: flex;
        flex-direction: column;
        color: var(--primary-text-color);
        padding-bottom: 16px;
      }
      .lp [hidden] {
        display: none !important;
      }
      .lp-head {
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 16px 16px 14px 20px;
        border-bottom: 1px solid var(--divider-color);
        transition: background 200ms;
      }
      .lp.on .lp-head {
        background: linear-gradient(
          120deg,
          color-mix(in srgb, rgb(var(--light-rgb)) 22%, transparent),
          transparent 84%
        );
      }
      .lp-ic:disabled {
        opacity: 0.45;
      }
      .lp-titles {
        flex: 1;
        min-width: 0;
        display: flex;
        flex-direction: column;
        gap: 1px;
      }
      .lp-name {
        font-size: 18px;
        font-weight: 600;
        line-height: 22px;
        letter-spacing: -0.01em;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }
      .lp-sub {
        font-size: 12.5px;
        line-height: 16px;
        color: var(--secondary-text-color);
        font-variant-numeric: tabular-nums;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }
      .lp.on .lp-sub {
        color: color-mix(in srgb, rgb(var(--light-rgb)) 36%, var(--primary-text-color));
      }
      .lp-act {
        flex: none;
        width: 34px;
        height: 34px;
        border: 0;
        border-radius: 50%;
        padding: 0;
        cursor: pointer;
        display: grid;
        place-items: center;
        --mdc-icon-size: 19px;
        color: var(--secondary-text-color);
        background: color-mix(in srgb, var(--primary-text-color) 7%, transparent);
        -webkit-tap-highlight-color: transparent;
        transition: background-color 140ms, color 140ms;
      }
      .lp-act:hover {
        background: color-mix(in srgb, var(--primary-text-color) 13%, transparent);
        color: var(--primary-text-color);
      }
      .lp-act:focus {
        outline: none;
      }
      .lp-act:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .lp-bar {
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 14px 20px 10px;
      }
      .lp-pct {
        flex: none;
        min-width: 38px;
        text-align: right;
        font-size: 13px;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
        color: var(--secondary-text-color);
      }
      .lp.on .lp-pct {
        color: var(--primary-text-color);
      }
      .lp-bri {
        --bar-h: 32px;
        --bar-r: 10px;
      }
      .lp:not(.on) .lp-bri {
        --fill: 150, 150, 150;
        --thumb: transparent;
        --thumb-shadow: none;
      }
      .lp-tabs {
        display: flex;
        gap: 4px;
        margin: 4px 20px 0;
        padding: 4px;
        border-radius: 14px;
        background: color-mix(in srgb, var(--primary-text-color) 6%, transparent);
      }
      .lp-tab {
        flex: 1;
        min-width: 0;
        border: 0;
        border-radius: 10px;
        padding: 7px 6px;
        cursor: pointer;
        background: transparent;
        color: var(--secondary-text-color);
        font: inherit;
        font-size: 12.5px;
        font-weight: 600;
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 5px;
        --mdc-icon-size: 16px;
        -webkit-tap-highlight-color: transparent;
        transition: background 150ms, color 150ms, box-shadow 150ms;
      }
      .lp-tab[aria-selected="true"] {
        background: var(--tt-card);
        color: var(--primary-text-color);
        box-shadow:
          0 1px 3px rgba(0, 0, 0, 0.14),
          inset 0 0 0 1px color-mix(in srgb, var(--divider-color) 70%, transparent);
      }
      .lp-tab:focus {
        outline: none;
      }
      .lp-tab:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 1px;
      }
      .lp-panel {
        padding: 16px 20px 4px;
      }
      .lp-panel:focus {
        outline: none;
      }
      .lp-panel:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: -2px;
      }
      .lp.unavailable .lp-panel {
        opacity: 0.45;
        pointer-events: none;
      }
      .lp-offline {
        display: flex;
        align-items: center;
        gap: 10px;
        margin: 12px 20px 0;
        padding: 10px 12px;
        border-radius: 12px;
        background: color-mix(in srgb, var(--primary-text-color) 6%, transparent);
        font-size: 13px;
        line-height: 17px;
        color: var(--secondary-text-color);
      }
      .lp-offline ha-icon {
        flex: none;
        --mdc-icon-size: 18px;
        color: var(--warning-color, var(--secondary-text-color));
      }
      .lp-offline-msg {
        flex: 1;
        min-width: 0;
      }
      .lp-retry {
        flex: none;
        border: 1px solid var(--divider-color);
        border-radius: 999px;
        padding: 5px 12px;
        background: var(--tt-card);
        color: var(--primary-color);
        font: inherit;
        font-size: 12.5px;
        font-weight: 600;
        cursor: pointer;
        -webkit-tap-highlight-color: transparent;
        transition: background 140ms, border-color 140ms;
      }
      .lp-retry:hover:not(:disabled) {
        border-color: color-mix(in srgb, var(--primary-color) 45%, var(--divider-color));
      }
      .lp-retry:disabled {
        opacity: 0.55;
        cursor: default;
      }
      .lp-retry:focus {
        outline: none;
      }
      .lp-retry:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      /* Colour wheel */
      .lp-wheel-wrap {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 16px;
      }
      .lp-wheel {
        position: relative;
        width: 216px;
        height: 216px;
        border-radius: 50%;
        touch-action: none;
        cursor: crosshair;
        background:
          radial-gradient(circle, #fff 0%, rgba(255, 255, 255, 0) 70%),
          conic-gradient(from 90deg, #ff0000, #ffff00, #00ff00, #00ffff, #0000ff, #ff00ff, #ff0000);
        box-shadow:
          0 4px 18px rgba(0, 0, 0, 0.2),
          inset 0 0 0 1px rgba(0, 0, 0, 0.14);
      }
      .lp-wheel:focus {
        outline: none;
      }
      .lp-wheel:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .lp-thumb {
        position: absolute;
        width: 28px;
        height: 28px;
        border-radius: 50%;
        box-sizing: border-box;
        border: 3px solid #fff;
        transform: translate(-50%, -50%);
        pointer-events: none;
        box-shadow:
          0 2px 8px rgba(0, 0, 0, 0.36),
          inset 0 0 0 1px rgba(0, 0, 0, 0.14);
      }
      .lp-swatches {
        display: flex;
        flex-wrap: wrap;
        justify-content: center;
        gap: 10px;
        width: 100%;
      }
      .lp-sw {
        width: 32px;
        height: 32px;
        border-radius: 50%;
        border: 0;
        padding: 0;
        cursor: pointer;
        box-shadow:
          0 2px 6px rgba(0, 0, 0, 0.2),
          inset 0 0 0 2px rgba(255, 255, 255, 0.55);
        -webkit-tap-highlight-color: transparent;
        transition: scale 90ms;
      }
      .lp-sw:active:not(:disabled) {
        scale: 0.92;
      }
      .lp-sw:focus {
        outline: none;
      }
      .lp-sw:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      /* Temp */
      .lp-temp-wrap {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 14px;
      }
      .lp-ct-disc {
        position: relative;
        width: 216px;
        height: 216px;
        border-radius: 50%;
        touch-action: none;
        cursor: crosshair;
        background: var(--ct-grad);
        box-shadow:
          0 4px 18px rgba(0, 0, 0, 0.2),
          inset 0 0 0 1px rgba(0, 0, 0, 0.14);
      }
      .lp-ct-disc:focus {
        outline: none;
      }
      .lp-ct-disc:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .lp-k-val {
        text-align: center;
        font-size: 15px;
        font-weight: 600;
        line-height: 20px;
        color: var(--secondary-text-color);
        font-variant-numeric: tabular-nums;
      }
      .lp-k-chips {
        display: flex;
        flex-wrap: wrap;
        justify-content: center;
        gap: 8px;
      }
      .lp-k-chip {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 6px 11px;
        border-radius: 999px;
        border: 1px solid var(--divider-color);
        background: var(--tt-card);
        color: var(--primary-text-color);
        font: inherit;
        font-size: 12.5px;
        font-weight: 500;
        cursor: pointer;
        -webkit-tap-highlight-color: transparent;
        transition: border-color 140ms, background 140ms;
      }
      .lp-k-chip[aria-pressed="true"] {
        border-color: var(--primary-color);
        color: var(--primary-color);
        background: color-mix(in srgb, var(--primary-color) 11%, var(--tt-card));
      }
      .lp-k-chip:focus {
        outline: none;
      }
      .lp-k-chip:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .lp-k-dot {
        width: 12px;
        height: 12px;
        border-radius: 50%;
        flex: none;
        box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.18);
      }
      .lp-k-num {
        font-size: 11.5px;
        color: var(--secondary-text-color);
        font-variant-numeric: tabular-nums;
      }
      .lp-k-chip[aria-pressed="true"] .lp-k-num {
        color: color-mix(in srgb, var(--primary-color) 80%, var(--secondary-text-color));
      }
      /* Effects */
      .lp-fx-grid {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(106px, 1fr));
        gap: 8px;
      }
      .lp-fx-btn {
        display: flex;
        align-items: center;
        gap: 8px;
        padding: 10px 10px;
        border-radius: 12px;
        border: 1px solid var(--divider-color);
        background: var(--tt-card);
        color: var(--primary-text-color);
        font: inherit;
        font-size: 13px;
        font-weight: 500;
        cursor: pointer;
        text-align: left;
        min-width: 0;
        --mdc-icon-size: 18px;
        -webkit-tap-highlight-color: transparent;
        transition: border-color 140ms, background 140ms, box-shadow 140ms;
      }
      .lp-fx-btn span {
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
        min-width: 0;
      }
      .lp-fx-btn ha-icon {
        flex: none;
        color: var(--secondary-text-color);
      }
      .lp-fx-btn[aria-pressed="true"] {
        border-color: var(--primary-color);
        background: color-mix(in srgb, var(--primary-color) 12%, var(--tt-card));
        box-shadow: 0 2px 8px -3px color-mix(in srgb, var(--primary-color) 45%, transparent);
      }
      .lp-fx-btn[aria-pressed="true"] ha-icon {
        color: var(--primary-color);
      }
      .lp-fx-btn.has-img {
        padding: 7px 10px 7px 8px;
        gap: 7px;
      }
      .lp-fx-thumb {
        position: relative;
        width: 26px;
        height: 26px;
        border-radius: 50%;
        flex: none;
        overflow: hidden;
        display: grid;
        place-items: center;
        background: color-mix(in srgb, var(--primary-text-color) 8%, transparent);
        box-shadow:
          0 1px 4px rgba(0, 0, 0, 0.28),
          inset 0 0 0 1px rgba(255, 255, 255, 0.22);
      }
      .lp-fx-img {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
        object-fit: cover;
        border-radius: 50%;
        opacity: 0;
      }
      .lp-fx-img.ready {
        opacity: 1;
      }
      .lp-fx-btn[aria-pressed="true"] .lp-fx-thumb {
        box-shadow:
          0 0 0 1.5px var(--primary-color),
          0 2px 6px rgba(0, 0, 0, 0.28);
      }
      .lp-fx-btn:focus {
        outline: none;
      }
      .lp-fx-btn:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .lp-fx-ctl {
        margin-top: 14px;
        padding: 12px 14px;
        border-radius: 14px;
        display: flex;
        flex-direction: column;
        gap: 12px;
        background: color-mix(in srgb, var(--primary-text-color) 4%, var(--tt-card));
        border: 1px solid var(--divider-color);
      }
      .lp-fx-row {
        display: flex;
        align-items: center;
        gap: 10px;
      }
      .lp-fx-lbl {
        font-size: 12.5px;
        font-weight: 600;
        color: var(--secondary-text-color);
        flex: none;
        min-width: 48px;
      }
      .lp-fx-presets {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
      }
      .lp-fx-ctl .chip {
        --chip-h: 30px;
        --chip-pad: 4px 11px;
        --chip-r: 15px;
        font-size: 12.5px;
      }
      .lp-fx-row .lp-pct {
        min-width: 52px;
      }
      .lp-fx-stop {
        align-self: flex-start;
        border: 1px solid var(--divider-color);
        border-radius: 999px;
        padding: 6px 14px;
        background: var(--tt-card);
        color: var(--primary-text-color);
        font: inherit;
        font-size: 13px;
        font-weight: 500;
        cursor: pointer;
      }
      .lp-fx-stop:hover:not(:disabled) {
        border-color: var(--error-color, #db4437);
        color: var(--error-color, #db4437);
      }
      .lp-fx-stop:focus {
        outline: none;
      }
      .lp-fx-stop:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      /* Scenes */
      .lp-scenes {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 10px;
      }
      .lp-scenes > scenic-zha-scene-tile {
        height: 118px;
        min-width: 0;
      }
      @media (max-width: 600px) {
        .lp-head {
          padding-top: 10px;
        }
      }
      @media (prefers-reduced-motion: reduce) {
        .lp-head,
        .lp-tab,
        .lp-sw {
          transition: none !important;
        }
      }
    `,
  ];

  static override properties: PropertyDeclarations = {
    hass: { attribute: false },
    zone: { attribute: false },
    lamp: { attribute: false },
    host: { attribute: false },
    _tab: { state: true },
    _pinging: { state: true },
    _libraryLoaded: { state: true },
    _syncRev: { state: true },
  };

  declare hass: HomeAssistant | null;
  declare zone: ZoneEntry | null;
  declare lamp: LampEntry | null;
  declare host: HTMLElement | null;
  declare _tab: PickerTab | null;
  declare _pinging: boolean;
  declare _libraryLoaded: boolean;
  declare _syncRev: number;

  zid: string;
  entityId: string;
  sheet: SheetLike | null;
  _closed: boolean;
  _wheelPointer: number | null;
  _ctPointer: number | null;
  _ctX: number | null;
  _briCtl: ThrottledControl<number>;
  _hsCtl: ThrottledControl<{ h: number; s: number }>;
  _ctCtl: ThrottledControl<number>;
  _fxSpeedCtl: ThrottledControl<EffectDraft>;
  _cmdSeq: number;
  _clearingEffect: Promise<boolean> | null;
  _libraryLoading: boolean;
  _presetsByBase: Map<string, EffectSceneEntry[]>;
  _basesByKey: Map<string, EffectSceneEntry>;
  _selectedEffectBase: EffectBaseKey | null;
  _pendingEffect: PendingEffectState | null;
  _fxDraft: EffectDraft | null;
  _fxSpeedTouched: boolean;
  _sceneTiles: ScenicZhaSceneTile[];
  _scenesSig: string | null;
  _caps: LampCapabilities | null;
  _failedEffectImages: Set<string>;

  constructor(
    hass?: HomeAssistant | null,
    zone?: ZoneEntry | null,
    lamp?: LampEntry | null,
    { host = null }: { host?: HTMLElement | null } = {},
  ) {
    super();
    this.hass = null;
    this.zone = null;
    this.lamp = null;
    this.host = null;
    this._tab = null;
    this._pinging = false;
    this._libraryLoaded = false;
    this._syncRev = 0;

    this.zid = "";
    this.entityId = "";
    this.sheet = null;
    this._closed = false;
    this._wheelPointer = null;
    this._ctPointer = null;
    this._ctX = null;
    const expire = (): void => this._sync();
    this._briCtl = makeThrottledControl((pct) => this._sendBrightness(pct), { onExpire: expire });
    this._hsCtl = makeThrottledControl(
      (hs) => this._sendLightCommand({ hs_color: [Math.round(hs.h * 10) / 10, Math.round(hs.s * 10) / 10] }),
      { onExpire: expire },
    );
    this._ctCtl = makeThrottledControl(
      (k) => this._sendLightCommand({ color_temp_kelvin: k }),
      {
        onExpire: () => {
          this._ctX = null;
          this._sync();
        },
      },
    );
    this._fxSpeedCtl = makeThrottledControl((draft) => this._sendEffect(draft), { holdMs: 0 });
    this._cmdSeq = 0;
    this._clearingEffect = null;
    this._libraryLoading = false;
    this._presetsByBase = new Map();
    this._basesByKey = new Map();
    this._selectedEffectBase = null;
    this._pendingEffect = null;
    this._fxDraft = null;
    this._fxSpeedTouched = false;
    this._sceneTiles = [];
    this._scenesSig = null;
    this._caps = null;
    this._failedEffectImages = new Set();

    if (hass !== undefined || zone !== undefined || lamp !== undefined) {
      this.configure(hass ?? null, zone ?? null, lamp ?? null, { host });
    }
  }

  configure(
    hass: HomeAssistant | null,
    zone: ZoneEntry | null,
    lamp: LampEntry | null,
    { host = null }: { host?: HTMLElement | null } = {},
  ): void {
    this.hass = hass;
    this.zone = zone;
    this.zid = String(zone?.zone_id ?? "");
    this.lamp = lamp;
    this.entityId = lamp?.entity_id || "";
    this.host = host;
  }

  _entityState(): HassEntity | null {
    return this.hass?.states?.[this.entityId] || null;
  }

  _lampName(): string {
    return this.lamp?.name || this._entityState()?.attributes?.friendly_name || this.entityId;
  }

  _zoneScenes(): SceneEntry[] {
    const list = shared.data?.zone_scenes?.[this.zid] ?? this.zone?.scenes;
    return Array.isArray(list) ? list : [];
  }

  _activeEffect(): EffectBaseKey | null {
    const raw = shared.data?.lamp_effects?.[this.entityId];
    return typeof raw === "string" && raw ? (raw as EffectBaseKey) : null;
  }

  _effectBaseName(base: EffectBaseKey): string {
    return base in EFFECT_META
      ? effectName(base, this.hass)
      : this._basesByKey.get(base)?.name || effectName(base, this.hass);
  }

  _effectBaseIcon(base: EffectBaseKey): string {
    const entry = this._basesByKey.get(base);
    return (entry ? sceneIcon(entry) : null) || EFFECT_META[base]?.icon || "mdi:shimmer";
  }

  _effectBaseImage(base: EffectBaseKey): string | null {
    return (
      sceneImageUrl(this._basesByKey.get(base)) ||
      sceneImageUrl(this._zoneScenes().find((s) => s.kind === "effect" && s.key === base)) ||
      null
    );
  }

  _currentBrightnessPct(): number | null {
    if (this._briCtl.value != null) return this._briCtl.value;
    const st = this._entityState();
    if (st?.state === "on" && typeof st.attributes?.brightness === "number") {
      return Math.max(1, Math.min(100, Math.round((st.attributes.brightness / 255) * 100)));
    }
    return null;
  }

  _liveRgb(entityState: HassEntity | null, shownOn: boolean): RgbTuple {
    if (this._hsCtl.value) return hsvToRgb(this._hsCtl.value.h, this._hsCtl.value.s / 100, 255);
    if (this._ctCtl.value != null) return shownColour(kelvinToRgb(this._ctCtl.value) || AMBER);
    if (!shownOn) return [...AMBER] as RgbTuple;
    const liveRgb = stateRgb(entityState);
    if (liveRgb) return shownColour(liveRgb);
    const own = lampScene(this.entityId);
    if (own) return barColourState(own, entityState, []).rgb;
    return [...AMBER] as RgbTuple;
  }

  open(): void {
    const st = this._entityState();
    this._caps = lampCapabilities(this.lamp, st, this.zone);
    const activeEffect = this._activeEffect();
    this._tab = initialPickerTab(this._caps, st, {
      activeEffect,
      hasScenes: this._zoneScenes().length > 0,
    });
    if (activeEffect) {
      this._selectedEffectBase = activeEffect;
      this._fxDraft = this._draftFromPreset(activeEffect, this._basesByKey.get(activeEffect));
    }
    this.sheet = openSheet({ title: "", label: this._lampName(), body: this, footer: null, wide: false });
    this.sheet.addEventListener("close", () => this._cleanup(), { once: true });
    openPickers.add(this);
    if (this.hass) watchShared(this.hass, this);
    if (this._closed) return;
    this._sync();
    if (this._tab === "effects") void this._ensureLibrary();
  }

  _cancelPendingTimers(): void {
    this._briCtl.cancel();
    this._hsCtl.cancel();
    this._ctCtl.cancel();
    this._fxSpeedCtl.cancel();
    this._clearPendingEffect();
    this._wheelPointer = null;
    this._ctPointer = null;
    this._ctX = null;
  }

  _cleanup(): void {
    this._closed = true;
    openPickers.delete(this);
    unwatchShared(this);
    this._cancelPendingTimers();
    this._sceneTiles = [];
    this.sheet = null;
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    if (!this._closed) {
      this._cleanup();
    }
  }

  setHass(hass: HomeAssistant): void {
    if (this._closed || !hass || this.hass === hass) return;
    this.hass = hass;
    for (const tile of this._sceneTiles) tile.hass = hass;
    this._sync();
  }

  refreshShared(): void {
    this._sharedChanged();
  }

  _sharedChanged(): void {
    if (this._closed) return;
    if (lastSetup) {
      const freshZone = findZone(lastSetup, { zone_id: this.zid });
      const freshLamp = freshZone && (freshZone.lamps || []).find((l) => l.entity_id === this.entityId);
      if (!freshZone || !freshLamp) {
        this.sheet?.close();
        return;
      }
      this.zone = freshZone;
      this.lamp = freshLamp;
    }
    for (const tile of this._sceneTiles) tile.refreshShared?.();
    this._sync();
  }

  async _ensureLibrary(): Promise<void> {
    if (this._libraryLoaded || this._libraryLoading || !this.hass) return;
    this._libraryLoading = true;
    try {
      const res = await this.hass.callWS({ type: `${DOMAIN}/library`, zone_id: this.zid });
      if (this._closed) return;
      const { basesByKey, presetsByBase } = indexLibraryEffects(res?.scenes);
      this._basesByKey = basesByKey;
      this._presetsByBase = presetsByBase;
      preloadSceneImages(basesByKey.values());
      this._libraryLoaded = true;
      if (this._fxDraft && !this._fxDraft.fromLibrary) {
        const base = this._fxDraft.base;
        const preset = this._effectPresets(base)[0] || this._basesByKey.get(base);
        if (preset) {
          const prevSpeed = this._fxDraft.speed;
          const nextDraft = this._draftFromPreset(base, preset);
          if (this._fxSpeedCtl.dragging || this._fxSpeedTouched) nextDraft.speed = prevSpeed;
          this._fxDraft = nextDraft;
        }
      }
      this._sync();
    } catch {
      // Offline / fallback metadata already shown
    } finally {
      this._libraryLoading = false;
    }
  }

  _isOffline(): boolean {
    return isLightOffline(this.entityId, this._entityState());
  }

  async _pingLamp(): Promise<void> {
    if (this._closed || !this.hass || this._pinging) return;
    this._pinging = true;
    this._sync();
    try {
      const res = await this.hass.callWS({ type: `${DOMAIN}/ping_lamp`, entity_id: this.entityId });
      if (this._closed) return;
      if (res?.reachable) {
        clearLocalUnresponsive(this.entityId);
      } else {
        markLightUnresponsive(this.hass, this.entityId, { report: false });
        toast(t("picker_still_not_responding", this.hass, { name: this._lampName() }));
      }
    } catch (err) {
      if (!this._closed) toast(errorText(err));
    } finally {
      this._pinging = false;
      if (!this._closed) this._sync();
    }
  }

  async _exitEffectIfActive(force = false): Promise<boolean> {
    if (!force && !this._activeEffect()) return true;
    if (!this.hass) return false;
    const hass = this.hass;
    if (!this._clearingEffect) {
      this._clearingEffect = Promise.resolve(
        hass.callWS({
          type: `${DOMAIN}/set_lamp_effect`,
          zone_id: this.zid,
          entity_id: this.entityId,
          base: null,
        }),
      )
        .then(
          () => {
            if (shared.data?.lamp_effects) delete shared.data.lamp_effects[this.entityId];
            return true;
          },
          (err) => {
            toast(errorText(err));
            if (isDeliveryError(err)) markLightUnresponsive(hass, this.entityId, { report: false });
            return false;
          },
        )
        .finally(() => {
          this._clearingEffect = null;
        });
    }
    return this._clearingEffect;
  }

  async _sendLightCommand(data: Record<string, unknown>): Promise<void> {
    if (this._closed || !this.hass || this._isOffline()) return;
    this._fxSpeedCtl.cancel();
    const seq = ++this._cmdSeq;
    const hadPendingEffect = Boolean(this._pendingEffect?.base);
    this._clearPendingEffect();
    const ok = await this._exitEffectIfActive(hadPendingEffect);
    if (!ok || seq !== this._cmdSeq || this._closed || !this.hass) return;
    try {
      await this.hass.callService("light", "turn_on", data, { entity_id: this.entityId });
    } catch (err) {
      toast(errorText(err));
      if (isDeliveryError(err)) markLightUnresponsive(this.hass, this.entityId);
    }
  }

  _sendBrightness(pct: number): void {
    if (this._closed || !this.hass || this._isOffline()) return;
    const hass = this.hass;
    const brightness = pctToBri(pct, Boolean(this.lamp?.signify));
    catchToast(hass.callService("light", "turn_on", { brightness }, { entity_id: this.entityId }), (err) => {
      if (isDeliveryError(err)) markLightUnresponsive(hass, this.entityId);
    });
  }

  _clearPendingEffect(): void {
    if (this._pendingEffect?.timer != null) clearTimeout(this._pendingEffect.timer);
    this._pendingEffect = null;
  }

  _effectiveEffect(serverEffect: EffectBaseKey | null, unavailable = false): EffectBaseKey | null {
    const serverBase = serverEffect || null;
    if (unavailable) return null;
    if (this._pendingEffect) {
      if (serverBase === this._pendingEffect.base) {
        this._clearPendingEffect();
      } else {
        return this._pendingEffect.base;
      }
    }
    return serverBase;
  }

  _dispatchEffect(msg: { type: "scenic_zha/set_lamp_effect" } & WsCommandMap["scenic_zha/set_lamp_effect"]["req"], base: EffectBaseKey | null): void {
    if (!this.hass) return;
    const hass = this.hass;
    const seq = ++this._cmdSeq;
    this._clearPendingEffect();
    this._pendingEffect = { base, seq, timer: null };
    const req = Promise.resolve(hass.callWS(msg)).then(() => {
      if (this._pendingEffect?.seq !== seq || this._closed) return;
      const timer = setTimeout(() => {
        if (this._pendingEffect?.seq !== seq) return;
        this._pendingEffect = null;
        if (!this._closed) this._sync();
      }, 1200);
      (timer as unknown as { unref?: () => void })?.unref?.();
      this._pendingEffect.timer = timer;
    });
    catchToast(req, (err) => {
      const rolledBack = this._pendingEffect?.seq === seq;
      if (rolledBack) this._clearPendingEffect();
      if (isDeliveryError(err)) markLightUnresponsive(hass, this.entityId, { report: false });
      if (rolledBack && !this._closed) this._sync();
    });
  }

  _sendEffect(draft: EffectDraft | null): void {
    if (this._closed || !this.hass || !draft?.base || this._isOffline()) return;
    const bri = this._currentBrightnessPct();
    this._dispatchEffect(
      {
        type: `${DOMAIN}/set_lamp_effect`,
        zone_id: this.zid,
        entity_id: this.entityId,
        base: draft.base,
        speed: draft.speed,
        ...(bri ? { brightness: bri } : {}),
        ...effectColourPayload(draft),
      },
      draft.base,
    );
  }

  _stopEffect(): void {
    if (this._closed || !this.hass || this._isOffline()) return;
    this._fxSpeedCtl.cancel();
    this._dispatchEffect(
      {
        type: `${DOMAIN}/set_lamp_effect`,
        zone_id: this.zid,
        entity_id: this.entityId,
        base: null,
      },
      null,
    );
    this._sync();
  }

  _effectPresets(base: EffectBaseKey): EffectSceneEntry[] {
    return filterEffectPresets(this._presetsByBase.get(base), base, Boolean(this._caps?.hasColor));
  }

  _draftFromPreset(base: EffectBaseKey, preset: EffectSceneEntry | null | undefined): EffectDraft {
    const caps = this._caps || { hasColor: true, hasCt: true, ctMin: CT_MIN_KELVIN, ctMax: CT_MAX_KELVIN };
    const range = effectSpeedRange(this._basesByKey.get(base) || preset);
    const ct = colorTempFromScene(preset);
    const useWhite = Boolean(ct);
    const kelvin = ct ? Math.max(caps.ctMin, Math.min(caps.ctMax, Math.round(ct.kelvin))) : undefined;
    const rawXy = preset?.xy_colors?.[0];
    const xy: XyTuple | null =
      !useWhite && caps.hasColor && Array.isArray(rawXy) && rawXy.length === 2 ? [rawXy[0], rawXy[1]] : null;
    const fallbackRgbs = !useWhite && caps.hasColor && !xy && preset ? sceneRgbColors(preset) : [];
    const rgb: RgbTuple | null =
      Array.isArray(fallbackRgbs[0]) && fallbackRgbs[0].length >= 3
        ? [fallbackRgbs[0][0], fallbackRgbs[0][1], fallbackRgbs[0][2]]
        : null;
    const speed =
      (this._fxSpeedTouched || this._fxSpeedCtl.dragging) &&
      typeof this._fxDraft?.speed === "number" &&
      this._fxDraft.base === base
        ? this._fxDraft.speed
        : range.def;
    return { base, speed, white: useWhite, kelvin, xy, rgb, fromLibrary: Boolean(preset) };
  }

  _selectTab(id: PickerTab): void {
    if (this._tab === id) return;
    this._tab = id;
    if (id === "effects") void this._ensureLibrary();
    this._sync();
  }

  _sync(): void {
    if (this._closed) return;
    this._syncRev += 1;
  }

  private _onHeaderToggle = (): void => {
    const st = this._entityState();
    if (!this.hass || this._isOffline()) return;
    const hass = this.hass;
    ++this._cmdSeq;
    this._cancelPendingTimers();
    const nextSvc = st?.state === "on" ? "turn_off" : "turn_on";
    catchToast(hass.callService("light", nextSvc, {}, { entity_id: this.entityId }), (err) => {
      if (isDeliveryError(err)) markLightUnresponsive(hass, this.entityId);
    });
    this._sync();
  };

  private _onSettingsClick = (): void => {
    const target = (this.host?.isConnected ? this.host : null) || document.querySelector("home-assistant");
    const entityId = this.entityId;
    this.sheet?.close();
    target?.dispatchEvent(
      new CustomEvent("hass-more-info", {
        bubbles: true,
        composed: true,
        detail: { entityId },
      }),
    );
  };

  private _onCloseClick = (): void => {
    this.sheet?.close();
  };

  private _onBriInput = (ev: Event): void => {
    const slider = ev.currentTarget as HTMLInputElement;
    const val = Math.max(1, Math.min(100, Math.round(Number(slider.value) || 1)));
    this._briCtl.input(val);
    this._sync();
  };

  private _onBriChange = (ev: Event): void => {
    const slider = ev.currentTarget as HTMLInputElement;
    const val = Math.max(1, Math.min(100, Math.round(Number(slider.value) || 1)));
    this._briCtl.commit(val);
    this._sync();
  };

  private _currentHs(st: HassEntity | null = this._entityState()): { h: number; s: number } {
    const hs = this._hsCtl.value;
    if (hs) return hs;
    const attrs = st?.attributes;
    const liveColor = attrs?.color_mode === "xy" ? stateRgb(st) : null;
    if (liveColor) {
      const [h, s] = rgbToHsv(liveColor);
      return { h, s: s * 100 };
    }
    if (Array.isArray(attrs?.hs_color) && attrs.hs_color.length >= 2) {
      return { h: Number(attrs.hs_color[0]) || 0, s: Number(attrs.hs_color[1]) || 0 };
    }
    const fallback = stateRgb(st);
    if (fallback) {
      const [h, s] = rgbToHsv(fallback);
      return { h, s: s * 100 };
    }
    return { h: 35, s: 60 };
  }

  private _onTabKeyDown = (ev: KeyboardEvent): void => {
    if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight" && ev.key !== "Home" && ev.key !== "End") return;
    const tabBar = ev.currentTarget as HTMLElement;
    const buttons = [...tabBar.querySelectorAll<HTMLButtonElement>('[role="tab"]:not([hidden])')];
    const idx = buttons.indexOf(ev.target as HTMLButtonElement);
    if (idx < 0 || buttons.length < 2) return;
    ev.preventDefault();
    let nextIdx: number;
    if (ev.key === "Home") nextIdx = 0;
    else if (ev.key === "End") nextIdx = buttons.length - 1;
    else nextIdx = (idx + (ev.key === "ArrowRight" ? 1 : -1) + buttons.length) % buttons.length;
    const next = buttons[nextIdx];
    next.focus();
    next.click();
  };

  private _pickWheel(wheel: HTMLElement, ev: PointerEvent, commit = false): void {
    const rect = wheel.getBoundingClientRect();
    const r = rect.width / 2;
    if (!(r > 0)) return;
    const hs = wheelPointToHs(ev.clientX - (rect.left + r), ev.clientY - (rect.top + r), r);
    if (commit) this._hsCtl.commit(hs);
    else this._hsCtl.input(hs, { drag: false });
    this._sync();
  }

  private _onWheelPointerDown = (ev: PointerEvent): void => {
    if (ev.button !== 0 || this._isOffline()) return;
    ev.preventDefault();
    const wheel = ev.currentTarget as HTMLElement;
    this._wheelPointer = ev.pointerId;
    try {
      wheel.setPointerCapture(ev.pointerId);
    } catch {
      // ignore
    }
    this._pickWheel(wheel, ev, false);
  };

  private _onWheelPointerMove = (ev: PointerEvent): void => {
    if (this._wheelPointer !== ev.pointerId) return;
    this._pickWheel(ev.currentTarget as HTMLElement, ev, false);
  };

  private _onWheelPointerEnd = (ev: PointerEvent): void => {
    if (this._wheelPointer !== ev.pointerId) return;
    this._wheelPointer = null;
    if (ev.type === "pointerup") {
      this._pickWheel(ev.currentTarget as HTMLElement, ev, true);
    } else {
      this._hsCtl.cancel();
      this._sync();
    }
  };

  private _onWheelKeyDown = (ev: KeyboardEvent): void => {
    if (this._isOffline()) return;
    const hs = this._currentHs();
    const hueStep = ev.shiftKey ? 2 : 10;
    const wrapHue = (h: number): number => ((h % 360) + 360) % 360;
    const clampSat = (s: number): number => Math.max(0, Math.min(100, s));
    let nextHs: { h: number; s: number };
    if (ev.key === "ArrowLeft") {
      nextHs = { h: wrapHue(hs.h - hueStep), s: hs.s };
    } else if (ev.key === "ArrowRight") {
      nextHs = { h: wrapHue(hs.h + hueStep), s: hs.s };
    } else if (ev.key === "ArrowUp") {
      nextHs = { h: hs.h, s: clampSat(hs.s + 10) };
    } else if (ev.key === "ArrowDown") {
      nextHs = { h: hs.h, s: clampSat(hs.s - 10) };
    } else if (ev.key === "Home") {
      nextHs = { h: hs.h, s: 0 };
    } else if (ev.key === "End") {
      nextHs = { h: hs.h, s: 100 };
    } else {
      return;
    }
    ev.preventDefault();
    this._hsCtl.commit(nextHs);
    this._sync();
  };

  private _onSwatchClick = (sw: ColorQuickSwatch): void => {
    if (this._isOffline()) return;
    this._hsCtl.commit({ h: sw.hs[0], s: sw.hs[1] });
    this._sync();
  };

  private _pickCt(disc: HTMLElement, ev: PointerEvent, commit = false): void {
    const caps = this._caps;
    if (!caps) return;
    const rect = disc.getBoundingClientRect();
    const r = rect.width / 2;
    if (!(r > 0)) return;
    const { kelvin, xPct } = ctDiscPointToKelvin(
      ev.clientX - (rect.left + r),
      ev.clientY - (rect.top + r),
      r,
      caps.ctMin,
      caps.ctMax,
    );
    this._ctX = xPct;
    if (commit) this._ctCtl.commit(kelvin);
    else this._ctCtl.input(kelvin);
    this._sync();
  }

  private _onDiscPointerDown = (ev: PointerEvent): void => {
    if (ev.button !== 0 || this._isOffline()) return;
    ev.preventDefault();
    const disc = ev.currentTarget as HTMLElement;
    this._ctPointer = ev.pointerId;
    try {
      disc.setPointerCapture(ev.pointerId);
    } catch {
      // ignore
    }
    this._pickCt(disc, ev, false);
  };

  private _onDiscPointerMove = (ev: PointerEvent): void => {
    if (this._ctPointer !== ev.pointerId) return;
    this._pickCt(ev.currentTarget as HTMLElement, ev, false);
  };

  private _onDiscPointerEnd = (ev: PointerEvent): void => {
    if (this._ctPointer !== ev.pointerId) return;
    this._ctPointer = null;
    if (ev.type === "pointerup") {
      this._pickCt(ev.currentTarget as HTMLElement, ev, true);
    } else {
      this._ctCtl.cancel();
      this._sync();
    }
  };

  private _onDiscKeyDown = (ev: KeyboardEvent): void => {
    if (this._isOffline() || !this._caps) return;
    const cur = this._ctCtl.value ?? this._entityState()?.attributes?.color_temp_kelvin ?? 2700;
    let nextFrac: number;
    if (ev.key === "ArrowUp" || ev.key === "ArrowLeft") {
      nextFrac = kelvinToCtSliderFraction(cur, this._caps.ctMin, this._caps.ctMax) - 0.02;
    } else if (ev.key === "ArrowDown" || ev.key === "ArrowRight") {
      nextFrac = kelvinToCtSliderFraction(cur, this._caps.ctMin, this._caps.ctMax) + 0.02;
    } else if (ev.key === "PageUp") {
      nextFrac = kelvinToCtSliderFraction(cur, this._caps.ctMin, this._caps.ctMax) - 0.1;
    } else if (ev.key === "PageDown") {
      nextFrac = kelvinToCtSliderFraction(cur, this._caps.ctMin, this._caps.ctMax) + 0.1;
    } else if (ev.key === "Home") {
      nextFrac = 0;
    } else if (ev.key === "End") {
      nextFrac = 1;
    } else {
      return;
    }
    ev.preventDefault();
    this._ctX = null;
    this._ctCtl.commit(ctSliderFractionToKelvin(nextFrac, this._caps.ctMin, this._caps.ctMax));
    this._sync();
  };

  private _onCtChipClick = (kelvin: number): void => {
    if (this._isOffline()) return;
    this._ctX = null;
    this._ctCtl.commit(kelvin);
    this._sync();
  };

  private _onSelectEffect = (base: EffectBaseKey): void => {
    if (this._isOffline()) return;
    this._fxSpeedCtl.cancel();
    this._selectedEffectBase = base;
    this._fxSpeedTouched = false;
    const presets = this._effectPresets(base);
    this._fxDraft = this._draftFromPreset(base, presets[0] || this._basesByKey.get(base));
    this._sendEffect(this._fxDraft);
    this._sync();
  };

  private _onEffectImgLoad = (imgUrl: string): void => {
    if (!decodedSceneImages.has(imgUrl)) {
      decodedSceneImages.add(imgUrl);
      this._sync();
    }
  };

  private _onEffectImgError = (imgUrl: string): void => {
    if (!this._failedEffectImages.has(imgUrl)) {
      this._failedEffectImages.add(imgUrl);
      this._sync();
    }
  };

  private _onSelectPreset = (preset: EffectSceneEntry): void => {
    if (this._isOffline()) return;
    const chosenBase = this._fxDraft?.base || this._selectedEffectBase;
    if (!chosenBase) return;
    this._fxSpeedCtl.cancel();
    this._fxDraft = this._draftFromPreset(chosenBase, preset);
    this._sendEffect(this._fxDraft);
    this._sync();
  };

  private _onEffectSpeedInput = (step: number): void => {
    if (!this._fxDraft) return;
    const range = effectSpeedRange(this._basesByKey.get(this._fxDraft.base));
    this._fxSpeedTouched = true;
    this._fxDraft.speed = effectSpeedFromStep(step, range);
    this._fxSpeedCtl.input(this._fxDraft);
    this._sync();
  };

  private _onEffectSpeedChange = (step: number): void => {
    if (!this._fxDraft) return;
    const range = effectSpeedRange(this._basesByKey.get(this._fxDraft.base));
    this._fxSpeedTouched = true;
    this._fxDraft.speed = effectSpeedFromStep(step, range);
    this._fxSpeedCtl.commit(this._fxDraft, { hold: false });
    this._sync();
  };

  private _onStopEffect = (): void => {
    this._stopEffect();
  };

  private _syncSceneTiles(zoneScenes: SceneEntry[]): ScenicZhaSceneTile[] {
    const layout = shared.data?.layouts?.[this.zid];
    const { order } = sceneOrder(
      zoneScenes.map((s) => s.key),
      layout,
    );
    const byKey = new Map(zoneScenes.map((s) => [s.key, s]));
    const ordered = order.map((k) => byKey.get(k)).filter((s): s is SceneEntry => Boolean(s));
    const singleRoom = !this.zone?.umbrella && (this.zone?.lamps?.length ?? 0) === 1;
    const target = singleRoom ? ({ kind: "room" } as const) : ({ kind: "lamp", entity_id: this.entityId } as const);
    const sig = JSON.stringify([target, ordered]);
    if (sig !== this._scenesSig) {
      this._scenesSig = sig;
      const existing = new Map(this._sceneTiles.map((t) => [t.scene?.key ?? t._sceneKey, t]));
      this._sceneTiles = ordered.map((scene) => {
        const config = {
          type: "custom:scenic-zha-scene-tile",
          zone_id: this.zid,
          scene,
          select_entity_id: this.zone?.select_entity_id || null,
          room_light: this.zone?.light_entity_id || null,
          ...(singleRoom ? { member_entities: [this.entityId] } : {}),
          dynamic_switch: this.zone?.dynamic_switch_entity_id || null,
          target,
        };
        const tile = existing.get(scene.key) || (document.createElement("scenic-zha-scene-tile") as ScenicZhaSceneTile);
        tile._sceneKey = scene.key;
        tile.setConfig(config);
        if (this.hass) tile.hass = this.hass;
        return tile;
      });
    }
    return this._sceneTiles;
  }

  protected override willUpdate(_changed: PropertyValues): void {
    if (this._closed || !this.entityId) return;
    const st = this._entityState();
    const caps = (this._caps = lampCapabilities(this.lamp, st, this.zone));
    const zoneScenes = this._zoneScenes();
    const availableTabs: PickerTab[] = [];
    if (caps.hasColor) availableTabs.push("color");
    if (caps.hasCt) availableTabs.push("temp");
    if (caps.hasEffects) availableTabs.push("effects");
    if (zoneScenes.length > 0) availableTabs.push("scenes");
    if (!this._tab || !availableTabs.includes(this._tab)) {
      this._tab = availableTabs[0] || null;
      if (this._tab === "effects") void this._ensureLibrary();
    }
    if (this._tab === "scenes") {
      this._syncSceneTiles(zoneScenes);
    }
  }

  protected override updated(_changed: PropertyValues): void {
    if (this._tab === "effects") {
      const imgs = this.renderRoot.querySelectorAll<HTMLImageElement>("img.lp-fx-img:not(.ready)");
      let added = false;
      for (const img of imgs) {
        const src = img.getAttribute("src");
        if (src && img.complete && img.naturalWidth > 0) {
          decodedSceneImages.add(src);
          added = true;
        }
      }
      if (added) this._sync();
    }
  }

  protected override render(): TemplateResult | typeof nothing {
    if (this._closed || !this.entityId) return nothing;
    const st = this._entityState();
    const caps = (this._caps = this._caps || lampCapabilities(this.lamp, st, this.zone));
    const zoneScenes = this._zoneScenes();
    const stUnavailable = isStateUnavailable(st);
    const unresponsive = !stUnavailable && isLampUnresponsive(this.entityId, st);
    const unavailable = stUnavailable || unresponsive;
    const actualOn = st?.state === "on";
    const shownOn =
      !unavailable &&
      (actualOn ||
        this._briCtl.dragging ||
        this._wheelPointer != null ||
        this._ctPointer != null ||
        this._ctCtl.dragging);
    const serverEffect = shownOn ? this._activeEffect() : null;
    const activeEffect = this._effectiveEffect(serverEffect, unavailable);
    const rgb = this._liveRgb(st, shownOn);
    const label = this._lampName();
    const headIcon =
      st?.attributes?.icon ||
      (unavailable
        ? unresponsive
          ? "mdi:lightbulb-alert-outline"
          : "mdi:lightbulb-off-outline"
        : shownOn
          ? "mdi:lightbulb"
          : "mdi:lightbulb-outline");

    const livePct = this._currentBrightnessPct();
    let subtitle: string;
    if (unavailable) {
      subtitle = unresponsive ? t("state_not_responding", this.hass) : t("state_unavailable", this.hass);
    } else if (!shownOn) {
      subtitle = t("state_off", this.hass);
    } else {
      const pctStr = caps.dimmable && livePct ? `${livePct}%` : null;
      let detail: string | null = null;
      if (activeEffect) {
        detail = this._effectBaseName(activeEffect);
      } else {
        const own = lampScene(this.entityId);
        const singleRoom = !this.zone?.umbrella && (this.zone?.lamps?.length ?? 0) === 1;
        const roomSc = singleRoom
          ? activeZoneScene(this.hass, this.zid, this.zone?.select_entity_id, this.zone?.scenes)
          : null;
        if (own?.name) detail = own.name;
        else if (roomSc?.name) detail = roomSc.name;
        else if (this._ctCtl.value != null) detail = `${this._ctCtl.value} K`;
        else if (st?.attributes?.color_mode === "color_temp" && typeof st.attributes?.color_temp_kelvin === "number") {
          detail = `${Math.round(st.attributes.color_temp_kelvin)} K`;
        }
      }
      subtitle = [pctStr, detail].filter(Boolean).join(" · ") || t("state_on", this.hass);
    }

    const shownPct = shownOn ? (livePct ?? 100) : 0;

    const availableTabs: PickerTab[] = [];
    if (caps.hasColor) availableTabs.push("color");
    if (caps.hasCt) availableTabs.push("temp");
    if (caps.hasEffects) availableTabs.push("effects");
    if (zoneScenes.length > 0) availableTabs.push("scenes");
    const activeTab = this._tab && availableTabs.includes(this._tab) ? this._tab : availableTabs[0] || null;

    // Colour panel state
    const hs = this._currentHs(st);
    const wheelCoords = hsToWheelPct(hs.h, hs.s);
    const wheelThumbRgb = hsvToRgb(hs.h, hs.s / 100, 255) as RgbTuple;

    // Temp panel state
    const rawK = this._ctCtl.value ?? st?.attributes?.color_temp_kelvin ?? 2700;
    const kelvin = Math.max(caps.ctMin, Math.min(caps.ctMax, Math.round(Number(rawK) || 2700)));
    const stops: string[] = [];
    for (let i = 0; i <= 8; i++) {
      const sk = ctSliderFractionToKelvin(i / 8, caps.ctMin, caps.ctMax);
      stops.push(`rgb(${(kelvinToRgb(sk) || AMBER).join(", ")}) ${Math.round((i / 8) * 100)}%`);
    }
    const ctGrad = `linear-gradient(180deg, ${stops.join(", ")})`;
    const ctYPct = kelvinToCtSliderFraction(kelvin, caps.ctMin, caps.ctMax) * 100;
    const maxDx = Math.sqrt(Math.max(0, 2500 - (ctYPct - 50) ** 2));
    const ctXPct = Math.max(50 - maxDx, Math.min(50 + maxDx, this._ctX ?? 50));
    const ctThumbRgb = (kelvinToRgb(kelvin) || AMBER) as RgbTuple;
    const ctChips = kelvinQuickChips(caps.ctMin, caps.ctMax, this.hass);

    // Effects panel state
    const activeBase = this._effectiveEffect(serverEffect, unavailable);
    if (
      activeBase &&
      !this._fxSpeedCtl.dragging &&
      (!this._fxDraft || this._fxDraft.base !== activeBase)
    ) {
      this._selectedEffectBase = activeBase;
      this._fxSpeedTouched = false;
      const presets = this._effectPresets(activeBase);
      this._fxDraft = this._draftFromPreset(activeBase, presets[0] || this._basesByKey.get(activeBase));
    }
    const rawChosen = activeBase || this._selectedEffectBase;
    const chosenBase = rawChosen && caps.effectKeys.includes(rawChosen) ? rawChosen : null;
    if (chosenBase && (!this._fxDraft || this._fxDraft.base !== chosenBase)) {
      const presets = this._effectPresets(chosenBase);
      this._fxDraft = this._draftFromPreset(chosenBase, presets[0] || this._basesByKey.get(chosenBase));
    }
    const fxPresets = chosenBase ? this._effectPresets(chosenBase) : [];
    const fxRange = chosenBase ? effectSpeedRange(this._basesByKey.get(chosenBase)) : { min: 0, max: 1, def: 0.5 };
    const fxSpdStep = this._fxDraft ? nearestEffectSpeedStep(this._fxDraft.speed, fxRange) : 1;
    const effectButtons: EffectButtonModel[] = caps.effectKeys.map((base) => {
      const imgUrl = this._effectBaseImage(base);
      return {
        base,
        name: this._effectBaseName(base),
        icon: this._effectBaseIcon(base),
        imgUrl,
        imgFailed: Boolean(imgUrl && this._failedEffectImages.has(imgUrl)),
        imgReady: Boolean(imgUrl && decodedSceneImages.has(imgUrl)),
        active: activeBase === base,
      };
    });

    const lpClasses = ["lp", shownOn ? "on" : "", unavailable ? "unavailable" : ""].filter(Boolean).join(" ");
    const lpStyles = {
      "--light-rgb": rgb.join(", "),
      "--bulb-ink": inkFor(rgb),
    };

    const settingsLabel = t("picker_entity_settings", this.hass);
    const closeLabel = t("common_close", this.hass);

    return html`
      <div class=${lpClasses} style=${styleMap(lpStyles)}>
        <div class="lp-head">
          <button
            type="button"
            class="badge light lp-ic"
            ?disabled=${unavailable}
            aria-pressed=${String(shownOn)}
            aria-label=${t("state_toggle_name", this.hass, { name: label })}
            @click=${this._onHeaderToggle}
          >
            <ha-icon icon=${headIcon}></ha-icon>
          </button>
          <div class="lp-titles">
            <div class="lp-name">${label}</div>
            <div class="lp-sub">${subtitle}</div>
          </div>
          <button
            type="button"
            class="lp-act"
            title=${settingsLabel}
            aria-label=${settingsLabel}
            @click=${this._onSettingsClick}
          >
            <ha-icon icon="mdi:cog"></ha-icon>
          </button>
          <button
            type="button"
            class="lp-act"
            title=${closeLabel}
            aria-label=${closeLabel}
            @click=${this._onCloseClick}
          >
            <ha-icon icon="mdi:close"></ha-icon>
          </button>
        </div>

        <div class="lp-offline" ?hidden=${!unavailable}>
          <ha-icon icon="mdi:alert-circle-outline"></ha-icon>
          <span class="lp-offline-msg">
            ${unresponsive ? t("picker_not_responding_msg", this.hass) : t("picker_offline_msg", this.hass)}
          </span>
          <button
            type="button"
            class="lp-retry"
            ?disabled=${this._pinging}
            @click=${() => void this._pingLamp()}
          >
            ${this._pinging ? t("picker_checking", this.hass) : t("picker_retry", this.hass)}
          </button>
        </div>

        <div class="lp-bar" ?hidden=${!caps.dimmable}>
          <input
            type="range"
            class="lp-bri"
            min="1"
            max="100"
            step="1"
            ?disabled=${unavailable}
            aria-label=${t("state_brightness_of_name", this.hass, { name: label })}
            aria-valuetext=${unavailable ? "—" : shownOn ? `${shownPct}%` : t("state_off", this.hass)}
            value=${this._briCtl.dragging ? nothing : String(shownPct || 1)}
            .value=${this._briCtl.dragging ? nothing : live(String(shownPct || 1))}
            style=${`--pct: ${shownPct}%`}
            @input=${this._onBriInput}
            @change=${this._onBriChange}
          />
          <span class="lp-pct">${unavailable ? "—" : shownOn ? `${shownPct}%` : t("state_off", this.hass)}</span>
        </div>

        <div
          class="lp-tabs"
          role="tablist"
          ?hidden=${availableTabs.length < 2}
          @keydown=${this._onTabKeyDown}
        >
          ${TAB_DEFS.map(([id, tabKey, icon]) => {
            const has = availableTabs.includes(id);
            const selected = id === activeTab;
            return html`
              <button
                type="button"
                class="lp-tab"
                role="tab"
                id=${`lp-tab-${id}`}
                aria-controls=${`lp-panel-${id}`}
                tabindex=${selected ? 0 : -1}
                ?hidden=${!has}
                aria-selected=${String(selected)}
                @click=${() => this._selectTab(id)}
              >
                <ha-icon icon=${icon}></ha-icon>
                <span>${t(tabKey, this.hass)}</span>
              </button>
            `;
          })}
        </div>

        ${renderColorPanel({
          hidden: activeTab !== "color",
          inert: unavailable,
          unavailable,
          hs,
          thumbLeftPct: wheelCoords.xPct,
          thumbTopPct: wheelCoords.yPct,
          thumbRgb: wheelThumbRgb,
          lang: this.hass,
          onWheelPointerDown: this._onWheelPointerDown,
          onWheelPointerMove: this._onWheelPointerMove,
          onWheelPointerUp: this._onWheelPointerEnd,
          onWheelPointerCancel: this._onWheelPointerEnd,
          onWheelKeyDown: this._onWheelKeyDown,
          onSwatchClick: this._onSwatchClick,
        })}

        ${renderTempPanel({
          hidden: activeTab !== "temp",
          inert: unavailable,
          unavailable,
          ctMin: caps.ctMin,
          ctMax: caps.ctMax,
          kelvin,
          ctGrad,
          thumbLeftPct: ctXPct,
          thumbTopPct: ctYPct,
          thumbRgb: ctThumbRgb,
          shownOn,
          chips: ctChips,
          lang: this.hass,
          onDiscPointerDown: this._onDiscPointerDown,
          onDiscPointerMove: this._onDiscPointerMove,
          onDiscPointerUp: this._onDiscPointerEnd,
          onDiscPointerCancel: this._onDiscPointerEnd,
          onDiscKeyDown: this._onDiscKeyDown,
          onChipClick: this._onCtChipClick,
        })}

        ${renderEffectsPanel({
          hidden: activeTab !== "effects",
          inert: unavailable,
          unavailable,
          effectButtons,
          chosenBase,
          activeBase,
          presets: fxPresets,
          draft: this._fxDraft,
          hasColor: Boolean(caps.hasColor),
          spdStep: fxSpdStep,
          lang: this.hass,
          onSelectEffect: this._onSelectEffect,
          onImgLoad: this._onEffectImgLoad,
          onImgError: this._onEffectImgError,
          onSelectPreset: this._onSelectPreset,
          onSpeedInput: this._onEffectSpeedInput,
          onSpeedChange: this._onEffectSpeedChange,
          onStopEffect: this._onStopEffect,
        })}

        ${renderScenesPanel({
          hidden: activeTab !== "scenes",
          inert: unavailable,
          unavailable,
          tiles: this._sceneTiles,
          lang: this.hass,
        })}
      </div>
    `;
  }
}

export {
  ALL_EFFECT_KEYS,
  CT_ONLY_EFFECTS,
  EFFECT_META,
  ScenicZhaLightPicker as LightPickerSheet,
  ctDiscPointToKelvin,
  ctSliderFractionToKelvin,
  hsToWheelPct,
  initialPickerTab,
  kelvinQuickChips,
  kelvinToCtSliderFraction,
  lampCapabilities,
  wheelPointToHs,
};
