import { cleanRgb, sceneBri, sceneColours } from "./colors.ts";
import { mk } from "./constants.ts";
import { normalizeSmartSlot } from "./library.ts";
import type { RgbTuple, SceneEntry, SmartSceneSlot } from "./types.ts";

export const TRIO_GRADIENTS: readonly [string, string, string] = [
  "linear-gradient(135deg, #c9b6f0, #7a6bc4)",
  "linear-gradient(135deg, #f3c4b2, #a86c6d)",
  "linear-gradient(135deg, #f5e29f, #4c9da8)",
];

export interface SmartCardStop {
  colours: RgbTuple[];
  bri: number | null;
}

export function makeTrioDiscs(tag: keyof HTMLElementTagNameMap = "span"): HTMLElement {
  const trio = mk(tag, { className: "trio" });
  for (const bg of TRIO_GRADIENTS) {
    const disc = mk("span", { className: "disc" });
    disc.style.background = bg;
    trio.append(disc);
  }
  return trio;
}

export function smartCardSlotStops(
  scene: SceneEntry | null | undefined,
  sceneByKey: ReadonlyMap<string, SceneEntry> | Record<string, SceneEntry | undefined> | null | undefined,
): SmartCardStop[] {
  if (!scene || scene.kind !== "smart" || !Array.isArray(scene.slots) || scene.slots.length < 2 || !sceneByKey) {
    return [];
  }
  const lookup = (key: string): SceneEntry | null =>
    (sceneByKey instanceof Map ? sceneByKey.get(key) : (sceneByKey as Record<string, SceneEntry | undefined>)[key]) ||
    null;
  const slotOrder = (slot: SmartSceneSlot): number => {
    const rawH =
      slot.kind === "time"
        ? slot.hour + slot.minute / 60
        : (slot.kind === "sunrise" ? 6 : 18.5) + (slot.offset_minutes || 0) / 60;
    const modH = ((rawH % 24) + 24) % 24;
    return modH < 5 ? modH + 24 : modH;
  };
  const sorted = scene.slots
    .map((raw, idx) => ({ slot: normalizeSmartSlot(raw), idx }))
    .sort((a, b) => slotOrder(a.slot) - slotOrder(b.slot) || a.idx - b.idx)
    .map((entry) => entry.slot);
  const sampled =
    sorted.length <= 4
      ? sorted
      : [0, 1, 2, 3].map((i) => sorted[Math.round((i * (sorted.length - 1)) / 3)]);
  const stops: SmartCardStop[] = [];
  for (const slot of sampled) {
    const target = lookup(slot.scene_key);
    if (!target) continue;
    const rawColours = sceneColours(target);
    const colours = Array.isArray(rawColours)
      ? rawColours.map(cleanRgb).filter((c): c is RgbTuple => c !== null)
      : [];
    if (!colours.length) continue;
    stops.push({ colours, bri: sceneBri(target) });
  }
  return stops.length >= 2 ? stops : [];
}
