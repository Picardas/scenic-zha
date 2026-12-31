// Scenic-ZHA's Lights dashboard, loaded on every page while Scenic-ZHA is set
// up (which is also how the dashboard gets added: see the end).
//
// A dashboard strategy (`strategy: {type: custom:scenic-zha}`) that shows one
// panel view holding the app, which loads the zones (`scenic_zha/config`) every
// time, so new zones, rooms, and scenes appear without editing anything.
// Also defines its cards:
//   custom:scenic-zha-app         the dashboard: the overview of rooms beside the open room
//                                 (one pane at a time on a phone), with an admin Edit
//   custom:scenic-zha-room-tile   a room's tile in the overview
//   custom:scenic-zha-room        one room's page: header, scenes, lights, accessories, and
//                                 room automations
//   custom:scenic-zha-light-bar   a zone or lamp bar (slide to dim): the header
//                                 of a room
//   custom:scenic-zha-light-tile  a light or plug tile in a room's rows
//   custom:scenic-zha-scene-tile  a scene tile (smart, standard, saved, effect,
//                                 or palette) that lights up while active
//   custom:scenic-zha-routine     one labelled automation or script: its helpers
//                                 (timers, numbers, selects) and last run
//   custom:scenic-zha-light-card  one room for any dashboard, in the card picker
//
// Each zone's scene order, live smart-scene slots, and the room
// order are shared across dashboards via websocket (`scenic_zha/subscribe`).

