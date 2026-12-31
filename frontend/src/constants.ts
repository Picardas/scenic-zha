import type { EffectBaseKey, SceneKind } from "./types.ts";

export const DOMAIN = "scenic_zha";
export const STRATEGY = "custom:scenic-zha";
// How long a tap or drag shows optimistically before the lights report it.
export const PENDING_MS = 5000;
// How long a finger holds still before picking up a draggable item.
export const PICK_UP_MS = 250;
// Retry timing while Home Assistant is starting (three minutes).
export const SHARED_RETRY_S = 5;
export const SHARED_TRIES = 36;
export const CARD_RETRY_S = 5;
export const CARD_TRIES = 36;

export const SMART_ICONS: Record<string, string> = {
  natural_light: "mdi:sun-clock",
  golden_hours: "mdi:weather-sunset",
  natures_colours: "mdi:leaf",
};

export const STANDARD_ICONS: Record<string, string> = {
  dimmed: "mdi:brightness-4",
  relax: "mdi:sofa",
  read: "mdi:book-open-variant",
  bright: "mdi:brightness-7",
  nightlight: "mdi:weather-night",
  concentrate: "mdi:lightbulb-on",
  energize: "mdi:lightning-bolt",
  rest: "mdi:candle",
  cool_bright: "mdi:white-balance-sunny",
  daylight_bright: "mdi:weather-sunny",
};

export const EFFECT_ICONS: Record<EffectBaseKey, string> = {
  candle: "mdi:candle",
  fire: "mdi:fire",
  glisten: "mdi:shimmer",
  sparkle: "mdi:creation",
  underwater: "mdi:waves",
  cosmos: "mdi:star-four-points",
  sunbeam: "mdi:weather-sunny",
  enchant: "mdi:auto-fix",
  prism: "mdi:diamond-stone",
  opal: "mdi:blur",
};

export const KIND_DEFAULT_ICONS: Record<SceneKind, string> = {
  smart: "mdi:sun-clock",
  standard: "mdi:lightbulb-outline",
  saved: "mdi:bookmark-outline",
  effect: "mdi:shimmer",
  palette: "mdi:palette",
};

export function sceneIcon(scene: {
  kind: SceneKind;
  key: string;
  base?: EffectBaseKey | string;
}): string {
  const { kind, key, base } = scene;
  if (kind === "smart") return SMART_ICONS[key] ?? KIND_DEFAULT_ICONS.smart;
  if (kind === "standard") return STANDARD_ICONS[key] ?? KIND_DEFAULT_ICONS.standard;
  if (kind === "effect") {
    const effectKey = base || key;
    return (EFFECT_ICONS as Record<string, string>)[effectKey] ?? KIND_DEFAULT_ICONS.effect;
  }
  return KIND_DEFAULT_ICONS[kind] ?? "mdi:palette";
}

export function mk<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props?: Record<string, unknown>,
  ...kids: (Node | string)[]
): HTMLElementTagNameMap[K];
export function mk(
  tag: string,
  props?: Record<string, unknown>,
  ...kids: (Node | string)[]
): HTMLElement;
export function mk(
  tag: string,
  props: Record<string, unknown> = {},
  ...kids: (Node | string)[]
): HTMLElement {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids);
  return node;
}

export function haIcon(icon: string): HTMLElement {
  const el = document.createElement("ha-icon");
  el.setAttribute("icon", icon);
  return el;
}
