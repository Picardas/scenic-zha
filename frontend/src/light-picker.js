import { AMBER, CT_HARD_MAX_KELVIN, CT_HARD_MIN_KELVIN, CT_MAX_KELVIN, CT_MIN_KELVIN, barColourState, colorTempFromScene, hsvToRgb, inkFor, kelvinToRgb, rgbToHsv, shownColour, stateRgb } from "./colors.js";
import { DOMAIN, haIcon, mk } from "./constants.js";
import { decodedSceneImages, preloadSceneImages, sceneImageUrl } from "./images.js";
import { EFFECT_SPEED_STEPS, effectColourPayload, effectSpeedFromStep, effectSpeedRange, filterEffectPresets, indexLibraryEffects, isEffectPresetActive, nearestEffectSpeedStep, sceneOrder } from "./library.js";
import { SLIDER_CSS, pctToBri } from "./light-bar.js";
import { clearLocalUnresponsive, isDeliveryError, isLampUnresponsive, isLightOffline, isStateUnavailable, markLightUnresponsive } from "./offline.js";
import { chipButton, openSheet } from "./sheet.js";
import { openPickers, shared } from "./state.js";
import { activeZoneScene, catchToast, errorText, findZone, lampScene, lastSetup, toast, unwatchShared, watchShared } from "./store.js";
import { CHIP_CSS, ICON_BADGE_CSS, RANGE_SLIDER_CSS, makeRangeSlider } from "./ui.js";

// ---- Light picker --------------------------------------------------------

const CT_ONLY_EFFECTS = ["candle", "sparkle", "glisten"];
const ALL_EFFECT_KEYS = [
  "candle", "fire", "glisten", "sparkle", "underwater",
  "cosmos", "sunbeam", "enchant", "prism", "opal",
];
const EFFECT_META = {
  candle: { name: "Candle", icon: "mdi:candle" },
  fire: { name: "Fireplace", icon: "mdi:fire" },
  glisten: { name: "Glisten", icon: "mdi:shimmer" },
  sparkle: { name: "Sparkle", icon: "mdi:creation" },
  underwater: { name: "Underwater", icon: "mdi:waves" },
  cosmos: { name: "Cosmos", icon: "mdi:star-four-points" },
  sunbeam: { name: "Sunbeam", icon: "mdi:weather-sunny" },
  enchant: { name: "Enchant", icon: "mdi:auto-fix" },
  prism: { name: "Prism", icon: "mdi:diamond-stone" },
  opal: { name: "Opal", icon: "mdi:blur" },
};
const COLOR_MODES = ["hs", "xy", "rgb", "rgbw", "rgbww"];
const KELVIN_QUICK_PRESETS = [
  [1000, "Ember"],
  [1500, "Candle"],
  [2000, "Warm"],
  [2700, "Soft"],
  [3500, "Neutral"],
  [4500, "Bright"],
  [6500, "Daylight"],
  [12000, "Sky"],
  [20000, "Ice"],
];
const COLOR_QUICK_SWATCHES = [
  { name: "Red", hs: [0, 96] },
  { name: "Coral", hs: [16, 85] },
  { name: "Amber", hs: [38, 92] },
  { name: "Mint", hs: [152, 72] },
  { name: "Cyan", hs: [188, 86] },
  { name: "Azure", hs: [220, 88] },
  { name: "Violet", hs: [272, 82] },
  { name: "Magenta", hs: [318, 84] },
];

// Screen-space (dx, dy) from colour wheel centre -> { h: 0..360, s: 0..100 }
// matching CSS `conic-gradient(from 90deg, #ff0000, #ffff00, ..., #ff0000)`.
function wheelPointToHs(dx, dy, radius) {
  const x = Number(dx) || 0;
  const y = Number(dy) || 0;
  const r = Number(radius) || 0;
  const dist = Math.hypot(x, y);
  const s = r > 0 ? Math.min(1, dist / r) * 100 : 0;
  const h = dist > 0 ? ((Math.atan2(y, x) * 180) / Math.PI + 360) % 360 : 0;
  return { h, s };
}

function hsToWheelPct(h, s) {
  const rad = ((((Number(h) || 0) % 360) + 360) % 360) * (Math.PI / 180);
  const r = Math.max(0, Math.min(1, (Number(s) || 0) / 100));
  return { xPct: 50 + r * 50 * Math.cos(rad), yPct: 50 + r * 50 * Math.sin(rad) };
}

function ctSliderFractionToKelvin(t, ctMin, ctMax) {
  const lo = Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Number(ctMin) || CT_MIN_KELVIN));
  const hi = Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Number(ctMax) || CT_MAX_KELVIN));
  if (hi <= lo) return Math.round(lo);
  const f = Math.max(0, Math.min(1, Number(t) || 0));
  const maxMired = 1_000_000 / lo;
  const minMired = 1_000_000 / hi;
  const mired = maxMired + f * (minMired - maxMired);
  return Math.max(Math.round(lo), Math.min(Math.round(hi), Math.round(1_000_000 / mired)));
}

function kelvinToCtSliderFraction(kelvin, ctMin, ctMax) {
  const lo = Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Number(ctMin) || CT_MIN_KELVIN));
  const hi = Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Number(ctMax) || CT_MAX_KELVIN));
  if (hi <= lo) return 0;
  const k = Math.max(lo, Math.min(hi, Number(kelvin) || lo));
  const maxMired = 1_000_000 / lo;
  const minMired = 1_000_000 / hi;
  const mired = 1_000_000 / k;
  return Math.max(0, Math.min(1, (maxMired - mired) / (maxMired - minMired)));
}

// Screen-space (dx, dy) from Temp disc centre -> { kelvin, xPct, yPct }
// clamped inside the circle with warmest (ctMin) at top and coolest (ctMax) at bottom.
function ctDiscPointToKelvin(dx, dy, radius, ctMin, ctMax) {
  const x = Number(dx) || 0;
  const y = Number(dy) || 0;
  const r = Number(radius) || 0;
  const dist = Math.hypot(x, y);
  const scale = r > 0 && dist > r ? r / dist : 1;
  const cx = x * scale;
  const cy = y * scale;
  const frac = r > 0 ? Math.max(0, Math.min(1, (cy + r) / (2 * r))) : 0;
  return {
    kelvin: ctSliderFractionToKelvin(frac, ctMin, ctMax),
    xPct: r > 0 ? 50 + (cx / r) * 50 : 50,
    yPct: r > 0 ? 50 + (cy / r) * 50 : 50,
  };
}

/**
 * Derives a lamp's dimming, colour, Kelvin range, and Hue effect capabilities
 * from its setup metadata, live HA entity state, and parent zone fallback.
 */
