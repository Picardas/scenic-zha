// ---- Colours -------------------------------------------------------------

// How a light's colour shows on its icon, its slider, and its scene's tile:
// the RGB colour the bulb reports, with pale colours boosted to at least 40%
// saturation so they read clearly, and near-whites tinted by temperature
// (icy blue for cool whites, creamy for warmer ones).
// Lights with no colour show as amber, Home Assistant's colour for on.
const AMBER = [255, 193, 7];

function cleanRgb(c) {
  if (!Array.isArray(c) || c.length < 3) return null;
  const out = [0, 1, 2].map((i) => Number(c[i]));
  return out.every(Number.isFinite) ? out.map((n) => Math.max(0, Math.min(255, Math.round(n)))) : null;
}

function rgbToHsv(rgb) {
  const [r, g, b] = rgb;
  const v = Math.max(r, g, b);
  const c = v - Math.min(r, g, b);
  const sector = c && (v === r ? (g - b) / c : v === g ? 2 + (b - r) / c : 4 + (r - g) / c);
  return [60 * (sector < 0 ? sector + 6 : sector), v && c / v, v];
}

function hsvToRgb(h, s, v) {
  const hue = ((h % 360) + 360) % 360;
  const channel = (n) => {
    const k = (n + hue / 60) % 6;
    return Math.round(v - v * s * Math.max(Math.min(k, 4 - k, 1), 0));
  };
  return [channel(5), channel(3), channel(1)];
}

/**
 * Returns a display-safe RGB triple for UI badges, sliders, and tiles.
 * Tints near-whites by temperature, boosts pale hues, and deepens rich colours.
 */
function shownColour(rgb) {
  if (!Array.isArray(rgb)) return AMBER;
  const [h, rawS, rawV] = rgbToHsv(rgb);
  // Whites: tint by temperature. Cool whites go icy blue, warmer ones creamy.
  if (rawS < 0.1) {
    const t = Math.max(0, Math.min(1, ((rgb[0] - rgb[2]) / 255) / 0.12));
    return t < 0.35 ? hsvToRgb(205, 0.2 + 0.2 * (0.35 - t) / 0.35, 242) : hsvToRgb(46, 0.18 + 0.3 * t, 245);
  }
  let s = rawS;
  let v = rawV;
  // Pale colours: stronger tint, soft peach rather than grey.
  if (s < 0.4) s = 0.4 + (s - 0.1) * 0.35;
  else {
    // Richer colours get slightly more saturation and a touch less brightness.
    s = Math.min(1, Math.pow(s, 1.35) + 0.04);
    v = Math.round(v * (0.95 + 0.05 * (1 - s)));
  }
  return hsvToRgb((h + 360) % 360, s, v);
}

function shiftHue(rgb, deg) {
  const base = shownColour(rgb);
  const [h, s, v] = rgbToHsv(base);
  return hsvToRgb(h + deg, s > 0.08 ? Math.max(s, 0.25) : s, v);
}

// Shift hue without running shownColour so white/mired effect chips stay crisp instead of grey.
function rawShiftHue(rgb, deg) {
  const [h, s, v] = rgbToHsv(rgb);
  return hsvToRgb(h + deg, s, v);
}

function coloursDiffer(a, b) {
  const [ha, sa] = rgbToHsv(a);
  const [hb, sb] = rgbToHsv(b);
  const dh = Math.min(Math.abs(ha - hb), 360 - Math.abs(ha - hb));
  return (sa >= 0.15 && sb >= 0.15 && dh >= 24) || Math.abs(sa - sb) >= 0.35;
}

function paletteColoursDiffer(a, b) {
  return Math.max(Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1]), Math.abs(a[2] - b[2])) > 18;
}

function distinctShownColours(rgbs, max = 4, differ = coloursDiffer) {
  const out = [];
  for (const raw of rgbs || []) {
    const rgb = cleanRgb(raw);
    if (!rgb) continue;
    const shown = shownColour(rgb);
    if (out.every((prev) => differ(shown, prev))) {
      out.push(shown);
      if (out.length >= max) break;
    }
  }
  return out;
}

function effectBarGradient(key, preset, chipRgb, rawWhite = false, isCustom = false) {
  if (key === "prism" && !isCustom) {
    return Number(preset) === 2
      ? [[255, 148, 204], [255, 210, 134], [132, 232, 204], [142, 148, 255]]
      : [[116, 86, 255], [255, 78, 176], [255, 192, 74], [52, 220, 214]];
  }
  const shift = rawWhite ? rawShiftHue : shiftHue;
  if (key === "opal") {
    return [shift(chipRgb, -36), chipRgb, shift(chipRgb, 48)];
  }
  return [shift(chipRgb, -18), chipRgb, shift(chipRgb, 24)];
}

