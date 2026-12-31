import { cleanRgb, colorTempFromScene, isDynamicScene, sceneBrightness, sceneRgbColors } from "./colors.ts";
import type {
  ColourStop,
  EffectBaseKey,
  EffectCategory,
  EffectSceneEntry,
  RgbTuple,
  SceneEntry,
  SceneLayout,
  SmartSceneSlot,
  SmartTimeSlot,
  WsSmartSlot,
  XyTuple,
} from "./types.ts";

export interface EffectSpeedRange {
  min: number;
  max: number;
  def: number;
}

export type SceneSplit = "dynamic" | "effect" | "static" | "smart";

export interface GallerySection {
  key: string;
  title: string;
  scenes: SceneEntry[];
  carousel: boolean;
}

export interface EffectSection {
  key: string;
  title: string;
  scenes: SceneEntry[];
}

export interface IndexedEffects {
  basesByKey: Map<string, EffectSceneEntry>;
  presetsByBase: Map<string, EffectSceneEntry[]>;
}

export interface EffectActiveState {
  white?: boolean;
  kelvin?: number;
  xy?: XyTuple | null;
  rgb?: RgbTuple | null;
  base?: string | null;
}

export function effectSpeedRange(scene: Partial<EffectSceneEntry> | null | undefined): EffectSpeedRange {
  const num = (v: unknown, fallback: number): number =>
    typeof v === "number" && Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : fallback;
  const min = num(scene?.min_speed, 0);
  const rawMax = num(scene?.max_speed, 1);
  const max = rawMax > min ? rawMax : 1;
  const minSafe = rawMax > min ? min : 0;
  const def = Math.min(max, Math.max(minSafe, num(scene?.default_speed, 0.5)));
  return { min: minSafe, max, def };
}

export const EFFECT_SPEED_STEPS = 12;

export function nearestEffectSpeedStep(speed: number | null | undefined, range: EffectSpeedRange): number {
  const val = typeof speed === "number" && Number.isFinite(speed) ? speed : range.def;
  const clamped = Math.min(range.max, Math.max(range.min, val));
  const span = range.max - range.min;
  if (span <= 0) return 1;
  const pos = ((clamped - range.min) / span) * (EFFECT_SPEED_STEPS - 1);
  return Math.max(1, Math.min(EFFECT_SPEED_STEPS, Math.ceil(pos - 0.5) + 1));
}

export function effectSpeedFromStep(step: number | string, range: EffectSpeedRange): number {
  const n = Number(step);
  const defStep = nearestEffectSpeedStep(range.def, range);
  const clamped = Math.max(1, Math.min(EFFECT_SPEED_STEPS, Math.round(Number.isFinite(n) ? n : defStep)));
  if (clamped === defStep) return range.def;
  const raw = range.min + ((clamped - 1) / (EFFECT_SPEED_STEPS - 1)) * (range.max - range.min);
  return Math.round(raw * 10000) / 10000;
}

// ---- Scene sets ----------------------------------------------------------

const DEFAULT_FRONT_SCENES: readonly string[] = [
  "natural_light",
  "cool_bright",
  "read",
  "concentrate",
  "energize",
  "relax",
  "rest",
  "nightlight",
];

function defaultSceneOrder(all: readonly string[]): SceneLayout {
  const front = DEFAULT_FRONT_SCENES.filter((id) => all.includes(id));
  const rest = all.filter((id) => !front.includes(id));
  return { order: [...front, ...rest] };
}

export function sceneOrder(all: readonly string[], saved: SceneLayout | null | undefined): SceneLayout {
  const s = saved || defaultSceneOrder(all);
  const savedOrder = Array.isArray(s.order) ? s.order : [];
  const unseen = all.filter((id) => !savedOrder.includes(id));
  const order = [...savedOrder.filter((id) => all.includes(id)), ...unseen];
  return { order };
}

// ---- Scene strip ---------------------------------------------------------

// Hue-style scene strip: strictly at most 2 rows, scrolling horizontally past 3 columns.
export function stripRows(count: number): 1 | 2 {
  return count <= 3 ? 1 : 2;
}

export function stripSizes(width: number): { cw: number; rh: number } {
  const cw = Math.max(96, Math.min(132, (width - 3 * 10) / 3.35));
  return {
    cw,
    rh: Math.round(Math.max(116, Math.min(138, cw * 1.14))),
  };
}

// ---- Scene editor --------------------------------------------------------