function lampCapabilities(lamp, entityState, zone) {
  const attrs = entityState?.attributes || {};
  const modes = Array.isArray(attrs.supported_color_modes) ? attrs.supported_color_modes : [];
  const dimmable = lamp?.kind !== "on_off" && !(modes.length > 0 && modes.every((m) => m === "onoff"));
  const kindColor = lamp?.kind === "dynamic" || lamp?.kind === "color";
  let hasColor;
  let hasCt;
  if (modes.length) {
    hasColor = modes.some((m) => COLOR_MODES.includes(m));
    hasCt = modes.includes("color_temp");
  } else {
    hasColor = kindColor;
    hasCt = lamp?.kind === "color_temp" || (kindColor && zone?.ct_min_kelvin != null && zone?.ct_max_kelvin != null);
  }
  const validKelvin = (v) => {
    const n = Number(v);
    return Number.isFinite(n) && n > 0
      ? Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Math.round(n)))
      : null;
  };
  let ctMin = validKelvin(attrs.min_color_temp_kelvin) ?? validKelvin(zone?.ct_min_kelvin) ?? CT_MIN_KELVIN;
  let ctMax = validKelvin(attrs.max_color_temp_kelvin) ?? validKelvin(zone?.ct_max_kelvin) ?? CT_MAX_KELVIN;
  if (ctMin > ctMax) [ctMin, ctMax] = [ctMax, ctMin];
  const hasEffects = Boolean(lamp?.hue_effects) && (hasColor || hasCt);
  const effectKeys = !hasEffects ? [] : (hasColor ? [...ALL_EFFECT_KEYS] : [...CT_ONLY_EFFECTS]);
  return { dimmable, hasColor, hasCt, ctMin, ctMax, hasEffects, effectKeys };
}

function initialPickerTab(caps, entityState, { activeEffect = null, hasScenes = false } = {}) {
  if (activeEffect && entityState?.state === "on" && caps?.hasEffects) return "effects";
  if (entityState?.attributes?.color_mode === "color_temp" && caps?.hasCt) return "temp";
  if (caps?.hasColor) return "color";
  if (caps?.hasCt) return "temp";
  if (caps?.hasEffects) return "effects";
  if (hasScenes) return "scenes";
  return null;
}

function kelvinQuickChips(ctMin, ctMax) {
  const lo = Number(ctMin) || CT_MIN_KELVIN;
  const hi = Number(ctMax) || CT_MAX_KELVIN;
  return KELVIN_QUICK_PRESETS
    .filter(([kelvin]) => kelvin >= lo && kelvin <= hi)
    .map(([kelvin, label]) => ({ kelvin, label }));
}

