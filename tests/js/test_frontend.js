// Tests for the dashboard's pure TypeScript logic modules, run directly in Node 22.
// Run from the repo root: `node tests/js/test_frontend.js`

// ---- Minimal browser stand-ins (no Lit, no component DOM mocks) --------------

let onPage = []; // what document.querySelectorAll finds
const fakeElement = (tag) => ({
  localName: tag,
  children: [],
  append(...kids) { this.children.push(...kids.flat()); },
  replaceChildren(...kids) { this.children = kids; },
  setAttribute() {},
  addEventListener() {},
});

// A customElements registry whose whenDefined resolves on define, as the browser's does.
function registry() {
  const classes = new Map();
  const waits = new Map();
  return {
    get: (tag) => classes.get(tag),
    define(tag, cls) {
      classes.set(tag, cls);
      waits.get(tag)?.();
    },
    whenDefined: (tag) => (classes.has(tag) ? Promise.resolve() : new Promise((resolve) => waits.set(tag, resolve))),
  };
}

Object.assign(globalThis, {
  window: globalThis,
  HTMLElement: class {},
  customElements: registry(),
  document: { createElement: fakeElement, querySelector: () => null, querySelectorAll: () => onPage },
});

const mods = await Promise.all([
  import("../../frontend/src/constants.ts"),
  import("../../frontend/src/colors.ts"),
  import("../../frontend/src/images.ts"),
  import("../../frontend/src/library.ts"),
  import("../../frontend/src/light-bar-math.ts"),
  import("../../frontend/src/light-picker-math.ts"),
  import("../../frontend/src/add-scene-logic.ts"),
  import("../../frontend/src/offline.ts"),
  import("../../frontend/src/routines-logic.ts"),
  import("../../frontend/src/store.ts"),
  import("../../frontend/src/ha-integration.ts"),
  import("../../frontend/src/ui.ts"),
  import("../../frontend/src/i18n.ts"),
  import("../../frontend/src/state.ts"),
]);
const T = Object.assign({}, ...mods);
const { resolveLanguage, STRINGS, t } = T;

// ---- Runner & helpers --------------------------------------------------------

const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const flush = async () => { for (let i = 0; i < 10; i++) await null; };
function check(ok, message) {
  if (!ok) throw new Error(message);
}
const equal = (a, b, what) => check(JSON.stringify(a) === JSON.stringify(b), `${what}: ${JSON.stringify(a)} != ${JSON.stringify(b)}`);

const shownHue = (h) => T.rgbToHsv(T.shownColour(T.hsvToRgb(h, 1, 255)))[0];
const toHex = (rgb) => `#${rgb.map((n) => n.toString(16).padStart(2, "0")).join("")}`;

// ---- Constants / sceneIcon ---------------------------------------------------

test("sceneIcon covers all 5 scene kinds, known keys, effect base fallback, and unknown fallbacks", () => {
  for (const [key, want] of [
    ["natural_light", "mdi:sun-clock"],
    ["golden_hours", "mdi:weather-sunset"],
    ["natures_colours", "mdi:leaf"],
    ["custom_smart", "mdi:sun-clock"],
  ]) {
    equal(T.sceneIcon({ kind: "smart", key }), want, `smart:${key}`);
  }

  for (const [key, want] of [
    ["dimmed", "mdi:brightness-4"],
    ["relax", "mdi:sofa"],
    ["read", "mdi:book-open-variant"],
    ["bright", "mdi:brightness-7"],
    ["nightlight", "mdi:weather-night"],
    ["concentrate", "mdi:lightbulb-on"],
    ["energize", "mdi:lightning-bolt"],
    ["rest", "mdi:candle"],
    ["cool_bright", "mdi:white-balance-sunny"],
    ["daylight_bright", "mdi:weather-sunny"],
    ["other_standard", "mdi:lightbulb-outline"],
  ]) {
    equal(T.sceneIcon({ kind: "standard", key }), want, `standard:${key}`);
  }

  equal(T.sceneIcon({ kind: "saved", key: "captured:1" }), "mdi:bookmark-outline", "saved");

  for (const [scene, want, label] of [
    [{ kind: "effect", key: "fire" }, "mdi:fire", "builtin key without base"],
    [{ kind: "effect", key: "candle:2", base: "candle" }, "mdi:candle", "preset base fallback"],
    [{ kind: "effect", key: "effect:custom1", base: "cosmos" }, "mdi:star-four-points", "custom effect base fallback"],
    [{ kind: "effect", key: "effect:unknown", base: "not_an_effect" }, "mdi:shimmer", "unknown base fallback"],
    [{ kind: "effect", key: "not_an_effect" }, "mdi:shimmer", "unknown effect key fallback"],
  ]) {
    equal(T.sceneIcon(scene), want, label);
  }

  equal(T.sceneIcon({ kind: "palette", key: "savanna_sunset" }), "mdi:palette", "palette");
  equal(T.sceneIcon({ kind: "mystery", key: "x" }), "mdi:palette", "unknown kind fallback");
});

// ---- Colours -----------------------------------------------------------------

test("rgbToHsv and hsvToRgb round trip", () => {
  for (const rgb of [[255, 0, 0], [255, 128, 0], [10, 200, 90], [40, 40, 220], [128, 128, 128]]) {
    const [h, s, v] = T.rgbToHsv(rgb);
    equal(T.hsvToRgb(h, s, v), rgb, `round trip of ${rgb}`);
  }
  equal(T.rgbToHsv([255, 255, 0]), [60, 1, 255], "yellow");
});

test("shownColour preserves hues monotonically, tints whites, and boosts pales", () => {
  check(shownHue(0) < 1, `red shows at hue ${shownHue(0)}`);
  check(Math.abs(shownHue(30) - 30) < 1, `orange shows at hue ${shownHue(30)}`);
  check(Math.abs(shownHue(60) - 60) < 1, `yellow shows at hue ${shownHue(60)}`);
  for (let h = 1; h <= 70; h++) check(shownHue(h) >= shownHue(h - 1), `hue ${h} shows below hue ${h - 1}`);
  check(Math.abs(shownHue(20) - 20) < 1 && Math.abs(shownHue(40) - 40) < 1, "oranges aren't distorted by tanh");
  const cool = T.shownColour([240, 245, 255]);
  const warm = T.shownColour([255, 246, 230]);
  check(cool[2] > cool[0], `cool white tinted blue: ${cool}`);
  check(warm[0] > warm[2], `warm white tinted creamy: ${warm}`);
  const [, paleS] = T.rgbToHsv(T.shownColour([255, 210, 210]));
  check(paleS >= 0.4, `pale colour saturation boosted: ${paleS}`);
});

test("xyToRgb and kelvinToRgb share sRGB D65 and fix Wake Up XY vs CT ordering", () => {
  equal(T.xyToRgb([0.5610, 0.4042]), [255, 119, 0], "nightlight XY");
  equal(T.kelvinToRgb(1698), [255, 119, 0], "1698 K matches nightlight XY");
  equal(T.kelvinToRgb(2000), [255, 139, 22], "2000 K sRGB");
  equal(T.kelvinToRgb(1000), [255, 23, 0], "1000 K deep ember");

  const bedroomXy = {
    state: "on",
    attributes: { color_mode: "xy", xy_color: [0.5610, 0.4042], rgb_color: [255, 161, 40] },
  };
  const bedsideCt2000 = {
    state: "on",
    attributes: { color_mode: "color_temp", color_temp_kelvin: 2000, rgb_color: [255, 137, 14] },
  };
  const bedsideCt1698 = {
    state: "on",
    attributes: { color_mode: "color_temp", color_temp_kelvin: 1698, rgb_color: [255, 121, 0] },
  };

  const xyBar = T.barColourState(null, bedroomXy, []).rgb;
  const ct2000Bar = T.barColourState(null, bedsideCt2000, []).rgb;
  const ct1698Bar = T.barColourState(null, bedsideCt1698, []).rgb;
  equal(xyBar, [242, 113, 0], "Bedroom XY ~1698 K badge");
  equal(ct2000Bar, [243, 131, 18], "Bedside CT 2000 K badge");
  equal(ct1698Bar, xyBar, "CT 1698 K matches XY ~1698 K identically");
  check(T.rgbToHsv(xyBar)[0] < T.rgbToHsv(ct2000Bar)[0], "warmer ~1698 K renders lower hue than 2000 K");
});

test("rgbToXy and miredsToRgb round-trip in sRGB D65 and order Planckian temperatures monotonically", () => {
  for (const rgb of [[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 255], [255, 119, 0]]) {
    const xy = T.rgbToXy(rgb);
    equal(T.xyToRgb(xy), rgb, `round trip of ${rgb}`);
  }
  equal(T.rgbToXy([0, 0, 0]), [0, 0], "black rgbToXy");

  const nlRgb = T.xyToRgb([0.5610, 0.4042]);
  equal(T.miredsToRgb(589), nlRgb, "589 mireds matches nightlight XY");
  const ramp = [1000, 600, 589, 500, 447, 370].map((m) => T.miredsToRgb(m));
  const greens = ramp.map((rgb) => rgb[1]);
  equal(greens, [...greens].sort((a, b) => a - b), "green channel monotonic across mired ramp");
  check(
    ramp[0][1] < ramp[1][1] && ramp[1][1] < ramp[3][1] && ramp[3][1] < ramp[4][1] && ramp[4][1] < ramp[5][1],
    `strict green ramp progression: ${greens}`,
  );
});

test("sceneRgbColors, sceneBrightness, and isDynamicScene cover all 5 scene kinds", () => {
  const warmWhite = T.miredsToRgb(T.DEFAULT_WARM_MIREDS);

  // smart: with and without slot_swatch
  const smartNoSwatch = { kind: "smart", key: "natural_light", slot_key: null, slot_label: null };
  equal(T.sceneRgbColors(smartNoSwatch), [warmWhite], "smart without slot_swatch RGB");
  equal(T.sceneBrightness(smartNoSwatch), [100], "smart without slot_swatch brightness");
  equal(T.isDynamicScene(smartNoSwatch), false, "smart without slot_swatch not dynamic");

  const smartWithXySwatch = {
    kind: "smart",
    key: "natural_light",
    slot_key: "relax",
    slot_label: "Relax",
    slot_swatch: { xy_colors: [[0.5610, 0.4042]], brightness: [42] },
  };
  equal(T.sceneRgbColors(smartWithXySwatch), [[255, 119, 0]], "smart with XY slot_swatch RGB");
  equal(T.sceneBrightness(smartWithXySwatch), [42], "smart with XY slot_swatch brightness");
  equal(T.isDynamicScene(smartWithXySwatch), false, "smart with slot_swatch not dynamic");

  const smartWithCtSwatch = {
    kind: "smart",
    key: "golden_hours",
    slot_key: "sunset",
    slot_label: "Sunset",
    slot_swatch: { color_temperature: { kelvin: 2700, brightness: 65 }, brightness: [65] },
  };
  equal(T.sceneRgbColors(smartWithCtSwatch), [T.kelvinToRgb(2700)], "smart with CT slot_swatch RGB");
  equal(T.sceneBrightness(smartWithCtSwatch), [65], "smart with CT slot_swatch brightness");

  // standard: xy vs CT
  const stdXy = { kind: "standard", key: "nightlight", xy_colors: [[0.5610, 0.4042]], brightness: [10] };
  equal(T.sceneRgbColors(stdXy), [[255, 119, 0]], "standard XY RGB");
  equal(T.sceneBrightness(stdXy), [10], "standard XY brightness");
  equal(T.isDynamicScene(stdXy), false, "standard XY not dynamic");

  const stdCt = { kind: "standard", key: "relax", color_temperature: { kelvin: 2200, brightness: 56 }, brightness: [56] };
  equal(T.sceneRgbColors(stdCt), [T.kelvinToRgb(2200)], "standard CT RGB");
  equal(T.sceneBrightness(stdCt), [56], "standard CT brightness");
  equal(T.isDynamicScene(stdCt), false, "standard CT not dynamic");

  // saved: populated & empty []
  const savedPop = {
    kind: "saved",
    key: "saved:1",
    lamps: [
      { xy: [0.5610, 0.4042], brightness: 80 },
      { mireds: 500, brightness: 45 },
      { brightness: 20 },
    ],
  };
  equal(T.sceneRgbColors(savedPop), [[255, 119, 0], T.miredsToRgb(500), warmWhite], "saved populated RGB");
  equal(T.sceneBrightness(savedPop), [80, 45, 20], "saved populated brightness");
  equal(T.isDynamicScene(savedPop), false, "saved populated not dynamic");

  const savedEmpty = { kind: "saved", key: "saved:empty", lamps: [] };
  equal(T.sceneRgbColors(savedEmpty), [warmWhite], "saved empty returns warm white");
  equal(T.sceneBrightness(savedEmpty), [1], "saved empty returns [1]");
  equal(T.isDynamicScene(savedEmpty), false, "saved empty not dynamic");

  // effect: xy vs CT
  const fxXy = { kind: "effect", key: "candle", base: "candle", xy_colors: [[0.5610, 0.4042]], brightness: [26] };
  equal(T.sceneRgbColors(fxXy), [[255, 119, 0]], "effect XY RGB");
  equal(T.sceneBrightness(fxXy), [26], "effect XY brightness");
  equal(T.isDynamicScene(fxXy), false, "effect XY not dynamic");

  const fxCt = {
    kind: "effect",
    key: "candle:3",
    base: "candle",
    color_temperature: { kelvin: 2200, brightness: 30 },
    brightness: [30],
  };
  equal(T.sceneRgbColors(fxCt), [T.kelvinToRgb(2200)], "effect CT RGB");
  equal(T.sceneBrightness(fxCt), [30], "effect CT brightness");
  equal(T.isDynamicScene(fxCt), false, "effect CT not dynamic");

  // palette: multi-stop vs CT-only
  const palMulti = {
    kind: "palette",
    key: "savanna_sunset",
    xy_colors: [[0.64, 0.33], [0.15, 0.06]],
    brightness: [90, 70],
  };
  equal(T.sceneRgbColors(palMulti), [[255, 0, 0], [0, 0, 255]], "palette multi-stop RGB");
  equal(T.sceneBrightness(palMulti), [90, 70], "palette multi-stop brightness");
  equal(T.isDynamicScene(palMulti), true, "palette multi-stop is dynamic");

  const palCt = {
    kind: "palette",
    key: "custom:ct",
    color_temperature: { kelvin: 3000, brightness: 60 },
    brightness: [60],
  };
  equal(T.sceneRgbColors(palCt), [T.kelvinToRgb(3000)], "palette CT-only RGB");
  equal(T.sceneBrightness(palCt), [60], "palette CT-only brightness");
  equal(T.isDynamicScene(palCt), false, "palette CT-only not dynamic");
});