function rawEffectChip(scene) {
  const rgbs = Array.isArray(scene?.rgb_colors)
    ? scene.rgb_colors.map(cleanRgb).filter(Boolean)
    : [];
  if (rgbs.length) return rgbs[0];
  const ct = colorTempFromScene(scene);
  if (ct) return kelvinToRgb(ct.kelvin);
  return AMBER;
}

function isWhiteEffectChip(chip, scene) {
  if (scene?.color_temperature) return true;
  const [, s] = rgbToHsv(chip);
  return s < 0.15;
}

const PRISM_DEFAULT_XY = [0.2116, 0.0759];
function isPrismCustomized(scene) {
  if (scene?.customized) return true;
  if (Number(scene?.preset || 1) === 1) {
    if (scene?.color_temperature) return true;
    const xy = scene?.xy_colors?.[0];
    if (Array.isArray(xy) && xy.length === 2) {
      return Math.abs(xy[0] - PRISM_DEFAULT_XY[0]) > 0.002 || Math.abs(xy[1] - PRISM_DEFAULT_XY[1]) > 0.002;
    }
  }
  return false;
}

function effectStops(scene) {
  const raw = rawEffectChip(scene);
  const white = isWhiteEffectChip(raw, scene);
  const chip = white ? raw : shownColour(raw);
  const base = scene?.base || scene?.key || "";
  const preset = Number(scene?.preset) || 1;
  const isCustom = scene?.source === "custom" || (base === "prism" && isPrismCustomized(scene));
  return { chip, white, stops: effectBarGradient(base, preset, chip, white, isCustom) };
}

function liveLightStates(entityState, onMembers) {
  if (onMembers.length) return onMembers;
  return entityState?.state === "on" ? [entityState] : [];
}

/**
 * Computes the primary RGB badge colour and optional slider gradient stops
 * for a room or lamp header bar from its active scene or live member states.
 */
function barColourState(scene, entityState, onMembers) {
  if (scene?.kind === "effect") {
    const { chip, stops } = effectStops(scene);
    return { rgb: chip, gradient: stops };
  }
  if (scene?.kind === "smart" || scene?.kind === "palette") {
    const slotKey = scene.kind === "smart" ? scene.slot_key : null;
    const isCapturedSlot = typeof slotKey === "string" && slotKey.startsWith("captured:");
    const raw = scene.rgb_colors;
    const validRaw = Array.isArray(raw) ? raw.map(cleanRgb).filter(Boolean) : [];
    const stops = distinctShownColours(validRaw, 4, isCapturedSlot ? coloursDiffer : paletteColoursDiffer);
    if (stops.length >= 2) return { rgb: stops[0], gradient: stops };
    if (!isCapturedSlot && validRaw.length >= 2 && stops.length) return { rgb: stops[0], gradient: [] };
  } else if (scene?.kind === "saved") {
    const stops = distinctShownColours(scene.rgb_colors);
    if (stops.length >= 2) return { rgb: stops[0], gradient: stops };
  }
  const live = liveLightStates(entityState, onMembers);
  const rgb = lightsColour(live);
  const gradient = live.length >= 2
    ? distinctShownColours(live.map(stateRgb))
    : [];
  return { rgb, gradient };
}

const average = (rgbs) => [0, 1, 2].map((i) => rgbs.reduce((sum, c) => sum + c[i], 0) / rgbs.length);

const hex = (rgb) => `#${rgb.map((c) => Math.max(0, Math.min(255, Math.round(c))).toString(16).padStart(2, "0")).join("")}`;
const rgbOf = (value) => [1, 3, 5].map((i) => parseInt(value.slice(i, i + 2), 16));

// The colour of these lights (their average), as shown.
function lightsColour(states) {
  const rgbs = states.map(stateRgb).filter(Array.isArray);
  return shownColour(rgbs.length ? average(rgbs) : null);
}

const rgbLuminance = (rgb) =>
  rgb.reduce((sum, c, i) => sum + [0.2126, 0.7152, 0.0722][i] * (c / 255) ** 2.2, 0);

const inkFor = (rgb) => (rgbLuminance(rgb) < 0.18 ? "#fff" : "rgba(0, 0, 0, 0.87)");

function gradientStops(colours, alpha, upTo = 100) {
  const last = colours.length - 1;
  return colours
    .map((c, i) => `rgba(${c}, ${alpha(i / last).toFixed(2)}) ${Math.round((i / last) * upTo)}%`)
    .join(", ");
}