export const DYNAMIC_SPEED_STEPS: readonly number[] = [
  0.3730158, 0.4365079, 0.4841269, 0.5, 0.5396825, 0.563492,
  0.6031746, 0.6269841, 0.7301587, 0.7539682, 0.8174603, 0.8809523,
];
export const DEFAULT_SPEED = DYNAMIC_SPEED_STEPS[7];

export function nearestDynamicSpeedStep(speed: number | null | undefined): number {
  const val = typeof speed === "number" && Number.isFinite(speed) ? speed : DEFAULT_SPEED;
  let best = 0;
  let bestDist = Math.abs(DYNAMIC_SPEED_STEPS[0] - val);
  for (let i = 1; i < DYNAMIC_SPEED_STEPS.length; i++) {
    const dist = Math.abs(DYNAMIC_SPEED_STEPS[i] - val);
    if (dist < bestDist) {
      bestDist = dist;
      best = i;
    }
  }
  return best + 1;
}

export function dynamicSpeedFromStep(step: number | string): number {
  const n = Number(step);
  const clamped = Math.max(1, Math.min(12, Math.round(Number.isFinite(n) ? n : 8)));
  return DYNAMIC_SPEED_STEPS[clamped - 1];
}

export function paletteStopsFromScene(scene: SceneEntry | null | undefined): ColourStop[] {
  if (!scene) return [{ rgb: [255, 170, 90], brightness: 70 }];
  const rgbs = sceneRgbColors(scene)
    .map((c, i) => ({ rgb: cleanRgb(c), i }))
    .filter((e): e is { rgb: RgbTuple; i: number } => e.rgb !== null);
  const bris = sceneBrightness(scene);
  const xys = "xy_colors" in scene && Array.isArray(scene.xy_colors) ? scene.xy_colors : [];
  let stops: ColourStop[] = rgbs.slice(0, 9).map(({ rgb, i }) => {
    const stop: ColourStop = {
      rgb,
      brightness: Math.min(100, Math.max(1, Math.round(Number(bris[i]) || 70))),
    };
    const xy = xys[i];
    if (Array.isArray(xy) && xy.length === 2) {
      const [x, y] = xy;
      if (typeof x === "number" && typeof y === "number" && Number.isFinite(x) && Number.isFinite(y)) {
        stop.xy = [x, y];
      }
    }
    return stop;
  });
  if (stops.length === 0) {
    stops = [{ rgb: [255, 170, 90], brightness: 70 }];
  }
  return stops;
}

export const DEFAULT_SMART_TRANSITION = 60;

export function defaultSmartSlots(): SmartSceneSlot[] {
  return [
    { kind: "time", scene_key: "energize", hour: 7, minute: 0 },
    { kind: "sunset", scene_key: "relax", offset_minutes: 0 },
  ];
}

export function normalizeSmartSlot(
  raw: SmartSceneSlot | WsSmartSlot | {
    kind?: string;
    scene_key?: string;
    hour?: number;
    minute?: number;
    offset_minutes?: number;
  } | null | undefined,
): SmartSceneSlot {
  const kind = raw?.kind === "sunrise" || raw?.kind === "sunset" ? raw.kind : "time";
  const scene_key = typeof raw?.scene_key === "string" && raw.scene_key.trim() ? raw.scene_key.trim() : "relax";
  if (kind === "time") {
    const hourVal = raw && "hour" in raw ? raw.hour : undefined;
    const minVal = raw && "minute" in raw ? raw.minute : undefined;
    const hour = Math.max(0, Math.min(23, Math.trunc(Number(hourVal) || 0)));
    const minute = Math.max(0, Math.min(59, Math.trunc(Number(minVal) || 0)));
    return { kind: "time", scene_key, hour, minute };
  }
  const offsetVal = raw && "offset_minutes" in raw ? raw.offset_minutes : undefined;
  const offset_minutes = Math.max(-720, Math.min(720, Math.trunc(Number(offsetVal) || 0)));
  return { kind, scene_key, offset_minutes };
}

export function smartSlotNominalMinutes(slot: SmartSceneSlot): number {
  return slot.kind === "time"
    ? slot.hour * 60 + slot.minute
    : (slot.kind === "sunrise" ? 360 : 1080) + (slot.offset_minutes || 0);
}

export function sortSmartSlots(slots: SmartSceneSlot[]): SmartSceneSlot[] {
  return slots.sort((a, b) => smartSlotNominalMinutes(a) - smartSlotNominalMinutes(b));
}