test("effectStops keeps raw candle stops and gradients customized prism", () => {
  const { stops } = T.effectStops({ kind: "effect", key: "candle", xy_colors: [T.rgbToXy([255, 120, 20])] });
  const look = T.sceneLook(stops, { raw: true });
  for (const stop of stops) check(look["--swatch"].includes(`rgb(${stop})`), `stop ${stop} changed`);

  const defaultRainbow = T.effectStops({
    kind: "effect", source: "builtin", base: "prism", preset: 1, key: "prism",
    xy_colors: [[0.2116, 0.0759]],
  });
  equal(defaultRainbow.stops, [[116, 86, 255], [255, 78, 176], [255, 192, 74], [52, 220, 214]], "default prism rainbow");

  for (const [label, extra] of [
    ["flagged", { customized: true, xy_colors: [[0.2116, 0.0759]] }],
    ["shifted", { xy_colors: [[0.64, 0.33]] }],
    ["white", { color_temperature: { kelvin: 3000, brightness: 100 } }],
  ]) {
    const res = T.effectStops({ kind: "effect", source: "builtin", base: "prism", preset: 1, key: "prism", ...extra });
    check(res.stops.length === 3, `${label} prism uses 3-stop gradient`);
    if (label === "white") check(res.white === true, "kelvin prism marked white");
  }
});

test("sceneLook picks --ink from lower-half stops and sanitizes non-numeric raw RGB entries (S2)", () => {
  const darkBottom = T.sceneLook([[240, 240, 255], [240, 240, 255], [30, 20, 120], [20, 15, 90]], { raw: true });
  equal(darkBottom["--ink"], "#fff", "bright top / dark bottom uses white ink");
  const brightBottom = T.sceneLook([[40, 10, 60], [50, 15, 75], [240, 190, 90], [250, 210, 120]], { raw: true });
  equal(brightBottom["--ink"], "rgba(0, 0, 0, 0.87)", "dark top / bright bottom uses dark ink");

  const dirty = T.sceneLook([["1);background:red", 2, 3], [300, -10, 12.6]], { raw: true });
  check(!dirty["--wash"].includes("background:red") && dirty["--wash"].includes("255,0,13"), "clamps numeric RGB and drops injected entry");
  const allBad = T.sceneLook([["bad", NaN, Infinity]], { raw: true });
  check(allBad["--wash"].includes("255,193,7"), "all-invalid raw stops fall back to AMBER");
});

// ---- Images ------------------------------------------------------------------

test("sceneImageUrl accepts local root-relative paths and rejects unsafe values", () => {
  equal(T.sceneImageUrl({ image: "/local/scenic_zha/scenes/relax.webp?v=1a" }), "/local/scenic_zha/scenes/relax.webp?v=1a", "valid URL");
  for (const bad of ["", null, "https://evil.example/a.webp", "//evil.example/a.webp", "/\\evil.example/a.webp", "/\t/evil.example/a.webp", "javascript:alert(1)", "relative/a.webp"]) {
    equal(T.sceneImageUrl({ image: bad }), null, `rejects ${JSON.stringify(bad)}`);
  }
  equal([T.sceneImageUrl({}), T.sceneImageUrl(null)], [null, null], "missing/null scene");
});

// ---- Library & smart slot helpers --------------------------------------------

test("sceneOrder orders saved keys, appends unseen keys, drops missing keys, and omits hidden", () => {
  const result = T.sceneOrder(["bright", "relax", "read", "candle"], { order: ["read", "gone", "bright"], hidden: ["relax"] });
  equal(result, { order: ["read", "bright", "relax", "candle"] }, "normalized order");
  const fallback = T.sceneOrder(["candle", "relax", "natural_light"], null);
  equal(fallback, { order: ["natural_light", "relax", "candle"] }, "default order");
});

test("Hue 12-step dynamic and effect speed helpers round-trip and clamp cleanly", () => {
  equal([T.nearestDynamicSpeedStep(0.6269841), T.nearestDynamicSpeedStep(0.3730158), T.nearestDynamicSpeedStep(0.8809523)], [8, 1, 12], "nearest dynamic steps");
  equal([T.dynamicSpeedFromStep(0), T.dynamicSpeedFromStep(15), T.dynamicSpeedFromStep(4)], [0.3730158, 0.8809523, 0.5], "dynamic step clamping");

  equal(T.EFFECT_SPEED_STEPS, 12, "effect speed uses 12 discrete steps");
  for (const [min, max, def] of [[0, 1, 0.5], [0.1984, 0.5, 0.5], [0.25, 0.6151, 0.5], [0.3889, 0.5794, 0.5]]) {
    const range = { min, max, def };
    const vals = [];
    for (let s = 1; s <= 12; s++) {
      const v = T.effectSpeedFromStep(s, range);
      vals.push(v);
      equal(T.nearestEffectSpeedStep(v, range), s, `round-trip step ${s} for [${min}, ${max}]`);
      if (s > 1) check(v > vals[s - 2], `step ${s} strictly increases for [${min}, ${max}]`);
    }
    equal([vals[0], vals[11]], [min, max], `endpoints match [${min}, ${max}]`);
  }
});

test("groupLibraryScenes, subCategoriesForSplit, matchesSubCategory, and multi-category search", () => {
  const paletteCats = ["Cozy", "Relax", "Unused"];
  const effectCats = [
    { key: "flames", name: "Flames", effects: ["candle", "fire"] },
    { key: "loops", name: "Loops", effects: ["prism", "opal"] },
  ];
  const scenes = [
    { key: "saved_1", kind: "saved", name: "Saved One" },
    { key: "p_multi", kind: "palette", source: "builtin", name: "Warm Glow", categories: ["Cozy", "Relax"], xy_colors: [[0.52, 0.39], [0.46, 0.38]] },
    { key: "p_in_room", kind: "palette", source: "builtin", name: "Already Here", categories: ["Cozy"], xy_colors: [[0.52, 0.39], [0.46, 0.38]] },
    { key: "p_custom", kind: "palette", source: "custom", name: "My Dyn", xy_colors: [[0.2, 0.25], [0.15, 0.06]] },
    { key: "candle:2", kind: "effect", source: "builtin", base: "candle", preset: 2, chip_name: "Orange", name: "Candle · Orange" },
    { key: "candle", kind: "effect", source: "builtin", base: "candle", preset: 1, chip_name: "Default", name: "Candle" },
    { key: "fire", kind: "effect", source: "builtin", base: "fire", preset: 1, chip_name: "Default", name: "Fireplace" },
    { key: "effect:custom1", kind: "effect", source: "custom", base: "candle", name: "My Candle" },
  ];

  const grouped = T.groupLibraryScenes(scenes, new Set(["p_in_room", "fire"]));
  equal(grouped.map((s) => s.key), ["p_multi", "p_custom", "candle", "effect:custom1"], "filters saved/present and groups built-in effects");
  const candleRow = grouped.find((s) => s.key === "candle");
  equal(candleRow.presets.map((p) => p.preset), [1, 2], "attaches sorted presets to primary effect row");

  equal(T.subCategoriesForSplit("all", grouped, paletteCats, effectCats), [], "all has no sub-categories");
  equal(T.subCategoriesForSplit("static", grouped, paletteCats, effectCats), [], "static has no sub-categories");
  equal(T.subCategoriesForSplit("smart", grouped, paletteCats, effectCats), [], "smart has no sub-categories");
  equal(
    T.subCategoriesForSplit("dynamic", grouped, paletteCats, effectCats),
    [["all", "All"], ["Cozy", "Cozy"], ["Relax", "Relax"], ["__custom__", "Custom"]],
    "dynamic sub-categories match available scenes + Custom",
  );
  equal(
    T.subCategoriesForSplit("effect", grouped, paletteCats, effectCats),
    [["all", "All"], ["flames", "Flames"], ["__custom__", "Custom"]],
    "effect sub-categories match available built-in bases + Custom",
  );

  check(T.matchesSubCategory(grouped[0], "dynamic", "Cozy") === true, "multi-category Cozy");
  check(T.matchesSubCategory(grouped[0], "dynamic", "Relax") === true, "multi-category Relax");
  check(T.matchesSubCategory(grouped[1], "dynamic", "__custom__") === true, "custom dynamic");
  check(T.matchesSubCategory(grouped[0], "dynamic", "__custom__") === false, "builtin not custom");

  check(T.matchesLibrarySearch(grouped[0], "relax", effectCats) === true, "search matches second category");
  check(T.matchesLibrarySearch(candleRow, "flames", effectCats) === true, "search matches effect category name");
  check(T.matchesLibrarySearch(candleRow, "orange", effectCats) === true, "search matches preset chip name");
  check(T.matchesLibrarySearch(grouped[1], "custom dynamic", effectCats) === true, "search matches custom dynamic synonym");
});