// How a scene tile looks, from its scene's colours (as shown): a tint that
// runs through them, a wash, its richest colour, a swatch, and the ink that
// reads on the swatch (white on dark ones).
// Scene contrast: two small steps on top of shownColour, for scene cards only.
// 1. Spread a scene's colours apart around their own average (in OKLab), so a
//    "mostly orange with a touch of red" scene shows its red.
// 2. Set lightness from the scene's own brightness: dimmer scenes a little darker.
const SPREAD = 1.5;
const toLin = (c) => { c /= 255; return c > 0.04045 ? ((c + 0.055) / 1.055) ** 2.4 : c / 12.92; };
const fromLin = (c) => Math.round(255 * Math.max(0, Math.min(1, c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055)));
function rgbToOklab([r, g, b]) {
  r = toLin(r); g = toLin(g); b = toLin(b);
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}
function oklabToRgb([L, a, b]) {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [fromLin(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s), fromLin(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s), fromLin(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s)];
}
function sceneContrast(colours, bri) {
  const labs = colours.map(rgbToOklab);
  const mean = [0, 1, 2].map((i) => labs.reduce((sum, x) => sum + x[i], 0) / labs.length);
  const k = labs.length > 1 ? SPREAD : 1;
  const light = Number.isFinite(bri) ? 0.9 + 0.1 * Math.min(100, Math.max(0, bri)) / 80 : 1;
  return labs.map(([L, a, b]) => oklabToRgb([L * light, mean[1] + (a - mean[1]) * k, mean[2] + (b - mean[2]) * k]));
}
const sceneBri = (scene) => {
  const list = Array.isArray(scene?.brightness) ? scene.brightness.filter(Number.isFinite) : [];
  return list.length ? list.reduce((a, b) => a + b, 0) / list.length : null;
};
/**
 * Builds CSS custom properties (`--tint`, `--wash`, `--c0`, `--swatch`, `--ink`)
 * for a scene card or header tint from sanitized RGB colour stops.
 */
function sceneLook(rgbs, { raw = false, bri = null } = {}) {
  const valid = Array.isArray(rgbs) ? rgbs.map(cleanRgb).filter(Boolean) : [];
  const colours = raw
    ? (valid.length ? valid : [AMBER])
    : (rgbs?.length ? rgbs.map((c) => shownColour(cleanRgb(c))) : [AMBER]);
  const shown = raw ? colours : sceneContrast(colours, bri);
  colours.splice(0, colours.length, ...shown);
  if (colours.length === 1) colours.push(colours[0]);
  const lower = colours.slice(Math.floor(colours.length / 2));
  return {
    "--tint": `linear-gradient(115deg, ${gradientStops(colours, (f) => 0.32 - 0.28 * f, 85)})`,
    "--wash": `linear-gradient(180deg, rgba(255, 255, 255, 0.28), rgba(255, 255, 255, 0) 45%, rgba(0, 0, 0, 0.1)), linear-gradient(135deg, ${gradientStops(colours, (f) => 0.94 - 0.08 * f, 100)})`,
    "--c0": `rgb(${colours.reduce((a, c) => (rgbToHsv(c)[1] > rgbToHsv(a)[1] ? c : a))})`,
    "--swatch": `radial-gradient(circle at 35% 30%, rgba(255, 255, 255, 0.55), transparent 60%),
      conic-gradient(from 200deg, ${[...colours, colours[0]].map((c) => `rgb(${c})`).join(", ")})`,
    "--ink": inkFor(average(lower)),
  };
}

// A scene's colours as shown: its 24hr slot's, an effect's stops, or its own.
function sceneColours(scene) {
  if (scene.kind === "effect") return effectStops(scene).stops;
  return scene.rgb_colors;
}

const CT_MIN_KELVIN = 2000;
const CT_MAX_KELVIN = 6500;
const CT_HARD_MIN_KELVIN = 1000;
const CT_HARD_MAX_KELVIN = 20000;
const PLANCKIAN_MAX_KELVIN = 25000;
const PLANCKIAN_KANG_MIN_KELVIN = 1667;
const LOW_PLANCKIAN_XY = [
  [1000, 0.6528, 0.3445],
  [1100, 0.6383, 0.3567],
  [1200, 0.6250, 0.3675],
  [1300, 0.6119, 0.3772],
  [1400, 0.5987, 0.3858],
  [1500, 0.5857, 0.3931],
  [1600, 0.5732, 0.3993],
  [1667, 0.564638, 0.402887],
];

