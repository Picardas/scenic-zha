import { CT_HARD_MAX_KELVIN, CT_HARD_MIN_KELVIN, CT_MAX_KELVIN, CT_MIN_KELVIN } from "./colors.ts";
import { EFFECT_ICONS } from "./constants.ts";
import type { EffectBaseKey, HassEntity, HsTuple, LampEntry, ZoneEntry } from "./types.ts";

export const CT_ONLY_EFFECTS: readonly EffectBaseKey[] = ["candle", "sparkle", "glisten"];

export const ALL_EFFECT_KEYS: readonly EffectBaseKey[] = [
  "candle",
  "fire",
  "glisten",
  "sparkle",
  "underwater",
  "cosmos",
  "sunbeam",
  "enchant",
  "prism",
  "opal",
];

export interface EffectMetaEntry {
  name: string;
  icon: string;
}

export const EFFECT_META: Record<EffectBaseKey, EffectMetaEntry> = {
  candle: { name: "Candle", icon: EFFECT_ICONS.candle },
  fire: { name: "Fireplace", icon: EFFECT_ICONS.fire },
  glisten: { name: "Glisten", icon: EFFECT_ICONS.glisten },
  sparkle: { name: "Sparkle", icon: EFFECT_ICONS.sparkle },
  underwater: { name: "Underwater", icon: EFFECT_ICONS.underwater },
  cosmos: { name: "Cosmos", icon: EFFECT_ICONS.cosmos },
  sunbeam: { name: "Sunbeam", icon: EFFECT_ICONS.sunbeam },
  enchant: { name: "Enchant", icon: EFFECT_ICONS.enchant },
  prism: { name: "Prism", icon: EFFECT_ICONS.prism },
  opal: { name: "Opal", icon: EFFECT_ICONS.opal },
};

export const COLOR_MODES: readonly string[] = ["hs", "xy", "rgb", "rgbw", "rgbww"];

export const KELVIN_QUICK_PRESETS: readonly (readonly [number, string])[] = [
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

export interface ColorQuickSwatch {
  name: string;
  hs: HsTuple;
}

export const COLOR_QUICK_SWATCHES: readonly ColorQuickSwatch[] = [
  { name: "Red", hs: [0, 96] },
  { name: "Coral", hs: [16, 85] },
  { name: "Amber", hs: [38, 92] },
  { name: "Mint", hs: [152, 72] },
  { name: "Cyan", hs: [188, 86] },
  { name: "Azure", hs: [220, 88] },
  { name: "Violet", hs: [272, 82] },
  { name: "Magenta", hs: [318, 84] },
];

export interface LampCapabilities {
  dimmable: boolean;
  hasColor: boolean;
  hasCt: boolean;
  ctMin: number;
  ctMax: number;
  hasEffects: boolean;
  effectKeys: EffectBaseKey[];
}

export type PickerTab = "color" | "temp" | "effects" | "scenes";

export interface KelvinQuickChip {
  kelvin: number;
  label: string;
}

export interface ThrottledControlOptions {
  onExpire?: (() => void) | null;
  holdMs?: number;
  throttleMs?: number;
}

export interface ThrottledControl<T> {
  dragging: boolean;
  value: T | null;
  input(val: T, opts?: { drag?: boolean }): void;
  commit(val: T, opts?: { hold?: boolean }): void;
  cancelThrottle(): void;
  cancel(): void;
}

// Screen-space (dx, dy) from colour wheel centre -> { h: 0..360, s: 0..100 }
// matching CSS `conic-gradient(from 90deg, #ff0000, #ffff00, ..., #ff0000)`.
export function wheelPointToHs(dx: number, dy: number, radius: number): { h: number; s: number } {
  const x = Number(dx) || 0;
  const y = Number(dy) || 0;
  const r = Number(radius) || 0;
  const dist = Math.hypot(x, y);
  const s = r > 0 ? Math.min(1, dist / r) * 100 : 0;
  const h = dist > 0 ? ((Math.atan2(y, x) * 180) / Math.PI + 360) % 360 : 0;
  return { h, s };
}

export function hsToWheelPct(h: number, s: number): { xPct: number; yPct: number } {
  const rad = ((((Number(h) || 0) % 360) + 360) % 360) * (Math.PI / 180);
  const r = Math.max(0, Math.min(1, (Number(s) || 0) / 100));
  return { xPct: 50 + r * 50 * Math.cos(rad), yPct: 50 + r * 50 * Math.sin(rad) };
}

export function ctSliderFractionToKelvin(
  t: number,
  ctMin: number = CT_MIN_KELVIN,
  ctMax: number = CT_MAX_KELVIN,
): number {
  const lo = Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Number(ctMin) || CT_MIN_KELVIN));
  const hi = Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Number(ctMax) || CT_MAX_KELVIN));
  if (hi <= lo) return Math.round(lo);
  const f = Math.max(0, Math.min(1, Number(t) || 0));
  const maxMired = 1_000_000 / lo;
  const minMired = 1_000_000 / hi;
  const mired = maxMired + f * (minMired - maxMired);
  return Math.max(Math.round(lo), Math.min(Math.round(hi), Math.round(1_000_000 / mired)));
}