test("gallerySectionRows, buildGallerySections, and buildEffectSections organize Hue picker views", () => {
  equal([T.gallerySectionRows(4), T.gallerySectionRows(5)], [1, 2], "gallerySectionRows");
  const paletteCats = ["All-Day Scenes", "Pure", "Lush", "Unused"];
  const effectCats = [{ key: "flames", name: "Flames", effects: ["candle", "fire"] }, { key: "loops", name: "Loops", effects: ["prism"] }];
  const scenes = [
    { key: "saved_1", kind: "saved", name: "Saved" },
    { key: "natural_light", kind: "smart", source: "builtin", name: "Natural light" },
    { key: "my_24h", kind: "smart", source: "custom", name: "My 24hr" },
    { key: "dimmed", kind: "standard", name: "Dimmed" },
    { key: "energize", kind: "standard", name: "Energize" },
    { key: "custom_stat", kind: "palette", source: "custom", name: "Warm White", xy_colors: [[0.45, 0.41]] },
    { key: "custom_dyn", kind: "palette", source: "custom", name: "My Dyn", xy_colors: [[0.64, 0.33], [0.15, 0.06]] },
    { key: "hazy_days", kind: "palette", source: "builtin", name: "Hazy days", categories: ["All-Day Scenes", "Pure"], xy_colors: [[0.32, 0.33], [0.30, 0.31]] },
    { key: "lily", kind: "palette", source: "builtin", name: "Lily", categories: ["Lush"], xy_colors: [[0.42, 0.31], [0.28, 0.48]] },
    { key: "candle", kind: "effect", source: "builtin", base: "candle", name: "Candle" },
    { key: "effect:c1", kind: "effect", source: "custom", base: "candle", name: "My Flame" },
  ];

  const all = T.buildGallerySections(scenes, paletteCats, { chip: "all" });
  equal(all.map((s) => s.key), ["all_day", "defaults", "Pure", "Lush", "custom"], "all tab order");
  equal(all[0].scenes.map((s) => s.key), ["natural_light", "my_24h"], "All-Day holds 24hr only");
  equal(all[1].scenes.map((s) => s.key), ["energize", "dimmed"], "Defaults ordered Hue-style");
  equal(all[4].scenes.map((s) => s.key), ["custom_stat", "custom_dyn"], "Custom holds custom palettes");
  check(all.every((s) => s.carousel === true), "all tab sections are carousels");
  equal(T.buildGallerySections(scenes, paletteCats, { chip: "smart" }).map((s) => [s.key, s.carousel]), [["smart", false], ["custom_smart", false]], "smart tab grids");
  equal(T.buildGallerySections(scenes, paletteCats, { chip: "static" }).map((s) => [s.key, s.carousel]), [["defaults", false], ["custom_static", false]], "static tab grids");
  equal(T.buildGallerySections(scenes, paletteCats, { chip: "dynamic" }).map((s) => s.key), ["All-Day Scenes", "Pure", "Lush", "custom_dynamic"], "dynamic tab");
  equal(T.buildEffectSections(scenes, effectCats).map((s) => [s.key, s.scenes.map((x) => x.key)]), [["flames", ["candle"]], ["__custom__", ["effect:c1"]]], "effect sections");
});

test("smartFixedMinGapSeconds, parseSlotTime, and normalizeSmartSlot handle wraparound and bounds", () => {
  equal([T.parseSlotTime("7:05"), T.parseSlotTime("23:59"), T.parseSlotTime("24:00"), T.parseSlotTime("12:60"), T.parseSlotTime("bad")], [{ hour: 7, minute: 5 }, { hour: 23, minute: 59 }, null, null, null], "parseSlotTime");
  equal(T.normalizeSmartSlot({ kind: "time", scene_key: " energize ", hour: 29, minute: -4 }), { kind: "time", scene_key: "energize", hour: 23, minute: 0 }, "clamps time");
  equal(T.normalizeSmartSlot({ kind: "sunrise", scene_key: "", offset_minutes: -900 }), { kind: "sunrise", scene_key: "relax", offset_minutes: -720 }, "clamps solar");
  equal(T.normalizeSmartSlot({ kind: "weird", scene_key: "dimmed", hour: 6, minute: 30 }), { kind: "time", scene_key: "dimmed", hour: 6, minute: 30 }, "unknown kind");
  equal(T.smartFixedMinGapSeconds([{ kind: "time", hour: 8, minute: 0 }, { kind: "sunrise", offset_minutes: 0 }]), null, "<2 fixed slots");
  equal(T.smartFixedMinGapSeconds([{ kind: "time", hour: 8, minute: 0 }, { kind: "time", hour: 8, minute: 45 }, { kind: "time", hour: 20, minute: 0 }]), 45 * 60, "daytime gap");
  equal(T.smartFixedMinGapSeconds([{ kind: "time", hour: 0, minute: 5 }, { kind: "time", hour: 23, minute: 50 }]), 15 * 60, "midnight wraparound");
});

test("smartSlotNominalMinutes and sortSmartSlots sort clock and solar slots stably", () => {
  equal(
    [
      T.smartSlotNominalMinutes({ kind: "time", hour: 7, minute: 15 }),
      T.smartSlotNominalMinutes({ kind: "sunrise", offset_minutes: -30 }),
      T.smartSlotNominalMinutes({ kind: "sunrise", offset_minutes: 0 }),
      T.smartSlotNominalMinutes({ kind: "sunset", offset_minutes: -60 }),
      T.smartSlotNominalMinutes({ kind: "sunset", offset_minutes: 45 }),
    ],
    [435, 330, 360, 1020, 1125],
    "nominal minutes",
  );
  const slots = [
    { kind: "sunset", scene_key: "relax", offset_minutes: 0 },
    { kind: "time", scene_key: "first", hour: 6, minute: 0 },
    { kind: "sunrise", scene_key: "second", offset_minutes: 0 },
    { kind: "time", scene_key: "night", hour: 22, minute: 30 },
    { kind: "time", scene_key: "morning", hour: 5, minute: 15 },
  ];
  equal(
    T.sortSmartSlots(slots).map((s) => s.scene_key),
    ["morning", "first", "second", "relax", "night"],
    "sorted and tie-stable",
  );
});

test("indexLibraryEffects dedupes/sorts and filterEffectPresets filters CT-only sparkle", () => {
  const lib = [
    { key: "custom_fx", kind: "effect", source: "custom", base: "candle", preset: 1 },
    { key: "candle:3", kind: "effect", base: "candle", preset: 3, chip_name: "Warm White", color_temperature: { kelvin: 2000 } },
    { key: "candle", kind: "effect", base: "candle", preset: 1, chip_name: "Default", xy_colors: [[0.49, 0.41]] },
    { key: "candle:1_dup", kind: "effect", base: "candle", preset: 1, chip_name: "Dup" },
    { key: "candle:2", kind: "effect", base: "candle", preset: 2, chip_name: "Orange", xy_colors: [[0.58, 0.39]] },
    { key: "sparkle", kind: "effect", base: "sparkle", preset: 1, chip_name: "Default", xy_colors: [[0.3, 0.3]] },
    { key: "bright", kind: "standard", name: "Bright" },
  ];
  const { basesByKey, presetsByBase } = T.indexLibraryEffects(lib);
  equal([...basesByKey.keys()], ["candle", "sparkle"], "skips custom and non-effects");
  equal([basesByKey.get("candle").key, presetsByBase.get("candle").map((p) => p.key)], ["candle", ["candle", "candle:2", "candle:3"]], "dedupes and sorts presets");
  equal(T.filterEffectPresets(presetsByBase.get("sparkle"), "sparkle", false), [], "CT-only sparkle drops non-CT preset");
});

// ---- Light bar math ----------------------------------------------------------

test("pctToBri, scaleBrightnessProportional, and groupBrightnessTargets handle floors, 255 pinning, and single-groupcast", () => {
  equal([T.pctToBri(0, true), T.pctToBri(1, true), T.pctToBri(1, false), T.pctToBri(100, true), T.pctToBri(120, false), T.pctToBri(50, true)], [2, 2, 3, 255, 255, 128], "pctToBri");
  equal(T.scaleBrightnessProportional([], 50).size, 0, "empty map");
  const atMin = T.scaleBrightnessProportional([{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 100, minBri: 3 }], 1);
  equal([atMin.get("a"), atMin.get("b")], [2, 3], "1% floors");
  const atMax = T.scaleBrightnessProportional([{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 100, minBri: 3 }], 100);
  equal([atMax.get("a"), atMax.get("b")], [255, 255], "100% caps");
  const up = T.scaleBrightnessProportional([{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 40, minBri: 3 }], 70);
  equal([up.get("a"), up.get("b")], [255, 102], "water-fill up");
  const downSignify = T.scaleBrightnessProportional([{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 10, minBri: 2 }], 10);
  equal([downSignify.get("b"), downSignify.get("a")], [2, 49], "down Signify");
  const downGeneric = T.scaleBrightnessProportional([{ id: "a", baseBri: 200, minBri: 3 }, { id: "b", baseBri: 10, minBri: 3 }], 10);
  equal([downGeneric.get("b"), downGeneric.get("a")], [3, 48], "down generic");

  const plan = T.groupBrightnessTargets(
    { entity: "light.group", member_entities: ["light.a", "light.b"], has_signify: true },
    {
      "light.a": { state: "on", attributes: { brightness: 120 } },
      "light.b": { state: "on", attributes: { brightness: 120 } },
    },
    80,
  );
  equal([plan.kind, plan.entityId, plan.brightness], ["single", "light.group", 204], "uniform targets use single groupcast");
});

test("roomTileSubtitle formats room and Whole House umbrella states", () => {
  const cases = [
    [{ unavailable: true, shownOn: true, pct: 80 }, {}, "Unavailable"],
    [{ unavailable: false, shownOn: false, useGroupCounts: true }, {}, "Off"],
    [{ unavailable: false, shownOn: false, useGroupCounts: true }, { house: true }, "All lights off"],
    [{ shownOn: true, scene: { name: "Savanna sunset" }, pct: 58 }, {}, "Savanna sunset · 58%"],
    [{ shownOn: true, scene: null, pct: 0 }, {}, "On"],
    [{ unavailable: true, unresponsive: true }, {}, "Not responding"],
    [{ shownOn: false, useGroupCounts: true, offlineCount: 1 }, {}, "Off · 1 offline"],
    [{ shownOn: true, useGroupCounts: true, pct: 60, offlineCount: 1 }, {}, "60% · 1 offline"],
    [{ shownOn: true, useGroupCounts: true, pct: 60, scene: { name: "Relax" }, offlineCount: 2 }, {}, "Relax · 60% · 2 offline"],
    [{ shownOn: true, useGroupCounts: true, pct: 60, onCount: 2, availCount: 2, offlineCount: 1 }, { house: true }, "2 of 2 on · 60% · 1 offline"],
    [{ shownOn: true, scene: null, pct: 72 }, {}, "72%"],
    [{ shownOn: true, scene: { name: "Relax" }, pct: 72, dragged: 35 }, {}, "Relax · 35%"],
    [{ shownOn: true, useGroupCounts: true, scene: null, onCount: 2, availCount: 4, pct: 65 }, { house: true }, "2 of 4 on · 65%"],
    [{ shownOn: true, useGroupCounts: true, scene: { name: "Natural light" }, onCount: 4, availCount: 4, pct: 71 }, { house: true }, "Natural light · 71%"],
  ];
  for (const [state, opts, want] of cases) equal(T.roomTileSubtitle(state, opts), want, want);
});

// ---- Light picker helpers ----------------------------------------------------

test("wheelPointToHs and hsToWheelPct round-trip cardinal angles, center, and clamp beyond radius", () => {
  for (const [h, s] of [[0, 100], [90, 100], [180, 100], [270, 100], [45, 50], [215, 75]]) {
    const { xPct, yPct } = T.hsToWheelPct(h, s);
    const back = T.wheelPointToHs(xPct - 50, yPct - 50, 50);
    check(Math.min(Math.abs(back.h - h), 360 - Math.abs(back.h - h)) < 0.01 && Math.abs(back.s - s) < 0.01, `round-trip ${h},${s}`);
  }
  equal([T.hsToWheelPct(123, 0), T.wheelPointToHs(0, 0, 100).s, T.wheelPointToHs(240, 0, 100)], [{ xPct: 50, yPct: 50 }, 0, { h: 0, s: 100 }], "center and clamp");
  const diag = T.wheelPointToHs(-150, -150, 100);
  check(Math.abs(diag.s - 100) < 0.01 && Math.abs(diag.h - 225) < 0.01, "diagonal clamp");
});