export function smartSlotsFromScene(scene: SceneEntry | null | undefined): SmartSceneSlot[] {
  if (scene?.kind === "smart" && Array.isArray(scene.slots) && scene.slots.length >= 2) {
    return sortSmartSlots(scene.slots.slice(0, 24).map(normalizeSmartSlot));
  }
  return defaultSmartSlots();
}

export function formatSlotTime(hour: number, minute: number): string {
  const h = Math.max(0, Math.min(23, Math.trunc(Number(hour) || 0)));
  const m = Math.max(0, Math.min(59, Math.trunc(Number(minute) || 0)));
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

export function parseSlotTime(value: string | null | undefined): { hour: number; minute: number } | null {
  const match = /^(\d{1,2}):(\d{2})$/.exec(String(value || "").trim());
  if (!match) return null;
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  if (!Number.isInteger(hour) || !Number.isInteger(minute) || hour < 0 || hour > 23 || minute < 0 || minute > 59) {
    return null;
  }
  return { hour, minute };
}

export function isValidFixedSlotTime(slot: Partial<SmartTimeSlot> | SmartSceneSlot | null | undefined): slot is SmartTimeSlot {
  return slot?.kind === "time"
    && typeof slot.hour === "number" && Number.isInteger(slot.hour) && slot.hour >= 0 && slot.hour <= 23
    && typeof slot.minute === "number" && Number.isInteger(slot.minute) && slot.minute >= 0 && slot.minute <= 59;
}

export function smartFixedMinGapSeconds(slots: readonly SmartSceneSlot[] | null | undefined): number | null {
  const mins = (slots || [])
    .filter((s): s is SmartTimeSlot => isValidFixedSlotTime(s))
    .map((s) => s.hour * 60 + s.minute)
    .sort((a, b) => a - b);
  if (mins.length < 2) return null;
  let minGap = Infinity;
  for (let i = 1; i < mins.length; i++) {
    const gap = mins[i] - mins[i - 1];
    if (gap < minGap) minGap = gap;
  }
  const wrap = 1440 - mins[mins.length - 1] + mins[0];
  if (wrap < minGap) minGap = wrap;
  return minGap * 60;
}

export const defaultStaticColour = (): ColourStop => ({ rgb: [255, 178, 94], brightness: 75 });
export const defaultDynamicStops = (): ColourStop[] => [
  { rgb: [255, 106, 61], brightness: 90 },
  { rgb: [255, 181, 71], brightness: 80 },
  { rgb: [122, 75, 224], brightness: 75 },
];
export const cloneColourStop = (stop: ColourStop): ColourStop => ({
  rgb: [...stop.rgb] as RgbTuple,
  brightness: stop.brightness,
  ...(stop.xy ? { xy: [...stop.xy] as XyTuple } : {}),
});

const LIBRARY_SPLITS: readonly (readonly [SceneSplit, string])[] = [
  ["dynamic", "Dynamic"],
  ["effect", "Effects"],
  ["static", "Static"],
  ["smart", "24hr"],
];
const LIBRARY_SPLIT_LABELS: Record<string, string> = Object.fromEntries(LIBRARY_SPLITS);
const librarySplitLabel = (split: SceneSplit): string => LIBRARY_SPLIT_LABELS[split] ?? "Dynamic";

function isCustomLibraryScene(scene: SceneEntry | null | undefined): boolean {
  return scene?.kind === "palette" && scene?.source === "custom";
}

function isStaticCustomScene(scene: SceneEntry | null | undefined): boolean {
  return Boolean(scene && isCustomLibraryScene(scene) && !isDynamicScene(scene));
}

export function librarySceneSplit(scene: SceneEntry | null | undefined): SceneSplit {
  if (scene?.kind === "smart") return "smart";
  if (scene?.kind === "effect") return "effect";
  if (scene?.kind === "standard" || isStaticCustomScene(scene)) return "static";
  return "dynamic";
}

export function isBuiltinScene(scene: SceneEntry | null | undefined): boolean {
  return Boolean(scene && (scene.kind === "standard" || scene.source === "builtin"));
}

function sceneCategories(scene: SceneEntry): string[] {
  const cats = "categories" in scene ? scene.categories : undefined;
  return Array.isArray(cats)
    ? cats.filter((c): c is string => typeof c === "string" && Boolean(c.trim())).map((c) => c.trim())
    : [];
}

function sceneEffectCategoryName(
  scene: SceneEntry,
  effectCategories: readonly EffectCategory[] = [],
): string {
  if (scene?.kind !== "effect" || scene?.source === "custom" || !Array.isArray(effectCategories)) return "";
  const base = scene.base || scene.key;
  const cat = effectCategories.find((c) => Array.isArray(c?.effects) && c.effects.includes(base));
  return cat?.name || "";
}

export function groupLibraryScenes(
  scenes: readonly SceneEntry[] | null | undefined,
  initialKeys: Iterable<string> | null | undefined,
): SceneEntry[] {
  const have = initialKeys instanceof Set ? initialKeys : new Set(initialKeys || []);
  const list = Array.isArray(scenes) ? scenes : [];
  const presetsByBase = new Map<string, EffectSceneEntry[]>();
  for (const s of list) {
    if (s?.kind === "effect" && s.source !== "custom") {
      const base = s.base || s.key;
      const bucket = presetsByBase.get(base);
      if (bucket) bucket.push(s);
      else presetsByBase.set(base, [s]);
    }
  }
  const seenBases = new Set<string>();
  const out: SceneEntry[] = [];
  for (const s of list) {
    if (!s || s.kind === "saved") continue;
    if (s.kind === "effect" && s.source !== "custom") {
      const base = s.base || s.key;
      if (seenBases.has(base)) continue;
      seenBases.add(base);
      if (have.has(base)) continue;
      const presets = [...(presetsByBase.get(base) || [s])].sort(
        (a, b) => (Number(a.preset) || 1) - (Number(b.preset) || 1),
      );
      const primary = presets.find((p) => (Number(p.preset) || 1) === 1) || presets[0];
      out.push({ ...primary, presets });
    } else {
      if (have.has(s.key)) continue;
      out.push(s);
    }
  }
  return out;
}

export function subCategoriesForSplit(
  split: SceneSplit | string,
  availableScenes: readonly SceneEntry[] | null | undefined,
  paletteCategories: readonly string[] = [],
  effectCategories: readonly EffectCategory[] = [],
): [string, string][] {
  const list = Array.isArray(availableScenes) ? availableScenes : [];
  if (split === "dynamic") {
    const dyn = list.filter((s) => librarySceneSplit(s) === "dynamic");
    const matchingGalleryCats = (Array.isArray(paletteCategories) ? paletteCategories : []).filter((cat) =>
      dyn.some((s) => "categories" in s && Array.isArray(s.categories) && s.categories.includes(cat)),
    );
    const hasCustomDyn = dyn.some((s) => isCustomLibraryScene(s));
    return [
      ["all", "All"],
      ...matchingGalleryCats.map((c): [string, string] => [c, c]),
      ...(hasCustomDyn ? [["__custom__", "Custom"] as [string, string]] : []),
    ];
  }
  if (split === "effect") {
    const eff = list.filter((s): s is EffectSceneEntry => librarySceneSplit(s) === "effect");
    const matchingEffectCats = (Array.isArray(effectCategories) ? effectCategories : []).filter((cat) =>
      Array.isArray(cat?.effects)
      && eff.some((s) => s.source !== "custom" && cat.effects.includes((s.base || s.key) as EffectBaseKey)),
    );
    const hasCustomEff = eff.some((s) => s.source === "custom");
    return [
      ["all", "All"],
      ...matchingEffectCats.map((c): [string, string] => [c.key, c.name]),
      ...(hasCustomEff ? [["__custom__", "Custom"] as [string, string]] : []),
    ];
  }
  return [];
}

export function matchesSubCategory(
  scene: SceneEntry | null | undefined,
  split: SceneSplit | string,
  subChip: string | null | undefined,
): boolean {
  if (!subChip || subChip === "all") return true;
  if (split === "dynamic") {
    return subChip === "__custom__"
      ? isCustomLibraryScene(scene)
      : Boolean(scene && "categories" in scene && scene.categories?.includes(subChip));
  }
  return true;
}

function matchesLibraryPrefix(text: string | null | undefined, query: string): boolean {
  if (!text) return false;
  const lower = String(text).toLowerCase();
  return lower.startsWith(query) || lower.split(/[\s\-·]+/).some((word) => word.startsWith(query));
}

export function matchesLibrarySearch(
  scene: SceneEntry | null | undefined,
  query: string | null | undefined,
  effectCategories: readonly EffectCategory[] = [],
): boolean {
  if (!scene) return false;
  if (!query) return true;
  const q = String(query).toLowerCase();
  const cats = sceneCategories(scene);
  const effCatName = sceneEffectCategoryName(scene, effectCategories);
  const fx = scene.kind === "effect" ? scene : null;
  const presetNames = Array.isArray(fx?.presets) ? fx.presets.map((p) => p?.chip_name) : [];
  const identityFields = [
    scene.name,
    scene.key,
    ...cats,
    effCatName,
    scene.kind === "smart" ? scene.slot_label : undefined,
    fx?.chip_name,
    fx?.base,
    ...presetNames,
  ];
  if (identityFields.some((value) => value && String(value).toLowerCase().includes(q))) {
    return true;
  }
  const split = librarySceneSplit(scene);
  const kindSynonyms = [librarySplitLabel(split)];
  if (scene.kind === "smart") {
    kindSynonyms.push("smart", "24hr", "24hr scene", "24-hour", "24 hour");
    if (scene.source === "custom") kindSynonyms.push("custom", "custom 24hr", "custom smart");
  } else if (scene.kind === "standard") kindSynonyms.push("standard", "white");
  else if (scene.kind === "effect") {
    kindSynonyms.push("effect", "effects", "hue effect");
    if (scene.source === "custom") kindSynonyms.push("custom", "custom effect");
  } else if (isCustomLibraryScene(scene)) {
    if (isStaticCustomScene(scene)) kindSynonyms.push("custom", "static", "custom static");
    else kindSynonyms.push("custom", "custom dynamic", "custom palette");
  } else kindSynonyms.push("dynamic scene");
  return kindSynonyms.some((term) => matchesLibraryPrefix(term, q));
}

// Hue gallery carousels use 1 row for up to 4 cards (e.g. All-Day Scenes, Luxurious)
// and 2 rows for 5+ cards (e.g. Daylight, Pure, Lush).
export function gallerySectionRows(count: number): 1 | 2 {
  return count <= 4 ? 1 : 2;
}

const GALLERY_DEFAULT_ORDER: readonly string[] = [
  "energize", "read", "rest", "relax", "concentrate",
  "nightlight", "cool_bright", "bright", "dimmed", "daylight_bright",
];

function sortGalleryDefaults(scenes: readonly SceneEntry[]): SceneEntry[] {
  const rank = (s: SceneEntry): number => {
    const idx = GALLERY_DEFAULT_ORDER.indexOf(s.key);
    return idx < 0 ? GALLERY_DEFAULT_ORDER.length : idx;
  };
  return [...scenes].sort((a, b) => rank(a) - rank(b));
}

export function buildGallerySections(
  availableScenes: readonly SceneEntry[] | null | undefined,
  paletteCategories: readonly string[] = [],
  { chip = "all" }: { chip?: string } = {},
): GallerySection[] {
  const pool = (Array.isArray(availableScenes) ? availableScenes : [])
    .filter((s) => s && s.kind !== "effect" && s.kind !== "saved");
  const cats = Array.isArray(paletteCategories) ? paletteCategories : [];
  const sections: GallerySection[] = [];
  const push = (key: string, title: string, scenes: SceneEntry[], carousel: boolean): void => {
    if (scenes.length) sections.push({ key, title, scenes, carousel });
  };

  if (chip === "smart") {
    push("smart", "All-Day Scenes", pool.filter((s) => s.kind === "smart" && s.source !== "custom"), false);
    push("custom_smart", "Custom 24hr", pool.filter((s) => s.kind === "smart" && s.source === "custom"), false);
    return sections;
  }
  if (chip === "static") {
    push("defaults", "Defaults", sortGalleryDefaults(pool.filter((s) => s.kind === "standard")), false);
    push("custom_static", "Custom static", pool.filter((s) => isStaticCustomScene(s)), false);
    return sections;
  }
  if (chip === "dynamic") {
    const dyn = pool.filter((s) => librarySceneSplit(s) === "dynamic");
    for (const cat of cats) {
      push(cat, cat, dyn.filter((s) => "categories" in s && Array.isArray(s.categories) && s.categories.includes(cat)), true);
    }
    push("custom_dynamic", "Custom", dyn.filter((s) => isCustomLibraryScene(s)), true);
    return sections;
  }

  push("all_day", "All-Day Scenes", pool.filter((s) => s.kind === "smart"), true);
  push("defaults", "Defaults", sortGalleryDefaults(pool.filter((s) => s.kind === "standard")), true);
  const dyn = pool.filter((s) => librarySceneSplit(s) === "dynamic");
  for (const cat of cats) {
    if (cat === "All-Day Scenes") continue;
    push(cat, cat, dyn.filter((s) => "categories" in s && Array.isArray(s.categories) && s.categories.includes(cat)), true);
  }
  push("custom", "Custom", pool.filter((s) => isCustomLibraryScene(s)), true);
  return sections;
}

export function buildEffectSections(
  availableScenes: readonly SceneEntry[] | null | undefined,
  effectCategories: readonly EffectCategory[] = [],
): EffectSection[] {
  const eff = (Array.isArray(availableScenes) ? availableScenes : [])
    .filter((s): s is EffectSceneEntry => s?.kind === "effect");
  const cats = Array.isArray(effectCategories) ? effectCategories : [];
  const matched = new Set<string>();
  const sections: EffectSection[] = [];
  for (const cat of cats) {
    const list = eff.filter(
      (s) => s.source !== "custom" && Array.isArray(cat?.effects) && cat.effects.includes((s.base || s.key) as EffectBaseKey),
    );
    for (const s of list) matched.add(s.key);
    if (list.length) sections.push({ key: cat.key, title: cat.name, scenes: list });
  }
  const other = eff.filter((s) => s.source !== "custom" && !matched.has(s.key));
  if (other.length) sections.push({ key: "__other__", title: "Effects", scenes: other });
  const custom = eff.filter((s) => s.source === "custom");
  if (custom.length) sections.push({ key: "__custom__", title: "Custom", scenes: custom });
  return sections;
}

export function indexLibraryEffects(scenes: readonly SceneEntry[] | null | undefined): IndexedEffects {
  const basesByKey = new Map<string, EffectSceneEntry>();
  const presetsByBase = new Map<string, EffectSceneEntry[]>();
  const seenPresetKeys = new Set<string>();
  for (const sc of scenes || []) {
    if (sc?.kind !== "effect" || sc.source === "custom") continue;
    const base = sc.base || sc.key;
    const preset = Number(sc.preset) || 1;
    const pk = `${base}:${preset}`;
    if (!seenPresetKeys.has(pk)) {
      seenPresetKeys.add(pk);
      const bucket = presetsByBase.get(base);
      if (bucket) bucket.push(sc);
      else presetsByBase.set(base, [sc]);
    }
  }
  for (const [base, list] of presetsByBase) {
    list.sort((a, b) => (Number(a.preset) || 1) - (Number(b.preset) || 1));
    basesByKey.set(base, list[0]);
  }
  return { basesByKey, presetsByBase };
}

export function filterEffectPresets(
  presets: readonly EffectSceneEntry[] | null | undefined,
  base: string,
  hasColor: boolean,
): EffectSceneEntry[] {
  const all = Array.isArray(presets) ? [...presets] : [];
  if (hasColor) return all;
  return all.filter((p) => Boolean(colorTempFromScene(p)) || (base === "candle" && (Number(p.preset) || 1) === 1));
}

export function isEffectPresetActive(
  preset: EffectSceneEntry,
  state: EffectActiveState | null | undefined,
  { hasColor = true, base = null }: { hasColor?: boolean; base?: string | null } = {},
): boolean {
  if (!state) return false;
  const pct = colorTempFromScene(preset);
  if (state.white) {
    return Boolean(pct && state.kelvin !== undefined && Math.abs(Math.round(pct.kelvin) - state.kelvin) <= 10);
  }
  if (!state.xy && !state.rgb) {
    const fxBase = base ?? state.base;
    return !pct && !hasColor && fxBase === "candle" && (Number(preset.preset) || 1) === 1;
  }
  const pxy = preset?.xy_colors?.[0];
  if (state.xy && Array.isArray(pxy) && pxy.length === 2) {
    return Math.abs(pxy[0] - state.xy[0]) < 0.002 && Math.abs(pxy[1] - state.xy[1]) < 0.002;
  }
  return false;
}

export function effectColourPayload(
  fx: EffectActiveState,
): { kelvin: number } | { xy: XyTuple } | { rgb: RgbTuple } | Record<never, never> {
  if (fx.white && fx.kelvin !== undefined) return { kelvin: fx.kelvin };
  if (fx.xy) return { xy: [...fx.xy] as XyTuple };
  return fx.rgb ? { rgb: [...fx.rgb] as RgbTuple } : {};
}