const LIGHT_PICKER_CSS = `
  .lp { --tt-card: var(--ha-card-background, var(--card-background-color, #fff));
        --tt-groove: inset 0 1px 2px rgba(0, 0, 0, 0.14);
        --light-rgb: ${AMBER};
        display: flex; flex-direction: column; color: var(--primary-text-color); padding-bottom: 16px; }
  .lp [hidden] { display: none !important; }
  ${ICON_BADGE_CSS}
  .lp-head { display: flex; align-items: center; gap: 12px; padding: 16px 16px 14px 20px;
             border-bottom: 1px solid var(--divider-color); transition: background 200ms; }
  .lp.on .lp-head { background: linear-gradient(120deg, color-mix(in srgb, rgb(var(--light-rgb)) 22%, transparent), transparent 84%); }
  .lp-ic:disabled { opacity: 0.45; }
  .lp-titles { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
  .lp-name { font-size: 18px; font-weight: 600; line-height: 22px; letter-spacing: -0.01em;
             white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .lp-sub { font-size: 12.5px; line-height: 16px; color: var(--secondary-text-color); font-variant-numeric: tabular-nums;
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .lp.on .lp-sub { color: color-mix(in srgb, rgb(var(--light-rgb)) 36%, var(--primary-text-color)); }
  .lp-act { flex: none; width: 34px; height: 34px; border: 0; border-radius: 50%; padding: 0; cursor: pointer;
            display: grid; place-items: center; --mdc-icon-size: 19px; color: var(--secondary-text-color);
            background: color-mix(in srgb, var(--primary-text-color) 7%, transparent);
            -webkit-tap-highlight-color: transparent; transition: background-color 140ms, color 140ms; }
  .lp-act:hover { background: color-mix(in srgb, var(--primary-text-color) 13%, transparent); color: var(--primary-text-color); }
  .lp-act:focus { outline: none; }
  .lp-act:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .lp-bar { display: flex; align-items: center; gap: 12px; padding: 14px 20px 10px; }
  .lp-pct { flex: none; min-width: 38px; text-align: right; font-size: 13px; font-weight: 600;
            font-variant-numeric: tabular-nums; color: var(--secondary-text-color); }
  .lp.on .lp-pct { color: var(--primary-text-color); }
  ${SLIDER_CSS}
  .lp-bri { --bar-h: 32px; --bar-r: 10px; }
  .lp:not(.on) .lp-bri { --fill: 150, 150, 150; --thumb: transparent; --thumb-shadow: none; }
  .lp-tabs { display: flex; gap: 4px; margin: 4px 20px 0; padding: 4px; border-radius: 14px;
             background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); }
  .lp-tab { flex: 1; min-width: 0; border: 0; border-radius: 10px; padding: 7px 6px; cursor: pointer;
            background: transparent; color: var(--secondary-text-color); font: inherit; font-size: 12.5px; font-weight: 600;
            display: flex; align-items: center; justify-content: center; gap: 5px; --mdc-icon-size: 16px;
            -webkit-tap-highlight-color: transparent; transition: background 150ms, color 150ms, box-shadow 150ms; }
  .lp-tab[aria-selected="true"] { background: var(--tt-card); color: var(--primary-text-color);
                                  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.14), inset 0 0 0 1px color-mix(in srgb, var(--divider-color) 70%, transparent); }
  .lp-tab:focus { outline: none; }
  .lp-tab:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
  .lp-panel { padding: 16px 20px 4px; }
  .lp.unavailable .lp-panel { opacity: 0.45; pointer-events: none; }
  .lp-offline { display: flex; align-items: center; gap: 10px; margin: 12px 20px 0; padding: 10px 12px;
                border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 6%, transparent);
                font-size: 13px; line-height: 17px; color: var(--secondary-text-color); }
  .lp-offline ha-icon { flex: none; --mdc-icon-size: 18px; color: var(--warning-color, var(--secondary-text-color)); }
  .lp-offline-msg { flex: 1; min-width: 0; }
  .lp-retry { flex: none; border: 1px solid var(--divider-color); border-radius: 999px; padding: 5px 12px;
              background: var(--tt-card); color: var(--primary-color); font: inherit; font-size: 12.5px; font-weight: 600;
              cursor: pointer; -webkit-tap-highlight-color: transparent; transition: background 140ms, border-color 140ms; }
  .lp-retry:hover:not(:disabled) { border-color: color-mix(in srgb, var(--primary-color) 45%, var(--divider-color)); }
  .lp-retry:disabled { opacity: 0.55; cursor: default; }
  .lp-retry:focus { outline: none; }
  .lp-retry:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  /* Colour wheel */
  .lp-wheel-wrap { display: flex; flex-direction: column; align-items: center; gap: 16px; }
  .lp-wheel { position: relative; width: 216px; height: 216px; border-radius: 50%; touch-action: none; cursor: crosshair;
              background: radial-gradient(circle, #fff 0%, rgba(255, 255, 255, 0) 70%),
                          conic-gradient(from 90deg, #ff0000, #ffff00, #00ff00, #00ffff, #0000ff, #ff00ff, #ff0000);
              box-shadow: 0 4px 18px rgba(0, 0, 0, 0.2), inset 0 0 0 1px rgba(0, 0, 0, 0.14); }
  .lp-thumb { position: absolute; width: 28px; height: 28px; border-radius: 50%; box-sizing: border-box;
              border: 3px solid #fff; transform: translate(-50%, -50%); pointer-events: none;
              box-shadow: 0 2px 8px rgba(0, 0, 0, 0.36), inset 0 0 0 1px rgba(0, 0, 0, 0.14); }
  .lp-swatches { display: flex; flex-wrap: wrap; justify-content: center; gap: 10px; width: 100%; }
  .lp-sw { width: 32px; height: 32px; border-radius: 50%; border: 0; padding: 0; cursor: pointer;
           box-shadow: 0 2px 6px rgba(0, 0, 0, 0.2), inset 0 0 0 2px rgba(255, 255, 255, 0.55);
           -webkit-tap-highlight-color: transparent; transition: scale 90ms; }
  .lp-sw:active:not(:disabled) { scale: 0.92; }
  .lp-sw:focus { outline: none; }
  .lp-sw:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  /* Temp */
  .lp-temp-wrap { display: flex; flex-direction: column; align-items: center; gap: 14px; }
  .lp-ct-disc { position: relative; width: 216px; height: 216px; border-radius: 50%; touch-action: none; cursor: crosshair;
                background: var(--ct-grad);
                box-shadow: 0 4px 18px rgba(0, 0, 0, 0.2), inset 0 0 0 1px rgba(0, 0, 0, 0.14); }
  .lp-ct-disc:focus { outline: none; }
  .lp-ct-disc:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .lp-k-val { text-align: center; font-size: 15px; font-weight: 600; line-height: 20px;
              color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  .lp-k-chips { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; }
  .lp-k-chip { display: inline-flex; align-items: center; gap: 6px; padding: 6px 11px; border-radius: 999px;
               border: 1px solid var(--divider-color); background: var(--tt-card); color: var(--primary-text-color);
               font: inherit; font-size: 12.5px; font-weight: 500; cursor: pointer;
               -webkit-tap-highlight-color: transparent; transition: border-color 140ms, background 140ms; }
  .lp-k-chip[aria-pressed="true"] { border-color: var(--primary-color); color: var(--primary-color);
                                    background: color-mix(in srgb, var(--primary-color) 11%, var(--tt-card)); }
  .lp-k-chip:focus { outline: none; }
  .lp-k-chip:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .lp-k-dot { width: 12px; height: 12px; border-radius: 50%; flex: none;
              box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.18); }
  .lp-k-num { font-size: 11.5px; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  .lp-k-chip[aria-pressed="true"] .lp-k-num { color: color-mix(in srgb, var(--primary-color) 80%, var(--secondary-text-color)); }
  /* Effects */
  .lp-fx-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(106px, 1fr)); gap: 8px; }
  .lp-fx-btn { display: flex; align-items: center; gap: 8px; padding: 10px 10px; border-radius: 12px;
               border: 1px solid var(--divider-color); background: var(--tt-card); color: var(--primary-text-color);
               font: inherit; font-size: 13px; font-weight: 500; cursor: pointer; text-align: left; min-width: 0;
               --mdc-icon-size: 18px; -webkit-tap-highlight-color: transparent;
               transition: border-color 140ms, background 140ms, box-shadow 140ms; }
  .lp-fx-btn span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
  .lp-fx-btn ha-icon { flex: none; color: var(--secondary-text-color); }
  .lp-fx-btn[aria-pressed="true"] { border-color: var(--primary-color);
                                    background: color-mix(in srgb, var(--primary-color) 12%, var(--tt-card));
                                    box-shadow: 0 2px 8px -3px color-mix(in srgb, var(--primary-color) 45%, transparent); }
  .lp-fx-btn[aria-pressed="true"] ha-icon { color: var(--primary-color); }
  .lp-fx-btn.has-img { padding: 7px 10px 7px 8px; gap: 7px; }
  .lp-fx-thumb { position: relative; width: 26px; height: 26px; border-radius: 50%; flex: none; overflow: hidden;
                 display: grid; place-items: center;
                 background: color-mix(in srgb, var(--primary-text-color) 8%, transparent);
                 box-shadow: 0 1px 4px rgba(0, 0, 0, 0.28), inset 0 0 0 1px rgba(255, 255, 255, 0.22); }
  .lp-fx-img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; border-radius: 50%; opacity: 0; }
  .lp-fx-img.ready { opacity: 1; }
  .lp-fx-btn[aria-pressed="true"] .lp-fx-thumb {
    box-shadow: 0 0 0 1.5px var(--primary-color), 0 2px 6px rgba(0, 0, 0, 0.28);
  }
  .lp-fx-btn:focus { outline: none; }
  .lp-fx-btn:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .lp-fx-ctl { margin-top: 14px; padding: 12px 14px; border-radius: 14px; display: flex; flex-direction: column; gap: 12px;
               background: color-mix(in srgb, var(--primary-text-color) 4%, var(--tt-card));
               border: 1px solid var(--divider-color); }
  .lp-fx-row { display: flex; align-items: center; gap: 10px; }
  .lp-fx-lbl { font-size: 12.5px; font-weight: 600; color: var(--secondary-text-color); flex: none; min-width: 48px; }
  .lp-fx-presets { display: flex; flex-wrap: wrap; gap: 6px; }
  ${CHIP_CSS}
  .lp-fx-ctl .chip { --chip-h: 30px; --chip-pad: 4px 11px; --chip-r: 15px; font-size: 12.5px; }
  ${RANGE_SLIDER_CSS}
  .lp-fx-row .lp-pct { min-width: 52px; }
  .lp-fx-stop { align-self: flex-start; border: 1px solid var(--divider-color); border-radius: 999px;
                padding: 6px 14px; background: var(--tt-card); color: var(--primary-text-color);
                font: inherit; font-size: 13px; font-weight: 500; cursor: pointer; }
  .lp-fx-stop:hover:not(:disabled) { border-color: var(--error-color, #db4437); color: var(--error-color, #db4437); }
  .lp-fx-stop:focus { outline: none; }
  .lp-fx-stop:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  /* Scenes */
  .lp-scenes { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
  .lp-scenes > scenic-zha-scene-tile { height: 118px; min-width: 0; }
  @media (max-width: 600px) { .lp-head { padding-top: 10px; } }
  @media (prefers-reduced-motion: reduce) { .lp-head, .lp-tab, .lp-sw { transition: none !important; } }
`;



function openLightPicker(hass, zone, lamp, { host = null } = {}) {
  const picker = new LightPickerSheet(hass, zone, lamp, { host });
  picker.open();
  return picker;
}

function makeThrottledControl(onSend, { onExpire = null, holdMs = 1200, throttleMs = 150 } = {}) {
  let timer = null;
  let holdTimer = null;
  const ctl = {
    dragging: false,
    value: null,
    input(val, { drag = true } = {}) {
      if (drag) ctl.dragging = true;
      ctl.value = val;
      clearTimeout(holdTimer);
      holdTimer = null;
      if (!timer) {
        timer = setTimeout(() => {
          timer = null;
          if (ctl.value != null) onSend(ctl.value);
        }, throttleMs);
      }
    },
    commit(val, { hold = holdMs > 0 } = {}) {
      clearTimeout(timer);
      timer = null;
      ctl.dragging = false;
      ctl.value = val;
      onSend(val);
      clearTimeout(holdTimer);
      holdTimer = hold
        ? setTimeout(() => {
          holdTimer = null;
          ctl.value = null;
          onExpire?.();
        }, holdMs)
        : null;
      if (!hold) ctl.value = null;
    },
    cancelThrottle() {
      clearTimeout(timer);
      timer = null;
    },
    cancel() {
      clearTimeout(timer);
      timer = null;
      clearTimeout(holdTimer);
      holdTimer = null;
      ctl.dragging = false;
      ctl.value = null;
    },
  };
  return ctl;
}