test("ctSliderFractionToKelvin and kelvinToCtSliderFraction round-trip in mired space", () => {
  for (const [ctMin, ctMax, samples] of [[2000, 6500, [2000, 2700, 3500, 4500, 6500]], [1000, 20000, [1000, 1500, 2000, 2700, 6500, 12000, 20000]]]) {
    equal([T.ctSliderFractionToKelvin(0, ctMin, ctMax), T.ctSliderFractionToKelvin(1, ctMin, ctMax)], [ctMin, ctMax], `${ctMin}-${ctMax} endpoints`);
    for (const k of samples) {
      const f = T.kelvinToCtSliderFraction(k, ctMin, ctMax);
      check(f >= 0 && f <= 1 && Math.abs(T.ctSliderFractionToKelvin(f, ctMin, ctMax) - k) <= 1, `${ctMin}-${ctMax} ${k}K`);
    }
  }
  const midWide = T.ctSliderFractionToKelvin(0.5, 1000, 20000);
  check(midWide >= 1800 && midWide <= 2100, `wide midpoint ${midWide}`);
  equal([T.ctSliderFractionToKelvin(0.5, 3000, 3000), T.kelvinToCtSliderFraction(3000, 3000, 3000)], [3000, 0], "degenerate range");
  equal(T.ctDiscPointToKelvin(0, -108, 108, 2000, 6500), { kelvin: 2000, xPct: 50, yPct: 0 }, "disc top warmest");
  equal(T.ctDiscPointToKelvin(0, 108, 108, 2000, 6500), { kelvin: 6500, xPct: 50, yPct: 100 }, "disc bottom coolest");
  const centre = T.ctDiscPointToKelvin(0, 0, 108, 2000, 6500);
  equal([centre.kelvin, centre.xPct, centre.yPct], [T.ctSliderFractionToKelvin(0.5, 2000, 6500), 50, 50], "disc centre");
  const clamped = T.ctDiscPointToKelvin(216, 0, 108, 2000, 6500);
  check(Math.hypot(clamped.xPct - 50, clamped.yPct - 50) <= 50.01 && clamped.xPct === 100 && clamped.yPct === 50, "disc clamp");
});

test("lampCapabilities resolves RGB+Hue effects, CT-only wide Kelvin, plain dimmable, and on/off", () => {
  equal(
    T.lampCapabilities({ entity_id: "light.a", kind: "dynamic", hue_effects: true }, { attributes: { supported_color_modes: ["color_temp", "xy"], min_color_temp_kelvin: 2000, max_color_temp_kelvin: 6500 } }, { ct_min_kelvin: 2200, ct_max_kelvin: 6000 }),
    { dimmable: true, hasColor: true, hasCt: true, ctMin: 2000, ctMax: 6500, hasEffects: true, effectKeys: T.ALL_EFFECT_KEYS },
    "RGB+Hue",
  );
  equal(
    T.lampCapabilities({ entity_id: "light.b", kind: "color_temp", hue_effects: true }, { attributes: { supported_color_modes: ["color_temp"], min_color_temp_kelvin: 1000, max_color_temp_kelvin: 20000 } }, { ct_min_kelvin: 2000, ct_max_kelvin: 6500 }),
    { dimmable: true, hasColor: false, hasCt: true, ctMin: 1000, ctMax: 20000, hasEffects: true, effectKeys: T.CT_ONLY_EFFECTS },
    "CT-only+Hue",
  );
  const plain = T.lampCapabilities({ entity_id: "light.c", kind: "plain" }, { attributes: { supported_color_modes: ["brightness"] } }, {});
  equal([plain.dimmable, plain.hasColor, plain.hasCt, plain.hasEffects, plain.effectKeys], [true, false, false, false, []], "plain dimmable");
  const relay = T.lampCapabilities({ entity_id: "light.d", kind: "on_off" }, { attributes: { supported_color_modes: ["onoff"] } }, {});
  equal([relay.dimmable, relay.hasColor, relay.hasCt, relay.hasEffects], [false, false, false, false], "on/off relay");
});

test("initialPickerTab prioritizes active effect, color_temp mode, colour, then scenes", () => {
  const full = { dimmable: true, hasColor: true, hasCt: true, hasEffects: true };
  const plain = { dimmable: true, hasColor: false, hasCt: false, hasEffects: false };
  const cases = [
    [full, { state: "on", attributes: { color_mode: "xy" } }, { activeEffect: "candle", hasScenes: true }, "effects"],
    [full, { state: "off", attributes: { color_mode: "xy" } }, { activeEffect: "candle", hasScenes: true }, "color"],
    [full, { state: "on", attributes: { color_mode: "color_temp" } }, { hasScenes: true }, "temp"],
    [full, { state: "on", attributes: { color_mode: "xy" } }, { hasScenes: true }, "color"],
    [plain, { state: "on", attributes: {} }, { hasScenes: true }, "scenes"],
    [{ ...plain, dimmable: false }, { state: "on", attributes: {} }, { hasScenes: false }, null],
  ];
  for (const [caps, st, opts, want] of cases) equal(T.initialPickerTab(caps, st, opts), want, String(want));
});

// ---- Add-scene logic ---------------------------------------------------------

test("smartCardSlotStops rotates late-night slots, samples 4 stops, and requires >= 2 valid stops", () => {
  const energizeXy = T.rgbToXy([255, 253, 248]);
  const nightlightXy = [0.5610, 0.4042];
  const catalog = new Map([
    ["nightlight", { key: "nightlight", kind: "standard", xy_colors: [nightlightXy], brightness: [10] }],
    ["energize", { key: "energize", kind: "standard", xy_colors: [energizeXy], brightness: [100] }],
    ["concentrate", { key: "concentrate", kind: "standard", xy_colors: [T.rgbToXy([255, 213, 179])], brightness: [95] }],
    ["read", { key: "read", kind: "standard", xy_colors: [T.rgbToXy([255, 173, 102])], brightness: [85] }],
    ["relax", { key: "relax", kind: "standard", xy_colors: [T.rgbToXy([255, 148, 43])], brightness: [56] }],
    ["rest", { key: "rest", kind: "standard", xy_colors: [T.rgbToXy([255, 155, 50])], brightness: [35] }],
  ]);
  const naturalLight = {
    key: "natural_light", kind: "smart",
    slots: [
      { kind: "time", scene_key: "nightlight", hour: 0, minute: 0 },
      { kind: "time", scene_key: "energize", hour: 7, minute: 0 },
      { kind: "time", scene_key: "concentrate", hour: 10, minute: 0 },
      { kind: "sunset", scene_key: "read", offset_minutes: 0 },
      { kind: "time", scene_key: "relax", hour: 20, minute: 0 },
      { kind: "time", scene_key: "rest", hour: 22, minute: 0 },
    ],
  };
  const stops = T.smartCardSlotStops(naturalLight, catalog);
  equal(
    [stops.length, stops.map((s) => s.bri), stops[0].colours, stops[3].colours],
    [4, [100, 85, 56, 10], [T.xyToRgb(energizeXy)], [[255, 119, 0]]],
    "6-slot sampling",
  );
  const threeSlot = T.smartCardSlotStops({
    key: "custom_24", kind: "smart",
    slots: [{ kind: "time", scene_key: "nightlight", hour: 1, minute: 30 }, { kind: "sunset", scene_key: "relax", offset_minutes: 0 }, { kind: "sunrise", scene_key: "energize", offset_minutes: 0 }],
  }, Object.fromEntries(catalog));
  equal(threeSlot.map((s) => s.bri), [100, 56, 10], "plain object lookup");
  equal(T.smartCardSlotStops({ kind: "palette", slots: naturalLight.slots }, catalog), [], "non-smart");
  equal(T.smartCardSlotStops({ kind: "smart", slots: [{ kind: "time", scene_key: "energize", hour: 8, minute: 0 }, { kind: "time", scene_key: "missing_scene", hour: 20, minute: 0 }] }, new Map([["energize", catalog.get("energize")]])), [], "<2 valid stops");
});

// ---- Offline & unresponsive lights -------------------------------------------

test("offline helpers handle unavailable, unknown, shared unresponsive_lamps, and local state-ref auto-clear", () => {
  const prevData = T.shared.data;
  T.localUnresponsive.clear();
  try {
    T.shared.data = { unresponsive_lamps: ["light.shared_dead"] };
    const stOn = { state: "on", attributes: { brightness: 200 } };
    const stOff = { state: "off", attributes: {} };
    const stUnavail = { state: "unavailable", attributes: {} };
    const stUnk = { state: "unknown", attributes: {} };
    equal(
      [
        T.isStateUnavailable(null),
        T.isStateUnavailable(stUnavail),
        T.isStateUnavailable(stUnk),
        T.isStateUnavailable(stOn),
      ],
      [true, true, true, false],
      "isStateUnavailable covers missing, unavailable, unknown",
    );
    equal(
      [
        T.isLampUnresponsive("light.shared_dead", stOn),
        T.isLampUnresponsive("light.ok", stOn),
        T.isLightOffline("light.shared_dead", stOn),
        T.isLightOffline("light.unavail", stUnavail),
        T.isLightOffline("light.unk", stUnk),
        T.isLightOffline("light.ok", stOn),
      ],
      [true, false, true, true, true, false],
      "shared unresponsive_lamps and HA unavailability",
    );

    // Local unresponsive fallback auto-clears when HA state object reference changes.
    T.localUnresponsive.set("light.local_dead", stOn);
    equal(T.isLampUnresponsive("light.local_dead", stOn), true, "localUnresponsive active on matching ref");
    equal(T.isLampUnresponsive("light.local_dead", stOff), false, "localUnresponsive auto-clears on new state ref");
    equal(T.localUnresponsive.has("light.local_dead"), false, "stale localUnresponsive entry deleted");

    equal(
      [
        T.isDeliveryError({ message: "Failed to deliver message: MAC_NO_ACK" }),
        T.isDeliveryError({ message: "Failed to send request: device did not respond" }),
        T.isDeliveryError({ code: "home_assistant_error", translation_key: "send_failed", message: "Could not start the scene" }),
        T.isDeliveryError({ code: "timeout", message: "Request failed" }),
        T.isDeliveryError({ code: "unauthorized", message: "Unauthorized" }),
        T.isDeliveryError({ code: "invalid_format", message: "Invalid format" }),
        T.isDeliveryError({ code: "home_assistant_error", message: "This light has no moving scene of its own to pause or play." }),
        T.isDeliveryError({ code: "home_assistant_error", message: "light.lamp does not support candle" }),
        T.isDeliveryError({ code: "home_assistant_error", message: "Warm has nothing for this light." }),
        T.isDeliveryError({ code: "connection_lost", message: "Connection lost" }),
      ],
      [true, true, true, true, false, false, false, false, false, false],
      "isDeliveryError matches delivery errors and ignores business/connection errors",
    );
  } finally {
    T.shared.data = prevData;
    T.localUnresponsive.clear();
  }
});

test("reconcileUnresponsive hands off and clears local marks on backend recovery without HA state change", () => {
  const prevData = T.shared.data;
  T.localUnresponsive.clear();
  try {
    const stOn = { state: "on", attributes: { brightness: 180 } };
    const hass = { states: { "light.lamp": stOn } };
    T.shared.data = { unresponsive_lamps: [] };

    // Local mark applies immediately when backend has not reported it yet.
    T.markLightUnresponsive(hass, "light.lamp", { report: false });
    equal([T.localUnresponsive.has("light.lamp"), T.isLampUnresponsive("light.lamp", stOn)], [true, true], "local mark active");

    // Backend confirms the unresponsive lamp -> local mark handed off to shared.data.
    const confirmed = { unresponsive_lamps: ["light.lamp"] };
    T.reconcileUnresponsive(T.shared.data, confirmed);
    T.shared.data = confirmed;
    equal([T.localUnresponsive.has("light.lamp"), T.isLampUnresponsive("light.lamp", stOn)], [false, true], "handed off to backend");

    // Backend recovers lamp (e.g. ZDO announce) with unchanged HA state object -> clears immediately.
    const recovered = { unresponsive_lamps: [] };
    T.reconcileUnresponsive(T.shared.data, recovered);
    T.shared.data = recovered;
    equal(T.isLampUnresponsive("light.lamp", stOn), false, "clears immediately on backend recovery");

    // If backend already lists the lamp, markLightUnresponsive does not duplicate into localUnresponsive.
    T.shared.data = confirmed;
    T.markLightUnresponsive(hass, "light.lamp", { report: false });
    equal(T.localUnresponsive.has("light.lamp"), false, "no local duplicate when backend already tracks lamp");

    // Backend clearing directly while an unconfirmed local mark existed also clears on prev->next drop.
    T.localUnresponsive.set("light.lamp", stOn);
    T.reconcileUnresponsive(confirmed, recovered);
    T.shared.data = recovered;
    equal([T.localUnresponsive.has("light.lamp"), T.isLampUnresponsive("light.lamp", stOn)], [false, false], "clears local mark when backend removes lamp");
  } finally {
    T.shared.data = prevData;
    T.localUnresponsive.clear();
  }
});

