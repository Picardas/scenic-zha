import { cleanRgb, colorTempFromScene } from "./colors.js";

function effectSpeedRange(scene) {
  const num = (v, fallback) => (typeof v === "number" && Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : fallback);
  const min = num(scene?.min_speed, 0);
  const rawMax = num(scene?.max_speed, 1);
  const max = rawMax > min ? rawMax : 1;
  const minSafe = rawMax > min ? min : 0;
  const def = Math.min(max, Math.max(minSafe, num(scene?.default_speed, 0.5)));
  return { min: minSafe, max, def };
}

const EFFECT_SPEED_STEPS = 12;

function nearestEffectSpeedStep(speed, range) {
  const val = typeof speed === "number" && Number.isFinite(speed) ? speed : range.def;
  const clamped = Math.min(range.max, Math.max(range.min, val));
  const span = range.max - range.min;
  if (span <= 0) return 1;
  const pos = ((clamped - range.min) / span) * (EFFECT_SPEED_STEPS - 1);
  return Math.max(1, Math.min(EFFECT_SPEED_STEPS, Math.ceil(pos - 0.5) + 1));
}

function effectSpeedFromStep(step, range) {
  const n = Number(step);
  const defStep = nearestEffectSpeedStep(range.def, range);
  const clamped = Math.max(1, Math.min(EFFECT_SPEED_STEPS, Math.round(Number.isFinite(n) ? n : defStep)));
  if (clamped === defStep) return range.def;
  const raw = range.min + ((clamped - 1) / (EFFECT_SPEED_STEPS - 1)) * (range.max - range.min);
  return Math.round(raw * 10000) / 10000;
}


// ---- Scene sets ----------------------------------------------------------

const DEFAULT_FRONT_SCENES = [
  "natural_light",
  "cool_bright",
  "read",
  "concentrate",
  "energize",
  "relax",
  "rest",
  "nightlight",
];

function defaultSceneOrder(all) {
  const front = DEFAULT_FRONT_SCENES.filter((id) => all.includes(id));
  const rest = all.filter((id) => !front.includes(id));
  return { order: [...front, ...rest] };
}

function sceneOrder(all, saved) {
  const s = saved || defaultSceneOrder(all);
  const savedOrder = Array.isArray(s.order) ? s.order : [];
  const unseen = all.filter((id) => !savedOrder.includes(id));
  const order = [...savedOrder.filter((id) => all.includes(id)), ...unseen];
  return { order };
}

// ---- Scene strip ---------------------------------------------------------

// Hue-style scene strip: strictly at most 2 rows, scrolling horizontally past 3 columns.
function stripRows(count) {
  return count <= 3 ? 1 : 2;
}

function stripSizes(width) {
  const cw = Math.max(96, Math.min(132, (width - 3 * 10) / 3.35));
  return {
    cw,
    rh: Math.round(Math.max(116, Math.min(138, cw * 1.14))),
  };
}

// ---- Scene editor --------------------------------------------------------

const DYNAMIC_SPEED_STEPS = [
  0.3730158, 0.4365079, 0.4841269, 0.5, 0.5396825, 0.563492,
  0.6031746, 0.6269841, 0.7301587, 0.7539682, 0.8174603, 0.8809523,
];
const DEFAULT_SPEED = DYNAMIC_SPEED_STEPS[7];