(() => {
  "use strict";
  const DOMAIN = "scenic_zha";
  const STRATEGY = "custom:scenic-zha";
  // How long a tap or drag shows optimistically before the lights report it.
  const PENDING_MS = 5000;
  // How long a finger holds still before picking up a draggable item.
  const PICK_UP_MS = 250;
  // Retry timing while Home Assistant is starting (three minutes).
  const SHARED_RETRY_S = 5;
  const SHARED_TRIES = 36;
  const CARD_RETRY_S = 5;
  const CARD_TRIES = 36;

  const mk = (tag, props = {}, ...kids) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...kids);
    return node;
  };
  const haIcon = (icon) => {
    const el = document.createElement("ha-icon");
    el.setAttribute("icon", icon);
    return el;
  };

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
   * Tints near-whites by temperature, boosts pale hues, and spreads oranges smoothly.
   */
  function shownColour(rgb) {
    if (!Array.isArray(rgb)) return AMBER;
    const [h, rawS, rawV] = rgbToHsv(rgb);
    // Whites: tint by temperature. Cool whites go icy blue, warmer ones creamy.
    if (rawS < 0.1) {
      const t = Math.max(0, Math.min(1, ((rgb[0] - rgb[2]) / 255) / 0.12));
      return t < 0.35 ? hsvToRgb(205, 0.2 + 0.2 * (0.35 - t) / 0.35, 242) : hsvToRgb(46, 0.18 + 0.3 * t, 245);
    }
    let hue = h;
    let s = rawS;
    let v = rawV;
    // Pale colours: stronger tint, soft peach rather than grey.
    if (s < 0.4) s = 0.4 + (s - 0.1) * 0.35;
    else {
      // Spread similar oranges apart: deeper, richer ones get more saturation and a touch less light,
      // and hues 0-60 spread around 30 along a tanh curve (twice as steep at 30) that keeps 0 and 60
      // fixed, so red stays red and yellow stays yellow.
      s = Math.min(1, Math.pow(s, 1.35) + 0.04);
      if (h <= 60) hue = 30 + 30 * Math.tanh((2 * (h - 30)) / 30) / Math.tanh(2);
      v = Math.round(v * (0.95 + 0.05 * (1 - s)));
    }
    return hsvToRgb((hue + 360) % 360, s, v);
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
  function barColourState(scene, zoneId, entityState, onMembers) {
    if (scene?.kind === "effect") {
      const { chip, stops } = effectStops(scene);
      return { rgb: chip, gradient: stops };
    }
    if (scene?.kind === "smart" || scene?.kind === "palette") {
      const slot = scene.kind === "smart"
        ? shared.data?.smart_slots?.[String(zoneId || "")]?.[scene.key]
        : null;
      const slotKey = scene.kind === "smart" ? (slot?.slot_key ?? scene.slot_key) : null;
      const isCapturedSlot = typeof slotKey === "string" && slotKey.startsWith("captured:");
      const raw = slot?.rgb_colors?.length ? slot.rgb_colors : scene.rgb_colors;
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
      ? distinctShownColours(live.map((m) => m.attributes?.rgb_color))
      : [];
    return { rgb, gradient };
  }

  const average = (rgbs) => [0, 1, 2].map((i) => rgbs.reduce((sum, c) => sum + c[i], 0) / rgbs.length);

  const hex = (rgb) => `#${rgb.map((c) => Math.max(0, Math.min(255, Math.round(c))).toString(16).padStart(2, "0")).join("")}`;
  const rgbOf = (value) => [1, 3, 5].map((i) => parseInt(value.slice(i, i + 2), 16));

  // The colour of these lights (their average), as shown.
  function lightsColour(states) {
    const rgbs = states.map((s) => s.attributes?.rgb_color).filter(Array.isArray);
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
  function sceneColours(scene, zoneId) {
    const slot = scene.kind === "smart" ? shared.data?.smart_slots?.[zoneId]?.[scene.key] : null;
    if (slot?.rgb_colors?.length) return slot.rgb_colors;
    if (scene.kind === "effect") return effectStops(scene).stops;
    return scene.rgb_colors;
  }

  // Free scrolling: touch and trackpads scroll natively; a mouse drag scrolls
  // too and glides on with friction. The click that ends a drag is swallowed.
  function freeScroll(el, { skip } = {}) {
    let drag = null;
    const unbind = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
    };
    const cleanup = () => {
      drag = null;
      cancelAnimationFrame(el._glide);
      unbind();
    };
    el.addEventListener("pointerdown", (ev) => {
      cancelAnimationFrame(el._glide);
      if (drag || ev.pointerType !== "mouse" || ev.button !== 0 || skip?.(ev)) return;
      drag = { x: ev.clientX, left: el.scrollLeft, moved: false, v: 0, lx: ev.clientX, lt: ev.timeStamp };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", end);
      window.addEventListener("pointercancel", end);
    });
    const move = (ev) => {
      if (!drag || el.isConnected === false) {
        cleanup();
        return;
      }
      const dx = ev.clientX - drag.x;
      if (!drag.moved && Math.abs(dx) > 5) drag.moved = true;
      if (!drag.moved || el._lock) return;
      el.scrollLeft = drag.left - dx;
      const dt = ev.timeStamp - drag.lt;
      if (dt > 0) {
        drag.v = 0.7 * (-(ev.clientX - drag.lx) / dt) + 0.3 * drag.v;
        drag.lx = ev.clientX;
        drag.lt = ev.timeStamp;
      }
    };
    const end = (ev) => {
      if (!drag) return;
      const { moved, v, lt } = drag;
      drag = null;
      unbind();
      if (!moved || el.isConnected === false) return;
      const stop = (e) => e.stopPropagation();
      el.addEventListener("click", stop, { capture: true, once: true });
      setTimeout(() => el.removeEventListener("click", stop, true), 0);
      if (ev.type === "pointerup" && ev.timeStamp - lt < 80) {
        let last = performance.now();
        let speed = v;
        const step = (now) => {
          if (el.isConnected === false) return;
          const dt = Math.min(32, now - last);
          const before = el.scrollLeft;
          last = now;
          el.scrollLeft += speed * dt;
          speed *= 0.994 ** dt;
          if (Math.abs(speed) > 0.02 && el.scrollLeft !== before) el._glide = requestAnimationFrame(step);
        };
        el._glide = requestAnimationFrame(step);
      }
    };
  }

  // ---- Setup & zone helpers ------------------------------------------------

  let setupAsked = null;
  let lastSetup = null;
  let setupSeq = 0;
  let setupPreloaded = false;
  let preloadWanted = false;

  function loadSetup(hass, force = false, { preload = true } = {}) {
    if (hass) roomsHass = hass;
    if (preload) preloadWanted = true;
    if (force || !setupAsked) {
      const seq = ++setupSeq;
      setupPreloaded = false;
      const revBefore = shared.data?.config_revision ?? null;
      const req = hass.callWS({ type: `${DOMAIN}/config` }).then((setup) => {
        if (seq !== setupSeq) return lastSetup || setup;
        const fresh = Boolean(lastSetup);
        lastSetup = setup;
        if (preloadWanted) {
          setupPreloaded = true;
          preloadSceneImages((setup?.zones || []).flatMap((z) => z.scenes || []));
        }
        roomNames = setupNames(hass, setup);
        if (revBefore != null && lastConfigRevision == null) lastConfigRevision = revBefore;
        if (fresh) notifySharedCards(); // the open cards take the new setup
        return setup;
      }).catch((err) => {
        if (setupAsked === req) setupAsked = null;
        throw err;
      });
      setupAsked = req;
    } else if (preloadWanted && lastSetup && !setupPreloaded) {
      setupPreloaded = true;
      preloadSceneImages((lastSetup?.zones || []).flatMap((z) => z.scenes || []));
    }
    return setupAsked;
  }

  // Rooms change while a page is open: Scenic-ZHA finds rooms added or removed (the zone ids
  // it pushes, see subscribeShared), group members change (config_revision), and rooms, lamps,
  // plugs and areas get renamed in Home Assistant. Either way the setup is loaded afresh,
  // once for all cards, and they rebuild from it.
  let roomNames = null; // the names the setup was loaded with
  let roomIdsTried = null;
  let roomsHass = null; // the newest hass a room or the app was given
  let lastConfigRevision = null;
  const setupNames = (hass, setup) => JSON.stringify((setup?.zones ?? []).map((z) => [
    hass?.states?.[z.light_entity_id]?.attributes?.friendly_name ?? null,
    hass?.areas?.[z.area_id]?.name ?? null,
    ...(z.lamps ?? []).map((l) => hass?.states?.[l.entity_id]?.attributes?.friendly_name ?? null),
    ...(z.plugs ?? []).map((p) => hass?.states?.[p.entity_id]?.attributes?.friendly_name ?? null),
  ]));

  function checkRooms(hass = roomsHass) {
    roomsHass = hass;
    if (!hass || !lastSetup) return;
    const ids = shared.data && Object.keys(shared.data.zone_scenes || {}).sort().join();
    // Ids that never match (a zone without a light isn't in the setup) are tried once.
    const newIds = ids && ids !== lastSetup.zones.map((z) => String(z.zone_id)).sort().join() && ids !== roomIdsTried;
    const rev = shared.data?.config_revision ?? null;
    if (rev != null && lastConfigRevision == null) lastConfigRevision = rev;
    const revChanged = rev != null && lastConfigRevision != null && rev !== lastConfigRevision;
    const names = setupNames(hass, lastSetup);
    if (!newIds && !revChanged && names === roomNames) return;
    const prevIds = roomIdsTried;
    const prevRev = lastConfigRevision;
    const prevNames = roomNames;
    if (newIds) roomIdsTried = ids;
    if (revChanged) lastConfigRevision = rev;
    roomNames = names; // asked once per change, restored if the load fails
    loadSetup(hass, true).catch(() => {
      if (newIds && roomIdsTried === ids) roomIdsTried = prevIds;
      if (revChanged && lastConfigRevision === rev) lastConfigRevision = prevRev;
      if (roomNames === names) roomNames = prevNames;
    });
  }

  // Count non-umbrella zones per non-null area_id.
  function areaCounts(zones) {
    const counts = new Map();
    for (const z of zones || []) {
      if (!z.umbrella && z.area_id) {
        counts.set(z.area_id, (counts.get(z.area_id) || 0) + 1);
      }
    }
    return counts;
  }

  // If exactly one non-umbrella zone occupies an area with an area_name, use
  // the area's display name and icon; otherwise use the zone's own name/icon.
  function zoneDisplay(zone, counts) {
    if (!zone.umbrella && zone.area_id && counts.get(zone.area_id) === 1 && zone.area_name) {
      return {
        name: zone.area_name,
        icon: zone.area_icon || zone.icon || "mdi:lightbulb-group",
      };
    }
    return {
      name: zone.name,
      icon: zone.icon || (zone.umbrella ? "mdi:home" : "mdi:lightbulb-group"),
    };
  }

  function mergeZonePlugs(zonePlugs, labelledPlugs) {
    const seen = new Set();
    const out = [];
    for (const plug of [...(zonePlugs ?? []), ...(labelledPlugs ?? [])]) {
      if (!plug?.entity_id || seen.has(plug.entity_id)) continue;
      seen.add(plug.entity_id);
      out.push(plug);
    }
    return out;
  }

  // The light bar config for a room's header: its light, and its lamps when it has several.
  function zoneHead(zone, display, allZones = lastSetup?.zones) {
    const lamps = Array.isArray(zone.lamps) ? zone.lamps : [];
    const lampIds = lamps.map((l) => l.entity_id).filter(Boolean);
    const hasMembers = lampIds.length > 1 || (zone.is_group && lampIds.length === 1 && lampIds[0] !== zone.light_entity_id);
    let plugEntities = [];
    if (!zone.is_group) {
      plugEntities = [...new Set((zone.plugs || []).map((p) => p.entity_id).filter(Boolean))];
    } else if (zone.umbrella && Array.isArray(allZones)) {
      const zoneLampIds = new Set(lampIds);
      const seen = new Set();
      for (const z of allZones) {
        if (z.is_group || !z.plugs?.length) continue;
        const innerMatch = (z.light_entity_id && zoneLampIds.has(z.light_entity_id))
          || (Array.isArray(z.lamps) && z.lamps.some((l) => l.entity_id && zoneLampIds.has(l.entity_id)));
        if (!innerMatch) continue;
        for (const p of z.plugs) {
          if (p?.entity_id && !seen.has(p.entity_id)) {
            seen.add(p.entity_id);
            plugEntities.push(p.entity_id);
          }
        }
      }
    }
    return {
      type: "custom:scenic-zha-light-bar",
      entity: zone.light_entity_id,
      ...(hasMembers ? {
        member_entities: lampIds,
        member_meta: Object.fromEntries(
          lamps
            .filter((l) => l.entity_id)
            .map((l) => [l.entity_id, { signify: Boolean(l.signify), dimmable: l.kind !== "on_off" }]),
        ),
      } : {}),
      ...(plugEntities.length ? { plug_entities: plugEntities } : {}),
      name: display.name,
      icon: display.icon,
      zone_id: String(zone.zone_id),
      select_entity_id: zone.select_entity_id || null,
      scenes: zone.scenes || [],
      has_signify: Boolean(zone.has_signify),
      umbrella: Boolean(zone.umbrella),
    };
  }

  function findZone(setup, config) {
    const zones = setup?.zones || [];
    if (config.zone_id != null && config.zone_id !== "") {
      const want = String(config.zone_id);
      return zones.find((z) => String(z.zone_id) === want) || null;
    }
    if (config.entity) {
      return zones.find((z) => z.light_entity_id === config.entity) || null;
    }
    return null;
  }

  // The rooms (not Whole House) in their usual order: by floor, then name.
  function defaultRoomOrder(zones) {
    const counts = areaCounts(zones);
    return (zones || []).filter((z) => !z.umbrella).sort((a, b) => {
      const fa = a.floor_level ?? Infinity;
      const fb = b.floor_level ?? Infinity;
      if (fa !== fb) return fa - fb;
      return zoneDisplay(a, counts).name.localeCompare(zoneDisplay(b, counts).name);
    });
  }

  // ---- Dashboard strategy --------------------------------------------------

  // The Lights dashboard is one panel view holding the app; the app loads
  // the setup itself and retries while Home Assistant starts.
  class ScenicZhaStrategy extends HTMLElement {
    // generate() always returns the same static panel view and scenic-zha-app
    // handles live updates itself, so registry/entity changes must not reset it.
    static registryDependencies = [];

    static async generate() {
      return {
        views: [{
          title: "Lights", path: "lights", icon: "mdi:lamps", panel: true,
          cards: [{ type: "custom:scenic-zha-app" }],
        }],
      };
    }
  }

  // ---- Shared card bits ----------------------------------------------------

  // The tactile family: every card is a control that sits a hair above the
  // page and goes in when pressed. Light themes get the depth from a soft
  // shadow, dark ones from a faint top edge; the divider colour draws the rim.
  const TACTILE_CSS = `
    :host { --tt-card: var(--ha-card-background, var(--card-background-color, #fff));
            --tt-rim: inset 0 0 0 1px var(--divider-color);
            --tt-raise: 0 1px 1px rgba(0, 0, 0, 0.06), 0 3px 6px -2px rgba(0, 0, 0, 0.1), 0 10px 20px -8px rgba(0, 0, 0, 0.24), inset 0 1px 0 rgba(255, 255, 255, 0.1);
            --tt-sink: inset 0 2px 5px rgba(0, 0, 0, 0.28), inset 0 0 0 1px rgba(0, 0, 0, 0.04);
            --tt-groove: inset 0 1px 2px rgba(0, 0, 0, 0.14); }`;

  // Shared circular icon badge: tactile toggle for lights, rooms, plugs, and Light Picker,
  // or decorative status badge for automation rows and routine sheets.
  const BADGE_BASE_CSS = `
    .badge { position: relative; width: var(--badge, 40px); height: var(--badge, 40px); border-radius: 50%; flex: none;
             display: grid; place-items: center; --mdc-icon-size: var(--badge-ic, 22px);
             border: 0; padding: 0; margin: 0; font: inherit;
             background: color-mix(in srgb, var(--primary-text-color) 7%, var(--tt-card));
             color: var(--secondary-text-color);
             box-shadow: 0 2px 8px rgba(0, 0, 0, 0.14), inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 12%, transparent);
             -webkit-tap-highlight-color: transparent;
             transition: translate 80ms, scale 80ms, box-shadow 140ms, background 180ms, color 180ms; }
    @media (prefers-reduced-motion: reduce) { .badge { transition: none !important; } }`;

  const ICON_BADGE_CSS = `
    ${BADGE_BASE_CSS}
    /* Ensures a >= 44 px tap target even on 40 px icon buttons. */
    button.badge { cursor: pointer; }
    button.badge::after { content: ""; position: absolute; inset: -4px; border-radius: 50%; }
    button.badge:disabled { cursor: default; }
    button.badge:focus { outline: none; }
    button.badge:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
    button.badge:active:not(:disabled) { translate: 0 1px; scale: 0.96; box-shadow: inset 0 2px 5px rgba(0, 0, 0, 0.28); }
    .on .badge.light, .badge.light.on {
      background: radial-gradient(circle at 35% 30%, color-mix(in srgb, rgb(var(--light-rgb)) 42%, #fff), rgb(var(--light-rgb)) 72%);
      color: var(--bulb-ink, #fff);
      box-shadow: 0 4px 14px -2px color-mix(in srgb, rgb(var(--light-rgb)) 65%, transparent), inset 0 0 0 1px rgba(255, 255, 255, 0.32);
    }
    .on .badge.auto-ic, .badge.auto-ic.on {
      background: color-mix(in srgb, var(--primary-color) 18%, var(--tt-card));
      color: var(--primary-color);
      box-shadow: 0 2px 8px -2px color-mix(in srgb, var(--primary-color) 35%, transparent), inset 0 0 0 1px color-mix(in srgb, var(--primary-color) 32%, transparent);
    }`;

  // Shared circular play button for script rows and the routine sheet header.
  const RUN_BTN_CSS = `
    .run-btn { position: relative; flex: none; box-sizing: border-box; width: 34px; height: 34px;
               border-radius: 50%; border: 0; padding: 0; cursor: pointer;
               display: grid; place-items: center; --mdc-icon-size: 18px;
               background: var(--tt-card); color: var(--primary-color);
               background-image: linear-gradient(160deg, rgba(255, 255, 255, 0.35), rgba(255, 255, 255, 0) 55%);
               box-shadow: 0 0 0 1px var(--divider-color), 0 1px 2px rgba(0, 0, 0, 0.1);
               -webkit-tap-highlight-color: transparent;
               transition: background-color 150ms, box-shadow 120ms, translate 80ms; }
    .run-btn::after { content: ""; position: absolute; inset: -5px; border-radius: 50%; }
    .run-btn:not(:disabled):hover { box-shadow: 0 0 0 1px color-mix(in srgb, var(--primary-color) 45%, var(--divider-color)), 0 1px 3px rgba(0, 0, 0, 0.14); }
    .run-btn:not(:disabled):active { translate: 0 1px; box-shadow: 0 0 0 1px var(--divider-color), inset 0 2px 4px rgba(0, 0, 0, 0.24); }
    .run-btn:disabled { cursor: default; opacity: 0.45; }
    .run-btn:focus { outline: none; }
    .run-btn:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
    .on .run-btn, .run-btn.on { background-color: color-mix(in srgb, var(--primary-color) 20%, var(--tt-card));
                                box-shadow: 0 0 0 1px color-mix(in srgb, var(--primary-color) 45%, transparent); }
    @media (prefers-reduced-motion: reduce) { .run-btn { transition: none !important; } }`;

  // Native HA switch (with checkbox fallback) for automation rows and routine sheets.
  const HA_SW_CSS = `
    ha-switch.ha-sw { flex: none; cursor: pointer; }
    ha-switch.ha-sw[disabled] { cursor: default; }
    input.ha-sw { flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
    input.ha-sw:disabled { cursor: default; }`;

  function makeHaSwitch(className = "ha-sw") {
    return customElements.get("ha-switch")
      ? mk("ha-switch", { className })
      : mk("input", { type: "checkbox", className });
  }

  const FOCUS_CSS = `
    [tabindex]:focus { outline: none; }
    [tabindex]:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }`;

  // Inline section-header pencil for admin Manage / Edit order, morphing to a tinted Done pill.
  const HEAD_PEN_CSS = `
    .head .pen { position: relative; flex: none; border: 0; background: none; padding: 0; width: 28px; height: 28px;
                 border-radius: 50%; cursor: pointer; display: grid; place-items: center;
                 color: var(--primary-color); --mdc-icon-size: 18px;
                 -webkit-tap-highlight-color: transparent; transition: background-color 150ms; }
    .head .pen::before { content: ""; position: absolute; inset: -8px; border-radius: 50%; }
    .head .pen:hover { background: color-mix(in srgb, var(--primary-color) 10%, transparent); }
    .head .pen:active { background: color-mix(in srgb, var(--primary-color) 18%, transparent); }
    .head .pen:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
    .head .pen.done { width: auto; min-width: 56px; padding: 0 12px; border-radius: 14px;
                      font: inherit; font-size: 13px; font-weight: 600;
                      background: color-mix(in srgb, var(--primary-color) 14%, transparent); }
    .head .pen.done::before { inset: -8px -4px; border-radius: 18px; }
    .head .pen.done:hover { background: color-mix(in srgb, var(--primary-color) 22%, transparent); }
    .head .pen.done:active { background: color-mix(in srgb, var(--primary-color) 28%, transparent); }`;

  function syncEditPenButton(btn, editing, { editLabel = "Edit", doneLabel = "Done" } = {}) {
    const on = Boolean(editing);
    btn.classList.toggle("done", on);
    if (on) {
      btn.textContent = "Done";
      btn.title = "Done";
      btn.setAttribute("aria-label", doneLabel);
    } else {
      btn.replaceChildren(haIcon("mdi:pencil"));
      btn.title = editLabel;
      btn.setAttribute("aria-label", editLabel);
    }
    return btn;
  }

  function makeEditPenButton(editing, opts) {
    return syncEditPenButton(mk("button", { type: "button", className: "pen" }), editing, opts);
  }

  function keepFocus(host, active, container, fn) {
    const el = active && host?.shadowRoot?.activeElement;
    const id = el && (typeof container === "string" ? el.closest?.(container) : container?.contains(el))
      ? el.closest?.("[data-id]")?.dataset.id
      : null;
    const target = fn();
    if (id && target) [...target.children].find((node) => node.dataset.id === id)?.focus();
  }

  async function retryLoad(el, onReady, onMiss) {
    if (!el._hass || !el._config) return;
    const token = (el._token = {});
    const setup = await loadSetup(el._hass, el._tries > 0).catch(() => null);
    if (token !== el._token) return;
    if (onReady(setup)) return;
    onMiss(setup);
    if (++el._tries < CARD_TRIES) {
      el._retryTimer = setTimeout(() => {
        if (token !== el._token) return;
        el._token = null;
        retryLoad(el, onReady, onMiss);
      }, CARD_RETRY_S * 1000);
    }
  }

  function onActivate(el, fn) {
    el.addEventListener("click", (ev) => { ev.stopPropagation(); fn(); });
    el.addEventListener("keydown", (ev) => {
      if (ev.target === el && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); ev.stopPropagation(); fn(); }
    });
  }

  function statesChanged(card, hass, ids) {
    const seen = card._seen;
    if (!seen || seen.length !== ids.length) {
      card._seen = ids.map((id) => hass.states[id]);
      return true;
    }
    let changed = false;
    for (let i = 0; i < ids.length; i++) {
      const state = hass.states[ids[i]];
      if (state !== seen[i]) {
        seen[i] = state;
        changed = true;
      }
    }
    return changed;
  }

  class ScenicZhaCard extends HTMLElement {
    setConfig(config) {
      this._validate(config);
      this._config = config;
      this._seen = null;
      this._watchIds = null;
      this._root = this._root || this.attachShadow({ mode: "open" });
      this._render();
      this._update();
    }

    _validate() {}

    getGridOptions() {
      return { columns: "full", rows: "auto" };
    }

    set hass(hass) {
      this._hass = hass;
      if (!this._config) return;
      const ids = (this._watchIds = this._watchIds || this._watching());
      if (statesChanged(this, hass, ids)) this._update();
    }

    _watching() {
      return [];
    }

    _update() {}
  }

  // ---- Light bar -----------------------------------------------------------

  const SLIDER_CSS = `
    input[type="range"] { -webkit-appearance: none; appearance: none; flex: 1; min-width: 60px; height: var(--bar-h, 36px); margin: 0;
                          border-radius: var(--bar-r, 10px); background: transparent; cursor: pointer; touch-action: pan-y; -webkit-tap-highlight-color: transparent;
                          --pct: 0%; --fill: var(--light-rgb, var(--primary-color)); }
    input[type="range"]::-webkit-slider-runnable-track { height: var(--bar-h, 36px); border-radius: var(--bar-r, 10px);
      box-shadow: var(--tt-groove, none);
      background-image:
        var(--slider-fill, linear-gradient(rgb(var(--fill)), rgb(var(--fill)))),
        linear-gradient(rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08), rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08));
      background-size: var(--pct) 100%, 100% 100%;
      background-repeat: no-repeat; }
    input[type="range"]::-moz-range-track { height: var(--bar-h, 36px); border-radius: var(--bar-r, 10px);
      box-shadow: var(--tt-groove, none); background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08); }
    input[type="range"]::-moz-range-progress { height: var(--bar-h, 36px); border-radius: var(--bar-r, 10px) 0 0 var(--bar-r, 10px);
      background: var(--slider-fill, rgb(var(--fill))); }
    input[type="range"]::-webkit-slider-thumb { -webkit-appearance: none; width: 4px; height: calc(var(--bar-h, 36px) * 0.46);
      margin-top: calc(var(--bar-h, 36px) * 0.27); border-radius: 2px; background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, 0 0 2px rgba(0, 0, 0, 0.3)); }
    input[type="range"]::-moz-range-thumb { width: 4px; height: calc(var(--bar-h, 36px) * 0.46); border: none; border-radius: 2px;
      background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, 0 0 2px rgba(0, 0, 0, 0.3)); }
    input[type="range"]:focus { outline: none; }
    input[type="range"]:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }`;

  const THIN_SLIDER_CSS = `
    input[type="range"]::-webkit-slider-runnable-track { height: 8px; border-radius: 4px; }
    input[type="range"]::-moz-range-track { height: 8px; border-radius: 4px; }
    input[type="range"]::-moz-range-progress { height: 8px; border-radius: 4px; }
    input[type="range"]::-webkit-slider-thumb { width: var(--thumb-sz, 22px); height: var(--thumb-sz, 22px); margin-top: var(--thumb-mt, -7px); border-radius: 50%;
      background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, var(--thumb-shadow-def, 0 1px 5px rgba(0, 0, 0, 0.35))); }
    input[type="range"]::-moz-range-thumb { width: var(--thumb-sz, 22px); height: var(--thumb-sz, 22px); border: none; border-radius: 50%;
      background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, var(--thumb-shadow-def, 0 1px 5px rgba(0, 0, 0, 0.35))); }`;

  const lightBars = new Set();
  const sceneTiles = new Set();

  // Local immediate unresponsive marks (entity_id -> hass.states[id] reference at failure),
  // layered with backend-synced `shared.data.unresponsive_lamps`. Cleared automatically
  // if the entity's HA state object changes, or when a ping/command succeeds.
  const localUnresponsive = new Map();
  const NON_DELIVERY_ERROR_CODES = new Set([
    "unauthorized",
    "invalid",
    "invalid_format",
    "not_found",
    "not_loaded",
    "scene_in_use",
    "unknown_scene",
    "name_taken",
    "too_many",
    "service_validation_error",
  ]);

  function isStateUnavailable(state) {
    return !state || state.state === "unavailable" || state.state === "unknown";
  }

  function isLampUnresponsive(entityId, state) {
    if (!entityId) return false;
    if (isStateUnavailable(state)) {
      if (localUnresponsive.has(entityId) && localUnresponsive.get(entityId) !== state) {
        localUnresponsive.delete(entityId);
      }
      return false;
    }
    if (localUnresponsive.has(entityId)) {
      if (localUnresponsive.get(entityId) === state) return true;
      localUnresponsive.delete(entityId);
    }
    const list = shared.data?.unresponsive_lamps;
    return Array.isArray(list) && list.includes(entityId);
  }

  function isLightOffline(entityId, state) {
    return isStateUnavailable(state) || isLampUnresponsive(entityId, state);
  }

  const DELIVERY_ERROR_RE = /failed to (?:deliver|send|issue cluster command)|device did not respond|no[_\s-]?ack|no[_\s-]?route|delivery[_\s-]?fail|request failed after|not responding|unreachable|timed?\s*out|could not (?:start the scene|set light\.|send)|kon niet worden gestart|device has left/i;

  function isDeliveryError(err) {
    if (!err) return false;
    const code = typeof err.code === "string" ? err.code : "";
    if (code && NON_DELIVERY_ERROR_CODES.has(code)) return false;
    if (err.translation_key === "send_failed" || code === "timeout") return true;
    const msg = typeof err === "string" ? err : (typeof err.message === "string" ? err.message : "");
    return Boolean(msg && DELIVERY_ERROR_RE.test(msg));
  }

  function reconcileUnresponsive(prevData, nextData) {
    if (!localUnresponsive.size) return;
    const prevSet = new Set(Array.isArray(prevData?.unresponsive_lamps) ? prevData.unresponsive_lamps : []);
    const nextSet = new Set(Array.isArray(nextData?.unresponsive_lamps) ? nextData.unresponsive_lamps : []);
    for (const id of [...localUnresponsive.keys()]) {
      // Drop optimistic local marks once backend confirms or explicitly clears them.
      if (nextSet.has(id) || (prevSet.has(id) && !nextSet.has(id))) {
        localUnresponsive.delete(id);
      }
    }
  }

  function refreshOfflineViews() {
    for (const bar of lightBars) bar.refreshShared();
    for (const tile of sceneTiles) tile.refreshShared();
    for (const picker of openPickers) picker._sync();
  }

  function markLightUnresponsive(hass, entityId, { report = true } = {}) {
    if (!entityId) return;
    const st = hass?.states?.[entityId];
    if (isStateUnavailable(st)) return;
    const backendList = shared.data?.unresponsive_lamps;
    if (!(Array.isArray(backendList) && backendList.includes(entityId))) {
      localUnresponsive.set(entityId, st);
    }
    refreshOfflineViews();
    if (report && entityId.startsWith("light.") && typeof hass?.callWS === "function") {
      Promise.resolve(
        hass.callWS({ type: `${DOMAIN}/report_lamp_unresponsive`, entity_id: entityId }),
      ).catch(() => {});
    }
  }

  function clearLocalUnresponsive(entityId) {
    if (!entityId) return;
    if (localUnresponsive.delete(entityId)) refreshOfflineViews();
  }

  // The tile last tapped per zone_id, shown optimistically until the select
  // entity reports it or PENDING_MS elapses.
  const pickedTiles = new Map();

  function refreshBars(zoneId) {
    const want = zoneId != null ? String(zoneId) : "";
    for (const bar of lightBars) {
      if (!want || String(bar._config?.zone_id ?? "") === want || String(bar._config?.entity ?? "") === want) {
        bar.refreshShared();
      }
    }
  }

  function activeZoneScene(hass, zoneId, selectEntityId, fallbackScenes = null) {
    const zid = zoneId != null && zoneId !== "" ? String(zoneId) : "";
    const scenes = (zid && shared.data?.zone_scenes?.[zid])
      || (zid && findZone(lastSetup, { zone_id: zid })?.scenes)
      || fallbackScenes
      || [];
    const pickedKey = String(zoneId ?? selectEntityId ?? "");
    const picked = pickedKey ? pickedTiles.get(pickedKey) : null;
    if (picked) return scenes.find((s) => s.key === picked.scene?.key) || picked.scene || null;
    if (!selectEntityId) return null;
    const selectEntity = hass?.states?.[selectEntityId] || null;
    if (!selectEntity || selectEntity.state === "unknown" || selectEntity.state === "unavailable") return null;
    return scenes.find((s) => s.name === selectEntity.state || s.key === selectEntity.state) || null;
  }

  const PROP_TOLERANCE = 4;
  const DRAG_STRAGGLER_MS = 800;

  function pctToBri(pct, signify) {
    const clamped = Math.max(1, Math.min(100, Math.round(pct)));
    if (clamped <= 1 && signify) return 2;
    const minBri = signify ? 2 : 3;
    return Math.max(minBri, Math.min(255, Math.round((clamped * 255) / 100)));
  }

  /**
   * Scales each dimmable lamp in `entries` (`{ id, baseBri, minBri }`) proportionally
   * so the group mean reaches `targetPct`, using water-filling around 255 caps and
   * per-lamp minimum collars.
   */
  function scaleBrightnessProportional(entries, targetPct) {
    const out = new Map();
    if (!entries.length) return out;
    const clampedPct = Math.max(1, Math.min(100, Math.round(targetPct)));
    if (clampedPct <= 1) {
      for (const entry of entries) out.set(entry.id, entry.minBri);
      return out;
    }
    if (clampedPct >= 100) {
      for (const entry of entries) out.set(entry.id, 255);
      return out;
    }
    const items = entries.map(({ id, baseBri, minBri }) => ({
      id,
      minBri,
      base: Math.max(minBri, Math.min(255, Number.isFinite(baseBri) ? baseBri : minBri)),
      pinned: null,
    }));
    const minSum = items.reduce((sum, item) => sum + item.minBri, 0);
    const maxSum = items.length * 255;
    const baseSum = items.reduce((sum, item) => sum + item.base, 0);
    const targetSum = Math.max(minSum, Math.min(maxSum, (items.length * clampedPct * 255) / 100));
    const scalingUp = targetSum >= baseSum;
    let remTarget = targetSum;
    let remBase = baseSum;
    for (let iter = 0; iter <= items.length; iter++) {
      let pinnedSum = 0;
      let freeBaseSum = 0;
      const free = [];
      for (const item of items) {
        if (item.pinned != null) {
          pinnedSum += item.pinned;
        } else {
          freeBaseSum += item.base;
          free.push(item);
        }
      }
      remTarget = targetSum - pinnedSum;
      remBase = freeBaseSum;
      if (!free.length || freeBaseSum <= 0) break;
      let changed = false;
      for (const item of free) {
        const scaled = (remTarget * item.base) / remBase;
        if (scalingUp && scaled >= 255) {
          item.pinned = 255;
          changed = true;
        } else if (!scalingUp && scaled <= item.minBri) {
          item.pinned = item.minBri;
          changed = true;
        }
      }
      if (!changed) break;
    }
    for (const item of items) {
      const raw = item.pinned != null ? item.pinned : (remBase > 0 ? (remTarget * item.base) / remBase : item.minBri);
      out.set(item.id, Math.max(item.minBri, Math.min(255, Math.round(raw))));
    }
    return out;
  }

  class ScenicZhaLightBar extends ScenicZhaCard {
    _validate(config) {
      if (!config?.entity || typeof config.entity !== "string") {
        throw new Error("entity must be a light entity_id");
      }
    }

    getCardSize() {
      return 2;
    }

    get _members() {
      return Array.isArray(this._config.member_entities) && this._config.member_entities.length
        ? this._config.member_entities
        : null;
    }

    _lightIds() {
      return [...new Set([this._config.entity, ...(this._members || [])])];
    }

    _watching() {
      return [...new Set([
        this._config.entity,
        ...(this._members || []),
        this._config.select_entity_id,
      ].filter(Boolean))];
    }

    connectedCallback() {
      lightBars.add(this);
    }

    refreshShared() {
      this._update();
    }

    // The scene whose colours the light shows: the room's running scene or the lamp's Own Scene.
    _activeScene() {
      if (!this._config.zone_id && !this._config.select_entity_id) {
        return pickedTiles.get(this._config.entity)?.scene || lampScene(this._config.entity);
      }
      return activeZoneScene(this._hass, this._config.zone_id, this._config.select_entity_id, this._config.scenes);
    }

    _render() {
      this._settle();
      this._clearDragged();
      this._propBase = null;
      this._root.innerHTML = `
        <style>
          ${TACTILE_CSS}
          ${ICON_BADGE_CSS}
          ${SLIDER_CSS}
          :host { display: block; --light-rgb: ${AMBER}; --bar-h: 34px; --bar-r: 4px; }
          .hd { user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; -webkit-tap-highlight-color: transparent;
                border-radius: 16px; padding: 10px 14px 12px; margin-top: 8px;
                background: var(--tt-card); box-shadow: var(--tt-rim), var(--tt-raise); transition: background 220ms; }
          .hd.plain { padding: 10px 14px; }
          .hd.on { background: var(--tint, linear-gradient(115deg, color-mix(in srgb, rgb(var(--light-rgb)) 24%, transparent), transparent 85%)), var(--tt-card); }
          .hd.unavailable { opacity: 0.5; }
          .top { display: flex; align-items: center; gap: 10px; min-height: 44px; }
          .back { position: relative; flex: none; width: 36px; height: 36px; margin: 0 2px 0 0; border: 0; border-radius: 50%; cursor: pointer;
                  background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08);
                  display: grid; place-items: center; color: var(--primary-text-color); --mdc-icon-size: 20px;
                  -webkit-tap-highlight-color: transparent; transition: background-color 150ms; }
          .back::before { content: ""; position: absolute; inset: -4px; border-radius: 50%; }
          .back:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.14); }
          .back:active { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.2); }
          .room-ic { flex: none; --mdc-icon-size: 22px; width: 22px; height: 22px; display: flex; align-items: center; justify-content: center; }
          .head-meta { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
          .name { min-width: 0; font-size: 20px; font-weight: 600; line-height: 26px; letter-spacing: -0.01em;
                  color: var(--primary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .sub { min-width: 0; font-size: 12px; line-height: 15px; color: var(--secondary-text-color);
                 white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .hd:not(.on) input[type="range"] { --fill: 150, 150, 150; --thumb: transparent; --thumb-shadow: none; }
          input[type="range"] { display: block; width: 100%; margin-top: 6px; }
          ${THIN_SLIDER_CSS}
          [hidden] { display: none !important; }
        </style>
        <div class="hd">
          <div class="top">
            ${this._config.back ? `<button type="button" class="back" aria-label="Back"><ha-icon icon="mdi:arrow-left"></ha-icon></button>` : ""}
            <button type="button" class="badge light"><ha-icon class="room-ic"></ha-icon></button>
            <div class="head-meta"><div class="name"></div><div class="sub" hidden></div></div>
          </div>
          <input type="range" min="1" max="100" step="1">
        </div>`;

      const $ = (sel) => this._root.querySelector(sel);
      this._el = { card: $(".hd"), light: $(".light"), icon: $(".room-ic"), name: $(".name"), sub: $(".sub"), slider: $("input") };
      const { card, light, slider } = this._el;
      $(".back")?.addEventListener("click", () => {
        this.dispatchEvent(new CustomEvent("scenic-zha-back", { bubbles: true, composed: true }));
      });
      light.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (!card.classList.contains("unavailable")) this._toggle();
      });
      this._wireSlider(slider);
    }

    // The brightness slider: dragging shows at once, letting go sets the lights.
    _wireSlider(slider) {
      slider.addEventListener("input", () => {
        this._dragging = Number(slider.value);
        this._update();
      });
      slider.addEventListener("change", () => {
        if (!this._hass) return;
        this._applyBrightness(Number(slider.value));
        this._dragging = null;
        this._update();
      });
    }

    _memberSignify(id) {
      const meta = this._config.member_meta;
      if (meta && Object.prototype.hasOwnProperty.call(meta, id)) return Boolean(meta[id]?.signify);
      return Boolean(this._config.has_signify);
    }

    _memberDimmable(id, state) {
      const meta = this._config.member_meta;
      if (meta && Object.prototype.hasOwnProperty.call(meta, id) && !meta[id]?.dimmable) return false;
      if (state?.state === "on") return typeof state.attributes?.brightness === "number";
      const modes = state?.attributes?.supported_color_modes;
      if (Array.isArray(modes) && modes.length && modes.every((m) => m === "onoff")) return false;
      return true;
    }

    _memberMinBri(id, baseBri) {
      if (this._memberSignify(id)) return 2;
      return Math.min(3, Math.max(1, Math.round(Number.isFinite(baseBri) ? baseBri : 3)));
    }

    _onDimmableMembers() {
      if (!this._members || !this._hass) return [];
      const out = [];
      for (const id of this._members) {
        const state = this._hass.states[id];
        if (!isLightOffline(id, state) && state?.state === "on" && this._memberDimmable(id, state) && typeof state.attributes?.brightness === "number") {
          out.push({ id, state, bri: state.attributes.brightness });
        }
      }
      return out;
    }

    _selectState() {
      return this._config.select_entity_id ? (this._hass?.states[this._config.select_entity_id]?.state ?? null) : null;
    }

    _clearDragged() {
      clearTimeout(this._dragged?.timer);
      this._dragged = null;
    }

    _startDragHold(pct, watch, targets) {
      this._settle();
      this._clearDragged();
      const seen = new Map(watch.map((id) => [id, this._hass.states[id]]));
      this._dragged = {
        pct,
        watch,
        targets,
        seen,
        narrowed: false,
        timer: setTimeout(() => { this._dragged = null; this._update(); }, PENDING_MS),
      };
    }

    _canReusePropBase(onDim) {
      const prop = this._propBase;
      if (!prop || prop.selectState !== this._selectState()) return false;
      if (prop.baseline.size !== onDim.length || !onDim.every(({ id }) => prop.baseline.has(id))) return false;
      const fresh = Date.now() - prop.at <= PENDING_MS;
      for (const { id, bri } of onDim) {
        const want = prop.sent.get(id);
        if (Math.abs(bri - want) <= PROP_TOLERANCE) continue;
        const prior = prop.prior.get(id) || [];
        if (!prop.reported.has(id) && fresh && prior.some((v) => Math.abs(bri - v) <= PROP_TOLERANCE)) continue;
        return false;
      }
      return true;
    }

    _callLight(service, data, target) {
      const dragged = this._dragged;
      const propBase = this._propBase;
      catchToast(this._hass.callService("light", service, data, target), (err) => {
        let changed = false;
        if (dragged && this._dragged === dragged) { this._clearDragged(); changed = true; }
        if (propBase && this._propBase === propBase) { this._propBase = null; changed = true; }
        const singleId = typeof target?.entity_id === "string" ? target.entity_id : null;
        if (singleId && (!this._members || singleId !== this._config.entity) && isDeliveryError(err)) {
          markLightUnresponsive(this._hass, singleId);
        } else if (changed) {
          this._update();
        }
      });
    }

    _sendGroupedBrightness(ids, targets, clampedPct, watch = ids) {
      const byBri = new Map();
      for (const id of ids) {
        const brightness = targets.get(id);
        if (!byBri.has(brightness)) byBri.set(brightness, []);
        byBri.get(brightness).push(id);
      }
      this._startDragHold(clampedPct, watch, targets);
      for (const [brightness, groupIds] of byBri) {
        this._callLight("turn_on", { brightness }, { entity_id: groupIds.length === 1 ? groupIds[0] : groupIds });
      }
    }

    _applyBrightness(pct) {
      const clampedPct = Math.max(1, Math.min(100, Math.round(pct)));
      if (!this._members) {
        if (isLightOffline(this._config.entity, this._hass.states[this._config.entity])) return;
        const brightness = pctToBri(clampedPct, Boolean(this._config.has_signify));
        this._startDragHold(clampedPct, [this._config.entity], new Map([[this._config.entity, brightness]]));
        this._callLight("turn_on", { brightness }, { entity_id: this._config.entity });
        return;
      }

      const availableMembers = this._members.filter((id) => !isLightOffline(id, this._hass.states[id]));
      if (!availableMembers.length) return;
      const onDim = this._onDimmableMembers();
      if (!this._pending && onDim.length > 0) {
        const reuse = this._canReusePropBase(onDim);
        const prevProp = reuse ? this._propBase : null;
        const baseline = prevProp ? prevProp.baseline : new Map(onDim.map(({ id, bri }) => [id, bri]));
        const minBris = prevProp
          ? prevProp.minBris
          : new Map(onDim.map(({ id, bri }) => [id, this._memberMinBri(id, bri)]));
        const entries = onDim.map(({ id }) => ({
          id,
          baseBri: baseline.get(id),
          minBri: minBris.get(id),
        }));
        const targets = scaleBrightnessProportional(entries, clampedPct);
        const alreadyAtTarget = (id, bri) => {
          const target = targets.get(id);
          if (bri !== target) return false;
          if (!prevProp) return true;
          return prevProp.reported.has(id) || prevProp.sent.get(id) === target;
        };
        const prior = new Map(
          onDim.map(({ id, bri }) => {
            const vals = prevProp ? [...(prevProp.prior.get(id) || []), prevProp.sent.get(id), bri] : [bri];
            return [id, [...new Set(vals.filter((v) => typeof v === "number"))]];
          }),
        );
        const reported = new Set(onDim.filter(({ id, bri }) => alreadyAtTarget(id, bri)).map(({ id }) => id));
        this._propBase = {
          baseline,
          minBris,
          sent: targets,
          prior,
          reported,
          selectState: this._selectState(),
          at: Date.now(),
        };

        const changed = onDim.filter(({ id, bri }) => !alreadyAtTarget(id, bri));
        if (!changed.length) {
          this._clearDragged();
          return;
        }
        const uniqueTargets = new Set(targets.values());
        if (onDim.length === availableMembers.length && uniqueTargets.size === 1) {
          const brightness = [...uniqueTargets][0];
          this._startDragHold(clampedPct, [this._config.entity], new Map([[this._config.entity, brightness]]));
          this._callLight("turn_on", { brightness }, { entity_id: this._config.entity });
          return;
        }
        this._sendGroupedBrightness(changed.map(({ id }) => id), targets, clampedPct);
        return;
      }

      this._propBase = null;
      const availDim = availableMembers.filter((id) => this._memberDimmable(id, this._hass.states[id]));
      if (availDim.length === availableMembers.length || !availDim.length) {
        const brightness = pctToBri(clampedPct, Boolean(this._config.has_signify));
        const watchTargets = availDim.length ? new Map([[this._config.entity, brightness]]) : new Map();
        this._startDragHold(clampedPct, [this._config.entity], watchTargets);
        this._callLight("turn_on", { brightness }, { entity_id: this._config.entity });
        return;
      }
      const targets = new Map(availDim.map((id) => [id, pctToBri(clampedPct, this._memberSignify(id))]));
      this._sendGroupedBrightness(availDim, targets, clampedPct);
    }

    _snapshot() {
      const entityId = this._config.entity;
      const entityState = this._hass?.states[entityId];
      const memberIds = this._members;
      const memberEntries = memberIds
        ? memberIds.map((id) => {
          const state = this._hass?.states[id];
          const unavail = isStateUnavailable(state);
          const unresp = !unavail && isLampUnresponsive(id, state);
          return { id, state, unavailable: unavail, unresponsive: unresp, offline: unavail || unresp };
        })
        : [];
      const memberStates = memberEntries.map((m) => m.state).filter(Boolean);
      const useGroupCounts = memberIds !== null && memberStates.length > 0;
      const availableMembers = useGroupCounts
        ? memberEntries.filter((m) => !m.offline).map((m) => m.state)
        : [];
      const offlineMembers = useGroupCounts ? memberEntries.filter((m) => m.offline) : [];
      const entityUnavail = isStateUnavailable(entityState);
      const entityUnresp = !entityUnavail && !useGroupCounts && isLampUnresponsive(entityId, entityState);
      const onMembers = useGroupCounts
        ? availableMembers.filter((s) => s.state === "on")
        : (!entityUnavail && !entityUnresp && entityState?.state === "on" ? [entityState] : []);
      const unavailable = useGroupCounts
        ? (availableMembers.length === 0 || entityUnavail)
        : (entityUnavail || entityUnresp);
      const unresponsive = useGroupCounts
        ? (unavailable && !entityUnavail && offlineMembers.length > 0 && offlineMembers.every((m) => m.unresponsive))
        : entityUnresp;
      const actualOn = !unavailable && (useGroupCounts ? onMembers.length > 0 : entityState?.state === "on");
      return {
        entityState,
        memberStates,
        availableMembers,
        useGroupCounts,
        onMembers,
        unavailable,
        unresponsive,
        offlineCount: useGroupCounts ? offlineMembers.length : (unavailable ? 1 : 0),
        totalCount: useGroupCounts ? memberEntries.length : 1,
        actualOn,
      };
    }

    _toggle() {
      if (!this._hass) return;
      const { unavailable, actualOn } = this._snapshot();
      if (unavailable) return;
      const nextOn = !(this._pending?.on ?? actualOn);
      this._settle();
      this._clearDragged();
      this._propBase = null;
      const seen = new Map(this._lightIds().map((id) => [id, this._hass.states[id]]));
      const pending = {
        on: nextOn,
        seen,
        timer: setTimeout(() => { this._settle(); this._update(); }, PENDING_MS),
      };
      this._pending = pending;
      catchToast(
        this._hass.callService(this._config.entity.split(".")[0], nextOn ? "turn_on" : "turn_off", {}, { entity_id: this._config.entity }),
        (err) => {
          if (this._pending === pending) this._settle();
          if (!this._members && isDeliveryError(err)) {
            markLightUnresponsive(this._hass, this._config.entity);
          } else {
            this._update();
          }
        },
      );
      const plugs = Array.isArray(this._config.plug_entities) ? this._config.plug_entities.filter(Boolean) : [];
      if (plugs.length) {
        catchToast(
          this._hass.callService("switch", nextOn ? "turn_on" : "turn_off", {}, { entity_id: plugs.length === 1 ? plugs[0] : plugs }),
        );
      }
      this._update();
    }

    _settle() {
      clearTimeout(this._pending?.timer);
      this._pending = null;
    }

    disconnectedCallback() {
      queueMicrotask(() => {
        if (!this.isConnected) {
          lightBars.delete(this);
          this._settle();
          this._clearDragged();
          this._dragging = null;
          this._propBase = null;
        }
      });
    }

    _syncPropBase() {
      const prop = this._propBase;
      if (!prop) return;
      const onDim = this._onDimmableMembers();
      const sameSet = onDim.length === prop.baseline.size && onDim.every(({ id }) => prop.baseline.has(id));
      if (prop.selectState !== this._selectState() || !sameSet) {
        this._propBase = null;
        return;
      }
      const expired = Date.now() - prop.at > PENDING_MS;
      for (const { id, bri } of onDim) {
        if (Math.abs(bri - prop.sent.get(id)) <= PROP_TOLERANCE) {
          prop.reported.add(id);
          continue;
        }
        const prior = prop.prior.get(id) || [];
        if (prop.reported.has(id) || expired || !prior.some((v) => Math.abs(bri - v) <= PROP_TOLERANCE)) {
          this._propBase = null;
          return;
        }
      }
    }

    _update() {
      if (!this._el || !this._hass) return;
      const { card } = this._el;
      const {
        entityState,
        availableMembers,
        useGroupCounts,
        onMembers,
        unavailable,
        unresponsive,
        offlineCount,
        totalCount,
        actualOn,
      } = this._snapshot();
      const lightIds = this._lightIds();

      if (unavailable) {
        this._settle();
        this._clearDragged();
        this._dragging = null;
        this._propBase = null;
      } else {
        this._syncPropBase();
      }

      let brightnessVals = onMembers.map((s) => s.attributes?.brightness).filter((b) => typeof b === "number");
      if (!brightnessVals.length && actualOn && entityState?.state === "on" && typeof entityState.attributes?.brightness === "number") {
        brightnessVals = [entityState.attributes.brightness];
      }
      const pct = brightnessVals.length
        ? Math.max(1, Math.round((brightnessVals.reduce((a, b) => a + b, 0) / brightnessVals.length / 255) * 100))
        : 0;

      const allAvailableOn = availableMembers.length ? availableMembers.every((s) => s.state === "on") : actualOn;
      const reported = this._pending && lightIds.some((id) => this._hass.states[id] !== this._pending.seen.get(id));
      const pendingSettled = this._pending && (this._pending.on ? allAvailableOn : !actualOn);
      if (reported && pendingSettled) {
        this._settle();
      } else if (reported && this._pending && !this._pending.narrowed) {
        this._pending.narrowed = true;
        clearTimeout(this._pending.timer);
        this._pending.timer = setTimeout(() => { this._settle(); this._update(); }, DRAG_STRAGGLER_MS);
      }
      const pending = this._pending;

      if (this._dragged) {
        const { watch, seen, targets } = this._dragged;
        const settledCount = watch.filter((id) => {
          const cur = this._hass.states[id];
          if (!cur || cur === seen.get(id)) return false;
          const want = targets.get(id);
          if (typeof want !== "number") return true;
          return cur.state === "on"
            && typeof cur.attributes?.brightness === "number"
            && Math.abs(cur.attributes.brightness - want) <= PROP_TOLERANCE;
        }).length;
        if (settledCount >= watch.length) {
          this._clearDragged();
        } else if (settledCount > 0 && !this._dragged.narrowed) {
          this._dragged.narrowed = true;
          clearTimeout(this._dragged.timer);
          this._dragged.timer = setTimeout(() => { this._dragged = null; this._update(); }, DRAG_STRAGGLER_MS);
        }
      }
      const dragged = unavailable || pending ? null : this._dragging ?? this._dragged?.pct;

      const shownOn = unavailable ? false : (pending ? pending.on : actualOn || dragged != null);
      card.classList.toggle("on", shownOn);
      card.classList.toggle("unavailable", unavailable);
      card.classList.toggle("adj", this._dragging != null);

      const scene = this._config.plug || unavailable ? null : this._activeScene();
      const { rgb: rawRgb, gradient: rawGradient } = this._config.plug
        ? { rgb: AMBER, gradient: [] }
        : barColourState(scene, this._config.zone_id, actualOn ? entityState : null, onMembers);
      const rgb = cleanRgb(rawRgb) || AMBER;
      const gradient = Array.isArray(rawGradient) ? rawGradient.map(cleanRgb).filter(Boolean) : [];
      card.style.setProperty("--light-rgb", rgb.join(", "));
      card.style.setProperty("--bulb-ink", inkFor(rgb));
      if (shownOn && gradient.length >= 2) {
        card.style.setProperty("--slider-fill", `linear-gradient(90deg, ${gradient.map((c) => `rgb(${c})`).join(", ")})`);
      } else {
        card.style.removeProperty("--slider-fill");
      }

      this._paint({
        entityState,
        useGroupCounts,
        unavailable,
        unresponsive,
        offlineCount,
        totalCount,
        actualOn,
        pending,
        dragged,
        pct,
        shownOn,
        scene,
        rgb,
        onCount: onMembers.length,
        availCount: availableMembers.length,
      });
    }

    _name() {
      return this._config.name || this._hass.states[this._config.entity]?.attributes?.friendly_name || this._config.entity;
    }

    _icon({ entityState, useGroupCounts, actualOn, unavailable, unresponsive }) {
      if (this._config.icon) return this._config.icon;
      if (useGroupCounts) return unavailable ? "mdi:lightbulb-group-off-outline" : "mdi:lightbulb-group";
      if (entityState?.attributes?.icon) return entityState.attributes.icon;
      if (this._config.plug) return "mdi:power-socket-eu";
      if (unavailable) return unresponsive ? "mdi:lightbulb-alert-outline" : "mdi:lightbulb-off-outline";
      return actualOn ? "mdi:lightbulb" : "mdi:lightbulb-outline";
    }

    _paintTint(s) {
      const { card } = this._el;
      if (s.shownOn) {
        const colours = s.scene && sceneColours(s.scene, this._config.zone_id);
        const look = colours?.length
          ? sceneLook(colours, { raw: s.scene.kind === "effect" })
          : sceneLook([s.rgb], { raw: true });
        card.style.setProperty("--tint", look["--tint"]);
      } else {
        card.style.removeProperty("--tint");
      }
    }

    // The header: clickable circular icon badge, name, and brightness slider (none without a dimmable light).
    _paint(s) {
      const { card, light, icon, name, sub, slider } = this._el;
      icon.setAttribute("icon", this._icon(s));
      name.textContent = this._name();
      if (sub) {
        const note = s.unavailable
          ? (s.unresponsive ? "Not responding" : "Unavailable")
          : (s.useGroupCounts && s.offlineCount > 0
            ? `${s.offlineCount} ${s.offlineCount === 1 ? "light" : "lights"} offline`
            : "");
        sub.textContent = note;
        sub.hidden = !note;
      }
      light.disabled = s.unavailable;
      light.setAttribute("aria-pressed", String(s.shownOn));
      light.setAttribute("aria-label", `Toggle ${name.textContent}`);
      this._paintTint(s);
      this._paintSlider(s);
      card.classList.toggle("plain", slider.hidden);
    }

    _paintSlider({ unavailable, actualOn, pending, dragged, pct }) {
      const { name, slider } = this._el;
      const dimmable = (this._members || [this._config.entity]).some((id) => this._memberDimmable(id, this._hass.states[id]));
      slider.hidden = !dimmable;
      slider.disabled = unavailable;
      slider.setAttribute("aria-label", `Brightness of ${name.textContent}`);
      if (this._dragging != null && !unavailable) {
        slider.style.setProperty("--pct", `${this._dragging}%`);
      } else {
        const shown = unavailable ? 0 : (dragged ?? (pending?.on === false ? 0 : actualOn ? pct : 0));
        slider.value = shown || 1;
        slider.style.setProperty("--pct", `${shown}%`);
      }
    }
  }

  // The scene a lamp runs on its own, if it has one.
  function lampScene(entityId) {
    const own = shared.data?.lamp_scenes?.[entityId];
    return own ? shared.data?.zone_scenes?.[own.zone_id]?.find((s) => s.key === own.key) || null : null;
  }

  // A light (or, with `plug: true`, a plug) in the Lights and Accessories rows.
  // It fills from the bottom to its brightness. The central circular bubble
  // switches it, tapping the card opens the Light Picker (or Home Assistant's
  // entity dialog for plugs), and dragging a light up or down sets brightness.
  class ScenicZhaLightTile extends ScenicZhaLightBar {
    _activeScene() {
      return lampScene(this._config.entity);
    }

    _render() {
      this._settle();
      this._clearDragged();
      this._clearDragTimer();
      this._propBase = null;
      const plug = Boolean(this._config.plug);
      this._root.innerHTML = `
        <style>
          ${TACTILE_CSS}
          ${ICON_BADGE_CSS}
          ${FOCUS_CSS}
          :host { display: block; height: 100%; --light-rgb: ${AMBER}; }
          /* Matches scene and remote cards: centered circular light bubble toggle above
             single-line name & state, with unbroken full-card brightness fill. */
          .lt { position: relative; box-sizing: border-box; height: 100%; min-width: 0; padding: 12px 8px 10px;
                overflow: hidden; isolation: isolate; container-type: inline-size;
                display: flex; flex-direction: column; align-items: center; justify-content: flex-start; gap: 8px;
                text-align: center; cursor: pointer; border-radius: 16px;
                background: var(--tt-card); box-shadow: var(--tt-rim), var(--tt-raise);
                user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; -webkit-tap-highlight-color: transparent;
                touch-action: ${plug ? "auto" : "pan-x pan-y"}; transition: translate 80ms, box-shadow 120ms; }
          .lt:active:not(.adj):not(.unavailable):not(:has(button.light:active)) { translate: 0 1px; box-shadow: var(--tt-rim), var(--tt-sink); }
          .lt.unavailable { opacity: 0.5; filter: grayscale(1); cursor: default; box-shadow: var(--tt-rim); }
          .lv { position: absolute; left: 0; right: 0; top: 0; bottom: 0; z-index: -1; transform-origin: bottom;
                transform: scaleY(0); transition: transform 350ms;
                background: linear-gradient(0deg, color-mix(in srgb, rgb(var(--light-rgb)) 56%, transparent), color-mix(in srgb, rgb(var(--light-rgb)) 24%, transparent)); }
          .lt.dim .lv { background: linear-gradient(color-mix(in srgb, rgb(var(--light-rgb)) 92%, #fff) 0 2px, transparent 2px),
                  linear-gradient(0deg, color-mix(in srgb, rgb(var(--light-rgb)) 56%, transparent), color-mix(in srgb, rgb(var(--light-rgb)) 24%, transparent)); }
          .lt.on .lv { transform: scaleY(var(--lvl-f, 1)); }
          .lt.on { box-shadow: var(--tt-rim), var(--tt-raise), 0 8px 18px -10px rgb(var(--light-rgb)); }
          .lt.on:active:not(.adj):not(.unavailable):not(:has(button.light:active)) { box-shadow: var(--tt-rim), var(--tt-sink); }
          .lt.adj .lv { transition: none; background: linear-gradient(rgb(var(--light-rgb)) 0 3px,
                  color-mix(in srgb, rgb(var(--light-rgb)) 40%, transparent) 3px); }
          .bulb { --badge: 56px; --badge-ic: 26px; }
          .lamp-ic { display: flex; align-items: center; justify-content: center; width: 26px; height: 26px; color: inherit; }
          .meta { width: 100%; min-width: 0; border: 0; background: none; padding: 0; margin: 0;
                  font: inherit; color: inherit; cursor: inherit; border-radius: 8px;
                  display: flex; flex-direction: column; align-items: center; gap: 2px; text-align: center; }
          button.meta:focus { outline: none; }
          button.meta:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
          .name { display: block; width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
                  font-size: 13px; font-weight: 500; line-height: 16px; color: var(--primary-text-color); }
          .state { font-size: 11.5px; line-height: 14px; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
          .lt.on .state { color: color-mix(in srgb, rgb(var(--light-rgb)) 30%, var(--primary-text-color)); }
          @container (max-width: 108px) {
            .bulb { --badge: 50px; }
            .name { font-size: 12px; line-height: 15px; }
            .state { font-size: 10.5px; }
          }
          @media (prefers-reduced-motion: reduce) { .lt, .lv { transition: none !important; } }
          :host([editing]) .lt { cursor: grab; box-shadow: var(--tt-rim); -webkit-touch-callout: none; padding-bottom: 30px; }
          :host([editing]) .lt:active { translate: none; box-shadow: var(--tt-rim); }
          :host([editing]) .state { display: none; }
          :host(.dragging) .lt { cursor: grabbing; scale: 1.04; box-shadow: var(--tt-rim), 0 12px 28px -8px rgba(0, 0, 0, 0.45); }
        </style>
        <div class="lt">
          <span class="lv"></span>
          <button type="button" class="badge bulb light"><ha-icon class="lamp-ic"></ha-icon></button>
          <button type="button" class="meta"><span class="name"></span><span class="state"></span></button>
          <slot></slot>
        </div>`;
      const $ = (sel) => this._root.querySelector(sel);
      this._el = { card: $(".lt"), open: $(".meta"), light: $(".light"), icon: $(".lamp-ic"), name: $(".name"), state: $(".state") };
      const { card, open, light } = this._el;
      light.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (this.hasAttribute("editing") || card.classList.contains("unavailable")) return;
        this._toggle();
      });
      const openTile = () => {
        if (this.hasAttribute("editing")) return;
        if (plug) {
          this.dispatchEvent(new CustomEvent("hass-more-info", {
            bubbles: true,
            composed: true,
            detail: { entityId: this._config.entity },
          }));
          return;
        }
        this.dispatchEvent(new CustomEvent("scenic-zha-open-light", { bubbles: true, composed: true, detail: { entity_id: this._config.entity } }));
      };
      open.addEventListener("click", (ev) => { ev.stopPropagation(); openTile(); });
      card.addEventListener("click", (ev) => {
        if (ev.target.closest(".light")) return;
        ev.stopPropagation();
        openTile();
      });
      if (!plug) this._wireDrag(card);
    }

    _clearDragTimer() {
      clearTimeout(this._drag?.timer);
      if (this._drag) this._drag.timer = null;
    }

    disconnectedCallback() {
      this._clearDragTimer();
      if (this._drag?.parent) this._drag.parent._lock = false;
      this._drag = null;
      super.disconnectedCallback();
    }

    // Up or down sets the brightness, with the fill following. Touch waits for
    // PICK_UP_MS before locking so vertical/horizontal scroll wins on a swipe;
    // mouse locks after 8 px of vertical movement.
    _wireDrag(card) {
      const lockDrag = (d) => {
        d.timer = null;
        d.locked = true;
        try { card.setPointerCapture(d.id); } catch { /* already up */ }
        d.parent = this.parentElement;
        if (d.parent) d.parent._lock = true;
      };
      card.addEventListener("pointerdown", (ev) => {
        const id = this._config.entity;
        if (this._drag || this.hasAttribute("editing") || ev.button !== 0 || ev.target.closest(".light")
          || card.classList.contains("unavailable") || !this._memberDimmable(id, this._hass?.states[id])) return;
        const d = {
          id: ev.pointerId,
          touch: ev.pointerType === "touch",
          x: ev.clientX,
          y: ev.clientY,
          h: card.getBoundingClientRect().height,
          start: this._pct || 0,
          locked: false,
          timer: null,
        };
        if (d.touch) {
          d.timer = setTimeout(() => {
            if (this._drag === d) lockDrag(d);
          }, PICK_UP_MS);
        }
        this._drag = d;
      });
      card.addEventListener("touchmove", (ev) => {
        if (this._drag?.locked) ev.preventDefault();
      }, { passive: false });
      card.addEventListener("contextmenu", (ev) => {
        if (this._drag?.locked) ev.preventDefault();
      });
      card.addEventListener("pointermove", (ev) => {
        const d = this._drag;
        if (!d || ev.pointerId !== d.id) return;
        const dx = ev.clientX - d.x;
        const dy = ev.clientY - d.y;
        if (!d.locked) {
          if (Math.hypot(dx, dy) < 8) return;
          if (d.touch) {
            clearTimeout(d.timer);
            this._drag = null;
            return;
          }
          if (Math.abs(dx) >= Math.abs(dy)) {
            this._drag = null;
            return;
          }
          lockDrag(d);
        }
        this._dragging = Math.max(1, Math.min(100, Math.round(d.start - (dy / d.h) * 100)));
        this._update();
      });
      const end = (ev) => {
        const d = this._drag;
        if (!d || ev.pointerId !== d.id) return;
        clearTimeout(d.timer);
        this._drag = null;
        if (!d.locked) return;
        if (d.parent) d.parent._lock = false;
        const pct = this._dragging;
        this._dragging = null;
        if (pct == null) return;
        const stop = (e) => e.stopImmediatePropagation();
        card.addEventListener("click", stop, { capture: true, once: true });
        setTimeout(() => card.removeEventListener("click", stop, true), 0);
        if (ev.type === "pointerup" && this._hass) this._applyBrightness(pct);
        this._update();
      };
      card.addEventListener("pointerup", end);
      card.addEventListener("pointercancel", end);
    }

    _paint(s) {
      const { card, open, light, icon, name, state } = this._el;
      const { entityState, unavailable, unresponsive, actualOn, dragged, pct, shownOn } = s;
      const dimmable = !this._config.plug && this._memberDimmable(this._config.entity, entityState);
      const level = dimmable ? dragged ?? pct : 0;
      card.classList.toggle("dim", dimmable);
      icon.setAttribute("icon", this._icon(s));
      name.textContent = this._name();
      light.disabled = unavailable;
      light.setAttribute("aria-pressed", String(shownOn));
      light.setAttribute("aria-label", `Toggle ${name.textContent}`);
      open?.setAttribute("aria-label", `Open ${name.textContent}`);
      state.textContent = unavailable ? (unresponsive ? "Not responding" : "Unavailable") : !shownOn ? "Off" : level ? `${level}%` : "On";
      card.style.setProperty("--lvl-f", String((level ? Math.max(4, level) : 100) / 100));
      this._pct = actualOn ? pct : 0;
    }
  }

  function effectSpeedRange(scene) {
    const num = (v, fallback) => (typeof v === "number" && Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : fallback);
    const min = num(scene?.min_speed, 0);
    const rawMax = num(scene?.max_speed, 1);
    const max = rawMax > min ? rawMax : 1;
    const minSafe = rawMax > min ? min : 0;
    const def = Math.min(max, Math.max(minSafe, num(scene?.default_speed, 0.5)));
    return { min: minSafe, max, def };
  }

  function speedToSliderPct(speed, range) {
    const clamped = Math.min(range.max, Math.max(range.min, speed));
    const span = range.max - range.min;
    if (span <= 0) return 0;
    return Math.max(0, Math.min(100, Math.round(((clamped - range.min) / span) * 100)));
  }

  function sliderPctToSpeed(pct, range) {
    const clampedPct = Math.max(0, Math.min(100, Math.round(pct)));
    if (clampedPct === speedToSliderPct(range.def, range)) return range.def;
    const raw = range.min + (clampedPct / 100) * (range.max - range.min);
    return Math.round(raw * 10000) / 10000;
  }

  function sceneImageUrl(scene) {
    const s = scene?.image;
    return typeof s === "string" && s.startsWith("/") && !/^\/[\/\\]/.test(s) && !/[\x00-\x1f\x7f\\]/.test(s)
      ? s
      : null;
  }

  const SCENE_IMAGE_CACHE_MAX = 200;
  const sceneImageCache = new Map();
  const decodedSceneImages = new Set();

  function preloadSceneImages(scenesIterable) {
    if (typeof Image !== "function" || !scenesIterable) return;
    for (const s of scenesIterable) {
      const url = sceneImageUrl(s);
      if (!url || sceneImageCache.has(url)) continue;
      if (sceneImageCache.size >= SCENE_IMAGE_CACHE_MAX) {
        const oldest = sceneImageCache.keys().next().value;
        sceneImageCache.delete(oldest);
        decodedSceneImages.delete(oldest);
      }
      const img = new Image();
      img.decoding = "async";
      sceneImageCache.set(url, img);
      const markDecoded = () => {
        if (sceneImageCache.get(url) === img) decodedSceneImages.add(url);
      };
      img.addEventListener?.("load", markDecoded, { once: true });
      img.addEventListener?.("error", () => {
        if (sceneImageCache.get(url) === img) sceneImageCache.delete(url);
      }, { once: true });
      img.src = url;
      if (img.complete && img.naturalWidth > 0) decodedSceneImages.add(url);
      img.decode?.()?.then(markDecoded, () => {});
    }
  }

  // ---- Scene tile ----------------------------------------------------------

  class ScenicZhaSceneTile extends ScenicZhaCard {
    _validate(config) {
      if (!config?.scene || typeof config.scene.key !== "string" || !config.scene.key) {
        throw new Error("scene with key is required");
      }
      this._scene = {
        ...config.scene,
        id: config.scene.key,
        name: config.scene.name || config.scene.key,
        icon: config.scene.icon || "mdi:palette",
      };
    }

    getCardSize() {
      return 2;
    }

    get scene() {
      return this._scene;
    }

    // The lamp this tile starts the scene on (LightPickerSheet), or null for the room.
    get _lamp() {
      return this._config.target?.kind === "lamp" ? this._config.target.entity_id : null;
    }

    connectedCallback() {
      sceneTiles.add(this);
    }

    refreshShared() {
      this._update();
    }

    _watching() {
      return [...new Set([
        this._config.select_entity_id,
        this._config.room_light,
        this._config.dynamic_switch,
        this._lamp,
        ...(Array.isArray(this._config.member_entities) ? this._config.member_entities : []),
      ].filter(Boolean))];
    }

    _unavailable() {
      if (!this._hass) return false;
      const lamp = this._lamp;
      if (lamp) return isLightOffline(lamp, this._hass.states[lamp]);
      const members = Array.isArray(this._config.member_entities) && this._config.member_entities.length
        ? this._config.member_entities
        : null;
      if (members && members.every((id) => isLightOffline(id, this._hass.states[id]))) return true;
      const light = this._config.room_light;
      if (!light) return false;
      return members ? isStateUnavailable(this._hass.states[light]) : isLightOffline(light, this._hass.states[light]);
    }

    // Running: the room's select shows this scene and the room is on, or the lamp's own scene is this one and it is on.
    _marked() {
      if (!this._hass || this._unavailable()) return false;
      const lamp = this._lamp;
      if (lamp) {
        return shared.data?.lamp_scenes?.[lamp]?.key === this._scene.key && this._hass.states[lamp]?.state === "on";
      }
      const id = this._config.select_entity_id;
      const st = id && this._hass.states[id];
      const light = this._config.room_light;
      return Boolean(st && st.state !== "unknown" && st.state !== "unavailable" && st.state === this._scene.name
        && (!light || this._hass.states[light]?.state === "on"));
    }

    _render() {
      if (this._card) {
        this._syncStatic();
        return;
      }
      this._root.innerHTML = `
        <style>
          ${TACTILE_CSS}
          :host { display: block; height: 100%; --card-bg: var(--tt-card); }
          /* Hue-style scene tile: calm elevated card with centered circular medallion;
             when running, the whole tile illuminates in the scene's light colour. */
          .t { position: relative; box-sizing: border-box; height: 100%; border-radius: 16px; cursor: pointer;
               padding: 0; container-type: inline-size;
               user-select: none; -webkit-user-select: none; -webkit-tap-highlight-color: transparent;
               background: var(--card-bg); box-shadow: var(--tt-rim), var(--tt-raise);
               transition: translate 120ms, scale 120ms, box-shadow 160ms, background 180ms; }
          .t.unavailable { opacity: 0.48; filter: grayscale(0.8); cursor: default; box-shadow: var(--tt-rim); }
          :host([editing]) .t.unavailable { opacity: 1; filter: none; }
          .t-main { box-sizing: border-box; width: 100%; height: 100%; border: 0; border-radius: inherit; background: none;
                    color: inherit; font: inherit; cursor: inherit; padding: 12px 8px 10px;
                    display: flex; flex-direction: column; align-items: center; justify-content: flex-start;
                    gap: 8px; text-align: center; }
          .t-main:focus { outline: none; }
          .t-main:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
          :host(:not([editing])) .t:not(.unavailable):active:not(:has(.pp:active)) { translate: 0 2px; scale: 0.985;
               box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.08), var(--tt-sink); }
          .t.run { background: var(--wash, none), var(--card-bg);
                   box-shadow: 0 0 0 1.5px color-mix(in srgb, var(--c0) 55%, rgba(255, 255, 255, 0.4)),
                               0 10px 24px -8px color-mix(in srgb, var(--c0) 58%, transparent),
                               inset 0 1px 0 rgba(255, 255, 255, 0.35); }
          .t.run::after { content: ""; position: absolute; inset: 0; border-radius: inherit; pointer-events: none;
                          background: radial-gradient(circle at 50% 35%, rgba(255, 255, 255, 0.28), transparent 72%);
                          opacity: 0; animation: breathe 5s ease-in-out infinite; }
          @keyframes breathe { 50% { opacity: 0.7; } }
          @media (prefers-reduced-motion: reduce) { .t.run::after { animation: none; opacity: 0; } .t, .pp, .med { transition: none !important; } }
          :host(:not([editing])) .t.run:not(.unavailable):active:not(:has(.pp:active)) {
               box-shadow: 0 0 0 1.5px color-mix(in srgb, var(--c0) 55%, rgba(255, 255, 255, 0.4)), var(--tt-sink); }
          .med { position: relative; width: 56px; height: 56px; border-radius: 50%; flex: none; overflow: hidden;
                 display: grid; place-items: center;
                 background: var(--swatch, var(--wash, none)), var(--card-bg);
                 box-shadow: 0 3px 10px rgba(0, 0, 0, 0.22), inset 0 0 0 1px rgba(255, 255, 255, 0.16);
                 transition: width 140ms, height 140ms, box-shadow 160ms; }
          .t.img .med { background: var(--card-bg); }
          .t.run .med { box-shadow: 0 4px 14px rgba(0, 0, 0, 0.26), 0 0 0 2px rgba(255, 255, 255, 0.5); }
          .photo { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; border-radius: 50%; opacity: 0; }
          .photo.ready { opacity: 1; }
          .icon { --mdc-icon-size: 26px; width: 26px; height: 26px; display: flex; align-items: center; justify-content: center;
                  color: var(--ink); filter: drop-shadow(0 1px 2px rgba(0, 0, 0, 0.2)); }
          .t.img .icon { display: none; }
          .meta { width: 100%; min-width: 0; display: flex; flex-direction: column; align-items: center; gap: 2px; }
          .name { width: 100%; font-size: 13px; font-weight: 500; line-height: 16px;
                  display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: break-word;
                  color: var(--primary-text-color); }
          .t.run .name { color: var(--ink); }
          .now { display: none; width: 100%; font-size: 11px; line-height: 13px; font-variant-numeric: tabular-nums;
                 white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: var(--secondary-text-color); }
          .t.step .now { display: block; }
          .t.step .name { -webkit-line-clamp: 1; }
          .t.run .now { color: color-mix(in srgb, var(--ink) 78%, transparent); }
          /* Hue-style pause/play overlay centered directly over the circular medallion,
             semi-opaque so the scene photo or gradient remains visible underneath. */
          :host(:not([editing])) .t.run.dyn .icon { opacity: 0; }
          .pp { display: none; position: absolute; z-index: 3; top: 12px; left: 50%; translate: -50% 0;
                width: 56px; height: 56px; padding: 0; border: 0; border-radius: 50%;
                place-items: center; --mdc-icon-size: 28px; cursor: pointer;
                background: rgba(0, 0, 0, 0.24); color: rgba(255, 255, 255, 0.88);
                -webkit-backdrop-filter: blur(1px); backdrop-filter: blur(1px);
                box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.24);
                -webkit-tap-highlight-color: transparent;
                transition: width 140ms, height 140ms, background-color 140ms, color 140ms, scale 80ms, translate 80ms, box-shadow 120ms; }
          .pp ha-icon { filter: drop-shadow(0 1px 4px rgba(0, 0, 0, 0.45)); }
          .pp:hover { background: rgba(0, 0, 0, 0.34); color: rgba(255, 255, 255, 0.96); }
          .pp:active { translate: -50% 1px; scale: 0.95; background: rgba(0, 0, 0, 0.42);
                       box-shadow: inset 0 2px 5px rgba(0, 0, 0, 0.32); }
          .pp:focus { outline: none; }
          .pp:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
          .run.dyn .pp { display: grid; }
          :host([editing]) .t { cursor: grab; box-shadow: var(--tt-rim), var(--tt-raise); -webkit-touch-callout: none; }
          :host([editing]) .t-main { gap: 6px; padding-top: 10px; }
          :host([editing]) .name { display: block; white-space: nowrap; text-overflow: ellipsis; }
          :host([editing]) .pp, :host([editing]) .now { display: none !important; }
          :host(.dragging) .t { cursor: grabbing; scale: 1.04; box-shadow: var(--tt-rim), 0 12px 28px -8px rgba(0, 0, 0, 0.45); }
          @container (max-width: 108px) {
            .med { width: 50px; height: 50px; }
            .pp { width: 50px; height: 50px; --mdc-icon-size: 26px; }
            .name { font-size: 12px; line-height: 15px; }
            .now { font-size: 10.5px; }
          }
        </style>
        <div class="t">
          <button type="button" class="t-main">
            <div class="med"><img class="photo" alt="" width="56" height="56" hidden><ha-icon class="icon"></ha-icon></div>
            <div class="meta"><span class="name"></span><span class="now"></span></div>
          </button>
          <button type="button" class="pp"><ha-icon></ha-icon></button>
          <slot></slot>
        </div>`;
      this._iconEl = this._root.querySelector(".icon");
      this._nameEl = this._root.querySelector(".name");
      this._nowEl = this._root.querySelector(".now");
      this._card = this._root.querySelector(".t");
      this._main = this._root.querySelector(".t-main");
      this._photo = this._root.querySelector(".photo");
      this._pp = this._root.querySelector(".pp");
      this._ppIcon = this._pp.querySelector("ha-icon");
      this._photo.addEventListener("load", () => {
        if (this._imgUrl) {
          decodedSceneImages.add(this._imgUrl);
          this._photo.classList.add("ready");
        }
      });
      this._photo.addEventListener("error", () => {
        if (!this._imgUrl) return;
        this._photo.hidden = true;
        this._photo.classList.remove("ready");
        this._card?.classList.remove("img");
        this._syncIcon();
      });
      this._imgUrl = undefined;
      this._colours = null;
      this._main.addEventListener("click", (ev) => { ev.stopPropagation(); this._press(); });
      this._card.addEventListener("click", (ev) => {
        if (ev.target.closest(".pp")) return;
        ev.stopPropagation();
        this._press();
      });
      this._pp.addEventListener("click", (ev) => { ev.stopPropagation(); this._pause(); });
      this._syncStatic();
    }

    _syncStatic() {
      // Scene names and icons are user-supplied text: never HTML.
      this._nameEl.textContent = this._scene.name;
      this._syncImage();
    }

    _syncIcon() {
      if (!this._iconEl || !this._card || this._card.classList.contains("img")) return;
      const icon = this._scene.icon;
      if (this._iconEl.getAttribute("icon") !== icon) this._iconEl.setAttribute("icon", icon);
    }

    _syncImage() {
      if (!this._photo || !this._card) return;
      const url = sceneImageUrl(this._scene);
      if (url === this._imgUrl) {
        if (!this._card.classList.contains("img")) this._syncIcon();
        return;
      }
      this._imgUrl = url;
      if (url) {
        this._card.classList.add("img");
        this._photo.hidden = false;
        this._photo.src = url;
        if (decodedSceneImages.has(url) || (this._photo.complete && this._photo.naturalWidth > 0)) {
          decodedSceneImages.add(url);
          this._photo.classList.add("ready");
        } else {
          this._photo.classList.remove("ready");
        }
      } else {
        this._photo.hidden = true;
        this._photo.classList.remove("ready");
        this._photo.removeAttribute("src");
        this._card.classList.remove("img");
        this._syncIcon();
      }
    }

    // Pause or play: the zone's dynamic switch for a room, the lamp's own scene in LightPickerSheet.
    // Returns whether the scene is paused now, or null when there is nothing to pause.
    _paused() {
      const dynamic = this._scene.kind === "palette" && (this._scene.rgb_colors?.length ?? 0) >= 2;
      if (!dynamic || !this._hass) return null;
      if (this._lamp) {
        const own = shared.data?.lamp_scenes?.[this._lamp];
        return own?.can_pause ? Boolean(own.paused) : null;
      }
      const state = this._hass.states[this._config.dynamic_switch]?.state;
      return state === "on" || state === "off" ? state === "off" : null;
    }

    _pause() {
      if (this._unavailable()) return;
      const paused = this._paused();
      if (paused === null) return;
      this._ppIcon.setAttribute("icon", paused ? "mdi:pause" : "mdi:play");
      const lamp = this._lamp;
      const done = lamp
        ? this._hass.callWS({ type: `${DOMAIN}/set_playing`, zone_id: this._config.zone_id, entity_id: lamp, playing: paused })
        : this._hass.callService("switch", paused ? "turn_on" : "turn_off", {}, { entity_id: this._config.dynamic_switch });
      catchToast(done, (err) => {
        if (lamp && isDeliveryError(err)) markLightUnresponsive(this._hass, lamp, { report: false });
        else this._update();
      });
    }

    _press() {
      if (!this._hass || this.hasAttribute("editing") || this._unavailable()) return;
      const lamp = this._lamp;
      const members = Array.isArray(this._config.member_entities) ? this._config.member_entities : null;
      const singleTarget = lamp || (members?.length === 1 ? members[0] : null);
      const key = lamp || String(this._config.zone_id ?? this._config.select_entity_id ?? "");
      const last = pickedTiles.get(key);
      if (last && last !== this) {
        last._settle(false);
        last._update();
      }
      this._pickedKey = key;
      pickedTiles.set(key, this);
      clearTimeout(this._picked);
      const token = (this._pickedToken = {});
      this._picked = setTimeout(() => { this._settle(); this._update(); }, PENDING_MS);
      const call = lamp
        ? this._hass.callWS({
          type: `${DOMAIN}/start_lamp_scene`,
          zone_id: this._config.zone_id,
          entity_id: lamp,
          scene_key: this._scene.key,
        })
        : this._scene.scene_entity_id
          ? this._hass.callService("scene", "turn_on", {}, { entity_id: this._scene.scene_entity_id })
          : this._config.select_entity_id
            ? this._hass.callService("select", "select_option", { option: this._scene.name }, { entity_id: this._config.select_entity_id })
            : null;
      if (call) {
        catchToast(call, (err) => {
          if (this._pickedToken === token) this._settle();
          if (singleTarget && isDeliveryError(err)) {
            markLightUnresponsive(this._hass, singleTarget, { report: false });
          } else {
            this._update();
          }
        });
      }
      this._update();
      refreshBars(key);
    }

    _settle(notify = true) {
      clearTimeout(this._picked);
      this._picked = null;
      this._pickedToken = null;
      const key = this._pickedKey;
      if (key && pickedTiles.get(key) === this) {
        pickedTiles.delete(key);
        if (notify) refreshBars(key);
      }
    }

    disconnectedCallback() {
      queueMicrotask(() => {
        if (!this.isConnected) {
          sceneTiles.delete(this);
          this._settle();
        }
      });
    }

    _update() {
      if (!this._card) return;
      this._syncImage();
      const rgbs = sceneColours(this._scene, this._config.zone_id);
      const raw = this._scene.kind === "effect";
      const bri = sceneBri(this._scene);
      const colourKey = JSON.stringify([rgbs || null, raw, bri]);
      if (colourKey !== this._colours) {
        this._colours = colourKey;
        for (const [name, value] of Object.entries(sceneLook(rgbs, { raw, bri }))) this._card.style.setProperty(name, value);
      }
      if (!this._hass) return;
      const unavailable = this._unavailable();
      if (unavailable) this._settle();
      const actual = this._marked();
      if (actual) this._settle();
      const marked = !unavailable && (actual || Boolean(this._picked));
      this._card.classList.toggle("run", marked);
      this._card.classList.toggle("unavailable", unavailable);
      // A 24hr scene shows its current step under the name.
      let step = "";
      if (this._scene.kind === "smart") {
        const slot = shared.data?.smart_slots?.[String(this._config.zone_id ?? "")]?.[this._scene.key];
        const id = this._config.select_entity_id;
        const st = id && this._hass.states[id];
        step = slot ? slot.slot_label || "" : (actual && st?.attributes?.smart_scene_slot) || this._scene.slot_label || "";
      }
      this._nowEl.textContent = step;
      this._card.classList.toggle("step", Boolean(step));
      const paused = unavailable ? null : this._paused();
      this._card.classList.toggle("dyn", paused !== null);
      if (this._pp) this._pp.disabled = unavailable;
      if (paused !== null) {
        const label = paused ? "Play" : "Pause";
        this._ppIcon.setAttribute("icon", paused ? "mdi:play" : "mdi:pause");
        this._pp.setAttribute("aria-label", label);
        this._pp.title = label;
      }
      this._main.disabled = unavailable && !this.hasAttribute("editing");
      this._main.setAttribute("aria-pressed", String(marked));
      this._main.title = unavailable
        ? `${this._scene.name} (unavailable)`
        : marked
          ? `${this._scene.name} (current)`
          : this._scene.name;
    }
  }

  // ---- Drag to reorder -----------------------------------------------------

  const under = (el, x, y) => {
    const r = el.getBoundingClientRect();
    return x >= r.left && x < r.right && y >= r.top && y < r.bottom;
  };

  /**
   * Wires pointer and keyboard reordering on `list` using rectangle hit-testing.
   * Supports optional drag `handle` selector, horizontal edge `autoScroll`, and `onDrop`.
   */
  function sortable(list, items, active, moved, { handle = null, autoScroll = false, onDrop = null } = {}) {
    let drag = null;
    const cancel = () => {
      if (!drag) return;
      const { el, timer, raf } = drag;
      drag = null;
      clearTimeout(timer);
      cancelAnimationFrame(raf);
      el.classList.remove("dragging");
      el.style.transform = "";
    };
    const hover = () => {
      const all = items();
      const over = all.find((item) => item !== drag.el && under(item, drag.x, drag.y));
      if (over) over[all.indexOf(over) > all.indexOf(drag.el) ? "after" : "before"](drag.el);
      follow();
    };
    const edge = () => {
      if (!drag?.dragging || list.isConnected === false) {
        cancel();
        return;
      }
      const r = list.getBoundingClientRect();
      const d = drag.x > r.right - 56 ? 1 : drag.x < r.left + 56 ? -1 : 0;
      if (d) {
        list.scrollLeft += d * 9;
        hover();
      }
      drag.raf = requestAnimationFrame(edge);
    };
    const ids = () => items().map((el) => el.dataset.id);
    const follow = () => {
      const { el, grab, x, y } = drag;
      el.style.transform = "";
      const at = el.getBoundingClientRect();
      el.style.transform = `translate(${x - grab.x - at.left}px, ${y - grab.y - at.top}px)`;
    };
    const pickUp = () => {
      if (!drag || list.isConnected === false) {
        cancel();
        return;
      }
      clearTimeout(drag.timer);
      drag.timer = null;
      drag.dragging = true;
      drag.el.classList.add("dragging");
      try { list.setPointerCapture(drag.pointer); } catch (err) { /* already up */ }
      follow();
      if (autoScroll) drag.raf = requestAnimationFrame(edge);
    };
    const drop = (ev) => {
      if (!drag || ev.pointerId !== drag.pointer) return;
      const { el, timer, dragging, raf, startIds } = drag;
      drag = null;
      clearTimeout(timer);
      cancelAnimationFrame(raf);
      el.classList.remove("dragging");
      el.style.transform = "";
      const after = ids();
      if (dragging && after.some((id, i) => id !== startIds[i])) moved(after);
      if (dragging) onDrop?.();
    };
    list.addEventListener("pointerdown", (ev) => {
      if (drag) return;
      const el = active() && ev.button === 0 && items().find((item) => item.contains(ev.target));
      const button = ev.target.closest("button");
      const held = handle && ev.target.closest(handle);
      if (!el || (button && button !== el && !held)) return;
      const touch = ev.pointerType === "touch";
      if (handle && touch && !held) return;
      const at = el.getBoundingClientRect();
      drag = {
        el, pointer: ev.pointerId, x: ev.clientX, y: ev.clientY, from: [ev.clientX, ev.clientY],
        grab: { x: ev.clientX - at.left, y: ev.clientY - at.top }, dragging: false, startIds: ids(),
        timer: touch && !handle ? setTimeout(pickUp, PICK_UP_MS) : null,
      };
    });
    list.addEventListener("pointermove", (ev) => {
      if (!drag || ev.pointerId !== drag.pointer) return;
      drag.x = ev.clientX;
      drag.y = ev.clientY;
      if (!drag.dragging) {
        if (Math.hypot(drag.x - drag.from[0], drag.y - drag.from[1]) < 6) return;
        if (drag.timer) return drop(ev);
        pickUp();
      }
      hover();
    });
    list.addEventListener("pointerup", drop);
    list.addEventListener("pointercancel", drop);
    list.addEventListener("contextmenu", (ev) => { if (active()) ev.preventDefault(); });
    list.addEventListener("keydown", (ev) => {
      const step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[ev.key];
      const all = items();
      const from = all.indexOf(ev.target);
      if (!active() || !step || from < 0) return;
      ev.preventDefault();
      const to = all[from + step];
      if (!to) return;
      to[step > 0 ? "after" : "before"](ev.target);
      moved(ids());
      ev.target.focus();
    });
    const hold = (ev) => { if (drag?.dragging) ev.preventDefault(); };
    let holding = false;
    return {
      isDragging() {
        return Boolean(drag?.dragging);
      },
      sync() {
        if (active() === holding) return;
        holding = active();
        if (holding) list.addEventListener("touchmove", hold, { passive: false });
        else list.removeEventListener("touchmove", hold);
      },
      destroy() {
        cancel();
        if (holding) {
          holding = false;
          list.removeEventListener("touchmove", hold);
        }
      },
    };
  }

  // ---- Shared settings -----------------------------------------------------

  // Shared across every dashboard via `scenic_zha/subscribe`:
  //   layouts:                { "<zone_id>": { order: [...] } }
  //   room_order:             [ "<zone_id>", ... ]
  //   smart_slots:            { "<zone_id>": { "<smart_key>": { slot_key, slot_label, rgb_colors } } }
  //   zone_scenes:            { "<zone_id>": [ { key, kind, name, icon, ... }, ... ] }
  //   lamp_scenes:            { "<entity_id>": { ... } }
  //   lamp_effects:           { "<entity_id>": string }
  //   switches:               [ { entity_id, name, kind, zone_ids: [...], scenes: [...], config_id? }, ... ]
  //   room_automations:       [ { entity_id, helpers: [...], zone_ids: [...], config_id? }, ... ]
  //   automation_order: [entity_id, ...]
  //   zone_accessory_orders:  { "<zone_id>": [entity_id, ...] }
  //   config_revision:        number
  const shared = { data: null, cards: new Set(), listeners: new Set(), connection: null, onReady: null, unsub: null, generation: 0, retry: null, onWake: null };

  function clearSharedWake() {
    if (!shared.onWake) return;
    if (typeof window !== "undefined") window.removeEventListener?.("online", shared.onWake);
    if (typeof document !== "undefined") document.removeEventListener?.("visibilitychange", shared.onWake);
    shared.onWake = null;
  }

  function notifySharedCards() {
    for (const c of [...shared.cards]) {
      c._sharedChanged();
    }
  }

  // Stops listening: a subscription still on its way unsubscribes itself (its generation is old).
  function dropShared() {
    clearTimeout(shared.retry);
    clearSharedWake();
    shared.generation += 1;
    if (shared.onReady) shared.connection?.removeEventListener?.("ready", shared.onReady);
    if (shared.unsub) Promise.resolve().then(shared.unsub).catch(() => {});
    Object.assign(shared, { connection: null, onReady: null, unsub: null });
  }

  function ensureSharedConnection(hass) {
    if (!hass?.connection || shared.connection === hass.connection) return;
    dropShared();
    shared.connection = hass.connection;
    shared.onReady = () => { shared.unsub = null; subscribeShared(hass.connection); };
    subscribeShared(hass.connection);
    hass.connection.addEventListener?.("ready", shared.onReady);
  }

  /**
   * Registers `card` for live `scenic_zha/subscribe` updates, ensuring the shared
   * websocket subscription is active and delivering cached data immediately if present.
   */
  function watchShared(hass, card) {
    shared.cards.add(card);
    if (shared.data) card._sharedChanged();
    ensureSharedConnection(hass);
  }

  // The last card gone (and not just moved: that reconnects it at once), stop listening;
  // the next card to come subscribes afresh.
  function unwatchShared(card) {
    shared.cards.delete(card);
    Promise.resolve().then(() => {
      if (shared.cards.size || !shared.connection) return;
      dropShared();
      shared.data = null;
    });
  }

  function subscribeShared(connection, tries = 0) {
    clearTimeout(shared.retry);
    clearSharedWake();
    const generation = ++shared.generation;
    const current = () => generation === shared.generation;
    connection.subscribeMessage((data) => {
      if (!current()) return;
      const prev = shared.data;
      shared.data = data;
      reconcileUnresponsive(prev, data);
      preloadSceneImages(Object.values(data?.zone_scenes || {}).flat());
      notifySharedCards();
      checkRooms();
      for (const fn of [...shared.listeners]) fn(data);
    }, { type: `${DOMAIN}/subscribe` }, { resubscribe: false }).then(
      (unsubscribe) => {
        if (!current()) Promise.resolve().then(unsubscribe).catch(() => {});
        else shared.unsub = unsubscribe;
      },
      () => {
        if (!current()) return;
        if (tries < SHARED_TRIES) {
          shared.retry = setTimeout(() => subscribeShared(connection, tries + 1), SHARED_RETRY_S * 1000);
          return;
        }
        const wake = (ev) => {
          if (ev?.type === "visibilitychange" && typeof document !== "undefined" && document.visibilityState !== "visible") return;
          clearSharedWake();
          if (current() && shared.cards.size && shared.connection === connection) {
            subscribeShared(connection, 0);
          }
        };
        shared.onWake = wake;
        if (typeof window !== "undefined") window.addEventListener?.("online", wake);
        if (typeof document !== "undefined") document.addEventListener?.("visibilitychange", wake);
      },
    );
  }

  /**
   * Optimistically mutates a cloned `shared.data` snapshot via `apply` and sends a
   * websocket command, rolling back only if no newer mutation or push replaced it.
   */
  function changeShared(hass, { type, ...message }, apply) {
    const prev = shared.data;
    const next = prev && structuredClone(prev);
    if (next) {
      apply(next);
      shared.data = next;
      notifySharedCards();
    }
    hass.callWS({ type: `${DOMAIN}/${type}`, ...message }).catch((err) => {
      if (next && shared.data === next) {
        shared.data = prev;
        notifySharedCards();
      }
      toast(`Couldn't save that: ${errorText(err)}`);
    });
  }

  function waitForZoneScene(zoneId, sceneKey, timeoutMs = 1500) {
    const id = String(zoneId);
    const findMatch = (data) => {
      const list = data?.zone_scenes?.[id];
      return Array.isArray(list) ? list.find((s) => s.key === sceneKey && s.scene_entity_id) || null : null;
    };
    const existing = findMatch(shared.data);
    if (existing) return Promise.resolve(existing);
    if (!shared.connection) return Promise.resolve(null);
    return new Promise((resolve) => {
      let done = false;
      let timer = null;
      const onUpdate = (data) => {
        const match = findMatch(data);
        if (match) finish(match);
      };
      const finish = (value) => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        shared.listeners.delete(onUpdate);
        resolve(value);
      };
      shared.listeners.add(onUpdate);
      timer = setTimeout(() => finish(null), timeoutMs);
    });
  }

  const ERROR_MESSAGES = {
    name_taken: "A scene with that name already exists",
    too_many: "Scene limit reached. Delete one first.",
    scene_in_use: "This scene is in use",
    unknown_scene: "One of those scenes is no longer available",
    unauthorized: "You can't edit these scenes",
    not_found: "Room or scene not found",
    not_loaded: "Scenic-ZHA isn't loaded right now",
  };
  const errorText = (err) => err?.message || ERROR_MESSAGES[err?.code] || err?.code || String(err);

  function toast(message) {
    document.querySelector("home-assistant")?.dispatchEvent(
      new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }),
    );
  }

  function catchToast(promise, onErr) {
    return Promise.resolve(promise).catch((err) => {
      onErr?.(err);
      toast(errorText(err));
    });
  }

  function setScenes(hass, zoneId, scenes) {
    changeShared(hass, { type: "set_scenes", zone_id: zoneId, scenes }, (data) => {
      data.layouts = data.layouts || {};
      if (scenes) data.layouts[zoneId] = scenes;
      else delete data.layouts[zoneId];
    });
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

  function sceneOrder(all, saved, fallback) {
    const s = saved || fallback || defaultSceneOrder(all);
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

  // Desktop-only scroll arrows in horizontal strip headers.
  const SNAV_CSS = `
    .snav { display: none; align-items: center; gap: 4px; }
    @media (hover: hover) and (pointer: fine) {
      .snav:not([hidden]) { display: inline-flex; }
    }
    .sbtn { width: 26px; height: 26px; padding: 0; border: 0; border-radius: 50%; display: grid; place-items: center;
            --mdc-icon-size: 18px; cursor: pointer; color: var(--secondary-text-color);
            background: var(--sbtn-bg, var(--tt-card)); box-shadow: 0 0 0 1px var(--divider-color), 0 1px 2px rgba(0, 0, 0, 0.08);
            -webkit-tap-highlight-color: transparent; transition: color 120ms, opacity 120ms, translate 80ms, box-shadow 120ms; }
    .sbtn:hover:not(:disabled) { color: var(--primary-color); box-shadow: 0 0 0 1px color-mix(in srgb, var(--primary-color) 45%, var(--divider-color)), 0 1px 2px rgba(0, 0, 0, 0.12); }
    .sbtn:active:not(:disabled) { translate: 0 1px; box-shadow: 0 0 0 1px var(--divider-color), inset 0 1px 2px rgba(0, 0, 0, 0.2); }
    .sbtn:disabled { opacity: 0.32; cursor: default; box-shadow: 0 0 0 1px var(--divider-color); }
    .sbtn:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
    @media (prefers-reduced-motion: reduce) { .sbtn { transition: none; } }`;

  const CHIP_CSS = `
    .chip { flex: none; min-height: var(--chip-h, 34px); padding: var(--chip-pad, 5px 14px); border-radius: var(--chip-r, 17px);
            font: inherit; font-size: 13px; font-weight: var(--chip-w, 500); color: var(--primary-text-color);
            background: none; border: 1px solid var(--divider-color); cursor: pointer; }
    .chip[aria-pressed="true"] { color: var(--primary-color); border-color: var(--primary-color);
                                 background: var(--chip-on-bg, color-mix(in srgb, var(--primary-color) 10%, transparent)); }`;

  const STRIP_CSS = `
    .strip { position: relative; display: grid; grid-auto-flow: column; grid-template-rows: repeat(var(--rows, 1), var(--rh, 120px));
             grid-auto-columns: var(--cw, 108px); gap: 10px; overflow-x: auto; overflow-y: hidden; margin: 0 calc(-1 * var(--pad));
             padding: 6px var(--pad) 10px; scrollbar-width: none; overscroll-behavior-x: contain; user-select: none; -webkit-user-select: none; }
    .strip::-webkit-scrollbar { display: none; }
    .strip.scrolls { cursor: grab; }
    .strip > * { min-width: 0; }
    .strip > .dragging { z-index: 5; }
    /* Manage: small round buttons sitting on the tile, in the card's colour. */
    .eb { position: absolute; z-index: 5; width: 28px; height: 28px; padding: 0; border: 0; border-radius: 50%; display: grid;
          place-items: center; --mdc-icon-size: 16px; cursor: pointer;
          background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color);
          box-shadow: 0 0 0 1px var(--divider-color), 0 1px 2px rgba(0, 0, 0, 0.14);
          -webkit-tap-highlight-color: transparent; transition: translate 80ms, box-shadow 120ms; }
    .eb:active { translate: 0 1px; box-shadow: 0 0 0 1px var(--divider-color), inset 0 1px 2px rgba(0, 0, 0, 0.2); }
    .rm { top: 5px; right: 5px; }
    .eb.pen { right: 5px; bottom: 5px; }
    .eb::before { content: ""; position: absolute; inset: -8px; border-radius: 50%; }
    .handle { position: absolute; z-index: 4; left: 7px; bottom: 7px; width: 24px; height: 24px; display: grid;
              place-items: center; color: var(--primary-text-color); opacity: 0.55; cursor: grab; }
    .handle svg { display: block; width: 16px; height: 16px; }
    .strip > .dragging .handle { cursor: grabbing; }
    .strip { -webkit-tap-highlight-color: transparent; }
    ${SNAV_CSS}`;

  // Desktop-only left/right arrows mounted in a section header slot for an overflowing strip.
  function attachScrollButtons(el, slot, label) {
    const nav = mk("div", { className: "snav", hidden: true });
    const makeBtn = (icon, dir, verb) => {
      const btn = mk("button", { type: "button", className: "sbtn", title: `Scroll ${verb}` }, haIcon(`mdi:${icon}`));
      btn.setAttribute("aria-label", `Scroll ${label} ${verb}`);
      btn.addEventListener("click", () => scrollByDir(dir));
      return btn;
    };
    const sync = () => {
      const max = Math.max(0, el.scrollWidth - el.clientWidth);
      const overflows = max > 2;
      nav.hidden = !overflows;
      prev.disabled = !overflows || el.scrollLeft <= 1;
      next.disabled = !overflows || el.scrollLeft >= max - 1;
    };
    let raf = null;
    const scheduleSync = () => {
      sync();
      if (typeof requestAnimationFrame !== "function" || raf !== null) return;
      raf = requestAnimationFrame(() => {
        raf = null;
        sync();
      });
    };
    const scrollByDir = (dir) => {
      if (typeof cancelAnimationFrame === "function") cancelAnimationFrame(el._glide);
      const max = Math.max(0, el.scrollWidth - el.clientWidth);
      const step = Math.max(120, Math.round(el.clientWidth * 0.8));
      const target = Math.max(0, Math.min(max, el.scrollLeft + dir * step));
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      if (typeof el.scrollTo === "function") {
        el.scrollTo({ left: target, behavior: reduced ? "auto" : "smooth" });
      } else {
        el.scrollLeft = target;
      }
      sync();
    };
    const prev = makeBtn("chevron-left", -1, "left");
    const next = makeBtn("chevron-right", 1, "right");
    nav.append(prev, next);
    slot.append(nav);
    const finePointer = typeof matchMedia !== "function" || matchMedia("(hover: hover) and (pointer: fine)").matches;
    if (finePointer) el.addEventListener("scroll", sync, { passive: true });
    el._syncScrollNav = scheduleSync;
    scheduleSync();
    return { nav, prev, next, sync: scheduleSync };
  }

  function applyEntityOrder(items, order, getId = (item) => item.entity_id) {
    if (!Array.isArray(items) || !Array.isArray(order) || !order.length) return items ? [...items] : [];
    const at = new Map(order.map((id, i) => [String(id), i]));
    return [...items].sort((a, b) => (at.get(String(getId(a))) ?? order.length) - (at.get(String(getId(b))) ?? order.length));
  }

  function makeGripHandle(title = "Hold and drag to move") {
    const handle = mk("span", { className: "handle", title });
    handle.setAttribute("aria-hidden", "true");
    handle.innerHTML = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="9" cy="6" r="1.7"/><circle cx="15" cy="6" r="1.7"/><circle cx="9" cy="12" r="1.7"/><circle cx="15" cy="12" r="1.7"/><circle cx="9" cy="18" r="1.7"/><circle cx="15" cy="18" r="1.7"/></svg>`;
    return handle;
  }

  // One room's (or one lamp's) scenes as tiles in a free-scrolling strip.
  // `holder` makes the tile cards (`_card`) and lets go of them (`_forget`).
  class SceneStrip {
    constructor(holder, { zoneId, roomName = "", selectEntityId = null, roomLight = null, memberEntities = null, dynamicSwitch = null, target = { kind: "room" }, admin = false }) {
      Object.assign(this, { holder, zoneId: String(zoneId), roomName, selectEntityId, roomLight, memberEntities, dynamicSwitch, target, admin });
      this.tiles = [];
      this.editing = false;
      this.grid = mk("div", { className: "strip" });
      freeScroll(this.grid, { skip: () => this.editing });
      this.grid.addEventListener("scroll", () => this._memo?.map.set(this._memo.key, this.grid.scrollLeft));
      this.sorter = sortable(
        this.grid,
        () => [...this.grid.children],
        () => this.editing,
        (order) => setScenes(this.holder._hass, this.zoneId, { order }),
        { autoScroll: true, onDrop: () => { if (this._last) this.sync(...this._last); } },
      );
    }

    // Manage: each tile gets its edit/remove controls and drag grip.
    setEditing(on) {
      this.editing = on;
      this.grid.toggleAttribute("managing", on);
      this.sorter.sync();
      if (this._last) this.sync(...this._last);
    }

    destroy() {
      this.sorter.destroy();
    }

    _controls(scene) {
      const control = (cls, icon, label, fn) => {
        const el = mk("button", { type: "button", className: `eb ${cls}`, title: label }, haIcon(`mdi:${icon}`));
        el.setAttribute("aria-label", label);
        onActivate(el, fn);
        return el;
      };
      const saved = scene.kind === "saved";
      return [
        control("pen", "pencil-outline", `Change ${scene.name || scene.key}`, () => {
          const hass = this.holder._hass;
          if (!hass) return;
          openSceneEditor(hass, { zone_id: this.zoneId, name: this.roomName }, {
            scene,
            onSheet: (sheet) => this.holder._trackSheet?.(sheet),
            isAlive: () => Boolean(this.holder.isConnected),
          });
        }),
        control("rm", "close", `${saved ? "Delete" : "Remove"} ${scene.name}`, async () => {
          const hass = this.holder._hass;
          if (!hass) return;
          const ask = saved ? `Delete ${scene.name}?` : `Remove ${scene.name} from ${this.roomName}?`;
          if (!(await confirmAction(ask, saved ? "Delete" : "Remove"))) return;
          // A saved scene belongs to this room alone, so it is deleted; the others leave the room.
          catchToast(hass.callWS(saved
            ? { type: `${DOMAIN}/delete_captured_scene`, zone_id: this.zoneId, scene_key: scene.key }
            : { type: `${DOMAIN}/set_zone_scenes`, zone_id: this.zoneId, scenes: roomSceneKeys(this.zoneId).filter((key) => key !== scene.key) },
          ));
        }),
        makeGripHandle(),
      ];
    }

    // How many tiles show.
    get count() {
      return this.grid.children.length;
    }

    sync(zoneScenes, layout) {
      if (!Array.isArray(zoneScenes)) return;
      this._last = [zoneScenes, layout];
      if (this.sorter.isDragging()) return;
      const incoming = new Set(zoneScenes.map((s) => s.key));
      for (const tile of this.tiles.filter((t) => !incoming.has(t.id))) this.holder._forget(tile.card);
      const known = new Map(this.tiles.map((t) => [t.id, t]));
      this.tiles = zoneScenes.map((scene) => {
        const config = {
          type: "custom:scenic-zha-scene-tile",
          zone_id: this.zoneId,
          scene,
          select_entity_id: this.selectEntityId,
          room_light: this.roomLight,
          ...(Array.isArray(this.memberEntities) && this.memberEntities.length ? { member_entities: this.memberEntities } : {}),
          dynamic_switch: this.dynamicSwitch,
          target: this.target,
        };
        const tile = known.get(scene.key);
        const sceneJson = JSON.stringify(scene);
        if (!tile) {
          const card = this.holder._card(config);
          card.dataset.id = scene.key;
          return { id: scene.key, config, sceneJson, card, controls: null };
        }
        if (sceneJson !== tile.sceneJson) {
          tile.config = config;
          tile.sceneJson = sceneJson;
          tile.card.setConfig(config);
          tile.controls = null;
        }
        return tile;
      });
      const { order } = sceneOrder(this.tiles.map((t) => t.id), layout);
      const cards = new Map(this.tiles.map((t) => [t.id, t.card]));
      for (const tile of this.tiles) {
        const { card } = tile;
        const wasEditing = card.hasAttribute("editing");
        card.toggleAttribute("editing", this.editing);
        if (wasEditing !== this.editing) card.refreshShared?.();
        if (this.editing) {
          if (!tile.controls) tile.controls = this._controls(card.scene);
          const ctrls = tile.controls;
          if (card.children.length !== ctrls.length || ctrls.some((el, i) => card.children[i] !== el)) {
            card.replaceChildren(...ctrls);
          }
        } else if (card.children.length) {
          card.replaceChildren();
        }
      }
      const shown = order.map((id) => cards.get(id));
      if (shown.length !== this.count || shown.some((el, i) => el !== this.grid.children[i])) {
        this.grid.replaceChildren(...shown);
      }
      this.size();
    }

    // Tile size from the width the strip shows; rows capped at 2 (Hue-style).
    size(width = this._width) {
      if (!(width > 0)) return;
      this._width = width;
      const n = this.count;
      const rows = stripRows(n);
      const { cw, rh } = stripSizes(width);
      this.grid.style.setProperty("--rows", rows);
      this.grid.style.setProperty("--cw", `${cw}px`);
      this.grid.style.setProperty("--rh", `${rh}px`);
      this.grid.classList.toggle("scrolls", Math.ceil(n / rows) > 3);
      if (this._memo && !this._restored) this._restore();
      this.grid._syncScrollNav?.();
    }

    // The first time a strip shows, the running scene is scrolled into view;
    // after that it keeps its place (in `map`, under `key`).
    restoreScroll(map, key) {
      this._memo = { map, key };
      this._restored = false;
      if (this._width) this._restore();
    }

    _restore() {
      const { grid } = this;
      if (!grid.isConnected) return;
      const { map, key } = this._memo;
      this._restored = true;
      if (map.has(key)) {
        grid.scrollLeft = map.get(key);
        return;
      }
      const run = [...grid.children].find((card) => card._marked?.());
      if (run && run.offsetLeft + run.offsetWidth > grid.clientWidth) grid.scrollLeft = run.offsetLeft - grid.firstElementChild.offsetLeft;
      map.set(key, grid.scrollLeft);
      grid._syncScrollNav?.();
    }
  }

  // ---- Routines (automations and scripts) ----------------------------------

  // Opens an automation or script in Home Assistant's own editor.
  function openHaEditor(domain, configId) {
    const safeDomain = domain === "script" ? "script" : "automation";
    navigateHa(`/config/${safeDomain}/edit/${encodeURIComponent(String(configId))}`);
  }

  function entityDomain(entityId) {
    if (typeof entityId !== "string") return "";
    const dot = entityId.indexOf(".");
    return dot > 0 ? entityId.slice(0, dot) : "";
  }

  const BLUEPRINT_ICONS = {
    wake_up: "mdi:weather-sunset-up",
    evening_lights: "mdi:weather-sunset",
    bedtime: "mdi:weather-night",
    nightlight: "mdi:weather-night",
    coming_home: "mdi:home-import-outline",
    leaving_home: "mdi:home-export-outline",
    away: "mdi:shield-home-outline",
  };
  const WEEKDAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
  const WEEKDAY_LABELS = { mon: "Mon", tue: "Tue", wed: "Wed", thu: "Thu", fri: "Fri", sat: "Sat", sun: "Sun" };
  const _clockFmtCache = new Map();

  function automationIcon(entityId, state, summary = null) {
    const custom = state?.attributes?.icon;
    if (typeof custom === "string" && custom.trim()) return custom.trim();
    if (summary?.kind && BLUEPRINT_ICONS[summary.kind]) return BLUEPRINT_ICONS[summary.kind];
    const haystack = `${entityId || ""} ${state?.attributes?.friendly_name || ""}`.toLowerCase();
    if (haystack.includes("wake")) return "mdi:weather-sunset-up";
    if (haystack.includes("evening") || haystack.includes("sunset")) return "mdi:weather-sunset";
    if (haystack.includes("night") || haystack.includes("bed")) return "mdi:weather-night";
    if (haystack.includes("coming") || haystack.includes("arriv")) return "mdi:home-import-outline";
    if (haystack.includes("leav")) return "mdi:home-export-outline";
    if (haystack.includes("away")) return "mdi:shield-home-outline";
    if (haystack.includes("dial")) return "mdi:knob";
    if (haystack.includes("dimmer") || haystack.includes("switch")) return "mdi:light-switch";
    return entityDomain(entityId) === "script" ? "mdi:script-text-outline" : "mdi:robot-outline";
  }

  function mergeAutomationOrder(current, subset, baseline = []) {
    const cleaned = [...new Set((Array.isArray(subset) ? subset : []).filter((id) => typeof id === "string" && id))];
    if (!cleaned.length) return [];
    const seeded = [...new Set([...(Array.isArray(current) ? current : []), ...(Array.isArray(baseline) ? baseline : []), ...cleaned])];
    const subsetSet = new Set(cleaned);
    let idx = 0;
    return seeded.map((id) => (subsetSet.has(id) ? cleaned[idx++] : id));
  }

  function formatClockTime(hhmm, hass = null) {
    const m = typeof hhmm === "string" ? hhmm.match(/^(\d{2}):(\d{2})$/) : null;
    if (!m) return "";
    const hour = Number(m[1]);
    const minute = Number(m[2]);
    if (hour > 23 || minute > 59) return "";
    const lang = hass?.locale?.language || undefined;
    const tf = hass?.locale?.time_format || "";
    const hour12 = tf === "12" ? true : tf === "24" ? false : undefined;
    const cacheKey = `${lang || ""}|${tf}`;
    try {
      let fmt = _clockFmtCache.get(cacheKey);
      if (!fmt) {
        const opts = { hour: hour12 === false ? "2-digit" : "numeric", minute: "2-digit", timeZone: "UTC" };
        if (hour12 !== undefined) opts.hour12 = hour12;
        fmt = new Intl.DateTimeFormat(lang, opts);
        _clockFmtCache.set(cacheKey, fmt);
      }
      return fmt.format(new Date(Date.UTC(2026, 0, 1, hour, minute, 0)));
    } catch {
      return `${m[1]}:${m[2]}`;
    }
  }

  function formatSolarOffset(event, offsetSec) {
    const base = event === "sunrise" ? "Sunrise" : "Sunset";
    const totalMin = Math.round((Number(offsetSec) || 0) / 60);
    if (!totalMin) return base;
    const sign = totalMin < 0 ? "\u2212" : "+";
    const abs = Math.abs(totalMin);
    const h = Math.floor(abs / 60);
    const m = abs % 60;
    const dur = h && m ? `${h}h ${m}m` : h ? `${h}h` : `${m}m`;
    return `${base} ${sign}${dur}`;
  }

  function formatWeekdays(days) {
    const set = new Set((Array.isArray(days) ? days : []).filter((d) => WEEKDAY_LABELS[d]));
    const idxs = WEEKDAY_ORDER.map((d, i) => (set.has(d) ? i : -1)).filter((i) => i >= 0);
    if (!idxs.length) return "No days";
    if (idxs.length === 7) return "Every day";
    if (idxs.length === 5 && idxs.every((i, n) => i === n)) return "Weekdays";
    if (idxs.length === 2 && idxs[0] === 5 && idxs[1] === 6) return "Weekends";
    if (idxs.length >= 3) {
      const missing = [];
      for (let i = 0; i < 7; i++) if (!set.has(WEEKDAY_ORDER[i])) missing.push(i);
      // Single contiguous missing arc mod 7 means the selected days form one cyclic run (e.g. Sun–Thu).
      let gapStart = -1;
      let contiguous = true;
      for (let k = 0; k < missing.length; k++) {
        if ((missing[(k + 1) % missing.length] - missing[k] + 7) % 7 !== 1) {
          if (gapStart !== -1) contiguous = false;
          gapStart = k;
        }
      }
      if (missing.length === 1 || contiguous) {
        const lastGap = missing.length === 1 ? missing[0] : missing[gapStart];
        const start = (lastGap + 1) % 7;
        const end = (start + idxs.length - 1) % 7;
        return `${WEEKDAY_LABELS[WEEKDAY_ORDER[start]]}–${WEEKDAY_LABELS[WEEKDAY_ORDER[end]]}`;
      }
    }
    const parts = [];
    for (let i = 0; i < idxs.length; ) {
      let j = i;
      while (j + 1 < idxs.length && idxs[j + 1] === idxs[j] + 1) j++;
      if (j - i >= 2) {
        parts.push(`${WEEKDAY_LABELS[WEEKDAY_ORDER[idxs[i]]]}–${WEEKDAY_LABELS[WEEKDAY_ORDER[idxs[j]]]}`);
      } else {
        for (let k = i; k <= j; k++) parts.push(WEEKDAY_LABELS[WEEKDAY_ORDER[idxs[k]]]);
      }
      i = j + 1;
    }
    return parts.join(", ");
  }

  function summaryHelperIds(summary) {
    if (!summary || typeof summary !== "object") return [];
    const ids = [];
    for (const key of ["time", "offset_sec", "stop_time", "auto_off", "auto_off_minutes"]) {
      if (summary[key]?.helper) ids.push(summary[key].helper);
    }
    if (Array.isArray(summary.triggers)) {
      for (const trig of summary.triggers) {
        if (trig?.helper) ids.push(trig.helper);
      }
    }
    return [...new Set(ids)];
  }

  function _resolveSummaryTime(spec, states) {
    if (!spec) return "";
    if (spec.helper) {
      const live = extractTimeHHMM(states[spec.helper]?.state);
      if (live) return live;
    }
    return spec.value || "";
  }

  function _resolveSummaryBool(spec, states) {
    if (spec?.helper) {
      const st = states[spec.helper]?.state;
      if (st === "on") return true;
      if (st === "off") return false;
    }
    return Boolean(spec?.value);
  }

  function _resolveSummarySunsetOffset(spec, states) {
    if (typeof spec === "number") return spec;
    if (spec?.helper) {
      const num = parseNumState(states[spec.helper]);
      if (num != null) return -Math.max(0, num) * 60;
    }
    return Number(spec?.value) || 0;
  }

  /**
   * Formats a compact one-line schedule summary for a room routine,
   * resolving live helper overrides from `hass.states` when available.
   */
  function formatRoutineSummary(item, { hass = null, zoneId = null } = {}) {
    const s = item?.summary;
    if (!s || typeof s !== "object") return "";
    const states = hass?.states ?? {};
    const zid = zoneId == null ? null : String(zoneId);
    if (s.kind === "wake_up") {
      const t = formatClockTime(_resolveSummaryTime(s.time, states), hass);
      return t ? `${t} · ${formatWeekdays(s.weekdays)}` : formatWeekdays(s.weekdays);
    }
    if (s.kind === "bedtime") {
      const t = formatClockTime(_resolveSummaryTime(s.time, states), hass);
      return [t, formatWeekdays(s.weekdays)].filter(Boolean).join(" · ");
    }
    if (s.kind === "nightlight") {
      const sceneLabel = s.scene?.label
        ? ((zid != null && s.scene.by_zone?.[zid]) || s.scene.label)
        : "Nightlight";
      const autoOff = _resolveSummaryBool(s.auto_off, states);
      if (!autoOff) return sceneLabel;
      const liveMins = s.auto_off_minutes?.helper ? parseNumState(states[s.auto_off_minutes.helper]) : null;
      const mins = Math.max(0, Math.round(liveMins != null ? liveMins : (Number(s.auto_off_minutes?.value) || 0)));
      return mins > 0 ? `${sceneLabel} · ${mins} min` : sceneLabel;
    }
    if (s.kind === "evening_lights") {
      return `${formatSolarOffset("sunset", _resolveSummarySunsetOffset(s.offset_sec, states))} · Every day`;
    }
    if (s.kind === "coming_home") {
      return `After ${formatSolarOffset("sunset", _resolveSummarySunsetOffset(s.offset_sec, states)).toLowerCase()}`;
    }
    if (s.kind === "leaving_home") {
      return s.target_label ? `Turn off ${s.target_label}` : "Turn off lights";
    }
    if (s.kind === "away") {
      const start = formatSolarOffset("sunset", s.offset_sec);
      const stop = formatClockTime(_resolveSummaryTime(s.stop_time, states), hass);
      return stop ? `${start}–${stop}` : start;
    }
    if (s.kind === "schedule") {
      const parts = (Array.isArray(s.triggers) ? s.triggers : []).map((trig) => (
        trig.kind === "sun"
          ? formatSolarOffset(trig.event, trig.offset_sec)
          : formatClockTime(_resolveSummaryTime(trig, states), hass)
      )).filter(Boolean);
      if (!parts.length) return "";
      const dayLabel = Array.isArray(s.weekdays)
        ? formatWeekdays(s.weekdays)
        : s.workday === "on" ? "Workdays" : s.workday === "off" ? "Days off" : "Every day";
      return `${parts.join(", ")} · ${dayLabel}`;
    }
    return "";
  }

  function extractTimeHHMM(raw) {
    if (typeof raw !== "string") return "";
    const match = raw.match(/(?:^|[\sT])(\d{2}:\d{2})(?::\d{2})?/);
    return match ? match[1] : "";
  }

  function extractDateYYYYMMDD(raw) {
    if (typeof raw !== "string") return "";
    const match = raw.match(/^(\d{4}-\d{2}-\d{2})/);
    return match ? match[1] : "";
  }

  function todayYYYYMMDD() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }

  function formatLastTriggered(raw) {
    const dt = new Date(raw || NaN);
    if (Number.isNaN(dt.getTime())) return "Never";
    const diffMs = Date.now() - dt.getTime();
    if (diffMs >= 0 && diffMs < 60000) return "Just now";
    if (diffMs >= 0 && diffMs < 3600000) return `${Math.floor(diffMs / 60000)}m ago`;
    const hh = String(dt.getHours()).padStart(2, "0");
    const mm = String(dt.getMinutes()).padStart(2, "0");
    if (diffMs >= 0 && diffMs < 86400000) return `${hh}:${mm}`;
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return `${months[dt.getMonth()]} ${dt.getDate()}`;
  }

  function controlWidgetKind(entityId, state) {
    if (!state) return "missing";
    const domain = entityDomain(entityId);
    if (domain === "input_datetime") {
      const hasDate = Boolean(state.attributes?.has_date);
      const hasTime = Boolean(state.attributes?.has_time);
      if (hasDate && hasTime) return "datetime_time";
      if (hasDate && !hasTime) return "date";
      return "time";
    }
    if (domain === "time") return "time";
    if (domain === "input_number") {
      const mode = state.attributes?.mode;
      if (mode === "box") return "box";
      if (mode === "slider") return "range";
      const min = Number(state.attributes?.min ?? 0);
      const max = Number(state.attributes?.max ?? 100);
      const step = Number(state.attributes?.step ?? 1);
      if (Number.isFinite(min) && Number.isFinite(max) && Number.isFinite(step) && step > 0) {
        return (max - min) / step <= 256 ? "range" : "box";
      }
      return "box";
    }
    if (domain === "input_select") return "select";
    if (domain === "input_boolean") return "toggle";
    return "missing";
  }

  function parseNumState(st) {
    const raw = st?.state;
    const ok = raw != null && raw !== "" && raw !== "unknown" && raw !== "unavailable" && Number.isFinite(Number(raw));
    return ok ? Number(raw) : null;
  }

  function roomAutomationsFor(zoneId) {
    const zid = String(zoneId);
    const all = Array.isArray(shared.data?.room_automations) ? shared.data.room_automations : [];
    const matched = all.filter((a) => (a.zone_ids ?? []).map(String).includes(zid));
    return applyEntityOrder(matched, shared.data?.automation_order, (a) => a.entity_id);
  }

  const openRoutineSheets = new Set();

  // A tap on a routine's icon shows at once: the expected state is held until
  // Home Assistant reports it or PENDING_MS passes.
  const routinePending = new Map();

  function routineOn(entityId, state) {
    if (!state || state.state === "unavailable" || state.state === "unknown") return false;
    const actual = state.state === "on";
    const pending = routinePending.get(entityId);
    if (!pending) return actual;
    if (pending.value !== actual) return pending.value;
    clearTimeout(pending.timer);
    routinePending.delete(entityId);
    return actual;
  }

  function toggleRoutine(hass, entityId, next = null) {
    const state = hass?.states?.[entityId];
    if (!state || state.state === "unavailable" || state.state === "unknown") return false;
    const on = routineOn(entityId, state);
    const want = typeof next === "boolean" ? next : !on;
    const entry = { value: want, timer: null };
    const settle = () => {
      if (routinePending.get(entityId) !== entry) return;
      clearTimeout(entry.timer);
      routinePending.delete(entityId);
      notifySharedCards();
    };
    clearTimeout(routinePending.get(entityId)?.timer);
    entry.timer = setTimeout(settle, PENDING_MS);
    routinePending.set(entityId, entry);
    notifySharedCards();
    catchToast(hass.callService("automation", want ? "turn_on" : "turn_off", {}, { entity_id: entityId }), settle);
    return true;
  }

  function runRoutine(hass, entityId) {
    if (!hass || !entityId) return;
    const isScript = entityDomain(entityId) === "script";
    const call = isScript
      ? hass.callService("script", "turn_on", {}, { entity_id: entityId })
      : hass.callService("automation", "trigger", {}, { entity_id: entityId });
    catchToast(call);
  }

  function makeRoutineControl({ id, isScript, getHass, title = isScript ? "Run" : undefined }) {
    if (isScript) {
      const btn = mk("button", { type: "button", className: "run-btn", title }, haIcon("mdi:play"));
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (!btn.disabled) runRoutine(getHass(), id);
      });
      return btn;
    }
    const sw = makeHaSwitch("ha-sw");
    sw.addEventListener("click", (ev) => ev.stopPropagation());
    sw.addEventListener("change", () => {
      const hass = getHass();
      if (sw.disabled || !toggleRoutine(hass, id, sw.checked)) {
        sw.checked = routineOn(id, hass?.states?.[id]);
      }
    });
    return sw;
  }

  // One routine's panel: its header (native ha-switch toggles an automation while the icon
  // badge is decorative, and the pencil opens it in Home Assistant) and a card of rows:
  // its helpers, then when it last ran.
  class ScenicZhaRoutine extends ScenicZhaCard {
    _validate(config) {
      if (!config?.entity_id) throw new Error("entity_id is required");
    }

    getCardSize() {
      return 3;
    }

    set hass(hass) {
      const first = !this._hass;
      this._hass = hass;
      if (!this._config) return;
      if (first && this.isConnected) watchShared(hass, this);
      const ids = (this._watchIds = this._watchIds || this._watching());
      if (statesChanged(this, hass, ids)) this._update();
    }

    connectedCallback() {
      if (this._hass && this._config) watchShared(this._hass, this);
    }

    disconnectedCallback() {
      openRoutineSheets.delete(this);
      unwatchShared(this);
      for (const node of this._nodes?.values() ?? []) this._cleanupControlNode(node);
    }

    _item() {
      const id = this._config.entity_id;
      return (Array.isArray(shared.data?.room_automations) ? shared.data.room_automations : [])
        .find((a) => a.entity_id === id);
    }

    // Rows below the name: the helpers found in the automation or script.
    _rowIds() {
      return [...new Set(this._item()?.helpers ?? [])];
    }

    _watching() {
      return [...new Set([this._config.entity_id, ...this._rowIds(), ...summaryHelperIds(this._item()?.summary)])];
    }

    _sharedChanged() {
      if (this._config?.sheet && shared.data && !this._item()) {
        this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
        return;
      }
      this._watchIds = null;
      this._seen = null;
      this._update();
    }

    _render() {
      const id = this._config.entity_id;
      const isScript = entityDomain(id) === "script";
      const inSheet = Boolean(this._config?.sheet);
      this.toggleAttribute("sheet", inSheet);
      for (const node of this._nodes?.values() ?? []) this._cleanupControlNode(node);
      this._nodes = new Map();
      this._root.innerHTML = `
        <style>
          ${TACTILE_CSS}
          ${ICON_BADGE_CSS}
          ${RUN_BTN_CSS}
          ${HA_SW_CSS}
          :host { display: block; padding: 0 var(--scenic-zha-pad, 16px) 32px; }
          :host([sheet]) { padding: 4px 20px calc(24px + var(--safe-area-inset-bottom, 0px)); }
          [hidden] { display: none !important; }
          .top { display: flex; align-items: center; gap: 12px; height: 56px; }
          .ib { flex: none; width: 44px; height: 44px; border: 0; border-radius: 50%; background: none; cursor: pointer;
                display: grid; place-items: center; color: var(--primary-text-color); --mdc-icon-size: 24px;
                -webkit-tap-highlight-color: transparent; transition: background-color 150ms; }
          .ib:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06); }
          .ib:active { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.12); }
          .pen { margin-right: -10px; color: var(--secondary-text-color); }
          :host([sheet]) .pen { margin-right: -4px; }
          .close { margin-right: -10px; }
          .name { flex: 1; min-width: 0; font-size: 22px; font-weight: 500; line-height: 28px; letter-spacing: -0.01em; color: var(--primary-text-color);
                  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .summary { margin-top: 2px; font-size: 13px; color: var(--secondary-text-color);
                     white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .rows { margin-top: 16px; border-radius: var(--ha-card-border-radius, 12px); border: 1px solid var(--divider-color);
                  background: var(--ha-card-background, var(--card-background-color, #fff)); }
          .row { display: flex; align-items: center; gap: 12px; min-height: 56px; padding: 0 16px; font-size: 14px;
                 color: var(--primary-text-color); }
          .row + .row { border-top: 1px solid var(--divider-color); }
          .row.missing, .row.unavailable { opacity: 0.6; }
          .lb { flex: 0 1 45%; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .val { margin-left: auto; color: var(--secondary-text-color); }
          .ctrl-widget { flex: 1; min-width: 0; display: flex; align-items: center; justify-content: flex-end; gap: 8px; }
          .ctrl-time, .ctrl-date, .ctrl-number, .ctrl-select {
            font: inherit; font-size: 14px; color: var(--primary-text-color); min-height: 40px;
            background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.05);
            border: 1px solid var(--divider-color); border-radius: 10px; padding: 6px 12px; max-width: 100%; box-sizing: border-box;
          }
          /* A phone zooms the page into a field with smaller text: 16 px keeps it still. */
          @media (pointer: coarse) { .ctrl-time, .ctrl-date, .ctrl-number, .ctrl-select { font-size: 16px; } }
          .ctrl-time:focus, .ctrl-date:focus, .ctrl-number:focus, .ctrl-select:focus {
            outline: none; border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color);
          }
          .ctrl-number { width: 76px; text-align: right; font-variant-numeric: tabular-nums; }
          .ctrl-select { min-width: 110px; max-width: 180px; cursor: pointer; }
          .ctrl-select option { background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color); }
          .ctrl-range { flex: 1; min-width: 72px; height: 40px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
          input.ctrl-toggle { width: 20px; height: 20px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
          .ctrl-val, .ctrl-unit { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; font-variant-numeric: tabular-nums; flex: none; }
          .ctrl-missing { font-size: 12px; color: var(--secondary-text-color); font-style: italic; }
        </style>
        <div class="top">
          <span class="badge auto-ic"><ha-icon></ha-icon></span>
          <div class="name"></div>
          <button type="button" class="ib pen" title="Edit in Home Assistant" aria-label="Edit in Home Assistant"><ha-icon icon="mdi:pencil"></ha-icon></button>
          ${inSheet ? `<button type="button" class="ib close" aria-label="Close"><ha-icon icon="mdi:close"></ha-icon></button>` : ""}
        </div>
        <div class="summary" hidden></div>
        <div class="rows">
          <div class="row last"><span class="lb">Last ran</span><span class="val"></span></div>
        </div>`;
      const $ = (sel) => this._root.querySelector(sel);
      const pen = $(".pen");
      const ctrl = makeRoutineControl({ id, isScript, getHass: () => this._hass });
      pen.before(ctrl);
      this._el = {
        badge: $(".badge"), icon: $(".badge ha-icon"), name: $(".name"), summary: $(".summary"), ctrl, pen, rows: $(".rows"),
        last: $(".last"),
      };
      $(".close")?.addEventListener("click", () => {
        this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
      });
      this._el.pen.addEventListener("click", () => {
        const configId = this._item()?.config_id;
        if (!configId) return;
        if (inSheet) {
          this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
        }
        openHaEditor(entityDomain(id), configId);
      });
    }

    _update() {
      if (!this._el) return;
      const id = this._config.entity_id;
      const st = this._hass?.states?.[id];
      const item = this._item();
      const admin = Boolean(this._hass?.user?.is_admin);
      const unavailable = !st || st.state === "unavailable";
      const { badge, icon, name, summary, ctrl, pen, rows, last } = this._el;
      const label = st?.attributes?.friendly_name || id;
      const on = routineOn(id, st);
      icon.setAttribute("icon", automationIcon(id, st, item?.summary));
      name.textContent = label;
      const summaryText = formatRoutineSummary(item, { hass: this._hass, zoneId: this._config?.zone_id });
      if (summary) {
        summary.textContent = summaryText;
        summary.hidden = !summaryText;
      }
      badge.classList.toggle("on", on);
      ctrl.disabled = unavailable;
      if (entityDomain(id) === "script") {
        ctrl.classList.toggle("on", on);
        ctrl.setAttribute("aria-label", `Run ${label}`);
      } else {
        ctrl.checked = on;
        ctrl.setAttribute("aria-label", `Toggle ${label}`);
      }
      pen.hidden = !(admin && item?.config_id);
      last.querySelector(".val").textContent = formatLastTriggered(st?.attributes?.last_triggered);
      const rowIds = this._rowIds();
      for (const [ctrlId, node] of this._nodes) {
        if (!rowIds.includes(ctrlId)) {
          this._cleanupControlNode(node);
          this._nodes.delete(ctrlId);
        }
      }
      for (const ctrlId of rowIds) {
        let node = this._nodes.get(ctrlId);
        if (!node) this._nodes.set(ctrlId, (node = this._createControlRow(ctrlId)));
        this._updateControlRow(node, ctrlId);
      }
      const want = [
        ...rowIds.map((ctrlId) => this._nodes.get(ctrlId).row),
        last,
      ];
      if (rows.children.length !== want.length || want.some((el, i) => rows.children[i] !== el)) rows.replaceChildren(...want);
    }

    _createControlRow(ctrlId) {
      const label = mk("span", { className: "lb" });
      const widget = mk("div", { className: "ctrl-widget" });
      const row = mk("div", { className: "row" }, label, widget);
      return {
        ctrlId, row, label, widget,
        kind: null, input: null, readout: null, optionsKey: "",
        dragging: false, dragTimer: null, pendingVal: null, pendingTimer: null,
      };
    }

    _isFocused(el) {
      return Boolean(el && (document.activeElement === el || this._root?.activeElement === el));
    }

    _clearControlPending(node) {
      if (!node) return;
      if (node.pendingTimer) {
        clearTimeout(node.pendingTimer);
        node.pendingTimer = null;
      }
      node.pendingVal = null;
    }

    _setControlPending(node, ctrlId, expectedVal) {
      if (!node) return;
      this._clearControlPending(node);
      node.pendingVal = expectedVal;
      node.pendingTimer = setTimeout(() => {
        node.pendingTimer = null;
        node.pendingVal = null;
        this._syncControlValue(node, ctrlId, { force: true });
      }, PENDING_MS);
    }

    _cleanupControlNode(node) {
      if (!node) return;
      if (node.dragTimer) {
        clearTimeout(node.dragTimer);
        node.dragTimer = null;
      }
      node.dragging = false;
      this._clearControlPending(node);
    }

    _buildControlWidget(node, ctrlId, kind) {
      this._cleanupControlNode(node);
      node.kind = kind;
      node.input = null;
      node.readout = null;
      node.optionsKey = "";
      node.widget.replaceChildren();
      const domain = entityDomain(ctrlId);
      const resync = () => this._syncControlValue(node, ctrlId, { force: true });
      const blurSync = () => this._syncControlValue(node, ctrlId, { ignoreFocus: true });
      const send = (val, callFn) => {
        this._setControlPending(node, ctrlId, val);
        Promise.resolve(callFn()).catch(resync);
      };

      if (kind === "missing") {
        node.widget.appendChild(mk("span", { className: "ctrl-missing", textContent: "Missing" }));
        return;
      }

      if (kind === "time" || kind === "datetime_time") {
        const input = mk("input", { type: "time", className: "ctrl-time" });
        input.addEventListener("change", () => {
          if (!this._hass) return;
          const val = String(input.value || "").trim();
          if (!/^\d{2}:\d{2}/.test(val)) return resync();
          const hhmm = val.slice(0, 5);
          const timeStr = `${hhmm}:00`;
          send(hhmm, () => {
            if (domain === "time") {
              return this._hass.callService("time", "set_value", { time: timeStr }, { entity_id: ctrlId });
            }
            if (kind === "datetime_time") {
              const datePrefix = extractDateYYYYMMDD(this._hass.states?.[ctrlId]?.state) || todayYYYYMMDD();
              return this._hass.callService("input_datetime", "set_datetime", { datetime: `${datePrefix} ${timeStr}` }, { entity_id: ctrlId });
            }
            return this._hass.callService("input_datetime", "set_datetime", { time: timeStr }, { entity_id: ctrlId });
          });
        });
        input.addEventListener("blur", blurSync);
        node.input = input;
        node.widget.appendChild(input);
        return;
      }

      if (kind === "date") {
        const input = mk("input", { type: "date", className: "ctrl-date" });
        input.addEventListener("change", () => {
          if (!this._hass) return;
          if (!input.value) return resync();
          send(input.value, () => this._hass.callService("input_datetime", "set_datetime", { date: input.value }, { entity_id: ctrlId }));
        });
        input.addEventListener("blur", blurSync);
        node.input = input;
        node.widget.appendChild(input);
        return;
      }

      if (kind === "toggle") {
        const input = makeHaSwitch("ctrl-toggle");
        input.addEventListener("change", () => {
          if (!this._hass) return;
          send(input.checked, () => this._hass.callService(entityDomain(ctrlId), input.checked ? "turn_on" : "turn_off", {}, { entity_id: ctrlId }));
        });
        node.input = input;
        node.widget.appendChild(input);
        return;
      }

      if (kind === "range") {
        const input = mk("input", { type: "range", className: "ctrl-range" });
        const valEl = mk("span", { className: "ctrl-val" });
        const clearDragTimer = () => {
          if (node.dragTimer) {
            clearTimeout(node.dragTimer);
            node.dragTimer = null;
          }
        };
        const endDragLater = () => {
          clearDragTimer();
          node.dragTimer = setTimeout(() => {
            node.dragTimer = null;
            node.dragging = false;
            blurSync();
          }, 0);
        };
        input.addEventListener("pointerdown", () => {
          clearDragTimer();
          node.dragging = true;
        });
        input.addEventListener("pointerup", endDragLater);
        input.addEventListener("pointercancel", endDragLater);
        input.addEventListener("input", () => {
          const unit = this._hass?.states?.[ctrlId]?.attributes?.unit_of_measurement || "";
          valEl.textContent = unit ? `${input.value} ${unit}` : String(input.value);
        });
        input.addEventListener("change", () => {
          clearDragTimer();
          node.dragging = false;
          if (!this._hass) return;
          const num = Number(input.value);
          if (!Number.isFinite(num)) return resync();
          send(num, () => this._hass.callService(domain, "set_value", { value: num }, { entity_id: ctrlId }));
        });
        input.addEventListener("blur", () => {
          clearDragTimer();
          node.dragging = false;
          blurSync();
        });
        node.input = input;
        node.readout = valEl;
        node.widget.append(input, valEl);
        return;
      }

      if (kind === "box") {
        const input = mk("input", { type: "number", className: "ctrl-number" });
        const unitEl = mk("span", { className: "ctrl-unit" });
        input.addEventListener("change", () => {
          if (!this._hass) return;
          const raw = String(input.value ?? "").trim();
          if (!raw) return resync();
          const num = Number(raw);
          const attrs = this._hass.states?.[ctrlId]?.attributes || {};
          const min = attrs.min != null ? Number(attrs.min) : null;
          const max = attrs.max != null ? Number(attrs.max) : null;
          if (
            !Number.isFinite(num)
            || (min != null && Number.isFinite(min) && num < min)
            || (max != null && Number.isFinite(max) && num > max)
          ) {
            return resync();
          }
          send(num, () => this._hass.callService(domain, "set_value", { value: num }, { entity_id: ctrlId }));
        });
        input.addEventListener("blur", blurSync);
        node.input = input;
        node.readout = unitEl;
        node.widget.append(input, unitEl);
        return;
      }

      if (kind === "select") {
        const select = mk("select", { className: "ctrl-select" });
        select.addEventListener("change", () => {
          if (!this._hass) return;
          send(select.value, () => this._hass.callService(domain, "select_option", { option: select.value }, { entity_id: ctrlId }));
        });
        node.input = select;
        node.widget.appendChild(select);
      }
    }

    _syncControlValue(node, ctrlId, { force = false, ignoreFocus = false } = {}) {
      const st = this._hass?.states?.[ctrlId] || null;
      const kind = node?.kind;
      if (!st || !node?.input || !kind || kind === "missing") return;
      const unavailable = st.state === "unavailable";
      const attrs = st.attributes || {};
      if (force || unavailable || st.state === "unknown") {
        this._clearControlPending(node);
      }

      if (kind === "time" || kind === "datetime_time" || kind === "date") {
        const realVal = kind === "date" ? extractDateYYYYMMDD(st.state) : extractTimeHHMM(st.state);
        if (!force && node.pendingVal !== null) {
          if (realVal === node.pendingVal) this._clearControlPending(node);
          else return;
        }
        if (force || ignoreFocus || !this._isFocused(node.input)) {
          node.input.value = realVal;
        }
      } else if (kind === "range" || kind === "box") {
        const unit = typeof attrs.unit_of_measurement === "string" ? attrs.unit_of_measurement : "";
        const num = parseNumState(st);
        const validNum = num !== null;
        if (kind === "range") {
          if (!force && node.pendingVal !== null) {
            if (validNum && num === node.pendingVal) {
              this._clearControlPending(node);
            } else {
              if (node.readout) {
                const shown = node.dragging ? String(node.input.value) : String(node.pendingVal);
                node.readout.textContent = unit ? `${shown} ${unit}` : shown;
              }
              return;
            }
          }
          if (force || !node.dragging) {
            node.input.value = validNum ? String(num) : "";
            if (node.readout) {
              node.readout.textContent = validNum ? (unit ? `${num} ${unit}` : String(num)) : "—";
            }
          } else if (node.readout) {
            node.readout.textContent = unit ? `${node.input.value} ${unit}` : String(node.input.value);
          }
        } else {
          if (node.readout) {
            node.readout.textContent = unit;
            node.readout.hidden = !unit;
          }
          if (!force && node.pendingVal !== null) {
            if (num === node.pendingVal) this._clearControlPending(node);
            else return;
          }
          if (force || ignoreFocus || !this._isFocused(node.input)) {
            node.input.value = validNum ? String(num) : "";
          }
        }
      } else if (kind === "toggle") {
        const realVal = st.state === "on";
        if (!force && node.pendingVal !== null) {
          if (realVal === node.pendingVal) this._clearControlPending(node);
          else return;
        }
        node.input.checked = realVal;
      } else if (kind === "select") {
        const realVal = typeof st.state === "string" ? st.state : null;
        if (!force && node.pendingVal !== null) {
          if (realVal === node.pendingVal) this._clearControlPending(node);
          else return;
        }
        if (realVal !== null) {
          node.input.value = realVal;
        }
      }
    }

    _updateControlRow(node, ctrlId) {
      const st = this._hass?.states?.[ctrlId] || null;
      const missing = !st;
      const unavailable = !missing && st.state === "unavailable";
      const label = st?.attributes?.friendly_name || ctrlId;
      node.label.textContent = label;
      node.label.title = label;
      node.row.classList.toggle("missing", missing);
      node.row.classList.toggle("unavailable", unavailable);

      const kind = controlWidgetKind(ctrlId, st);
      if (node.kind !== kind) this._buildControlWidget(node, ctrlId, kind);
      if (kind === "missing" || !node.input) return;

      node.input.disabled = unavailable;
      node.input.setAttribute("aria-label", label);
      const attrs = st.attributes || {};

      if (kind === "range" || kind === "box") {
        const min = attrs.min != null ? attrs.min : 0;
        const max = attrs.max != null ? attrs.max : 100;
        const step = attrs.step != null ? attrs.step : 1;
        node.input.min = String(min);
        node.input.max = String(max);
        node.input.step = String(step);
      } else if (kind === "select") {
        const options = Array.isArray(attrs.options) ? attrs.options.map((o) => String(o)) : [];
        const optionsKey = JSON.stringify(options);
        if (node.optionsKey !== optionsKey) {
          node.optionsKey = optionsKey;
          node.input.replaceChildren(...options.map((opt) => mk("option", { value: opt, textContent: opt })));
        }
      }
      this._syncControlValue(node, ctrlId);
    }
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

  const CT_MIN_KELVIN = 2000;
  const CT_MAX_KELVIN = 6500;
  const CT_HARD_MIN_KELVIN = 1000;
  const CT_HARD_MAX_KELVIN = 20000;

  function kelvinToRgb(kelvin) {
    const k = Math.min(CT_HARD_MAX_KELVIN, Math.max(CT_HARD_MIN_KELVIN, Number(kelvin) || 2700)) / 100;
    const r = k <= 66 ? 255 : 329.698727446 * ((k - 60) ** -0.1332047592);
    const g = k <= 66
      ? 99.4708025861 * Math.log(k) - 161.1195681661
      : 288.1221695283 * ((k - 60) ** -0.0755148492);
    const b = k >= 66
      ? 255
      : (k <= 19 ? 0 : 138.5177312231 * Math.log(k - 10) - 305.0447927307);
    return [r, g, b].map((c) => Math.max(0, Math.min(255, Math.round(c))));
  }

  function colorTempFromScene(scene) {
    const raw = scene?.color_temperature;
    if (!raw || typeof raw !== "object") return null;
    let kelvin = Number(raw.kelvin);
    if ((!Number.isFinite(kelvin) || kelvin <= 0) && Number.isFinite(Number(raw.mirek)) && Number(raw.mirek) > 0) {
      kelvin = 1_000_000 / Number(raw.mirek);
    }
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

  // ---- Sheets & confirmations ----------------------------------------------

  const openSheets = new Set();

  function closeAllSheets() {
    for (const sheet of [...openSheets]) sheet.close();
  }

  const SHEET_DRAG_SKIP = 'input, textarea, select, [role="slider"], ha-slider, ha-switch, .lp-wheel, .lp-ct-disc, .handle';

  function shouldDismissSheetDrag(dy, vy, height) {
    if (!(dy > 0)) return false;
    const h = Number(height) > 0 ? Number(height) : 400;
    const threshold = Math.min(120, Math.max(48, Math.round(h * 0.28)));
    return dy >= threshold || (dy >= 24 && vy > 0.5);
  }

  // One native <dialog>: a bottom sheet at 600px wide or less, a dialog above.
  // Escape and a tap on the backdrop close it; closing removes it.
  class ScenicZhaSheet extends HTMLElement {
    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = `
        <style>
          dialog { border: none; padding: 0; width: 440px; max-width: 92vw;
                   max-height: 82vh; max-height: calc(82dvh - var(--safe-area-inset-top, 0px));
                   flex-direction: column;
                   overflow: hidden; overscroll-behavior-y: contain; box-sizing: border-box; border-radius: var(--ha-dialog-border-radius, 24px);
                   background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color);
                   font-family: var(--paper-font-body1_-_font-family, inherit); box-shadow: 0 12px 40px rgba(0, 0, 0, 0.3); }
          dialog.wide { width: 560px; max-height: 88vh; max-height: calc(88dvh - var(--safe-area-inset-top, 0px)); }
          dialog[open] { display: flex; }
          dialog::backdrop { background: rgba(0, 0, 0, var(--sheet-backdrop-alpha, 0.42)); }
          .grab { display: none; }
          .grab-pill { width: 36px; height: 4px; border-radius: 999px;
                       background: color-mix(in srgb, var(--primary-text-color) 24%, transparent); }
          dialog.settling { transition: transform 200ms cubic-bezier(0.2, 0.9, 0.3, 1); }
          dialog.dismissing { transition: transform 180ms ease-in; }
          @media (prefers-reduced-motion: reduce) { dialog.settling, dialog.dismissing { transition: none !important; } }
          @media (max-width: 600px) {
            dialog, dialog.wide { width: 100%; max-width: 100%;
                     max-height: 86vh; max-height: calc(86dvh - var(--safe-area-inset-top, 0px));
                     margin: auto 0 0; border-radius: 24px 24px 0 0; }
            dialog.wide { max-height: 92vh; max-height: calc(92dvh - var(--safe-area-inset-top, 0px)); }
            dialog.draggable .grab { display: flex; flex: none; justify-content: center; align-items: center;
                                     height: 22px; padding-top: 4px; box-sizing: border-box; touch-action: none;
                                     cursor: grab; user-select: none; -webkit-user-select: none;
                                     -webkit-tap-highlight-color: transparent; }
            dialog.draggable.dragging .grab { cursor: grabbing; }
            dialog.draggable h2 { padding-top: 8px; touch-action: none; user-select: none; -webkit-user-select: none; }
            dialog .foot { padding-bottom: calc(16px + env(safe-area-inset-bottom, 0px)); }
            .body:has(+ .foot:empty) { padding-bottom: env(safe-area-inset-bottom, 0px); }
          }
          h2 { margin: 0; padding: 22px 24px 10px; font-size: 22px; font-weight: 500; line-height: 28px; letter-spacing: -0.01em; }
          h2:empty { display: none; }
          .body { flex: 1 1 auto; min-width: 0; min-height: 0; overflow-x: hidden; overflow-y: auto; overscroll-behavior-y: contain; }
          .foot { display: flex; justify-content: flex-end; align-items: center; gap: 4px; padding: 12px 16px 16px; }
          .foot:empty { display: none; }
          .foot > button { min-height: 40px; -webkit-tap-highlight-color: transparent; }
        </style>
        <dialog aria-labelledby="title"><div class="grab" aria-hidden="true"><span class="grab-pill"></span></div><h2 id="title"></h2><div class="body"></div><div class="foot"></div></dialog>`;
      this._dialog = root.querySelector("dialog");
      this._grab = root.querySelector(".grab");
      this._title = root.querySelector("h2");
      this._body = root.querySelector(".body");
      this._beforeClose = null;
      this._closingGuard = false;
      this._dismissedByUser = false;
      this._dragDismiss = true;
      this._animating = false;
      this._dragTimer = null;
      this._onTransEnd = null;
      this._cancelHandleDrag = null;
      this._bodyDrag = null;
      this._suppressBackdropClick = false;
      this._suppressClickTimer = null;
      this._dialog.addEventListener("click", (ev) => {
        if (this._suppressBackdropClick) {
          this._suppressBackdropClick = false;
          return;
        }
        if (ev.target === this._dialog) this._attemptDismiss("backdrop");
      });
      this._dialog.addEventListener("cancel", (ev) => {
        if (this._beforeClose) {
          ev.preventDefault();
          this._attemptDismiss("escape");
        }
      });
      this._dialog.addEventListener("close", () => {
        this._cleanupDrag();
        openSheets.delete(this);
        this.dispatchEvent(new CustomEvent("close"));
        this.remove();
      });

      const onHandleDown = (ev) => {
        if (!this._isBottomSheetDragEnabled() || ev.isPrimary === false || (ev.pointerType === "mouse" && ev.button !== 0) || this._cancelHandleDrag) return;
        const drag = { id: ev.pointerId, target: ev.currentTarget, y: ev.clientY, ly: ev.clientY, lt: ev.timeStamp, vy: 0, moved: false };
        const onMove = (me) => {
          if (me.pointerId !== drag.id) return;
          if (!drag.moved) {
            if (me.clientY - drag.y <= 4) return;
            drag.moved = true;
            drag.y = Math.min(me.clientY, drag.y + 4);
            try { drag.target?.setPointerCapture?.(me.pointerId); } catch {}
          }
          const dt = me.timeStamp - drag.lt;
          if (dt > 0) {
            drag.vy = 0.7 * ((me.clientY - drag.ly) / dt) + 0.3 * drag.vy;
            drag.ly = me.clientY;
            drag.lt = me.timeStamp;
          }
          this._applyDrag(Math.max(0, me.clientY - drag.y));
        };
        const onEnd = (ee) => {
          if (ee.pointerId !== drag.id) return;
          this._cancelHandleDrag?.();
          if (!drag.moved) return;
          this._suppressNextBackdropClick();
          const dy = Math.max(0, ee.clientY - drag.y);
          const vy = ee.timeStamp - drag.lt > 100 ? 0 : drag.vy;
          this._finishDrag(dy, vy, ee.type === "pointercancel");
        };
        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", onEnd);
        window.addEventListener("pointercancel", onEnd);
        this._cancelHandleDrag = () => {
          window.removeEventListener("pointermove", onMove);
          window.removeEventListener("pointerup", onEnd);
          window.removeEventListener("pointercancel", onEnd);
          this._cancelHandleDrag = null;
          if (drag.moved) {
            try { drag.target?.releasePointerCapture?.(drag.id); } catch {}
          }
        };
      };
      this._grab.addEventListener("pointerdown", onHandleDown);
      this._title.addEventListener("pointerdown", onHandleDown);

      this._body.addEventListener("touchstart", (ev) => {
        this._bodyDrag = null;
        if (!this._isBottomSheetDragEnabled() || ev.touches.length !== 1 || this._body.scrollTop > 0) return;
        const path = ev.composedPath?.() ?? (ev.target ? [ev.target] : []);
        if (path.some((n) => n?.matches?.(SHEET_DRAG_SKIP))) return;
        for (const n of path) {
          if (n === this._body) break;
          if (typeof n?.scrollTop === "number" && n.scrollTop > 0) return;
        }
        const t = ev.touches[0];
        this._bodyDrag = { id: t.identifier, x: t.clientX, y: t.clientY, ly: t.clientY, lt: ev.timeStamp, vy: 0, state: "pending" };
      }, { passive: true });
      this._body.addEventListener("touchmove", (ev) => {
        const d = this._bodyDrag;
        if (!d || d.state === "ignored") return;
        if (ev.touches.length !== 1) {
          if (d.state === "dragging") {
            this._finishDrag(0, 0, true);
            this._bodyDrag = null;
          } else {
            d.state = "ignored";
          }
          return;
        }
        const t = [...ev.touches].find((item) => item.identifier === d.id) || ev.touches[0];
        const dx = t.clientX - d.x;
        const dy = t.clientY - d.y;
        if (d.state === "pending") {
          if (this._body.scrollTop > 0) {
            d.state = "ignored";
            return;
          }
          if (Math.hypot(dx, dy) < 8) return;
          if (dy > 0 && dy > Math.abs(dx) * 1.2) {
            d.state = "dragging";
            d.y = Math.min(t.clientY, d.y + 8);
          } else {
            d.state = "ignored";
            return;
          }
        }
        ev.preventDefault();
        const dt = ev.timeStamp - d.lt;
        if (dt > 0) {
          d.vy = 0.7 * ((t.clientY - d.ly) / dt) + 0.3 * d.vy;
          d.ly = t.clientY;
          d.lt = ev.timeStamp;
        }
        this._applyDrag(Math.max(0, t.clientY - d.y));
      }, { passive: false });
      const onBodyTouchEnd = (ev) => {
        const d = this._bodyDrag;
        if (!d) return;
        this._bodyDrag = null;
        if (d.state !== "dragging") return;
        const t = [...(ev.changedTouches || [])].find((item) => item.identifier === d.id) || { clientY: d.ly };
        const dy = Math.max(0, t.clientY - d.y);
        const vy = ev.timeStamp - d.lt > 100 ? 0 : d.vy;
        if (dy > 0) this._suppressNextBackdropClick();
        this._finishDrag(dy, vy, ev.type === "touchcancel");
      };
      this._body.addEventListener("touchend", onBodyTouchEnd, { passive: true });
      this._body.addEventListener("touchcancel", onBodyTouchEnd, { passive: true });
    }

    disconnectedCallback() {
      openSheets.delete(this);
      this._cleanupDrag();
    }

    async _attemptDismiss(reason) {
      if (!this._beforeClose) {
        this._dismissedByUser = true;
        this.close();
        return;
      }
      if (this._closingGuard) return;
      this._closingGuard = true;
      try {
        const ok = await this._beforeClose(reason);
        if (ok !== false) {
          this._dismissedByUser = true;
          this.close();
        }
      } catch (err) {
        toast(errorText(err));
      } finally {
        this._closingGuard = false;
      }
    }

    _suppressNextBackdropClick() {
      if (this._suppressClickTimer != null) clearTimeout(this._suppressClickTimer);
      this._suppressBackdropClick = true;
      this._suppressClickTimer = setTimeout(() => {
        this._suppressBackdropClick = false;
        this._suppressClickTimer = null;
      }, 0);
    }

    _isBottomSheetDragEnabled() {
      return Boolean(this._dragDismiss && this._dialog.open && !this._closingGuard && !this._animating && window.matchMedia?.("(max-width: 600px)")?.matches);
    }

    _clearTransition() {
      if (this._dragTimer != null) {
        clearTimeout(this._dragTimer);
        this._dragTimer = null;
      }
      if (this._onTransEnd) {
        this._dialog.removeEventListener?.("transitionend", this._onTransEnd);
        this._onTransEnd = null;
      }
      this._animating = false;
    }

    _resetDragStyle() {
      this._clearTransition();
      this._dialog.classList.remove("dragging", "settling", "dismissing");
      this._dialog.style.transform = "";
      this._dialog.style.removeProperty?.("--sheet-backdrop-alpha");
    }

    _applyDrag(dy) {
      const y = Math.max(0, dy);
      this._clearTransition();
      this._dialog.classList.remove("settling", "dismissing");
      this._dialog.classList.add("dragging");
      this._dialog.style.transform = `translateY(${y}px)`;
      const h = this._dialog.getBoundingClientRect?.().height || 400;
      const alpha = Math.max(0, 0.42 * (1 - y / h));
      this._dialog.style.setProperty?.("--sheet-backdrop-alpha", alpha.toFixed(3));
    }

    _runTransition(cls, transform, backdropAlpha, fallbackMs, done) {
      this._animating = true;
      this._dialog.classList.add(cls);
      this._dialog.style.transform = transform;
      if (backdropAlpha === null) this._dialog.style.removeProperty?.("--sheet-backdrop-alpha");
      else this._dialog.style.setProperty?.("--sheet-backdrop-alpha", String(backdropAlpha));
      let finished = false;
      const finish = () => {
        if (finished) return;
        finished = true;
        this._clearTransition();
        done();
      };
      this._onTransEnd = (ev) => {
        if (ev.target === this._dialog && ev.propertyName === "transform") finish();
      };
      this._dialog.addEventListener("transitionend", this._onTransEnd);
      this._dragTimer = setTimeout(finish, fallbackMs);
    }

    _finishDrag(dy, vy, cancelled) {
      this._dialog.classList.remove("dragging");
      const h = this._dialog.getBoundingClientRect?.().height || 400;
      const dismiss = !cancelled && shouldDismissSheetDrag(dy, vy, h);
      const reduced = Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
      if (!dismiss) {
        if (dy <= 0 || reduced) {
          this._resetDragStyle();
          return;
        }
        this._runTransition("settling", "translateY(0)", null, 240, () => this._resetDragStyle());
      } else if (this._beforeClose) {
        this._resetDragStyle();
        this._attemptDismiss("drag");
      } else {
        if (reduced) {
          this._resetDragStyle();
          this._attemptDismiss("drag");
          return;
        }
        this._runTransition("dismissing", "translateY(100%)", "0", 220, () => {
          this._resetDragStyle();
          this._attemptDismiss("drag");
        });
      }
    }

    _cleanupDrag() {
      this._cancelHandleDrag?.();
      this._bodyDrag = null;
      if (this._suppressClickTimer != null) {
        clearTimeout(this._suppressClickTimer);
        this._suppressClickTimer = null;
      }
      this._suppressBackdropClick = false;
      this._resetDragStyle();
    }

    setWide(on) {
      this._dialog.classList.toggle("wide", Boolean(on));
    }

    open({ title = "", label = "", body = null, footer = null, wide = false, beforeClose = null, dragDismiss = true }) {
      const root = this.shadowRoot;
      this._beforeClose = beforeClose;
      this._dragDismiss = Boolean(dragDismiss);
      this._dialog.classList.toggle("draggable", this._dragDismiss);
      this.setWide(wide);
      this._title.textContent = title;
      if (!title && label) {
        this._dialog.removeAttribute("aria-labelledby");
        this._dialog.setAttribute("aria-label", label);
      } else {
        this._dialog.removeAttribute("aria-label");
        this._dialog.setAttribute("aria-labelledby", "title");
      }
      if (body) this._body.append(body);
      if (footer) root.querySelector(".foot").append(footer);
      openSheets.add(this);
      this._dialog.showModal();
    }

    close() {
      openSheets.delete(this);
      if (this._dialog.open) this._dialog.close();
      else {
        this._cleanupDrag();
        this.remove();
      }
    }
  }

  function openSheet({ title = "", label = "", body = null, footer = null, wide = false, beforeClose = null, dragDismiss = true }) {
    const sheet = document.createElement("scenic-zha-sheet");
    document.body.appendChild(sheet);
    sheet.open({ title, label, body, footer, wide, beforeClose, dragDismiss });
    return sheet;
  }

  const textButton = (label, onclick, color = "var(--primary-color)") => mk("button", {
    type: "button", textContent: label, onclick,
    style: `border: 0; background: none; font: inherit; font-weight: 500; font-size: 14px; padding: 8px 12px; border-radius: 18px;
            cursor: pointer; color: ${color};`,
  });

  function sheetFooter(buttons) {
    const frag = document.createDocumentFragment();
    frag.append(...buttons.filter(Boolean));
    return frag;
  }

  function penButton(label, onClick) {
    const btn = textButton("", onClick);
    btn.style.cssText += "margin-right: auto; display: grid; place-items: center;";
    btn.title = label;
    btn.setAttribute("aria-label", label);
    btn.append(haIcon("mdi:pencil"));
    return btn;
  }

  function chipButton(label, onClick, { pressed = null, data = null } = {}) {
    const btn = mk("button", { type: "button", className: "chip", textContent: label, onclick: onClick });
    if (data) Object.assign(btn.dataset, data);
    if (pressed != null) btn.setAttribute("aria-pressed", String(Boolean(pressed)));
    return btn;
  }

  function gallerySection(title, cards, { carousel = false } = {}) {
    const head = mk("div", { className: "sec-head" }, mk("h3", { textContent: title }));
    const wrap = mk("section", { className: "sec" }, head);
    if (carousel) {
      const slot = mk("span");
      head.append(slot);
      const strip = mk("div", { className: "gstrip" }, ...cards);
      strip.style.setProperty("--grows", gallerySectionRows(cards.length));
      const scroller = mk("div", { className: "gstrip-scroll" }, strip);
      freeScroll(scroller);
      attachScrollButtons(scroller, slot, title);
      wrap.append(scroller);
      return { wrap, strip: scroller };
    }
    wrap.append(mk("div", { className: "grid-2" }, ...cards));
    return { wrap, strip: null };
  }

  // Just the question, the action (in the destructive colour) and Cancel.
  function confirmAction(question, actionLabel) {
    return new Promise((resolve) => {
      const q = mk("p", {
        textContent: question,
        style: "margin: 0; padding: 22px 24px 6px; font-size: 16px;",
      });
      let sheet = null;
      const footer = sheetFooter([
        ["Cancel", false],
        [actionLabel, true],
      ].map(([label, answer]) => textButton(
        label,
        () => { resolve(answer); sheet.close(); },
        answer ? "var(--error-color, #db4437)" : undefined,
      )));
      sheet = openSheet({ title: "", body: q, footer, dragDismiss: false });
      sheet.addEventListener("close", () => resolve(false));
    });
  }

  // The library scenes a room offers now (saved scenes belong to the room and aren't part of the list sent).
  const roomSceneKeys = (zoneId) => (shared.data?.zone_scenes?.[zoneId] ?? []).filter((s) => s.kind !== "saved").map((s) => s.key);

  const TRIO_GRADIENTS = [
    "linear-gradient(135deg, #c9b6f0, #7a6bc4)",
    "linear-gradient(135deg, #f3c4b2, #a86c6d)",
    "linear-gradient(135deg, #f5e29f, #4c9da8)",
  ];

  function makeTrioDiscs(tag = "span") {
    const trio = mk(tag, { className: "trio" });
    for (const bg of TRIO_GRADIENTS) {
      const disc = mk("span", { className: "disc" });
      disc.style.background = bg;
      trio.append(disc);
    }
    return trio;
  }

  function smartCardSlotStops(scene, sceneByKey) {
    if (!scene || scene.kind !== "smart" || !Array.isArray(scene.slots) || scene.slots.length < 2 || !sceneByKey) {
      return [];
    }
    const lookup = (key) => (sceneByKey instanceof Map ? sceneByKey.get(key) : sceneByKey?.[key]) || null;
    const slotOrder = (slot) => {
      const rawH = slot.kind === "time"
        ? slot.hour + slot.minute / 60
        : (slot.kind === "sunrise" ? 6 : 18.5) + (slot.offset_minutes || 0) / 60;
      const modH = ((rawH % 24) + 24) % 24;
      return modH < 5 ? modH + 24 : modH;
    };
    const sorted = scene.slots
      .map((raw, idx) => ({ slot: normalizeSmartSlot(raw), idx }))
      .sort((a, b) => slotOrder(a.slot) - slotOrder(b.slot) || a.idx - b.idx)
      .map((entry) => entry.slot);
    const sampled = sorted.length <= 4
      ? sorted
      : [0, 1, 2, 3].map((i) => sorted[Math.round((i * (sorted.length - 1)) / 3)]);
    const stops = [];
    for (const slot of sampled) {
      const target = lookup(slot.scene_key);
      if (!target) continue;
      const rawColours = sceneColours(target, null);
      const colours = Array.isArray(rawColours)
        ? rawColours.map(cleanRgb).filter(Boolean)
        : [];
      if (!colours.length) continue;
      stops.push({ colours, bri: sceneBri(target) });
    }
    return stops.length >= 2 ? stops : [];
  }

  // Three-view Hue-style Add scene flow: "hub" ("Add a scene"), "gallery" ("Scene gallery"
  // with categorized 1-or-2-row horizontal carousels), and "effects" (dedicated Effects picker).
  function addSceneSheet(hass, room, initialState = {}) {
    const zid = String(room.zone_id);
    const initial = new Set((shared.data?.zone_scenes?.[zid] ?? []).map((s) => s.key));
    let { view = "hub", chip = "all", subChip = "all", effectChip = "all", query = "", searchOpen = false } = initialState;
    const { onSheet = null, isAlive = null } = initialState;
    const rootView = initialState.rootView || view;
    let fxFrom = initialState.fxFrom || rootView;
    if (String(query).trim()) searchOpen = true;

    const body = document.createElement("div");
    body.innerHTML = `
      <style>
        [hidden] { display: none !important; }
        .sheet-wrap { --hub-bg: color-mix(in srgb, var(--primary-text-color) 6%, var(--ha-card-background, var(--card-background-color, #fff))); --sbtn-bg: var(--hub-bg); }
        .topbar { position: sticky; top: 0; z-index: 4; display: flex; align-items: center; gap: 8px; padding: 14px 20px 8px;
                  background: color-mix(in srgb, var(--ha-card-background, var(--card-background-color, #fff)) 94%, transparent); }
        .spacer { flex: 1; }
        .ic-btn { position: relative; flex: none; width: 36px; height: 36px; padding: 0; border: 0; border-radius: 50%; cursor: pointer;
                  display: grid; place-items: center; --mdc-icon-size: 20px; color: var(--primary-text-color);
                  background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08);
                  -webkit-tap-highlight-color: transparent; transition: background-color 140ms; }
        .ic-btn::before { content: ""; position: absolute; inset: -4px; border-radius: 50%; }
        .ic-btn:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.14); }
        .ic-btn:active { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.22); }
        .ic-btn[aria-pressed="true"] { color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 16%, transparent); }
        .hero { padding: 4px 24px 12px; }
        .hero-title { margin: 0; font-size: 26px; font-weight: 700; line-height: 32px; letter-spacing: -0.02em; color: var(--primary-text-color); }
        .hero-sub { margin: 6px 0 0; font-size: 14px; line-height: 20px; color: var(--secondary-text-color); }
        .hub-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; padding: 6px 24px calc(24px + var(--safe-area-inset-bottom, 0px)); }
        .hub-card { display: flex; flex-direction: column; justify-content: space-between; align-items: flex-start; gap: 14px;
                    min-height: 112px; padding: 16px; border-radius: 16px; text-align: left; cursor: pointer;
                    font: inherit; font-size: 14px; font-weight: 600; line-height: 18px; color: var(--primary-text-color);
                    background: var(--hub-bg); border: 1px solid color-mix(in srgb, var(--divider-color) 80%, transparent);
                    --mdc-icon-size: 24px; -webkit-tap-highlight-color: transparent;
                    transition: scale 100ms, background-color 140ms, border-color 140ms; }
        .hub-card:hover { background: color-mix(in srgb, var(--primary-text-color) 10%, var(--ha-card-background, var(--card-background-color, #fff)));
                          border-color: color-mix(in srgb, var(--primary-color) 42%, var(--divider-color)); }
        .hub-card:active { scale: 0.98; }
        .hub-card ha-icon { color: var(--primary-text-color); }
        .trio { display: flex; align-items: center; }
        .trio .disc { position: relative; width: 36px; height: 36px; border-radius: 50%; overflow: hidden; flex: none;
                      box-shadow: 0 0 0 2px var(--hub-bg), 0 3px 8px rgba(0, 0, 0, 0.24); }
        .trio .disc + .disc { margin-left: -10px; }
        .fx-badge { width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center; --mdc-icon-size: 20px;
                    background: radial-gradient(circle at 30% 25%, #ffd275, #ff70a6 52%, #6d5bff 100%);
                    box-shadow: 0 3px 10px rgba(109, 91, 255, 0.36); color: #fff; }
        .fx-badge ha-icon { color: #fff; }
        .q { padding: 0 24px 10px; }
        .q input { width: 100%; box-sizing: border-box; font: inherit; font-size: 14px; padding: 10px 14px; border-radius: 999px;
                   color: var(--primary-text-color); background: var(--hub-bg); border: 1px solid var(--divider-color); }
        @media (pointer: coarse) { .q input { font-size: 16px; } }
        .q input:focus { outline: none; border-color: var(--primary-color); }
        .chips { display: flex; gap: 8px; padding: 0 24px 10px; overflow-x: auto; scrollbar-width: none;
                 touch-action: pan-x pan-y; -webkit-overflow-scrolling: touch; }
        .chips::-webkit-scrollbar { display: none; }
        .chips::after { content: ""; flex: none; width: 16px; }
        .subchips { padding-top: 0; }
        .subchips .chip { min-height: 30px; padding: 4px 12px; font-size: 13px; }
        .chip-fx { display: inline-flex; align-items: center; gap: 5px; --mdc-icon-size: 16px; }
        ${CHIP_CSS}
        .gal { padding: 2px 24px calc(24px + var(--safe-area-inset-bottom, 0px)); }
        .sec { margin-top: 16px; }
        .sec:first-child { margin-top: 4px; }
        .sec-head { display: flex; align-items: center; gap: 6px; margin-bottom: 8px; min-height: 26px; }
        .sec-head h3 { flex: 1; margin: 0; font-size: 12px; font-weight: 600; line-height: 18px; letter-spacing: 0.08em;
                       text-transform: uppercase; color: var(--secondary-text-color); }
        .gstrip-scroll { overflow-x: auto; overflow-y: hidden; margin: 0 -24px; scrollbar-width: none;
                         overscroll-behavior-x: contain; -webkit-overflow-scrolling: touch; touch-action: pan-x pan-y; }
        .gstrip-scroll::-webkit-scrollbar { display: none; }
        .gstrip { display: inline-grid; grid-auto-flow: column; grid-template-rows: repeat(var(--grows, 1), auto);
                  grid-auto-columns: var(--gcw, 178px); gap: 10px; padding: 2px 24px 8px; box-sizing: border-box; }
        @media (max-width: 600px) { .topbar { padding-top: 6px; } .gstrip { --gcw: 154px; } }
        .grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
        .row { position: relative; display: block; width: 100%; aspect-ratio: 16 / 10; padding: 0; border: 0; border-radius: 14px;
               overflow: hidden; contain: layout paint style; text-align: left; cursor: pointer; font: inherit;
               background: var(--wash, none), var(--ha-card-background, var(--card-background-color, #fff));
               box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.12), 0 2px 8px rgba(0, 0, 0, 0.16);
               transition: scale 100ms, box-shadow 140ms; -webkit-tap-highlight-color: transparent; }
        .row:hover { box-shadow: inset 0 0 0 1.5px var(--primary-color), 0 4px 12px rgba(0, 0, 0, 0.22); }
        .row:active { scale: 0.98; }
        .sw-img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; }
        .smart-strips { position: absolute; inset: 0 -14%; display: flex; transform: skewX(-14deg); pointer-events: none; }
        .smart-strips > span { flex: 1; min-width: 0; }
        .smart-strips > span + span { border-left: 1.5px solid rgba(255, 255, 255, 0.3); }
        .card-scrim { display: none; position: absolute; inset: 0; pointer-events: none;
                      background: linear-gradient(180deg, rgba(0, 0, 0, 0.04) 0%, rgba(0, 0, 0, 0.18) 52%, rgba(0, 0, 0, 0.72) 100%); }
        .row.has-photo { background: var(--ha-card-background, var(--card-background-color, #fff)); }
        .row.has-photo .card-scrim { display: block; }
        .row.has-strips { background: var(--ha-card-background, var(--card-background-color, #fff)); }
        .row.has-strips .card-scrim { display: block; background: linear-gradient(180deg, transparent 48%, rgba(0, 0, 0, 0.50) 100%); }
        .card-med { position: absolute; left: 50%; top: calc(50% - 7px); translate: -50% -50%; width: 42px; height: 42px;
                    border-radius: 50%; display: grid; place-items: center; pointer-events: none;
                    background: radial-gradient(circle at 32% 28%, rgba(255, 255, 255, 0.28), color-mix(in srgb, var(--ink) 7%, rgba(255, 255, 255, 0.12)) 72%);
                    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--ink) 15%, rgba(255, 255, 255, 0.28)), 0 2px 8px rgba(0, 0, 0, 0.10); }
        .card-ic { --mdc-icon-size: 22px; width: 22px; height: 22px; color: var(--ink); opacity: 0.92; }
        .row.has-photo .card-med { display: none; }
        .row.has-strips .card-med { --ink: #fff; background: rgba(0, 0, 0, 0.36); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
                                    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.24), 0 2px 8px rgba(0, 0, 0, 0.18); }
        .badge-24h { position: absolute; top: 8px; left: 8px; padding: 2px 7px; border-radius: 999px;
                     font-size: 10px; font-weight: 700; letter-spacing: 0.04em; line-height: 14px;
                     color: #fff; background: rgba(0, 0, 0, 0.45); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
                     box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.22); pointer-events: none; }
        .fx-dots { position: absolute; top: 8px; right: 8px; display: flex; gap: 4px; pointer-events: none; }
        .fx-dot { width: 9px; height: 9px; border-radius: 50%; box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.55), 0 1px 2px rgba(0, 0, 0, 0.35); }
        .lbl { position: absolute; left: 10px; right: 10px; bottom: 8px; font-size: 13px; font-weight: 500; line-height: 16px;
               overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--ink); }
        .row.has-photo .lbl, .row.has-strips .lbl { color: #fff; text-shadow: 0 1px 3px rgba(0, 0, 0, 0.72); }
        .empty { padding: 18px 0; font-size: 14px; color: var(--secondary-text-color); }
        .fx-new { margin-top: 18px; }
        .hub-card.wide-btn { width: 100%; min-height: 60px; flex-direction: row; align-items: center; justify-content: flex-start; gap: 12px; padding: 14px 16px; }
        /* Desktop-only scroll arrows in gallery carousel headers. */
        ${SNAV_CSS}
        @media (prefers-reduced-motion: reduce) { .hub-card, .row, .ic-btn, .sbtn { transition: none !important; } }
      </style>
      <div class="sheet-wrap">
        <div class="topbar">
          <button type="button" class="ic-btn back-btn" aria-label="Back"><ha-icon icon="mdi:arrow-left"></ha-icon></button>
          <span class="spacer"></span>
          <button type="button" class="ic-btn search-btn" aria-label="Search"><ha-icon icon="mdi:magnify"></ha-icon></button>
          <button type="button" class="ic-btn close-btn" aria-label="Close"><ha-icon icon="mdi:close"></ha-icon></button>
        </div>
        <div class="view-hub">
          <div class="hero">
            <h2 class="hero-title">Add a scene</h2>
            <p class="hero-sub"></p>
          </div>
          <div class="hub-grid"></div>
        </div>
        <div class="view-gallery">
          <div class="hero"><h2 class="hero-title">Scene gallery</h2></div>
          <div class="q"><input type="search" placeholder="Search scenes, categories…" aria-label="Search" autocomplete="off"></div>
          <div class="chips gal-chips"></div>
          <div class="chips subchips gal-subchips" hidden></div>
          <div class="gal gal-content"></div>
        </div>
        <div class="view-effects">
          <div class="hero">
            <h2 class="hero-title">Effects</h2>
            <p class="hero-sub">Animations built into Hue bulbs.</p>
          </div>
          <div class="chips fx-chips" hidden></div>
          <div class="gal fx-content"></div>
        </div>
      </div>`;

    const $ = (sel) => body.querySelector(sel);
    const backBtn = $(".back-btn");
    const searchBtn = $(".search-btn");
    const closeBtn = $(".close-btn");
    const hubView = $(".view-hub");
    const hubSub = $(".view-hub .hero-sub");
    const hubGrid = $(".hub-grid");
    const galView = $(".view-gallery");
    const qWrap = $(".q");
    const input = $(".q input");
    const galChips = $(".gal-chips");
    const galSubChips = $(".gal-subchips");
    const galContent = $(".gal-content");
    const fxView = $(".view-effects");
    const fxChips = $(".fx-chips");
    const fxContent = $(".fx-content");

    hubSub.textContent = `Pick or create a scene for ${room.name}.`;
    input.value = query;
    freeScroll(galChips);
    freeScroll(galSubChips);
    freeScroll(fxChips);

    const viewTitle = () => (view === "gallery" ? "Scene gallery" : view === "effects" ? "Effects" : "Add a scene");
    const sheet = openSheet({ title: "", label: viewTitle(), body, footer: null, wide: view !== "hub" });

    let libRes = initialState.libRes || null;
    let scenes = Array.isArray(libRes?.scenes) ? libRes.scenes : null;
    let paletteCategories = Array.isArray(libRes?.palette_categories) ? libRes.palette_categories : [];
    let effectCategories = Array.isArray(libRes?.effect_categories) ? libRes.effect_categories : [];
    let closed = false;
    let lastHubKey = "gallery";
    let galleryCarousels = [];
    let searchTimer = null;
    const initialScrollTop = Number(initialState.scrollTop) || 0;
    const galRo = typeof ResizeObserver === "function"
      ? new ResizeObserver(() => galleryCarousels.forEach((s) => s._syncScrollNav?.()))
      : null;
    galRo?.observe(galContent);
    sheet.addEventListener("close", () => {
      closed = true;
      clearTimeout(searchTimer);
      galRo?.disconnect();
    });

    const buildSceneByKey = () => {
      const map = new Map();
      for (const sc of [...(scenes || []), ...(shared.data?.zone_scenes?.[zid] || [])]) {
        if (sc?.key) map.set(sc.key, sc);
      }
      return map;
    };

    const openNewEditor = (kind, backState) => {
      const nextBack = { rootView, ...backState, onSheet, isAlive };
      sheet.close();
      openSceneEditor(hass, room, {
        kind,
        mode: "new",
        library: libRes,
        onSheet,
        isAlive,
        back: () => addSceneSheet(hass, room, nextBack),
      });
    };

    const makeHubCard = (label, visual, onClick) => {
      const btn = mk("button", { type: "button", className: "hub-card" }, visual, mk("span", { textContent: label }));
      btn.addEventListener("click", onClick);
      return btn;
    };

    const renderHub = () => {
      const trio = makeTrioDiscs("div");

      const fxBadge = mk("span", { className: "fx-badge" }, haIcon("mdi:shimmer"));
      const galleryCard = makeHubCard("Scene gallery", trio, () => setView("gallery", { moveFocus: true }));
      galleryCard.dataset.hub = "gallery";
      const effectsCard = makeHubCard("Effects", fxBadge, () => { fxFrom = "hub"; setView("effects", { moveFocus: true }); });
      effectsCard.dataset.hub = "effects";

      hubGrid.replaceChildren(
        galleryCard,
        effectsCard,
        makeHubCard("New dynamic", haIcon("mdi:animation-outline"), () => openNewEditor("dynamic", { view: "hub", rootView, libRes })),
        makeHubCard("New static", haIcon("mdi:pencil"), () => openNewEditor("static", { view: "hub", rootView, libRes })),
        makeHubCard("New effect", haIcon("mdi:auto-fix"), () => openNewEditor("effect", { view: "hub", rootView, libRes })),
        makeHubCard("New 24hr", haIcon("mdi:sun-clock"), () => openNewEditor("smart", { view: "hub", rootView, libRes })),
        makeHubCard("Save current lights", haIcon("mdi:camera-outline"), () => openNewEditor("saved", { view: "hub", rootView, libRes })),
      );
    };

    const currentBackState = () => ({
      view, rootView, chip, subChip, fxFrom, effectChip,
      query: input.value, searchOpen, libRes,
      scrollTop: body.parentElement?.scrollTop || 0,
    });

    const cardCache = new Map();

    const makeSceneCard = (scene, { showPresets = false, sceneByKey = null } = {}) => {
      const row = mk("button", { type: "button", className: "row" });
      row.dataset.key = scene.key;
      const imgUrl = sceneImageUrl(scene);
      if (imgUrl) {
        row.innerHTML = `<span class="card-scrim"></span><span class="lbl"></span>`;
        const imgProps = { className: "sw-img", alt: "" };
        if (!decodedSceneImages.has(imgUrl)) {
          imgProps.loading = "lazy";
          imgProps.decoding = "async";
        }
        const img = mk("img", imgProps);
        row.classList.add("has-photo");
        img.addEventListener("load", () => decodedSceneImages.add(imgUrl), { once: true });
        img.addEventListener("error", () => {
          img.remove();
          row.classList.remove("has-photo");
          if (!row.querySelector(".card-med")) {
            const ic = haIcon(scene.icon || "mdi:palette");
            ic.className = "card-ic";
            row.insertBefore(mk("span", { className: "card-med" }, ic), row.querySelector(".lbl"));
          }
        }, { once: true });
        img.src = imgUrl;
        row.prepend(img);
      } else {
        row.innerHTML = `<span class="card-scrim"></span><span class="card-med"><ha-icon class="card-ic"></ha-icon></span><span class="lbl"></span>`;
        row.querySelector(".card-ic").setAttribute("icon", scene.icon || "mdi:palette");
        if (scene.kind === "smart" && sceneByKey) {
          const stops = smartCardSlotStops(scene, sceneByKey);
          if (stops.length >= 2) {
            row.classList.add("has-strips");
            const strips = mk("span", { className: "smart-strips" }, ...stops.map((stop) => {
              const pane = mk("span");
              pane.style.background = `${sceneLook(stop.colours, { bri: stop.bri })["--wash"]}, var(--ha-card-background, var(--card-background-color, #fff))`;
              return pane;
            }));
            row.prepend(strips);
          }
        }
      }
      if (scene.kind === "smart") row.append(mk("span", { className: "badge-24h", textContent: "24H" }));
      if (showPresets && Array.isArray(scene.presets) && scene.presets.length > 1) {
        row.append(mk("span", { className: "fx-dots" }, ...scene.presets.slice(0, 4).map((p) => {
          const dot = mk("span", { className: "fx-dot" });
          dot.style.background = `rgb(${rawEffectChip(p).join(", ")})`;
          return dot;
        })));
      }
      row.querySelector(".lbl").textContent = scene.name || scene.key;
      for (const [name, value] of Object.entries(sceneLook(sceneColours(scene, zid), { raw: scene.kind === "effect", bri: sceneBri(scene) }))) {
        row.style.setProperty(name, value);
      }
      row.addEventListener("click", () => {
        const savedState = { ...currentBackState(), onSheet, isAlive };
        sheet.close();
        openSceneEditor(hass, room, {
          scene,
          mode: "add",
          library: libRes,
          onSheet,
          isAlive,
          back: () => addSceneSheet(hass, room, savedState),
        });
      });
      return row;
    };

    const getSceneCard = (scene, opts = {}, used = null) => {
      const baseKey = `${scene.key}:${opts.showPresets ? 1 : 0}`;
      let cacheKey = baseKey;
      if (used) {
        let n = 0;
        while (used.has(cacheKey)) cacheKey = `${baseKey}#${++n}`;
        used.add(cacheKey);
      }
      let row = cardCache.get(cacheKey);
      if (!row) {
        row = makeSceneCard(scene, opts);
        cardCache.set(cacheKey, row);
      }
      return row;
    };

    const renderGallery = () => {
      const q = input.value.trim().toLowerCase();
      qWrap.hidden = !(searchOpen || q);
      searchBtn.setAttribute("aria-pressed", String(!qWrap.hidden));
      const available = scenes ? groupLibraryScenes(scenes, initial).filter((s) => s.kind !== "effect") : [];
      const sceneByKey = scenes ? buildSceneByKey() : null;
      const subItems = subCategoriesForSplit(chip, available, paletteCategories, effectCategories);
      if (subChip !== "all" && !subItems.some(([k]) => k === subChip)) subChip = "all";
      galSubChips.hidden = chip !== "dynamic" || subItems.length <= 1;
      galSubChips.replaceChildren(...subItems.map(([key, label]) =>
        chipButton(label, () => { subChip = key; renderGallery(); }, { pressed: key === subChip, data: { subchip: key } })));
      galChips.querySelectorAll(".chip").forEach((el) => {
        if (el.dataset.chip !== "effects") el.setAttribute("aria-pressed", String(el.dataset.chip === chip));
      });

      const used = new Set();
      const flatMode = Boolean(q) || (chip === "dynamic" && subChip !== "all");
      if (flatMode) {
        galleryCarousels = [];
        const found = available.filter((s) =>
          (chip === "all" || librarySceneSplit(s) === chip)
          && matchesSubCategory(s, chip, subChip)
          && matchesLibrarySearch(s, q, effectCategories));
        if (!scenes) {
          galContent.replaceChildren();
          return;
        }
        if (!found.length) {
          galContent.innerHTML = `<div class="empty">No matching scenes</div>`;
          return;
        }
        galContent.replaceChildren(mk("div", { className: "grid-2" }, ...found.map((s) => getSceneCard(s, { sceneByKey }, used))));
        return;
      }

      const sections = buildGallerySections(available, paletteCategories, { chip });
      if (!scenes) {
        galleryCarousels = [];
        galContent.replaceChildren();
        return;
      }
      if (!sections.length) {
        galleryCarousels = [];
        galContent.innerHTML = `<div class="empty">No matching scenes</div>`;
        return;
      }
      const carousels = [];
      galContent.replaceChildren(...sections.map((section) => {
        const cards = section.scenes.map((s) => getSceneCard(s, { sceneByKey }, used));
        const { wrap, strip } = gallerySection(section.title, cards, { carousel: section.carousel });
        if (strip) carousels.push(strip);
        return wrap;
      }));
      galleryCarousels = carousels;
      if (carousels.length && typeof requestAnimationFrame === "function") {
        requestAnimationFrame(() => carousels.forEach((s) => s._syncScrollNav?.()));
      }
    };

    const renderEffects = () => {
      const available = scenes ? groupLibraryScenes(scenes, initial).filter((s) => s.kind === "effect") : [];
      const subItems = subCategoriesForSplit("effect", available, paletteCategories, effectCategories);
      if (effectChip !== "all" && !subItems.some(([k]) => k === effectChip)) effectChip = "all";
      fxChips.hidden = subItems.length <= 1;
      fxChips.replaceChildren(...subItems.map(([key, label]) =>
        chipButton(label, () => { effectChip = key; renderEffects(); }, { pressed: key === effectChip, data: { fxchip: key } })));

      const allSections = buildEffectSections(available, effectCategories);
      const filtered = effectChip === "all"
        ? allSections
        : allSections.filter((sec) => sec.key === effectChip);
      const used = new Set();
      const nodes = [];
      if (scenes && !filtered.length) {
        nodes.push(mk("div", {
          className: "empty",
          textContent: available.length ? "No matching effects" : "All available effects are already in this room",
        }));
      } else {
        for (const section of filtered) {
          const cards = section.scenes.map((s) => getSceneCard(s, { showPresets: true }, used));
          nodes.push(gallerySection(section.title, cards).wrap);
        }
      }
      const newFxBtn = makeHubCard("New effect", haIcon("mdi:auto-fix"), () => openNewEditor("effect", {
        view: "effects", rootView, fxFrom, effectChip, libRes, scrollTop: body.parentElement?.scrollTop || 0,
      }));
      newFxBtn.classList.add("wide-btn");
      nodes.push(mk("div", { className: "fx-new" }, newFxBtn));
      fxContent.replaceChildren(...nodes);
    };

    const setView = (next, { moveFocus = false } = {}) => {
      const prevView = view;
      view = next;
      if (view === "gallery" || view === "effects") lastHubKey = view;
      sheet.setWide(view !== "hub");
      sheet._dialog?.setAttribute("aria-label", viewTitle());
      backBtn.hidden = view === rootView;
      searchBtn.hidden = view !== "gallery";
      hubView.hidden = view !== "hub";
      galView.hidden = view !== "gallery";
      fxView.hidden = view !== "effects";
      if (body.parentElement) body.parentElement.scrollTop = 0;
      if (view === "hub") renderHub();
      else if (view === "gallery") renderGallery();
      else renderEffects();
      if (moveFocus) {
        if (view === "hub") {
          (hubGrid.querySelector(`[data-hub="${lastHubKey}"]`) || closeBtn).focus();
        } else if (view === "gallery" && prevView === "effects") {
          (galChips.querySelector('[data-chip="effects"]') || (!backBtn.hidden ? backBtn : closeBtn)).focus();
        } else {
          (!backBtn.hidden ? backBtn : closeBtn).focus();
        }
      }
    };

    for (const [key, label] of [["all", "All"], ["smart", "24hr"], ["static", "Static"], ["dynamic", "Dynamic"]]) {
      galChips.append(chipButton(label, () => { chip = key; subChip = "all"; renderGallery(); }, { data: { chip: key } }));
    }
    const fxChipBtn = mk(
      "button",
      {
        type: "button",
        className: "chip chip-fx",
        onclick: () => { fxFrom = "gallery"; setView("effects", { moveFocus: true }); },
      },
      haIcon("mdi:shimmer"),
      mk("span", { textContent: "Effects" }),
    );
    fxChipBtn.dataset.chip = "effects";
    galChips.append(fxChipBtn);

    backBtn.addEventListener("click", () => {
      if (view === "effects") setView(fxFrom === "gallery" ? "gallery" : "hub", { moveFocus: true });
      else setView("hub", { moveFocus: true });
    });
    closeBtn.addEventListener("click", () => sheet.close());
    searchBtn.addEventListener("click", () => {
      if (qWrap.hidden) {
        searchOpen = true;
        if (!input.value.trim()) {
          qWrap.hidden = false;
          searchBtn.setAttribute("aria-pressed", "true");
        } else {
          renderGallery();
        }
        input.focus();
      } else {
        const hadQuery = Boolean(input.value.trim());
        searchOpen = false;
        input.value = "";
        clearTimeout(searchTimer);
        if (hadQuery) {
          renderGallery();
        } else {
          qWrap.hidden = true;
          searchBtn.setAttribute("aria-pressed", "false");
        }
      }
    });
    input.addEventListener("input", () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(renderGallery, 120);
    });

    setView(view);
    if (initialScrollTop > 0 && body.parentElement) {
      body.parentElement.scrollTop = initialScrollTop;
      if (typeof requestAnimationFrame === "function") {
        requestAnimationFrame(() => {
          if (!closed && body.parentElement) body.parentElement.scrollTop = initialScrollTop;
        });
      }
    }
    if (!libRes) {
      hass.callWS({ type: `${DOMAIN}/library`, zone_id: zid }).then((res) => {
        if (closed) return;
        libRes = res;
        scenes = Array.isArray(res?.scenes) ? res.scenes : [];
        cardCache.clear();
        paletteCategories = Array.isArray(res?.palette_categories) ? res.palette_categories : [];
        effectCategories = Array.isArray(res?.effect_categories) ? res.effect_categories : [];
        if (view === "hub") renderHub();
        else if (view === "gallery") renderGallery();
        else renderEffects();
      }, (err) => {
        if (!closed) toast(errorText(err));
      });
    }
    onSheet?.(sheet);
    return sheet;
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

  let pendingEditorOpen = null;

  // Unified scene editor for new scenes ("new"), pre-add configuration ("add"), and room edits ("edit").
  // The room's lights preview the scene while it is edited.
  function openSceneEditor(hass, room, { scene = null, kind = null, back = null, mode = null, library = null, onSheet = null, isAlive = null } = {}) {
    return new SceneEditor(hass, room, scene, kind, back, { mode, library, onSheet, isAlive }).open();
  }

  const NEW_TITLES = { dynamic: "New dynamic", static: "New static", smart: "New 24hr", effect: "New effect", saved: "Save current lights" };
  const EDITOR_CSS = `
    .f { display: flex; flex-direction: column; gap: 12px; padding: 8px 24px 12px; }
    .r { display: flex; align-items: center; gap: 10px; min-height: 40px; font-size: 14px; }
    .r > span { flex: none; width: 84px; color: var(--secondary-text-color); }
    .presets { flex: 1; display: flex; flex-wrap: wrap; gap: 6px; min-width: 0;
               --chip-h: 30px; --chip-pad: 4px 12px; --chip-r: 15px; --chip-w: 400; --chip-on-bg: transparent; }
    ${CHIP_CSS}
    input, select { font: inherit; font-size: 14px; color: var(--primary-text-color); background: transparent; box-sizing: border-box;
                    min-width: 0; padding: 8px 10px; border: 1px solid var(--divider-color); border-radius: 8px; }
    select option { background: var(--card-background-color); }
    @media (pointer: coarse) { input:not([type="range"]):not([type="color"]), select { font-size: 16px; } }
    input[type="color"] { flex: none; width: 40px; height: 36px; padding: 2px; cursor: pointer; }
    input[type="range"] { flex: 1; padding: 0; border: 0; accent-color: var(--primary-color); }
    .grow { flex: 1; }
    .stops { flex: 1; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; min-width: 0; }
    .stop-wrap { position: relative; display: inline-flex; padding: 2px; border-radius: 10px; border: 2px solid transparent; cursor: pointer; }
    .stop-wrap[data-active="true"] { border-color: var(--primary-color); }
    .stop-btn { width: 32px; height: 32px; padding: 0; border: 1px solid var(--divider-color); border-radius: 8px; background: none;
                color: var(--primary-text-color); font: inherit; font-size: 18px; line-height: 1; cursor: pointer;
                display: grid; place-items: center; }
    .stop-btn:disabled { opacity: 0.35; cursor: default; }
    .val-lbl { flex: none; min-width: 52px; text-align: right; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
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
    input:disabled { opacity: 0.6; cursor: default; }`;

  /**
   * Modal editor sheet for creating, adding, editing, and previewing static,
   * dynamic, effect, saved, and 24hr scenes across room or global scope.
   */
  class SceneEditor {
    constructor(hass, room, scene, kind, back, opts = {}) {
      const zid = String(room.zone_id);
      const zone = findZone(lastSetup, { zone_id: zid });
      const own = Boolean(scene && (scene.source === "custom" || scene.kind === "saved"));
      const mode = opts.mode || (scene ? "edit" : "new");
      const isBuiltinEdit = Boolean(isBuiltinScene(scene) && (mode === "add" || mode === "edit"));
      const defaultName = scene?.default_name || scene?.name || scene?.key || "";
      const zoneName = scene?.name || scene?.key || "";
      const scope = isBuiltinEdit && !scene.customized && scene.global_customized ? "global" : "zone";
      const hasAnyOverride = Boolean(isBuiltinEdit && (scene.customized || scene.global_customized));
      const rawLib = opts.library;
      const initialLib = Array.isArray(rawLib) ? rawLib : (Array.isArray(rawLib?.scenes) ? rawLib.scenes : []);
      Object.assign(this, {
        hass, zid, scene, back, own, mode, isBuiltinEdit, defaultName, _zoneName: zoneName, scope, _hasAnyOverride: hasAnyOverride,
        hasLights: Boolean(zone?.lamps?.length || zone?.light_entity_id),
        selectEntityId: zone?.select_entity_id || null,
        hasColor: zone ? Boolean(zone.has_color) : true,
        ctMin: zone?.ct_min_kelvin ?? CT_MIN_KELVIN,
        ctMax: zone?.ct_max_kelvin ?? CT_MAX_KELVIN,
        hasCt: zone?.ct_min_kelvin != null && zone?.ct_max_kelvin != null,
        lib: initialLib, _initialLib: initialLib, _initialSig: null,
        onSheet: opts.onSheet || null,
        isAlive: opts.isAlive || null,
        busy: false, previewed: false, previewPromise: null, tried: null, timer: null, buttons: [],
        resetBtn: null, _opened: false,
        selectedStop: 0, _savedOrDeleted: false, _cancelledViaBtn: false,
      });
      const stops = scene ? paletteStopsFromScene(scene) : [];
      this.kind = !scene ? kind
        : scene.kind === "effect" ? "effect"
        : scene.kind === "saved" || scene.kind === "smart" ? scene.kind
        : scene.kind === "standard" || stops.length <= 1 ? "static" : "dynamic";
      const name = scene?.name || scene?.key || "";
      this.f = { name };
      this.title = mode === "new" ? NEW_TITLES[kind]
        : mode === "add" ? `Add ${name}`
        : `Change ${name}`;
      this.saveLabel = mode === "add" ? "Add" : "Save";
      if (this.kind === "static" || this.kind === "dynamic") {
        this.f.colours = scene ? stops.slice(0, this.kind === "static" ? 1 : 9) : this.kind === "static" ? [defaultStaticColour()] : defaultDynamicStops();
        // Preserve untouched off-step defaults; only overwrite inside the speed slider's oninput.
        this.f.speed = typeof scene?.speed === "number" ? Math.min(1, Math.max(0, scene.speed)) : DEFAULT_SPEED;
        this.ct = colorTempFromScene(scene);
        if (!scene && this.kind === "static" && !this.hasColor && this.hasCt) {
          const k = Math.min(this.ctMax, Math.max(this.ctMin, 2700));
          this.ct = { kelvin: k, brightness: 75 };
          this.f.colours[0] = { rgb: kelvinToRgb(k), brightness: 75 };
        }
      }
      if (this.kind === "smart") {
        this.f.slots = scene ? smartSlotsFromScene(scene) : defaultSmartSlots();
        this.f.transition = typeof scene?.transition === "number" ? Math.max(0, Math.min(1800, Math.round(scene.transition))) : DEFAULT_SMART_TRANSITION;
      }
      if (this.kind === "effect" && initialLib.length) this._initEffect();
      this._initialSig = this._stateSignature();
    }

    _stateSignature() {
      const { kind, f } = this;
      if (kind === "static" || kind === "dynamic") {
        return JSON.stringify({ name: f.name.trim(), colours: f.colours, speed: f.speed, ct: this.ct });
      }
      if (kind === "effect") {
        return JSON.stringify({ name: f.name.trim(), base: f.base, bri: f.bri, speed: f.speed, fx: this.fx });
      }
      if (kind === "smart") {
        return JSON.stringify({ name: f.name.trim(), slots: f.slots, transition: f.transition });
      }
      return JSON.stringify({ name: f.name.trim() });
    }

    _isDirty() {
      return this._initialSig != null && this._stateSignature() !== this._initialSig;
    }

    async open() {
      if (this._opened) return;
      this._opened = true;
      const token = (pendingEditorOpen = {});
      const { kind } = this;
      if (kind === "smart" || kind === "effect") {
        if (!this._initialLib.length) {
          try {
            const res = await this.hass.callWS({ type: `${DOMAIN}/library`, zone_id: this.zid });
            if (pendingEditorOpen !== token) return;
            this.lib = res?.scenes ?? [];
          } catch (err) {
            if (pendingEditorOpen === token) {
              pendingEditorOpen = null;
              toast(errorText(err));
            }
            return;
          }
        }
      }
      if (pendingEditorOpen !== token) return;
      pendingEditorOpen = null;
      if (this.isAlive && !this.isAlive()) return;
      if (kind === "smart") {
        const byKey = new Map();
        for (const sc of [...this.lib, ...(shared.data?.zone_scenes?.[this.zid] ?? [])]) {
          if ((sc.kind === "standard" || sc.kind === "palette") && !byKey.has(sc.key)) byKey.set(sc.key, sc);
        }
        this.options = [...byKey.values()].map((sc) => [sc.key, sc.name || sc.key]);
      }
      if (kind === "effect") this._initEffect();
      this._initialSig = this._stateSignature();
      this.body = mk("div");
      const del = this.mode !== "new" && this.own && textButton("Delete", () => this.remove(), "var(--error-color, #db4437)");
      if (del) del.style.marginRight = "auto";
      this.resetBtn = this._hasAnyOverride
        ? textButton("", () => this.resetOverride(), "var(--error-color, #db4437)")
        : null;
      if (this.resetBtn) this.resetBtn.style.marginRight = "auto";
      this.saveBtn = textButton(this.saveLabel, () => this.save());
      this.buttons = [del, this.resetBtn, textButton("Cancel", async () => {
        if (this.busy) return;
        if (this._isDirty() && !(await confirmAction("Discard unsaved changes?", "Discard"))) return;
        this._cancelledViaBtn = true;
        this.sheet.close();
        this.back?.();
      }), this.saveBtn].filter(Boolean);
      const footer = sheetFooter(this.buttons);
      const beforeClose = async () => {
        if (this.busy) return false;
        if (this._isDirty()) return confirmAction("Discard unsaved changes?", "Discard");
        return true;
      };
      this.sheet = openSheet({ title: this.title, body: this.body, footer, beforeClose });
      this.onSheet?.(this.sheet);
      this.sheet.addEventListener("close", () => {
        this.endPreview(true);
        if (!this._savedOrDeleted && !this._cancelledViaBtn && this.sheet._dismissedByUser) this.back?.();
      });
      this.render();
      this.queuePreview();
    }

    _initEffect() {
      const { f, scene: s } = this;
      const sourceList = [...this.lib, ...(Array.isArray(s?.presets) ? s.presets : [])];
      const { basesByKey, presetsByBase } = indexLibraryEffects(sourceList);
      this.bases = basesByKey;
      this.presetsByBase = presetsByBase;
      f.base = s?.base || [...this.bases.keys()][0];
      f.bri = 100;
      this._applyEffectSource(s ?? this.bases.get(f.base));
      f.speed = typeof s?.speed === "number" ? Math.min(1, Math.max(0, s.speed)) : this.range().def;
    }

    _applyEffectSource(src, fallbackRgb = [255, 170, 90]) {
      const { f } = this;
      const ct = colorTempFromScene(src);
      const rgb = src?.rgb_colors?.[0];
      const xy = src?.xy_colors?.[0];
      const bri = Number(src?.brightness?.[0]);
      const ctOnlyCandleDefault = !this.hasColor && this.hasCt && !ct && f.base === "candle";
      const useWhite = !ctOnlyCandleDefault && (Boolean(ct) || (!this.hasColor && this.hasCt));
      const fallbackKelvin = f.base === "candle" ? 2000 : 2700;
      const kelvin = ct
        ? Math.min(this.ctMax, Math.max(this.ctMin, Math.round(ct.kelvin)))
        : Math.min(this.ctMax, Math.max(this.ctMin, fallbackKelvin));
      const nextRgb = ctOnlyCandleDefault
        ? null
        : Array.isArray(rgb) && rgb.length >= 3
          ? rgb.map((c) => Math.max(0, Math.min(255, Math.round(Number(c) || 0))))
          : (useWhite ? kelvinToRgb(kelvin) : [...fallbackRgb]);
      const baseXy = this.bases?.get(f.base)?.xy_colors?.[0];
      const defaultXy = Array.isArray(xy) && xy.length === 2
        ? [xy[0], xy[1]]
        : (Array.isArray(baseXy) && baseXy.length === 2 ? [baseXy[0], baseXy[1]] : null);
      this.fx = {
        white: useWhite,
        kelvin,
        rgb: useWhite && ct ? kelvinToRgb(kelvin) : nextRgb,
        xy: ctOnlyCandleDefault ? defaultXy : (!useWhite && Array.isArray(xy) && xy.length === 2 ? [xy[0], xy[1]] : null),
      };
      if (Number.isFinite(bri) && bri >= 1) f.bri = Math.min(100, Math.round(bri));
    }

    _effectPresets(base) {
      return filterEffectPresets(this.presetsByBase?.get(base), base, this.hasColor);
    }

    _isPresetActive(p) {
      return isEffectPresetActive(p, this.fx, { hasColor: this.hasColor, base: this.f.base });
    }

    range() {
      return effectSpeedRange(this.bases?.get(this.f.base) ?? this.scene);
    }

    colourPayload() {
      return effectColourPayload(this.fx);
    }

    previewMessage() {
      const { kind, f, zid } = this;
      if (kind === "static" || kind === "dynamic") {
        return { type: `${DOMAIN}/preview_palette`, zone_id: zid, colors: f.colours.map(cloneColourStop), color_temperature: cloneColorTemp(this.ct) };
      }
      if (kind === "effect") {
        return { type: `${DOMAIN}/preview_effect`, zone_id: zid, base: f.base, brightness: f.bri, speed: f.speed, ...this.colourPayload() };
      }
      return null;
    }

    queuePreview() {
      const msg = this.hasLights && this.previewMessage();
      if (!msg) return;
      const key = JSON.stringify(msg);
      if (key === this.tried) return;
      clearTimeout(this.timer);
      this.timer = setTimeout(() => {
        this.tried = key;
        this.previewed = true;
        const p = Promise.resolve(this.hass.callWS(msg)).catch((err) => toast(errorText(err))).finally(() => {
          if (this.previewPromise === p) this.previewPromise = null;
        });
        this.previewPromise = p;
      }, 300);
    }

    async endPreview(restore) {
      clearTimeout(this.timer);
      const pending = this.previewPromise;
      this.previewPromise = null;
      if (pending) await pending;
      if (!this.previewed) return;
      this.previewed = false;
      return catchToast(this.hass.callWS({ type: `${DOMAIN}/end_preview`, zone_id: this.zid, restore }));
    }

    sync() {
      for (const b of this.buttons) b.disabled = this.busy;
      this.saveBtn.disabled = this.busy || (this.scope !== "global" && !this.f.name.trim());
      if (this.resetBtn) {
        const canReset = this.scope === "global"
          ? Boolean(this.scene?.global_customized)
          : Boolean(this.scene?.customized);
        this.resetBtn.hidden = !canReset;
        this.resetBtn.textContent = this.scope === "global" ? "Reset to built-in" : "Reset";
      }
    }

    render() {
      const { f, kind } = this;
      const row = (label, ...kids) => mk("label", { className: "r" }, mk("span", { textContent: label }), ...kids);
      const whiteRow = (initialK, onChange) => {
        const clampedK = Math.min(this.ctMax, Math.max(this.ctMin, Math.round(initialK ?? 2700)));
        const readout = mk("span", { textContent: `${clampedK} K` });
        return row(
          "White",
          mk("input", {
            type: "range", min: this.ctMin, max: this.ctMax, step: 100, value: clampedK, ariaLabel: "White temperature",
            oninput: (e) => {
              const k = Number(e.target.value);
              onChange(k);
              readout.textContent = `${k} K`;
              this.queuePreview();
            },
          }),
          readout,
        );
      };
      const slider = (value, oninput, min = 0) => mk("input", { type: "range", min, max: 100, step: 1, value, oninput: (e) => oninput(Number(e.target.value)) });
      const select = (items, value, onchange, className = "") => mk("select", { className, onchange: (e) => onchange(e.target.value) },
        ...items.map(([v, label]) => mk("option", { value: v, textContent: label, selected: v === value })));
      const isGlobal = this.isBuiltinEdit && this.scope === "global";
      const rows = [
        row("Name", mk("input", {
          className: "grow",
          value: isGlobal ? this.defaultName : f.name,
          maxLength: 50,
          autocomplete: "off",
          disabled: isGlobal,
          title: isGlobal ? "Built-in scenes keep their standard name across all rooms" : "",
          oninput: (e) => {
            f.name = e.target.value;
            this.saveBtn.disabled = this.busy || (this.scope !== "global" && !f.name.trim());
          },
        })),
      ];
      if (this.isBuiltinEdit) {
        const seg = mk(
          "div",
          { className: "seg", role: "radiogroup", ariaLabel: "Applies to" },
          ...[["zone", "This room"], ["global", "All rooms"]].map(([val, label]) => {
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
                this.render();
              },
            });
            btn.setAttribute("aria-checked", String(this.scope === val));
            return btn;
          }),
        );
        rows.unshift(mk("div", { className: "r" }, mk("span", { textContent: "Applies to" }), seg));
      }
      if (kind === "static" || kind === "dynamic") {
        const showColor = kind === "dynamic" || this.hasColor;
        if (kind === "dynamic") {
          this.selectedStop = Math.max(0, Math.min(f.colours.length - 1, this.selectedStop || 0));
        }
        let dynBriLabel = null;
        let dynBriInput = null;
        let dynBriReadout = null;
        let stopWraps = [];
        const syncSelectedStop = (idx) => {
          this.selectedStop = Math.max(0, Math.min(f.colours.length - 1, idx));
          stopWraps.forEach((w, j) => w.setAttribute("data-active", String(j === this.selectedStop)));
          const stop = f.colours[this.selectedStop];
          if (dynBriLabel) dynBriLabel.textContent = f.colours.length > 1 ? `Stop ${this.selectedStop + 1}` : "Brightness";
          if (dynBriInput) {
            dynBriInput.value = stop.brightness;
            dynBriInput.setAttribute("aria-label", `Brightness of colour ${this.selectedStop + 1}`);
          }
          if (dynBriReadout) dynBriReadout.textContent = `${stop.brightness}%`;
        };
        const colorInputs = showColor
          ? f.colours.map((c, i) => mk("input", {
            type: "color", value: hex(c.rgb), ariaLabel: `Colour ${i + 1}`,
            onfocus: () => {
              if (kind === "dynamic" && this.selectedStop !== i) syncSelectedStop(i);
            },
            oninput: (e) => {
              c.rgb = rgbOf(e.target.value);
              delete c.xy;
              this.ct = null;
              if (kind === "dynamic" && this.selectedStop !== i) syncSelectedStop(i);
              this.queuePreview();
            },
          }))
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
            const minusBtn = mk("button", {
              type: "button", className: "stop-btn", textContent: "−", title: "Remove selected stop",
              ariaLabel: "Remove selected colour stop", disabled: f.colours.length <= 1,
              onclick: () => {
                if (f.colours.length <= 1) return;
                f.colours.splice(this.selectedStop, 1);
                this.selectedStop = Math.max(0, Math.min(f.colours.length - 1, this.selectedStop));
                this.ct = null;
                this.render();
                this.queuePreview();
              },
            });
            const plusBtn = mk("button", {
              type: "button", className: "stop-btn", textContent: "+", title: "Add colour stop",
              ariaLabel: "Add colour stop", disabled: f.colours.length >= 9,
              onclick: () => {
                if (f.colours.length >= 9) return;
                const ref = f.colours[this.selectedStop] || defaultStaticColour();
                f.colours.push({ rgb: shiftHue(ref.rgb, 36), brightness: ref.brightness });
                this.selectedStop = f.colours.length - 1;
                this.ct = null;
                this.render();
                this.queuePreview();
              },
            });
            rows.push(mk("div", { className: "r" }, mk("span", { textContent: f.colours.length > 1 ? "Colours" : "Colour" }), mk("div", { className: "stops" }, ...stopWraps, minusBtn, plusBtn)));
          } else {
            rows.push(row(f.colours.length > 1 ? "Colours" : "Colour", ...colorInputs));
          }
        }
        // Select the dynamic Speed slider by `ariaLabel === "Speed"` in tests,
        // and never call queuePreview() from Speed changes.
        rows.push(kind === "static"
          ? row("Brightness", slider(f.colours[0].brightness, (v) => {
            f.colours[0].brightness = v;
            if (this.ct) this.ct = { kelvin: this.ct.kelvin, brightness: v };
            this.queuePreview();
          }, 1))
          : row("Speed", mk("input", {
            type: "range", min: 1, max: 12, step: 1, value: nearestDynamicSpeedStep(f.speed), ariaLabel: "Speed",
            oninput: (e) => { f.speed = dynamicSpeedFromStep(Number(e.target.value)); },
          })));
        if (kind === "dynamic") {
          const stop = f.colours[this.selectedStop];
          dynBriLabel = mk("span", { textContent: f.colours.length > 1 ? `Stop ${this.selectedStop + 1}` : "Brightness" });
          dynBriInput = mk("input", {
            type: "range", min: 1, max: 100, step: 1, value: stop.brightness,
            ariaLabel: `Brightness of colour ${this.selectedStop + 1}`,
            oninput: (e) => {
              const v = Number(e.target.value);
              const cur = f.colours[this.selectedStop];
              cur.brightness = v;
              dynBriReadout.textContent = `${v}%`;
              this.queuePreview();
            },
          });
          dynBriReadout = mk("span", { className: "val-lbl", textContent: `${stop.brightness}%` });
          rows.push(mk("label", { className: "r" }, dynBriLabel, dynBriInput, dynBriReadout));
        }
        if (kind === "static" && this.hasCt) {
          rows.push(whiteRow(this.ct?.kelvin, (k) => {
            this.ct = { kelvin: k, brightness: f.colours[0].brightness };
            f.colours[0].rgb = kelvinToRgb(k);
            delete f.colours[0].xy;
            if (colorInputs[0]) colorInputs[0].value = hex(f.colours[0].rgb);
          }));
        }
      }
      if (kind === "effect") {
        const fx = this.fx;
        if (!this.scene || this.scene.source === "custom") {
          rows.push(row("Effect", select([...this.bases].map(([base, sc]) => [base, sc.name || base]), f.base, (base) => {
            f.base = base;
            f.speed = this.range().def;
            if (!this.scene) {
              f.bri = 100;
              this._applyEffectSource(this.bases.get(base));
            }
            this.render();
            this.queuePreview();
          }, "grow")));
        }
        const presets = this._effectPresets(f.base);
        const presetButtons = presets.map((p) => chipButton(
          p.chip_name || p.name || "Default",
          () => {
            this._applyEffectSource(p, this.fx.rgb ?? undefined);
            this.render();
            this.queuePreview();
          },
          { pressed: this._isPresetActive(p) },
        ));
        if (presetButtons.length) {
          rows.push(mk("div", { className: "r" }, mk("span", { textContent: "Presets" }), mk("div", { className: "presets" }, ...presetButtons)));
        }
        const syncPresetActive = () => presetButtons.forEach((btn, i) => btn.setAttribute("aria-pressed", String(this._isPresetActive(presets[i]))));
        let colorInput = null;
        if (this.hasColor) {
          colorInput = mk("input", {
            type: "color", value: hex(fx.white ? kelvinToRgb(fx.kelvin) : fx.rgb), ariaLabel: "Colour",
            oninput: (e) => {
              Object.assign(fx, { white: false, xy: null, rgb: rgbOf(e.target.value) });
              syncPresetActive();
              this.queuePreview();
            },
          });
          rows.push(row("Colour", colorInput));
        }
        if (this.hasCt) {
          rows.push(whiteRow(fx.kelvin, (k) => {
            Object.assign(fx, { white: true, kelvin: k, xy: null, rgb: kelvinToRgb(k) });
            if (colorInput) colorInput.value = hex(fx.rgb);
            syncPresetActive();
          }));
        }
        const range = this.range();
        rows.push(row("Speed", slider(speedToSliderPct(f.speed, range), (pct) => { f.speed = sliderPctToSpeed(pct, range); this.queuePreview(); })));
      }
      if (kind === "saved" && this.scene) {
        rows.push(mk("div", {}, textButton("Update to current lights", () => this.send({
          type: `${DOMAIN}/save_captured_scene`, zone_id: this.zid, scene_key: this.scene.key, name: f.name.trim() || this.scene.name, replace: true,
        }))));
      }
      if (kind === "smart") this._renderSlots(rows, select);
      this.body.replaceChildren(mk("style", { textContent: EDITOR_CSS }), mk("div", { className: "f" }, ...rows));
      this.sync();
    }

    _preparedSlots() {
      const { f } = this;
      const slots = sortSmartSlots(f.slots.map(normalizeSmartSlot));
      const gap = smartFixedMinGapSeconds(slots);
      return { slots, transition: gap == null ? f.transition : Math.min(f.transition, Math.max(0, gap - 1)) };
    }

    _renderSlots(rows, select) {
      const { slots } = this.f;
      sortSmartSlots(slots);
      const fmtTransition = (sec) => {
        if (sec <= 0) return "Instant";
        if (sec < 60) return `${sec} s`;
        const m = sec / 60;
        return `${Number.isInteger(m) ? m : m.toFixed(1)} min`;
      };
      const computeMax = () => {
        const gap = smartFixedMinGapSeconds(slots);
        return gap == null ? 1800 : Math.min(1800, Math.max(0, gap - 1));
      };
      let maxSec = computeMax();
      this.f.transition = Math.max(0, Math.min(maxSec, Math.round(Number(this.f.transition) || 0)));
      const tReadout = mk("span", { className: "val-lbl", textContent: fmtTransition(this.f.transition) });
      const tSlider = mk("input", {
        type: "range", min: 0, max: maxSec, step: maxSec >= 60 ? 5 : 1, value: this.f.transition,
        ariaLabel: "Transition duration",
        disabled: maxSec === 0,
        oninput: (e) => {
          const v = Math.max(0, Math.min(maxSec, Math.round(Number(e.target.value) || 0)));
          this.f.transition = v;
          tReadout.textContent = fmtTransition(v);
        },
      });
      const syncTransitionBounds = () => {
        maxSec = computeMax();
        this.f.transition = Math.max(0, Math.min(maxSec, Math.round(Number(this.f.transition) || 0)));
        tSlider.max = maxSec;
        tSlider.step = maxSec >= 60 ? 5 : 1;
        tSlider.disabled = maxSec === 0;
        tSlider.value = this.f.transition;
        tReadout.textContent = fmtTransition(this.f.transition);
      };
      rows.push(mk("label", { className: "r" }, mk("span", { textContent: "Transition" }), tSlider, tReadout));
      rows.push(mk("div", { className: "r" }, mk("span", { textContent: "Times" })));
      const slotsWrap = mk("div", { className: "slots" });
      const rowEntries = [];
      const syncSlotOrder = (syncDom = false, movedEl = null) => {
        sortSmartSlots(slots);
        rowEntries.sort((a, b) => slots.indexOf(a.slot) - slots.indexOf(b.slot));
        if (syncDom && slotsWrap.insertBefore) {
          const place = (idx) => {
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
        const items = this.options.some(([key]) => key === slot.scene_key) ? this.options : [...this.options, [slot.scene_key, slot.scene_key]];
        const when = select([["time", "Clock"], ["sunrise", "Sunrise"], ["sunset", "Sunset"]], slot.kind, (kind) => {
          const idx = slots.indexOf(slot);
          if (idx < 0) return;
          slots[idx] = normalizeSmartSlot({ hour: 12, ...slot, kind });
          this.render();
        });
        const onTime = (e) => {
          const t = parseSlotTime(e.target.value);
          if (t && (t.hour !== slot.hour || t.minute !== slot.minute)) {
            Object.assign(slot, t);
            syncTransitionBounds();
            syncSlotOrder();
          }
        };
        const commitOffset = (e) => {
          const raw = String(e.target.value ?? "").trim();
          const num = raw === "" ? 0 : Number(raw);
          const next = Number.isFinite(num) ? Math.max(-720, Math.min(720, Math.trunc(num))) : slot.offset_minutes;
          e.target.value = String(next);
          if (next !== slot.offset_minutes) {
            slot.offset_minutes = next;
            syncSlotOrder();
          }
        };
        const at = slot.kind === "time"
          ? mk("input", {
            type: "time",
            value: formatSlotTime(slot.hour, slot.minute),
            ariaLabel: "Time",
            oninput: onTime,
            onchange: onTime,
            onblur: (e) => {
              if (!parseSlotTime(e.target.value)) e.target.value = formatSlotTime(slot.hour, slot.minute);
            },
          })
          : [mk("input", {
            type: "number",
            step: 5,
            min: -720,
            max: 720,
            value: slot.offset_minutes,
            ariaLabel: "Offset in minutes",
            oninput: (e) => {
              const raw = String(e.target.value ?? "").trim();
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
          }),
          mk("span", { textContent: "min" })];
        const rowEl = mk("div", { className: "slot" }, when, ...[at].flat(),
          select(items, slot.scene_key, (key) => { slot.scene_key = key; }, "sc"),
          ...(slots.length > 2 ? [mk("button", { type: "button", title: "Remove time", ariaLabel: "Remove time",
            innerHTML: `<ha-icon icon="mdi:close"></ha-icon>`, onclick: () => {
              const idx = slots.indexOf(slot);
              if (idx >= 0) slots.splice(idx, 1);
              this.render();
            } })] : []));
        rowEl.addEventListener("focusout", (e) => {
          if (!e.relatedTarget || rowEl.contains?.(e.relatedTarget)) return;
          syncSlotOrder(true, rowEl);
        });
        rowEntries.push({ slot, el: rowEl });
        slotsWrap.append(rowEl);
      });
      rows.push(slotsWrap);
      if (slots.length < 24) {
        rows.push(mk("div", {}, textButton("Add time", () => {
          const used = new Set(slots.filter(isValidFixedSlotTime).map((s) => s.hour));
          let hour = 12;
          while (used.has(hour) && used.size < 24) hour = (hour + 1) % 24;
          slots.push({ kind: "time", scene_key: this.options[0]?.[0] ?? "relax", hour, minute: 0 });
          this.render();
        })));
      }
    }

    save() {
      const { f, kind, scene: s, zid, mode } = this;
      const name = f.name.trim();
      const common = { zone_id: zid, name };
      if (isBuiltinScene(s) && (mode === "add" || mode === "edit")) {
        const msg = {
          type: `${DOMAIN}/save_zone_scene`,
          zone_id: zid,
          scene_key: s.key,
          scope: this.scope,
          ...(this.scope === "global" ? {} : { name }),
        };
        if (kind === "static" || kind === "dynamic") {
          msg.colors = f.colours.map(cloneColourStop);
          msg.color_temperature = cloneColorTemp(this.ct);
          msg.speed = kind === "static" ? DEFAULT_SPEED : f.speed;
          return this.send(msg, true);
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
          return this.send(msg, !apply);
        }
        if (kind === "smart") {
          Object.assign(msg, this._preparedSlots());
          return this.send(msg, false);
        }
      }
      const addToZone = mode === "add" && s?.source === "custom";
      if (addToZone && this._stateSignature() === this._initialSig) {
        const nextKeys = [...new Set([...roomSceneKeys(zid), s.key])];
        return this.send({ type: `${DOMAIN}/set_zone_scenes`, zone_id: zid, scenes: nextKeys }, kind !== "smart", s.key);
      }
      const addFlag = addToZone ? { add_to_zone: true } : {};
      if (kind === "static" || kind === "dynamic") {
        return this.send({
          type: `${DOMAIN}/save_palette`, ...common, colors: f.colours.map(cloneColourStop), color_temperature: cloneColorTemp(this.ct),
          speed: kind === "static" ? DEFAULT_SPEED : f.speed, ...(this.own ? { palette_id: s.key } : {}), ...addFlag,
        }, true);
      }
      if (kind === "smart") {
        const { slots, transition } = this._preparedSlots();
        return this.send({
          type: `${DOMAIN}/save_smart_scene`, ...common, slots, transition,
          ...(this.own ? { scene_key: s.key } : {}), ...addFlag,
        });
      }
      if (kind === "saved") return this.send({ type: `${DOMAIN}/save_captured_scene`, ...common, ...(s ? { scene_key: s.key } : {}) });
      const liveCustomEdit = mode === "edit" && !this.previewed && activeZoneScene(this.hass, zid, this.selectEntityId)?.key === s?.key;
      return this.send({
        type: `${DOMAIN}/save_custom_effect`, ...common, ...(s ? { effect_key: s.key } : {}), base: f.base, brightness: f.bri, speed: f.speed,
        ...this.colourPayload(), ...addFlag,
      }, !liveCustomEdit);
    }

    async resetOverride() {
      const s = this.scene;
      const isGlobal = this.scope === "global";
      const name = isGlobal ? this.defaultName : (s.name || s.key);
      const question = isGlobal
        ? `Reset ${name} to the built-in default for all rooms?`
        : s.global_customized
          ? `Reset ${name} in this room to the All rooms setting?`
          : `Reset ${name} in this room to the built-in default?`;
      if (!(await confirmAction(question, "Reset"))) return;
      const live = activeZoneScene(this.hass, this.zid, this.selectEntityId)?.key === s.key;
      const msg = {
        type: `${DOMAIN}/save_zone_scene`,
        zone_id: this.zid,
        scene_key: s.key,
        scope: this.scope,
        reset: true,
        ...(this.kind === "effect" ? { apply: this.hasLights && live && !this.previewed } : {}),
      };
      this.send(msg, live && this.kind !== "smart" && !(this.kind === "effect" && !this.previewed));
    }

    async remove() {
      const s = this.scene;
      const name = s.name || s.key;
      const question = s.kind === "saved" ? `Delete ${name}?` : `Delete ${name} from all rooms?`;
      if (!(await confirmAction(question, "Delete"))) return;
      const [cmd, field] = { saved: ["delete_captured_scene", "scene_key"], smart: ["delete_smart_scene", "scene_key"],
        effect: ["delete_custom_effect", "effect_key"] }[s.kind] ?? ["delete_palette", "palette_id"];
      this.send({ type: `${DOMAIN}/${cmd}`, zone_id: this.zid, [field]: s.key });
    }

    // Sends one command. On a failure the editor stays open and the message goes to a toast.
    async send(msg, startScene = false, explicitKey = null) {
      if (this.busy) return;
      this.busy = true;
      clearTimeout(this.timer);
      this.sync();
      try {
        const res = await this.hass.callWS(msg);
        if (startScene && this.hasLights) {
          if (this.previewed) await this.endPreview(false);
          const targetKey = explicitKey ?? res?.scene_key ?? res?.palette_id ?? res?.effect_key ?? this.scene?.key;
          if (targetKey) await this.start(targetKey, msg.name ?? this.f.name.trim());
        }
        this._savedOrDeleted = true;
        this.sheet.close();
      } catch (err) {
        toast(errorText(err));
        this.busy = false;
        this.sync();
      }
    }

    // After saving or adding a scene, start it deterministically on the room's lights.
    async start(key, name) {
      const entityId = (await waitForZoneScene(this.zid, key, 1500))?.scene_entity_id;
      try {
        if (entityId) await this.hass.callService("scene", "turn_on", {}, { entity_id: entityId });
        else if (this.selectEntityId) await this.hass.callService("select", "select_option", { option: name }, { entity_id: this.selectEntityId });
      } catch (err) {
        toast(errorText(err));
      }
    }
  }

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
    .lp-fx-spd { --bar-h: 26px; --bar-r: 8px; }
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

  const openPickers = new Set();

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
      this._fxDraft = null;
      this._fxSpeedTouched = false;
      this._sceneTiles = [];
      this._scenesSig = null;
      this._fxGridSig = null;
      this._fxCtlSig = null;
      this._fxLastSpdPct = null;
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
      const attrs = entityState?.attributes;
      if (Array.isArray(attrs?.rgb_color) && attrs.rgb_color.length >= 3) return shownColour(attrs.rgb_color);
      if (typeof attrs?.color_temp_kelvin === "number" && Number.isFinite(attrs.color_temp_kelvin)) {
        return shownColour(kelvinToRgb(attrs.color_temp_kelvin));
      }
      const own = lampScene(this.entityId);
      if (own) return barColourState(own, this.zid, entityState, []).rgb;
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

    async _exitEffectIfActive() {
      if (!this._activeEffect()) return true;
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
      this._fxSpeedCtl.cancelThrottle();
      const seq = ++this._cmdSeq;
      const ok = await this._exitEffectIfActive();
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

    _sendEffect(draft) {
      if (this._closed || !this.hass || !draft?.base || this._isOffline()) return;
      ++this._cmdSeq;
      const bri = this._currentBrightnessPct();
      const msg = {
        type: `${DOMAIN}/set_lamp_effect`,
        zone_id: this.zid,
        entity_id: this.entityId,
        base: draft.base,
        speed: draft.speed,
        ...(bri ? { brightness: bri } : {}),
        ...effectColourPayload(draft),
      };
      catchToast(
        this.hass.callWS(msg),
        (err) => { if (isDeliveryError(err)) markLightUnresponsive(this.hass, this.entityId, { report: false }); },
      );
    }

    _stopEffect() {
      if (this._closed || !this.hass || this._isOffline()) return;
      ++this._cmdSeq;
      this._fxSpeedCtl.cancelThrottle();
      catchToast(
        this.hass.callWS({
          type: `${DOMAIN}/set_lamp_effect`,
          zone_id: this.zid,
          entity_id: this.entityId,
          base: null,
        }),
        (err) => { if (isDeliveryError(err)) markLightUnresponsive(this.hass, this.entityId, { report: false }); },
      );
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

    _isPresetActive(preset, draft) {
      return isEffectPresetActive(preset, draft, { hasColor: Boolean(this._caps?.hasColor), base: draft?.base });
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
      const activeEffect = shownOn ? this._activeEffect() : null;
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
          if (Array.isArray(attrs?.hs_color) && attrs.hs_color.length >= 2) {
            hs = { h: Number(attrs.hs_color[0]) || 0, s: Number(attrs.hs_color[1]) || 0 };
          } else if (Array.isArray(attrs?.rgb_color) && attrs.rgb_color.length >= 3) {
            const [h, s] = rgbToHsv(attrs.rgb_color);
            hs = { h, s: s * 100 };
          } else {
            hs = { h: 35, s: 60 };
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
        this._syncEffects(caps, activeEffect, unavailable, fxGrid, fxCtl);
      }

      // Scenes tab
      if (this._tab === "scenes") {
        this._syncScenes(zoneScenes, unavailable, scenesGrid);
      }
    }

    _syncEffects(caps, activeEffect, unavailable, fxGrid, fxCtl) {
      const activeBase = activeEffect || null;
      if (activeBase && !this._fxSpeedCtl.dragging && (!this._fxDraft || this._fxDraft.base !== activeBase)) {
        this._selectedEffectBase = activeBase;
        this._fxSpeedTouched = false;
        const presets = this._effectPresets(activeBase);
        this._fxDraft = this._draftFromPreset(activeBase, presets[0] || this._basesByKey.get(activeBase));
      }
      const chosenBase = activeBase || this._selectedEffectBase;

      const gridSig = JSON.stringify([caps.effectKeys, this._libraryLoaded]);
      if (gridSig !== this._fxGridSig) {
        this._fxGridSig = gridSig;
        const fxButtons = caps.effectKeys.map((base) => {
          const btn = mk(
            "button", { type: "button", className: "lp-fx-btn" },
            haIcon(this._effectBaseIcon(base)),
            mk("span", { textContent: this._effectBaseName(base) }),
          );
          btn.dataset.base = base;
          btn.addEventListener("click", () => {
            if (this._isOffline()) return;
            this._selectedEffectBase = base;
            this._fxSpeedTouched = false;
            const presets = this._effectPresets(base);
            this._fxDraft = this._draftFromPreset(base, presets[0] || this._basesByKey.get(base));
            this._fxCtlSig = null;
            this._sync();
            this._sendEffect(this._fxDraft);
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
      const spdPct = speedToSliderPct(draft.speed, range);
      const ctlSig = JSON.stringify([chosenBase, activeBase, unavailable, this._libraryLoaded, presets.map((p) => p.key), draft.white, draft.kelvin, draft.xy]);
      if (this._fxSpeedCtl.dragging) return;
      if (ctlSig === this._fxCtlSig && spdPct === this._fxLastSpdPct) return;
      this._fxCtlSig = ctlSig;
      this._fxLastSpdPct = spdPct;

      const parts = [];
      if (presets.length) {
        const chips = presets.map((p) => {
          const btn = chipButton(
            p.chip_name || p.name || "Default",
            () => {
              if (this._isOffline()) return;
              this._fxDraft = this._draftFromPreset(chosenBase, p);
              this._fxCtlSig = null;
              this._sync();
              this._sendEffect(this._fxDraft);
            },
            { pressed: this._isPresetActive(p, draft) },
          );
          btn.disabled = unavailable;
          return btn;
        });
        parts.push(mk("div", { className: "lp-fx-presets" }, ...chips));
      }
      const spdVal = mk("span", { className: "lp-pct", textContent: `${spdPct}%` });
      const spdSlider = mk("input", {
        type: "range", className: "lp-fx-spd", min: 0, max: 100, step: 1, value: spdPct, disabled: unavailable,
      });
      spdSlider.setAttribute("aria-label", "Effect speed");
      spdSlider.style.setProperty("--pct", `${spdPct}%`);
      spdSlider.addEventListener("input", () => {
        const v = Number(spdSlider.value);
        this._fxSpeedTouched = true;
        draft.speed = sliderPctToSpeed(v, range);
        spdSlider.style.setProperty("--pct", `${v}%`);
        spdVal.textContent = `${v}%`;
        this._fxSpeedCtl.input(draft);
      });
      spdSlider.addEventListener("change", () => {
        const v = Number(spdSlider.value);
        this._fxSpeedTouched = true;
        draft.speed = sliderPctToSpeed(v, range);
        spdSlider.style.setProperty("--pct", `${v}%`);
        spdVal.textContent = `${v}%`;
        this._fxSpeedCtl.commit(draft, { hold: false });
        this._sync();
      });
      parts.push(mk("label", { className: "lp-fx-row" }, mk("span", { className: "lp-fx-lbl", textContent: "Speed" }), spdSlider, spdVal));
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

  function watchRoomEntities(host, hass, getIds, ready) {
    if (!hass || !ready) {
      host._roomsAreasRef = hass?.areas ?? null;
      return;
    }
    const areasChanged = hass.areas !== host._roomsAreasRef;
    host._roomsAreasRef = hass.areas;
    const ids = (host._roomsWatchIds = host._roomsWatchIds || getIds());
    host._roomsStateTracker = host._roomsStateTracker || { _seen: null };
    if (areasChanged || statesChanged(host._roomsStateTracker, hass, ids)) checkRooms(hass);
  }

  const EDIT_ROW_CSS = `
    .tl.edit { box-sizing: border-box; min-width: 0; border-radius: 16px; background: var(--tt-card);
               box-shadow: var(--tt-ring, var(--tt-rim)), var(--tt-raise);
               display: flex; align-items: center; gap: 10px; height: 56px; min-height: 56px; padding: 0 14px;
               cursor: default; user-select: none; -webkit-user-select: none; -webkit-tap-highlight-color: transparent; }
    .tl.edit .room-ic { flex: none; --mdc-icon-size: 22px; width: 22px; height: 22px;
                        display: flex; align-items: center; justify-content: center; }
    .tl.edit .name { flex: 1; min-width: 0; font-size: 15px; font-weight: 600; line-height: 19px;
                     color: var(--primary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .tl.dragging { position: relative; z-index: 2; cursor: grabbing; translate: 0 -2px;
                   box-shadow: var(--tt-rim), 0 10px 24px -6px rgba(0, 0, 0, 0.35); }
    .handle { margin: 0 -10px 0 auto; flex: none; width: 44px; height: 44px; display: grid; place-items: center; border: 0;
              border-radius: 50%; background: none; color: var(--secondary-text-color); --mdc-icon-size: 22px;
              cursor: grab; touch-action: none; -webkit-tap-highlight-color: transparent; }
    .handle svg { display: block; width: 20px; height: 20px; }
    .tl.dragging .handle { cursor: grabbing; }`;

  function makeEditRow({ id, icon, name, badgeClass = "badge", handleTitle = "Drag to reorder", withHandle = true, focusable = true }) {
    const ic = haIcon(icon);
    ic.classList.add("room-ic");
    const row = mk(
      "div",
      { className: "tl edit" },
      mk("span", { className: badgeClass }, ic),
      mk("span", { className: "name", textContent: name }),
    );
    row.dataset.id = String(id);
    if (focusable) row.tabIndex = 0;
    if (withHandle) row.append(makeGripHandle(handleTitle));
    return row;
  }

  // ---- Room page -----------------------------------------------------------

  // One room: its header, scenes, lights and accessories.
  class ScenicZhaRoom extends ScenicZhaCard {
    _validate(config) {
      if (config?.zone_id == null || config.zone_id === "") throw new Error("zone_id is required");
    }

    getCardSize() {
      return 8;
    }

    set hass(hass) {
      const first = !this._hass;
      this._hass = hass;
      if (hass) roomsHass = hass;
      if (first && this._config) this._start();
      for (const child of this._children || []) child.hass = hass;
      for (const picker of openPickers) picker.setHass(hass);
      for (const routine of openRoutineSheets) routine.hass = hass;
      this._syncAutomations();
      this._maybeCheckRooms(hass);
    }

    _maybeCheckRooms(hass) {
      watchRoomEntities(this, hass, () => {
        const z = this._zone;
        return [...new Set([
          z.light_entity_id,
          ...(z.lamps ?? []).map((l) => l.entity_id),
          ...(z.plugs ?? []).map((p) => p.entity_id),
        ].filter(Boolean))];
      }, Boolean(this._zone));
    }

    _resetRoomWatch() {
      this._roomsWatchIds = null;
      this._roomsStateTracker = { _seen: null };
      this._roomsAreasRef = this._hass?.areas ?? null;
    }

    _trackSheet(sheet) {
      if (!sheet) return sheet;
      if (!this.isConnected) {
        sheet.close?.();
        return null;
      }
      if (!this._ownedSheets) this._ownedSheets = new Set();
      this._ownedSheets.add(sheet);
      sheet.addEventListener?.("close", () => this._ownedSheets?.delete(sheet), { once: true });
      return sheet;
    }

    _manageEsc = (ev) => {
      if (ev.key === "Escape" && this._managing && !openSheets.size) {
        this._setManaging(false);
        this._syncManageBtn();
      }
    };

    connectedCallback() {
      this._ro?.observe(this._body);
      window.addEventListener("keydown", this._manageEsc);
      if (this._hass && this._config) watchShared(this._hass, this);
    }

    _destroyBuilt() {
      for (const strip of this._strips || []) strip.destroy?.();
      this._acc?.sorter?.destroy?.();
      this._autos?.sorter?.destroy?.();
    }

    disconnectedCallback() {
      window.removeEventListener("keydown", this._manageEsc);
      unwatchShared(this);
      this._ro?.disconnect();
      this._destroyBuilt();
      const sheets = [...(this._ownedSheets || [])];
      this._ownedSheets?.clear();
      for (const sheet of sheets) sheet.close?.();
    }

    _start() {
      if (this.isConnected !== false) watchShared(this._hass, this);
      this._load();
    }

    async _load() {
      const token = (this._token = {});
      const setup = lastSetup || await loadSetup(this._hass).catch(() => null);
      const zone = token === this._token && findZone(setup, this._config);
      if (!zone) return;
      this._zone = zone;
      this._resetRoomWatch();
      this._display = zoneDisplay(zone, areaCounts(setup.zones));
      this._show();
    }

    _render() {
      this._destroyBuilt();
      this._children = [];
      this._strips = [];
      this._rows = [];
      this._zone = null;
      this._acc = null;
      this._autos = null;
      this._managing = false;
      this._ownedSheets = new Set();
      this._resetRoomWatch();
      this._scroll = this._scroll || new Map();
      this._root.innerHTML = `
        <style>
          ${TACTILE_CSS}
          ${ICON_BADGE_CSS}
          ${RUN_BTN_CSS}
          ${HA_SW_CSS}
          ${FOCUS_CSS}
          ${STRIP_CSS}
          ${TILE_CSS}
          :host { display: block; --pad: var(--scenic-zha-pad, 16px); }
          .body { padding: 0 var(--pad) 32px; }
          [hidden] { display: none !important; }
          .head { display: flex; align-items: center; gap: 6px; margin: 20px 0 6px; min-height: 28px; }
          .head h2 { flex: 1; margin: 0; font-size: 12px; font-weight: 600; line-height: 18px; letter-spacing: 0.08em;
                     text-transform: uppercase; color: var(--secondary-text-color); }
          .slot { display: inline-flex; align-items: center; gap: 8px; }
          ${HEAD_PEN_CSS}
          .scene-actions { display: flex; align-items: center; gap: 8px; margin-top: 2px; padding-left: 4px; }
          .sc-gal, .sc-add { border: 0; cursor: pointer; background: var(--tt-card); color: var(--primary-text-color);
                             box-shadow: var(--tt-rim), var(--tt-raise); -webkit-tap-highlight-color: transparent;
                             transition: translate 80ms, box-shadow 120ms, background-color 150ms; }
          .sc-gal:hover, .sc-add:hover { box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--primary-color) 45%, var(--divider-color)), var(--tt-raise); }
          .sc-gal:active, .sc-add:active { translate: 0 1px; box-shadow: var(--tt-rim), var(--tt-sink); }
          .sc-gal:focus { outline: none; }
          .sc-gal:focus-visible, .sc-add:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
          .sc-add:focus { outline: none; }
          .sc-gal { height: 36px; border-radius: 999px; padding: 0 14px 0 6px; display: inline-flex; align-items: center; gap: 8px;
                    font: inherit; font-size: 13px; font-weight: 600; }
          .sc-gal .trio { display: inline-flex; align-items: center; }
          .sc-gal .disc { position: relative; width: 22px; height: 22px; border-radius: 50%; overflow: hidden; flex: none;
                          box-shadow: 0 0 0 1.5px var(--tt-card), 0 1px 3px rgba(0, 0, 0, 0.22); }
          .sc-gal .disc + .disc { margin-left: -6px; }
          .sc-add { position: relative; width: 36px; height: 36px; padding: 0; border-radius: 50%; display: grid; place-items: center;
                    --mdc-icon-size: 20px; }
          .sc-add::before { content: ""; position: absolute; inset: -4px; border-radius: 50%; }
          /* A switch or remote: matches a scene card's centered medallion and 2-line label. */
          .sw { position: relative; box-sizing: border-box; height: 100%; border-radius: 16px; border: 0; cursor: pointer;
                padding: 12px 8px 10px; container-type: inline-size;
                display: flex; flex-direction: column; align-items: center; justify-content: flex-start; gap: 8px;
                text-align: center; background: var(--tt-card); box-shadow: var(--tt-rim), var(--tt-raise);
                color: var(--primary-text-color); font: inherit;
                user-select: none; -webkit-user-select: none; -webkit-tap-highlight-color: transparent;
                transition: translate 120ms, scale 120ms, box-shadow 160ms; }
          .sw:focus { outline: none; }
          .sw:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
          .sw:not([editing]):active { translate: 0 2px; scale: 0.985;
               box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.08), var(--tt-sink); }
          .sw .si { position: relative; width: 56px; height: 56px; border-radius: 50%; flex: none;
                    display: grid; place-items: center; --mdc-icon-size: 26px;
                    background: color-mix(in srgb, var(--primary-text-color) 7%, var(--tt-card));
                    color: color-mix(in srgb, var(--primary-text-color) 82%, transparent);
                    box-shadow: 0 3px 10px rgba(0, 0, 0, 0.16), inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 12%, transparent); }
          .sw .swn { width: 100%; font-size: 13px; font-weight: 500; line-height: 16px;
                     display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden;
                     overflow-wrap: break-word; color: var(--primary-text-color); }
          @container (max-width: 108px) {
            .sw .si { width: 50px; height: 50px; }
            .sw .swn { font-size: 12px; line-height: 15px; }
          }
          @media (prefers-reduced-motion: reduce) { .sw { transition: none !important; } }
          .sw[editing] { cursor: grab; gap: 6px; padding-top: 10px; box-shadow: var(--tt-rim), var(--tt-raise);
                         -webkit-touch-callout: none; }
          .sw[editing] .swn { display: block; white-space: nowrap; text-overflow: ellipsis; }
          .sw.dragging { cursor: grabbing; scale: 1.04; box-shadow: var(--tt-rim), 0 12px 28px -8px rgba(0, 0, 0, 0.45); }
          /* Full-width room automations rows; .handle is strictly scoped to .auto-list so .sw remote handles stay intact. */
          .auto-list { display: grid; grid-template-columns: 1fr; gap: 8px; }
          .auto-list .tl { display: flex; align-items: center; gap: 10px; min-height: 56px; padding: 8px 14px; }
          .auto-list .tl.on { background: color-mix(in srgb, var(--primary-color) 9%, var(--tt-card)); }
          .auto-list .tl.on .sub { color: color-mix(in srgb, var(--primary-color) 60%, var(--primary-text-color)); }
          .auto-list .tl:not(.on) .sub { opacity: 0.78; }
          .auto-list .tl.unavailable :is(.run-btn, .ha-sw) { pointer-events: none; }
          .auto-list .tl.edit { padding: 0 14px; }
          ${EDIT_ROW_CSS.replace(/^\s*\.handle\b/gm, "          .auto-list .handle").replace(/^\s*\.tl\.dragging\b/gm, "          .auto-list .tl.dragging")}
          .auto-list .handle { position: static; z-index: auto; left: auto; bottom: auto; opacity: 1; }
        </style>
        <div class="body"></div>`;
      this._body = this._root.querySelector(".body");
      this._body.addEventListener("scenic-zha-open-light", (ev) => {
        ev.stopPropagation();
        const lamps = Array.isArray(this._zone?.lamps) ? this._zone.lamps : [];
        const lamp = lamps.find((l) => l.entity_id === ev.detail.entity_id);
        if (lamp && this._hass) this._trackSheet(openLightPicker(this._hass, this._zone, lamp, { host: this })?.sheet);
      });
      this._ro?.disconnect();
      this._ro = new ResizeObserver(() => {
        const pad = parseFloat(getComputedStyle(this._body).paddingLeft) || 0;
        this._width = this._body.clientWidth - pad;
        this._size();
      });
      if (this.isConnected) this._ro.observe(this._body);
      if (this._hass) this._start();
    }

    _card(config) {
      const card = document.createElement(config.type.replace(/^custom:/, ""));
      card.setConfig(config);
      if (this._hass) card.hass = this._hass;
      this._children.push(card);
      return card;
    }

    _forget(card) {
      this._children = this._children.filter((c) => c !== card);
    }

    _section(title, content) {
      const slot = mk("span", { className: "slot" });
      const head = mk("div", { className: "head" }, mk("h2", { textContent: title }), slot);
      if (content.classList?.contains("strip")) attachScrollButtons(content, slot, title);
      return mk("section", {}, head, content);
    }

    _size() {
      if (!(this._width > 0)) return;
      const { cw, rh } = stripSizes(this._width);
      for (const strip of this._strips) strip.size(this._width);
      for (const row of this._rows) {
        row.style.setProperty("--cw", `${cw}px`);
        row.style.setProperty("--rh", `${rh}px`);
        row._syncScrollNav?.();
      }
    }

    _syncManageBtn() {
      if (!this._penBtn) return;
      syncEditPenButton(this._penBtn, this._managing, { editLabel: "Manage room", doneLabel: "Done managing room" });
    }

    _show() {
      const zone = this._zone;
      const lamps = Array.isArray(zone.lamps) ? zone.lamps : [];
      const zid = String(zone.zone_id);
      this._destroyBuilt();
      this._children = [];
      this._strips = [];
      this._rows = [];
      this._acc = null;
      this._autos = null;
      this._penBtn = null;
      this._sceneActions = null;
      this._body.replaceChildren();
      const strip = new SceneStrip(this, {
        zoneId: zid,
        roomName: this._display.name,
        selectEntityId: zone.select_entity_id,
        roomLight: zone.light_entity_id,
        memberEntities: lamps.map((l) => l.entity_id).filter(Boolean),
        dynamicSwitch: zone.dynamic_switch_entity_id || null,
        target: { kind: "room" },
        admin: Boolean(this._hass?.user?.is_admin),
      });
      strip.restoreScroll(this._scroll, `R:${zid}`);
      this._strips.push(strip);
      this._scenes = this._section("Scenes", strip.grid);
      if (strip.admin) {
        if (this._managing) strip.setEditing(true);
        const slot = this._scenes.querySelector(".slot");
        const penBtn = makeEditPenButton(this._managing, { editLabel: "Manage room", doneLabel: "Done managing room" });
        this._penBtn = penBtn;
        penBtn.addEventListener("click", () => {
          this._setManaging(!strip.editing);
          this._syncManageBtn();
        });
        slot.append(penBtn);

        const trio = makeTrioDiscs("span");
        const onSheet = (sheet) => this._trackSheet(sheet);
        const isAlive = () => Boolean(this.isConnected);
        const galBtn = mk("button", { type: "button", className: "sc-gal" }, trio, mk("span", { textContent: "Scene gallery" }));
        galBtn.addEventListener("click", () => this._trackSheet(addSceneSheet(
          this._hass,
          { zone_id: zid, name: this._display.name },
          { view: "gallery", rootView: "gallery", onSheet, isAlive },
        )));
        const addBtn = mk("button", { type: "button", className: "sc-add", title: "Create or add scene" }, haIcon("mdi:plus"));
        addBtn.setAttribute("aria-label", "Create or add scene");
        addBtn.addEventListener("click", () => this._trackSheet(addSceneSheet(
          this._hass,
          { zone_id: zid, name: this._display.name },
          { view: "hub", rootView: "hub", onSheet, isAlive },
        )));
        const actions = mk("div", { className: "scene-actions" }, galBtn, addBtn);
        actions.hidden = Boolean(this._config?.embedded) && !this._managing;
        this._sceneActions = actions;
        this._scenes.append(actions);
      } else {
        this._managing = false;
      }

      this._body.append(
        this._card({ ...zoneHead(zone, this._display, lastSetup?.zones), ...(this._config.back ? { back: true } : {}) }),
        this._scenes,
      );
      if (lamps.length > 0) {
        const row = this._row();
        for (const l of lamps) {
          row.append(this._card({
            type: "custom:scenic-zha-light-tile",
            entity: l.entity_id,
            ...(l.name ? { name: l.name } : {}),
            has_signify: Boolean(l.signify),
            hue_effects: Boolean(l.hue_effects),
            member_meta: { [l.entity_id]: { signify: Boolean(l.signify), dimmable: l.kind !== "on_off" } },
          }));
        }
        this._body.append(this._section("Lights", row));
      }
      const row = this._row();
      const accSorter = sortable(
        row,
        () => [...row.children],
        () => Boolean(this._managing),
        (order) => {
          changeShared(this._hass, { type: "set_zone_accessory_order", zone_id: zid, order }, (data) => {
            data.zone_accessory_orders = { ...(data.zone_accessory_orders || {}), [zid]: order };
          });
        },
        { autoScroll: true, onDrop: () => this._syncAccessories() },
      );
      this._acc = { section: this._section("Accessories", row), row, key: null, cards: [], sorter: accSorter };
      if (this._managing) {
        row.toggleAttribute("managing", true);
        accSorter.sync();
      }
      this._body.append(this._acc.section);
      const autoList = mk("div", { className: "auto-list" });
      const autoSorter = sortable(
        autoList,
        () => [...autoList.children],
        () => Boolean(this._managing),
        (order) => {
          changeShared(this._hass, { type: "set_automation_order", order }, (data) => {
            const baseline = (data.room_automations ?? []).map((a) => a.entity_id);
            data.automation_order = mergeAutomationOrder(data.automation_order ?? [], order, baseline);
          });
        },
        { handle: ".handle", onDrop: () => this._syncAutomations(true) },
      );
      this._autos = {
        section: this._section("Automations", autoList),
        list: autoList,
        sig: null,
        sorter: autoSorter,
        pendingKey: null,
        localeKey: null,
        tracker: { _seen: null },
      };
      if (this._managing) {
        autoList.toggleAttribute("managing", true);
        autoSorter.sync();
      }
      this._body.append(this._autos.section);
      this._sharedChanged();
      this._size();
    }

    _setManaging(on) {
      this._managing = Boolean(on);
      if (this._sceneActions) {
        this._sceneActions.hidden = Boolean(this._config?.embedded) && !this._managing;
      }
      this._strips[0]?.setEditing(this._managing);
      if (this._acc) {
        this._acc.row.toggleAttribute("managing", this._managing);
        this._acc.sorter.sync();
        this._syncAccessories();
      }
      if (this._autos) {
        this._autos.list.toggleAttribute("managing", this._managing);
        this._autos.sorter.sync();
        this._syncAutomations(true);
      }
    }

    // A one-row strip for lights and accessories.
    _row() {
      const row = mk("div", { className: "strip" });
      freeScroll(row, { skip: () => Boolean(this._managing) });
      this._rows.push(row);
      return row;
    }

    _sharedChanged() {
      const zone = this._zone;
      if (!zone || !this._body) return;
      const fresh = findZone(lastSetup, this._config);
      if (fresh && fresh !== zone) { // the setup was loaded afresh: lamps or names changed
        this._zone = fresh;
        this._resetRoomWatch();
        this._display = zoneDisplay(fresh, areaCounts(lastSetup.zones));
        return this._show();
      }
      const zid = String(zone.zone_id);
      const zoneScenes = shared.data?.zone_scenes?.[zid] ?? zone.scenes;
      const [strip] = this._strips;
      strip.sync(zoneScenes, shared.data?.layouts?.[zid]);
      // An admin keeps the section (and its Manage button) even with no scenes showing.
      this._scenes.hidden = !strip.count && !strip.admin;
      if (this._acc) this._syncAccessories();
      if (this._autos) this._syncAutomations(true);
      for (const child of this._children) child.refreshShared?.();
    }

    _syncAccessories() {
      const zone = this._zone;
      const zid = String(zone.zone_id);
      const acc = this._acc;
      if (acc.sorter?.isDragging()) return;
      const managing = Boolean(this._managing);
      const switches = (shared.data?.switches ?? []).filter((sw) => (sw.zone_ids ?? []).map(String).includes(zid));
      const plugs = mergeZonePlugs(zone.plugs, shared.data?.labelled_plugs?.[zid]);
      const combined = applyEntityOrder(
        [
          ...switches.map((sw) => ({ kind: "switch", id: sw.entity_id, sw })),
          ...plugs.map((plug) => ({ kind: "plug", id: plug.entity_id, plug })),
        ],
        shared.data?.zone_accessory_orders?.[zid],
        (item) => item.id,
      );
      const key = JSON.stringify([managing, switches, plugs, combined.map((item) => item.id)]);
      if (key === acc.key) return;
      acc.key = key;
      for (const card of acc.cards) this._forget(card);
      acc.cards = [];
      const children = combined.map((item) => {
        if (item.kind === "switch") {
          const sw = item.sw;
          const tile = mk(
            "button",
            { type: "button", className: "sw" },
            mk("span", { className: "si" }, haIcon(sw.kind === "tap_dial" ? "mdi:knob" : "mdi:light-switch")),
            mk("span", { className: "swn", textContent: sw.name }),
          );
          tile.dataset.id = sw.entity_id;
          tile.toggleAttribute("editing", managing);
          if (managing) tile.append(makeGripHandle());
          tile.addEventListener("click", () => { if (!tile.hasAttribute("editing")) this._openSwitch(sw); });
          return tile;
        }
        const plug = item.plug;
        const card = this._card({
          type: "custom:scenic-zha-light-tile",
          entity: plug.entity_id,
          ...(plug.name ? { name: plug.name } : {}),
          plug: true,
        });
        card.dataset.id = plug.entity_id;
        card.toggleAttribute("editing", managing);
        card.tabIndex = managing ? 0 : -1;
        card.replaceChildren(...(managing ? [makeGripHandle()] : []));
        acc.cards.push(card);
        return card;
      });
      keepFocus(this, managing, acc.row, () => {
        acc.row.replaceChildren(...children);
        return acc.row;
      });
      acc.section.hidden = !acc.row.children.length;
      acc.row._syncScrollNav?.();
    }

    // A read-only panel: the scenes (and turn-off targets) a switch's buttons run.
    _openSwitch(sw) {
      const detached = sw.kind === "detached_switch";
      const heading = mk("div", {
        textContent: sw.kind === "tap_dial" ? "Buttons" : detached ? "Toggles" : "Steps through",
        style: "font-size: 14px; font-weight: 500; color: var(--secondary-text-color);",
      });
      const listEl = mk("ol", {
        style: "list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 10px;",
      });
      const items = sw.scenes ?? [];
      if (detached && !items.length) {
        const swatch = mk("span", {
          style: "width: 28px; height: 28px; border-radius: 8px; flex: none; display: flex; align-items: center; justify-content: center; background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08); outline: 1px solid var(--divider-color); outline-offset: -1px;",
        });
        const ic = haIcon("mdi:lightbulb-outline");
        ic.style.cssText = "color: var(--secondary-text-color); --mdc-icon-size: 16px;";
        swatch.append(ic);
        listEl.append(mk(
          "li",
          { style: "display: flex; align-items: center; gap: 12px; font-size: 14px;" },
          swatch,
          mk("span", { textContent: "Last state" }),
        ));
      }
      items.forEach((item, i) => {
        const swatch = mk("span", {
          style: "width: 28px; height: 28px; border-radius: 8px; flex: none; overflow: hidden; outline: 1px solid var(--divider-color); outline-offset: -1px;",
        });
        let label = "Empty";
        if (item?.kind === "off") {
          swatch.style.cssText += " display: flex; align-items: center; justify-content: center; background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08);";
          const ic = haIcon("mdi:power");
          ic.style.cssText = "color: var(--secondary-text-color); --mdc-icon-size: 16px;";
          swatch.append(ic);
          label = item.name;
        } else {
          const full = item && shared.data?.zone_scenes?.[item.zone_id]?.find((s) => s.key === item.key);
          const wash = full ? sceneLook(sceneColours(full, String(item.zone_id)), { raw: full.kind === "effect" })["--wash"] : "none";
          swatch.style.background = `${wash}, var(--card-background-color)`;
          const swImgUrl = full ? sceneImageUrl(full) : null;
          if (swImgUrl) {
            const img = mk("img", {
              alt: "", loading: "lazy", decoding: "async", src: swImgUrl,
              style: "width: 100%; height: 100%; object-fit: cover; display: block;",
            });
            img.addEventListener("error", () => img.remove());
            swatch.append(img);
          }
          if (item?.off) label = `${item.name} · Off ${item.off}`;
          else label = item?.name || "Empty";
        }
        listEl.append(mk(
          "li",
          { style: "display: flex; align-items: center; gap: 12px; font-size: 14px;" },
          ...(detached ? [] : [mk("span", { textContent: String(i + 1), style: "width: 20px; color: var(--secondary-text-color);" })]),
          swatch,
          mk("span", { textContent: label }),
        ));
      });
      const body = mk("div", { style: "padding: 8px 24px" }, heading, listEl);
      let sheet = null;
      const footer = sheetFooter([
        this._hass?.user?.is_admin && sw.config_id && penButton("Edit in Home Assistant", () => {
          sheet.close();
          openHaEditor("automation", sw.config_id);
        }),
        textButton("Close", () => sheet.close()),
      ]);
      sheet = openSheet({ title: sw.name, body, footer });
      this._trackSheet(sheet);
    }

    _syncAutomations(force = false) {
      const box = this._autos;
      const zone = this._zone;
      if (!box || !zone || box.sorter?.isDragging()) return;
      const zid = String(zone.zone_id);
      const states = this._hass?.states ?? {};
      const items = roomAutomationsFor(zid);
      const ids = items.map((a) => a.entity_id);
      const watchIds = [...new Set([...ids, ...items.flatMap((a) => summaryHelperIds(a.summary))])];
      const pendingKey = ids.map((id) => `${id}:${routinePending.get(id)?.value ?? ""}`).join(",");
      const localeKey = `${this._hass?.locale?.language || ""}|${this._hass?.locale?.time_format || ""}`;
      const changed = !this._hass || statesChanged(box.tracker, this._hass, watchIds);
      if (!force && box.pendingKey === pendingKey && box.localeKey === localeKey && !changed) return;
      box.pendingKey = pendingKey;
      box.localeKey = localeKey;
      const managing = Boolean(this._managing);
      const list = items.map((item) => {
        const id = item.entity_id;
        const st = states[id];
        const off = !st || st.state === "unavailable";
        const on = routineOn(id, st);
        const script = entityDomain(id) === "script";
        const running = !off && !script && on && Number(st?.attributes?.current) > 0;
        const summaryText = formatRoutineSummary(item, { hass: this._hass, zoneId: zid });
        const subText = off
          ? "Unavailable"
          : script
            ? (on ? "Running" : "Script")
            : summaryText
              ? (running ? `Running · ${summaryText}` : summaryText)
              : (running ? "Running" : (on ? "On" : "Off"));
        return {
          id,
          name: st?.attributes?.friendly_name || id,
          icon: automationIcon(id, st, item.summary),
          on,
          off,
          script,
          subText,
        };
      });
      const sig = JSON.stringify(
        managing ? [true, list.map(({ id, name, icon }) => [id, name, icon])] : [false, list],
      );
      if (sig === box.sig) return;
      box.sig = sig;
      box.section.hidden = !list.length;
      const children = managing
        ? list.map((r) => makeEditRow({ id: r.id, icon: r.icon, name: r.name, badgeClass: "badge auto-ic" }))
        : list.map((r) => {
          const ic = haIcon(r.icon);
          ic.classList.add("room-ic");
          const badge = mk("span", { className: "badge auto-ic" }, ic);
          const meta = mk(
            "span",
            { className: "meta" },
            mk("span", { className: "name", textContent: r.name }),
            mk("span", { className: "sub", textContent: r.subText }),
          );
          const openBtn = mk("button", { type: "button", className: "open" }, badge, meta);
          openBtn.setAttribute("aria-label", `Open ${r.name}`);
          openBtn.addEventListener("click", (ev) => { ev.stopPropagation(); this._openRoutine(r.id); });
          const ctrl = makeRoutineControl({
            id: r.id,
            isScript: r.script,
            getHass: () => this._hass,
            title: r.script ? `Run ${r.name}` : undefined,
          });
          ctrl.setAttribute("aria-label", `${r.script ? "Run" : "Toggle"} ${r.name}`);
          if (!r.script) ctrl.checked = r.on;
          ctrl.disabled = r.off;
          const tile = mk("div", { className: `tl${r.on ? " on" : ""}${r.off ? " unavailable" : ""}` }, openBtn, ctrl);
          tile.dataset.id = r.id;
          tile.addEventListener("click", (ev) => {
            if (ev.target.closest(".ha-sw, .run-btn")) return;
            ev.stopPropagation();
            this._openRoutine(r.id);
          });
          return tile;
        });
      keepFocus(this, managing, box.list, () => {
        box.list.replaceChildren(...children);
        return box.list;
      });
    }

    _openRoutine(entityId) {
      const routine = document.createElement("scenic-zha-routine");
      routine.setConfig({ type: "custom:scenic-zha-routine", entity_id: entityId, zone_id: String(this._zone.zone_id), sheet: true });
      if (this._hass) routine.hass = this._hass;
      const label = this._hass?.states?.[entityId]?.attributes?.friendly_name || entityId;
      const sheet = openSheet({ title: "", label, body: routine });
      this._trackSheet(sheet);
      routine.addEventListener("scenic-zha-close", () => sheet.close());
      openRoutineSheets.add(routine);
      sheet.addEventListener("close", () => openRoutineSheets.delete(routine));
    }
  }

  function roomTileSubtitle(s, { house = false, dimmable = true } = {}) {
    if (s?.unavailable) return s.unresponsive ? "Not responding" : "Unavailable";
    const offlineNote = s?.useGroupCounts && s.offlineCount > 0 ? `${s.offlineCount} offline` : null;
    if (!s?.shownOn) {
      const base = house && s?.useGroupCounts ? "All lights off" : "Off";
      return [base, offlineNote].filter(Boolean).join(" · ");
    }
    const level = s.dragged != null ? s.dragged : s.pct;
    const prefix = house && s.useGroupCounts && !s.scene
      ? (s.onCount > 0 && s.availCount > 0 ? `${s.onCount} of ${s.availCount} on` : "On")
      : (s.scene?.name || null);
    const main = [prefix, level ? `${level}%` : (!dimmable && !prefix ? "On" : null)].filter(Boolean).join(" · ") || "On";
    return [main, offlineNote].filter(Boolean).join(" · ");
  }

  // The overview's tactile card surface and metadata layout, shared by room and routine tiles.
  const TILE_CSS = `
    .tl { box-sizing: border-box; min-width: 0; border-radius: 16px; cursor: pointer;
          background: var(--tt-card); box-shadow: var(--tt-ring, var(--tt-rim)), var(--tt-raise);
          user-select: none; -webkit-user-select: none; -webkit-tap-highlight-color: transparent;
          transition: translate 80ms, box-shadow 120ms, background 180ms; }
    .tl:not(.edit):not(.unavailable):active:not(:has(input:active, .light:active, .ha-sw:active, .run-btn:active, .handle:active)) {
          translate: 0 1px; box-shadow: var(--tt-ring, var(--tt-rim)), var(--tt-sink); }
    .tl.unavailable { opacity: 0.5; cursor: default; }
    button.open { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px;
                  border: 0; background: none; padding: 0; margin: 0; text-align: left;
                  font: inherit; color: inherit; cursor: pointer; -webkit-tap-highlight-color: transparent; }
    button.open:focus { outline: none; }
    button.open:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; border-radius: 8px; }
    .room-ic { flex: none; --mdc-icon-size: 22px; width: 22px; height: 22px;
               display: flex; align-items: center; justify-content: center; }
    .meta { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
    .name { min-width: 0; font-size: 15px; font-weight: 600; line-height: 19px; color: var(--primary-text-color);
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .sub { min-width: 0; font-size: 12px; line-height: 14px; font-variant-numeric: tabular-nums;
           color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }`;

  // A room's 2-row HA-native card in the overview: left circular icon badge toggles it,
  // tapping the title/card opens the room, and the bottom slider dims it directly. When on,
  // it carries a faint tint of the running scene's colours (or of the lit lights). The app
  // marks the open room with `sel`.
  class ScenicZhaRoomTile extends ScenicZhaLightBar {
    _render() {
      this._settle();
      this._clearDragged();
      this._propBase = null;
      this._root.innerHTML = `
        <style>
          ${TACTILE_CSS}
          ${ICON_BADGE_CSS}
          ${SLIDER_CSS}
          ${TILE_CSS}
          :host { display: block; --light-rgb: ${AMBER}; --bar-h: 22px; --bar-r: 4px; --thumb-sz: 18px; --thumb-mt: -5px; --thumb-shadow-def: 0 1px 4px rgba(0, 0, 0, 0.35); }
          .tl { display: flex; flex-direction: column; align-items: stretch; gap: 0; padding: 10px 14px 8px; }
          .tl.plain { padding: 10px 14px; }
          .tl.on { background: var(--tint), var(--tt-card); }
          :host([house]) .name { font-size: 16px; }
          :host([sel]) .tl.on { --tt-ring: inset 0 0 0 1.5px color-mix(in srgb, rgb(var(--light-rgb)) 52%, var(--primary-text-color)); }
          :host([sel]) .tl:not(.on) {
            --tt-ring: inset 0 0 0 1.5px color-mix(in srgb, var(--primary-text-color) 38%, var(--divider-color));
            background: color-mix(in srgb, var(--primary-text-color) 5%, var(--tt-card));
          }
          .top { display: flex; align-items: center; gap: 10px; min-height: 40px; }
          .tl.on .sub { color: color-mix(in srgb, rgb(var(--light-rgb)) 30%, var(--primary-text-color)); }
          .tl:not(.on) input[type="range"] { --fill: 150, 150, 150; --thumb: transparent; --thumb-shadow: none; }
          input[type="range"] { flex: none; display: block; width: 100%; --bar-h: 22px; margin-top: 6px; }
          ${THIN_SLIDER_CSS}
          [hidden] { display: none !important; }
        </style>
        <div class="tl">
          <div class="top">
            <button type="button" class="badge light"><ha-icon class="room-ic"></ha-icon></button>
            <button type="button" class="open">
              <span class="meta"><span class="name"></span><span class="sub"></span></span>
            </button>
          </div>
          <input type="range" min="1" max="100" step="1">
        </div>`;
      const $ = (sel) => this._root.querySelector(sel);
      this._el = {
        card: $(".tl"),
        open: $(".open"),
        light: $(".light"),
        icon: $(".room-ic"),
        name: $(".name"),
        sub: $(".sub"),
        slider: $("input"),
      };
      this._el.light.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (!this._el.card.classList.contains("unavailable")) this._toggle();
      });
      const openRoom = () => {
        this.dispatchEvent(new CustomEvent("scenic-zha-open", {
          bubbles: true, composed: true, detail: { kind: "room", id: this._config.zone_id },
        }));
      };
      this._el.open.addEventListener("click", (ev) => { ev.stopPropagation(); openRoom(); });
      this._el.card.addEventListener("click", (ev) => {
        if (ev.target.closest(".light") || ev.target.closest("input")) return;
        ev.stopPropagation();
        openRoom();
      });
      this._wireSlider(this._el.slider);
      // Using the slider doesn't open the room.
      this._el.slider.addEventListener("click", (ev) => ev.stopPropagation());
    }

    _paint(s) {
      const { card, open, light, icon, name, sub, slider } = this._el;
      const label = this._name();
      icon.setAttribute("icon", this._icon(s));
      name.textContent = label;
      open.setAttribute("aria-label", `Open ${label}`);
      light.disabled = s.unavailable;
      light.setAttribute("aria-pressed", String(s.shownOn));
      light.setAttribute("aria-label", `Toggle ${label}`);
      this._paintSlider(s);
      card.classList.toggle("plain", slider.hidden);
      sub.textContent = roomTileSubtitle(s, {
        house: Boolean(this._config.umbrella),
        dimmable: !slider.hidden,
      });
      this._paintTint(s);
    }
  }

  function scrollingAncestor(el) {
    let node = el;
    while (node) {
      if (node.scrollHeight > node.clientHeight + 1) {
        const oy = typeof getComputedStyle === "function" ? getComputedStyle(node).overflowY : "";
        if (oy === "auto" || oy === "scroll" || oy === "overlay") return node;
      }
      node = node.parentElement || node.getRootNode?.()?.host || null;
    }
    return document.scrollingElement || document.documentElement || null;
  }

  function navigateHa(path) {
    history.pushState(null, "", path);
    window.dispatchEvent(new CustomEvent("location-changed"));
  }

  // The dashboard: the overview of rooms beside the open room (two panes from
  // 870 px wide), or one pane at a time on a phone. It loads the setup itself
  // and retries while Home Assistant starts, as the light card does.
  class ScenicZhaApp extends ScenicZhaCard {
    _render() {
      clearTimeout(this._retryTimer);
      this._overviewSorter?.destroy();
      this._overviewSorter = null;
      this._tries = 0;
      this._token = null;
      this._setup = null;
      this._built = null;
      this._shown = undefined;
      this._cur = null;
      this._tiles = [];
      this._editing = false;
      this._detail = null;
      this._roomsAreasRef = null;
      this._roomsStateTracker = { _seen: null };
      this._roomsWatchIds = null;
      this._overviewScroll = null;
      this._scrollTarget = null;
      this._root.innerHTML = `
        <style>
          :host { display: block; }
          [hidden] { display: none !important; }
          .note { padding: 16px; color: var(--secondary-text-color); }
          .note-links { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 12px; }
          .note-links a { color: var(--primary-color); font-weight: 500; text-decoration: none; }
          .note-links a:hover { text-decoration: underline; }
          .app { display: flex; }
          .app.two { height: calc(100vh - var(--header-height, 56px)); height: calc(100dvh - var(--header-height, 56px) - var(--safe-area-inset-top, 0px)); }
          .left { box-sizing: border-box; flex: 1; min-width: 0; padding: 16px; }
          .two .left { flex: none; width: 400px; padding: 24px; overflow-y: auto; border-right: 1px solid var(--divider-color); }
          .right { flex: 1; min-width: 0; }
          .two .right { overflow-y: auto; }
          /* on a phone an open page fills the screen, so a swipe anywhere below it still goes back */
          .app:not(.two) .right { min-height: calc(100vh - var(--header-height, 56px)); min-height: calc(100dvh - var(--header-height, 56px) - var(--safe-area-inset-top, 0px)); }
          .col { --scenic-zha-pad: 16px; }
          .two .col { max-width: 648px; padding-top: 24px; --scenic-zha-pad: 24px; }
          .house { display: grid; gap: 8px; margin-bottom: 0; }
          .rooms { display: grid; grid-template-columns: 1fr; gap: 8px; }
          ${TACTILE_CSS}
          ${BADGE_BASE_CSS}
          ${FOCUS_CSS}
          ${EDIT_ROW_CSS}
          ${HEAD_PEN_CSS}
          .head { display: flex; align-items: center; gap: 6px; margin: 24px 0 10px; min-height: 28px; }
          .left > .head:first-child { margin-top: 0; }
          h2 { flex: 1; margin: 0; font-size: 12px; font-weight: 600; line-height: 18px; letter-spacing: 0.08em;
               text-transform: uppercase; color: var(--secondary-text-color); }
        </style>
        <div class="note" hidden></div>
        <div class="app" hidden><div class="left"></div><div class="right"><div class="col"></div></div></div>`;
      const $ = (sel) => this._root.querySelector(sel);
      this._el = { note: $(".note"), app: $(".app"), left: $(".left"), right: $(".right"), col: $(".col") };
      this._el.app.addEventListener("scenic-zha-open", (ev) => {
        ev.preventDefault();
        this._open(ev.detail.id);
      });
      this._el.col.addEventListener("scenic-zha-back", (ev) => {
        ev.stopPropagation();
        this._back();
      });
      // Touch events, not pointer events: a browser cancels the pointer when it
      // starts scrolling, but a touch still ends with touchend.
      this._el.right.addEventListener("touchstart", this._swipeStart, { passive: true });
      this._el.right.addEventListener("touchend", this._swipeEnd, { passive: true });
      this._el.right.addEventListener("touchcancel", () => (this._swipe = null), { passive: true });
      if (this._hass) this._load();
    }

    set hass(hass) {
      const first = !this._hass;
      this._hass = hass;
      if (first && this._config) this._load();
      for (const child of [...(this._tiles || []), this._detail]) if (child) child.hass = hass;
      for (const picker of openPickers) picker.setHass(hass);
      for (const routine of openRoutineSheets) routine.hass = hass;
      this._maybeCheckRooms(hass);
    }

    _maybeCheckRooms(hass) {
      if (hass) roomsHass = hass;
      watchRoomEntities(this, hass, () => [...new Set(lastSetup.zones.flatMap((z) => [
        z.light_entity_id,
        ...(z.lamps ?? []).map((l) => l.entity_id),
        ...(z.plugs ?? []).map((p) => p.entity_id),
      ]).filter(Boolean))], Boolean(lastSetup));
    }

    _editEsc = (ev) => {
      if (ev.key === "Escape" && this._editing && !openSheets.size) {
        const hadFocus = Boolean(this._el.left?.contains(this._root?.activeElement));
        this._editing = false;
        this._renderOverview();
        if (hadFocus) this._el.left.querySelector(".head .pen")?.focus();
      }
    };

    connectedCallback() {
      this._ro?.disconnect();
      this._ro = new ResizeObserver(() => {
        const two = this.clientWidth >= 870;
        if (two === this._two) return;
        this._two = two;
        this._show();
      });
      this._ro.observe(this);
      window.addEventListener("popstate", this._pop);
      window.addEventListener("keydown", this._editEsc);
      if (!this._hass || !this._config) return;
      if (this._setup) watchShared(this._hass, this);
      else if (!this._token) this._load();
    }

    disconnectedCallback() {
      clearTimeout(this._retryTimer);
      this._token = null;
      this._overviewSorter?.destroy();
      this._overviewSorter = null;
      closeAllSheets();
      unwatchShared(this);
      this._ro?.disconnect();
      window.removeEventListener("popstate", this._pop);
      window.removeEventListener("keydown", this._editEsc);
    }

    _note(text = "", links = []) {
      const nodes = [];
      if (text) nodes.push(mk("div", { textContent: text }));
      if (links.length) {
        nodes.push(mk("div", { className: "note-links" }, ...links.map(([label, path]) => {
          const a = mk("a", { href: path, textContent: label });
          a.addEventListener("click", (ev) => { ev.preventDefault(); navigateHa(path); });
          return a;
        })));
      }
      this._el.note.replaceChildren(...nodes);
      this._el.note.hidden = !text;
      this._el.app.hidden = Boolean(text);
    }

    _load() {
      return retryLoad(this, (setup) => {
        if (!setup) return false;
        this._setup = setup;
        this._built = null;
        this._roomsWatchIds = null;
        this._roomsStateTracker = { _seen: null };
        if (this.isConnected !== false) watchShared(this._hass, this);
        this._build();
        return true;
      }, () => {
        const starting = this._hass.config?.state !== "RUNNING";
        this._note(
          starting ? "Scenic-ZHA is starting…" : "Scenic-ZHA isn't set up.",
          starting ? [] : [["Open Scenic-ZHA integration", "/config/integrations/integration/scenic_zha"]],
        );
      });
    }

    // Rooms are found automatically: when they change, checkRooms loads a fresh setup.
    _sharedChanged() {
      if (!this._setup) return;
      if (lastSetup && lastSetup !== this._setup) {
        this._setup = lastSetup;
        this._built = null;
        this._roomsWatchIds = null;
        this._roomsStateTracker = { _seen: null };
      } else if (!shared.data) return;
      this._build();
      for (const tile of this._tiles || []) tile.refreshShared?.();
    }

    _build() {
      const zones = this._setup.zones || [];
      this._note(
        zones.length ? "" : "No rooms yet. Create a ZHA group or configure Scenic-ZHA to add rooms.",
        zones.length ? [] : [
          ["Configure ZHA groups", "/config/zha/groups"],
          ["Open Scenic-ZHA integration", "/config/integrations/integration/scenic_zha"],
        ],
      );
      const rooms = defaultRoomOrder(zones);
      const order = shared.data?.room_order;
      if (Array.isArray(order) && order.length) {
        const at = (z) => {
          const i = order.indexOf(String(z.zone_id));
          return i < 0 ? order.length : i;
        };
        rooms.sort((a, b) => at(a) - at(b));
      }
      const houses = zones.filter((z) => z.umbrella);
      const ordered = [...houses, ...rooms];
      if (this._cur && !ordered.some((z) => String(z.zone_id) === this._cur.id)) this._cur = null;
      const key = ordered.map((z) => z.zone_id).join();
      if (key === this._built) return;
      this._built = key;
      const counts = areaCounts(zones);
      this._tiles = ordered.map((zone) => {
        const tile = document.createElement("scenic-zha-room-tile");
        tile.toggleAttribute("house", Boolean(zone.umbrella));
        tile.setConfig(zoneHead(zone, zoneDisplay(zone, counts), zones));
        if (this._hass) tile.hass = this._hass;
        return tile;
      });
      this._order = ordered;
      this._renderOverview(houses.length);
      this._show();
    }

    _isAdmin() {
      return Boolean(this._hass?.user?.is_admin);
    }

    // Whole House first, then the Rooms heading (an admin gets inline Edit/Done) and the
    // rooms; every tile is one full-width row. Edit swaps in flat grip tiles so rooms
    // drag by their handle.
    _renderOverview(houseCount = this._houses) {
      this._houses = houseCount;
      const admin = this._isAdmin();
      const editing = admin && this._editing;
      let tiles = this._tiles;
      if (editing) {
        tiles = this._tiles.map((tile, i) => makeEditRow({
          id: this._order[i].zone_id,
          icon: tile._config.icon,
          name: tile._config.name,
          withHandle: i >= houseCount,
          focusable: i >= houseCount,
        }));
      }
      this._overviewSorter?.destroy();
      this._overviewSorter = null;
      const rooms = mk("div", { className: "rooms" }, ...tiles.slice(houseCount));
      if (editing) {
        this._overviewSorter = sortable(rooms, () => [...rooms.children], () => this._editing, (ids) => {
          const order = [...this._order.slice(0, houseCount).map((z) => String(z.zone_id)), ...ids];
          changeShared(this._hass, { type: "set_room_order", order }, (data) => { data.room_order = order; });
        }, { handle: ".handle" });
        this._overviewSorter.sync();
      }
      const head = mk("div", { className: "head" }, mk("h2", { textContent: "Rooms" }));
      if (admin) {
        const penBtn = makeEditPenButton(editing, { editLabel: "Edit order", doneLabel: "Done editing order" });
        penBtn.addEventListener("click", () => {
          const hadFocus = this._root?.activeElement === penBtn;
          this._toggleEdit();
          if (hadFocus) this._el.left.querySelector(".head .pen")?.focus();
        });
        head.append(penBtn);
      }
      // A room moved with the arrow keys re-renders the list: its new row keeps the focus.
      keepFocus(this, editing, ".left > .rooms", () => {
        this._el.left.replaceChildren(
          ...(houseCount ? [mk("div", { className: "house" }, ...tiles.slice(0, houseCount))] : []),
          head,
          rooms,
        );
        return rooms;
      });
    }

    _toggleEdit() {
      this._editing = !this._editing;
      this._renderOverview();
    }

    // What the right pane (or the phone's full screen) shows: the opened
    // page, or on desktop the first room until another is picked.
    _current() {
      const first = this._order?.[0];
      return this._cur || (this._two && first ? { kind: "room", id: String(first.zone_id) } : null);
    }

    // The open room's tile gets the outline, on desktop.
    _mark() {
      const cur = this._two && this._current();
      for (const tile of this._tiles) {
        tile.toggleAttribute("sel", Boolean(cur && cur.id === tile._config.zone_id));
      }
    }

    _show() {
      if (!this._setup || !this._el) return;
      const { app, left, right, col } = this._el;
      const cur = this._current();
      app.classList.toggle("two", Boolean(this._two));
      left.hidden = !this._two && Boolean(this._cur);
      right.hidden = !this._two && !this._cur;
      this._mark();
      const key = cur && `room:${cur.id}:${Boolean(this._two)}`;
      if (key === this._shown) return;
      this._shown = key;
      this._detail = null;
      col.replaceChildren();
      right.scrollTop = 0;
      if (cur) {
        const page = document.createElement("scenic-zha-room");
        page.setConfig({
          type: "custom:scenic-zha-room",
          zone_id: cur.id,
          back: !this._two,
        });
        if (this._hass) page.hass = this._hass;
        col.append(page);
        this._detail = page;
        if (!this._two) {
          const scroller = this._scrollTarget || scrollingAncestor(right);
          if (scroller) scroller.scrollTop = 0;
        }
      } else if (!this._two && this._overviewScroll != null) {
        const top = this._overviewScroll;
        const scroller = this._scrollTarget || scrollingAncestor(left);
        this._overviewScroll = null;
        const restore = () => { if (scroller) scroller.scrollTop = top; };
        restore();
        if (typeof requestAnimationFrame === "function") requestAnimationFrame(restore);
      }
    }

    // On a phone the room page gets its own history entry, so the system back gesture returns to the overview.
    _open(id) {
      if (!this._two) {
        const nextState = {
          ...history.state,
          scenicZha: true,
          room: String(id),
        };
        if (!this._cur) {
          const scroller = scrollingAncestor(this._el.left);
          this._scrollTarget = scroller;
          this._overviewScroll = scroller ? scroller.scrollTop : (window.scrollY || 0);
          history.pushState(nextState, "");
        } else {
          history.replaceState(nextState, "");
        }
      }
      this._cur = { kind: "room", id: String(id) };
      this._show();
    }

    _back() {
      if (!this._two && history.state?.scenicZha) {
        history.back();
        return;
      }
      this._cur = null;
      this._show();
    }

    // A one-finger swipe to the right presses the page's visible back arrow. It
    // starts only on plain page or a strip scrolled to its start (light tiles
    // included: their brightness drag is up and down only), not on Manage
    // strips, sliders, drag handles, form fields or open sheets.
    _swipeStart = (ev) => {
      const skip = ".strip[managing], input, textarea, select, ha-textfield, ha-select, .handle";
      this._swipe = null;
      if (ev.touches.length !== 1 || this._editing || document.querySelector("scenic-zha-sheet")) return;
      const path = ev.composedPath();
      if (path.some((n) => n.matches?.(skip))) return;
      if (path.find((n) => n.matches?.(".strip"))?.scrollLeft > 0) return;
      const t = ev.touches[0];
      this._swipe = { x: t.clientX, y: t.clientY, t: ev.timeStamp };
    };

    _swipeEnd = (ev) => {
      const s = this._swipe;
      this._swipe = null;
      const t = ev.changedTouches[0];
      if (!s || !t || ev.touches.length) return;
      const dx = t.clientX - s.x;
      if (dx < 72 || Math.abs(t.clientY - s.y) > dx / 2 || ev.timeStamp - s.t > 600) return;
      // The first back arrow that is shown (a hidden one has no box).
      const find = (root) => {
        for (const node of root.querySelectorAll("*")) {
          const hit = node.matches(".back") && node.getClientRects().length ? node : node.shadowRoot && find(node.shadowRoot);
          if (hit) return hit;
        }
        return null;
      };
      find(this._el.col)?.click();
    };

    // Handle Room -> Overview back navigation and close open sheets.
    _pop = () => {
      closeAllSheets();
      const st = history.state;
      if (st?.scenicZha) {
        if (st.room != null && (!this._cur || this._cur.kind !== "room" || this._cur.id !== String(st.room))) {
          this._cur = { kind: "room", id: String(st.room) };
          this._show();
        }
        return;
      }
      if (!this._cur) return;
      this._cur = null;
      this._show();
    };
  }

  // ---- Light card, for any dashboard ---------------------------------------

  class ScenicZhaLightCard extends ScenicZhaCard {
    setConfig(config) {
      if (!config?.zone_id && !config?.entity) {
        throw new Error("Choose a Scenic-ZHA room or light entity");
      }
      clearTimeout(this._retryTimer);
      this._retryTimer = null;
      this._config = config;
      this._inner = null;
      this._token = null;
      this._tries = 0;
      this._build();
    }

    disconnectedCallback() {
      clearTimeout(this._retryTimer);
      this._retryTimer = null;
      this._token = null;
    }

    set hass(hass) {
      this._hass = hass;
      if (this._inner) this._inner.hass = hass;
      else if (!this._token) this._build();
    }

    getCardSize() {
      return 6;
    }

    _build() {
      return retryLoad(this, (setup) => {
        const zone = setup && findZone(setup, this._config);
        if (!zone) return false;
        this._inner = document.createElement("scenic-zha-room");
        this._inner.setConfig({ type: "custom:scenic-zha-room", zone_id: String(zone.zone_id), embedded: true });
        this._inner.hass = this._hass;
        this.replaceChildren(this._inner);
        return true;
      }, (setup) => {
        this.replaceChildren(mk("ha-card", {
          style: "padding: 16px;",
          textContent: setup ? "Scenic-ZHA room not found." : "Scenic-ZHA isn't set up.",
        }));
      });
    }

    static async getStubConfig(hass) {
      const setup = lastSetup || (hass ? await loadSetup(hass).catch(() => null) : null);
      if (setup?.zones?.length) {
        const zone = setup.zones.find((z) => !z.umbrella) || setup.zones[0];
        return { zone_id: String(zone.zone_id) };
      }
      const light = Object.keys(hass?.states || {}).find((id) => id.startsWith("light."));
      return { entity: light || "" };
    }

    static getConfigElement() {
      return document.createElement("scenic-zha-light-card-editor");
    }
  }

  class ScenicZhaLightCardEditor extends HTMLElement {
    setConfig(config) {
      this._config = config;
      this._render();
    }

    disconnectedCallback() {
      clearTimeout(this._zoneRetryTimer);
      this._zoneRetryTimer = null;
    }

    set hass(hass) {
      this._hass = hass;
      if (!this._zonesLoaded && !this._loadingZones && !this._zoneRetryTimer && (this._zoneLoadTries || 0) < 3) {
        this._loadZones();
      }
      this._render();
    }

    async _loadZones() {
      if (!this._hass || this._loadingZones) return;
      this._loadingZones = true;
      const force = !this._refreshedOnce;
      this._refreshedOnce = true;
      try {
        const setup = await loadSetup(this._hass, force);
        this._zones = setup?.zones || [];
        this._zonesLoaded = true;
        this._zoneLoadTries = 0;
        this._render();
      } catch (err) {
        this._zonesLoaded = false;
        this._zoneLoadTries = (this._zoneLoadTries || 0) + 1;
        if (this._zoneLoadTries < 3) {
          this._zoneRetryTimer = setTimeout(() => {
            this._zoneRetryTimer = null;
            if (this.isConnected && !this._zonesLoaded && !this._loadingZones) this._loadZones();
          }, CARD_RETRY_S * 1000);
        }
      } finally {
        this._loadingZones = false;
      }
    }

    _schema() {
      if (this._zones?.length) {
        const counts = areaCounts(this._zones);
        const options = this._zones.map((z) => ({
          value: String(z.zone_id),
          label: zoneDisplay(z, counts).name,
        }));
        return [{
          name: "zone_id",
          selector: { select: { mode: "dropdown", options } },
        }];
      }
      return [{
        name: "entity",
        selector: { entity: { filter: { domain: "light" } } },
      }];
    }

    _formData() {
      if (this._zones?.length) {
        const matched = findZone({ zones: this._zones }, this._config);
        return { zone_id: matched ? String(matched.zone_id) : (this._config.zone_id ?? "") };
      }
      return { entity: this._config.entity ?? "" };
    }

    _render() {
      if (!this._hass || !this._config) return;
      if (!this._form) {
        this._form = document.createElement("ha-form");
        const labels = { zone_id: "Room", entity: "Light" };
        this._form.computeLabel = (field) => labels[field.name] || field.name;
        this._form.addEventListener("value-changed", (ev) => {
          const value = ev.detail.value || {};
          const { zone_id: _zoneId, entity: _entity, ...rest } = this._config || {};
          const config = { ...rest, type: this._config.type };
          if (value.zone_id) config.zone_id = value.zone_id;
          else if (value.entity) config.entity = value.entity;
          this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
        });
        this.appendChild(this._form);
      }
      this._form.hass = this._hass;
      const schemaKey = this._zones?.length ? `zones:${this._zones.map((z) => z.zone_id).join(",")}` : "entity";
      if (this._schemaKey !== schemaKey) {
        this._schemaKey = schemaKey;
        this._form.schema = this._schema();
      }
      const data = this._formData();
      const dataKey = JSON.stringify(data);
      if (this._dataKey !== dataKey) {
        this._dataKey = dataKey;
        this._form.data = data;
      }
    }
  }

  // ---- Custom elements & card picker registration --------------------------

  window.__scenicZhaStrategy = ScenicZhaStrategy;
  for (const [tag, cls] of [
    ["ll-strategy-dashboard-scenic-zha", ScenicZhaStrategy],
    ["scenic-zha-light-card", ScenicZhaLightCard],
    ["scenic-zha-light-card-editor", ScenicZhaLightCardEditor],
    ["scenic-zha-light-bar", ScenicZhaLightBar],
    ["scenic-zha-light-tile", ScenicZhaLightTile],
    ["scenic-zha-room", ScenicZhaRoom],
    ["scenic-zha-scene-tile", ScenicZhaSceneTile],
    ["scenic-zha-app", ScenicZhaApp],
    ["scenic-zha-room-tile", ScenicZhaRoomTile],
    ["scenic-zha-routine", ScenicZhaRoutine],
    ["scenic-zha-sheet", ScenicZhaSheet],
  ]) {
    if (!customElements.get(tag)) customElements.define(tag, cls);
  }
  window.customCards = window.customCards || [];
  if (!window.customCards.some((c) => c.type === "scenic-zha-light-card")) {
    window.customCards.push({
      type: "scenic-zha-light-card",
      name: "Scenic-ZHA Light",
      description: "One room: on/off, brightness and scenes.",
      preview: true,
    });
  }

  // ---- Our colours in Home Assistant's own light cards -----------------------
  //
  // Opt-in, through the "Recolour Home Assistant light cards" switch. Home
  // Assistant works out a light's colour inside the tile card's and the light
  // dialog's brightness slider's render() and writes it as an inline CSS
  // variable. That code can't be replaced, so we wrap each element's updated()
  // (Lit calls it after every render, before the browser paints, so nothing
  // flickers). If the colour Home Assistant just wrote is exactly what its own
  // rule gives for the light's rgb_color, we write shownColour's instead.
  // Anything we don't recognise is left alone. If Home Assistant's colours stop
  // matching its known rule, or we throw, we put its colours back and stop
  // until the switch is turned on again.

  /**
   * Patches HA's tile card and light brightness slider `updated()` hooks to apply
   * `colour()` when the inline CSS variable matches HA's own RGB formula, with
   * automatic back-off and full restoration on mismatch or error.
   */
  function createLightRecolour({ colour, log = console, maxErrors = 3, maxMissStreak = 12 }) {
    // Home Assistant's rule (hui-tile-card and ha-state-control-light-brightness):
    // in HSV, a saturation under 0.1 sets the value to 225, under 0.4 lifts the saturation to 0.4.
    const haRule = (rgb) => {
      let [h, s, v] = rgbToHsv(rgb);
      if (s < 0.1) v = 225;
      else if (s < 0.4) s = 0.4;
      return hsvToRgb(h, s, v);
    };
    const fromHex = (text) => {
      const m = /^#([0-9a-f]{6})$/i.exec(text);
      return m ? [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)) : null;
    };
    const close = (a, b) => a.every((n, i) => Math.abs(n - b[i]) <= 2);
    const validRgb = (v) => Array.isArray(v) && v.length >= 3 && v.slice(0, 3).every((n) => Number.isFinite(n));

    // find: the element Home Assistant writes the colour on; props: the variables it writes.
    // skip: the card has a colour of its own set by the user.
    const TARGETS = [
      {
        tag: "hui-tile-card", // icon, border, ripple and the brightness slider feature all use --tile-color
        props: ["--tile-color"],
        find: (el) => el.shadowRoot?.querySelector('ha-card[style*="--tile-color"]'),
        stateObj: (el) => (el._config?.entity ? el.hass?.states?.[el._config.entity] : undefined),
        skip: (el) => Boolean(el._config?.color),
      },
      {
        tag: "ha-state-control-light-brightness", // the big slider in a light's dialog
        props: ["--control-slider-color", "--control-slider-background"],
        find: (el) => el.shadowRoot?.querySelector('ha-control-slider[style*="--control-slider-color"]'),
        stateObj: (el) => el.stateObj,
        skip: () => false,
      },
    ];

    const info = { active: false, backedOff: false, reason: "", matched: 0, missed: 0, errors: 0 };
    let missStreak = 0;
    const installed = new Map(); // tag -> { proto, wrapper, previous }
    const pending = new Set(); // tags waiting for customElements.whenDefined
    const original = new WeakMap(); // node -> { prop: Home Assistant's value }
    const ours = new WeakMap(); // node -> { prop: the value we wrote }
    const touched = new Set(); // WeakRefs, to restore without walking the page
    let pruneAt = 200;
    const tracked = new WeakSet();
    const memo = new Map();

    const newHex = (rgb) => {
      const key = rgb.slice(0, 3).join(",");
      if (!memo.has(key)) {
        const out = colour(rgb.slice(0, 3));
        if (!validRgb(out)) throw new Error("colour() didn't return an rgb triple");
        if (memo.size > 500) memo.clear();
        memo.set(key, hex(out));
      }
      return memo.get(key);
    };

    function backOff(reason) {
      if (info.backedOff) return;
      info.backedOff = true;
      info.reason = reason;
      log.warn?.(`Scenic-ZHA: light cards are back in Home Assistant's own colours (${reason}).`);
      restoreAll();
    }

    function apply(target, el) {
      if (!info.active || info.backedOff) return;
      try {
        if (target.skip(el)) return;
        const node = target.find(el);
        const rgb = target.stateObj(el)?.attributes?.rgb_color;
        if (!node || !validRgb(rgb)) return; // off, a dimmer-only lamp, or a shape we don't know
        const known = haRule(rgb.slice(0, 3));
        for (const prop of target.props) {
          const current = node.style.getPropertyValue(prop).trim();
          const mine = ours.get(node)?.[prop];
          if (current === mine) continue; // not rewritten this render
          const seen = fromHex(current);
          if (!seen) continue; // var(--state-…) and the like: not a light colour
          if (!close(seen, known)) {
            info.missed += 1;
            if (++missStreak >= maxMissStreak) return backOff("Home Assistant's light colours changed");
            continue;
          }
          info.matched += 1;
          missStreak = 0;
          const hex = newHex(rgb);
          original.set(node, { ...original.get(node), [prop]: current });
          ours.set(node, { ...ours.get(node), [prop]: hex });
          if (!tracked.has(node)) {
            tracked.add(node);
            if (touched.size >= pruneAt) {
              for (const ref of touched) {
                if (!ref.deref()) touched.delete(ref);
              }
              pruneAt = Math.max(200, touched.size * 2);
            }
            touched.add(new WeakRef(node));
          }
          node.style.setProperty(prop, hex);
        }
      } catch (err) {
        if (++info.errors >= maxErrors) backOff(`errors: ${err?.message ?? err}`);
      }
    }

    function restoreAll() {
      pruneAt = 200;
      for (const ref of touched) {
        const node = ref.deref();
        if (!node) continue;
        tracked.delete(node);
        try {
          const saved = original.get(node);
          for (const [prop, mine] of Object.entries(ours.get(node) ?? {})) {
            // Only undo what is still ours: if Home Assistant wrote since, its value stands.
            if (node.style.getPropertyValue(prop).trim() === mine) node.style.setProperty(prop, saved[prop]);
          }
          original.delete(node);
          ours.delete(node);
        } catch { /* nothing to undo */ }
      }
      touched.clear();
    }

    function wrap(target, ctor) {
      const proto = ctor?.prototype;
      if (!proto || installed.has(target.tag)) return;
      if (typeof proto.updated !== "function" || typeof proto.requestUpdate !== "function") {
        log.warn?.(`Scenic-ZHA: ${target.tag} isn't what it used to be, so its colours are left alone.`);
        return;
      }
      const previous = Object.getOwnPropertyDescriptor(proto, "updated") ?? null;
      const inherited = proto.updated;
      const wrapper = function (...args) {
        try {
          return inherited.apply(this, args);
        } finally {
          apply(target, this); // never throws
        }
      };
      Object.defineProperty(proto, "updated", { value: wrapper, writable: true, configurable: true });
      installed.set(target.tag, { proto, wrapper, previous });
    }

    function unwrap(tag) {
      const rec = installed.get(tag);
      // Another script wrapped on top of ours: leave ours in place (it does nothing while off) and
      // keep its record, so turning back on reuses it instead of stacking a second wrapper.
      if (!rec || rec.proto.updated !== rec.wrapper) return;
      installed.delete(tag);
      if (rec.previous) Object.defineProperty(rec.proto, "updated", rec.previous);
      else delete rec.proto.updated;
    }

    // Re-render the elements already on the page so they take (or drop) our colours at once.
    function sweep() {
      const tags = new Set(TARGETS.map((t) => t.tag));
      const walk = (root, depth) => {
        if (depth > 40) return;
        for (const el of root.querySelectorAll("*")) {
          if (tags.has(el.localName) && typeof el.requestUpdate === "function") el.requestUpdate();
          if (el.shadowRoot) walk(el.shadowRoot, depth + 1);
        }
      };
      try { walk(document, 0); } catch { /* best effort */ }
    }

    function enable() {
      if (!window.customElements || typeof WeakRef !== "function") return false;
      Object.assign(info, { active: true, backedOff: false, reason: "", errors: 0 });
      missStreak = 0;
      for (const target of TARGETS) {
        if (installed.has(target.tag) || pending.has(target.tag)) continue;
        const ctor = customElements.get(target.tag);
        if (ctor) wrap(target, ctor);
        else {
          // Defined late: the dialog's slider only when a light's dialog first opens.
          pending.add(target.tag);
          customElements.whenDefined(target.tag).then(() => {
            pending.delete(target.tag);
            if (!info.active || info.backedOff) return;
            wrap(target, customElements.get(target.tag));
            sweep(); // a slider already on the page (the dialog that defined it) takes our colours now
          });
        }
      }
      sweep();
      return true;
    }

    function disable() {
      info.active = false;
      restoreAll();
      for (const tag of [...installed.keys()]) unwrap(tag);
      sweep();
    }

    return { enable, disable, status: () => ({ ...info }) };
  }

  // ---- Overview Lights redirect -------------------------------------------

  const OVERVIEW_LIGHTS_RE = /^\/(?:light|(?:home|lovelace)\/lights?)(?:\/|$)/;

  function isOverviewLightsPath(pathname, targetPath) {
    if (typeof pathname !== "string" || typeof targetPath !== "string" || !targetPath.trim()) return false;
    const norm = (p) => p.replace(/\/+$/, "") || "/";
    const p = norm(pathname);
    const t = norm(targetPath.trim());
    if (t === "/" || p === "/" || p === t || p.startsWith(`${t}/`)) return false;
    return OVERVIEW_LIGHTS_RE.test(p);
  }

  /**
   * Intercepts Home Assistant's built-in Overview Lights routes and redirects them
   * to a validated root-relative `targetPath` while preserving query parameters.
   */
  function createOverviewLightsRedirect({
    win = window,
    loc = globalThis.location,
    hist = globalThis.history,
    makeEvent = (type, detail) => new CustomEvent(type, { detail }),
  } = {}) {
    let active = false;
    let redirecting = false;
    let target = null;
    const check = () => {
      if (!active || redirecting || !target || !loc || !isOverviewLightsPath(loc.pathname, target)) {
        return false;
      }
      redirecting = true;
      try {
        hist.replaceState(null, "", `${target}${loc.search || ""}`);
        win.dispatchEvent(makeEvent("location-changed", { replace: true }));
        return true;
      } finally {
        redirecting = false;
      }
    };
    const enable = (targetPath) => {
      const clean = typeof targetPath === "string" ? targetPath.trim().replace(/\/+$/, "") : "";
      if (!clean || !clean.startsWith("/") || /^\/[\/\\]/.test(clean)) {
        disable();
        return false;
      }
      target = clean;
      if (!active) {
        active = true;
        win.addEventListener("location-changed", check);
        win.addEventListener("popstate", check);
      }
      return check();
    };
    const disable = () => {
      target = null;
      if (!active) return;
      active = false;
      win.removeEventListener("location-changed", check);
      win.removeEventListener("popstate", check);
    };
    return { enable, disable, check, status: () => ({ active, target }) };
  }

  const uiState = { dashboardPath: null, redirectEnabled: false, applyRedirect: null };

  // Follows Configure > Home Assistant options live for every page.
  async function followUiOptions() {
    const hass = await pageHass();
    if (!hass) return;
    const recolour = createLightRecolour({ colour: shownColour });
    const redirect = createOverviewLightsRedirect();
    window.__scenicZhaRecolour = recolour; // for checking from the browser console
    window.__scenicZhaOverviewRedirect = redirect;
    let recolourOn = false;
    const setRecolour = (want) => {
      if (want === recolourOn) return;
      recolourOn = want;
      if (want) recolour.enable();
      else recolour.disable();
    };
    const applyRedirect = () => {
      if (uiState.redirectEnabled && uiState.dashboardPath) redirect.enable(uiState.dashboardPath);
      else redirect.disable();
    };
    uiState.applyRedirect = applyRedirect;
    let onWake = null;
    const clearWake = () => {
      if (!onWake) return;
      if (typeof window !== "undefined") window.removeEventListener?.("online", onWake);
      if (typeof document !== "undefined") document.removeEventListener?.("visibilitychange", onWake);
      onWake = null;
    };
    const subscribe = (tries = 0) => {
      clearWake();
      const conn = document.querySelector("home-assistant")?.hass?.connection || hass.connection;
      conn.subscribeMessage((msg) => {
        setRecolour(Boolean(msg.recolour_light_cards));
        uiState.redirectEnabled = Boolean(msg.redirect_overview_lights);
        uiState.dashboardPath = msg.dashboard_path || null;
        applyRedirect();
      }, { type: `${DOMAIN}/ui_options` }).catch(() => {
        if (tries < SHARED_TRIES) {
          setTimeout(() => subscribe(tries + 1), SHARED_RETRY_S * 1000);
          return;
        }
        onWake = (ev) => {
          if (ev?.type === "visibilitychange" && typeof document !== "undefined" && document.visibilityState !== "visible") return;
          clearWake();
          subscribe(0);
        };
        if (typeof window !== "undefined") window.addEventListener?.("online", onWake);
        if (typeof document !== "undefined") document.addEventListener?.("visibilitychange", onWake);
      });
    };
    subscribe();
  }

  if (!window.scenicZhaUiOptionsFollowing) {
    window.scenicZhaUiOptionsFollowing = true;
    followUiOptions();
  }

  // ---- Adding the dashboard ------------------------------------------------

  async function pageHass() {
    for (let i = 0; i < 120; i++) {
      const hass = document.querySelector("home-assistant")?.hass;
      if (hass?.connection && hass.user) return hass;
      await new Promise((r) => setTimeout(r, 1000));
    }
    return null;
  }

  async function addDashboard() {
    const hass = await pageHass();
    if (!hass?.user.is_admin) return;
    let setup = null;
    for (let i = 0; i < 20 && !setup; i++) {
      setup = await loadSetup(hass, false, { preload: false }).catch(() => null);
      if (!setup) await new Promise((r) => setTimeout(r, 15000));
    }
    if (!setup?.add_dashboard) return;
    const { claimed } = await hass.callWS({ type: `${DOMAIN}/claim_dashboard` }).catch(() => ({}));
    if (!claimed) return;
    try {
      const dashboards = await hass.callWS({ type: "lovelace/dashboards/list" });
      for (const d of dashboards) {
        const config = await hass.callWS({ type: "lovelace/config", url_path: d.url_path }).catch(() => null);
        if (config?.strategy?.type === STRATEGY) return;
      }
      const taken = dashboards.some((d) => d.url_path === "lights") || hass.panels?.lights;
      const urlPath = taken ? "scenic-zha-lights" : "lights";
      await hass.callWS({
        type: "lovelace/dashboards/create", url_path: urlPath, allow_single_word: true, mode: "storage",
        title: "Lights", icon: "mdi:lamps", show_in_sidebar: true, require_admin: false,
      });
      await hass.callWS({ type: "lovelace/config/save", url_path: urlPath, config: { strategy: { type: STRATEGY } } });
      uiState.dashboardPath = `/${urlPath}`;
      uiState.applyRedirect?.();
    } catch (err) {
      hass.callWS({ type: `${DOMAIN}/claim_dashboard`, release: true }).catch(() => {});
    }
  }

  if (!window.scenicZhaAddingDashboard) {
    window.scenicZhaAddingDashboard = true;
    addDashboard();
  }

  // tests/js/test_frontend.js sets this before loading the script, to reach its helpers.
  const testExports = {
    rgbToHsv, hsvToRgb, shownColour, sceneLook, effectStops, controlWidgetKind, SceneEditor, ScenicZhaStrategy,
    DYNAMIC_SPEED_STEPS, DEFAULT_SPEED, nearestDynamicSpeedStep, dynamicSpeedFromStep,
    groupLibraryScenes, subCategoriesForSplit, matchesSubCategory,
    matchesLibrarySearch, sceneImageUrl, preloadSceneImages, stripRows, stripSizes,
    gallerySectionRows, buildGallerySections, buildEffectSections,
    createLightRecolour, isOverviewLightsPath, createOverviewLightsRedirect, applyEntityOrder, roomAutomationsFor, mergeAutomationOrder, formatClockTime, formatSolarOffset, formatWeekdays, formatRoutineSummary, summaryHelperIds, automationIcon, sceneOrder, sortable, freeScroll, shared, watchShared, unwatchShared, subscribeShared, dropShared, loadSetup, checkRooms, attachScrollButtons,
    pctToBri, scaleBrightnessProportional, ScenicZhaLightBar, changeShared, waitForZoneScene, normalizeSmartSlot, parseSlotTime, smartFixedMinGapSeconds, smartSlotNominalMinutes, sortSmartSlots,
    roomTileSubtitle, smartCardSlotStops,
    CT_ONLY_EFFECTS, ALL_EFFECT_KEYS, wheelPointToHs, hsToWheelPct,
    ctSliderFractionToKelvin, kelvinToCtSliderFraction, ctDiscPointToKelvin, lampCapabilities, initialPickerTab, kelvinQuickChips,
    zoneHead, mergeZonePlugs, indexLibraryEffects, filterEffectPresets,
    LightPickerSheet, ScenicZhaRoutine, ScenicZhaSheet, shouldDismissSheetDrag, toggleRoutine, routineOn,
    ScenicZhaRoomTile, ScenicZhaSceneTile, ScenicZhaLightTile, ScenicZhaApp,
    isStateUnavailable, isLampUnresponsive, isLightOffline, isDeliveryError,
    markLightUnresponsive, clearLocalUnresponsive, reconcileUnresponsive, localUnresponsive,
  };
  if (globalThis.__scenicZhaTest) Object.assign(globalThis.__scenicZhaTest, testExports);
})();