// ---- Routine controls & logic ------------------------------------------------

test("controlWidgetKind supports only the five routine helper domains", () => {
  const cases = [
    ["input_datetime.wake", { state: "07:00:00", attributes: { has_time: true } }, "time"],
    ["time.quiet", { state: "22:00:00" }, "time"],
    ["input_number.fade", { state: "10", attributes: { mode: "box" } }, "box"],
    ["input_select.mode", { state: "Auto", attributes: { options: ["Auto"] } }, "select"],
    ["input_boolean.enabled", { state: "on" }, "toggle"],
    ["switch.reading_plug", { state: "on" }, "missing"],
    ["number.fade", { state: "10", attributes: { mode: "box" } }, "missing"],
    ["select.mode", { state: "Auto", attributes: { options: ["Auto"] } }, "missing"],
  ];
  for (const [id, st, want] of cases) equal(T.controlWidgetKind(id, st), want, id);
});

test("roomAutomationsFor filters by zone_id and applies shared automation_order", () => {
  const prevData = T.shared.data;
  try {
    T.shared.data = null;
    equal(T.roomAutomationsFor("1001"), [], "null shared data returns []");
    T.shared.data = {
      room_automations: [
        { entity_id: "automation.a", zone_ids: ["1001", "56722"] },
        { entity_id: "automation.b", zone_ids: [1001] },
        { entity_id: "script.c", zone_ids: ["1001", "1003"] },
        { entity_id: "automation.other", zone_ids: ["1002"] },
      ],
      automation_order: ["script.c", "automation.missing", "automation.b"],
    };
    for (const [zid, want, label] of [
      ["1001", ["script.c", "automation.b", "automation.a"], "string zone_id"],
      [1001, ["script.c", "automation.b", "automation.a"], "numeric zone_id"],
      ["1003", ["script.c"], "single-item zone"],
      ["9999", [], "non-matching zone"],
    ]) {
      equal(T.roomAutomationsFor(zid).map((a) => a.entity_id), want, label);
    }
  } finally {
    T.shared.data = prevData;
  }
});