/**
 * Bottom-sheet/dialog controller for an individual lamp: brightness, colour wheel,
 * colour temperature, Hue effects, and per-lamp scene tiles.
 */
class LightPickerSheet {
  constructor(hass, zone, lamp, { host = null } = {}) {
    this.hass = hass;
    this.zone = zone;
    this.zid = String(zone?.zone_id ?? "");
    this.lamp = lamp;
    this.entityId = lamp?.entity_id || "";
    this.host = host;
    this._closed = false;
    this._wheelPointer = null;
    this._ctPointer = null;
    this._ctX = null;
    const expire = () => this._sync();
    this._briCtl = makeThrottledControl((pct) => this._sendBrightness(pct), { onExpire: expire });
    this._hsCtl = makeThrottledControl(
      (hs) => this._sendLightCommand({ hs_color: [Math.round(hs.h * 10) / 10, Math.round(hs.s * 10) / 10] }),
      { onExpire: expire },
    );
    this._ctCtl = makeThrottledControl(
      (k) => this._sendLightCommand({ color_temp_kelvin: k }),
      { onExpire: () => { this._ctX = null; this._sync(); } },
    );
    this._fxSpeedCtl = makeThrottledControl((draft) => this._sendEffect(draft), { holdMs: 0 });
    this._cmdSeq = 0;
    this._clearingEffect = null;
    this._libraryLoaded = false;
    this._libraryLoading = false;
    this._presetsByBase = new Map();
    this._basesByKey = new Map();
    this._selectedEffectBase = null;
    this._pendingEffect = null;
    this._fxDraft = null;
    this._fxSpeedTouched = false;
    this._sceneTiles = [];
    this._scenesSig = null;
    this._fxGridSig = null;
    this._fxCtlSig = null;
    this._fxLastSpdStep = null;
    this._kChipsSig = null;
    this._tab = null;
    this._caps = null;
  }

  _entityState() {
    return this.hass?.states?.[this.entityId] || null;
  }

  _lampName() {
    return this.lamp?.name || this._entityState()?.attributes?.friendly_name || this.entityId;
  }

  _zoneScenes() {
    const list = shared.data?.zone_scenes?.[this.zid] ?? this.zone?.scenes;
    return Array.isArray(list) ? list : [];
  }

  _activeEffect() {
    const raw = shared.data?.lamp_effects?.[this.entityId];
    return typeof raw === "string" && raw ? raw : null;
  }

  _effectBaseName(base) {
    return this._basesByKey.get(base)?.name || EFFECT_META[base]?.name || base;
  }

  _effectBaseIcon(base) {
    return this._basesByKey.get(base)?.icon || EFFECT_META[base]?.icon || "mdi:shimmer";
  }

  _effectBaseImage(base) {
    return sceneImageUrl(this._basesByKey.get(base))
      || sceneImageUrl(this._zoneScenes().find((s) => s.kind === "effect" && s.key === base))
      || null;
  }

  _currentBrightnessPct() {
    if (this._briCtl.value != null) return this._briCtl.value;
    const st = this._entityState();
    if (st?.state === "on" && typeof st.attributes?.brightness === "number") {
      return Math.max(1, Math.min(100, Math.round((st.attributes.brightness / 255) * 100)));
    }
    return null;
  }

  _liveRgb(entityState, shownOn) {
    if (this._hsCtl.value) return hsvToRgb(this._hsCtl.value.h, this._hsCtl.value.s / 100, 255);
    if (this._ctCtl.value != null) return shownColour(kelvinToRgb(this._ctCtl.value));
    if (!shownOn) return AMBER;
    const live = stateRgb(entityState);
    if (live) return shownColour(live);
    const own = lampScene(this.entityId);
    if (own) return barColourState(own, entityState, []).rgb;
    return AMBER;
  }

  open() {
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
    this._buildDom();
    this.sheet = openSheet({ title: "", label: this._lampName(), body: this._wrap, wide: false });
    this.sheet.addEventListener("close", () => this._cleanup(), { once: true });
    openPickers.add(this);
    watchShared(this.hass, this);
    if (this._closed) return;
    this._sync();
    if (this._tab === "effects") this._ensureLibrary();
  }

  _cancelPendingTimers() {
    this._briCtl.cancel();
    this._hsCtl.cancel();
    this._ctCtl.cancel();
    this._fxSpeedCtl.cancel();
    this._clearPendingEffect();
    this._wheelPointer = null;
    this._ctPointer = null;
    this._ctX = null;
  }

  _cleanup() {
    this._closed = true;
    openPickers.delete(this);
    unwatchShared(this);
    this._cancelPendingTimers();
    this._sceneTiles = [];
    this._wrap = null;
    this.sheet = null;
  }

  setHass(hass) {
    if (this._closed || !hass || this.hass === hass) return;
    this.hass = hass;
    for (const tile of this._sceneTiles) tile.hass = hass;
    this._sync();
  }

  _sharedChanged() {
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

  async _ensureLibrary() {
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
      this._fxCtlSig = null;
      this._sync();
    } catch {
      // Offline / fallback metadata already shown
    } finally {
      this._libraryLoading = false;
    }
  }

  _isOffline() {
    return isLightOffline(this.entityId, this._entityState());
  }