function nearestDynamicSpeedStep(speed) {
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

function dynamicSpeedFromStep(step) {
  const n = Number(step);
  const clamped = Math.max(1, Math.min(12, Math.round(Number.isFinite(n) ? n : 8)));
  return DYNAMIC_SPEED_STEPS[clamped - 1];
}


function paletteStopsFromScene(scene) {
  const rgbs = Array.isArray(scene?.rgb_colors)
    ? scene.rgb_colors.map((c, i) => ({ rgb: cleanRgb(c), i })).filter((e) => e.rgb)
    : [];
  const bris = Array.isArray(scene?.brightness) ? scene.brightness : [];
  const xys = Array.isArray(scene?.xy_colors) ? scene.xy_colors : [];
  let stops = rgbs.slice(0, 9).map(({ rgb, i }) => {
    const stop = {
      rgb,
      brightness: Math.min(100, Math.max(1, Math.round(Number(bris[i]) || 70))),
    };
    if (Array.isArray(xys[i]) && xys[i].length === 2) {
      const [x, y] = xys[i];
      if (typeof x === "number" && typeof y === "number" && Number.isFinite(x) && Number.isFinite(y)) stop.xy = [x, y];
    }
    return stop;
  });
  if (stops.length === 0) {
    stops = [{ rgb: [255, 170, 90], brightness: 70 }];
  }
  return stops;
}

const DEFAULT_SMART_TRANSITION = 60;

function defaultSmartSlots() {
  return [
    { kind: "time", scene_key: "energize", hour: 7, minute: 0 },
    { kind: "sunset", scene_key: "relax", offset_minutes: 0 },
  ];
}

function normalizeSmartSlot(raw) {
  const kind = raw?.kind === "sunrise" || raw?.kind === "sunset" ? raw.kind : "time";
  const scene_key = typeof raw?.scene_key === "string" && raw.scene_key.trim() ? raw.scene_key.trim() : "relax";
  if (kind === "time") {
    const hour = Math.max(0, Math.min(23, Math.trunc(Number(raw?.hour) || 0)));
    const minute = Math.max(0, Math.min(59, Math.trunc(Number(raw?.minute) || 0)));
    return { kind: "time", scene_key, hour, minute };
  }
  const offset_minutes = Math.max(-720, Math.min(720, Math.trunc(Number(raw?.offset_minutes) || 0)));
  return { kind, scene_key, offset_minutes };
}

function smartSlotNominalMinutes(slot) {
  return slot.kind === "time"
    ? slot.hour * 60 + slot.minute
    : (slot.kind === "sunrise" ? 360 : 1080) + (slot.offset_minutes || 0);
}

function sortSmartSlots(slots) {
  return slots.sort((a, b) => smartSlotNominalMinutes(a) - smartSlotNominalMinutes(b));
}

function smartSlotsFromScene(scene) {
  if (Array.isArray(scene?.slots) && scene.slots.length >= 2) {
    return sortSmartSlots(scene.slots.slice(0, 24).map(normalizeSmartSlot));
  }
  return defaultSmartSlots();
}

function formatSlotTime(hour, minute) {
  const h = Math.max(0, Math.min(23, Math.trunc(Number(hour) || 0)));
  const m = Math.max(0, Math.min(59, Math.trunc(Number(minute) || 0)));
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

function parseSlotTime(value) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(String(value || "").trim());
  if (!match) return null;
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  if (!Number.isInteger(hour) || !Number.isInteger(minute) || hour < 0 || hour > 23 || minute < 0 || minute > 59) {
    return null;
  }
  return { hour, minute };
}

function isValidFixedSlotTime(slot) {
  return slot?.kind === "time"
    && Number.isInteger(slot.hour) && slot.hour >= 0 && slot.hour <= 23
    && Number.isInteger(slot.minute) && slot.minute >= 0 && slot.minute <= 59;
}

function smartFixedMinGapSeconds(slots) {
  const mins = (slots || [])
    .filter((s) => isValidFixedSlotTime(s))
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

const defaultStaticColour = () => ({ rgb: [255, 178, 94], brightness: 75 });
const defaultDynamicStops = () => [
  { rgb: [255, 106, 61], brightness: 90 },
  { rgb: [255, 181, 71], brightness: 80 },
  { rgb: [122, 75, 224], brightness: 75 },
];
const cloneColourStop = (stop) => ({
  rgb: [...stop.rgb],
  brightness: stop.brightness,
  ...(stop.xy ? { xy: [...stop.xy] } : {}),
});

const LIBRARY_SPLITS = [
  ["dynamic", "Dynamic"],
  ["effect", "Effects"],
  ["static", "Static"],
  ["smart", "24hr"],
];
const LIBRARY_SPLIT_LABELS = Object.fromEntries(LIBRARY_SPLITS);
const librarySplitLabel = (split) => LIBRARY_SPLIT_LABELS[split] ?? "Dynamic";

function isCustomLibraryScene(scene) {
  return scene?.kind === "palette" && scene?.source === "custom";
}

function isStaticCustomScene(scene) {
  return isCustomLibraryScene(scene) && Array.isArray(scene.rgb_colors) && scene.rgb_colors.length <= 1;
}

function librarySceneSplit(scene) {
  if (scene?.kind === "smart") return "smart";
  if (scene?.kind === "effect") return "effect";
  if (scene?.kind === "standard" || isStaticCustomScene(scene)) return "static";
  return "dynamic";
}

function isBuiltinScene(scene) {
  return Boolean(scene && (scene.kind === "standard" || scene.source === "builtin"));
}

function sceneCategories(scene) {
  return Array.isArray(scene?.categories)
    ? scene.categories.filter((c) => typeof c === "string" && c.trim()).map((c) => c.trim())
    : [];
}

function sceneEffectCategoryName(scene, effectCategories = []) {
  if (scene?.kind !== "effect" || scene?.source === "custom" || !Array.isArray(effectCategories)) return "";
  const base = scene.base || scene.key;
  const cat = effectCategories.find((c) => Array.isArray(c?.effects) && c.effects.includes(base));
  return cat?.name || "";
}

function groupLibraryScenes(scenes, initialKeys) {
  const have = initialKeys instanceof Set ? initialKeys : new Set(initialKeys || []);
  const list = Array.isArray(scenes) ? scenes : [];
  const presetsByBase = new Map();
  for (const s of list) {
    if (s?.kind === "effect" && s.source !== "custom") {
      const base = s.base || s.key;
      if (!presetsByBase.has(base)) presetsByBase.set(base, []);
      presetsByBase.get(base).push(s);
    }
  }
  const seenBases = new Set();
  const out = [];
  for (const s of list) {
    if (!s || s.kind === "saved") continue;
    if (s.kind === "effect" && s.source !== "custom") {
      const base = s.base || s.key;
      if (seenBases.has(base)) continue;
      seenBases.add(base);
      if (have.has(base)) continue;
      const presets = [...(presetsByBase.get(base) || [s])].sort((a, b) => (Number(a.preset) || 1) - (Number(b.preset) || 1));
      const primary = presets.find((p) => (Number(p.preset) || 1) === 1) || presets[0];
      out.push({ ...primary, presets });
    } else {
      if (have.has(s.key)) continue;
      out.push(s);
    }
  }
  return out;
}

function subCategoriesForSplit(split, availableScenes, paletteCategories = [], effectCategories = []) {
  const list = Array.isArray(availableScenes) ? availableScenes : [];
  if (split === "dynamic") {
    const dyn = list.filter((s) => librarySceneSplit(s) === "dynamic");
    const matchingGalleryCats = (Array.isArray(paletteCategories) ? paletteCategories : []).filter((cat) =>
      dyn.some((s) => Array.isArray(s.categories) && s.categories.includes(cat)),
    );
    const hasCustomDyn = dyn.some((s) => isCustomLibraryScene(s));
    return [
      ["all", "All"],
      ...matchingGalleryCats.map((c) => [c, c]),
      ...(hasCustomDyn ? [["__custom__", "Custom"]] : []),
    ];
  }
  if (split === "effect") {
    const eff = list.filter((s) => librarySceneSplit(s) === "effect");
    const matchingEffectCats = (Array.isArray(effectCategories) ? effectCategories : []).filter((cat) =>
      Array.isArray(cat?.effects) && eff.some((s) => s.source !== "custom" && cat.effects.includes(s.base || s.key)),
    );
    const hasCustomEff = eff.some((s) => s.source === "custom");
    return [
      ["all", "All"],
      ...matchingEffectCats.map((c) => [c.key, c.name]),
      ...(hasCustomEff ? [["__custom__", "Custom"]] : []),
    ];
  }
  return [];
}

function matchesSubCategory(scene, split, subChip) {
  if (!subChip || subChip === "all") return true;
  if (split === "dynamic") {
    return subChip === "__custom__"
      ? isCustomLibraryScene(scene)
      : Boolean(scene?.categories?.includes(subChip));
  }
  return true;
}

function matchesLibraryPrefix(text, query) {
  if (!text) return false;
  const lower = String(text).toLowerCase();
  return lower.startsWith(query) || lower.split(/[\s\-·]+/).some((word) => word.startsWith(query));
}

function matchesLibrarySearch(scene, query, effectCategories = []) {
  if (!scene) return false;
  if (!query) return true;
  const q = String(query).toLowerCase();
  const cats = sceneCategories(scene);
  const effCatName = sceneEffectCategoryName(scene, effectCategories);
  const presetNames = Array.isArray(scene.presets) ? scene.presets.map((p) => p?.chip_name) : [];
  const identityFields = [scene.name, scene.key, ...cats, effCatName, scene.slot_label, scene.chip_name, scene.base, ...presetNames];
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
function gallerySectionRows(count) {
  return count <= 4 ? 1 : 2;
}

const GALLERY_DEFAULT_ORDER = [
  "energize", "read", "rest", "relax", "concentrate",
  "nightlight", "cool_bright", "bright", "dimmed", "daylight_bright",
];

function sortGalleryDefaults(scenes) {
  const rank = (s) => {
    const idx = GALLERY_DEFAULT_ORDER.indexOf(s.key);
    return idx < 0 ? GALLERY_DEFAULT_ORDER.length : idx;
  };
  return [...scenes].sort((a, b) => rank(a) - rank(b));
}

function buildGallerySections(availableScenes, paletteCategories = [], { chip = "all" } = {}) {
  const pool = (Array.isArray(availableScenes) ? availableScenes : [])
    .filter((s) => s && s.kind !== "effect" && s.kind !== "saved");
  const cats = Array.isArray(paletteCategories) ? paletteCategories : [];
  const sections = [];
  const push = (key, title, scenes, carousel) => {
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
      push(cat, cat, dyn.filter((s) => Array.isArray(s.categories) && s.categories.includes(cat)), true);
    }
    push("custom_dynamic", "Custom", dyn.filter((s) => isCustomLibraryScene(s)), true);
    return sections;
  }

  push("all_day", "All-Day Scenes", pool.filter((s) => s.kind === "smart"), true);
  push("defaults", "Defaults", sortGalleryDefaults(pool.filter((s) => s.kind === "standard")), true);
  const dyn = pool.filter((s) => librarySceneSplit(s) === "dynamic");
  for (const cat of cats) {
    if (cat === "All-Day Scenes") continue;
    push(cat, cat, dyn.filter((s) => Array.isArray(s.categories) && s.categories.includes(cat)), true);
  }
  push("custom", "Custom", pool.filter((s) => isCustomLibraryScene(s)), true);
  return sections;
}

function buildEffectSections(availableScenes, effectCategories = []) {
  const eff = (Array.isArray(availableScenes) ? availableScenes : [])
    .filter((s) => s?.kind === "effect");
  const cats = Array.isArray(effectCategories) ? effectCategories : [];
  const matched = new Set();
  const sections = [];
  for (const cat of cats) {
    const list = eff.filter((s) => s.source !== "custom" && Array.isArray(cat?.effects) && cat.effects.includes(s.base || s.key));
    for (const s of list) matched.add(s.key);
    if (list.length) sections.push({ key: cat.key, title: cat.name, scenes: list });
  }
  const other = eff.filter((s) => s.source !== "custom" && !matched.has(s.key));
  if (other.length) sections.push({ key: "__other__", title: "Effects", scenes: other });
  const custom = eff.filter((s) => s.source === "custom");
  if (custom.length) sections.push({ key: "__custom__", title: "Custom", scenes: custom });
  return sections;
}


function indexLibraryEffects(scenes) {
  const basesByKey = new Map();
  const presetsByBase = new Map();
  const seenPresetKeys = new Set();
  for (const sc of scenes || []) {
    if (sc?.kind !== "effect" || sc.source === "custom") continue;
    const base = sc.base || sc.key;
    const preset = Number(sc.preset) || 1;
    const pk = `${base}:${preset}`;
    if (!seenPresetKeys.has(pk)) {
      seenPresetKeys.add(pk);
      if (!presetsByBase.has(base)) presetsByBase.set(base, []);
      presetsByBase.get(base).push(sc);
    }
  }
  for (const [base, list] of presetsByBase) {
    list.sort((a, b) => (Number(a.preset) || 1) - (Number(b.preset) || 1));
    basesByKey.set(base, list[0]);
  }
  return { basesByKey, presetsByBase };
}

function filterEffectPresets(presets, base, hasColor) {
  const all = Array.isArray(presets) ? presets : [];
  if (hasColor) return all;
  return all.filter((p) => Boolean(colorTempFromScene(p)) || (base === "candle" && (Number(p.preset) || 1) === 1));
}

function isEffectPresetActive(preset, state, { hasColor = true, base = null } = {}) {
  if (!state) return false;
  const pct = colorTempFromScene(preset);
  if (state.white) {
    return Boolean(pct && Math.abs(Math.round(pct.kelvin) - state.kelvin) <= 10);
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

function effectColourPayload(fx) {
  if (fx.white) return { kelvin: fx.kelvin };
  if (fx.xy) return { xy: [...fx.xy] };
  return fx.rgb ? { rgb: [...fx.rgb] } : {};
}

export { DEFAULT_SMART_TRANSITION, DEFAULT_SPEED, DYNAMIC_SPEED_STEPS, EFFECT_SPEED_STEPS, buildEffectSections, buildGallerySections, cloneColourStop, defaultDynamicStops, defaultSmartSlots, defaultStaticColour, dynamicSpeedFromStep, effectColourPayload, effectSpeedFromStep, effectSpeedRange, filterEffectPresets, formatSlotTime, gallerySectionRows, groupLibraryScenes, indexLibraryEffects, isBuiltinScene, isEffectPresetActive, isValidFixedSlotTime, librarySceneSplit, matchesLibrarySearch, matchesSubCategory, nearestDynamicSpeedStep, nearestEffectSpeedStep, normalizeSmartSlot, paletteStopsFromScene, parseSlotTime, sceneOrder, smartFixedMinGapSeconds, smartSlotNominalMinutes, smartSlotsFromScene, sortSmartSlots, stripRows, stripSizes, subCategoriesForSplit };