test("mergeAutomationOrder, formatClockTime, formatSolarOffset, formatWeekdays, formatRoutineSummary, and automationIcon", () => {
  equal(T.mergeAutomationOrder([], ["automation.c", "automation.a"], ["automation.a", "automation.b", "automation.c"]), ["automation.c", "automation.b", "automation.a"], "first merge");
  equal(T.mergeAutomationOrder(["automation.c", "automation.b", "automation.a"], ["automation.a", "automation.b"], ["automation.a", "automation.b", "automation.c"]), ["automation.c", "automation.a", "automation.b"], "swap subset");
  equal(T.mergeAutomationOrder(["automation.a"], [], ["automation.a"]), [], "empty clears");

  equal(T.formatClockTime("07:05", { locale: { language: "en-GB", time_format: "24" } }), "07:05", "24h");
  check(/7:05/.test(T.formatClockTime("07:05", { locale: { language: "en-US", time_format: "12" } })) && /am/i.test(T.formatClockTime("07:05", { locale: { language: "en-US", time_format: "12" } })), "12h am");
  check(/11:00/.test(T.formatClockTime("23:00", { locale: { language: "en-US", time_format: "12" } })) && /pm/i.test(T.formatClockTime("23:00", { locale: { language: "en-US", time_format: "12" } })), "12h pm");

  for (const [ev, off, want] of [["sunset", 0, "Sunset"], ["sunset", -3600, "Sunset \u22121h"], ["sunset", -5400, "Sunset \u22121h 30m"], ["sunrise", 900, "Sunrise +15m"]]) {
    equal(T.formatSolarOffset(ev, off), want, want);
  }
  for (const [days, want] of [
    [[], "No days"], [["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "Every day"],
    [["mon", "tue", "wed", "thu", "fri"], "Weekdays"], [["sat", "sun"], "Weekends"],
    [["sun", "mon", "tue", "wed", "thu"], "Sun\u2013Thu"], [["mon", "tue", "wed", "fri"], "Mon\u2013Wed, Fri"],
    [["tue", "thu"], "Tue, Thu"],
  ]) {
    equal(T.formatWeekdays(days), want, want);
  }

  const hass24 = {
    locale: { language: "en-GB", time_format: "24" },
    states: {
      "input_datetime.wake": { state: "2026-12-27 06:45:00" },
      "input_number.sunset_min": { state: "30" },
      "input_boolean.use_nl": { state: "off" },
      "input_datetime.bad": { state: "unavailable" },
    },
  };
  const summaryCases = [
    [{ kind: "wake_up", time: { value: "07:00", helper: "input_datetime.wake" }, weekdays: ["mon", "tue", "wed", "thu", "fri"] }, undefined, "06:45 \u00b7 Weekdays"],
    [{ kind: "wake_up", time: { value: "07:00", helper: "input_datetime.bad" }, weekdays: ["sat", "sun"] }, undefined, "07:00 \u00b7 Weekends"],
    [{ kind: "bedtime", time: { value: "23:00" }, weekdays: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] }, "1003", "23:00 \u00b7 Every day"],
    [{ kind: "nightlight", scene: { label: "Nightlight", by_zone: { 1003: "Soft Glow" } }, auto_off: { value: true }, auto_off_minutes: { value: 30 } }, "1003", "Soft Glow \u00b7 30 min"],
    [{ kind: "nightlight", scene: { label: "Nightlight" }, auto_off: { value: true, helper: "input_boolean.use_nl" }, auto_off_minutes: { value: 30 } }, "1003", "Nightlight"],
    [{ kind: "evening_lights", offset_sec: { value: -3600, helper: "input_number.sunset_min" } }, undefined, "Sunset \u221230m \u00b7 Every day"],
    [{ kind: "coming_home", offset_sec: { value: -3600 } }, undefined, "After sunset \u22121h"],
    [{ kind: "coming_home", offset_sec: { value: 0 } }, undefined, "After sunset"],
    [{ kind: "leaving_home", target_label: "Whole House" }, undefined, "Turn off Whole House"],
    [{ kind: "leaving_home" }, undefined, "Turn off lights"],
    [{ kind: "away", offset_sec: 0, stop_time: { value: "23:00" } }, undefined, "Sunset\u201323:00"],
    [{ kind: "schedule", triggers: [{ kind: "time", value: "22:30" }], workday: "on" }, undefined, "22:30 \u00b7 Workdays"],
    [{ kind: "schedule", triggers: [{ kind: "time", helper: "input_datetime.bad" }] }, undefined, ""],
  ];
  for (const [summary, zoneId, want] of summaryCases) {
    equal(T.formatRoutineSummary({ summary }, { hass: hass24, zoneId }), want, `${summary.kind}: ${want}`);
  }

  equal(T.summaryHelperIds({ kind: "nightlight", auto_off: { value: true, helper: "input_boolean.nl" }, auto_off_minutes: { value: 30, helper: "input_number.nl_min" } }), ["input_boolean.nl", "input_number.nl_min"], "summaryHelperIds");
  equal(T.automationIcon("automation.custom_nl_name", { attributes: {} }, { kind: "wake_up" }), "mdi:weather-sunset-up", "summary kind icon");
  equal(T.automationIcon("automation.custom_nl_name", { attributes: {} }, { kind: "nightlight" }), "mdi:weather-night", "nightlight kind icon");
  equal(T.automationIcon("automation.wake_up", { attributes: { icon: "mdi:alarm" } }, { kind: "wake_up" }), "mdi:alarm", "explicit icon wins");
});

test("toggleRoutine earlier failure does not clear a newer pending toggle", async () => {
  let rej1, res2;
  const hass = {
    states: { "automation.test": { state: "off", attributes: {} } },
    callService: (() => {
      let n = 0;
      return () => (++n === 1 ? new Promise((_, r) => { rej1 = r; }) : new Promise((r) => { res2 = r; }));
    })(),
  };
  T.toggleRoutine(hass, "automation.test", true);
  equal(T.routineOn("automation.test", hass.states["automation.test"]), true, "first pending");
  T.toggleRoutine(hass, "automation.test", false);
  rej1(new Error("boom"));
  await flush();
  // First rejection must not delete the second pending entry (whose value is false).
  hass.states["automation.test"].state = "on";
  equal(T.routineOn("automation.test", hass.states["automation.test"]), false, "second pending survives");
  res2();
  await flush();
});

// ---- Shared settings and the setup -------------------------------------------

test("the last card gone unsubscribes, and the next one subscribes afresh", async () => {
  let subscribed = 0;
  let unsubscribed = 0;
  const hass = { connection: { subscribeMessage: async () => { subscribed++; return () => { unsubscribed++; }; } } };
  const card = { _sharedChanged() {} };
  T.watchShared(hass, card);
  await flush();
  T.unwatchShared(card);
  await flush();
  check(subscribed === 1 && unsubscribed === 1, `subscribed ${subscribed}, unsubscribed ${unsubscribed}`);
  T.watchShared(hass, card);
  await flush();
  check(subscribed === 2, "not subscribed again");
  T.unwatchShared(card);
  await flush();
});

test("checkRooms reloads on rename, added room, and config_revision increment", async () => {
  let asked = 0;
  const zone = { zone_id: 1, light_entity_id: "light.living", lamps: [{ entity_id: "light.a" }], plugs: [{ entity_id: "switch.plug_a" }] };
  const hass = (name, plugName = "Plug A") => ({
    states: {
      "light.living": { attributes: { friendly_name: name } },
      "switch.plug_a": { attributes: { friendly_name: plugName } },
    },
    callWS: async () => { asked++; return { zones: [zone] }; },
  });
  T.shared.data = null;
  await T.loadSetup(hass("Living"), true);
  const card = { changed: 0, _sharedChanged() { this.changed++; } };
  T.shared.cards.add(card);
  try {
    T.checkRooms(hass("Living"));
    await flush();
    check(asked === 1 && card.changed === 0, "no reload when unchanged");
    T.checkRooms(hass("Lounge"));
    await flush();
    check(asked === 2 && card.changed === 1, `renamed: asked ${asked}, changed ${card.changed}`);
    T.checkRooms(hass("Lounge", "Desk Plug"));
    await flush();
    check(asked === 3 && card.changed === 2, `plug renamed: asked ${asked}, changed ${card.changed}`);
    T.shared.data = { zone_scenes: { 1: [], 2: [] }, config_revision: 10 };
    T.checkRooms(hass("Lounge", "Desk Plug"));
    await flush();
    check(asked === 4 && card.changed === 3, "new room reloads and baselines config_revision");
    T.shared.data = { zone_scenes: { 1: [], 2: [] }, config_revision: 10 };
    T.checkRooms(hass("Lounge", "Desk Plug"));
    await flush();
    check(asked === 4 && card.changed === 3, "same config_revision does not refetch");
    T.shared.data = { zone_scenes: { 1: [], 2: [] }, config_revision: 11 };
    T.checkRooms(hass("Lounge", "Desk Plug"));
    await flush();
    check(asked === 5 && card.changed === 4, "incremented config_revision refetches once");
  } finally {
    T.shared.cards.delete(card);
    T.shared.data = null;
  }
});

test("changeShared rolls back on WS rejection and waitForZoneScene resolves live push", async () => {
  const prevData = T.shared.data;
  const prevConn = T.shared.connection;
  const prevListeners = new Set(T.shared.listeners);
  const prevCards = new Set(T.shared.cards);
  try {
    let notified = 0;
    T.shared.cards.clear();
    T.shared.cards.add({ _sharedChanged() { notified++; } });
    T.shared.listeners.clear();
    T.shared.data = { room_order: ["a", "b"], zone_scenes: { 1: [] } };
    T.shared.connection = {};

    let rejectWs;
    T.changeShared({ callWS: () => new Promise((_res, rej) => { rejectWs = rej; }) }, { type: "set_room_order", order: ["b", "a"] }, (d) => { d.room_order = ["b", "a"]; });
    equal([T.shared.data.room_order, notified], [["b", "a"], 1], "optimistic update");
    rejectWs(new Error("boom"));
    await flush();
    equal([T.shared.data.room_order, notified], [["a", "b"], 2], "rollback");

    let resolved = null;
    const pending = T.waitForZoneScene("1", "custom:new", 500).then((v) => { resolved = v; });
    for (const fn of T.shared.listeners) fn({ zone_scenes: { 1: [{ key: "custom:new" }] } });
    await flush();
    equal(resolved, null, "ignores entry without scene_entity_id");
    const target = { key: "custom:new", scene_entity_id: "scene.room_new" };
    for (const fn of T.shared.listeners) fn({ zone_scenes: { 1: [target] } });
    await pending;
    equal([resolved, T.shared.listeners.size], [target, 0], "resolves and cleans listener");
    T.shared.data = { zone_scenes: { 1: [target] } };
    equal(await T.waitForZoneScene("1", "custom:new"), target, "immediate match");
    T.shared.connection = null;
    equal(await T.waitForZoneScene("1", "custom:missing"), null, "no connection returns null");
  } finally {
    T.shared.data = prevData;
    T.shared.connection = prevConn;
    T.shared.listeners.clear(); for (const fn of prevListeners) T.shared.listeners.add(fn);
    T.shared.cards.clear(); for (const c of prevCards) T.shared.cards.add(c);
  }
});

test("zoneHead populates plug_entities for 1-light rooms and umbrellas, omits on normal groups", () => {
  const bedroom = { zone_id: "1003", is_group: false, umbrella: false, light_entity_id: "light.bedroom", lamps: [{ entity_id: "light.bedroom" }], plugs: [{ entity_id: "switch.bedroom_plug" }] };
  const study = { zone_id: "1005", is_group: false, umbrella: false, light_entity_id: "light.study", lamps: [{ entity_id: "light.study" }], plugs: [{ entity_id: "switch.study_plug" }, { entity_id: "switch.bedroom_plug" }] };
  const livingGroup = { zone_id: "1001", is_group: true, umbrella: false, light_entity_id: "light.living_group", lamps: [{ entity_id: "light.lr_a" }, { entity_id: "light.lr_b" }], plugs: [{ entity_id: "switch.lr_plug" }] };
  const house = { zone_id: "56722", is_group: true, umbrella: true, light_entity_id: "light.whole_house", lamps: [{ entity_id: "light.bedroom" }, { entity_id: "light.study" }, { entity_id: "light.lr_a" }, { entity_id: "light.lr_b" }] };
  const all = [house, livingGroup, bedroom, study];
  const disp = { name: "Test", icon: "mdi:lightbulb" };
  equal(T.zoneHead(bedroom, disp, all).plug_entities, ["switch.bedroom_plug"], "1-light room");
  equal("plug_entities" in T.zoneHead(livingGroup, disp, all), false, "normal group omits plug_entities");
  equal(T.zoneHead(house, disp, all).plug_entities, ["switch.bedroom_plug", "switch.study_plug"], "umbrella deduped");
});

test("mergeZonePlugs dedupes standalone labelled plugs without affecting zoneHead", () => {
  const groupPlugs = [{ entity_id: "switch.group_plug", name: "Group" }];
  const labelled = [
    { entity_id: "switch.group_plug", name: "Dup" },
    { entity_id: "switch.xmas_tree", name: "Xmas Tree" },
  ];
  equal(T.mergeZonePlugs(groupPlugs, labelled).map((p) => [p.entity_id, p.name]), [
    ["switch.group_plug", "Group"],
    ["switch.xmas_tree", "Xmas Tree"],
  ], "merges and keeps zone.plugs entry first");
  equal(T.mergeZonePlugs(null, undefined), [], "handles null/undefined");
  const room = { zone_id: "1003", is_group: false, umbrella: false, light_entity_id: "light.bedroom", lamps: [{ entity_id: "light.bedroom" }], plugs: groupPlugs };
  const house = { zone_id: "56722", is_group: true, umbrella: true, light_entity_id: "light.whole_house", lamps: [{ entity_id: "light.bedroom" }, { entity_id: "light.other" }] };
  const prevData = T.shared.data;
  try {
    T.shared.data = { labelled_plugs: { 1003: labelled, 56722: labelled } };
    equal(T.zoneHead(room, { name: "R", icon: "mdi:lightbulb" }, [house, room]).plug_entities, ["switch.group_plug"], "room header ignores labelled plugs");
    equal(T.zoneHead(house, { name: "H", icon: "mdi:home" }, [house, room]).plug_entities, ["switch.group_plug"], "umbrella header ignores labelled plugs");
  } finally {
    T.shared.data = prevData;
  }
});

test("changeShared preserves concurrent mutation B when mutation A rejects", async () => {
  const prevData = T.shared.data;
  const prevCards = new Set(T.shared.cards);
  try {
    let rejA, rejB;
    T.shared.cards.clear();
    T.shared.data = { room_order: ["a", "b"], layouts: {} };
    T.changeShared({ callWS: () => new Promise((_, r) => { rejA = r; }) }, { type: "x" }, (d) => { d.room_order = ["b", "a"]; });
    T.changeShared({ callWS: () => new Promise((_, r) => { rejB = r; }) }, { type: "y" }, (d) => { d.room_order = ["c", "a"]; });
    rejA(new Error("fail A"));
    await flush();
    equal(T.shared.data.room_order, ["c", "a"], "mutation B is not clobbered by A rejection");
    rejB(new Error("fail B"));
    await flush();
    equal(T.shared.data.room_order, ["b", "a"], "mutation B rolls back to its own snapshot");
  } finally {
    T.shared.data = prevData;
    T.shared.cards.clear(); for (const c of prevCards) T.shared.cards.add(c);
  }
});

test("loadSetup ignores stale rejection and checkRooms retries after failure", async () => {
  const zone = { zone_id: 1, light_entity_id: "light.living", lamps: [], plugs: [] };
  let calls = 0;
  let rej1;
  const hass1 = { states: { "light.living": { attributes: { friendly_name: "Living" } } }, callWS: () => new Promise((_, r) => { calls++; rej1 = r; }) };
  const hass2 = { states: { "light.living": { attributes: { friendly_name: "Living" } } }, callWS: async () => { calls++; return { zones: [zone] }; } };
  const p1 = T.loadSetup(hass1, true).catch(() => "rej1");
  const p2 = T.loadSetup(hass2, true);
  equal(await p2, { zones: [zone] }, "newer load succeeds");
  rej1(new Error("stale"));
  equal(await p1, "rej1", "stale load rejects harmlessly");
  // Next non-forced loadSetup reuses the newer load instead of nulling setupAsked.
  await T.loadSetup({ states: {}, callWS: () => { throw new Error("should not refetch"); } });
  // Failed checkRooms reload restores roomNames so next call retries.
  let failNext = true;
  const hassRenamed = {
    states: { "light.living": { attributes: { friendly_name: "Den" } } },
    callWS: async () => {
      calls++;
      if (failNext) { failNext = false; throw new Error("offline"); }
      return { zones: [zone] };
    },
  };
  const before = calls;
  T.checkRooms(hassRenamed);
  await flush();
  T.checkRooms(hassRenamed);
  await flush();
  equal(calls - before, 2, "checkRooms retries after transient failure");
});

test("subscribeShared recovers on online event after exhausting retries", async () => {
  const prevWin = globalThis.window;
  const prevDoc = globalThis.document;
  const prevConn = T.shared.connection;
  const prevCards = new Set(T.shared.cards);
  const origSetTimeout = globalThis.setTimeout;
  const listeners = new Map();
  globalThis.window = {
    addEventListener: (k, fn) => listeners.set(`w:${k}`, fn),
    removeEventListener: (k, fn) => { if (listeners.get(`w:${k}`) === fn) listeners.delete(`w:${k}`); },
  };
  globalThis.document = {
    visibilityState: "visible",
    addEventListener: (k, fn) => listeners.set(`d:${k}`, fn),
    removeEventListener: (k, fn) => { if (listeners.get(`d:${k}`) === fn) listeners.delete(`d:${k}`); },
  };
  globalThis.setTimeout = (fn) => { fn(); return 0; };
  try {
    let attempts = 0;
    const conn = {
      subscribeMessage: () => {
        attempts++;
        return attempts <= 2 ? Promise.reject(new Error("down")) : Promise.resolve(() => {});
      },
    };
    T.shared.cards.clear();
    T.shared.cards.add({ _sharedChanged() {} });
    T.shared.connection = conn;
    T.subscribeShared(conn, 35);
    await flush();
    check(listeners.has("w:online"), "attaches online wake listener");
    const before = attempts;
    listeners.get("w:online")({ type: "online" });
    await flush();
    check(attempts > before && !listeners.has("w:online"), "re-subscribes and clears wake listener");
  } finally {
    T.dropShared();
    T.shared.connection = prevConn;
    T.shared.cards.clear(); for (const c of prevCards) T.shared.cards.add(c);
    globalThis.window = prevWin;
    globalThis.document = prevDoc;
    globalThis.setTimeout = origSetTimeout;
  }
});

// ---- Recolouring Home Assistant's light cards & Overview Lights redirect ----

const TILE = "hui-tile-card";
const SLIDER = "ha-state-control-light-brightness";
const RED = [255, 0, 0];
const HA_RED = "#ff0000";

class LitStub {
  updated() {}
  requestUpdate() { this.requests = (this.requests || 0) + 1; }
}
const styled = (values) => ({
  values,
  style: { getPropertyValue: (p) => values[p] ?? "", setProperty: (p, v) => { values[p] = v; } },
});
const shadow = (node) => ({ querySelector: () => node, querySelectorAll: () => [] });

function freshPage({ late = false } = {}) {
  globalThis.customElements = registry();
  onPage = [];
  const Tile = class extends LitStub {};
  const Slider = class extends LitStub {};
  customElements.define(TILE, Tile);
  if (!late) customElements.define(SLIDER, Slider);
  return { Tile, Slider };
}
function tile(Tile, value, config = {}) {
  const node = styled({ "--tile-color": value });
  const el = Object.assign(new Tile(), {
    _config: { entity: "light.x", ...config },
    hass: { states: { "light.x": { attributes: { rgb_color: RED } } } },
    shadowRoot: shadow(node),
  });
  return { el, node: node.values };
}
function slider(Slider, values) {
  const node = styled(values);
  const el = Object.assign(new Slider(), { localName: SLIDER, stateObj: { attributes: { rgb_color: RED } }, shadowRoot: shadow(node) });
  return { el, node: node.values };
}
const recolour = (opts = {}) => T.createLightRecolour({ colour: T.shownColour, log: { warn() {} }, ...opts });
const OURS = toHex(T.shownColour(RED));

test("recolours Home Assistant's colour, and puts it back when turned off", () => {
  const { Tile } = freshPage();
  const own = Tile.prototype.updated;
  const r = recolour();
  r.enable();
  const { el, node } = tile(Tile, HA_RED);
  el.updated();
  equal(node["--tile-color"], OURS, "recoloured");
  r.disable();
  equal(node["--tile-color"], HA_RED, "restored");
  check(Tile.prototype.updated === own, "updated() still wrapped");
});

test("recolours XY tile validating HA rgb_color rule and writing unified sRGB", () => {
  const { Tile } = freshPage();
  const r = recolour();
  r.enable();
  const haRgb = [255, 161, 40];
  const node = styled({ "--tile-color": toHex(haRgb) });
  const el = Object.assign(new Tile(), {
    _config: { entity: "light.xy" },
    hass: { states: { "light.xy": { attributes: { color_mode: "xy", xy_color: [0.5610, 0.4042], rgb_color: haRgb } } } },
    shadowRoot: shadow(node),
  });
  el.updated();
  equal(node.values["--tile-color"], toHex(T.shownColour([255, 119, 0])), "writes sRGB XY shownColour");
  check(!r.status().backedOff, "does not back off");
});

test("leaves a card's own colour and unknown values alone", () => {
  const { Tile } = freshPage();
  recolour().enable();
  const custom = tile(Tile, "#123456", { color: "teal" });
  const variable = tile(Tile, "var(--state-light-active-color)");
  custom.el.updated();
  variable.el.updated();
  equal(custom.node["--tile-color"], "#123456", "custom colour");
  equal(variable.node["--tile-color"], "var(--state-light-active-color)", "variable");
});

test("backs off after a streak of colours it doesn't know", () => {
  const { Tile } = freshPage();
  const r = recolour({ maxMissStreak: 3 });
  r.enable();
  const ours = tile(Tile, HA_RED);
  ours.el.updated();
  const odd = tile(Tile, "#00ff00");
  for (let i = 0; i < 3; i++) odd.el.updated();
  check(r.status().backedOff, "not backed off");
  equal(ours.node["--tile-color"], HA_RED, "ours restored");
});

test("a slider defined late re-renders at once", async () => {
  const { Slider } = freshPage({ late: true });
  recolour().enable();
  const { el } = slider(Slider, { "--control-slider-color": HA_RED });
  onPage = [el];
  customElements.define(SLIDER, Slider);
  await flush();
  check(el.requests === 1, `requestUpdate called ${el.requests ?? 0} times`);
});

test("isOverviewLightsPath matches HA Overview light routes and avoids loops", () => {
  for (const path of ["/light", "/light/", "/light/0", "/home/lights", "/home/light", "/lovelace/lights"]) {
    check(T.isOverviewLightsPath(path, "/scenic-zha-lights") === true, `matches ${path}`);
  }
  for (const path of ["/lights", "/lights/lights", "/scenic-zha-lights", "/scenic-zha-lights/0", "/home", "/config/lights", "/"]) {
    check(T.isOverviewLightsPath(path, path === "/lights/lights" ? "/lights" : "/scenic-zha-lights") === false, `ignores ${path}`);
  }
  check(T.isOverviewLightsPath("/light", "") === false, "ignores empty target");
  check(T.isOverviewLightsPath("/light", null) === false, "ignores null target");
});

test("createOverviewLightsRedirect replaces matching routes and cleans up on disable", () => {
  const listeners = {};
  const dispatched = [];
  const replaced = [];
  const loc = { pathname: "/home/lights", search: "?historyBack=1" };
  const win = {
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); },
    removeEventListener(type, fn) { listeners[type] = (listeners[type] || []).filter((f) => f !== fn); },
    dispatchEvent(ev) {
      dispatched.push(ev);
      (listeners[ev.type] || []).forEach((fn) => fn(ev));
    },
  };
  const hist = {
    replaceState(_state, _title, url) {
      replaced.push(url);
      const [pathname, search = ""] = url.split("?");
      loc.pathname = pathname;
      loc.search = search ? `?${search}` : "";
    },
  };
  const redirect = T.createOverviewLightsRedirect({
    win, loc, hist, makeEvent: (type, detail) => ({ type, detail }),
  });

  check(redirect.enable("//evil.example") === false, "rejects protocol-relative target");
  check(redirect.enable("/\\evil.example") === false, "rejects backslash target");
  check(redirect.enable("/scenic-zha-lights") === true, "redirects immediately on enable");
  equal(replaced, ["/scenic-zha-lights?historyBack=1"], "preserves query string");
  equal(dispatched, [{ type: "location-changed", detail: { replace: true } }], "dispatches once without looping");

  loc.pathname = "/light/0";
  loc.search = "";
  win.dispatchEvent({ type: "location-changed", detail: {} });
  equal(replaced, ["/scenic-zha-lights?historyBack=1", "/scenic-zha-lights"], "redirects on location-changed");

  loc.pathname = "/lovelace/lights";
  listeners.popstate.forEach((fn) => fn());
  equal(replaced.length, 3, "redirects on popstate");

  loc.pathname = "/home/lights";
  redirect.enable(null);
  equal(redirect.status(), { active: false, target: null }, "null target disables redirect");
  win.dispatchEvent({ type: "location-changed", detail: {} });
  equal(replaced.length, 3, "does not redirect after disable");
});