  async _pingLamp() {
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
        toast(`${this._lampName()} is still not responding`);
      }
    } catch (err) {
      if (!this._closed) toast(errorText(err));
    } finally {
      this._pinging = false;
      if (!this._closed) this._sync();
    }
  }

  async _exitEffectIfActive(force = false) {
    if (!force && !this._activeEffect()) return true;
    if (!this._clearingEffect) {
      this._clearingEffect = Promise.resolve(
        this.hass.callWS({
          type: `${DOMAIN}/set_lamp_effect`,
          zone_id: this.zid,
          entity_id: this.entityId,
          base: null,
        }),
      ).then(() => {
        if (shared.data?.lamp_effects) delete shared.data.lamp_effects[this.entityId];
        return true;
      }, (err) => {
        toast(errorText(err));
        if (isDeliveryError(err)) markLightUnresponsive(this.hass, this.entityId, { report: false });
        return false;
      }).finally(() => {
        this._clearingEffect = null;
      });
    }
    return this._clearingEffect;
  }

  async _sendLightCommand(data) {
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

  _sendBrightness(pct) {
    if (this._closed || !this.hass || this._isOffline()) return;
    const brightness = pctToBri(pct, Boolean(this.lamp?.signify));
    catchToast(
      this.hass.callService("light", "turn_on", { brightness }, { entity_id: this.entityId }),
      (err) => { if (isDeliveryError(err)) markLightUnresponsive(this.hass, this.entityId); },
    );
  }

  _clearPendingEffect() {
    clearTimeout(this._pendingEffect?.timer);
    this._pendingEffect = null;
  }

  _effectiveEffect(serverEffect, unavailable = false) {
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

  _dispatchEffect(msg, base) {
    const seq = ++this._cmdSeq;
    this._clearPendingEffect();
    this._pendingEffect = { base, seq, timer: null };
    const req = Promise.resolve(this.hass.callWS(msg)).then(() => {
      if (this._pendingEffect?.seq !== seq || this._closed) return;
      const timer = setTimeout(() => {
        if (this._pendingEffect?.seq !== seq) return;
        this._pendingEffect = null;
        if (!this._closed) {
          this._fxCtlSig = null;
          this._sync();
        }
      }, 1200);
      timer?.unref?.();
      this._pendingEffect.timer = timer;
    });
    catchToast(req, (err) => {
      const rolledBack = this._pendingEffect?.seq === seq;
      if (rolledBack) this._clearPendingEffect();
      if (isDeliveryError(err)) markLightUnresponsive(this.hass, this.entityId, { report: false });
      if (rolledBack && !this._closed) {
        this._fxCtlSig = null;
        this._sync();
      }
    });
  }

  _sendEffect(draft) {
    if (this._closed || !this.hass || !draft?.base || this._isOffline()) return;
    const bri = this._currentBrightnessPct();
    this._dispatchEffect({
      type: `${DOMAIN}/set_lamp_effect`,
      zone_id: this.zid,
      entity_id: this.entityId,
      base: draft.base,
      speed: draft.speed,
      ...(bri ? { brightness: bri } : {}),
      ...effectColourPayload(draft),
    }, draft.base);
  }

  _stopEffect() {
    if (this._closed || !this.hass || this._isOffline()) return;
    this._fxSpeedCtl.cancel();
    this._dispatchEffect({
      type: `${DOMAIN}/set_lamp_effect`,
      zone_id: this.zid,
      entity_id: this.entityId,
      base: null,
    }, null);
    this._sync();
  }

  _effectPresets(base) {
    return filterEffectPresets(this._presetsByBase.get(base), base, Boolean(this._caps?.hasColor));
  }

  _draftFromPreset(base, preset) {
    const caps = this._caps || { hasColor: true, hasCt: true, ctMin: CT_MIN_KELVIN, ctMax: CT_MAX_KELVIN };
    const range = effectSpeedRange(this._basesByKey.get(base) || preset);
    const ct = colorTempFromScene(preset);
    const useWhite = Boolean(ct);
    const kelvin = useWhite
      ? Math.max(caps.ctMin, Math.min(caps.ctMax, Math.round(ct.kelvin)))
      : null;
    const xy = !useWhite && caps.hasColor && Array.isArray(preset?.xy_colors?.[0]) && preset.xy_colors[0].length === 2
      ? [...preset.xy_colors[0]]
      : null;
    const rgb = !useWhite && caps.hasColor && !xy && Array.isArray(preset?.rgb_colors?.[0]) && preset.rgb_colors[0].length >= 3
      ? [...preset.rgb_colors[0]]
      : null;
    const speed = (this._fxSpeedTouched || this._fxSpeedCtl.dragging)
      && typeof this._fxDraft?.speed === "number"
      && this._fxDraft.base === base
      ? this._fxDraft.speed
      : range.def;
    return { base, speed, white: useWhite, kelvin, xy, rgb, fromLibrary: Boolean(preset) };
  }

  _buildDom() {
    const style = mk("style", { textContent: LIGHT_PICKER_CSS });
    const headIcon = haIcon("mdi:lightbulb-outline");
    const iconBtn = mk("button", { type: "button", className: "badge light lp-ic" }, headIcon);
    iconBtn.addEventListener("click", () => {
      const st = this._entityState();
      if (!this.hass || this._isOffline()) return;
      ++this._cmdSeq;
      this._cancelPendingTimers();
      const nextSvc = st?.state === "on" ? "turn_off" : "turn_on";
      catchToast(
        this.hass.callService("light", nextSvc, {}, { entity_id: this.entityId }),
        (err) => { if (isDeliveryError(err)) markLightUnresponsive(this.hass, this.entityId); },
      );
    });
    const nameEl = mk("div", { className: "lp-name" });
    const subEl = mk("div", { className: "lp-sub" });
    const settingsBtn = mk("button", {
      type: "button", className: "lp-act", title: "Entity settings",
    }, haIcon("mdi:cog"));
    settingsBtn.setAttribute("aria-label", "Entity settings");
    settingsBtn.addEventListener("click", () => {
      const target = (this.host?.isConnected ? this.host : null) || document.querySelector("home-assistant");
      const entityId = this.entityId;
      this.sheet?.close();
      target?.dispatchEvent(new CustomEvent("hass-more-info", {
        bubbles: true,
        composed: true,
        detail: { entityId },
      }));
    });
    const closeBtn = mk("button", { type: "button", className: "lp-act", title: "Close" }, haIcon("mdi:close"));
    closeBtn.setAttribute("aria-label", "Close");
    closeBtn.addEventListener("click", () => this.sheet?.close());
    const head = mk(
      "div", { className: "lp-head" },
      iconBtn,
      mk("div", { className: "lp-titles" }, nameEl, subEl),
      settingsBtn,
      closeBtn,
    );

    // Brightness bar (hidden for non-dimmable lights)
    const briSlider = mk("input", { type: "range", className: "lp-bri", min: 1, max: 100, step: 1 });
    const pctEl = mk("span", { className: "lp-pct" });
    briSlider.addEventListener("input", () => {
      const val = Math.max(1, Math.min(100, Math.round(Number(briSlider.value) || 1)));
      this._briCtl.input(val);
      this._sync();
    });
    briSlider.addEventListener("change", () => {
      const val = Math.max(1, Math.min(100, Math.round(Number(briSlider.value) || 1)));
      this._briCtl.commit(val);
      this._sync();
    });
    const bar = mk("div", { className: "lp-bar" }, briSlider, pctEl);

    // Tabs
    const tabBar = mk("div", { className: "lp-tabs", role: "tablist" });
    tabBar.addEventListener("keydown", (ev) => {
      if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
      const buttons = [...tabBar.querySelectorAll('[role="tab"]:not([hidden])')];
      const idx = buttons.indexOf(ev.target);
      if (idx < 0 || buttons.length < 2) return;
      ev.preventDefault();
      const next = buttons[(idx + (ev.key === "ArrowRight" ? 1 : -1) + buttons.length) % buttons.length];
      next.focus();
      next.click();
    });
    const tabDefs = [
      ["color", "Colour", "mdi:palette"],
      ["temp", "Temp", "mdi:white-balance-sunny"],
      ["effects", "Effects", "mdi:shimmer"],
      ["scenes", "Scenes", "mdi:palette-swatch-outline"],
    ];
    const tabBtns = {};
    for (const [id, label, icon] of tabDefs) {
      const btn = mk("button", { type: "button", className: "lp-tab" }, haIcon(icon), mk("span", { textContent: label }));
      btn.setAttribute("role", "tab");
      btn.setAttribute("aria-selected", "false");
      btn.addEventListener("click", () => this._selectTab(id));
      tabBtns[id] = btn;
      tabBar.append(btn);
    }

    // Colour panel
    const wheelThumb = mk("span", { className: "lp-thumb" });
    const wheel = mk("div", { className: "lp-wheel" }, wheelThumb);
    wheel.setAttribute("aria-label", "Colour wheel");
    const pickWheel = (ev, commit = false) => {
      const rect = wheel.getBoundingClientRect();
      const r = rect.width / 2;
      if (!(r > 0)) return;
      const hs = wheelPointToHs(ev.clientX - (rect.left + r), ev.clientY - (rect.top + r), r);
      if (commit) this._hsCtl.commit(hs);
      else this._hsCtl.input(hs, { drag: false });
      this._sync();
    };
    wheel.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0 || this._isOffline()) return;
      ev.preventDefault();
      this._wheelPointer = ev.pointerId;
      try { wheel.setPointerCapture(ev.pointerId); } catch { /* ignore */ }
      pickWheel(ev, false);
    });
    wheel.addEventListener("pointermove", (ev) => {
      if (this._wheelPointer !== ev.pointerId) return;
      pickWheel(ev, false);
    });
    const endWheel = (ev) => {
      if (this._wheelPointer !== ev.pointerId) return;
      this._wheelPointer = null;
      if (ev.type === "pointerup") pickWheel(ev, true);
      else {
        this._hsCtl.cancel();
        this._sync();
      }
    };
    wheel.addEventListener("pointerup", endWheel);
    wheel.addEventListener("pointercancel", endWheel);
    const swatchBtns = COLOR_QUICK_SWATCHES.map((sw) => {
      const rgb = hsvToRgb(sw.hs[0], sw.hs[1] / 100, 255);
      const btn = mk("button", { type: "button", className: "lp-sw", title: sw.name });
      btn.setAttribute("aria-label", sw.name);
      btn.style.background = `rgb(${rgb.join(", ")})`;
      btn.addEventListener("click", () => {
        if (this._isOffline()) return;
        this._hsCtl.commit({ h: sw.hs[0], s: sw.hs[1] });
        this._sync();
      });
      return btn;
    });
    const colorPanel = mk(
      "div", { className: "lp-panel" },
      mk("div", { className: "lp-wheel-wrap" }, wheel, mk("div", { className: "lp-swatches" }, ...swatchBtns)),
    );

    // Temp panel
    const ctThumb = mk("span", { className: "lp-thumb" });
    const ctDisc = mk("div", { className: "lp-ct-disc", tabIndex: 0 }, ctThumb);
    ctDisc.setAttribute("role", "slider");
    ctDisc.setAttribute("aria-label", "Colour temperature");
    const pickCt = (ev, commit = false) => {
      const rect = ctDisc.getBoundingClientRect();
      const r = rect.width / 2;
      if (!(r > 0)) return;
      const { kelvin, xPct } = ctDiscPointToKelvin(
        ev.clientX - (rect.left + r),
        ev.clientY - (rect.top + r),
        r,
        this._caps.ctMin,
        this._caps.ctMax,
      );
      this._ctX = xPct;
      if (commit) this._ctCtl.commit(kelvin);
      else this._ctCtl.input(kelvin);
      this._sync();
    };
    ctDisc.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0 || this._isOffline()) return;
      ev.preventDefault();
      this._ctPointer = ev.pointerId;
      try { ctDisc.setPointerCapture(ev.pointerId); } catch { /* ignore */ }
      pickCt(ev, false);
    });
    ctDisc.addEventListener("pointermove", (ev) => {
      if (this._ctPointer !== ev.pointerId) return;
      pickCt(ev, false);
    });
    const endCt = (ev) => {
      if (this._ctPointer !== ev.pointerId) return;
      this._ctPointer = null;
      if (ev.type === "pointerup") pickCt(ev, true);
      else {
        this._ctCtl.cancel();
        this._sync();
      }
    };
    ctDisc.addEventListener("pointerup", endCt);
    ctDisc.addEventListener("pointercancel", endCt);
    ctDisc.addEventListener("keydown", (ev) => {
      if (this._isOffline() || !this._caps) return;
      const cur = this._ctCtl.value ?? this._entityState()?.attributes?.color_temp_kelvin ?? 2700;
      let nextFrac = null;
      if (ev.key === "ArrowUp" || ev.key === "ArrowLeft") {
        nextFrac = kelvinToCtSliderFraction(cur, this._caps.ctMin, this._caps.ctMax) - 0.02;
      } else if (ev.key === "ArrowDown" || ev.key === "ArrowRight") {
        nextFrac = kelvinToCtSliderFraction(cur, this._caps.ctMin, this._caps.ctMax) + 0.02;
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
    });
    const kelvinValEl = mk("div", { className: "lp-k-val" });
    const kChipsWrap = mk("div", { className: "lp-k-chips" });
    const tempPanel = mk(
      "div", { className: "lp-panel" },
      mk("div", { className: "lp-temp-wrap" }, ctDisc, kelvinValEl, kChipsWrap),
    );

    // Effects panel
    const fxGrid = mk("div", { className: "lp-fx-grid" });
    const fxCtl = mk("div", { className: "lp-fx-ctl", hidden: true });
    const effectsPanel = mk("div", { className: "lp-panel" }, fxGrid, fxCtl);

    // Scenes panel
    const scenesGrid = mk("div", { className: "lp-scenes" });
    const scenesPanel = mk("div", { className: "lp-panel" }, scenesGrid);

    // Offline / unresponsive status banner with explicit Retry check
    const offlineMsg = mk("span", { className: "lp-offline-msg" });
    const retryBtn = mk("button", { type: "button", className: "lp-retry", textContent: "Retry" });
    retryBtn.addEventListener("click", () => this._pingLamp());
    const offlineBar = mk("div", { className: "lp-offline", hidden: true }, haIcon("mdi:alert-circle-outline"), offlineMsg, retryBtn);

    const root = mk(
      "div", { className: "lp" },
      style,
      head,
      offlineBar,
      bar,
      tabBar,
      colorPanel,
      tempPanel,
      effectsPanel,
      scenesPanel,
    );
    this._wrap = root;
    this._el = {
      root, iconBtn, headIcon, nameEl, subEl, offlineBar, offlineMsg, retryBtn, bar, briSlider, pctEl,
      tabBar, tabBtns,
      panels: { color: colorPanel, temp: tempPanel, effects: effectsPanel, scenes: scenesPanel },
      wheel, wheelThumb, swatchBtns,
      kelvinValEl, ctDisc, ctThumb, kChipsWrap,
      fxGrid, fxCtl,
      scenesGrid,
    };
  }

  _selectTab(id) {
    if (this._tab === id) return;
    this._tab = id;
    if (id === "effects") this._ensureLibrary();
    this._sync();
  }

  _sync() {
    if (this._closed || !this._el) return;
    const st = this._entityState();
    const caps = (this._caps = lampCapabilities(this.lamp, st, this.zone));
    const zoneScenes = this._zoneScenes();
    const stUnavailable = isStateUnavailable(st);
    const unresponsive = !stUnavailable && isLampUnresponsive(this.entityId, st);
    const unavailable = stUnavailable || unresponsive;
    const actualOn = st?.state === "on";
    const shownOn = !unavailable && (actualOn || this._briCtl.dragging || this._wheelPointer != null || this._ctPointer != null || this._ctCtl.dragging);
    const serverEffect = shownOn ? this._activeEffect() : null;
    const activeEffect = this._effectiveEffect(serverEffect, unavailable);
    const rgb = this._liveRgb(st, shownOn);
    const {
      root, iconBtn, headIcon, nameEl, subEl, offlineBar, offlineMsg, retryBtn, bar, briSlider, pctEl,
      tabBar, tabBtns, panels, wheelThumb, swatchBtns, kelvinValEl, ctDisc, ctThumb, kChipsWrap,
      fxGrid, fxCtl, scenesGrid,
    } = this._el;

    root.classList.toggle("on", shownOn);
    root.classList.toggle("unavailable", unavailable);
    root.style.setProperty("--light-rgb", rgb.join(", "));
    root.style.setProperty("--bulb-ink", inkFor(rgb));

    const label = this._lampName();
    nameEl.textContent = label;
    headIcon.setAttribute(
      "icon",
      st?.attributes?.icon || (unavailable
        ? (unresponsive ? "mdi:lightbulb-alert-outline" : "mdi:lightbulb-off-outline")
        : (shownOn ? "mdi:lightbulb" : "mdi:lightbulb-outline")),
    );

    if (offlineBar) {
      offlineBar.hidden = !unavailable;
      if (unavailable) {
        offlineMsg.textContent = unresponsive
          ? "Light isn't responding to commands"
          : "Light is offline or unavailable";
        retryBtn.disabled = Boolean(this._pinging);
        retryBtn.textContent = this._pinging ? "Checking…" : "Retry";
      }
    }

    const livePct = this._currentBrightnessPct();
    let subtitle;
    if (unavailable) {
      subtitle = unresponsive ? "Not responding" : "Unavailable";
    } else if (!shownOn) {
      subtitle = "Off";
    } else {
      const pctStr = caps.dimmable && livePct ? `${livePct}%` : null;
      let detail = null;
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
      subtitle = [pctStr, detail].filter(Boolean).join(" · ") || "On";
    }
    subEl.textContent = subtitle;

    // Header icon toggle & brightness bar
    iconBtn.disabled = unavailable;
    iconBtn.setAttribute("aria-pressed", String(shownOn));
    iconBtn.setAttribute("aria-label", `Toggle ${label}`);
    bar.hidden = !caps.dimmable;
    if (caps.dimmable) {
      briSlider.disabled = unavailable;
      briSlider.setAttribute("aria-label", `Brightness of ${label}`);
      const shownPct = shownOn ? (livePct ?? 100) : 0;
      if (!this._briCtl.dragging) briSlider.value = shownPct || 1;
      briSlider.style.setProperty("--pct", `${shownPct}%`);
      pctEl.textContent = unavailable ? "—" : shownOn ? `${shownPct}%` : "Off";
    }

    // Tabs
    const availableTabs = [];
    if (caps.hasColor) availableTabs.push("color");
    if (caps.hasCt) availableTabs.push("temp");
    if (caps.hasEffects) availableTabs.push("effects");
    if (zoneScenes.length > 0) availableTabs.push("scenes");
    if (!availableTabs.includes(this._tab)) {
      this._tab = availableTabs[0] || null;
      if (this._tab === "effects") this._ensureLibrary();
    }
    tabBar.hidden = availableTabs.length < 2;
    for (const [id, btn] of Object.entries(tabBtns)) {
      const has = availableTabs.includes(id);
      btn.hidden = !has;
      btn.setAttribute("aria-selected", String(id === this._tab));
      panels[id].hidden = id !== this._tab;
      panels[id].toggleAttribute("inert", unavailable);
    }

    // Colour tab
    if (this._tab === "color") {
      let hs = this._hsCtl.value;
      if (!hs) {
        const attrs = st?.attributes;
        const live = attrs?.color_mode === "xy" ? stateRgb(st) : null;
        if (live) {
          const [h, s] = rgbToHsv(live);
          hs = { h, s: s * 100 };
        } else if (Array.isArray(attrs?.hs_color) && attrs.hs_color.length >= 2) {
          hs = { h: Number(attrs.hs_color[0]) || 0, s: Number(attrs.hs_color[1]) || 0 };
        } else {
          const fallback = stateRgb(st);
          if (fallback) {
            const [h, s] = rgbToHsv(fallback);
            hs = { h, s: s * 100 };
          } else {
            hs = { h: 35, s: 60 };
          }
        }
      }
      const { xPct, yPct } = hsToWheelPct(hs.h, hs.s);
      wheelThumb.style.left = `${xPct}%`;
      wheelThumb.style.top = `${yPct}%`;
      wheelThumb.style.background = `rgb(${hsvToRgb(hs.h, hs.s / 100, 255).join(", ")})`;
      for (const btn of swatchBtns) btn.disabled = unavailable;
    }

    // Temp tab
    if (this._tab === "temp") {
      const rawK = this._ctCtl.value ?? st?.attributes?.color_temp_kelvin ?? 2700;
      const k = Math.max(caps.ctMin, Math.min(caps.ctMax, Math.round(Number(rawK) || 2700)));
      kelvinValEl.textContent = `${k} K`;
      const stops = [];
      for (let i = 0; i <= 8; i++) {
        const sk = ctSliderFractionToKelvin(i / 8, caps.ctMin, caps.ctMax);
        stops.push(`rgb(${kelvinToRgb(sk).join(", ")}) ${Math.round((i / 8) * 100)}%`);
      }
      ctDisc.style.setProperty("--ct-grad", `linear-gradient(180deg, ${stops.join(", ")})`);
      ctDisc.setAttribute("aria-valuemin", String(caps.ctMin));
      ctDisc.setAttribute("aria-valuemax", String(caps.ctMax));
      ctDisc.setAttribute("aria-valuenow", String(k));
      ctDisc.setAttribute("aria-valuetext", `${k} K`);
      ctDisc.setAttribute("aria-disabled", String(unavailable));
      ctDisc.tabIndex = unavailable ? -1 : 0;
      const yPct = kelvinToCtSliderFraction(k, caps.ctMin, caps.ctMax) * 100;
      const maxDx = Math.sqrt(Math.max(0, 2500 - (yPct - 50) ** 2));
      const xPct = Math.max(50 - maxDx, Math.min(50 + maxDx, this._ctX ?? 50));
      ctThumb.style.left = `${xPct}%`;
      ctThumb.style.top = `${yPct}%`;
      ctThumb.style.background = `rgb(${kelvinToRgb(k).join(", ")})`;
      const chips = kelvinQuickChips(caps.ctMin, caps.ctMax);
      const kSig = JSON.stringify([caps.ctMin, caps.ctMax]);
      if (kSig !== this._kChipsSig) {
        this._kChipsSig = kSig;
        kChipsWrap.replaceChildren(...chips.map((chip) => {
          const dot = mk("span", { className: "lp-k-dot" });
          dot.style.background = `rgb(${kelvinToRgb(chip.kelvin).join(", ")})`;
          const btn = mk(
            "button", { type: "button", className: "lp-k-chip" },
            dot,
            mk("span", { textContent: chip.label }),
            mk("span", { className: "lp-k-num", textContent: `${chip.kelvin} K` }),
          );
          btn.dataset.kelvin = String(chip.kelvin);
          btn.addEventListener("click", () => {
            if (this._isOffline()) return;
            this._ctX = null;
            this._ctCtl.commit(chip.kelvin);
            this._sync();
          });
          return btn;
        }));
      }
      for (const btn of kChipsWrap.children) {
        const ck = Number(btn.dataset.kelvin);
        btn.disabled = unavailable;
        btn.setAttribute("aria-pressed", String(shownOn && Math.abs(ck - k) <= 60));
      }
    }

    // Effects tab
    if (this._tab === "effects") {
      this._syncEffects(caps, serverEffect, unavailable, fxGrid, fxCtl);
    }

    // Scenes tab
    if (this._tab === "scenes") {
      this._syncScenes(zoneScenes, unavailable, scenesGrid);
    }
  }

  _syncEffects(caps, activeEffect, unavailable, fxGrid, fxCtl) {
    const activeBase = this._effectiveEffect(activeEffect, unavailable);
    if (activeBase && !this._fxSpeedCtl.dragging && (!this._fxDraft || this._fxDraft.base !== activeBase)) {
      this._selectedEffectBase = activeBase;
      this._fxSpeedTouched = false;
      const presets = this._effectPresets(activeBase);
      this._fxDraft = this._draftFromPreset(activeBase, presets[0] || this._basesByKey.get(activeBase));
    }
    const chosenBase = activeBase || this._selectedEffectBase;

    const baseImages = caps.effectKeys.map((base) => this._effectBaseImage(base));
    const gridSig = JSON.stringify([caps.effectKeys, this._libraryLoaded, baseImages]);
    if (gridSig !== this._fxGridSig) {
      this._fxGridSig = gridSig;
      const fxButtons = caps.effectKeys.map((base, idx) => {
        const btn = mk("button", { type: "button", className: "lp-fx-btn" });
        const iconEl = haIcon(this._effectBaseIcon(base));
        const imgUrl = baseImages[idx];
        if (imgUrl) {
          btn.classList.add("has-img");
          iconEl.hidden = true;
          const imgProps = { className: "lp-fx-img", alt: "", width: 26, height: 26 };
          if (!decodedSceneImages.has(imgUrl)) {
            imgProps.loading = "lazy";
            imgProps.decoding = "async";
          }
          const img = mk("img", imgProps);
          const thumb = mk("span", { className: "lp-fx-thumb" }, img);
          img.addEventListener("load", () => {
            decodedSceneImages.add(imgUrl);
            img.classList.add("ready");
          }, { once: true });
          img.addEventListener("error", () => {
            btn.classList.remove("has-img");
            thumb.hidden = true;
            iconEl.hidden = false;
          }, { once: true });
          img.src = imgUrl;
          if (decodedSceneImages.has(imgUrl) || (img.complete && img.naturalWidth > 0)) {
            decodedSceneImages.add(imgUrl);
            img.classList.add("ready");
          }
          btn.append(thumb, iconEl, mk("span", { textContent: this._effectBaseName(base) }));
        } else {
          btn.append(iconEl, mk("span", { textContent: this._effectBaseName(base) }));
        }
        btn.dataset.base = base;
        btn.addEventListener("click", () => {
          if (this._isOffline()) return;
          this._fxSpeedCtl.cancel();
          this._selectedEffectBase = base;
          this._fxSpeedTouched = false;
          const presets = this._effectPresets(base);
          this._fxDraft = this._draftFromPreset(base, presets[0] || this._basesByKey.get(base));
          this._fxCtlSig = null;
          this._sendEffect(this._fxDraft);
          this._sync();
        });
        return btn;
      });
      fxGrid.replaceChildren(...fxButtons);
    }
    for (const btn of fxGrid.children) {
      btn.disabled = unavailable;
      btn.setAttribute("aria-pressed", String(activeBase === btn.dataset.base));
    }

    if (!chosenBase || !caps.effectKeys.includes(chosenBase)) {
      fxCtl.hidden = true;
      return;
    }
    fxCtl.hidden = false;
    if (!this._fxDraft || this._fxDraft.base !== chosenBase) {
      const presets = this._effectPresets(chosenBase);
      this._fxDraft = this._draftFromPreset(chosenBase, presets[0] || this._basesByKey.get(chosenBase));
    }
    const draft = this._fxDraft;
    const presets = this._effectPresets(chosenBase);
    const range = effectSpeedRange(this._basesByKey.get(chosenBase));
    const spdStep = nearestEffectSpeedStep(draft.speed, range);
    const ctlSig = JSON.stringify([chosenBase, activeBase, unavailable, this._libraryLoaded, presets.map((p) => p.key), draft.white, draft.kelvin, draft.xy]);
    if (this._fxSpeedCtl.dragging) return;
    if (ctlSig === this._fxCtlSig && spdStep === this._fxLastSpdStep) return;
    this._fxCtlSig = ctlSig;
    this._fxLastSpdStep = spdStep;

    const parts = [];
    if (presets.length) {
      const chips = presets.map((p) => {
        const btn = chipButton(
          p.chip_name || p.name || "Default",
          () => {
            if (this._isOffline()) return;
            this._fxSpeedCtl.cancel();
            this._fxDraft = this._draftFromPreset(chosenBase, p);
            this._fxCtlSig = null;
            this._sendEffect(this._fxDraft);
            this._sync();
          },
          { pressed: isEffectPresetActive(p, draft, { hasColor: Boolean(this._caps?.hasColor), base: draft?.base }) },
        );
        btn.disabled = unavailable;
        return btn;
      });
      parts.push(mk("div", { className: "lp-fx-presets" }, ...chips));
    }
    const spdVal = mk("span", { className: "lp-pct", textContent: `${spdStep} / ${EFFECT_SPEED_STEPS}` });
    const { wrap: spdWrap } = makeRangeSlider({
      min: 1, max: EFFECT_SPEED_STEPS, step: 1, value: spdStep, ariaLabel: "Effect speed", disabled: unavailable, ticks: EFFECT_SPEED_STEPS,
      onInput: (step) => {
        this._fxSpeedTouched = true;
        draft.speed = effectSpeedFromStep(step, range);
        spdVal.textContent = `${step} / ${EFFECT_SPEED_STEPS}`;
        this._fxSpeedCtl.input(draft);
      },
      onChange: (step) => {
        this._fxSpeedTouched = true;
        draft.speed = effectSpeedFromStep(step, range);
        spdVal.textContent = `${step} / ${EFFECT_SPEED_STEPS}`;
        this._fxSpeedCtl.commit(draft, { hold: false });
        this._sync();
      },
    });
    parts.push(mk("label", { className: "lp-fx-row" }, mk("span", { className: "lp-fx-lbl", textContent: "Speed" }), spdWrap, spdVal));
    if (activeBase) {
      const stopBtn = mk("button", { type: "button", className: "lp-fx-stop", textContent: "Stop effect", disabled: unavailable });
      stopBtn.addEventListener("click", () => this._stopEffect());
      parts.push(stopBtn);
    }
    fxCtl.replaceChildren(...parts);
  }

  _syncScenes(zoneScenes, unavailable, scenesGrid) {
    const layout = shared.data?.layouts?.[this.zid];
    const { order } = sceneOrder(zoneScenes.map((s) => s.key), layout);
    const byKey = new Map(zoneScenes.map((s) => [s.key, s]));
    const ordered = order.map((k) => byKey.get(k)).filter(Boolean);
    const singleRoom = !this.zone?.umbrella && (this.zone?.lamps?.length ?? 0) === 1;
    const target = singleRoom ? { kind: "room" } : { kind: "lamp", entity_id: this.entityId };
    const sig = JSON.stringify([target, ordered]);
    if (sig !== this._scenesSig) {
      this._scenesSig = sig;
      const existing = new Map((this._sceneTiles || []).map((t) => [t.scene?.key ?? t._sceneKey, t]));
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
        const tile = existing.get(scene.key) || document.createElement("scenic-zha-scene-tile");
        tile._sceneKey = scene.key;
        tile.setConfig(config);
        if (this.hass) tile.hass = this.hass;
        return tile;
      });
      if (this._sceneTiles.length !== scenesGrid.children.length || this._sceneTiles.some((el, i) => el !== scenesGrid.children[i])) {
        scenesGrid.replaceChildren(...this._sceneTiles);
      }
    }
    scenesGrid.setAttribute("aria-disabled", String(unavailable));
  }
}

export { ALL_EFFECT_KEYS, CT_ONLY_EFFECTS, LightPickerSheet, ctDiscPointToKelvin, ctSliderFractionToKelvin, hsToWheelPct, initialPickerTab, kelvinQuickChips, kelvinToCtSliderFraction, lampCapabilities, openLightPicker, wheelPointToHs };