export function kelvinToCtSliderFraction(
  kelvin: number,
  ctMin: number = CT_MIN_KELVIN,
  ctMax: number = CT_MAX_KELVIN,
): number {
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
export function ctDiscPointToKelvin(
  dx: number,
  dy: number,
  radius: number,
  ctMin: number = CT_MIN_KELVIN,
  ctMax: number = CT_MAX_KELVIN,
): { kelvin: number; xPct: number; yPct: number } {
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
export function lampCapabilities(
  lamp: Partial<LampEntry> | null | undefined,
  entityState: HassEntity | null | undefined,
  zone?: Partial<ZoneEntry> | null,
): LampCapabilities {
  const attrs = entityState?.attributes;
  const modes = Array.isArray(attrs?.supported_color_modes) ? attrs.supported_color_modes : [];
  const dimmable = lamp?.kind !== "on_off" && !(modes.length > 0 && modes.every((m) => m === "onoff"));
  const kindColor = lamp?.kind === "dynamic" || lamp?.kind === "color";
  let hasColor: boolean;
  let hasCt: boolean;
  if (modes.length) {
    hasColor = modes.some((m) => COLOR_MODES.includes(m));
    hasCt = modes.includes("color_temp");
  } else {
    hasColor = kindColor;
    hasCt =
      lamp?.kind === "color_temp" || (kindColor && zone?.ct_min_kelvin != null && zone?.ct_max_kelvin != null);
  }
  const validKelvin = (v: unknown): number | null => {
    const n = Number(v);
    return Number.isFinite(n) && n > 0
      ? Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Math.round(n)))
      : null;
  };
  let ctMin = validKelvin(attrs?.min_color_temp_kelvin) ?? validKelvin(zone?.ct_min_kelvin) ?? CT_MIN_KELVIN;
  let ctMax = validKelvin(attrs?.max_color_temp_kelvin) ?? validKelvin(zone?.ct_max_kelvin) ?? CT_MAX_KELVIN;
  if (ctMin > ctMax) [ctMin, ctMax] = [ctMax, ctMin];
  const hasEffects = Boolean(lamp?.hue_effects) && (hasColor || hasCt);
  const effectKeys: EffectBaseKey[] = !hasEffects ? [] : hasColor ? [...ALL_EFFECT_KEYS] : [...CT_ONLY_EFFECTS];
  return { dimmable, hasColor, hasCt, ctMin, ctMax, hasEffects, effectKeys };
}

export function initialPickerTab(
  caps: LampCapabilities | null | undefined,
  entityState: HassEntity | null | undefined,
  { activeEffect = null, hasScenes = false }: { activeEffect?: string | null; hasScenes?: boolean } = {},
): PickerTab | null {
  if (activeEffect && entityState?.state === "on" && caps?.hasEffects) return "effects";
  if (entityState?.attributes?.color_mode === "color_temp" && caps?.hasCt) return "temp";
  if (caps?.hasColor) return "color";
  if (caps?.hasCt) return "temp";
  if (caps?.hasEffects) return "effects";
  if (hasScenes) return "scenes";
  return null;
}

export function kelvinQuickChips(
  ctMin: number = CT_MIN_KELVIN,
  ctMax: number = CT_MAX_KELVIN,
): KelvinQuickChip[] {
  const lo = Number(ctMin) || CT_MIN_KELVIN;
  const hi = Number(ctMax) || CT_MAX_KELVIN;
  return KELVIN_QUICK_PRESETS.filter(([kelvin]) => kelvin >= lo && kelvin <= hi).map(([kelvin, label]) => ({
    kelvin,
    label,
  }));
}

export function makeThrottledControl<T>(
  onSend: (val: T) => void,
  { onExpire = null, holdMs = 1200, throttleMs = 150 }: ThrottledControlOptions = {},
): ThrottledControl<T> {
  let timer: ReturnType<typeof setTimeout> | null = null;
  let holdTimer: ReturnType<typeof setTimeout> | null = null;
  const ctl: ThrottledControl<T> = {
    dragging: false,
    value: null,
    input(val: T, { drag = true }: { drag?: boolean } = {}) {
      if (drag) ctl.dragging = true;
      ctl.value = val;
      if (holdTimer !== null) {
        clearTimeout(holdTimer);
        holdTimer = null;
      }
      if (timer === null) {
        timer = setTimeout(() => {
          timer = null;
          if (ctl.value != null) onSend(ctl.value);
        }, throttleMs);
      }
    },
    commit(val: T, { hold = holdMs > 0 }: { hold?: boolean } = {}) {
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
      ctl.dragging = false;
      ctl.value = val;
      onSend(val);
      if (holdTimer !== null) {
        clearTimeout(holdTimer);
        holdTimer = null;
      }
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
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
    },
    cancel() {
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
      if (holdTimer !== null) {
        clearTimeout(holdTimer);
        holdTimer = null;
      }
      ctl.dragging = false;
      ctl.value = null;
    },
  };
  return ctl;
}