// ---- UI helpers --------------------------------------------------------------

test("attachScrollButtons hides when content fits and scrolls/disables at edges", () => {
  const prevCreate = document.createElement;
  const prevCancel = globalThis.cancelAnimationFrame;
  const cancelled = [];
  globalThis.cancelAnimationFrame = (id) => cancelled.push(id);
  document.createElement = (tag) => {
    const handlers = {};
    return Object.assign(fakeElement(tag), {
      addEventListener(type, fn) { (handlers[type] ||= []).push(fn); },
      click() { (handlers.click || []).forEach((fn) => fn()); },
    });
  };
  try {
    const slot = fakeElement("span");
    const el = {
      scrollWidth: 300, clientWidth: 300, scrollLeft: 0, _glide: 42,
      addEventListener() {}, scrollTo({ left }) { this.scrollLeft = left; },
    };
    const { nav, prev, next, sync } = T.attachScrollButtons(el, slot, "Scenes");
    check(nav.hidden === true && prev.disabled === true && next.disabled === true, "hidden and disabled when content fits");
    el.scrollWidth = 900;
    sync();
    check(nav.hidden === false && prev.disabled === true && next.disabled === false, "shown when overflowing");
    next.click();
    equal([cancelled, el.scrollLeft], [[42], 240], "cancels glide and scrolls forward");
    check(prev.disabled === false && next.disabled === false, "both enabled mid-strip");
    next.click(); next.click();
    equal(el.scrollLeft, 600, "clamps at right edge");
    check(next.disabled === true && prev.disabled === false, "right disabled at end");
    prev.click(); prev.click(); prev.click();
    equal(el.scrollLeft, 0, "clamps at left edge");
    check(prev.disabled === true && next.disabled === false, "left disabled at start");
    el.scrollWidth = 300;
    sync();
    check(nav.hidden === true, "hides again when no longer overflowing");
  } finally {
    document.createElement = prevCreate;
    globalThis.cancelAnimationFrame = prevCancel;
  }
});

test("sortable handles touch hold delay, swipe cancel, buttons, duplicate pointerdown, and drop gating", () => {
  const prevSetTimeout = globalThis.setTimeout;
  const prevClearTimeout = globalThis.clearTimeout;
  const prevRAF = globalThis.requestAnimationFrame;
  const prevCAF = globalThis.cancelAnimationFrame;
  let nextTimer = 1;
  const timers = new Map();
  globalThis.setTimeout = (fn, ms) => { const id = nextTimer++; timers.set(id, { fn, ms }); return id; };
  globalThis.clearTimeout = (id) => timers.delete(id);
  globalThis.requestAnimationFrame = () => 1;
  globalThis.cancelAnimationFrame = () => {};

  try {
    const listHandlers = {};
    const order = [];
    const movedCalls = [];
    const makeItem = (id) => {
      const classes = new Set();
      const item = {
        dataset: { id },
        style: {},
        classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c) },
        getBoundingClientRect: () => {
          const i = order.indexOf(item);
          return { left: i * 100, right: i * 100 + 90, top: 0, bottom: 88 };
        },
        before(node) {
          const from = order.indexOf(node);
          if (from >= 0) order.splice(from, 1);
          order.splice(order.indexOf(item), 0, node);
        },
        after(node) {
          const from = order.indexOf(node);
          if (from >= 0) order.splice(from, 1);
          order.splice(order.indexOf(item) + 1, 0, node);
        },
        contains: (t) => t === item || t?._parent === item,
        closest: () => null,
      };
      return item;
    };
    const a = makeItem("a");
    const b = makeItem("b");
    order.push(a, b);
    const list = {
      scrollLeft: 0,
      addEventListener(type, fn) { (listHandlers[type] ||= []).push(fn); },
      removeEventListener(type, fn) { listHandlers[type] = (listHandlers[type] || []).filter((f) => f !== fn); },
      setPointerCapture() {},
      getBoundingClientRect: () => ({ left: 0, right: 300, top: 0, bottom: 100 }),
    };
    const fire = (type, ev) => (listHandlers[type] || []).forEach((fn) => fn(ev));
    const sorter = T.sortable(list, () => [...order], () => true, (ids) => movedCalls.push(ids));
    sorter.sync();

    fire("pointerdown", { button: 0, pointerId: 1, pointerType: "touch", clientX: 20, clientY: 20, target: a });
    check(timers.size === 1 && [...timers.values()][0].ms === 250 && !sorter.isDragging(), "touch schedules 250 ms hold");
    fire("pointermove", { pointerId: 1, clientX: 40, clientY: 20 });
    check(timers.size === 0 && !sorter.isDragging(), "swipe cancels hold timer");
    fire("pointerup", { pointerId: 1 });
    equal(movedCalls, [], "cancelled swipe does not fire moved");

    fire("pointerdown", { button: 0, pointerId: 2, pointerType: "touch", clientX: 20, clientY: 20, target: a });
    [...timers.values()][0].fn();
    check(sorter.isDragging() && a.classList.contains("dragging"), "hold timer picks up item");
    // B18: second pointerdown while dragging is ignored.
    fire("pointerdown", { button: 0, pointerId: 9, pointerType: "mouse", clientX: 120, clientY: 20, target: b });
    fire("pointermove", { pointerId: 9, clientX: 20, clientY: 20 });
    fire("pointermove", { pointerId: 2, clientX: 140, clientY: 20 });
    equal(order.map((el) => el.dataset.id), ["b", "a"], "original pointer drags across sibling; second pointer ignored");
    fire("pointerup", { pointerId: 2 });
    check(!sorter.isDragging() && !a.classList.contains("dragging"), "drop clears dragging");
    equal(movedCalls, [["b", "a"]], "drop fires moved when order changed");

    fire("pointerdown", { button: 0, pointerId: 3, pointerType: "touch", clientX: 20, clientY: 20, target: b });
    [...timers.values()][0].fn();
    fire("pointerup", { pointerId: 3 });
    equal(movedCalls, [["b", "a"]], "unchanged drop does not fire moved");

    const btn = { _parent: b, closest: (sel) => (sel === "button" ? btn : null) };
    fire("pointerdown", { button: 0, pointerId: 4, pointerType: "touch", clientX: 20, clientY: 20, target: btn });
    check(timers.size === 0 && !sorter.isDragging(), "button press does not schedule drag");
  } finally {
    globalThis.setTimeout = prevSetTimeout;
    globalThis.clearTimeout = prevClearTimeout;
    globalThis.requestAnimationFrame = prevRAF;
    globalThis.cancelAnimationFrame = prevCAF;
  }
});

test("shouldDismissSheetDrag enforces height-clamped thresholds and flick velocity", () => {
  equal([
    T.shouldDismissSheetDrag(0, 2, 400),
    T.shouldDismissSheetDrag(-10, 2, 400),
  ], [false, false], "non-positive dy");
  equal([
    T.shouldDismissSheetDrag(119, 0.1, 700),
    T.shouldDismissSheetDrag(120, 0.1, 700),
  ], [false, true], "tall sheet clamped at 120");
  equal([
    T.shouldDismissSheetDrag(66, 0.1, 240),
    T.shouldDismissSheetDrag(67, 0.1, 240),
  ], [false, true], "short sheet uses 0.28 height");
  equal([
    T.shouldDismissSheetDrag(47, 0.1, 100),
    T.shouldDismissSheetDrag(48, 0.1, 100),
  ], [false, true], "very short sheet clamped at 48");
  equal([
    T.shouldDismissSheetDrag(24, 0.51, 700),
    T.shouldDismissSheetDrag(24, 0.5, 700),
    T.shouldDismissSheetDrag(23, 1.5, 700),
    T.shouldDismissSheetDrag(80, 0.1, 700),
  ], [true, false, false, false], "flick velocity and slow drag");
  equal([
    T.shouldDismissSheetDrag(111, 0.1, 0),
    T.shouldDismissSheetDrag(112, 0.1, 0),
  ], [false, true], "fallback height 400");
});