function planckianXy(kelvin) {
  const num = Number(kelvin);
  const k = Math.min(PLANCKIAN_MAX_KELVIN, Math.max(CT_HARD_MIN_KELVIN, Number.isFinite(num) && num > 0 ? num : 2700));
  if (k < PLANCKIAN_KANG_MIN_KELVIN) {
    for (let i = 0; i < LOW_PLANCKIAN_XY.length - 1; i++) {
      const [k0, x0, y0] = LOW_PLANCKIAN_XY[i];
      const [k1, x1, y1] = LOW_PLANCKIAN_XY[i + 1];
      if (k >= k0 && k <= k1) {
        const frac = (k - k0) / (k1 - k0);
        return [x0 + (x1 - x0) * frac, y0 + (y1 - y0) * frac];
      }
    }
    return [LOW_PLANCKIAN_XY[0][1], LOW_PLANCKIAN_XY[0][2]];
  }
  const t = 1000 / k;
  const x = k <= 4000
    ? -0.2661239 * (t ** 3) - 0.2343589 * (t ** 2) + 0.8776956 * t + 0.179910
    : -3.0258469 * (t ** 3) + 2.1070379 * (t ** 2) + 0.2226347 * t + 0.240390;
  let y;
  if (k <= 2222) {
    y = -1.1063814 * (x ** 3) - 1.34811020 * (x ** 2) + 2.18555832 * x - 0.20219683;
  } else if (k <= 4000) {
    y = -0.9549476 * (x ** 3) - 1.37418593 * (x ** 2) + 2.09137015 * x - 0.16748867;
  } else {
    y = 3.0817580 * (x ** 3) - 5.87338670 * (x ** 2) + 3.75112997 * x - 0.37001483;
  }
  return [x, y];
}

function xyToRgb(xy) {
  if (!Array.isArray(xy) || xy.length < 2) return null;
  const x = Number(xy[0]);
  const y = Number(xy[1]);
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
  const vy = Math.max(y, 1e-11);
  const X = x / vy;
  const Y = 1.0;
  const Z = (1.0 - x - y) / vy;
  const r = Math.max(0, 3.2404542 * X - 1.5371385 * Y - 0.4985314 * Z);
  const g = Math.max(0, -0.9692660 * X + 1.8760108 * Y + 0.0415560 * Z);
  const b = Math.max(0, 0.0556434 * X - 0.2040259 * Y + 1.0572252 * Z);
  const peak = Math.max(r, g, b);
  if (peak <= 0) return [0, 0, 0];
  return [fromLin(r / peak), fromLin(g / peak), fromLin(b / peak)];
}

function kelvinToRgb(kelvin) {
  return xyToRgb(planckianXy(kelvin));
}

function stateRgb(state) {
  const attrs = state?.attributes;
  if (!attrs) return null;
  const k = Number(attrs.color_temp_kelvin);
  const validK = Number.isFinite(k) && k > 0;
  if (attrs.color_mode === "color_temp" && validK) return kelvinToRgb(k);
  if (attrs.color_mode === "xy") {
    const rgb = xyToRgb(attrs.xy_color);
    if (rgb) return rgb;
  }
  return cleanRgb(attrs.rgb_color) || (validK ? kelvinToRgb(k) : null) || xyToRgb(attrs.xy_color);
}

function colorTempFromScene(scene) {
  const raw = scene?.color_temperature;
  if (!raw || typeof raw !== "object") return null;
  const kelvin = Number(raw.kelvin);
  if (!Number.isFinite(kelvin) || kelvin <= 0) return null;
  const fallbackBri = Array.isArray(scene?.brightness) && Number.isFinite(Number(scene.brightness[0]))
    ? Number(scene.brightness[0])
    : 70;
  const bri = Number.isFinite(Number(raw.brightness)) ? Number(raw.brightness) : fallbackBri;
  return {
    kelvin: Math.min(CT_HARD_MAX_KELVIN, Math.max(CT_HARD_MIN_KELVIN, Math.round(kelvin))),
    brightness: Math.min(100, Math.max(1, Math.round(bri))),
  };
}

const cloneColorTemp = (ct) => (ct ? { kelvin: ct.kelvin, brightness: ct.brightness } : null);

export { AMBER, CT_HARD_MAX_KELVIN, CT_HARD_MIN_KELVIN, CT_MAX_KELVIN, CT_MIN_KELVIN, barColourState, cleanRgb, cloneColorTemp, colorTempFromScene, effectStops, hex, hsvToRgb, inkFor, kelvinToRgb, planckianXy, rawEffectChip, rgbOf, rgbToHsv, sceneBri, sceneColours, sceneLook, shiftHue, shownColour, stateRgb, xyToRgb };