test("sortable destroy and freeScroll detach clean up without throwing", () => {
  const prevRaf = globalThis.cancelAnimationFrame;
  globalThis.cancelAnimationFrame = () => {};
  const removed = [];
  const list = {
    isConnected: true,
    addEventListener: () => {},
    removeEventListener: (ev) => removed.push(ev),
    getBoundingClientRect: () => ({ left: 0, right: 100, top: 0, bottom: 100 }),
    scrollLeft: 0,
  };
  const s = T.sortable(list, () => [], () => true, () => {}, { autoScroll: true });
  s.sync();
  s.destroy();
  equal(removed, ["touchmove"], "destroy removes touchmove hold listener");

  const winRemoved = [];
  const prevWin = globalThis.window;
  const winHandlers = {};
  globalThis.window = {
    addEventListener: (k, fn) => { winHandlers[k] = fn; },
    removeEventListener: (k) => { winRemoved.push(k); },
  };
  const elHandlers = {};
  const scroller = {
    isConnected: true,
    scrollLeft: 0,
    addEventListener: (k, fn) => { elHandlers[k] = fn; },
  };
  try {
    T.freeScroll(scroller);
    elHandlers.pointerdown({ pointerType: "mouse", button: 0, clientX: 10, timeStamp: 1 });
    scroller.isConnected = false;
    winHandlers.pointermove({ clientX: 30, timeStamp: 10 });
    check(winRemoved.includes("pointermove") && winRemoved.includes("pointerup"), "detach unbinds window listeners");
  } finally {
    globalThis.window = prevWin;
    globalThis.cancelAnimationFrame = prevRaf;
  }
});

// ---- i18n & localized UI helpers ---------------------------------------------

test("resolveLanguage resolves Dutch variants to nl and falls back to en", () => {
  for (const src of ["nl", "nl-NL", "NL_be", { language: "nl-BE" }, { locale: { language: "nl" } }]) {
    equal(resolveLanguage(src), "nl", `nl: ${JSON.stringify(src)}`);
  }
  for (const src of ["en", "en-GB", "fr", "", null, undefined]) {
    equal(resolveLanguage(src), "en", `en: ${JSON.stringify(src)}`);
  }
});

test("t() supports English fallback, placeholder interpolation, and en/nl key parity", () => {
  equal(t("common_save", "fr"), "Save", "unknown language falls back to en");
  equal(t("common_save", null), "Save", "null falls back to en");
  equal(t("common_save", "nl"), "Opslaan", "nl translation");
  equal(t("state_n_of_total_on", "en", { n: 2, total: 5 }), "2 of 5 on", "en {n}/{total}");
  equal(t("state_n_of_total_on", "nl", { n: 2, total: 5 }), "2 van 5 aan", "nl {n}/{total}");
  equal(t("scene_remove_from_room_confirm", "en", { name: "Relax", room: "Lounge" }), "Remove Relax from Lounge?", "en {room}");
  equal(t("scene_remove_from_room_confirm", "nl", { name: "Relax", room: "Woonkamer" }), "Relax verwijderen uit Woonkamer?", "nl {room}");

  const enKeys = Object.keys(STRINGS.en).sort();
  const nlKeys = Object.keys(STRINGS.nl).sort();
  equal(nlKeys, enKeys, "STRINGS.en and STRINGS.nl key parity");
  for (const key of enKeys) {
    check(typeof STRINGS.en[key] === "string" && STRINGS.en[key].length > 0, `non-empty en.${key}`);
    check(typeof STRINGS.nl[key] === "string" && STRINGS.nl[key].length > 0, `non-empty nl.${key}`);
  }
});

test("localized helpers format roomTileSubtitle, routines, and errorText in en and nl", () => {
  for (const [lang, cases] of [
    ["en", [
      [{ unavailable: true, unresponsive: true }, {}, "Not responding"],
      [{ unavailable: true }, {}, "Unavailable"],
      [{ shownOn: false, useGroupCounts: true }, { house: true }, "All lights off"],
      [{ shownOn: false, useGroupCounts: true }, {}, "Off"],
      [{ shownOn: true, useGroupCounts: true, onCount: 2, availCount: 4, pct: 65, offlineCount: 1 }, { house: true }, "2 of 4 on \u00b7 65% \u00b7 1 offline"],
      [{ shownOn: true, scene: null, pct: 0 }, {}, "On"],
    ]],
    ["nl", [
      [{ unavailable: true, unresponsive: true }, {}, "Reageert niet"],
      [{ unavailable: true }, {}, "Niet beschikbaar"],
      [{ shownOn: false, useGroupCounts: true }, { house: true }, "Alle lampen uit"],
      [{ shownOn: false, useGroupCounts: true }, {}, "Uit"],
      [{ shownOn: true, useGroupCounts: true, onCount: 2, availCount: 4, pct: 65, offlineCount: 1 }, { house: true }, "2 van 4 aan \u00b7 65% \u00b7 1 offline"],
      [{ shownOn: true, scene: null, pct: 0 }, {}, "Aan"],
    ]],
  ]) {
    for (const [state, opts, want] of cases) {
      equal(T.roomTileSubtitle(state, { ...opts, lang }), want, `roomTileSubtitle(${lang}): ${want}`);
    }
  }

  for (const [lang, ev, off, want] of [
    ["en", "sunset", 0, "Sunset"],
    ["nl", "sunset", 0, "Zonsondergang"],
    ["en", "sunrise", 900, "Sunrise +15m"],
    ["nl", "sunrise", 900, "Zonsopgang +15m"],
    ["en", "sunset", -5400, "Sunset \u22121h 30m"],
    ["nl", "sunset", -5400, "Zonsondergang \u22121u 30m"],
  ]) {
    equal(T.formatSolarOffset(ev, off, lang), want, `formatSolarOffset(${lang}): ${want}`);
  }

  for (const [lang, days, want] of [
    ["en", [], "No days"],
    ["nl", [], "Geen dagen"],
    ["en", ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "Every day"],
    ["nl", ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "Elke dag"],
    ["en", ["mon", "tue", "wed", "thu", "fri"], "Weekdays"],
    ["nl", ["mon", "tue", "wed", "thu", "fri"], "Werkdagen"],
    ["en", ["sat", "sun"], "Weekends"],
    ["nl", ["sat", "sun"], "Weekenden"],
    ["en", ["sun", "mon", "tue", "wed", "thu"], "Sun\u2013Thu"],
    ["nl", ["sun", "mon", "tue", "wed", "thu"], "Zo\u2013Do"],
  ]) {
    equal(T.formatWeekdays(days, lang), want, `formatWeekdays(${lang}): ${want}`);
  }

  const justNowIso = new Date(Date.now() - 10_000).toISOString();
  const fiveMinIso = new Date(Date.now() - 5 * 60_000).toISOString();
  const mar15Iso = new Date(2025, 2, 15, 12, 0, 0).toISOString();
  for (const [lang, raw, want] of [
    ["en", null, "Never"],
    ["nl", null, "Nooit"],
    ["en", justNowIso, "Just now"],
    ["nl", justNowIso, "Zojuist"],
    ["en", fiveMinIso, "5m ago"],
    ["nl", fiveMinIso, "5m geleden"],
    ["en", mar15Iso, "Mar 15"],
    ["nl", mar15Iso, "mrt 15"],
  ]) {
    equal(T.formatLastTriggered(raw, lang), want, `formatLastTriggered(${lang}): ${want}`);
  }

  const hassFor = (lang) => ({ locale: { language: lang, time_format: "24" }, states: {} });
  for (const [lang, summary, want] of [
    ["en", { kind: "wake_up", time: { value: "07:00" }, weekdays: ["mon", "tue", "wed", "thu", "fri"] }, "07:00 \u00b7 Weekdays"],
    ["nl", { kind: "wake_up", time: { value: "07:00" }, weekdays: ["mon", "tue", "wed", "thu", "fri"] }, "07:00 \u00b7 Werkdagen"],
    ["en", { kind: "evening_lights", offset_sec: { value: -3600 } }, "Sunset \u22121h \u00b7 Every day"],
    ["nl", { kind: "evening_lights", offset_sec: { value: -3600 } }, "Zonsondergang \u22121u \u00b7 Elke dag"],
    ["en", { kind: "coming_home", offset_sec: { value: 0 } }, "After sunset"],
    ["nl", { kind: "coming_home", offset_sec: { value: 0 } }, "Na zonsondergang"],
    ["en", { kind: "leaving_home", target_label: "Whole House" }, "Turn off Whole House"],
    ["nl", { kind: "leaving_home", target_label: "Whole House" }, "Whole House uitschakelen"],
    ["en", { kind: "leaving_home" }, "Turn off lights"],
    ["nl", { kind: "leaving_home" }, "Lampen uitschakelen"],
    ["en", { kind: "nightlight", auto_off: { value: true }, auto_off_minutes: { value: 30 } }, "Nightlight \u00b7 30 min"],
    ["nl", { kind: "nightlight", auto_off: { value: true }, auto_off_minutes: { value: 30 } }, "Nachtlamp \u00b7 30 min"],
    ["en", { kind: "schedule", triggers: [{ kind: "sun", event: "sunrise", offset_sec: 0 }], workday: "off" }, "Sunrise \u00b7 Days off"],
    ["nl", { kind: "schedule", triggers: [{ kind: "sun", event: "sunrise", offset_sec: 0 }], workday: "off" }, "Zonsopgang \u00b7 Vrije dagen"],
  ]) {
    equal(T.formatRoutineSummary({ summary }, { hass: hassFor(lang), lang }), want, `formatRoutineSummary(${lang}): ${want}`);
  }

  for (const [lang, err, want] of [
    ["en", { code: "name_taken" }, "A scene with that name already exists"],
    ["nl", { code: "name_taken" }, "Er bestaat al een sc\u00e8ne met die naam"],
    ["en", { code: "too_many" }, "Scene limit reached. Delete one first."],
    ["nl", { code: "too_many" }, "Sc\u00e8nelimiet bereikt. Verwijder er eerst een."],
    ["en", { code: "unauthorized" }, "You can't edit these scenes"],
    ["nl", { code: "unauthorized" }, "Je kunt deze sc\u00e8nes niet bewerken"],
    ["en", { code: "not_loaded" }, "Scenic-ZHA isn't loaded right now"],
    ["nl", { code: "not_loaded" }, "Scenic-ZHA is momenteel niet geladen"],
    ["nl", { code: "name_taken", message: "Custom error" }, "Custom error"],
    ["nl", { code: "unknown_code" }, "unknown_code"],
  ]) {
    equal(T.errorText(err, lang), want, `errorText(${lang}): ${want}`);
  }
});

test("syncEditPenButton uses doneLabel for textContent, title, and aria-label when editing", () => {
  const attrs = {};
  const classes = new Set();
  const btn = {
    textContent: "",
    title: "",
    children: [],
    classList: { toggle: (cls, force) => (force ? classes.add(cls) : classes.delete(cls)) },
    setAttribute: (k, v) => { attrs[k] = v; },
    replaceChildren: (...kids) => { btn.children = kids; },
  };
  T.syncEditPenButton(btn, true, { editLabel: "Manage room", doneLabel: "Done managing room" });
  equal(
    [btn.textContent, btn.title, attrs["aria-label"], classes.has("done")],
    ["Done managing room", "Done managing room", "Done managing room", true],
    "uses custom doneLabel instead of hardcoded Done",
  );

  T.syncEditPenButton(btn, true, { lang: "nl" });
  equal([btn.textContent, btn.title, attrs["aria-label"]], ["Klaar", "Klaar", "Klaar"], "defaults to localized Done");

  T.syncEditPenButton(btn, false, { editLabel: "Kamer beheren", doneLabel: "Kamer beheren gereed" });
  equal([btn.title, attrs["aria-label"], classes.has("done"), btn.children.length], ["Kamer beheren", "Kamer beheren", false, 1], "restores edit icon and editLabel");
});

// ---- Run ---------------------------------------------------------------------

let failed = 0;
for (const [name, fn] of tests) {
  try {
    await fn();
    console.log(`ok   ${name}`);
  } catch (err) {
    failed++;
    console.log(`FAIL ${name}: ${err?.message ?? err}`);
  }
}
console.log(`${tests.length - failed} passed, ${failed} failed`);
if (failed) process.exitCode = 1;