// ZHA Scenes's Lights dashboard, loaded on every page while ZHA Scenes is set
// up (which is also how the dashboard gets added: see the end).
//
// A dashboard strategy (`strategy: {type: custom:zha-scenes}`) that builds the
// Lights dashboard from ZHA Scenes's zones (`zha_scenes/config`) every time it
// loads, so new zones, rooms, and scenes appear without editing anything.
// Also defines its cards:
//   custom:zha-scenes-light-bar   a zone or lamp bar (slide to dim): tap to
//                                 toggle, optional dynamic playback button,
//                                 hold any bar for its light dialog
//   custom:zha-scenes-scene-tile  a scene tile (smart, standard, saved, effect,
//                                 or palette) that lights up while active
//   custom:zha-scenes-rooms       collapsible, reorderable zone blocks, each
//                                 headed by a bar over sub-lights and scenes
//   custom:zha-scenes-automations linked Home Assistant automations and scripts
//                                 with inline timer and helper controls
//   custom:zha-scenes-light-card  one zone block for any dashboard, in the card
//                                 picker
//
// Each zone's scene order/visibility and live smart-scene slots are shared
// across dashboards via websocket (`zha_scenes/subscribe`); block order and
// collapsed state are kept per signed-in user.

(() => {
  const DOMAIN = "zha_scenes";
  const STRATEGY = "custom:zha-scenes";
  const HOLD_MS = 500;
  // How long a tap or drag shows optimistically before the lights report it.
  const PENDING_MS = 5000;
  // Scene tiles to a row.
  const PER_ROW = 4;
  // How long a finger holds still before picking up a draggable item.
  const PICK_UP_MS = 250;
  // Retry timing while Home Assistant is starting (three minutes).
  const SHARED_RETRY_S = 5;
  const SHARED_TRIES = 36;
  const CARD_RETRY_S = 5;
  const CARD_TRIES = 36;

  // ---- Colours -------------------------------------------------------------

  // How a light's colour shows on its icon, its slider, and its scene's tile:
  // the RGB colour the bulb reports, with pale colours boosted to at least 40%
  // saturation so they read clearly, and near-whites softened to light grey.
  // Lights with no colour show as amber, Home Assistant's colour for on.
  const AMBER = [255, 193, 7];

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

  function shownColour(rgb) {
    if (!Array.isArray(rgb)) return AMBER;
    const [h, rawS, rawV] = rgbToHsv(rgb);
    let s = rawS;
    let v = rawV;
    if (s < 0.1) v = 225;
    else if (s < 0.4) s = 0.4;
    return hsvToRgb(h, s, v);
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
      if (!Array.isArray(raw) || raw.length < 3) continue;
      const shown = shownColour(raw);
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
      ? scene.rgb_colors.filter((c) => Array.isArray(c) && c.length >= 3)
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

  function effectStops(scene) {
    const raw = rawEffectChip(scene);
    const white = isWhiteEffectChip(raw, scene);
    const chip = white ? raw : shownColour(raw);
    const base = scene?.base || scene?.key || "";
    const preset = Number(scene?.preset) || 1;
    const isCustom = scene?.source === "custom";
    return { chip, white, stops: effectBarGradient(base, preset, chip, white, isCustom) };
  }

  function liveLightStates(entityState, onMembers) {
    if (onMembers.length) return onMembers;
    return entityState?.state === "on" ? [entityState] : [];
  }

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
      const validRaw = Array.isArray(raw) ? raw.filter((c) => Array.isArray(c) && c.length >= 3) : [];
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
  const chipInk = (rgb) => inkFor(shownColour(rgb));

  function gradientStops(colours, alpha, upTo = 100) {
    const last = colours.length - 1;
    return colours
      .map((c, i) => `rgba(${c}, ${alpha(i / last).toFixed(2)}) ${Math.round((i / last) * upTo)}%`)
      .join(", ");
  }

  // How a scene tile looks, from its scene's colours (as shown): a tint that
  // runs through them, a fill for while it's on, a swatch, and the ink that
  // reads on the fill and swatch (white on dark ones).
  function sceneLook(rgbs, { raw = false } = {}) {
    const valid = Array.isArray(rgbs) ? rgbs.filter((c) => Array.isArray(c) && c.length >= 3) : [];
    const colours = raw
      ? (valid.length ? valid.map((c) => [...c]) : [AMBER])
      : (rgbs?.length ? rgbs : [null]).map(shownColour);
    if (colours.length === 1) colours.push(colours[0]);
    return {
      "--tint": `linear-gradient(115deg, ${gradientStops(colours, (f) => 0.32 - 0.28 * f, 85)})`,
      "--fill": `linear-gradient(115deg, ${gradientStops(colours, (f) => 1 - 0.25 * f, 100)})`,
      "--swatch": `radial-gradient(circle at 35% 30%, rgba(255, 255, 255, 0.55), transparent 60%),
        conic-gradient(from 200deg, ${[...colours, colours[0]].map((c) => `rgb(${c})`).join(", ")})`,
      "--ink": inkFor(average(colours)),
    };
  }

  // ---- Setup & zone helpers ------------------------------------------------

  let setupAsked = null;
  let lastSetup = null;

  function loadSetup(hass, force = false) {
    if (force || !setupAsked) {
      setupAsked = hass.callWS({ type: `${DOMAIN}/config` }).then((setup) => {
        lastSetup = setup;
        return setup;
      }).catch((err) => {
        setupAsked = null;
        throw err;
      });
    }
    return setupAsked;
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

  function zoneBlock(zone, counts) {
    const display = zoneDisplay(zone, counts);
    const lamps = Array.isArray(zone.lamps) ? zone.lamps : [];
    const lampIds = lamps.map((l) => l.entity_id).filter(Boolean);
    const hasMembers = lampIds.length > 1 || (zone.is_group && lampIds.length === 1 && lampIds[0] !== zone.light_entity_id);
    const head = {
      type: "custom:zha-scenes-light-bar",
      entity: zone.light_entity_id,
      ...(hasMembers ? {
        member_entities: lampIds,
        member_meta: Object.fromEntries(
          lamps
            .filter((l) => l.entity_id)
            .map((l) => [l.entity_id, { signify: Boolean(l.signify), dimmable: l.kind !== "on_off" }]),
        ),
      } : {}),
      name: display.name,
      icon: display.icon,
      expandable: true,
      heading: true,
      zone_id: String(zone.zone_id),
      select_entity_id: zone.select_entity_id || null,
      scenes: zone.scenes || [],
      ...(zone.has_dynamic && zone.dynamic_switch_entity_id ? { dynamic_switch: zone.dynamic_switch_entity_id } : {}),
      has_signify: Boolean(zone.has_signify),
    };
    const scenes = (zone.scenes || []).map((scene) => ({
      type: "custom:zha-scenes-scene-tile",
      zone_id: String(zone.zone_id),
      scene,
      select_entity_id: zone.select_entity_id,
    }));
    const block = {
      id: String(zone.zone_id),
      head,
      scenes,
      select_entity_id: zone.select_entity_id || null,
      lights: lampIds.length ? lampIds : (zone.light_entity_id ? [zone.light_entity_id] : []),
    };
    if (!zone.umbrella && lamps.length > 1) {
      block.sub = lamps.map((lamp) => ({
        type: "custom:zha-scenes-light-bar",
        entity: lamp.entity_id,
        ...(lamp.name ? { name: lamp.name } : {}),
        sub: true,
        has_signify: Boolean(lamp.signify),
      }));
    }
    return block;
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

  // ---- Dashboard strategy --------------------------------------------------

  function mainView(setup) {
    const zones = setup.zones || [];
    const counts = areaCounts(zones);
    const umbrellas = zones.filter((z) => z.umbrella);
    const roomZones = zones.filter((z) => !z.umbrella).sort((a, b) => {
      const fa = a.floor_level ?? Infinity;
      const fb = b.floor_level ?? Infinity;
      if (fa !== fb) return fa - fb;
      return zoneDisplay(a, counts).name.localeCompare(zoneDisplay(b, counts).name);
    });

    const sections = [];
    if (umbrellas.length) {
      sections.push({
        type: "grid",
        cards: [{
          type: "custom:zha-scenes-rooms",
          rooms: umbrellas.map((z) => zoneBlock(z, counts)),
          toolbar: false,
          layout_key: "zha_scenes_home",
        }],
      });
    }
    if (roomZones.length) {
      sections.push({
        type: "grid",
        column_span: 2,
        cards: [{
          type: "custom:zha-scenes-rooms",
          rooms: roomZones.map((z) => zoneBlock(z, counts)),
          layout_key: "zha_scenes_rooms",
        }],
      });
    }
    sections.push({
      type: "grid",
      column_span: 3,
      cards: [{
        type: "custom:zha-scenes-automations",
        layout_key: "zha_scenes_automations",
      }],
    });

    return { title: "Lights", path: "lights", icon: "mdi:lightbulb-group", type: "sections", max_columns: 3, sections };
  }

  class ZhaScenesStrategy extends HTMLElement {
    static async generate(config, hass) {
      const setup = await loadSetup(hass, true).catch(() => null);
      if (!setup) {
        const starting = hass.config?.state !== "RUNNING";
        return {
          views: [{
            title: "Lights",
            cards: [{
              type: "markdown",
              content: starting
                ? "ZHA Scenes is starting…"
                : "ZHA Scenes isn't set up. Add it in **Settings → Devices & services**.",
            }],
          }],
        };
      }
      if (!setup.zones?.length) {
        return {
          views: [{
            title: "Lights",
            cards: [{
              type: "markdown",
              content: "No rooms yet. Add one in **Settings → Devices & services → ZHA Scenes**.",
            }],
          }],
        };
      }
      return { views: [mainView(setup)] };
    }
  }

  // ---- Shared card bits ----------------------------------------------------

  const CIRCLE_CSS = `
    .circle { --mdc-icon-size: 24px; width: 36px; height: 36px; border-radius: 50%; flex: none;
              display: flex; align-items: center; justify-content: center; transition: background-color 180ms, color 180ms;
              background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.05); color: var(--state-inactive-color, var(--secondary-text-color)); }`;

  const FOCUS_CSS = `
    [tabindex]:focus { outline: none; }
    [tabindex]:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }`;

  function onActivate(el, fn) {
    el.addEventListener("click", (ev) => { ev.stopPropagation(); fn(); });
    el.addEventListener("keydown", (ev) => {
      if (ev.target === el && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); ev.stopPropagation(); fn(); }
    });
  }

  function onHold(el, onHoldFn) {
    let timer = null;
    let start = null;
    let held = false;
    const cancel = () => { clearTimeout(timer); timer = null; };
    el.addEventListener("pointerdown", (ev) => {
      held = false;
      start = { x: ev.clientX, y: ev.clientY };
      cancel();
      timer = setTimeout(() => { held = true; timer = null; onHoldFn(); }, HOLD_MS);
    });
    el.addEventListener("pointermove", (ev) => {
      if (start && Math.hypot(ev.clientX - start.x, ev.clientY - start.y) > 10) cancel();
    });
    for (const type of ["pointerup", "pointerleave", "pointercancel"]) el.addEventListener(type, cancel);
    el.addEventListener("contextmenu", (ev) => ev.preventDefault());
    return () => { const was = held; held = false; return was; };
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

  class ZhaScenesCard extends HTMLElement {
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
    input[type="range"] { -webkit-appearance: none; appearance: none; flex: 1; min-width: 60px; height: 36px; margin: 0;
                          background: transparent; cursor: pointer; touch-action: pan-y; --pct: 0%; --fill: var(--light-rgb, var(--primary-color)); }
    input[type="range"]::-webkit-slider-runnable-track { height: 12px; border-radius: 6px;
      background-image:
        var(--slider-fill, linear-gradient(rgb(var(--fill)), rgb(var(--fill)))),
        linear-gradient(rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.12), rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.12));
      background-size: var(--pct) 100%, 100% 100%;
      background-repeat: no-repeat; }
    input[type="range"]::-moz-range-track { height: 12px; border-radius: 6px; background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.12); }
    input[type="range"]::-moz-range-progress { height: 12px; border-radius: 6px; background: var(--slider-fill, rgb(var(--fill))); }
    input[type="range"]::-webkit-slider-thumb { -webkit-appearance: none; width: 20px; height: 20px; margin-top: -4px; border-radius: 50%;
      background: #fff; box-shadow: 0 1px 3px rgba(0, 0, 0, 0.35); }
    input[type="range"]::-moz-range-thumb { width: 20px; height: 20px; border: none; border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0, 0, 0, 0.35); }`;

  const deferMicrotask = (fn) => (typeof queueMicrotask === "function" ? queueMicrotask(fn) : Promise.resolve().then(fn));

  const lightBars = new Set();

  // The tile last tapped per zone_id, shown optimistically until the select
  // entity reports it or PENDING_MS elapses.
  const pickedTiles = new Map();

  function refreshBars(zoneId) {
    const want = zoneId != null ? String(zoneId) : "";
    for (const bar of lightBars) {
      if (!want || String(bar._config?.zone_id ?? "") === want) bar.refreshShared();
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

  // Scales each dimmable lamp in `entries` (`{ id, baseBri, minBri }`) proportionally
  // so the group mean reaches `targetPct` using water-filling around 255 caps and
  // per-lamp collars.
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

  class ZhaScenesLightBar extends ZhaScenesCard {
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

    get _single() {
      return !this._members;
    }

    _lightIds() {
      return [...new Set([this._config.entity, ...(this._members || [])])];
    }

    _watching() {
      return [...new Set([
        this._config.entity,
        ...(this._members || []),
        this._config.dynamic_switch,
        this._config.select_entity_id,
      ].filter(Boolean))];
    }

    connectedCallback() {
      lightBars.add(this);
    }

    refreshShared() {
      this._update();
    }

    _dynamicSceneActive() {
      if (!this._config.select_entity_id) return true;
      const active = activeZoneScene(
        this._hass,
        this._config.zone_id,
        this._config.select_entity_id,
        this._config.scenes,
      );
      return active?.kind === "palette" && (!Array.isArray(active.rgb_colors) || active.rgb_colors.length >= 2);
    }

    set expanded(open) {
      this._open = open;
      if (!this._el) return;
      this._el.card.classList.toggle("collapsed", !open);
      this._el.card.setAttribute("aria-expanded", String(open));
    }

    _render() {
      this._clearDragged();
      this._propBase = null;
      const expandable = Boolean(this._config.expandable);
      const sub = Boolean(this._config.sub);
      const hasDynamic = Boolean(this._config.dynamic_switch);
      this._root.innerHTML = `
        <style>
          ${CIRCLE_CSS}
          ${FOCUS_CSS}
          ${SLIDER_CSS}
          :host { --light-rgb: ${AMBER}; }
          ha-card { height: 72px; box-sizing: border-box; padding: 0 12px; display: flex; align-items: center; gap: 12px;
                    cursor: pointer; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none;
                    -webkit-tap-highlight-color: transparent; }
          ha-card.sub { height: 52px; padding: 0 10px; background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.03); box-shadow: none; }
          ha-card.unavailable { opacity: 0.5; }
          .light { width: 40px; height: 40px; }
          .sub :is(.light, .dynamic) { width: 32px; height: 32px; --mdc-icon-size: 20px; }
          ha-card.on .light { background: var(--light-swatch, rgba(var(--light-rgb), 0.25)); color: rgb(var(--light-rgb)); }
          .text { flex: 0 1 38%; min-width: 0; }
          .name { display: flex; align-items: center; gap: 2px; font-size: 14px; font-weight: 500; line-height: 20px;
                  color: var(--primary-text-color); }
          .heading .name { font-size: 16px; }
          .sub .name { font-size: 13px; }
          .name span, .state { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .state { font-size: 12px; line-height: 16px; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
          .dragging-pct .state { color: var(--primary-text-color); font-weight: 600; }
          .chev { --mdc-icon-size: 20px; flex: none; color: var(--secondary-text-color); transition: transform 180ms; }
          .collapsed .chev { transform: rotate(-90deg); }
          ha-card:not(.on) input[type="range"] { --fill: 150, 150, 150; }
          .sub input[type="range"] { height: 28px; }
          .sub input[type="range"]::-webkit-slider-runnable-track { height: 8px; }
          .sub input[type="range"]::-webkit-slider-thumb { width: 16px; height: 16px; }
          .sub input[type="range"]::-moz-range-track, .sub input[type="range"]::-moz-range-progress { height: 8px; }
          .sub input[type="range"]::-moz-range-thumb { width: 16px; height: 16px; }
          .dynamic { width: 40px; height: 40px; cursor: pointer; --mdc-icon-size: 22px; }
          .dynamic.on { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.25); color: var(--primary-color); }
          .dynamic.unavailable { opacity: 0.45; }
          [hidden] { display: none !important; }
        </style>
        <ha-card class="${this._config.heading ? "heading" : ""} ${sub ? "sub" : ""}" role="button" tabindex="0">
          <div class="circle light"${expandable ? ` role="button" tabindex="0"` : ""}><ha-icon></ha-icon></div>
          <div class="text">
            <div class="name"><span></span>${expandable ? `<ha-icon class="chev" icon="mdi:chevron-down"></ha-icon>` : ""}</div>
            <div class="state"></div>
          </div>
          <input type="range" min="1" max="100" step="1">
          ${hasDynamic ? `<div class="circle dynamic" role="button" tabindex="0" hidden><ha-icon icon="mdi:animation-play-outline"></ha-icon></div>` : ""}
        </ha-card>`;

      const $ = (sel) => this._root.querySelector(sel);
      this._el = {
        card: $("ha-card"),
        light: $(".light"),
        icon: $(".light ha-icon"),
        name: $(".name span"),
        state: $(".state"),
        slider: $("input"),
        dynamic: $(".dynamic"),
        dynamicIcon: $(".dynamic ha-icon"),
      };
      const { card, light, slider, dynamic } = this._el;
      const which = this._single ? "on or off" : "all on or off";
      card.title = `${expandable ? `Tap: show or hide ${this._single ? "its" : "the room's"} scenes` : `Tap: switch ${which}`} · Hold: light controls`;
      if (expandable) light.title = `Switch ${which}`;

      if (dynamic) {
        dynamic.addEventListener("pointerdown", (ev) => ev.stopPropagation());
        onActivate(dynamic, () => {
          if (!this._hass) return;
          const dynState = this._hass.states[this._config.dynamic_switch];
          if (!dynState || dynState.state === "unavailable") return;
          this._hass.callService("switch", "toggle", {}, { entity_id: this._config.dynamic_switch });
        });
      }

      // Hold opens Home Assistant's native light dialog for the zone or lamp entity.
      const wasHold = onHold(card, () => {
        this.dispatchEvent(new CustomEvent("hass-more-info", {
          detail: { entityId: this._config.entity },
          bubbles: true,
          composed: true,
        }));
      });
      const toggle = () => {
        if (!wasHold()) this._toggle();
      };
      if (expandable) {
        onActivate(light, toggle);
        onActivate(card, () => {
          if (!wasHold()) this.dispatchEvent(new CustomEvent("zha-scenes-expand", { bubbles: true, composed: true }));
        });
        this.expanded = this._open ?? true;
      } else {
        onActivate(card, toggle);
      }

      if (slider) {
        slider.addEventListener("pointerdown", (ev) => ev.stopPropagation());
        slider.addEventListener("click", (ev) => ev.stopPropagation());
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
        if (state?.state === "on" && this._memberDimmable(id, state) && typeof state.attributes?.brightness === "number") {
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

    _applyBrightness(pct) {
      const clampedPct = Math.max(1, Math.min(100, Math.round(pct)));
      if (!this._members) {
        const brightness = pctToBri(clampedPct, Boolean(this._config.has_signify));
        this._startDragHold(clampedPct, [this._config.entity], new Map([[this._config.entity, brightness]]));
        this._hass.callService("light", "turn_on", { brightness }, { entity_id: this._config.entity });
        return;
      }

      const availableMembers = this._members.filter((id) => {
        const state = this._hass.states[id];
        return state && state.state !== "unavailable";
      });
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
          this._hass.callService("light", "turn_on", { brightness }, { entity_id: this._config.entity });
          return;
        }
        const byBri = new Map();
        for (const { id } of changed) {
          const brightness = targets.get(id);
          if (!byBri.has(brightness)) byBri.set(brightness, []);
          byBri.get(brightness).push(id);
        }
        const watch = changed.map(({ id }) => id);
        this._startDragHold(clampedPct, watch, targets);
        for (const [brightness, ids] of byBri) {
          this._hass.callService("light", "turn_on", { brightness }, { entity_id: ids.length === 1 ? ids[0] : ids });
        }
        return;
      }

      this._propBase = null;
      const availDim = availableMembers.filter((id) => this._memberDimmable(id, this._hass.states[id]));
      if (availDim.length === availableMembers.length || !availDim.length) {
        const brightness = pctToBri(clampedPct, Boolean(this._config.has_signify));
        const watchTargets = availDim.length ? new Map([[this._config.entity, brightness]]) : new Map();
        this._startDragHold(clampedPct, [this._config.entity], watchTargets);
        this._hass.callService("light", "turn_on", { brightness }, { entity_id: this._config.entity });
        return;
      }
      const byBri = new Map();
      const targets = new Map();
      for (const id of availDim) {
        const brightness = pctToBri(clampedPct, this._memberSignify(id));
        targets.set(id, brightness);
        if (!byBri.has(brightness)) byBri.set(brightness, []);
        byBri.get(brightness).push(id);
      }
      this._startDragHold(clampedPct, availDim, targets);
      for (const [brightness, ids] of byBri) {
        this._hass.callService("light", "turn_on", { brightness }, { entity_id: ids.length === 1 ? ids[0] : ids });
      }
    }

    _snapshot() {
      const entityState = this._hass?.states[this._config.entity];
      const memberStates = this._members
        ? this._members.map((id) => this._hass?.states[id]).filter(Boolean)
        : [];
      const useGroupCounts = memberStates.length > 0;
      const groupStates = useGroupCounts ? memberStates : (entityState ? [entityState] : []);
      const onMembers = groupStates.filter((s) => s.state === "on");
      const unavailable = !groupStates.length
        || groupStates.every((s) => s.state === "unavailable")
        || entityState?.state === "unavailable";
      const actualOn = useGroupCounts ? onMembers.length > 0 : entityState?.state === "on";
      return { entityState, memberStates, useGroupCounts, onMembers, unavailable, actualOn };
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
      this._pending = {
        on: nextOn,
        seen,
        timer: setTimeout(() => { this._settle(); this._update(); }, PENDING_MS),
      };
      this._hass.callService("light", nextOn ? "turn_on" : "turn_off", {}, { entity_id: this._config.entity });
      this._update();
    }

    _settle() {
      clearTimeout(this._pending?.timer);
      this._pending = null;
    }

    disconnectedCallback() {
      deferMicrotask(() => {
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
      const { card, icon, name, state, slider, dynamic, dynamicIcon } = this._el;
      const { entityState, memberStates, useGroupCounts, onMembers, unavailable, actualOn } = this._snapshot();
      const lightIds = this._lightIds();

      this._syncPropBase();

      let brightnessVals = onMembers.map((s) => s.attributes?.brightness).filter((b) => typeof b === "number");
      if (!brightnessVals.length && entityState?.state === "on" && typeof entityState.attributes?.brightness === "number") {
        brightnessVals = [entityState.attributes.brightness];
      }
      const pct = brightnessVals.length
        ? Math.max(1, Math.round((brightnessVals.reduce((a, b) => a + b, 0) / brightnessVals.length / 255) * 100))
        : 0;

      const availableMembers = useGroupCounts ? memberStates.filter((s) => s.state !== "unavailable") : [];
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
      const dragged = pending ? null : this._dragging ?? this._dragged?.pct;

      const shownOn = pending ? pending.on : actualOn || dragged != null;
      card.classList.toggle("on", shownOn);
      card.classList.toggle("unavailable", unavailable);
      card.classList.toggle("dragging-pct", dragged != null);

      const activeScene = !this._config.sub
        ? activeZoneScene(this._hass, this._config.zone_id, this._config.select_entity_id, this._config.scenes)
        : null;
      const { rgb, gradient } = !this._config.sub
        ? barColourState(activeScene, this._config.zone_id, entityState, onMembers)
        : { rgb: lightsColour(liveLightStates(entityState, onMembers)), gradient: [] };
      card.style.setProperty("--light-rgb", rgb.join(", "));
      if (shownOn && !this._config.sub && gradient.length >= 2) {
        const gradRgbs = gradient.map((c) => `rgb(${c})`).join(", ");
        const swatchStops = gradient.map((c) => `rgba(${c}, 0.25)`).join(", ");
        card.style.setProperty("--slider-fill", `linear-gradient(90deg, ${gradRgbs})`);
        card.style.setProperty("--light-swatch", `linear-gradient(135deg, ${swatchStops})`);
      } else {
        card.style.removeProperty("--slider-fill");
        card.style.removeProperty("--light-swatch");
      }

      icon.setAttribute(
        "icon",
        this._config.icon || (useGroupCounts
          ? "mdi:lightbulb-group"
          : entityState?.attributes?.icon || (actualOn ? "mdi:lightbulb" : "mdi:lightbulb-outline")),
      );
      name.textContent = this._config.name || entityState?.attributes?.friendly_name || this._config.entity;
      state.textContent = unavailable
        ? "Unavailable"
        : pending
          ? (pending.on ? "Turning on…" : "Turning off…")
          : dragged != null
            ? `${dragged}%`
            : !useGroupCounts
              ? (actualOn ? (pct ? `${pct}%` : "On") : "Off")
              : onMembers.length
                ? (pct ? `${onMembers.length} of ${memberStates.length} on · ${pct}%` : `${onMembers.length} of ${memberStates.length} on`)
                : `All ${memberStates.length} off`;

      if (slider) {
        slider.disabled = unavailable;
        slider.setAttribute("aria-label", `Brightness of ${name.textContent}`);
        if (this._dragging != null) {
          slider.style.setProperty("--pct", `${this._dragging}%`);
        } else if (this._root.activeElement !== slider || dragged != null) {
          const shown = dragged ?? (pending?.on === false ? 0 : actualOn ? pct : 0);
          slider.value = shown || 1;
          slider.style.setProperty("--pct", `${shown}%`);
        }
      }

      if (dynamic) {
        dynamic.hidden = !this._dynamicSceneActive();
        const dynState = this._hass.states[this._config.dynamic_switch];
        const dynOn = dynState?.state === "on";
        const dynUnavailable = !dynState || dynState.state === "unavailable";
        dynamic.classList.toggle("on", dynOn);
        dynamic.classList.toggle("unavailable", dynUnavailable);
        dynamic.setAttribute("aria-pressed", String(dynOn));
        dynamic.setAttribute("aria-label", `Animate colours ${dynOn ? "on" : "off"}`);
        dynamic.title = dynOn
          ? "Moving colours on · tap to pause"
          : "Moving colours off · tap to start";
        dynamicIcon.setAttribute("icon", dynOn ? "mdi:animation-play" : "mdi:animation-play-outline");
      }
    }
  }

  const SPEED_EPS = 0.0005;
  const sameSpeed = (a, b) => Math.abs(a - b) < SPEED_EPS;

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

  // ---- Scene tile ----------------------------------------------------------

  class ZhaScenesSceneTile extends ZhaScenesCard {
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

    getGridOptions() {
      return { columns: 3, rows: 2, min_columns: 3 };
    }

    get scene() {
      return this._scene;
    }

    _sharedSlot() {
      if (this._scene.kind !== "smart") return null;
      return shared.data?.smart_slots?.[this._config.zone_id]?.[this._scene.key] || null;
    }

    sceneColours() {
      const slot = this._sharedSlot();
      if (slot?.rgb_colors?.length) return slot.rgb_colors;
      if (this._scene.kind === "effect") return effectStops(this._scene).stops;
      return this._scene.rgb_colors;
    }

    refreshShared() {
      this._update();
    }

    _watching() {
      return [this._config.select_entity_id].filter(Boolean);
    }

    _selected() {
      const id = this._config.select_entity_id;
      if (!id || !this._hass) return false;
      const st = this._hass.states[id];
      return Boolean(st && st.state !== "unknown" && st.state !== "unavailable" && st.state === this._scene.name);
    }

    _render() {
      this._root.innerHTML = `
        <style>
          ${CIRCLE_CSS}
          ${FOCUS_CSS}
          :host { --card-bg: var(--ha-card-background, var(--card-background-color, #fff)); }
          ha-card { height: 100%; box-sizing: border-box; position: relative; display: flex; flex-direction: column;
                    align-items: center; justify-content: center; gap: 4px; padding: 8px 4px; text-align: center;
                    cursor: pointer; user-select: none; -webkit-tap-highlight-color: transparent; overflow: hidden;
                    background: var(--tint, none), var(--card-bg); }
          .circle { background: var(--swatch); color: var(--ink); }
          .circle.white-swatch { box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.16); }
          .text { max-width: 100%; }
          .name, .now { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .name { font-size: 12px; font-weight: 500; line-height: 16px; color: var(--primary-text-color); }
          .now { font-size: 11px; line-height: 14px; color: var(--secondary-text-color); }
          .now:empty { display: none; }
          .check { display: none; position: absolute; top: 6px; right: 6px; --mdc-icon-size: 18px; }
          ha-card.on { background: var(--fill), var(--card-bg); }
          ha-card.on .circle { background: rgba(255, 255, 255, 0.3); }
          ha-card.on .circle.white-swatch { box-shadow: none; }
          ha-card.on :is(.name, .now, .check) { color: var(--ink); }
          ha-card.on .check { display: block; }
        </style>
        <ha-card role="button" tabindex="0">
          <div class="circle"><ha-icon></ha-icon></div>
          <div class="text"><div class="name"></div><div class="now"></div></div>
          <ha-icon class="check" icon="mdi:check-circle"></ha-icon>
        </ha-card>`;
      // Scene names and icons are user-supplied text: never HTML.
      this._root.querySelector(".circle ha-icon").setAttribute("icon", this._scene.icon);
      this._root.querySelector(".name").textContent = this._scene.name;
      this._card = this._root.querySelector("ha-card");
      this._now = this._root.querySelector(".now");
      this._colours = null;

      onActivate(this._card, () => {
        if (!this._hass) return;
        if (this._scene.scene_entity_id) {
          this._hass.callService("scene", "turn_on", {}, { entity_id: this._scene.scene_entity_id });
        } else if (this._config.select_entity_id) {
          this._hass.callService("select", "select_option", { option: this._scene.name }, { entity_id: this._config.select_entity_id });
        }
        const key = String(this._config.zone_id ?? this._config.select_entity_id ?? "");
        const last = pickedTiles.get(key);
        if (last && last !== this) {
          last._settle(false);
          last._update();
        }
        this._pickedKey = key;
        pickedTiles.set(key, this);
        clearTimeout(this._picked);
        this._picked = setTimeout(() => { this._settle(); this._update(); }, PENDING_MS);
        this._update();
        refreshBars(key);
      });
    }

    _settle(notify = true) {
      clearTimeout(this._picked);
      this._picked = null;
      const key = this._pickedKey;
      if (key && pickedTiles.get(key) === this) {
        pickedTiles.delete(key);
        if (notify) refreshBars(key);
      }
    }

    disconnectedCallback() {
      deferMicrotask(() => {
        if (!this.isConnected) this._settle();
      });
    }

    _update() {
      if (!this._card) return;
      const isEffect = this._scene.kind === "effect";
      const effectLook = isEffect ? effectStops(this._scene) : null;
      const rgbs = effectLook ? effectLook.stops : this.sceneColours();
      const colourKey = JSON.stringify([rgbs || null, Boolean(effectLook?.white)]);
      if (colourKey !== this._colours) {
        this._colours = colourKey;
        for (const [name, value] of Object.entries(sceneLook(rgbs, { raw: isEffect }))) this._card.style.setProperty(name, value);
        this._root.querySelector(".circle")?.classList.toggle("white-swatch", Boolean(effectLook?.white));
      }

      const actual = this._selected();
      if (this._scene.kind === "smart") {
        const slot = this._sharedSlot();
        const st = this._config.select_entity_id ? this._hass?.states[this._config.select_entity_id] : null;
        this._now.textContent = slot
          ? (slot.slot_label || "")
          : ((actual && st?.attributes?.smart_scene_slot) || this._scene.slot_label || "");
      } else {
        this._now.textContent = "";
      }

      if (!this._hass) return;
      if (actual) this._settle();
      const selected = actual || Boolean(this._picked);
      this._card.classList.toggle("on", selected);
      this._card.setAttribute("aria-pressed", String(selected));
      this._card.title = selected ? `${this._scene.name} (current)` : this._scene.name;
    }
  }

  // ---- Collapsible blocks --------------------------------------------------

  async function loadLayout(hass, key) {
    let saved;
    try {
      saved = (await hass.callWS({ type: "frontend/get_user_data", key }))?.value;
    } catch (err) { /* fall through */ }
    if (!saved) {
      try { saved = JSON.parse(localStorage.getItem(key)); } catch (err) { /* none */ }
    }
    const ids = (list) => (Array.isArray(list) ? list.filter((id) => typeof id === "string") : []);
    return { order: ids(saved?.order), collapsed: ids(saved?.collapsed) };
  }

  function saveLayout(hass, key, layout) {
    try { localStorage.setItem(key, JSON.stringify(layout)); } catch (err) { /* private mode */ }
    hass.callWS({ type: "frontend/set_user_data", key, value: layout }).catch(() => {});
  }

  const BLOCKS_CSS = `
    :host { display: block; }
    h2 { margin: 0; font-size: 16px; font-weight: 500; color: var(--primary-text-color); }
    .blocks { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(320px, 100%), 1fr)); gap: 16px; align-items: start; }
    .body { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }
    .collapsed .body { display: none; }
    .chev { --mdc-icon-size: 22px; color: var(--secondary-text-color); transition: transform 180ms; flex: none; }
    .collapsed .chev { transform: rotate(-90deg); }
    ${FOCUS_CSS}`;

  class CollapsibleBlocks extends ZhaScenesCard {
    setConfig(config) {
      this._layout = this._layout || { order: [], collapsed: [] };
      this._blocks = new Map();
      this._children = [];
      super.setConfig(config);
      this._arrange();
      if (this._hass && !this._loaded) this._load();
    }

    set hass(hass) {
      const first = !this._hass;
      this._hass = hass;
      if (!this._loaded) this._load();
      if (first && this._sharedChanged) watchShared(hass, this);
      for (const child of this._children) child.hass = hass;
      for (const editor of openEditors) editor.updateHass(hass);
      super.hass = hass;
    }

    connectedCallback() {
      if (this._hass && this._sharedChanged) watchShared(this._hass, this);
    }

    disconnectedCallback() {
      shared.cards.delete(this);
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

    get _layoutKey() {
      return this._config.layout_key || this.constructor.layoutKey;
    }

    async _load() {
      this._loaded = true;
      this._layout = await loadLayout(this._hass, this._layoutKey);
      this._layoutLoaded = true;
      this._arrange();
    }

    _save() {
      saveLayout(this._hass, this._layoutKey, this._layout);
    }

    _block(id, head) {
      const el = document.createElement("div");
      el.className = "block";
      el.dataset.id = id;
      const body = document.createElement("div");
      body.className = "body";
      el.append(head, body);
      this._blocks.set(id, el);
      return el;
    }

    _toggleCollapsed(id) {
      if (this._reordering) return;
      const c = this._layout.collapsed;
      this._layout.collapsed = c.includes(id) ? c.filter((x) => x !== id) : [...c, id];
      this._save();
      this._arrange();
    }

    _isCollapsed(id) {
      return this._layout.collapsed.includes(id);
    }

    _arrange() {
      for (const [id, el] of this._blocks) {
        const collapsed = this._isCollapsed(id);
        el.classList.toggle("collapsed", collapsed);
        this._showOpen(el, !collapsed);
      }
      this._update();
    }
  }

  // ---- Drag to reorder -----------------------------------------------------

  const under = (el, x, y) => {
    const r = el.getBoundingClientRect();
    return x >= r.left && x < r.right && y >= r.top && y < r.bottom;
  };

  function sortable(list, items, active, moved) {
    let drag = null;
    const ids = () => items().map((el) => el.dataset.id);
    const follow = () => {
      const { el, grab, x, y } = drag;
      el.style.transform = "";
      const at = el.getBoundingClientRect();
      el.style.transform = `translate(${x - grab.x - at.left}px, ${y - grab.y - at.top}px)`;
    };
    const pickUp = () => {
      clearTimeout(drag.timer);
      drag.timer = null;
      drag.dragging = true;
      drag.el.classList.add("dragging");
      try { list.setPointerCapture(drag.pointer); } catch (err) { /* already up */ }
      follow();
    };
    const drop = (ev) => {
      if (!drag || ev.pointerId !== drag.pointer) return;
      const { el, timer, dragging } = drag;
      drag = null;
      clearTimeout(timer);
      el.classList.remove("dragging");
      el.style.transform = "";
      if (dragging) moved(ids());
    };
    list.addEventListener("pointerdown", (ev) => {
      const el = active() && ev.button === 0 && items().find((item) => item.contains(ev.target));
      const button = ev.target.closest("button");
      if (!el || (button && button !== el)) return;
      const at = el.getBoundingClientRect();
      drag = {
        el, pointer: ev.pointerId, x: ev.clientX, y: ev.clientY, from: [ev.clientX, ev.clientY],
        grab: { x: ev.clientX - at.left, y: ev.clientY - at.top }, dragging: false,
        timer: ev.pointerType === "touch" ? setTimeout(pickUp, PICK_UP_MS) : null,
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
      const all = items();
      const over = all.find((item) => item !== drag.el && under(item, drag.x, drag.y));
      if (over) over[all.indexOf(over) > all.indexOf(drag.el) ? "after" : "before"](drag.el);
      follow();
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
    };
  }

  const DRAG_CSS = `
    .dragging { position: relative; z-index: 2; cursor: grabbing; }
    .dragging > :not(button), button.dragging { scale: 1.03; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3); border-radius: 12px; }
    .draggable { cursor: grab; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
    .hint { font-size: 12px; line-height: 16px; color: var(--secondary-text-color); }`;

  // ---- Shared settings -----------------------------------------------------

  // Shared across every dashboard via `zha_scenes/subscribe`:
  //   layouts:     { "<zone_id>": { order: [...], hidden: [...], more?: [...] } }
  //   smart_slots: { "<zone_id>": { "<smart_key>": { slot_key, slot_label, rgb_colors } } }
  //   zone_scenes: { "<zone_id>": [ { key, kind, name, icon, ... }, ... ] }
  //   automations: [ { entity_id, controls: [...], config_id?, warnings?: [...] }, ... ]
  const openEditors = new Set();
  const shared = { data: null, cards: new Set(), weakCards: new Set(), listeners: new Set(), connection: null, onReady: null, unsub: null, generation: 0, retry: null };

  function notifySharedCards() {
    const notified = new Set();
    for (const c of [...shared.cards]) {
      notified.add(c);
      c._sharedChanged();
    }
    for (const ref of [...shared.weakCards]) {
      const c = ref.deref();
      if (!c) {
        shared.weakCards.delete(ref);
      } else if (!notified.has(c)) {
        notified.add(c);
        c._sharedChanged();
      }
    }
  }

  function ensureSharedConnection(hass) {
    if (!hass?.connection || shared.connection === hass.connection) return;
    if (shared.connection && shared.onReady) shared.connection.removeEventListener?.("ready", shared.onReady);
    if (shared.unsub) { Promise.resolve().then(shared.unsub).catch(() => {}); shared.unsub = null; }
    shared.connection = hass.connection;
    shared.onReady = () => { shared.unsub = null; subscribeShared(hass.connection); };
    subscribeShared(hass.connection);
    hass.connection.addEventListener?.("ready", shared.onReady);
  }

  function watchShared(hass, card) {
    if (card._weakRef) shared.weakCards.delete(card._weakRef);
    shared.cards.add(card);
    if (shared.data) card._sharedChanged();
    ensureSharedConnection(hass);
  }

  function watchSharedWeak(hass, card) {
    ensureSharedConnection(hass);
    if (typeof WeakRef !== "function") return;
    card._weakRef = card._weakRef || new WeakRef(card);
    shared.weakCards.add(card._weakRef);
    if (shared.data && !card._inUpdate) card._sharedChanged();
  }

  function subscribeShared(connection, tries = 0) {
    clearTimeout(shared.retry);
    const generation = ++shared.generation;
    const current = () => generation === shared.generation;
    connection.subscribeMessage((data) => {
      if (!current()) return;
      shared.data = data;
      notifySharedCards();
      for (const fn of [...shared.listeners]) fn(data);
    }, { type: `${DOMAIN}/subscribe` }, { resubscribe: false }).then(
      (unsubscribe) => {
        if (!current()) Promise.resolve().then(unsubscribe).catch(() => {});
        else shared.unsub = unsubscribe;
      },
      () => {
        if (current() && tries < SHARED_TRIES) {
          shared.retry = setTimeout(() => subscribeShared(connection, tries + 1), SHARED_RETRY_S * 1000);
        }
      },
    );
  }

  function changeShared(hass, { type, ...message }, apply) {
    const before = shared.data && { current: shared.data, data: structuredClone(shared.data) };
    if (shared.data) {
      apply(shared.data);
      notifySharedCards();
    }
    hass.callWS({ type: `${DOMAIN}/${type}`, ...message }).catch((err) => {
      if (before && shared.data === before.current) {
        shared.data = before.data;
        notifySharedCards();
      }
      toast(`Couldn't save that: ${errText(err)}`);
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

  const errText = (err) => err?.message || err?.code || String(err);

  function toast(message) {
    document.querySelector("home-assistant")?.dispatchEvent(
      new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }),
    );
  }

  function setScenes(hass, zoneId, scenes) {
    changeShared(hass, { type: "set_scenes", zone_id: zoneId, scenes }, (data) => {
      data.layouts = data.layouts || {};
      if (scenes) data.layouts[zoneId] = scenes;
      else delete data.layouts[zoneId];
    });
  }

  const AUTOMATION_ROW_DOMAINS = ["automation", "script"];
  const AUTOMATION_CONTROL_DOMAINS = [
    "input_datetime",
    "time",
    "input_number",
    "number",
    "input_boolean",
    "switch",
    "input_select",
    "select",
  ];
  const MAX_AUTOMATION_ROWS = 50;
  const MAX_AUTOMATION_CONTROLS = 8;

  function setAutomations(hass, automations) {
    const clean = [];
    const seenRows = new Set();
    for (const item of automations || []) {
      const entityId = typeof item?.entity_id === "string" ? item.entity_id.trim() : "";
      if (!entityId || seenRows.has(entityId)) continue;
      const domain = entityId.split(".")[0];
      if (!AUTOMATION_ROW_DOMAINS.includes(domain)) continue;
      seenRows.add(entityId);
      const controls = [];
      const seenCtrls = new Set();
      for (const ctrl of Array.isArray(item.controls) ? item.controls : []) {
        const ctrlId = typeof ctrl === "string" ? ctrl.trim() : "";
        if (!ctrlId || seenCtrls.has(ctrlId)) continue;
        const ctrlDomain = ctrlId.split(".")[0];
        if (!AUTOMATION_CONTROL_DOMAINS.includes(ctrlDomain)) continue;
        seenCtrls.add(ctrlId);
        controls.push(ctrlId);
        if (controls.length >= MAX_AUTOMATION_CONTROLS) break;
      }
      clean.push({ entity_id: entityId, controls });
      if (clean.length >= MAX_AUTOMATION_ROWS) break;
    }
    changeShared(hass, { type: "set_automations", automations: clean }, (data) => {
      const prevById = new Map(
        (Array.isArray(data.automations) ? data.automations : []).map((a) => [a.entity_id, a]),
      );
      data.automations = clean.map((item) => {
        const prev = prevById.get(item.entity_id);
        const st = hass?.states?.[item.entity_id];
        let configId = prev?.config_id ?? null;
        if (!configId && item.entity_id.startsWith("automation.") && typeof st?.attributes?.id === "string" && st.attributes.id) {
          configId = st.attributes.id;
        }
        const next = configId ? { ...item, config_id: configId } : { ...item };
        if (Array.isArray(prev?.warnings) && prev.warnings.length > 0) {
          const cloned = prev.warnings
            .filter((w) => w && typeof w === "object")
            .map((w) => ({ ...w }));
          if (cloned.length > 0) next.warnings = cloned;
        }
        return next;
      });
    });
  }

  async function resetZoneScenes(hass, zoneId) {
    if (!hass) return;
    try {
      await hass.callWS({ type: `${DOMAIN}/reset_zone_scenes`, zone_id: String(zoneId) });
    } catch (err) {
      toast(`Couldn't reset scenes: ${editorErrorText(err)}`);
    }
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

  function defaultSceneOrder(all, preferred = shared.data?.default_scenes) {
    const source = Array.isArray(preferred) ? preferred : DEFAULT_FRONT_SCENES;
    const front = source.filter((id) => all.includes(id));
    const rest = all.filter((id) => !front.includes(id));
    return { order: [...front, ...rest], hidden: [] };
  }

  function sceneOrder(all, saved, fallback) {
    const s = saved || fallback || defaultSceneOrder(all);
    const savedOrder = Array.isArray(s.order) ? s.order : [];
    const savedHidden = Array.isArray(s.hidden) ? s.hidden : [];
    const unseen = all.filter((id) => !savedOrder.includes(id));
    const order = [...savedOrder.filter((id) => all.includes(id)), ...unseen];
    const hidden = savedHidden.filter((id) => all.includes(id));
    if (!Array.isArray(s.more)) return { order, hidden };
    const more = [...s.more.filter((id) => order.includes(id)), ...(s.more.length ? unseen : [])];
    return {
      order: [...order.filter((id) => !more.includes(id)), ...more],
      hidden,
      more,
    };
  }

  const SCENES_CSS = `
    button { border: none; background: none; color: var(--secondary-text-color); font: inherit; font-size: 13px; cursor: pointer;
             display: inline-flex; align-items: center; gap: 4px; padding: 6px 8px; border-radius: 18px; --mdc-icon-size: 20px; }
    button:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06); }
    button.active { color: var(--primary-color); background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.12); }
    .scenes { display: grid; grid-template-columns: repeat(12, 1fr); gap: 8px; }
    .cell { position: relative; grid-column: span 3; height: 88px; }
    .cell > zha-scenes-scene-tile { display: block; height: 100%; }
    .scenes:not(.editing) > .cell.off { display: none; }
    .scenes.editing > .cell.off > zha-scenes-scene-tile { opacity: 0.35; }
    :is(.eye, .pen) { display: none; position: absolute; top: 3px; left: 3px; width: 26px; height: 26px; padding: 0; justify-content: center;
           --mdc-icon-size: 16px; color: var(--primary-text-color); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.3);
           background: var(--ha-card-background, var(--card-background-color, #fff)); }
    :is(.eye, .pen)::after { content: ""; position: absolute; inset: -8px; }
    :is(.eye, .pen):hover { background: var(--ha-card-background, var(--card-background-color, #fff)); }
    .pen { left: auto; right: 3px; }
    .scenes.editing > .cell > :is(.eye, .pen) { display: inline-flex; }
    .add { display: none; grid-column: span 3; height: 88px; box-sizing: border-box; flex-direction: column; justify-content: center;
           border: 2px dashed var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.12));
           border-radius: var(--ha-card-border-radius, 12px); --mdc-icon-size: 24px; }
    .scenes.editing > .add { display: inline-flex; }
    .expander[hidden] { display: none; }
    .scenes:not(.editing):not(.expanded) > .cell.beyond { display: none; }
    .scenes.editing > .cell.beyond > zha-scenes-scene-tile {
      outline: 1.5px dashed var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.28));
      outline-offset: -1.5px; border-radius: var(--ha-card-border-radius, 12px); }
    .expander { grid-column: span 3; height: 88px; box-sizing: border-box; flex-direction: column; justify-content: center; gap: 0;
                border-radius: var(--ha-card-border-radius, 12px); --mdc-icon-size: 22px; color: var(--secondary-text-color);
                background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06); }
    .expander:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.1); }
    .expander .what { font-weight: 500; color: var(--primary-text-color); }
    .expander small { font-size: 11px; line-height: 14px; }
    .scenes.expanded > .expander { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.14); color: var(--primary-color); }
    .scenes.expanded > .expander .what { color: var(--primary-color); }
    .scenes.editing > .expander { border: 2px dashed var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.12)); }
    .edit-row { grid-column: span 12; display: flex; align-items: center; justify-content: flex-end; gap: 4px; }
    .edit-row .hint { flex: 1; padding-left: 4px; }
    .scenes:not(.editing) > .edit-row :is(.hint, .reset), .edit-row[hidden] { display: none; }`;

  const EDITABLE_SCENE_KINDS = new Set(["smart", "standard", "saved", "effect", "palette"]);

  function canEditScene(scene) {
    return Boolean(scene && EDITABLE_SCENE_KINDS.has(scene.kind));
  }

  function editSceneLabel(scene) {
    const name = scene?.name || scene?.key || "scene";
    if (scene?.kind === "effect") return scene.source === "custom" ? `Edit ${name}` : `Adjust ${name}`;
    if (scene?.kind === "saved") return `Edit ${name}`;
    if ((scene?.kind === "palette" || scene?.kind === "smart") && scene?.source === "custom") return `Edit ${name}`;
    return `Make a copy of ${name}`;
  }

  class SceneSet {
    constructor(holder, configs, { key = null, base = null, save, reset = null, edit, editor = null, hint, resetTitle, more }) {
      this.holder = holder;
      this.key = key;
      this.base = {
        zone_id: String(base?.zone_id ?? configs[0]?.zone_id ?? key ?? ""),
        select_entity_id: base?.select_entity_id ?? configs[0]?.select_entity_id ?? null,
      };
      this.save = save;
      this.editor = editor;
      this.editing = false;
      this.more = Boolean(more);
      this.expanded = false;
      this._syncedScenes = null;
      this.grid = document.createElement("div");
      this.grid.className = "scenes";
      this.tiles = [];
      this.grid.innerHTML = `${editor
        ? `<button class="add" title="Add or create scenes"><ha-icon icon="mdi:plus-minus-variant"></ha-icon><span>Manage scenes</span></button>` : ""}
        <button class="expander" hidden><ha-icon></ha-icon><span class="what"></span><small></small></button>`;
      if (editor) onActivate(this.grid.querySelector(".add"), () => editor(null));
      onActivate(this.grid.querySelector(".expander"), () => {
        if (this.editing) return;
        this.expanded = !this.expanded;
        this.arrange(this.scenes, this.editing);
      });
      this.grid.insertAdjacentHTML("beforeend", `
        <div class="edit-row">
          <span class="hint"></span>
          <button class="reset"><ha-icon icon="mdi:restore"></ha-icon><span>Reset</span></button>
          ${edit ? `<button class="edit" title="Reorder or hide scenes"><ha-icon></ha-icon><span></span></button>` : ""}
        </div>`);
      this.grid.querySelector(".hint").textContent = hint
        || (editor
          ? "Drag to reorder. Scenes after More are tucked away. 👁 show/hide · ✎ edit or copy."
          : "Drag to reorder. Scenes after More are tucked away. 👁 show/hide.");
      const resetBtn = this.grid.querySelector(".reset");
      resetBtn.title = resetTitle || (reset
        ? "Restore default scenes and order. Your own scenes stay."
        : "Restore default order and show all");
      onActivate(resetBtn, async () => {
        if (!reset) {
          save(null);
          return;
        }
        resetBtn.disabled = true;
        try {
          await reset();
        } finally {
          resetBtn.disabled = false;
        }
      });
      if (edit) onActivate(this.grid.querySelector(".edit"), edit);
      for (const config of configs) this._add(config);
      this.scenes = sceneOrder(this.ids);
      this.sorter = sortable(
        this.grid,
        () => [...this.grid.querySelectorAll(":scope > :is(.cell, .expander:not([hidden]))")],
        () => this.editing,
        () => save(this._fromDom()),
      );
    }

    _fromDom() {
      const order = [];
      const more = [];
      let behind = false;
      for (const el of this.grid.querySelectorAll(":scope > :is(.cell, .expander)")) {
        if (el.classList.contains("expander")) behind = true;
        else {
          order.push(el.dataset.id);
          if (behind) more.push(el.dataset.id);
        }
      }
      return this.more ? { order, hidden: this.scenes.hidden, more } : { order, hidden: this.scenes.hidden };
    }

    get ids() {
      return this.tiles.map((t) => t.id);
    }

    get _end() {
      return this.grid.querySelector(":scope > .add") || this.grid.querySelector(".edit-row");
    }

    _syncCellControls(tile) {
      const { cell, card } = tile;
      const scene = card.scene;
      const off = Boolean(this.scenes?.hidden?.includes(tile.id));
      const eye = cell.querySelector(".eye");
      if (eye) {
        eye.title = `${off ? "Show" : "Hide"} ${scene.name}`;
        eye.setAttribute("aria-label", `${off ? "Show" : "Hide"} ${scene.name}`);
        eye.setAttribute("aria-pressed", String(!off));
        eye.querySelector("ha-icon")?.setAttribute("icon", off ? "mdi:eye-off-outline" : "mdi:eye-outline");
      }
      let pen = cell.querySelector(".pen");
      const editable = Boolean(this.editor && canEditScene(scene));
      if (editable) {
        if (!pen) {
          pen = document.createElement("button");
          pen.className = "pen";
          const icon = document.createElement("ha-icon");
          icon.setAttribute("icon", "mdi:pencil-outline");
          pen.appendChild(icon);
          onActivate(pen, () => this.editor(tile.config));
          cell.appendChild(pen);
        }
        const label = editSceneLabel(scene);
        pen.title = label;
        pen.setAttribute("aria-label", label);
      } else if (pen) {
        pen.remove();
      }
    }

    _add(config) {
      const cell = document.createElement("div");
      const card = this.holder._card(config);
      const tile = { id: card.scene.id, cell, card, config };
      cell.className = "cell";
      cell.dataset.id = tile.id;
      cell.innerHTML = `<button class="eye"><ha-icon></ha-icon></button>`;
      cell.prepend(card);
      const eye = cell.querySelector(".eye");
      onActivate(eye, () => {
        const { order, hidden } = this.scenes;
        const nextHidden = hidden.includes(tile.id) ? hidden.filter((s) => s !== tile.id) : [...hidden, tile.id];
        this.save({ order, hidden: nextHidden, ...(this.scenes.more ? { more: this.scenes.more } : {}) });
        eye.focus();
      });
      this._syncCellControls(tile);
      this._end.before(cell);
      this.tiles.push(tile);
    }

    sync(zoneScenes) {
      if (!Array.isArray(zoneScenes) || zoneScenes === this._syncedScenes) return;
      this._syncedScenes = zoneScenes;
      const prevOrder = this.ids.join();
      const incomingIds = new Set(zoneScenes.map((s) => s.key));
      let changed = false;
      for (const tile of this.tiles.filter((t) => !incomingIds.has(t.id))) {
        tile.cell.remove();
        this.holder._forget(tile.card);
        changed = true;
      }
      this.tiles = this.tiles.filter((t) => incomingIds.has(t.id));
      for (const scene of zoneScenes) {
        const config = {
          type: "custom:zha-scenes-scene-tile",
          zone_id: this.base.zone_id,
          scene,
          select_entity_id: this.base.select_entity_id,
        };
        const tile = this.tiles.find((t) => t.id === scene.key);
        if (!tile) {
          this._add(config);
          changed = true;
        } else if (JSON.stringify(scene) !== JSON.stringify(tile.config.scene)) {
          tile.config = config;
          tile.card.setConfig(config);
          tile.id = tile.card.scene.id;
          tile.cell.dataset.id = tile.id;
          this._syncCellControls(tile);
        }
      }
      const byId = new Map(this.tiles.map((t) => [t.id, t]));
      const ordered = [];
      for (const s of zoneScenes) {
        const tile = byId.get(s.key);
        if (tile) {
          ordered.push(tile);
          byId.delete(s.key);
        }
      }
      this.tiles = ordered;
      if (changed || this.ids.join() !== prevOrder) {
        const savedLayout = shared.data?.layouts ? shared.data.layouts[this.key] : this.scenes;
        this.arrange(sceneOrder(this.ids, savedLayout), this.editing);
      }
    }

    arrange(scenes, editing) {
      this.scenes = scenes;
      this.editing = editing;
      const cells = new Map(this.tiles.map((t) => [t.id, t.cell]));
      const row = this.grid.querySelector(".edit-row");
      const end = this._end;
      const shown = [...this.grid.querySelectorAll(":scope > .cell")].map((c) => c.dataset.id);
      if (shown.join() !== scenes.order.join()) {
        for (const id of scenes.order) {
          const cell = cells.get(id);
          if (cell) end.before(cell);
        }
      }
      for (const id of scenes.order) {
        const tile = this.tiles.find((t) => t.id === id);
        if (!tile) continue;
        const { cell, card } = tile;
        const off = scenes.hidden.includes(id);
        cell.classList.toggle("off", off);
        cell.classList.toggle("draggable", editing);
        card.inert = editing;
        if (editing) cell.tabIndex = 0;
        else cell.removeAttribute("tabindex");
        this._syncCellControls(tile);
      }
      this._placeMore(scenes, cells);
      this.grid.classList.toggle("editing", editing);
      const edit = this.grid.querySelector(".edit");
      row.hidden = (!edit || edit.hidden) && !editing;
      if (edit) {
        edit.classList.toggle("active", editing);
        edit.querySelector("span").textContent = editing ? "Done" : "Edit scenes";
        edit.querySelector("ha-icon").setAttribute("icon", editing ? "mdi:check" : "mdi:pencil-outline");
      }
      this.sorter.sync();
    }

    _placeMore(scenes, cells) {
      const shown = scenes.order.filter((id) => !scenes.hidden.includes(id));
      let last = Infinity;
      if (this.more) {
        if (Array.isArray(scenes.more)) {
          last = scenes.order.length - scenes.more.length - 1;
        } else {
          const cut = shown.length > 2 * PER_ROW ? shown[2 * PER_ROW - 2] : shown.at(-1);
          last = cut ? scenes.order.indexOf(cut) : scenes.order.length - 1;
        }
      }
      let behind = 0;
      scenes.order.forEach((id, i) => {
        const isBeyond = i > last;
        const cell = cells.get(id);
        if (!cell) return;
        cell.classList.toggle("beyond", isBeyond);
        if (isBeyond && !scenes.hidden.includes(id)) behind++;
      });
      const more = this.grid.querySelector(".expander");
      const showMore = this.more && (this.editing || behind > 0);
      more.hidden = !showMore;
      this.grid.classList.toggle("expanded", behind > 0 && this.expanded && !this.editing);
      if (!showMore) return;
      const before = last >= 0 ? cells.get(scenes.order[last]) : null;
      if (before ? before.nextElementSibling !== more : this.grid.firstElementChild !== more) {
        if (before) before.after(more);
        else this.grid.prepend(more);
      }
      const open = this.expanded && !this.editing;
      more.classList.toggle("draggable", this.editing);
      more.setAttribute("aria-expanded", String(open));
      more.querySelector("ha-icon").setAttribute("icon", open ? "mdi:chevron-up" : "mdi:chevron-down");
      more.querySelector(".what").textContent = open ? "Less" : "More";
      more.querySelector("small").textContent = this.editing ? "the rest go here" : open ? "" : `${behind} more`;
      more.title = this.editing
        ? "Drag a scene before More to keep it visible"
        : open ? "Show fewer scenes" : "Show the rest of the scenes";
    }
  }

  // ---- Rooms card ----------------------------------------------------------

  class ZhaScenesRooms extends CollapsibleBlocks {
    static layoutKey = "zha_scenes_rooms";

    _validate(config) {
      if (!Array.isArray(config.rooms)) throw new Error("rooms is required");
      this._reordering = false;
      this._editing = null;
    }

    getCardSize() {
      return 10;
    }

    _orderedIds() {
      const usual = this._config.rooms.map((r) => r.id);
      const order = this._layout.order.filter((id) => usual.includes(id));
      usual.forEach((id, i) => {
        if (!order.includes(id)) order.splice(i ? order.indexOf(usual[i - 1]) + 1 : 0, 0, id);
      });
      return order;
    }

    _render() {
      this._root.innerHTML = `
        <style>
          ${BLOCKS_CSS}
          ${DRAG_CSS}
          .toolbar { display: flex; align-items: center; gap: 4px; padding: 0 4px 8px; }
          .toolbar h2 { flex: 1; }
          .toolbar .hint { display: none; flex: 1; }
          .reordering .toolbar :is(h2, .hint) { display: block; flex: none; }
          .reordering .toolbar .hint { flex: 1; padding-left: 8px; }
          .reordering .fold { display: none; }
          ${SCENES_CSS}
          .head > zha-scenes-light-bar { display: block; }
          .sub-lights { display: flex; flex-direction: column; gap: 6px; padding: 6px; border-radius: 12px;
                        background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.03); }
          .reordering .block .head { outline: 1.5px dashed var(--primary-color); outline-offset: -1.5px; border-radius: var(--ha-card-border-radius, 12px); }
          .reordering .body { display: none; }
        </style>
        <div class="rooms">
        ${this._config.toolbar === false ? "" : `
        <div class="toolbar">
          <h2>Rooms</h2>
          <span class="hint">Drag the rooms into the order you want</span>
          <button class="fold" title="Collapse or expand every room"><ha-icon icon="mdi:unfold-less-horizontal"></ha-icon><span>Collapse all</span></button>
          <button class="reorder" title="Drag the rooms into another order"><ha-icon icon="mdi:swap-vertical"></ha-icon><span>Reorder</span></button>
        </div>`}
        <div class="blocks"></div>
        </div>`;

      const list = this._root.querySelector(".blocks");
      this._sorter = sortable(list, () => [...list.children], () => this._reordering, (ids) => {
        this._layout.order = ids;
        this._save();
        this._arrange();
      });
      this._sets = new Map();
      this._unbuilt = new Map();
      for (const r of this._config.rooms) {
        const head = document.createElement("div");
        head.className = "head";
        const bar = this._card(r.head);
        bar.addEventListener("zha-scenes-expand", () => this._toggleCollapsed(r.id));
        head.appendChild(bar);
        const el = this._block(r.id, head);
        list.appendChild(el);
        if (r.sub?.length || Array.isArray(r.scenes)) {
          this._unbuilt.set(r.id, () => {
            const body = el.querySelector(".body");
            if (r.sub?.length) {
              const drawer = document.createElement("div");
              drawer.className = "sub-lights";
              for (const sub of r.sub) drawer.appendChild(this._card(sub));
              body.appendChild(drawer);
            }
            if (Array.isArray(r.scenes)) {
              this._sceneSet(r.id, r.scenes, body, r);
            }
          });
        }
      }

      if (this._config.toolbar === false) return;
      onActivate(this._root.querySelector(".fold"), () => {
        const ids = this._config.rooms.map((r) => r.id);
        const allCollapsed = ids.every((id) => this._isCollapsed(id));
        this._layout.collapsed = allCollapsed ? [] : ids;
        this._save();
        this._arrange();
      });
      onActivate(this._root.querySelector(".reorder"), () => {
        this._reordering = !this._reordering;
        if (this._reordering) this._editing = null;
        this._arrange();
      });
    }

    _sceneSet(zoneId, configs, container, room = null) {
      const lights = Array.isArray(room?.lights)
        ? room.lights
        : (room?.head?.member_entities?.length
          ? room.head.member_entities
          : (room?.head?.entity ? [room.head.entity] : []));
      const zoneHasLights = lights.length > 0;
      const selectEntityId = room?.select_entity_id ?? configs[0]?.select_entity_id ?? null;
      const set = new SceneSet(this, configs, {
        key: zoneId,
        base: { zone_id: String(zoneId), select_entity_id: selectEntityId },
        save: (scenes) => setScenes(this._hass, zoneId, scenes),
        reset: () => resetZoneScenes(this._hass, zoneId),
        edit: () => {
          this._editing = this._editing === zoneId ? null : zoneId;
          this._arrange();
        },
        editor: (config) => openSceneEditor(this._hass, zoneId, config, zoneHasLights, { lights, selectEntityId }),
        more: true,
      });
      container.appendChild(set.grid);
      this._sets.set(zoneId, set);
      const liveScenes = shared.data?.zone_scenes?.[zoneId];
      if (Array.isArray(liveScenes)) set.sync(liveScenes);
    }

    _sharedChanged() {
      const zoneScenes = shared.data?.zone_scenes;
      if (zoneScenes) {
        for (const set of this._sets.values()) {
          if (Array.isArray(zoneScenes[set.key])) set.sync(zoneScenes[set.key]);
        }
      }
      this._arrange();
      for (const el of this._blocks.values()) {
        el.querySelector(".head > zha-scenes-light-bar")?.refreshShared?.();
      }
      for (const set of this._sets.values()) {
        for (const { card } of set.tiles) card.refreshShared?.();
      }
    }

    _showOpen(el, open) {
      el.querySelector(".head > zha-scenes-light-bar").expanded = open;
    }

    _arrange() {
      const list = this._root.querySelector(".blocks");
      const order = this._orderedIds();
      const ids = (els) => els.map((x) => x.dataset.id).join();
      if (ids([...list.children]) !== order.join()) for (const id of order) list.appendChild(this._blocks.get(id));
      for (const el of list.children) {
        el.classList.toggle("draggable", this._reordering);
        el.querySelector(".head").inert = this._reordering;
        if (this._reordering) el.tabIndex = 0;
        else el.removeAttribute("tabindex");
      }
      this._sorter.sync();
      if (this._layoutLoaded) {
        for (const [id, build] of this._unbuilt) {
          if (!this._isCollapsed(id)) {
            this._unbuilt.delete(id);
            build();
          }
        }
      }
      for (const set of this._sets.values()) {
        set.arrange(sceneOrder(set.ids, shared.data?.layouts?.[set.key]), this._editing === set.key);
      }
      this._root.querySelector(".rooms").classList.toggle("reordering", this._reordering);
      const reorder = this._root.querySelector(".reorder");
      const fold = this._root.querySelector(".fold");
      if (reorder && fold) {
        reorder.classList.toggle("active", this._reordering);
        reorder.querySelector("span").textContent = this._reordering ? "Done" : "Reorder";
        const allCollapsed = order.every((id) => this._isCollapsed(id));
        fold.querySelector("span").textContent = allCollapsed ? "Expand all" : "Collapse all";
        fold.querySelector("ha-icon").setAttribute("icon", allCollapsed ? "mdi:unfold-more-horizontal" : "mdi:unfold-less-horizontal");
      }
      super._arrange();
    }
  }

  // ---- Automations & scripts card -----------------------------------------

  const AUTOMATIONS_FOLD_KEY = "all";

  function entityDomain(entityId) {
    if (typeof entityId !== "string") return "";
    const dot = entityId.indexOf(".");
    return dot > 0 ? entityId.slice(0, dot) : "";
  }

  function automationIcon(entityId, state) {
    const custom = state?.attributes?.icon;
    if (typeof custom === "string" && custom.trim()) return custom.trim();
    const haystack = `${entityId || ""} ${state?.attributes?.friendly_name || ""}`.toLowerCase();
    if (haystack.includes("wake")) return "mdi:weather-sunset-up";
    if (haystack.includes("evening") || haystack.includes("sunset")) return "mdi:weather-sunset";
    if (haystack.includes("goodnight") || haystack.includes("night") || haystack.includes("bed")) return "mdi:weather-night";
    if (haystack.includes("coming") || haystack.includes("arriv")) return "mdi:home-import-outline";
    if (haystack.includes("leav")) return "mdi:home-export-outline";
    if (haystack.includes("away") || haystack.includes("mimic")) return "mdi:shield-home-outline";
    if (haystack.includes("dial")) return "mdi:knob";
    if (haystack.includes("dimmer") || haystack.includes("switch")) return "mdi:light-switch";
    return entityDomain(entityId) === "script" ? "mdi:script-text-outline" : "mdi:robot-outline";
  }

  function controlIcon(entityId, state) {
    const custom = state?.attributes?.icon;
    if (typeof custom === "string" && custom.trim()) return custom.trim();
    const domain = entityDomain(entityId);
    if (domain === "input_datetime" || domain === "time") return "mdi:clock-outline";
    if (domain === "input_number" || domain === "number") return "mdi:ray-vertex";
    if (domain === "input_boolean" || domain === "switch") return "mdi:toggle-switch-outline";
    if (domain === "input_select" || domain === "select") return "mdi:form-dropdown";
    return "mdi:tune";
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

  function firstControlTime(hass, controls) {
    for (const id of controls || []) {
      const domain = entityDomain(id);
      if (domain !== "input_datetime" && domain !== "time") continue;
      const st = hass?.states?.[id];
      if (!st || st.state === "unavailable" || st.state === "unknown") continue;
      if (domain === "input_datetime" && st.attributes?.has_time === false) continue;
      const hhmm = extractTimeHHMM(st.state);
      if (hhmm) return hhmm;
    }
    return "";
  }

  function formatLastTriggered(raw) {
    if (!raw) return "";
    const dt = new Date(raw);
    if (Number.isNaN(dt.getTime())) return "";
    const diffMs = Date.now() - dt.getTime();
    if (diffMs >= 0 && diffMs < 60000) return "Last run just now";
    if (diffMs >= 0 && diffMs < 3600000) return `Last run ${Math.floor(diffMs / 60000)}m ago`;
    const hh = String(dt.getHours()).padStart(2, "0");
    const mm = String(dt.getMinutes()).padStart(2, "0");
    if (diffMs >= 0 && diffMs < 86400000) return `Last run ${hh}:${mm}`;
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return `Last run ${months[dt.getMonth()]} ${dt.getDate()}`;
  }

  function formatAutomationWarnings(warnings) {
    if (!Array.isArray(warnings) || !warnings.length) return "";
    const byRoom = new Map();
    for (const w of warnings) {
      if (!w || typeof w !== "object") continue;
      const scene = (typeof w.scene_name === "string" ? w.scene_name.trim() : "")
        || (typeof w.scene_key === "string" ? w.scene_key.trim() : "");
      if (!scene) continue;
      const room = (typeof w.zone_name === "string" ? w.zone_name.trim() : "") || "Unknown room";
      let scenes = byRoom.get(room);
      if (!scenes) {
        scenes = [];
        byRoom.set(room, scenes);
      }
      if (!scenes.includes(scene)) scenes.push(scene);
    }
    const groups = [...byRoom.entries()];
    if (!groups.length) return "";
    return groups.map(([room, scenes]) => `${room} needs: ${scenes.join(", ")}`).join("; ");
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
    if (domain === "input_number" || domain === "number") {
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
    if (domain === "input_boolean" || domain === "switch") return "toggle";
    if (domain === "input_select" || domain === "select") return "select";
    return "missing";
  }

  function parseNumState(st) {
    const raw = st?.state;
    const ok = raw != null && raw !== "" && raw !== "unknown" && raw !== "unavailable" && Number.isFinite(Number(raw));
    return ok ? Number(raw) : null;
  }

  function pickerCandidates(states, domains, exclude, query) {
    return Object.values(states || {})
      .filter((st) => {
        if (!st?.entity_id || exclude.has(st.entity_id)) return false;
        if (!domains.includes(entityDomain(st.entity_id))) return false;
        if (!query) return true;
        const name = String(st.attributes?.friendly_name || "").toLowerCase();
        return name.includes(query) || st.entity_id.toLowerCase().includes(query);
      })
      .sort((a, b) => (a.attributes?.friendly_name || a.entity_id).localeCompare(b.attributes?.friendly_name || b.entity_id));
  }

  function makePickerItem(st, iconName, onClick, disabled = false) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "picker-item";
    if (disabled) btn.disabled = true;
    const icon = document.createElement("ha-icon");
    icon.setAttribute("icon", iconName);
    const text = document.createElement("span");
    text.className = "picker-item-text";
    const nameEl = document.createElement("span");
    nameEl.className = "picker-item-name";
    nameEl.textContent = st.attributes?.friendly_name || st.entity_id;
    const idEl = document.createElement("span");
    idEl.className = "picker-item-id";
    idEl.textContent = st.entity_id;
    text.append(nameEl, idEl);
    btn.append(icon, text);
    btn.addEventListener("click", onClick);
    return btn;
  }

  const EDIT_CANDIDATE_DOMAINS = new Set([...AUTOMATION_ROW_DOMAINS, ...AUTOMATION_CONTROL_DOMAINS]);

  class ZhaScenesAutomations extends ZhaScenesCard {
    static layoutKey = "zha_scenes_automations";

    static getStubConfig() {
      return { title: "Automations" };
    }

    _validate(config) {
      if (config && typeof config !== "object") throw new Error("Invalid configuration");
    }

    get _layoutKey() {
      return this._config?.layout_key || this.constructor.layoutKey;
    }

    getCardSize() {
      if (this.hidden) return 0;
      return Math.max(2, Math.min(10, this._items().length * 2 || 2));
    }

    setConfig(config) {
      this._layout = this._layout || { order: [], collapsed: [] };
      this._layoutDirty = Boolean(this._layoutDirty);
      this._editing = false;
      this._pickerFor = null;
      this._helperSearch = "";
      this._addSearch = "";
      this._pending = this._pending || new Map();
      this._rows = new Map();
      this._lastStatesRef = null;
      this._editSnapshot = null;
      this._addListKey = "";
      this._selfHidden = false;
      this._lastAutomationsRef = undefined;
      this._inUpdate = false;
      super.setConfig(config || {});
      if (this._hass) {
        if (this.isConnected) watchShared(this._hass, this);
        else watchSharedWeak(this._hass, this);
        if (!this._layoutLoaded && !this._layoutLoading) this._loadLayout();
      }
    }

    set hass(hass) {
      const first = !this._hass;
      const wasAdmin = Boolean(this._hass?.user?.is_admin);
      this._hass = hass;
      if (!this._config) return;
      if (first) {
        if (this.isConnected) watchShared(hass, this);
        else watchSharedWeak(hass, this);
        if (!this._layoutLoaded && !this._layoutLoading) this._loadLayout();
      }
      const isAdmin = this._isAdmin();
      if (wasAdmin !== isAdmin && !isAdmin && this._editing) {
        this._editing = false;
        this._pickerFor = null;
      }
      const ids = (this._watchIds = this._watchIds || this._watching());
      const changed = statesChanged(this, hass, ids);
      let editChanged = false;
      if (this._editing && isAdmin) {
        if (hass?.states !== this._lastStatesRef) {
          this._lastStatesRef = hass?.states || null;
          editChanged = this._editCandidatesChanged(hass);
        }
      } else {
        this._editSnapshot = null;
      }
      const automationsChanged = shared.data?.automations !== this._lastAutomationsRef;
      if (first || wasAdmin !== isAdmin || changed || editChanged || automationsChanged) {
        this._lastStatesRef = hass?.states || null;
        this._update();
      }
    }

    connectedCallback() {
      if (!this._hass) return;
      if (this._inUpdate) {
        if (this._weakRef) shared.weakCards.delete(this._weakRef);
        shared.cards.add(this);
        ensureSharedConnection(this._hass);
      } else {
        watchShared(this._hass, this);
      }
    }

    disconnectedCallback() {
      shared.cards.delete(this);
      this._clearAllPending();
      if (this._rows) {
        for (const entry of this._rows.values()) {
          for (const node of entry.controlNodes.values()) {
            this._cleanupControlNode(node);
          }
        }
      }
      if (this._selfHidden && typeof WeakRef === "function") {
        this._weakRef = this._weakRef || new WeakRef(this);
        shared.weakCards.add(this._weakRef);
      } else if (this._weakRef) {
        shared.weakCards.delete(this._weakRef);
      }
    }

    _editCandidatesChanged(hass) {
      const states = hass?.states || {};
      const next = new Map();
      for (const st of Object.values(states)) {
        const entityId = st?.entity_id;
        if (!entityId || !EDIT_CANDIDATE_DOMAINS.has(entityDomain(entityId))) continue;
        const a = st.attributes || {};
        next.set(entityId, `${a.friendly_name || ""}\0${a.icon || ""}\0${a.has_date ?? ""}\0${a.has_time ?? ""}`);
      }
      const prev = this._editSnapshot;
      this._editSnapshot = next;
      if (!prev || prev.size !== next.size) return true;
      for (const [id, sig] of next) {
        if (prev.get(id) !== sig) return true;
      }
      return false;
    }

    _isAdmin() {
      return Boolean(this._hass?.user?.is_admin);
    }

    _items() {
      return Array.isArray(shared.data?.automations) ? shared.data.automations : [];
    }

    _watching() {
      const ids = new Set();
      for (const item of this._items()) {
        if (item?.entity_id) ids.add(item.entity_id);
        for (const ctrl of item?.controls || []) {
          if (ctrl) ids.add(ctrl);
        }
      }
      return [...ids];
    }

    _sharedChanged() {
      this._watchIds = null;
      this._seen = null;
      if (this._config) this._update();
    }

    async _loadLayout() {
      if (!this._hass) return;
      this._layoutLoading = true;
      try {
        const loaded = await loadLayout(this._hass, this._layoutKey);
        if (!this._layoutDirty) this._layout = loaded;
        this._layoutLoaded = true;
      } finally {
        this._layoutLoading = false;
      }
      this._updateCollapse();
    }

    _saveLayout() {
      if (this._hass) saveLayout(this._hass, this._layoutKey, this._layout);
    }

    _isFolded() {
      return Boolean(this._layout?.collapsed?.includes(AUTOMATIONS_FOLD_KEY));
    }

    _toggleFold() {
      if (this._editing) return;
      const c = Array.isArray(this._layout?.collapsed) ? this._layout.collapsed : [];
      this._layoutDirty = true;
      this._layout.collapsed = c.includes(AUTOMATIONS_FOLD_KEY)
        ? c.filter((x) => x !== AUTOMATIONS_FOLD_KEY)
        : [...c, AUTOMATIONS_FOLD_KEY];
      this._saveLayout();
      this._updateCollapse();
    }

    _unfoldIfNeeded() {
      if (!this._isFolded()) return;
      this._layoutDirty = true;
      this._layout.collapsed = (this._layout.collapsed || []).filter((x) => x !== AUTOMATIONS_FOLD_KEY);
      this._saveLayout();
      this._updateCollapse();
    }

    _updateCollapse() {
      if (!this._el) return;
      const folded = this._isFolded() && !this._editing;
      this._el.wrap.classList.toggle("folded", folded);
      this._el.cardHead.setAttribute("aria-expanded", String(!folded));
    }

    _isFocused(el) {
      return Boolean(el && (document.activeElement === el || this._root?.activeElement === el));
    }

    _clearPending(entityId) {
      const p = this._pending?.get(entityId);
      if (p) {
        clearTimeout(p.timer);
        this._pending.delete(entityId);
      }
    }

    _clearAllPending() {
      if (!this._pending) return;
      for (const p of this._pending.values()) clearTimeout(p.timer);
      this._pending.clear();
    }

    _setPending(entityId, value) {
      this._clearPending(entityId);
      const timer = setTimeout(() => {
        this._pending.delete(entityId);
        this._update();
      }, PENDING_MS);
      this._pending.set(entityId, { value, timer });
      this._update();
    }

    _effectiveOn(entityId, state) {
      if (!state || state.state === "unavailable" || state.state === "unknown") {
        this._clearPending(entityId);
        return false;
      }
      const actual = state.state === "on";
      const pending = this._pending?.get(entityId);
      if (pending) {
        if (pending.value === actual) {
          this._clearPending(entityId);
          return actual;
        }
        return pending.value;
      }
      return actual;
    }

    _openMoreInfo(entityId) {
      if (!entityId) return;
      this.dispatchEvent(new CustomEvent("hass-more-info", {
        detail: { entityId },
        bubbles: true,
        composed: true,
      }));
    }

    _openHaEditor(entityId, configId) {
      if (!configId) return;
      const domain = entityDomain(entityId) === "script" ? "script" : "automation";
      const path = `/config/${domain}/edit/${encodeURIComponent(String(configId))}`;
      history.pushState(null, "", path);
      window.dispatchEvent(new CustomEvent("location-changed"));
    }

    _saveList(nextItems) {
      if (!this._hass) return;
      setAutomations(this._hass, nextItems);
    }

    _render() {
      this._clearAllPending();
      this._rows = new Map();
      this._addListKey = "";
      this._root.innerHTML = `
        <style>
          ${BLOCKS_CSS}
          ${CIRCLE_CSS}
          ${DRAG_CSS}
          :host([hidden]) { display: none !important; }
          [hidden] { display: none !important; }
          button { border: none; background: none; color: var(--secondary-text-color); font: inherit; font-size: 13px; cursor: pointer;
                   display: inline-flex; align-items: center; gap: 4px; padding: 6px 8px; border-radius: 18px; --mdc-icon-size: 20px; }
          button:hover:not(:disabled) { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06); }
          button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
          button:disabled { opacity: 0.45; cursor: default; }
          .toolbar { display: flex; align-items: center; gap: 4px; padding: 0 4px 8px; }
          .heading-wrap { margin: 0; display: inline-flex; align-items: center; }
          .card-head { display: inline-flex; align-items: center; gap: 2px; padding: 4px 6px 4px 0; border-radius: 8px;
                       font-size: 16px; font-weight: 500;
                       color: var(--primary-text-color); user-select: none; -webkit-tap-highlight-color: transparent; }
          .card-head:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.05); }
          .card-head .chev { --mdc-icon-size: 20px; }
          .folded .card-head .chev { transform: rotate(-90deg); }
          .folded .content { display: none; }
          .toolbar-space { flex: 1; }
          .toolbar .hint { display: none; margin-right: 4px; }
          .editing .toolbar .hint { display: inline; }
          .edit-btn.active { color: var(--primary-color); background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.12); }
          .empty-card { padding: 14px 16px; display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
          .empty-msg { font-size: 14px; color: var(--secondary-text-color); }
          .empty-add { color: var(--primary-color); background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.12); padding: 7px 14px; font-weight: 500; }
          .empty-add:hover:not(:disabled) { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.2); }
          .auto-row { padding: 10px 12px; display: flex; flex-direction: column; gap: 8px; box-sizing: border-box; }
          .editing .block .auto-row { outline: 1.5px dashed var(--primary-color); outline-offset: -1.5px; }
          .auto-row.missing, .auto-row.unavailable { opacity: 0.6; }
          .auto-row.on .circle { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.18); color: var(--primary-color); }
          .row-head { display: flex; align-items: center; gap: 8px; min-height: 44px; }
          .drag-handle { display: none; --mdc-icon-size: 20px; color: var(--secondary-text-color); flex: none; margin-left: -4px; }
          .editing .drag-handle { display: inline-flex; }
          .row-info { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; padding: 2px 4px; margin: -2px -4px;
                      border-radius: 10px; text-align: left; color: var(--primary-text-color); }
          .editing .row-info { pointer-events: none; }
          .row-text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
          .row-title, .row-sub { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .row-title { font-size: 14px; font-weight: 500; line-height: 20px; color: var(--primary-text-color); }
          .row-sub { font-size: 12px; line-height: 16px; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
          .row-actions { display: flex; align-items: center; gap: 6px; flex: none; }
          .editing .view-action { display: none !important; }
          .automations:not(.editing) .edit-action { display: none !important; }
          .icon-btn { width: 34px; height: 34px; padding: 0; justify-content: center; border-radius: 50%; --mdc-icon-size: 20px; }
          .remove-row { color: var(--error-color, #db4437); }
          .switch { position: relative; width: 42px; height: 24px; padding: 0; border-radius: 12px; flex: none;
                    background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.22); transition: background-color 160ms; }
          .switch:hover:not(:disabled) { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.3); }
          .switch[aria-checked="true"] { background: var(--primary-color); }
          .switch[aria-checked="true"]:hover:not(:disabled) { background: var(--primary-color); filter: brightness(1.06); }
          .switch-thumb { position: absolute; top: 3px; left: 3px; width: 18px; height: 18px; border-radius: 50%;
                          background: #fff; box-shadow: 0 1px 3px rgba(0, 0, 0, 0.32); transition: transform 160ms; }
          .switch[aria-checked="true"] .switch-thumb { transform: translateX(18px); }
          .switch.compact { width: 36px; height: 20px; border-radius: 10px; }
          .switch.compact .switch-thumb { top: 2px; left: 2px; width: 16px; height: 16px; }
          .switch.compact[aria-checked="true"] .switch-thumb { transform: translateX(16px); }
          .script-btn { padding: 6px 12px; border-radius: 18px; font-weight: 500; font-size: 13px; gap: 4px; --mdc-icon-size: 18px;
                        color: var(--primary-color); background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.12); }
          .script-btn:hover:not(:disabled) { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.2); }
          .script-btn.running { background: var(--primary-color); color: var(--text-primary-color, #fff); }
          .script-btn.running:hover:not(:disabled) { background: var(--primary-color); filter: brightness(1.08); }
          .row-warning { background: rgba(255, 166, 0, 0.14); border: 1px solid rgba(255, 166, 0, 0.35); border-radius: 8px;
                         padding: 6px 8px; display: flex; align-items: flex-start; gap: 6px; font-size: 12px; line-height: 1.35;
                         color: var(--primary-text-color); }
          .row-warning ha-icon { color: var(--warning-color, #ffa600); --mdc-icon-size: 16px; flex: none; margin-top: 1px; }
          .row-warning-text { flex: 1; min-width: 0; overflow-wrap: anywhere; }
          .editing .row-warning { display: none; }
          .controls { display: flex; flex-direction: column; gap: 6px; padding-top: 8px;
                      border-top: 1px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.1)); }
          .editing .controls { display: none; }
          .ctrl-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; min-height: 32px; }
          .ctrl-row.unavailable, .ctrl-row.missing { opacity: 0.6; }
          .ctrl-label { flex: 0 1 48%; min-width: 0; justify-content: flex-start; padding: 3px 4px; margin: -3px -4px; border-radius: 6px;
                        font-size: 13px; color: var(--secondary-text-color); text-align: left; }
          .ctrl-label span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .ctrl-widget { flex: 1; min-width: 0; display: flex; align-items: center; justify-content: flex-end; gap: 8px; }
          .ctrl-time, .ctrl-date, .ctrl-number, .ctrl-select {
            font: inherit; font-size: 13px; color: var(--primary-text-color);
            background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.05);
            border: 1px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.18));
            border-radius: 8px; padding: 4px 8px; max-width: 100%; box-sizing: border-box;
          }
          .ctrl-time:focus, .ctrl-date:focus, .ctrl-number:focus, .ctrl-select:focus {
            outline: none; border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color);
          }
          .ctrl-number { width: 76px; text-align: right; font-variant-numeric: tabular-nums; }
          .ctrl-select { min-width: 110px; max-width: 180px; cursor: pointer; }
          .ctrl-select option { background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color); }
          .ctrl-range { flex: 1; min-width: 72px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
          .ctrl-val, .ctrl-unit { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; font-variant-numeric: tabular-nums; flex: none; }
          .ctrl-missing { font-size: 12px; color: var(--secondary-text-color); font-style: italic; }
          .edit-controls { display: none; flex-direction: column; gap: 8px; padding-top: 8px;
                           border-top: 1px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.1)); }
          .editing .edit-controls { display: flex; }
          .ctrl-chips { display: flex; flex-wrap: wrap; gap: 6px; }
          .ctrl-chip { display: inline-flex; align-items: center; gap: 4px; padding: 3px 4px 3px 10px; border-radius: 14px;
                       font-size: 12px; color: var(--primary-text-color);
                       background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.07); max-width: 100%; }
          .ctrl-chip.missing { opacity: 0.65; }
          .ctrl-chip-name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 200px; }
          .chip-remove { width: 22px; height: 22px; padding: 0; justify-content: center; border-radius: 50%; --mdc-icon-size: 14px; }
          .add-helper-row { display: flex; align-items: center; gap: 8px; }
          .add-helper-btn { align-self: flex-start; padding: 5px 10px; font-size: 12px; font-weight: 500;
                            color: var(--primary-color); background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.1); --mdc-icon-size: 16px; }
          .add-helper-btn:hover:not(:disabled) { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.18); }
          .helper-limit { font-size: 11px; color: var(--secondary-text-color); }
          .helper-picker { display: flex; flex-direction: column; gap: 6px; padding: 8px; border-radius: 10px;
                           background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.04); }
          .helper-picker, .picker-search, .add-search { user-select: text; -webkit-user-select: text; }
          .add-panel { margin-top: 16px; padding: 12px 14px; display: flex; flex-direction: column; gap: 8px; }
          .add-panel-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
          .add-panel-title { font-size: 14px; font-weight: 500; color: var(--primary-text-color); }
          .add-panel-limit { font-size: 12px; color: var(--secondary-text-color); }
          .picker-search, .add-search {
            width: 100%; box-sizing: border-box; font: inherit; font-size: 13px; padding: 8px 10px; border-radius: 8px;
            border: 1px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.2));
            background: transparent; color: var(--primary-text-color);
          }
          .picker-search:focus, .add-search:focus { outline: none; border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color); }
          .picker-list, .add-list { display: flex; flex-direction: column; gap: 4px; max-height: 220px; overflow-y: auto; }
          .picker-item { width: 100%; box-sizing: border-box; justify-content: flex-start; gap: 8px; padding: 7px 10px; border-radius: 8px;
                         text-align: left; color: var(--primary-text-color); --mdc-icon-size: 18px;
                         background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.03); }
          .picker-item:hover:not(:disabled) { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.12); color: var(--primary-color); }
          .picker-item-text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
          .picker-item-name, .picker-item-id { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .picker-item-name { font-size: 13px; font-weight: 500; }
          .picker-item-id { font-size: 11px; color: var(--secondary-text-color); }
          .picker-empty { font-size: 12px; color: var(--secondary-text-color); padding: 6px 4px; }
        </style>
        <div class="automations">
          <div class="toolbar">
            <h2 class="heading-wrap">
              <button type="button" class="card-head" aria-expanded="true">
                <span class="heading"></span>
                <ha-icon class="chev" icon="mdi:chevron-down"></ha-icon>
              </button>
            </h2>
            <span class="toolbar-space"></span>
            <span class="hint">Drag to reorder</span>
            <button type="button" class="edit-btn" aria-pressed="false" hidden>
              <ha-icon icon="mdi:pencil-outline"></ha-icon>
              <span>Edit</span>
            </button>
          </div>
          <div class="content">
            <ha-card class="empty-card" hidden>
              <span class="empty-msg">No automations or scripts linked yet.</span>
              <button type="button" class="empty-add">
                <ha-icon icon="mdi:plus"></ha-icon>
                <span>Add automation or script</span>
              </button>
            </ha-card>
            <div class="blocks"></div>
            <ha-card class="add-panel" hidden>
              <div class="add-panel-head">
                <span class="add-panel-title">Add automation or script</span>
                <span class="add-panel-limit"></span>
              </div>
              <input type="search" class="add-search" autocomplete="off" placeholder="Search automations & scripts…" aria-label="Search automations and scripts">
              <div class="add-list"></div>
            </ha-card>
          </div>
        </div>`;

      const $ = (sel) => this._root.querySelector(sel);
      this._el = {
        wrap: $(".automations"),
        cardHead: $(".card-head"),
        heading: $(".heading"),
        editBtn: $(".edit-btn"),
        editBtnIcon: $(".edit-btn ha-icon"),
        editBtnText: $(".edit-btn span"),
        emptyCard: $(".empty-card"),
        emptyAdd: $(".empty-add"),
        blocks: $(".blocks"),
        addPanel: $(".add-panel"),
        addLimit: $(".add-panel-limit"),
        addSearch: $(".add-search"),
        addList: $(".add-list"),
      };

      const title = typeof this._config?.title === "string" && this._config.title.trim()
        ? this._config.title.trim()
        : "Automations";
      this._el.heading.textContent = title;
      this._el.cardHead.title = `Show or hide ${title.toLowerCase()}`;

      this._el.cardHead.addEventListener("click", () => this._toggleFold());
      this._el.editBtn.addEventListener("click", () => {
        if (!this._isAdmin()) return;
        this._editing = !this._editing;
        this._pickerFor = null;
        this._helperSearch = "";
        if (this._editing) {
          this._unfoldIfNeeded();
          this._editCandidatesChanged(this._hass);
          this._lastStatesRef = this._hass?.states || null;
        } else {
          this._editSnapshot = null;
        }
        this._update();
      });
      this._el.emptyAdd.addEventListener("click", () => {
        if (!this._isAdmin()) return;
        this._editing = true;
        this._pickerFor = null;
        this._helperSearch = "";
        this._unfoldIfNeeded();
        this._editCandidatesChanged(this._hass);
        this._lastStatesRef = this._hass?.states || null;
        this._update();
        this._el.addSearch.focus();
      });
      this._el.addSearch.addEventListener("input", () => {
        this._addSearch = this._el.addSearch.value;
        this._renderAddList();
      });

      this._sorter = sortable(
        this._el.blocks,
        () => [...this._el.blocks.children],
        () => this._editing && this._isAdmin(),
        (ids) => {
          const items = this._items();
          const byId = new Map(items.map((item) => [item.entity_id, item]));
          const seen = new Set();
          const reordered = [];
          for (const id of ids) {
            if (!id || seen.has(id)) continue;
            const found = byId.get(id);
            if (found) {
              seen.add(id);
              reordered.push(found);
            }
          }
          for (const item of items) {
            if (!seen.has(item.entity_id)) reordered.push(item);
          }
          if (reordered.length) this._saveList(reordered);
        },
      );
      this._updateCollapse();
    }

    _createRow(entityId) {
      const domain = entityDomain(entityId);
      const isScript = domain === "script";
      const block = document.createElement("div");
      block.className = "block";
      block.dataset.id = entityId;
      block.innerHTML = `
        <ha-card class="auto-row">
          <div class="row-head">
            <ha-icon class="drag-handle" icon="mdi:drag-vertical" aria-hidden="true"></ha-icon>
            <button type="button" class="row-info">
              <div class="circle"><ha-icon></ha-icon></div>
              <div class="row-text">
                <div class="row-title"></div>
                <div class="row-sub"></div>
              </div>
            </button>
            <div class="row-actions">
              <button type="button" class="icon-btn edit-link view-action" title="Edit in Home Assistant" hidden>
                <ha-icon icon="mdi:pencil-outline"></ha-icon>
              </button>
              ${isScript
                ? `<button type="button" class="script-btn view-action"><ha-icon icon="mdi:play"></ha-icon><span>Run</span></button>`
                : `<button type="button" class="icon-btn run-now view-action" title="Run now"><ha-icon icon="mdi:play"></ha-icon></button>
                   <button type="button" class="switch view-action" role="switch" aria-checked="false"><span class="switch-thumb"></span></button>`}
              <button type="button" class="icon-btn remove-row edit-action" title="Remove">
                <ha-icon icon="mdi:close"></ha-icon>
              </button>
            </div>
          </div>
          <div class="row-warning" role="status" hidden><ha-icon icon="mdi:alert-outline" aria-hidden="true"></ha-icon><span class="row-warning-text"></span></div>
          <div class="controls" hidden></div>
          <div class="edit-controls">
            <div class="ctrl-chips"></div>
            <div class="add-helper-row">
              <button type="button" class="add-helper-btn">
                <ha-icon icon="mdi:plus"></ha-icon>
                <span>Add helper</span>
              </button>
              <span class="helper-limit" hidden></span>
            </div>
            <div class="helper-picker" hidden>
              <input type="search" class="picker-search" autocomplete="off" placeholder="Search timers & helpers…" aria-label="Search timers and helpers">
              <div class="picker-list"></div>
            </div>
          </div>
        </ha-card>`;

      const $ = (sel) => block.querySelector(sel);
      const entry = {
        entityId,
        isScript,
        item: { entity_id: entityId, controls: [] },
        block,
        card: $(".auto-row"),
        rowInfo: $(".row-info"),
        icon: $(".circle ha-icon"),
        title: $(".row-title"),
        sub: $(".row-sub"),
        editLink: $(".edit-link"),
        runNow: $(".run-now"),
        toggleBtn: $(".switch"),
        scriptBtn: $(".script-btn"),
        scriptIcon: $(".script-btn ha-icon"),
        scriptText: $(".script-btn span"),
        removeBtn: $(".remove-row"),
        warningEl: $(".row-warning"),
        warningText: $(".row-warning-text"),
        controlsEl: $(".controls"),
        controlNodes: new Map(),
        chipsEl: $(".ctrl-chips"),
        addHelperBtn: $(".add-helper-btn"),
        helperLimit: $(".helper-limit"),
        helperPicker: $(".helper-picker"),
        pickerSearch: $(".picker-search"),
        pickerList: $(".picker-list"),
        _chipsKey: "",
        _pickerKey: "",
      };

      entry.rowInfo.addEventListener("click", () => {
        if (!this._editing) this._openMoreInfo(entityId);
      });

      entry.editLink.addEventListener("click", () => {
        if (entry.item?.config_id) this._openHaEditor(entityId, entry.item.config_id);
      });

      if (entry.runNow) {
        entry.runNow.addEventListener("click", () => {
          if (!this._hass) return;
          const st = this._hass.states?.[entityId];
          if (!st || st.state === "unavailable" || st.state === "unknown") return;
          Promise.resolve(
            this._hass.callService("automation", "trigger", { skip_condition: true }, { entity_id: entityId }),
          ).catch(() => {});
        });
      }

      if (entry.toggleBtn) {
        entry.toggleBtn.addEventListener("click", () => this._optimisticToggle(entityId, "automation"));
      }

      if (entry.scriptBtn) {
        entry.scriptBtn.addEventListener("click", () => this._optimisticToggle(entityId, "script"));
      }

      entry.removeBtn.addEventListener("click", () => {
        const cur = this._items();
        const idx = cur.findIndex((a) => a.entity_id === entityId);
        const nextFocusRowId = cur[idx + 1]?.entity_id ?? cur[idx - 1]?.entity_id ?? null;
        const next = cur.filter((a) => a.entity_id !== entityId);
        if (this._pickerFor === entityId) this._pickerFor = null;
        this._saveList(next);
        const nextRow = nextFocusRowId ? this._rows.get(nextFocusRowId) : null;
        (nextRow?.removeBtn || this._el?.addSearch || this._el?.editBtn)?.focus();
      });

      entry.addHelperBtn.addEventListener("click", () => {
        if ((entry.item?.controls?.length || 0) >= MAX_AUTOMATION_CONTROLS) return;
        if (this._pickerFor === entityId) {
          this._pickerFor = null;
          this._helperSearch = "";
        } else {
          this._pickerFor = entityId;
          this._helperSearch = "";
          entry.pickerSearch.value = "";
        }
        this._update();
        if (this._pickerFor === entityId) entry.pickerSearch.focus();
      });

      entry.helperPicker.addEventListener("pointerdown", (ev) => ev.stopPropagation());
      entry.helperPicker.addEventListener("keydown", (ev) => ev.stopPropagation());
      entry.pickerSearch.addEventListener("input", () => {
        this._helperSearch = entry.pickerSearch.value;
        this._renderHelperPicker(entry);
      });

      return entry;
    }

    _updateRow(entry, item) {
      entry.item = item;
      const entityId = item.entity_id;
      const st = this._hass?.states?.[entityId] || null;
      const missing = !st;
      const unavailable = !missing && (st.state === "unavailable" || st.state === "unknown");
      const effectiveOn = this._effectiveOn(entityId, st);
      const name = st?.attributes?.friendly_name || entityId;

      entry.block.classList.toggle("draggable", this._editing);
      if (this._editing) {
        entry.block.tabIndex = 0;
        entry.block.setAttribute("role", "group");
        entry.block.setAttribute("aria-label", `${name}, use arrow keys to reorder`);
      } else {
        entry.block.removeAttribute("tabindex");
        entry.block.removeAttribute("role");
        entry.block.removeAttribute("aria-label");
      }
      entry.rowInfo.tabIndex = this._editing ? -1 : 0;

      entry.card.classList.toggle("on", !missing && !unavailable && effectiveOn);
      entry.card.classList.toggle("missing", missing);
      entry.card.classList.toggle("unavailable", unavailable);

      entry.icon.setAttribute("icon", automationIcon(entityId, st));
      entry.title.textContent = name;
      entry.rowInfo.title = name;

      let subtitle = "";
      if (missing) {
        subtitle = "Missing entity";
      } else if (entry.isScript) {
        if (unavailable) subtitle = "Unavailable";
        else if (effectiveOn) subtitle = "Running";
        else {
          const timeSummary = firstControlTime(this._hass, item.controls);
          subtitle = timeSummary ? `Ready · ${timeSummary}` : "Ready";
        }
      } else {
        const baseStatus = unavailable ? "Unavailable" : (effectiveOn ? "On" : "Off");
        const timeSummary = firstControlTime(this._hass, item.controls);
        const lastRun = !timeSummary ? formatLastTriggered(st.attributes?.last_triggered) : "";
        subtitle = timeSummary
          ? `${baseStatus} · ${timeSummary}`
          : (lastRun ? `${baseStatus} · ${lastRun}` : baseStatus);
      }
      entry.sub.textContent = subtitle;

      const canEditInHa = this._isAdmin() && Boolean(item.config_id);
      entry.editLink.hidden = !canEditInHa;
      entry.editLink.setAttribute("aria-label", `Edit ${name} in Home Assistant`);
      entry.removeBtn.setAttribute("aria-label", `Remove ${name}`);

      const disabled = missing || unavailable;
      if (entry.runNow) {
        entry.runNow.disabled = disabled;
        entry.runNow.setAttribute("aria-label", `Run ${name} now`);
      }
      if (entry.toggleBtn) {
        entry.toggleBtn.disabled = disabled;
        entry.toggleBtn.setAttribute("aria-checked", String(!disabled && effectiveOn));
        entry.toggleBtn.setAttribute("aria-label", `Toggle ${name}`);
      }
      if (entry.scriptBtn) {
        entry.scriptBtn.disabled = disabled;
        const running = !disabled && effectiveOn;
        entry.scriptBtn.classList.toggle("running", running);
        entry.scriptIcon.setAttribute("icon", running ? "mdi:stop" : "mdi:play");
        entry.scriptText.textContent = running ? "Stop" : "Run";
        entry.scriptBtn.setAttribute("aria-label", `${running ? "Stop" : "Run"} ${name}`);
      }

      const warnText = formatAutomationWarnings(item.warnings);
      entry.warningEl.hidden = !warnText;
      if (entry.warningText.textContent !== warnText) entry.warningText.textContent = warnText;

      this._syncRowControls(entry, item);
      if (this._editing) this._renderEditControls(entry, item);
    }

    _syncRowControls(entry, item) {
      const controls = Array.isArray(item.controls) ? item.controls : [];
      entry.controlsEl.hidden = controls.length === 0;
      const keep = new Set(controls);
      for (const [ctrlId, node] of entry.controlNodes) {
        if (!keep.has(ctrlId)) {
          this._cleanupControlNode(node);
          node.row.remove();
          entry.controlNodes.delete(ctrlId);
        }
      }
      for (const ctrlId of controls) {
        let node = entry.controlNodes.get(ctrlId);
        if (!node) {
          node = this._createControlRow(ctrlId);
          entry.controlNodes.set(ctrlId, node);
        }
        this._updateControlRow(node, ctrlId);
      }
      const domOrder = [...entry.controlsEl.children].map((el) => el.dataset.ctrlId);
      if (domOrder.join() !== controls.join()) {
        for (const ctrlId of controls) {
          const node = entry.controlNodes.get(ctrlId);
          if (node) entry.controlsEl.appendChild(node.row);
        }
      }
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

    _createControlRow(ctrlId) {
      const row = document.createElement("div");
      row.className = "ctrl-row";
      row.dataset.ctrlId = ctrlId;
      const labelBtn = document.createElement("button");
      labelBtn.type = "button";
      labelBtn.className = "ctrl-label";
      const labelText = document.createElement("span");
      labelBtn.appendChild(labelText);
      labelBtn.addEventListener("click", () => this._openMoreInfo(ctrlId));
      const widget = document.createElement("div");
      widget.className = "ctrl-widget";
      row.append(labelBtn, widget);
      return {
        ctrlId,
        row,
        labelBtn,
        labelText,
        widget,
        kind: null,
        input: null,
        readout: null,
        optionsKey: "",
        dragging: false,
        dragTimer: null,
        pendingVal: null,
        pendingTimer: null,
      };
    }

    _optimisticToggle(entityId, domain, { allowUnknown = false } = {}) {
      if (!this._hass) return;
      const st = this._hass.states?.[entityId];
      if (!st || st.state === "unavailable" || (!allowUnknown && st.state === "unknown")) return;
      const isOn = this._effectiveOn(entityId, st);
      this._setPending(entityId, !isOn);
      Promise.resolve(
        this._hass.callService(domain, isOn ? "turn_off" : "turn_on", {}, { entity_id: entityId }),
      ).catch(() => {
        this._clearPending(entityId);
        this._update();
      });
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
        const span = document.createElement("span");
        span.className = "ctrl-missing";
        span.textContent = "Missing";
        node.widget.appendChild(span);
        return;
      }

      if (kind === "time" || kind === "datetime_time") {
        const input = document.createElement("input");
        input.type = "time";
        input.className = "ctrl-time";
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
        const input = document.createElement("input");
        input.type = "date";
        input.className = "ctrl-date";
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

      if (kind === "range") {
        const input = document.createElement("input");
        input.type = "range";
        input.className = "ctrl-range";
        const valEl = document.createElement("span");
        valEl.className = "ctrl-val";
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
        const input = document.createElement("input");
        input.type = "number";
        input.className = "ctrl-number";
        const unitEl = document.createElement("span");
        unitEl.className = "ctrl-unit";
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

      if (kind === "toggle") {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "switch compact";
        btn.setAttribute("role", "switch");
        btn.setAttribute("aria-checked", "false");
        const thumb = document.createElement("span");
        thumb.className = "switch-thumb";
        btn.appendChild(thumb);
        btn.addEventListener("click", () => this._optimisticToggle(ctrlId, domain, { allowUnknown: true }));
        node.input = btn;
        node.widget.appendChild(btn);
        return;
      }

      if (kind === "select") {
        const select = document.createElement("select");
        select.className = "ctrl-select";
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
        const isOn = !unavailable && this._effectiveOn(ctrlId, st);
        node.input.setAttribute("aria-checked", String(isOn));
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
      node.labelText.textContent = label;
      node.labelBtn.title = label;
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
          node.input.replaceChildren();
          for (const opt of options) {
            const optEl = document.createElement("option");
            optEl.value = opt;
            optEl.textContent = opt;
            node.input.appendChild(optEl);
          }
        }
      }
      this._syncControlValue(node, ctrlId);
    }

    _renderEditControls(entry, item) {
      const controls = Array.isArray(item.controls) ? item.controls : [];
      const chips = controls.map((ctrlId) => {
        const st = this._hass?.states?.[ctrlId];
        return { ctrlId, missing: !st, label: st?.attributes?.friendly_name || ctrlId };
      });
      const chipsKey = JSON.stringify(chips.map((c) => [c.ctrlId, c.missing, c.label]));
      if (entry._chipsKey !== chipsKey) {
        entry._chipsKey = chipsKey;
        entry.chipsEl.replaceChildren();
        for (const c of chips) {
          const chip = document.createElement("span");
          chip.className = c.missing ? "ctrl-chip missing" : "ctrl-chip";
          const nameSpan = document.createElement("span");
          nameSpan.className = "ctrl-chip-name";
          nameSpan.textContent = c.missing ? `${c.ctrlId} (missing)` : c.label;
          const rmBtn = document.createElement("button");
          rmBtn.type = "button";
          rmBtn.className = "chip-remove";
          rmBtn.dataset.ctrlId = c.ctrlId;
          rmBtn.title = `Remove ${c.label}`;
          rmBtn.setAttribute("aria-label", `Remove ${c.label}`);
          const rmIcon = document.createElement("ha-icon");
          rmIcon.setAttribute("icon", "mdi:close");
          rmBtn.appendChild(rmIcon);
          rmBtn.addEventListener("click", () => {
            const curControls = entry.item?.controls || [];
            const idx = curControls.indexOf(c.ctrlId);
            const nextFocusId = curControls[idx + 1] ?? curControls[idx - 1] ?? null;
            const next = this._items().map((a) => (
              a.entity_id === entry.entityId
                ? { ...a, controls: (a.controls || []).filter((id) => id !== c.ctrlId) }
                : a
            ));
            this._saveList(next);
            const nextBtn = nextFocusId
              ? [...entry.chipsEl.querySelectorAll(".chip-remove")].find((b) => b.dataset.ctrlId === nextFocusId)
              : null;
            (nextBtn || entry.addHelperBtn).focus();
          });
          chip.append(nameSpan, rmBtn);
          entry.chipsEl.appendChild(chip);
        }
      }

      const atLimit = controls.length >= MAX_AUTOMATION_CONTROLS;
      entry.addHelperBtn.disabled = atLimit;
      entry.helperLimit.hidden = !atLimit;
      entry.helperLimit.textContent = atLimit ? `Limit: ${MAX_AUTOMATION_CONTROLS}` : "";
      if (atLimit && this._pickerFor === item.entity_id) {
        this._pickerFor = null;
      }

      const pickerOpen = this._pickerFor === item.entity_id && !atLimit;
      entry.helperPicker.hidden = !pickerOpen;
      if (pickerOpen) this._renderHelperPicker(entry);
      else entry._pickerKey = "";
    }

    _renderHelperPicker(entry) {
      const attached = new Set(entry.item?.controls || []);
      const query = (this._helperSearch || "").trim().toLowerCase();
      const candidates = pickerCandidates(this._hass?.states, AUTOMATION_CONTROL_DOMAINS, attached, query);
      const pickerKey = JSON.stringify([
        query,
        [...attached],
        candidates.map((st) => [st.entity_id, st.attributes?.friendly_name || st.entity_id, controlIcon(st.entity_id, st)]),
      ]);
      if (entry._pickerKey === pickerKey) return;
      entry._pickerKey = pickerKey;

      entry.pickerList.replaceChildren();
      if (!candidates.length) {
        const empty = document.createElement("div");
        empty.className = "picker-empty";
        empty.textContent = query ? "No matching timers or helpers." : "No more timers or helpers available.";
        entry.pickerList.appendChild(empty);
        return;
      }

      for (const st of candidates) {
        entry.pickerList.appendChild(makePickerItem(st, controlIcon(st.entity_id, st), () => {
          let nextCount = (entry.item?.controls || []).length;
          const next = this._items().map((a) => {
            if (a.entity_id !== entry.entityId) return a;
            const cur = Array.isArray(a.controls) ? a.controls : [];
            if (cur.includes(st.entity_id) || cur.length >= MAX_AUTOMATION_CONTROLS) return a;
            nextCount = cur.length + 1;
            return { ...a, controls: [...cur, st.entity_id] };
          });
          this._saveList(next);
          if (nextCount >= MAX_AUTOMATION_CONTROLS) {
            ([...entry.chipsEl.querySelectorAll(".chip-remove")].at(-1) || entry.removeBtn).focus();
          } else {
            entry.pickerSearch.focus();
          }
        }));
      }
    }

    _renderAddList() {
      const items = this._items();
      const atLimit = items.length >= MAX_AUTOMATION_ROWS;
      this._el.addLimit.textContent = atLimit ? `Limit: ${MAX_AUTOMATION_ROWS}` : "";
      this._el.addSearch.disabled = atLimit;

      const linked = new Set(items.map((a) => a.entity_id));
      const query = (this._addSearch || "").trim().toLowerCase();
      const candidates = pickerCandidates(this._hass?.states, AUTOMATION_ROW_DOMAINS, linked, query);
      const addKey = JSON.stringify([
        atLimit,
        query,
        [...linked],
        candidates.map((st) => [st.entity_id, st.attributes?.friendly_name || st.entity_id, automationIcon(st.entity_id, st)]),
      ]);
      if (this._addListKey === addKey) return;
      this._addListKey = addKey;

      this._el.addList.replaceChildren();
      if (!candidates.length) {
        const empty = document.createElement("div");
        empty.className = "picker-empty";
        empty.textContent = query ? "No matching automations or scripts." : "All automations and scripts are already linked.";
        this._el.addList.appendChild(empty);
        return;
      }

      for (const st of candidates) {
        this._el.addList.appendChild(makePickerItem(st, automationIcon(st.entity_id, st), () => {
          const cur = this._items();
          if (cur.length >= MAX_AUTOMATION_ROWS || cur.some((a) => a.entity_id === st.entity_id)) return;
          const next = [...cur, { entity_id: st.entity_id, controls: [] }];
          this._saveList(next);
          (next.length >= MAX_AUTOMATION_ROWS ? this._el.editBtn : this._el.addSearch).focus();
        }, atLimit));
      }
    }

    _update() {
      if (!this._el) return;
      this._inUpdate = true;
      let emitVisibilityChanged = false;
      try {
        const items = this._items();
        const isAdmin = this._isAdmin();
        if (!isAdmin && this._editing) {
          this._editing = false;
          this._pickerFor = null;
        }

        const hideCard = items.length === 0 && !isAdmin;
        const prevHidden = Boolean(this.hidden);
        this._selfHidden = hideCard;
        this._lastAutomationsRef = shared.data?.automations;
        this.hidden = hideCard;
        emitVisibilityChanged = prevHidden !== hideCard;
        if (hideCard) {
          if (emitVisibilityChanged) {
            emitVisibilityChanged = false;
            this.dispatchEvent(new Event("card-visibility-changed", { bubbles: true, composed: true }));
          }
          return;
        }

        this._el.wrap.classList.toggle("editing", this._editing);
        this._el.editBtn.hidden = !isAdmin;
        if (isAdmin) {
          this._el.editBtn.classList.toggle("active", this._editing);
          this._el.editBtn.setAttribute("aria-pressed", String(this._editing));
          this._el.editBtnIcon.setAttribute("icon", this._editing ? "mdi:check" : "mdi:pencil-outline");
          this._el.editBtnText.textContent = this._editing ? "Done" : "Edit";
          this._el.editBtn.title = this._editing ? "Finish editing" : "Edit list";
        } else {
          this._el.editBtn.setAttribute("aria-pressed", "false");
        }

        this._el.emptyCard.hidden = !(items.length === 0 && isAdmin && !this._editing);
        this._el.blocks.hidden = items.length === 0;
        this._el.addPanel.hidden = !(this._editing && isAdmin);

        const keep = new Set(items.map((a) => a.entity_id));
        for (const [id, entry] of this._rows) {
          if (!keep.has(id)) {
            if (entry.controlNodes) {
              for (const node of entry.controlNodes.values()) {
                this._cleanupControlNode(node);
              }
            }
            entry.block.remove();
            this._rows.delete(id);
            if (this._pickerFor === id) this._pickerFor = null;
          }
        }
        for (const item of items) {
          let entry = this._rows.get(item.entity_id);
          if (!entry) {
            entry = this._createRow(item.entity_id);
            this._rows.set(item.entity_id, entry);
          }
          this._updateRow(entry, item);
        }
        if (!this._sorter?.isDragging()) {
          const domOrder = [...this._el.blocks.children].map((el) => el.dataset.id);
          const wantOrder = items.map((a) => a.entity_id);
          if (domOrder.join() !== wantOrder.join()) {
            for (const id of wantOrder) {
              const entry = this._rows.get(id);
              if (entry) this._el.blocks.appendChild(entry.block);
            }
          }
        }

        this._sorter.sync();
        this._updateCollapse();
        if (this._editing && isAdmin) this._renderAddList();
        if (emitVisibilityChanged) {
          emitVisibilityChanged = false;
          this.dispatchEvent(new Event("card-visibility-changed", { bubbles: true, composed: true }));
        }
      } finally {
        this._inUpdate = false;
      }
    }
  }

  // ---- Scene editor --------------------------------------------------------

  const DEFAULT_SPEED = 0.627;
  const MAX_CUSTOM_EFFECTS = 50;
  const DEFAULT_EFFECT_CATEGORIES = [
    { key: "flames", name: "Flames", effects: ["candle", "fire"] },
    { key: "sparkly", name: "Sparkly", effects: ["glisten", "sparkle"] },
    { key: "wavy", name: "Wavy", effects: ["underwater", "cosmos"] },
    { key: "drops", name: "Drops", effects: ["sunbeam", "enchant"] },
    { key: "loops", name: "Loops", effects: ["prism", "opal"] },
  ];
  const EFFECT_CATEGORY_VISUALS = {
    flames: { icon: "mdi:fire", gradient: "linear-gradient(135deg, #ff9a3c, #ff4d00)" },
    sparkly: { icon: "mdi:shimmer", gradient: "linear-gradient(135deg, #ffd36e, #9542ff)" },
    wavy: { icon: "mdi:waves", gradient: "linear-gradient(135deg, #0097ff, #6d3dff)" },
    drops: { icon: "mdi:water-outline", gradient: "linear-gradient(135deg, #63bfff, #ff9474)" },
    loops: { icon: "mdi:looks", gradient: "linear-gradient(135deg, #7456ff, #ff4eb0, #ffc04a, #34dcd6)" },
  };
  const CT_MIN_KELVIN = 2000;
  const CT_MAX_KELVIN = 6500;
  const CT_HARD_MIN_KELVIN = 1500;
  const CT_HARD_MAX_KELVIN = 9000;

  function rgbToXy(rgb) {
    const r0 = Math.max(0, Math.min(255, Number(rgb[0]) || 0));
    const g0 = Math.max(0, Math.min(255, Number(rgb[1]) || 0));
    const b0 = Math.max(0, Math.min(255, Number(rgb[2]) || 0));
    if (r0 + g0 + b0 === 0) return [0, 0];
    const lin = (v) => {
      const c = v / 255;
      return c > 0.04045 ? ((c + 0.055) / 1.055) ** 2.4 : c / 12.92;
    };
    const r = lin(r0);
    const g = lin(g0);
    const b = lin(b0);
    const X = r * 0.664511 + g * 0.154324 + b * 0.162028;
    const Y = r * 0.283881 + g * 0.668433 + b * 0.047685;
    const Z = r * 0.000088 + g * 0.072310 + b * 0.986039;
    const sum = X + Y + Z;
    return sum > 0 ? [Number((X / sum).toFixed(3)), Number((Y / sum).toFixed(3))] : [0, 0];
  }

  function cie1960Uv(x, y) {
    const denom = -2 * x + 12 * y + 3;
    return denom > 0 ? [(4 * x) / denom, (6 * y) / denom] : [0, 0];
  }

  function planckianXy(mireds) {
    const kelvin = Math.min(25000, Math.max(1667, 1_000_000 / mireds));
    const t = 1000 / kelvin;
    const x = kelvin <= 4000
      ? -0.2661239 * (t ** 3) - 0.2343589 * (t ** 2) + 0.8776956 * t + 0.179910
      : -3.0258469 * (t ** 3) + 2.1070379 * (t ** 2) + 0.2226347 * t + 0.240390;
    let y;
    if (kelvin <= 2222) {
      y = -1.1063814 * (x ** 3) - 1.34811020 * (x ** 2) + 2.18555832 * x - 0.20219683;
    } else if (kelvin <= 4000) {
      y = -0.9549476 * (x ** 3) - 1.37418593 * (x ** 2) + 2.09137015 * x - 0.16748867;
    } else {
      y = 3.0817580 * (x ** 3) - 5.87338670 * (x ** 2) + 3.75112997 * x - 0.37001483;
    }
    return [x, y];
  }

  function nearestPlanckianKelvin(rgb, xy = null) {
    const pt = (Array.isArray(xy) && xy.length === 2 && Number.isFinite(xy[0]) && Number.isFinite(xy[1]))
      ? xy
      : rgbToXy(rgb || AMBER);
    const [u0, v0] = cie1960Uv(pt[0], pt[1]);
    const distSq = (mireds) => {
      const [px, py] = planckianXy(mireds);
      const [u, v] = cie1960Uv(px, py);
      return (u - u0) ** 2 + (v - v0) ** 2;
    };
    const lo = 153;
    const hi = 500;
    let best = lo;
    let bestDist = Infinity;
    for (let m = lo; m <= hi; m += 8) {
      const d = distSq(m);
      if (d < bestDist) {
        bestDist = d;
        best = m;
      }
    }
    const endDist = distSq(hi);
    if (endDist < bestDist) {
      bestDist = endDist;
      best = hi;
    }
    const fineLo = Math.max(lo, best - 8);
    const fineHi = Math.min(hi, best + 8);
    for (let m = fineLo; m <= fineHi; m++) {
      const d = distSq(m);
      if (d < bestDist) {
        bestDist = d;
        best = m;
      }
    }
    return Math.min(CT_MAX_KELVIN, Math.max(CT_MIN_KELVIN, Math.floor(1_000_000 / best)));
  }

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
    const rgbs = Array.isArray(scene?.rgb_colors) ? scene.rgb_colors.filter((c) => Array.isArray(c) && c.length >= 3) : [];
    const bris = Array.isArray(scene?.brightness) ? scene.brightness : [];
    const xys = Array.isArray(scene?.xy_colors) ? scene.xy_colors : [];
    let stops = rgbs.slice(0, 9).map((rgb, i) => {
      const stop = {
        rgb: [Number(rgb[0]) || 0, Number(rgb[1]) || 0, Number(rgb[2]) || 0],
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

  const BUILTIN_SMART_TEMPLATES = [
    {
      key: "natural_light",
      name: "Natural light",
      transition: 60,
      slots: [
        { kind: "time", scene_key: "nightlight", hour: 0, minute: 0 },
        { kind: "time", scene_key: "energize", hour: 7, minute: 0 },
        { kind: "time", scene_key: "concentrate", hour: 10, minute: 0 },
        { kind: "sunset", scene_key: "read", offset_minutes: 0 },
        { kind: "time", scene_key: "relax", hour: 20, minute: 0 },
        { kind: "time", scene_key: "rest", hour: 22, minute: 0 },
      ],
    },
    {
      key: "golden_hours",
      name: "Golden hours",
      transition: 60,
      slots: [
        { kind: "time", scene_key: "nighttime", hour: 0, minute: 0 },
        { kind: "time", scene_key: "arise", hour: 7, minute: 0 },
        { kind: "time", scene_key: "shine", hour: 16, minute: 0 },
        { kind: "sunset", scene_key: "storybook", offset_minutes: 0 },
        { kind: "time", scene_key: "unwind", hour: 20, minute: 0 },
        { kind: "time", scene_key: "sleepy", hour: 22, minute: 0 },
      ],
    },
    {
      key: "natures_colours",
      name: "Nature's colours",
      transition: 60,
      slots: [
        { kind: "time", scene_key: "nighttime", hour: 0, minute: 0 },
        { kind: "time", scene_key: "babys_breath", hour: 7, minute: 0 },
        { kind: "time", scene_key: "blossom", hour: 10, minute: 0 },
        { kind: "sunset", scene_key: "amber_bloom", offset_minutes: 0 },
        { kind: "time", scene_key: "pensive", hour: 20, minute: 0 },
        { kind: "time", scene_key: "dreamy_dusk", hour: 22, minute: 0 },
      ],
    },
  ];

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

  function smartSlotsFromScene(scene) {
    if (Array.isArray(scene?.slots) && scene.slots.length >= 2) {
      return scene.slots.slice(0, 24).map(normalizeSmartSlot);
    }
    const fallback = BUILTIN_SMART_TEMPLATES.find((t) => t.key === scene?.key);
    if (fallback) return fallback.slots.map(normalizeSmartSlot);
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

  function formatSolarOffset(kind, offsetMinutes) {
    const event = kind === "sunrise" ? "sunrise" : "sunset";
    if (!Number.isFinite(offsetMinutes)) return "−720 to 720 min";
    const n = Math.trunc(offsetMinutes);
    if (n === 0) return `At ${event}`;
    if (n < 0) return `${Math.abs(n)} min before ${event}`;
    return `${n} min after ${event}`;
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

  function smartMaxTransition(slots) {
    const minGap = smartFixedMinGapSeconds(slots);
    if (minGap == null) return 1800;
    if (minGap <= 0) return 0;
    return Math.min(1800, minGap - 1);
  }

  function truncateName(text, max = 50) {
    return Array.from(String(text || "")).slice(0, max).join("");
  }

  function humanizeSceneKey(key) {
    const text = String(key || "").replace(/^(?:custom|smart)[:_]/, "").replace(/_/g, " ").trim();
    return text ? text[0].toUpperCase() + text.slice(1) : "Scene";
  }

  function editorErrorText(err) {
    const code = err?.code;
    if (code === "name_taken") return "A scene with that name already exists.";
    if (code === "too_many") return "Scene limit reached. Delete one first.";
    if (code === "scene_in_use") return "This scene is used in a 24hr scene. Remove it there first.";
    if (code === "unknown_scene") return "One of those scenes is no longer available.";
    if (code === "unauthorized") return "You can't edit these scenes.";
    if (code === "not_found") return "Room or scene not found.";
    if (code === "not_loaded") return "ZHA Scenes isn't loaded right now.";
    if (code === "invalid_format") return "Something went wrong saving this scene.";
    if (code === "invalid") return err?.message || "Please check the scene details and try again.";
    return `Couldn't do that: ${errText(err)}`;
  }

  const DEFAULT_PALETTE_CATEGORIES = [
    "Daily",
    "Cozy",
    "Serenity",
    "Peaceful",
    "Dreamy",
    "Sunrise",
    "Refreshing",
    "Pure",
    "Lush",
    "Vibrant",
    "Party vibes",
    "Futuristic",
    "Romantic",
    "Luxurious",
    "Wanderlust",
    "Rustic",
    "Winter whisper",
    "Winter holidays",
    "Halloween",
    "Race Day",
    "Sports live",
  ];

  const QUICK_WHITES = [
    { name: "Candle", temp: "2200 K", kelvin: 2200, hex: "#ffa257", rgb: [255, 162, 87] },
    { name: "Warm", temp: "2700 K", kelvin: 2700, hex: "#ffc18d", rgb: [255, 193, 141] },
    { name: "Neutral", temp: "4000 K", kelvin: 4000, hex: "#ffe4c6", rgb: [255, 228, 198] },
    { name: "Daylight", temp: "6500 K", kelvin: 6500, hex: "#f2f6ff", rgb: [242, 246, 255] },
  ];

  const defaultStaticColour = () => ({ rgb: [255, 178, 94], brightness: 75 });
  const defaultDynamicStops = () => [
    { rgb: [255, 122, 47], brightness: 90 },
    { rgb: [138, 77, 255], brightness: 75 },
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
    if (scene?.kind === "standard" || scene?.kind === "saved" || isStaticCustomScene(scene)) return "static";
    return "dynamic";
  }

  function librarySceneSubtitle(scene) {
    if (!scene) return "";
    if (scene.kind === "smart") {
      return scene.slot_label ? `24hr · ${scene.slot_label}` : "24hr scene";
    }
    if (scene.kind === "standard") return "Standard";
    if (scene.kind === "saved") return "Saved";
    if (scene.kind === "effect") return scene.source === "custom" ? "Custom · Effect" : "Effect";
    if (isCustomLibraryScene(scene)) return isStaticCustomScene(scene) ? "Custom · Static" : "Custom · Dynamic";
    if (scene.kind === "palette") {
      return typeof scene.category === "string" && scene.category.trim() ? scene.category.trim() : "Dynamic";
    }
    return scene.kind || "";
  }

  function matchesLibraryPrefix(text, query) {
    if (!text) return false;
    const lower = String(text).toLowerCase();
    return lower.startsWith(query) || lower.split(/[\s\-·]+/).some((word) => word.startsWith(query));
  }

  function matchesLibrarySearch(scene, query) {
    if (!scene) return false;
    if (!query) return true;
    const identityFields = [scene.name, scene.key, scene.category, scene.slot_label, scene.chip_name, scene.base];
    if (identityFields.some((value) => value && String(value).toLowerCase().includes(query))) {
      return true;
    }
    const split = librarySceneSplit(scene);
    const kindSynonyms = [librarySplitLabel(split), librarySceneSubtitle(scene)];
    if (scene.kind === "smart") {
      kindSynonyms.push("smart", "24hr", "24-hour", "24 hour");
      if (scene.source === "custom") kindSynonyms.push("custom", "custom 24hr", "custom smart");
    } else if (scene.kind === "standard") kindSynonyms.push("standard", "white");
    else if (scene.kind === "saved") kindSynonyms.push("saved", "saved scene");
    else if (scene.kind === "effect") {
      kindSynonyms.push("effect", "effects", "hue effect");
      if (scene.source === "custom") kindSynonyms.push("custom", "custom effect");
    } else if (isCustomLibraryScene(scene)) {
      if (isStaticCustomScene(scene)) kindSynonyms.push("custom", "static", "custom static");
      else kindSynonyms.push("custom", "custom palette");
    } else kindSynonyms.push("dynamic scene");
    return kindSynonyms.some((term) => matchesLibraryPrefix(term, query));
  }

  function openSceneEditor(hass, zoneId, config = null, zoneHasLights = null, context = null) {
    const scene = config?.scene ?? (config?.key ? config : null);
    if (scene && !canEditScene(scene)) return;
    const editor = document.createElement("zha-scenes-scene-editor");
    document.body.appendChild(editor);
    editor.open(hass, zoneId, config, zoneHasLights, context);
  }

  class ZhaScenesSceneEditor extends HTMLElement {
    open(hass, zoneId, config = null, zoneHasLights = null, context = null) {
      const scene = config?.scene ?? (config?.key ? config : null);
      if (scene && !canEditScene(scene)) {
        this.remove();
        return;
      }
      this._hass = hass;
      this._zoneId = String(zoneId);
      const zone = findZone(lastSetup, { zone_id: this._zoneId });
      const zoneLights = zone?.lamps?.length
        ? zone.lamps.map((l) => l.entity_id).filter(Boolean)
        : (zone?.light_entity_id ? [zone.light_entity_id] : []);
      this._lights = Array.isArray(context?.lights) && context.lights.length ? context.lights : zoneLights;
      this._hasLights = zoneHasLights != null ? Boolean(zoneHasLights) : this._lights.length > 0;
      this._selectEntityId = context?.selectEntityId || config?.select_entity_id || zone?.select_entity_id || null;

      const isDeepLinkEffect = Boolean(scene && scene.kind === "effect");
      const isCreate = !scene || isDeepLinkEffect;
      const isEditCustomPalette = Boolean(scene && scene.kind === "palette" && scene.source === "custom");
      const isEditCustomSmart = Boolean(scene && scene.kind === "smart" && scene.source === "custom");
      const isCopyBuiltInSmart = Boolean(scene && scene.kind === "smart" && scene.source !== "custom");
      const isCopyStandard = Boolean(scene && scene.kind === "standard");
      const isCopyBuiltInPalette = Boolean(scene && scene.kind === "palette" && scene.source !== "custom");
      const isCopyBuiltIn = isCopyBuiltInPalette || isCopyStandard || isCopyBuiltInSmart;
      const isEditSaved = Boolean(scene && scene.kind === "saved");
      this._sourceScene = scene || null;
      this._sceneEntityId = (isEditCustomPalette || isEditSaved) ? (scene?.scene_entity_id || null) : null;

      const rawPaletteStops = (isEditCustomPalette || isCopyBuiltInPalette || isCopyStandard)
        ? paletteStopsFromScene(
          isCopyStandard
            ? {
              ...scene,
              rgb_colors: Array.isArray(scene.rgb_colors) ? scene.rgb_colors.slice(0, 1) : [],
              brightness: Array.isArray(scene.brightness) ? scene.brightness.slice(0, 1) : [],
              xy_colors: Array.isArray(scene.xy_colors) ? scene.xy_colors.slice(0, 1) : [],
            }
            : scene,
        )
        : null;
      const startsStaticPalette = Boolean(rawPaletteStops && rawPaletteStops.length <= 1);
      this._isCreate = isCreate;
      this._isEditCustomPalette = isEditCustomPalette;
      this._isEditCustomSmart = isEditCustomSmart;
      this._isCopyBuiltIn = isCopyBuiltIn;
      this._isEditSaved = isEditSaved;
      this._lastNewMode = "static";
      this._mode = isCreate
        ? "library"
        : (isEditSaved
          ? "saved"
          : ((isEditCustomSmart || isCopyBuiltInSmart)
            ? "smart"
            : (startsStaticPalette ? "static" : "dynamic")));
      this._paletteId = isEditCustomPalette ? scene.key : null;
      this._smartKey = isEditCustomSmart ? scene.key : null;
      this._smartIcon = (isEditCustomSmart || isCopyBuiltInSmart)
        ? (scene.icon || "mdi:theme-light-dark")
        : "mdi:theme-light-dark";
      this._sceneKey = isEditSaved ? scene.key : null;
      this._existingRgbs = isEditSaved && Array.isArray(scene.rgb_colors) ? scene.rgb_colors : [];
      this._name = isCopyBuiltIn
        ? truncateName(`Copy of ${scene.name || scene.key}`)
        : (!isCreate && scene ? truncateName(scene.name || scene.key || "") : "");
      if (rawPaletteStops) {
        this._staticColour = cloneColourStop(rawPaletteStops[0]);
        if (rawPaletteStops.length >= 2) {
          this._colours = rawPaletteStops.map(cloneColourStop);
          this._seededDynamicFromStatic = false;
        } else {
          this._colours = [
            cloneColourStop(rawPaletteStops[0]),
            { rgb: shiftHue(rawPaletteStops[0].rgb, 45), brightness: rawPaletteStops[0].brightness },
          ];
          this._seededDynamicFromStatic = true;
        }
      } else {
        this._staticColour = defaultStaticColour();
        this._colours = defaultDynamicStops();
        this._seededDynamicFromStatic = false;
      }
      this._speed = (isEditCustomPalette || isCopyBuiltInPalette) && typeof scene?.speed === "number" && Number.isFinite(scene.speed)
        ? Math.min(1, Math.max(0, scene.speed))
        : DEFAULT_SPEED;
      const rawCt = (isEditCustomPalette || isCopyBuiltInPalette || isCopyStandard) ? colorTempFromScene(scene) : null;
      this._staticColorTemp = startsStaticPalette ? cloneColorTemp(rawCt) : null;
      this._dynamicColorTemp = (!startsStaticPalette && rawCt) ? cloneColorTemp(rawCt) : null;
      this._smartSlots = (isEditCustomSmart || isCopyBuiltInSmart)
        ? smartSlotsFromScene(scene)
        : defaultSmartSlots();
      this._smartTransition = (isEditCustomSmart || isCopyBuiltInSmart)
        && typeof scene?.transition === "number" && Number.isFinite(scene.transition)
        ? Math.max(0, Math.min(1800, Math.round(scene.transition)))
        : DEFAULT_SMART_TRANSITION;
      this._applyToAllZones = false;
      const offeredKeys = (shared.data?.zone_scenes?.[this._zoneId] || zone?.scenes || [])
        .filter((s) => s.kind !== "saved")
        .map((s) => s.key);
      this._initialLibraryKeys = new Set(offeredKeys);
      this._selectedKeys = new Set(offeredKeys);
      this._libraryScenes = [];
      this._paletteCategories = DEFAULT_PALETTE_CATEGORIES;
      this._effectCategories = DEFAULT_EFFECT_CATEGORIES;
      this._effectCategory = "flames";
      this._focusedEffectKey = null;
      this._customEffectEditor = null;
      this._pendingEffectSpeeds = new Map();
      this._pendingCustomSpeeds = new Map();
      this._armedDeleteEffectKey = null;
      this._pendingEffectDeepLink = isDeepLinkEffect
        ? { key: scene.key, base: scene.base || scene.key, editCustom: scene.source === "custom" }
        : null;
      this._libraryStatus = (isCreate || this._mode === "smart") ? "loading" : "idle";
      this._libraryError = "";
      this._librarySearch = "";
      this._librarySplit = isDeepLinkEffect ? "effect" : "dynamic";
      this._libraryCategory = "all";
      this._librarySearchSplit = null;
      this._librarySelectedOnly = false;
      this._lastLibraryViewKey = null;
      this._libraryToken = null;
      this._replace = false;
      this._trying = false;
      this._previewed = false;
      this._effectPreviewing = false;
      this._effectPreviewed = false;
      this._effectTrial = null;
      this._effectTried = null;
      this._saved = false;
      this._sending = false;
      this._tried = null;
      this._trial = null;
      this._endingPreview = null;
      this._scaling = null;
      this._smartSlotIds = new WeakMap();
      this._smartSlotUidCounter = 0;
      this._renderedSmartTemplatesKey = null;
      openEditors.add(this);

      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = `
        <style>
          ${FOCUS_CSS}
          dialog { border: none; border-radius: var(--ha-dialog-border-radius, 24px); padding: 24px; box-sizing: border-box;
                   width: min(500px, calc(100vw - 32px)); max-height: calc(100vh - 32px); overflow-y: auto;
                   background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color);
                   font-family: var(--paper-font-body1_-_font-family, inherit); }
          @media (max-width: 420px) { dialog { padding: 18px; } }
          dialog::backdrop { background: rgba(0, 0, 0, 0.5); }
          header { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
          .header-text { min-width: 0; }
          h2 { margin: 0; font-size: 20px; font-weight: 500; line-height: 24px; }
          .header-zone { font-size: 12px; line-height: 16px; color: var(--secondary-text-color); }
          .swatch { width: 40px; height: 40px; border-radius: 50%; background: var(--swatch); flex: none;
                    display: flex; align-items: center; justify-content: center; color: var(--ink); --mdc-icon-size: 20px; }
          .tabs { display: grid; grid-template-columns: repeat(2, 1fr); gap: 4px; padding: 4px; margin-bottom: 16px; border-radius: 12px;
                  background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06); }
          .tab { justify-content: center; gap: 6px; border-radius: 9px; padding: 9px 6px; font-weight: 500; font-size: 13px; line-height: 16px;
                 color: var(--secondary-text-color); text-align: center; white-space: nowrap; min-width: 0; --mdc-icon-size: 16px; }
          .tab.active { background: var(--ha-card-background, var(--card-background-color, #fff));
                        color: var(--primary-text-color); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.14); }
          .field { display: flex; flex-direction: column; gap: 6px; margin-bottom: 4px; }
          .field-label, .label { font-size: 13px; font-weight: 500; color: var(--secondary-text-color); }
          .label { margin: 16px 0 6px; display: flex; align-items: baseline; gap: 6px; }
          .label .hint { margin-left: auto; font-weight: 400; font-size: 12px; }
          .name-input, .library-search { box-sizing: border-box; width: 100%; font: inherit; font-size: 15px; padding: 10px 12px;
                         border-radius: 10px; border: 1px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.24));
                         background: transparent; color: var(--primary-text-color); }
          .name-input:focus, .library-search:focus { outline: none; border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color); }
          .library-controls { display: flex; flex-direction: column; gap: 8px; }
          .library-splits { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; }
          .library-controls .library-splits { display: flex; gap: 6px; }
          .library-controls .split-pill { flex: 1 1 auto; min-width: 0; padding: 7px 6px; }
          .pill-label { overflow: hidden; text-overflow: ellipsis; }
          .new-kind-bar { margin-bottom: 14px; }
          .new-kind-bar.two-col { grid-template-columns: repeat(2, minmax(0, 1fr)); }
          .split-pill { min-width: 0; white-space: nowrap; justify-content: center; gap: 5px; padding: 7px 4px; border-radius: 10px;
                        font-size: 13px; font-weight: 500; --mdc-icon-size: 16px;
                        color: var(--secondary-text-color); background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06);
                        border: 1.5px solid transparent; transition: background-color 140ms, border-color 140ms, color 140ms; }
          .split-pill:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.11); }
          .split-pill.active { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.14);
                               border-color: rgba(var(--rgb-primary-color, 3, 169, 244), 0.45);
                               color: var(--primary-color); }
          .pill-count { font-size: 11px; font-weight: 600; padding: 1px 5px; border-radius: 10px; font-variant-numeric: tabular-nums;
                        background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08); color: inherit; }
          .split-pill.active .pill-count { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.18); }
          .library-chips { display: flex; flex-wrap: nowrap; gap: 6px; overflow-x: auto; padding: 2px 1px 4px;
                           scrollbar-width: thin; -webkit-overflow-scrolling: touch; }
          .chip { flex: none; white-space: nowrap; gap: 5px; padding: 5px 11px; border-radius: 16px; font-size: 12px; font-weight: 500;
                  color: var(--secondary-text-color); background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06); }
          .chip:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.11); }
          .chip.active { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.16); color: var(--primary-color); }
          .chip-count { font-size: 11px; opacity: 0.72; font-variant-numeric: tabular-nums; }
          .library-summary-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 8px;
                                 margin: 12px 0 8px; min-height: 28px; }
          .library-selected-chip { display: inline-flex; align-items: center; gap: 5px; padding: 4px 11px 4px 8px; border-radius: 16px;
                                   font-size: 12px; font-weight: 600; line-height: 16px; color: var(--secondary-text-color);
                                   background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06);
                                   border: 1.5px solid transparent; white-space: nowrap; --mdc-icon-size: 15px;
                                   transition: background-color 140ms, border-color 140ms, color 140ms; }
          .library-selected-chip:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.11); }
          .library-selected-chip.active { color: var(--primary-color); background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.14);
                                          border-color: rgba(var(--rgb-primary-color, 3, 169, 244), 0.45); }
          .library-summary-meta { display: inline-flex; align-items: center; gap: 6px; margin-left: auto; min-width: 0; }
          .library-summary { font-size: 12px; font-weight: 500; color: var(--secondary-text-color); }
          .library-clear { padding: 3px 8px; font-size: 12px; }
          .library-status { padding: 20px 12px; text-align: center; font-size: 13px; color: var(--secondary-text-color);
                            display: flex; flex-direction: column; align-items: center; gap: 8px; }
          .library-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px;
                          max-height: min(340px, 44vh); overflow-y: auto; padding: 2px; }
          .library-group-header { grid-column: 1 / -1; display: flex; align-items: center; justify-content: space-between; gap: 8px;
                                  padding: 8px 4px 2px; font-size: 11px; font-weight: 600; letter-spacing: 0.04em;
                                  text-transform: uppercase; color: var(--secondary-text-color); }
          .library-group-header:first-child { padding-top: 2px; }
          .library-group-count { font-weight: 500; opacity: 0.8; font-variant-numeric: tabular-nums; }
          @media (max-width: 420px) { .library-grid { grid-template-columns: 1fr; } }
          .library-card { width: 100%; box-sizing: border-box; text-align: left; padding: 8px 10px; border-radius: 12px;
                          gap: 10px; justify-content: flex-start; color: var(--primary-text-color);
                          background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.04);
                          border: 1.5px solid transparent; transition: background-color 140ms, border-color 140ms; }
          .library-card:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08); }
          .library-card.selected { border-color: var(--primary-color);
                                   background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.1); }
          .lib-swatch { width: 34px; height: 34px; border-radius: 50%; flex: none;
                        display: inline-flex; align-items: center; justify-content: center;
                        background: var(--swatch); color: var(--ink); --mdc-icon-size: 18px; }
          .lib-swatch.white-swatch { box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.16); }
          .lib-meta { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
          .lib-name, .lib-sub { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .lib-name { font-size: 13px; font-weight: 500; line-height: 17px; color: var(--primary-text-color); }
          .lib-sub { font-size: 11px; line-height: 14px; color: var(--secondary-text-color); }
          .lib-check { flex: none; --mdc-icon-size: 18px; color: var(--secondary-text-color); opacity: 0.45; }
          .library-card.selected .lib-check { color: var(--primary-color); opacity: 1; }
          .library-empty { padding: 18px 12px; text-align: center; border-radius: 12px;
                           background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.04); }
          .library-empty-text { margin: 0 0 10px; font-size: 13px; color: var(--secondary-text-color); }
          .library-empty-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 6px; }
          .library-empty-actions button { padding: 6px 12px; font-size: 13px;
                                          background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.12); }
          .colours { display: grid; gap: 8px; }
          .row { display: flex; align-items: center; gap: 8px; height: 40px; }
          input[type="color"] { width: 40px; height: 32px; padding: 0; border: none; background: none; cursor: pointer; flex: none; }
          input[type="range"] { flex: 1; min-width: 0; accent-color: var(--primary-color); }
          .value { width: 48px; font-size: 13px; color: var(--secondary-text-color); text-align: right; flex: none;
                   font-variant-numeric: tabular-nums; }
          button { border: none; background: none; font: inherit; font-size: 14px; cursor: pointer; color: var(--primary-color);
                   display: inline-flex; align-items: center; gap: 4px; padding: 8px 12px; border-radius: 18px; --mdc-icon-size: 20px; }
          button:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06); }
          button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
          .more { margin-top: 4px; }
          [hidden] { display: none !important; }
          button:disabled { opacity: 0.5; cursor: default; }
          .static-colour-card { position: relative; display: flex; align-items: center; gap: 12px; padding: 10px 12px; border-radius: 12px;
                               background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.04);
                               border: 1px solid rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08); cursor: pointer; }
          .static-colour-card:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.07); }
          .static-colour-card:has(.static-colour-input:focus-visible) { outline: 2px solid var(--primary-color); outline-offset: 2px; }
          .static-colour-card .static-colour-input { position: absolute; left: 12px; top: 10px; width: 44px; height: 44px; opacity: 0; cursor: pointer; }
          .static-swatch { width: 44px; height: 44px; border-radius: 50%; flex: none;
                           border: 1px solid rgba(255, 255, 255, 0.18);
                           box-shadow: 0 0 18px var(--static-glow, rgba(255, 178, 94, 0.35)); }
          .static-meta { flex: 1; min-width: 0; }
          .static-label { display: block; font-size: 14px; font-weight: 500; color: var(--primary-text-color); }
          .static-hex { display: block; font-size: 12px; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
          .static-change { color: var(--primary-color); font-size: 13px; font-weight: 500; flex: none; }
          .quick-whites { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; }
          .quick-white { display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 7px 2px 6px; border-radius: 10px;
                         background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.04); border: 1.5px solid transparent;
                         color: var(--primary-text-color); min-width: 0; }
          .quick-white:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08); }
          .quick-white.active { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.14);
                               border-color: rgba(var(--rgb-primary-color, 3, 169, 244), 0.45); }
          .quick-white i { display: block; width: 22px; height: 22px; border-radius: 50%; border: 1px solid rgba(255, 255, 255, 0.2); }
          .quick-white b { font-size: 11px; font-weight: 500; line-height: 13px; }
          .quick-white span { font-size: 10px; color: var(--secondary-text-color); line-height: 12px; font-variant-numeric: tabular-nums; }
          .ct-section { margin-top: 14px; padding: 12px; border-radius: 12px;
                        background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.04);
                        border: 1px solid rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08); }
          .ct-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
          .ct-title-wrap { min-width: 0; }
          .ct-title { font-size: 13px; font-weight: 500; color: var(--primary-text-color); }
          .ct-subtitle { font-size: 11px; color: var(--secondary-text-color); }
          .ct-mode-bar { display: inline-grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 4px; flex: none; }
          .ct-mode-pill { padding: 5px 10px; font-size: 12px; border-radius: 9px; }
          .ct-auto-note { display: flex; align-items: center; gap: 8px; margin-top: 8px; font-size: 12px;
                          color: var(--secondary-text-color); }
          .ct-dot { width: 12px; height: 12px; border-radius: 50%; flex: none; border: 1px solid rgba(0, 0, 0, 0.16); }
          .ct-controls { margin-top: 10px; }
          .ct-temp-row { display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px; }
          .ct-kelvin-badge { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600;
                             color: var(--primary-text-color); font-variant-numeric: tabular-nums; }
          .ct-slider-wrap { display: flex; flex-direction: column; gap: 4px; }
          input[type="range"].ct-kelvin { -webkit-appearance: none; appearance: none; width: 100%; height: 32px;
                                          border-radius: 16px; cursor: pointer; margin: 0; padding: 0 3px; box-sizing: border-box;
                                          background: linear-gradient(to right, #ff9933 0%, #ffc987 22%, #fff3e0 44%, #ffffff 62%, #d4e8ff 82%, #a6d1ff 100%);
                                          box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.14); accent-color: auto; }
          input[type="range"].ct-kelvin:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
          input[type="range"].ct-kelvin::-webkit-slider-thumb { -webkit-appearance: none; appearance: none;
                                                                width: 24px; height: 24px; border-radius: 50%;
                                                                background: var(--ct-thumb, #ffc18d); border: 3px solid #fff;
                                                                box-shadow: 0 1px 4px rgba(0, 0, 0, 0.38); cursor: pointer; }
          input[type="range"].ct-kelvin::-moz-range-thumb { width: 24px; height: 24px; border-radius: 50%;
                                                            background: var(--ct-thumb, #ffc18d); border: 3px solid #fff;
                                                            box-shadow: 0 1px 4px rgba(0, 0, 0, 0.38); cursor: pointer; }
          .ct-scale { display: flex; justify-content: space-between; font-size: 11px; color: var(--secondary-text-color);
                      font-variant-numeric: tabular-nums; }
          .ct-presets { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; margin-top: 8px; }
          .ct-bri-label { margin-top: 10px; }
          .check-row { display: flex; align-items: flex-start; gap: 10px; margin-top: 12px; font-size: 14px; cursor: pointer; }
          .check-row input { width: 18px; height: 18px; margin: 1px 0 0; accent-color: var(--primary-color); flex: none; }
          .check-text { font-size: 14px; line-height: 20px; }
          .check-text span, .check-row > span { display: block; font-size: 12px; line-height: 15px; color: var(--secondary-text-color); }
          .subtitle { margin: 12px 0; font-size: 13px; line-height: 18px; color: var(--secondary-text-color); }
          .live-preview { margin-top: 12px; padding: 12px; border-radius: 12px;
                          background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.04); }
          .live-summary { font-size: 12px; font-weight: 500; color: var(--secondary-text-color); margin-bottom: 8px; }
          .live-lamps { display: flex; flex-wrap: wrap; gap: 6px; }
          .lamp-chip { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px 4px 6px; border-radius: 14px;
                       font-size: 12px; color: var(--primary-text-color);
                       background: var(--ha-card-background, var(--card-background-color, #fff));
                       box-shadow: 0 1px 2px rgba(0, 0, 0, 0.12); }
          .lamp-dot { width: 14px; height: 14px; border-radius: 50%; flex: none; }
          .remove { padding: 6px; color: var(--secondary-text-color); }
          .effects-panel { max-height: min(420px, 52vh); overflow-y: auto; padding: 2px 1px 4px; }
          .fx-cat-tabs { display: flex; gap: 6px; margin-bottom: 10px; }
          .fx-cat-tab { flex: 1 0 auto; border: 1px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.16));
                        background: none; border-radius: 18px; padding: 5px 9px 5px 6px; cursor: pointer; display: inline-flex;
                        align-items: center; justify-content: center; gap: 5px; font-size: 12.5px; font-weight: 500;
                        color: var(--secondary-text-color); white-space: nowrap; }
          .fx-cat-tab:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06); }
          .fx-cat-tab.on { border-color: var(--primary-color); color: var(--primary-color);
                           background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.12); }
          .fx-orb { width: 20px; height: 20px; border-radius: 50%; display: inline-flex; align-items: center;
                    justify-content: center; color: #fff; background: var(--fx-g); flex: none; --mdc-icon-size: 12px; }
          .fx-group + .fx-group { margin-top: 12px; padding-top: 12px;
                                  border-top: 1px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.12)); }
          .fx-gh { display: flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 500;
                   color: var(--primary-text-color); margin-bottom: 7px; --mdc-icon-size: 16px; }
          .fx-gh ha-icon { color: var(--secondary-text-color); }
          .fx-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr)); gap: 8px; }
          .fx-card { position: relative; border-radius: 12px; padding: 8px; box-sizing: border-box;
                     background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.04);
                     display: flex; flex-direction: column; gap: 7px; cursor: pointer;
                     border: 2px solid transparent; transition: border-color 140ms, background-color 140ms;
                     user-select: none; }
          .fx-card:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.07); }
          .fx-card:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
          .fx-card.sel { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.09);
                         border-color: rgba(var(--rgb-primary-color, 3, 169, 244), 0.35); }
          .fx-card.focused { border-color: var(--primary-color); }
          .fx-bar { height: 36px; border-radius: 8px; background: var(--fx-g); display: flex; align-items: center;
                    padding-left: 9px; color: var(--fx-ink, #fff); --mdc-icon-size: 18px; }
          .fx-bar.white-swatch { box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.16); }
          .fx-tick { position: absolute; top: 5px; right: 5px; z-index: 2; width: 22px; height: 22px; border-radius: 50%;
                     border: 1.5px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.24));
                     background: var(--ha-card-background, var(--card-background-color, #fff)); padding: 0;
                     display: flex; align-items: center; justify-content: center; color: transparent; --mdc-icon-size: 13px;
                     box-shadow: 0 1px 3px rgba(0, 0, 0, 0.28); }
          .fx-tick:hover { background: var(--ha-card-background, var(--card-background-color, #fff)); }
          .fx-card.sel .fx-tick, .fx-card.sel .fx-tick:hover { background: var(--primary-color); border-color: var(--primary-color); color: #fff; }
          .fx-row-foot { display: flex; align-items: center; gap: 3px; min-height: 22px; }
          .fx-ln { font-weight: 500; font-size: 12.5px; line-height: 1.25; flex: 1; min-width: 0; color: var(--primary-text-color);
                   white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .fx-acts { display: inline-flex; gap: 0; flex: none; margin: -2px -4px -2px 0; }
          .fx-act-btn { width: 24px; height: 24px; padding: 0; border-radius: 50%; justify-content: center;
                        color: var(--secondary-text-color); --mdc-icon-size: 14px; }
          .fx-act-btn:hover { color: var(--primary-text-color); }
          .fx-act-btn.armed, .fx-act-btn.armed:hover { color: var(--error-color, #db4437);
                                                       background: rgba(219, 68, 55, 0.12); }
          .fx-addcard { align-items: center; justify-content: center; gap: 4px; width: 100%; border-radius: 12px;
                        border: 1.5px dashed var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.24));
                        background: none; color: var(--primary-color); min-height: 83px; padding: 8px;
                        flex-direction: column; font-weight: 500; font-size: 13px; --mdc-icon-size: 22px; }
          .fx-addcard:hover { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.07);
                              border-color: rgba(var(--rgb-primary-color, 3, 169, 244), 0.5); }
          .fx-speedbar { margin-top: 8px; border-radius: 12px; padding: 8px 12px;
                         background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.04);
                         display: flex; align-items: center; gap: 10px; }
          .fx-speed-lbl { font-size: 12.5px; font-weight: 500; color: var(--secondary-text-color); flex: none; }
          .fx-speed-val, .fx-range-val { min-width: 38px; text-align: right; font-size: 12px; font-weight: 500;
                                         color: var(--secondary-text-color); font-variant-numeric: tabular-nums; flex: none; }
          .fx-speed-reset { width: 28px; height: 28px; padding: 0; border-radius: 50%; justify-content: center;
                            color: var(--secondary-text-color); --mdc-icon-size: 16px; flex: none; }
          .fx-custom-ed { margin-top: 8px; border-radius: 14px; padding: 12px; display: grid; gap: 10px;
                          border: 1px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.16));
                          background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.02); }
          .fx-ce-head { display: flex; align-items: center; gap: 8px; }
          .fx-ce-title { flex: 1; font-weight: 500; font-size: 14px; color: var(--primary-text-color); }
          .fx-ce-close { width: 30px; height: 30px; padding: 0; border-radius: 50%; justify-content: center;
                         color: var(--secondary-text-color); --mdc-icon-size: 18px; }
          .fx-ce-preview { height: 10px; border-radius: 6px; background: var(--fx-g); }
          .fx-ce-preview.white-swatch { box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.16); }
          .fx-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
          .fx-lbl { font-size: 12px; font-weight: 500; color: var(--secondary-text-color); width: 72px; flex: none; }
          .fx-cchip { width: 28px; height: 28px; border-radius: 50%; border: 0; padding: 0; cursor: pointer; flex: none;
                      display: inline-flex; align-items: center; justify-content: center; position: relative;
                      box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.16); color: #fff; --mdc-icon-size: 15px; }
          .fx-cchip.on { box-shadow: 0 0 0 2px var(--ha-card-background, var(--card-background-color, #fff)), 0 0 0 4px var(--primary-color); }
          .fx-cchip.picker { background: conic-gradient(red, yellow, lime, cyan, blue, magenta, red); }
          .fx-cchip.white { background: linear-gradient(90deg, #ffa65a, #fff3e0, #cfe3ff); color: rgba(0, 0, 0, 0.72); }
          .fx-cchip input[type="color"] { position: absolute; inset: 0; opacity: 0; cursor: pointer; width: 100%; height: 100%; }
          .fx-kelvin-val { font-size: 12px; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
          .fx-range { flex: 1 1 150px; min-width: 0; display: flex; align-items: center; gap: 8px; }
          input[type="range"].fx-kelvin { -webkit-appearance: none; appearance: none; width: 100%; height: 10px; border-radius: 5px;
                                          background: linear-gradient(90deg, #ff8a2b, #ffd2a1, #fff6ec, #d6e6ff);
                                          box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.14); accent-color: auto; }
          input[type="range"].fx-kelvin::-webkit-slider-thumb { -webkit-appearance: none; width: 18px; height: 18px; border-radius: 50%;
                                                                background: #fff; border: 1px solid rgba(0, 0, 0, 0.2); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.35); }
          input[type="range"].fx-kelvin::-moz-range-thumb { width: 18px; height: 18px; border-radius: 50%;
                                                            background: #fff; border: 1px solid rgba(0, 0, 0, 0.2); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.35); }
          .fx-presets { display: flex; flex-wrap: wrap; gap: 6px; padding-left: 82px; margin-top: -4px; }
          .fx-preset-chip { border: 1px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.16));
                            background: none; border-radius: 14px; padding: 3px 9px; font-size: 11.5px; font-weight: 500;
                            color: var(--secondary-text-color); }
          .fx-preset-chip.on { background: var(--primary-text-color); color: var(--ha-card-background, var(--card-background-color, #fff));
                               border-color: var(--primary-text-color); }
          .fx-ce-foot { display: grid; gap: 8px; padding-top: 2px; }
          .fx-ce-name { box-sizing: border-box; width: 100%; font: inherit; font-size: 14px; padding: 7px 10px;
                        border-radius: 8px; border: 1px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.24));
                        background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color); }
          .fx-ce-name:focus { outline: none; border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color); }
          .fx-ce-checks { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; }
          .fx-ce-check { display: inline-flex; gap: 6px; align-items: center; font-size: 12.5px; cursor: pointer;
                         color: var(--primary-text-color); }
          .fx-ce-check input { accent-color: var(--primary-color); width: 15px; height: 15px; }
          .fx-ce-hint { font-size: 11.5px; color: var(--error-color, #db4437); min-height: 15px; }
          .fx-ce-actions { display: flex; align-items: center; justify-content: flex-end; gap: 6px; }
          .fx-ce-submit { background: var(--primary-color); color: var(--text-primary-color, #fff); }
          .fx-ce-submit:hover { background: var(--primary-color); filter: brightness(1.08); }
          @media (max-width: 440px) {
            .library-controls .library-splits { gap: 4px; }
            .library-controls .split-pill { padding: 6px 6px; font-size: 12px; gap: 4px; }
            .library-controls .split-pill .pill-count { display: none; }
            .fx-cat-tabs { gap: 4px; }
            .fx-cat-tab { padding: 6px 6px; font-size: 12px; gap: 4px; }
            .fx-orb { display: none; }
            .fx-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .fx-lbl { width: 64px; }
            .fx-presets { padding-left: 0; }
          }
          .smart-quickstart { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 12px; }
          .qs-label { font-size: 12px; font-weight: 500; color: var(--secondary-text-color); }
          .smart-templates { display: flex; flex-wrap: wrap; gap: 6px; }
          .smart-slots { display: flex; flex-direction: column; gap: 8px; }
          .smart-slot { display: flex; flex-direction: column; gap: 6px; padding: 10px; border-radius: 12px;
                        background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.04); }
          .smart-slot-top, .smart-slot-bottom { display: flex; align-items: center; gap: 6px; }
          .smart-slot select, .smart-slot input[type="time"], .smart-slot input[type="number"], .smart-transition {
            box-sizing: border-box; font: inherit; font-size: 13px; padding: 6px 8px; border-radius: 8px;
            border: 1px solid var(--divider-color, rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.24));
            background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color); }
          .smart-slot select:focus, .smart-slot input:focus, .smart-transition:focus {
            outline: none; border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color); }
          .slot-kind { flex: 0 0 96px; }
          .slot-time { flex: 1; min-width: 96px; }
          .slot-offset-wrap { display: inline-flex; align-items: center; gap: 4px; flex: 0 0 auto; }
          .slot-offset { width: 76px; }
          .slot-offset-unit, .unit { font-size: 12px; color: var(--secondary-text-color); flex: none; }
          .slot-offset-hint { font-size: 12px; color: var(--secondary-text-color); padding-left: 2px; }
          .slot-scene { flex: 1; min-width: 0; }
          .slot-actions { display: inline-flex; align-items: center; gap: 2px; flex: none; margin-left: auto; }
          .slot-btn { padding: 5px; border-radius: 50%; color: var(--secondary-text-color); --mdc-icon-size: 18px; }
          .slot-btn:disabled { opacity: 0.35; }
          .smart-add { margin-top: 6px; }
          .smart-library-status { display: flex; align-items: center; justify-content: space-between; gap: 8px;
                                  margin-bottom: 8px; padding: 8px 10px; border-radius: 10px; font-size: 12px;
                                  color: var(--secondary-text-color);
                                  background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.05); }
          .smart-library-retry { flex: none; padding: 4px 10px; font-size: 12px; }
          .smart-transition { width: 96px; }
          .smart-transition-hint { font-weight: 400; color: var(--secondary-text-color); }
          .error { color: var(--error-color, #db4437); font-size: 13px; min-height: 18px; margin-top: 10px; }
          .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; margin-top: 8px; }
          .actions .space { flex: 1; }
          .delete { color: var(--error-color, #db4437); }
          .copy-scene { color: var(--primary-color); }
          .save { background: var(--primary-color); color: var(--text-primary-color, #fff); }
          .save:hover { background: var(--primary-color); filter: brightness(1.08); }
        </style>
        <dialog aria-labelledby="editor-title">
          <header>
            <div class="swatch"><ha-icon class="swatch-icon" icon="mdi:palette-swatch-variant" hidden></ha-icon></div>
            <div class="header-text"><h2 id="editor-title"></h2><div class="header-zone" hidden></div></div>
          </header>
          <div class="tabs" role="tablist">
            <button type="button" class="tab" role="tab" data-tab="library"><ha-icon icon="mdi:view-grid-outline"></ha-icon><span>Library</span></button>
            <button type="button" class="tab" role="tab" data-tab="new"><ha-icon icon="mdi:plus"></ha-icon><span>New scene</span></button>
          </div>
          <div class="library-splits new-kind-bar" role="group" aria-label="Scene kind" hidden>
            <button type="button" class="split-pill" data-kind="static"><ha-icon icon="mdi:lightbulb-outline"></ha-icon><span>Static</span></button>
            <button type="button" class="split-pill" data-kind="dynamic"><ha-icon icon="mdi:palette-outline"></ha-icon><span>Dynamic</span></button>
            <button type="button" class="split-pill" data-kind="smart"><ha-icon icon="mdi:clock-outline"></ha-icon><span>24hr</span></button>
          </div>
          <label class="field">
            <span class="field-label">Name</span>
            <input class="name-input" type="text" maxlength="50" autocomplete="off" placeholder="Scene name">
          </label>
          <div class="library-section">
            <div class="library-controls">
              <input class="library-search" type="search" autocomplete="off" placeholder="Search scenes…" aria-label="Search scenes">
              <div class="library-splits" role="group" aria-label="Scene type"></div>
              <div class="library-chips" role="group" aria-label="Filter dynamic scenes by category"></div>
            </div>
            <div class="library-summary-bar">
              <button type="button" class="library-selected-chip" aria-pressed="false"><ha-icon icon="mdi:check"></ha-icon><span>Selected (0)</span></button>
              <span class="library-summary-meta"><span class="library-summary"></span><button type="button" class="library-clear" hidden>Clear search</button></span>
            </div>
            <div class="library-status" hidden></div>
            <div class="effects-panel" hidden></div>
            <div class="library-grid" role="group" aria-label="Scenes"></div>
            <div class="library-empty" hidden>
              <p class="library-empty-text"></p>
              <div class="library-empty-actions">
                <button type="button" class="empty-clear" hidden>Clear filter</button>
                <button type="button" class="empty-static">New static</button>
                <button type="button" class="empty-dynamic">New dynamic</button>
                <button type="button" class="empty-smart">New 24hr</button>
              </div>
            </div>
          </div>
          <div class="static-section">
            <div class="label">Colour</div>
            <label class="static-colour-card">
              <input type="color" class="static-colour-input" aria-label="Scene colour">
              <span class="static-swatch"></span>
              <span class="static-meta"><span class="static-label"></span><span class="static-hex"></span></span>
              <span class="static-change">Change</span>
            </label>
            <div class="label">Brightness</div>
            <div class="row"><input class="static-brightness" type="range" min="1" max="100" step="1" aria-label="Scene brightness"><span class="value static-brightness-value"></span></div>
            <div class="label">Quick whites <span class="hint">optional</span></div>
            <div class="quick-whites" role="group" aria-label="Quick whites"></div>
          </div>
          <div class="palette-section">
            <div class="label">Colours <span class="hint palette-count"></span></div>
            <div class="colours"></div>
            <button type="button" class="more"><ha-icon icon="mdi:plus"></ha-icon><span>Add a colour</span></button>
            <div class="palette-all-wrap">
              <div class="label">Brightness</div>
              <div class="row"><input class="all" type="range" min="1" max="100" step="1" aria-label="Brightness of every colour"><span class="value all-value"></span></div>
            </div>
            <div class="palette-speed-wrap">
              <div class="label">Speed</div>
              <div class="row"><input class="speed" type="range" min="0" max="1" step="0.01" aria-label="Animation speed"><span class="value speed-value"></span></div>
            </div>
          </div>
          <div class="ct-section" hidden>
            <div class="ct-head">
              <div class="ct-title-wrap">
                <div class="ct-title">White-only bulbs</div>
                <div class="ct-subtitle">Shade of white for bulbs without colour</div>
              </div>
              <div class="ct-mode-bar" role="group" aria-label="White bulbs mode">
                <button type="button" class="split-pill ct-mode-pill" data-ct-mode="auto">Auto</button>
                <button type="button" class="split-pill ct-mode-pill" data-ct-mode="custom">Custom</button>
              </div>
            </div>
            <div class="ct-auto-note">
              <span class="ct-dot ct-auto-dot"></span>
              <span class="ct-auto-text"></span>
            </div>
            <div class="ct-controls" hidden>
              <div class="ct-temp-row">
                <span class="field-label">Temperature</span>
                <span class="ct-kelvin-badge"><span class="ct-dot ct-kelvin-dot"></span><span class="ct-kelvin-value"></span></span>
              </div>
              <div class="ct-slider-wrap">
                <input class="ct-kelvin" type="range" min="2000" max="6500" step="1" aria-label="White temperature (K)">
                <div class="ct-scale"><span class="ct-scale-min">Warm · 2000 K</span><span class="ct-scale-max">6500 K · Cool</span></div>
              </div>
              <div class="ct-presets" role="group" aria-label="White presets"></div>
              <div class="label ct-bri-label">Brightness</div>
              <div class="row"><input class="ct-brightness" type="range" min="1" max="100" step="1" aria-label="White brightness"><span class="value ct-brightness-value"></span></div>
            </div>
          </div>
          <div class="colour-options" hidden>
            <label class="check-row try"><input type="checkbox"><div class="check-text">Preview on lights</div></label>
            <label class="check-row apply-all palette-apply-all"><input type="checkbox"><div class="check-text">Add to all rooms</div></label>
          </div>
          <div class="smart-section">
            <div class="smart-quickstart" hidden>
              <span class="qs-label">Start from:</span>
              <div class="smart-templates" role="group" aria-label="24hr scene templates"></div>
            </div>
            <div class="label">Schedule</div>
            <div class="smart-library-status" hidden>
              <span class="smart-library-msg"></span>
              <button type="button" class="smart-library-retry">Try again</button>
            </div>
            <div class="smart-slots"></div>
            <button type="button" class="smart-add"><ha-icon icon="mdi:plus"></ha-icon><span>Add slot</span></button>
            <div class="smart-transition-wrap">
              <div class="label">Transition <span class="smart-transition-hint"></span></div>
              <div class="row">
                <input class="smart-transition" type="number" min="0" max="1800" step="1" aria-label="Transition in seconds">
                <span class="unit">s</span>
              </div>
            </div>
            <label class="check-row apply-all smart-apply-all"><input type="checkbox"><div class="check-text">Add to all rooms</div></label>
          </div>
          <div class="saved-section">
            <p class="subtitle"></p>
            <label class="check-row replace"><input type="checkbox">Update to current lights</label>
            <div class="live-preview">
              <div class="live-summary"></div>
              <div class="live-lamps"></div>
            </div>
          </div>
          <div class="error" role="alert"></div>
          <div class="actions">
            <button type="button" class="delete"></button>
            <button type="button" class="copy-scene" hidden><ha-icon icon="mdi:content-copy"></ha-icon><span>Make a copy</span></button>
            <span class="space"></span>
            <button type="button" class="cancel">Cancel</button><button type="button" class="save">Save</button>
          </div>
        </dialog>`;

      const $ = (sel) => root.querySelector(sel);
      this._dialog = $("dialog");

      const zoneEl = $(".header-zone");
      zoneEl.textContent = zone?.name || "";
      zoneEl.hidden = !zoneEl.textContent;

      $(".tabs").hidden = !isCreate;
      for (const tab of root.querySelectorAll(".tab")) {
        onActivate(tab, () => {
          if (tab.dataset.tab === "library") this._setMode("library");
          else this._setMode(this._lastNewMode || "static");
        });
      }
      for (const pill of root.querySelectorAll(".new-kind-bar .split-pill")) {
        onActivate(pill, () => this._setMode(pill.dataset.kind));
      }

      const nameInput = $(".name-input");
      nameInput.value = this._name;
      nameInput.addEventListener("input", () => {
        this._name = nameInput.value;
        this._clearError();
        this._resetDelete();
      });
      nameInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") {
          ev.preventDefault();
          this._save();
        }
      });

      const librarySearch = $(".library-search");
      librarySearch.addEventListener("input", () => {
        this._librarySearch = librarySearch.value;
        this._librarySearchSplit = null;
        this._closeCustomEffectEditor({ restore: true });
        this._armedDeleteEffectKey = null;
        this._clearError();
        this._renderLibrary();
      });
      const resetLibraryFilters = () => {
        this._librarySearch = "";
        this._librarySearchSplit = null;
        this._libraryCategory = "all";
        this._librarySelectedOnly = false;
        this._closeCustomEffectEditor({ restore: true });
        this._armedDeleteEffectKey = null;
        librarySearch.value = "";
        this._clearError();
        this._renderLibrary();
      };
      onActivate($(".library-selected-chip"), () => {
        if (this._sending) return;
        this._librarySelectedOnly = !this._librarySelectedOnly;
        this._librarySearchSplit = null;
        this._closeCustomEffectEditor({ restore: true });
        this._armedDeleteEffectKey = null;
        this._clearError();
        this._renderLibrary();
      });
      onActivate($(".library-clear"), resetLibraryFilters);
      onActivate($(".empty-clear"), () => {
        const query = this._librarySearch.trim().toLowerCase();
        if (
          query
          && this._librarySearchSplit
          && this._libraryScenes.some((s) => matchesLibrarySearch(s, query))
        ) {
          this._librarySearchSplit = null;
          this._clearError();
          this._renderLibrary();
          return;
        }
        resetLibraryFilters();
      });
      const switchFromEmpty = (targetMode) => {
        const query = this._librarySearch.trim();
        if (!this._setMode(targetMode)) return;
        if (query && !this._name.trim()) {
          this._name = truncateName(query);
          nameInput.value = this._name;
        }
      };
      onActivate($(".empty-static"), () => switchFromEmpty("static"));
      onActivate($(".empty-dynamic"), () => switchFromEmpty("dynamic"));
      onActivate($(".empty-smart"), () => switchFromEmpty("smart"));

      const staticColourInput = $(".static-colour-input");
      staticColourInput.addEventListener("input", () => {
        this._staticColour.rgb = rgbOf(staticColourInput.value);
        delete this._staticColour.xy;
        this._clearError();
        this._resetDelete();
        this._renderStatic();
      });
      const staticBrightness = $(".static-brightness");
      staticBrightness.addEventListener("input", () => {
        this._staticColour.brightness = Number(staticBrightness.value);
        this._clearError();
        this._resetDelete();
        this._renderStatic();
      });
      const quickWhitesHost = $(".quick-whites");
      for (const white of QUICK_WHITES) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "quick-white";
        btn.dataset.hex = white.hex;
        btn.setAttribute("aria-pressed", "false");
        const dot = document.createElement("i");
        dot.style.background = white.hex;
        const nameEl = document.createElement("b");
        nameEl.textContent = white.name;
        const tempEl = document.createElement("span");
        tempEl.textContent = white.temp;
        btn.append(dot, nameEl, tempEl);
        onActivate(btn, () => {
          if (this._sending) return;
          this._staticColour.rgb = [...white.rgb];
          delete this._staticColour.xy;
          this._clearError();
          this._resetDelete();
          this._renderStatic();
        });
        quickWhitesHost.appendChild(btn);
      }

      for (const pill of root.querySelectorAll(".ct-mode-pill")) {
        onActivate(pill, () => {
          if (this._sending) return;
          if (pill.dataset.ctMode === "auto") {
            this._setActiveColorTemp(null);
          } else if (!this._activeColorTemp()) {
            const ref = this._ctReferenceStop();
            this._setActiveColorTemp({
              kelvin: nearestPlanckianKelvin(ref.rgb, ref.xy),
              brightness: ref.brightness,
            });
          }
          this._clearError();
          this._resetDelete();
          this._renderColorTemp({ preview: true });
        });
      }
      const ctKelvin = $(".ct-kelvin");
      ctKelvin.addEventListener("input", () => {
        const cur = this._activeColorTemp();
        const ref = this._ctReferenceStop();
        this._setActiveColorTemp({
          kelvin: Number(ctKelvin.value),
          brightness: cur ? cur.brightness : ref.brightness,
        });
        this._clearError();
        this._resetDelete();
        this._renderColorTemp({ preview: true });
      });
      const ctBrightness = $(".ct-brightness");
      ctBrightness.addEventListener("input", () => {
        const cur = this._activeColorTemp();
        const ref = this._ctReferenceStop();
        this._setActiveColorTemp({
          kelvin: cur ? cur.kelvin : nearestPlanckianKelvin(ref.rgb, ref.xy),
          brightness: Number(ctBrightness.value),
        });
        this._clearError();
        this._resetDelete();
        this._renderColorTemp({ preview: true });
      });
      const ctPresetsHost = $(".ct-presets");
      for (const white of QUICK_WHITES) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "quick-white ct-preset";
        btn.dataset.kelvin = String(white.kelvin);
        btn.setAttribute("aria-pressed", "false");
        const dot = document.createElement("i");
        dot.style.background = white.hex;
        const nameEl = document.createElement("b");
        nameEl.textContent = white.name;
        const tempEl = document.createElement("span");
        tempEl.textContent = white.temp;
        btn.append(dot, nameEl, tempEl);
        onActivate(btn, () => {
          if (this._sending) return;
          const cur = this._activeColorTemp();
          const ref = this._ctReferenceStop();
          this._setActiveColorTemp({
            kelvin: white.kelvin,
            brightness: cur ? cur.brightness : ref.brightness,
          });
          this._clearError();
          this._resetDelete();
          this._renderColorTemp({ preview: true });
        });
        ctPresetsHost.appendChild(btn);
      }

      const all = $(".all");
      all.addEventListener("input", () => {
        this._scaling = this._scaling || this._colours.map((c) => c.brightness);
        const top = Math.max(...this._scaling, 1);
        this._colours.forEach((c, i) => {
          c.brightness = Math.min(Math.max(Math.round((this._scaling[i] * Number(all.value)) / top), 1), 100);
        });
        this._clearError();
        this._resetDelete();
        this._showValues();
      });
      all.addEventListener("change", () => { this._scaling = null; });

      const speed = $(".speed");
      speed.value = String(this._speed);
      speed.addEventListener("input", () => {
        this._speed = Math.round(Number(speed.value) * 100) / 100;
        this._clearError();
        this._resetDelete();
        this._showValues();
      });

      onActivate($(".more"), () => {
        if (this._colours.length >= 9) return;
        const last = this._colours.at(-1);
        this._colours.push({
          rgb: [...last.rgb],
          brightness: last.brightness,
          ...(last.xy ? { xy: [...last.xy] } : {}),
        });
        this._clearError();
        this._resetDelete();
        this._rows();
      });

      $(".try").hidden = !this._hasLights;
      $(".try input").addEventListener("change", (ev) => {
        this._trying = ev.target.checked;
        if (!this._trying) {
          this._stopPreview(true);
        } else {
          this._try();
        }
      });

      for (const checkbox of root.querySelectorAll(".apply-all input")) {
        checkbox.addEventListener("change", (ev) => {
          this._applyToAllZones = Boolean(ev.target.checked);
          this._syncApplyAllCheckboxes();
          this._clearError();
          this._resetDelete();
        });
      }

      onActivate($(".smart-library-retry"), () => this._loadLibrary());

      onActivate($(".smart-add"), () => {
        if (this._smartSlots.length >= 24) return;
        const nextTime = this._nextAvailableSmartTime();
        const fallbackScene = this._smartSlots.at(-1)?.scene_key || "relax";
        const added = {
          kind: "time",
          scene_key: fallbackScene,
          hour: nextTime.hour,
          minute: nextTime.minute,
        };
        this._smartSlots.push(added);
        this._placeFixedSmartSlot(this._smartSlots.length - 1);
        this._clearError();
        this._resetDelete();
        this._renderSmart({ uid: this._slotUid(added), selector: ".slot-time", fallback: ".slot-kind" });
      });

      const smartTransitionInput = $(".smart-transition");
      smartTransitionInput.value = String(this._smartTransition);
      smartTransitionInput.addEventListener("input", () => {
        const raw = smartTransitionInput.value.trim();
        this._smartTransition = raw !== "" && /^-?\d+$/.test(raw) ? Number(raw) : NaN;
        this._clearError();
        this._resetDelete();
      });
      smartTransitionInput.addEventListener("change", () => {
        const raw = smartTransitionInput.value.trim();
        if (raw === "") {
          this._smartTransition = DEFAULT_SMART_TRANSITION;
          smartTransitionInput.value = String(this._smartTransition);
        } else if (/^-?\d+$/.test(raw)) {
          this._smartTransition = Number(raw);
        }
      });

      $(".subtitle").textContent = isEditSaved
        ? "Rename it, or update it to how the lights look now."
        : "Saves how each light looks now: on/off, brightness and colour.";

      const replaceRow = $(".replace");
      replaceRow.hidden = !isEditSaved;
      $(".replace input").addEventListener("change", (ev) => {
        this._replace = ev.target.checked;
        this._clearError();
        this._resetDelete();
        this._updateSavedPreview();
      });

      const remove = $(".delete");
      onActivate(remove, () => {
        if (remove.textContent === "Delete") {
          remove.textContent = this._smartKey ? "Delete from all rooms?" : "Tap again to delete";
        } else if (this._smartKey) {
          this._send({ type: `${DOMAIN}/delete_smart_scene`, zone_id: this._zoneId, scene_key: this._smartKey });
        } else if (this._paletteId) {
          this._send({ type: `${DOMAIN}/delete_palette`, zone_id: this._zoneId, palette_id: this._paletteId });
        } else if (this._sceneKey) {
          this._send({ type: `${DOMAIN}/delete_captured_scene`, zone_id: this._zoneId, scene_key: this._sceneKey });
        }
      });

      onActivate($(".copy-scene"), () => this._copyCurrentScene());

      onActivate($(".cancel"), () => { if (this._mayDiscard()) this._dialog.close(); });
      this._dialog.addEventListener("cancel", (ev) => { if (this._sending || !this._mayDiscard()) ev.preventDefault(); });
      onActivate($(".save"), () => this._save());
      this._dialog.addEventListener("close", () => {
        openEditors.delete(this);
        this._libraryToken = null;
        clearTimeout(this._trial);
        clearTimeout(this._effectTrial);
        if (this._previewed || this._effectPreviewed) {
          this._previewed = false;
          this._effectPreviewed = false;
          this._hass.callWS({ type: `${DOMAIN}/end_preview`, zone_id: this._zoneId, restore: !this._saved })
            .catch((err) => toast(`Couldn't put the lights back: ${errText(err)}`));
        }
        this.remove();
      });

      this._syncActionButtons();
      this._syncApplyAllCheckboxes();
      this._renderStatic();
      this._rows();
      this._renderSmart();
      this._initialDrafts = {
        static: this._draftSnap("static"),
        dynamic: this._draftSnap("dynamic"),
        smart: this._draftSnap("smart"),
      };
      this._setMode(this._mode, { force: true });
      this._opened = this._snapshot();
      if (isCreate || this._mode === "smart") this._loadLibrary();
      this._dialog.showModal();
    }

    updateHass(hass) {
      if (!hass || this._hass === hass) return;
      this._hass = hass;
      if (this._mode === "saved" && !this._sending && this.shadowRoot) this._updateSavedPreview();
    }

    disconnectedCallback() {
      openEditors.delete(this);
      this._libraryToken = null;
      clearTimeout(this._trial);
      clearTimeout(this._effectTrial);
      this._trial = null;
      this._effectTrial = null;
      if (this._previewed || this._effectPreviewed) {
        this._previewed = false;
        this._effectPreviewed = false;
        this._hass?.callWS({ type: `${DOMAIN}/end_preview`, zone_id: this._zoneId, restore: !this._saved })
          ?.catch(() => {});
      }
    }

    _syncActionButtons() {
      const root = this.shadowRoot;
      if (!root) return;
      const remove = root.querySelector(".delete");
      const canDelete = this._isEditCustomPalette || this._isEditSaved || this._isEditCustomSmart;
      remove.hidden = !canDelete;
      remove.textContent = "Delete";

      const copyBtn = root.querySelector(".copy-scene");
      const canCopy = this._isEditCustomSmart || this._isEditCustomPalette || this._isEditSaved;
      copyBtn.hidden = !canCopy;
      const copyLabel = copyBtn.querySelector("span");
      if (copyLabel) copyLabel.textContent = "Make a copy";
    }

    _syncApplyAllCheckboxes() {
      const root = this.shadowRoot;
      if (!root) return;
      const show = (lastSetup?.zones?.length || 0) > 1;
      for (const row of root.querySelectorAll(".apply-all")) {
        row.hidden = !show;
        const input = row.querySelector("input");
        if (input) input.checked = Boolean(this._applyToAllZones);
      }
    }

    _copyCurrentScene() {
      if (this._sending) return;
      const root = this.shadowRoot;
      if (!root) return;
      let baseName = null;
      let targetMode = null;
      if (this._isEditCustomSmart) {
        baseName = this._name.trim() || this._sourceScene?.name || this._smartKey || "scene";
        this._smartKey = null;
        this._isEditCustomSmart = false;
      } else if (this._isEditCustomPalette) {
        baseName = this._name.trim() || this._sourceScene?.name || this._paletteId || "scene";
        this._paletteId = null;
        this._sceneEntityId = null;
        this._isEditCustomPalette = false;
      } else if (this._isEditSaved) {
        baseName = this._name.trim() || this._sourceScene?.name || this._sceneKey || "scene";
        const stops = paletteStopsFromScene(this._sourceScene);
        this._staticColour = cloneColourStop(stops[0]);
        if (stops.length <= 1) {
          this._colours = [cloneColourStop(stops[0]), { rgb: shiftHue(stops[0].rgb, 45), brightness: stops[0].brightness }];
          this._seededDynamicFromStatic = true;
          targetMode = "static";
        } else {
          this._colours = stops.map(cloneColourStop);
          this._seededDynamicFromStatic = false;
          targetMode = "dynamic";
        }
        this._speed = DEFAULT_SPEED;
        this._staticColorTemp = null;
        this._dynamicColorTemp = null;
        this._sceneKey = null;
        this._sceneEntityId = null;
        this._replace = false;
        this._isEditSaved = false;
        const replaceInput = root.querySelector(".replace input");
        if (replaceInput) replaceInput.checked = false;
      } else {
        return;
      }
      this._name = truncateName(`Copy of ${baseName}`);
      this._isCopyBuiltIn = true;
      if (targetMode) {
        this._paletteId = null;
        this._applyToAllZones = false;
      }
      root.querySelector(".name-input").value = this._name;
      this._syncActionButtons();
      this._syncApplyAllCheckboxes();
      if (targetMode) {
        root.querySelector(".speed").value = String(this._speed);
        this._renderStatic();
        this._rows();
        this._setMode(targetMode, { force: true });
      } else {
        this._setMode(this._mode, { force: true });
      }
    }

    _updateTitle() {
      const title = this.shadowRoot?.querySelector("#editor-title");
      if (!title) return;
      if (this._isEditCustomSmart) title.textContent = "Edit 24hr scene";
      else if (this._isEditCustomPalette) title.textContent = "Edit custom scene";
      else if (this._isEditSaved) title.textContent = "Edit saved scene";
      else if (this._isCopyBuiltIn && this._mode === "smart") title.textContent = "Copy 24hr scene";
      else if (this._isCopyBuiltIn) title.textContent = "Copy scene";
      else if (this._isCreate) title.textContent = "Manage scenes";
      else if (this._mode === "saved") title.textContent = "Save as scene";
      else title.textContent = "Manage scenes";
    }

    async _loadLibrary() {
      if (!this._isCreate && this._mode !== "smart" && !this._isEditCustomSmart) return;
      if (!this._hass?.callWS) {
        this._libraryStatus = "error";
        this._libraryError = "Home Assistant connection unavailable.";
        if (this._isCreate) this._renderLibrary();
        if (this._mode === "smart" || this._isCreate || this._isEditCustomSmart) this._renderSmartLibraryStatus();
        return;
      }
      const token = (this._libraryToken = {});
      this._libraryStatus = "loading";
      this._libraryError = "";
      if (this._isCreate) this._renderLibrary();
      this._renderSmartLibraryStatus();
      try {
        const res = await this._hass.callWS({ type: `${DOMAIN}/library`, zone_id: this._zoneId });
        if (token !== this._libraryToken) return;
        const wasClean = this._snapshot() === this._opened;
        this._libraryScenes = Array.isArray(res?.scenes) ? res.scenes : [];
        const rawCats = Array.isArray(res?.palette_categories)
          ? res.palette_categories.filter((c) => typeof c === "string" && c.trim()).map((c) => c.trim())
          : [];
        this._paletteCategories = rawCats.length ? rawCats : DEFAULT_PALETTE_CATEGORIES;
        const rawFxCats = Array.isArray(res?.effect_categories)
          ? res.effect_categories.filter((c) => c && typeof c.key === "string" && Array.isArray(c.effects) && c.effects.length)
          : [];
        this._effectCategories = rawFxCats.length ? rawFxCats : DEFAULT_EFFECT_CATEGORIES;
        if (!this._effectCategories.some((c) => c.key === this._effectCategory)) {
          this._effectCategory = this._effectCategories[0].key;
        }
        if (this._isCreate) {
          const validKeys = new Set(this._libraryScenes.map((s) => s.key));
          for (const key of [...this._initialLibraryKeys]) {
            if (!validKeys.has(key)) this._initialLibraryKeys.delete(key);
          }
          for (const key of [...this._selectedKeys]) {
            if (!validKeys.has(key)) this._selectedKeys.delete(key);
          }
          for (const key of [...this._pendingEffectSpeeds.keys()]) {
            if (!validKeys.has(key)) this._pendingEffectSpeeds.delete(key);
          }
          for (const key of [...this._pendingCustomSpeeds.keys()]) {
            if (!validKeys.has(key)) this._pendingCustomSpeeds.delete(key);
          }
          if (this._focusedEffectKey && !validKeys.has(this._focusedEffectKey)) {
            this._focusedEffectKey = null;
          }
        }
        if (this._pendingEffectDeepLink) {
          const link = this._pendingEffectDeepLink;
          this._pendingEffectDeepLink = null;
          const cat = this._effectCategories.find((c) => c.effects.includes(link.base));
          if (cat) this._effectCategory = cat.key;
          this._focusedEffectKey = link.key;
          if (link.editCustom) {
            const target = this._libraryScenes.find((s) => s.key === link.key && s.kind === "effect" && s.source === "custom");
            if (target) this._openCustomEffectEditor(target.base || link.base, target);
          }
        }
        if (wasClean) this._opened = this._snapshot();
        this._libraryStatus = "ready";
        this._libraryError = "";
        if (this._isCreate) this._renderLibrary();
        if (this._mode === "smart" || this._isCreate || this._isEditCustomSmart) this._refreshSmartSceneOptions();
      } catch (err) {
        if (token !== this._libraryToken) return;
        this._libraryStatus = "error";
        this._libraryError = editorErrorText(err);
        if (this._isCreate) this._renderLibrary();
        if (this._mode === "smart" || this._isCreate || this._isEditCustomSmart) this._renderSmartLibraryStatus();
      }
    }

    _updateLibrarySwatch() {
      const byKey = new Map(this._libraryScenes.map((s) => [s.key, s]));
      const addedKeys = [...this._selectedKeys].filter((k) => !this._initialLibraryKeys.has(k));
      const pickKeys = addedKeys.length ? addedKeys : [...this._selectedKeys];
      const rgbs = [];
      for (const key of pickKeys) {
        const scene = byKey.get(key);
        const first = scene?.rgb_colors?.find((c) => Array.isArray(c) && c.length >= 3);
        if (first) rgbs.push(first);
        if (rgbs.length >= 4) break;
      }
      if (!rgbs.length) {
        for (const scene of this._libraryScenes) {
          const first = scene?.rgb_colors?.find((c) => Array.isArray(c) && c.length >= 3);
          if (first) rgbs.push(first);
          if (rgbs.length >= 4) break;
        }
      }
      const palette = rgbs.length ? rgbs : [[255, 182, 64], [134, 62, 255], [46, 188, 255]];
      for (const [name, value] of Object.entries(sceneLook(palette))) this._dialog.style.setProperty(name, value);
    }

    _updateLibrarySummary() {
      const root = this.shadowRoot;
      if (!root) return;
      const summary = root.querySelector(".library-summary");
      const clearBtn = root.querySelector(".library-clear");
      const added = [...this._selectedKeys].filter((k) => !this._initialLibraryKeys.has(k)).length;
      const removed = [...this._initialLibraryKeys].filter((k) => !this._selectedKeys.has(k)).length;
      const speedChanges = this._pendingEffectSpeeds.size + this._pendingCustomSpeeds.size;
      const deltas = [];
      if (added) deltas.push(`+${added} added`);
      if (removed) deltas.push(`-${removed} removed`);
      if (speedChanges) deltas.push("speed updated");
      summary.textContent = deltas.length ? deltas.join(", ") : "tap to add or remove";
      const selectedChip = root.querySelector(".library-selected-chip");
      if (selectedChip) {
        const q = this._librarySearch.trim().toLowerCase();
        const selectedMatches = (this._libraryStatus === "ready" || q)
          ? this._libraryScenes.filter(
            (scene) => this._selectedKeys.has(scene.key) && (!q || matchesLibrarySearch(scene, q)),
          ).length
          : this._selectedKeys.size;
        selectedChip.classList.toggle("active", Boolean(this._librarySelectedOnly));
        selectedChip.setAttribute("aria-pressed", String(Boolean(this._librarySelectedOnly)));
        const chipLabel = selectedChip.querySelector("span");
        if (chipLabel) chipLabel.textContent = `Selected (${selectedMatches})`;
      }
      const hasQuery = Boolean(this._librarySearch.trim());
      const hasCategory = !this._librarySelectedOnly && this._librarySplit === "dynamic" && this._libraryCategory !== "all";
      clearBtn.hidden = !hasQuery && !hasCategory;
      clearBtn.textContent = hasQuery ? "Clear search" : "Show all";
    }

    _makeGroupHeader(title, count) {
      const header = document.createElement("div");
      header.className = "library-group-header";
      header.setAttribute("role", "heading");
      header.setAttribute("aria-level", "3");
      const label = document.createElement("span");
      label.textContent = title;
      const badge = document.createElement("span");
      badge.className = "library-group-count";
      badge.textContent = String(count);
      header.append(label, badge);
      return header;
    }

    _makeLibraryCard(scene) {
      const selected = this._selectedKeys.has(scene.key);
      const card = document.createElement("button");
      card.type = "button";
      card.className = selected ? "library-card selected" : "library-card";
      card.dataset.key = scene.key;
      card.setAttribute("aria-pressed", String(selected));
      const isEffect = scene.kind === "effect";
      const effectLook = isEffect ? effectStops(scene) : null;
      const look = sceneLook(effectLook ? effectLook.stops : scene.rgb_colors, { raw: isEffect });
      const swatch = document.createElement("span");
      swatch.className = effectLook?.white ? "lib-swatch white-swatch" : "lib-swatch";
      swatch.style.setProperty("--swatch", look["--swatch"]);
      swatch.style.setProperty("--ink", look["--ink"]);
      const icon = document.createElement("ha-icon");
      icon.setAttribute("icon", scene.icon || "mdi:palette");
      swatch.appendChild(icon);
      const meta = document.createElement("span");
      meta.className = "lib-meta";
      const nameEl = document.createElement("span");
      nameEl.className = "lib-name";
      nameEl.textContent = scene.name || scene.key;
      const subEl = document.createElement("span");
      subEl.className = "lib-sub";
      subEl.textContent = librarySceneSubtitle(scene);
      meta.append(nameEl, subEl);
      const check = document.createElement("ha-icon");
      check.className = "lib-check";
      check.setAttribute("icon", selected ? "mdi:check-circle" : "mdi:checkbox-blank-circle-outline");
      card.append(swatch, meta, check);
      card.addEventListener("click", () => {
        if (this._sending) return;
        const nowSelected = !this._selectedKeys.has(scene.key);
        if (nowSelected) this._selectedKeys.add(scene.key);
        else this._selectedKeys.delete(scene.key);
        card.classList.toggle("selected", nowSelected);
        card.setAttribute("aria-pressed", String(nowSelected));
        check.setAttribute("icon", nowSelected ? "mdi:check-circle" : "mdi:checkbox-blank-circle-outline");
        this._clearError();
        this._updateLibrarySummary();
        if (this._mode === "library") this._updateLibrarySwatch();
      });
      return card;
    }

    _renderLibrary() {
      const root = this.shadowRoot;
      if (!root) return;
      const query = this._librarySearch.trim().toLowerCase();
      const pool = query
        ? this._libraryScenes.filter((scene) => matchesLibrarySearch(scene, query))
        : this._libraryScenes;
      const splitBuckets = {
        dynamic: [],
        effect: [],
        static: [],
        smart: [],
      };
      for (const scene of pool) splitBuckets[librarySceneSplit(scene)].push(scene);

      const allDynamic = this._libraryScenes.filter((scene) => librarySceneSplit(scene) === "dynamic");
      const customScenes = [];
      const builtinByCategory = new Map();
      const uncategorizedBuiltins = [];
      for (const scene of allDynamic) {
        if (isCustomLibraryScene(scene)) {
          customScenes.push(scene);
        } else {
          const cat = typeof scene.category === "string" ? scene.category.trim() : "";
          if (cat) {
            if (!builtinByCategory.has(cat)) builtinByCategory.set(cat, []);
            builtinByCategory.get(cat).push(scene);
          } else {
            uncategorizedBuiltins.push(scene);
          }
        }
      }
      const orderedCategories = [];
      const seenCats = new Set();
      for (const cat of this._paletteCategories) {
        if (builtinByCategory.has(cat) && !seenCats.has(cat)) {
          seenCats.add(cat);
          orderedCategories.push(cat);
        }
      }
      for (const cat of builtinByCategory.keys()) {
        if (!seenCats.has(cat)) {
          seenCats.add(cat);
          orderedCategories.push(cat);
        }
      }

      const categoryChips = [
        ["all", "All", allDynamic.length],
        ...(customScenes.length ? [["custom", "Custom", customScenes.length]] : []),
        ...orderedCategories.map((cat) => [`cat:${cat}`, cat, builtinByCategory.get(cat).length]),
        ...(uncategorizedBuiltins.length ? [["uncategorized", "Other", uncategorizedBuiltins.length]] : []),
      ];
      if (!categoryChips.some(([id]) => id === this._libraryCategory)) {
        this._libraryCategory = "all";
      }

      const splitsHost = root.querySelector(".library-controls .library-splits");
      const splitKey = LIBRARY_SPLITS.map(([id]) => id).join(",");
      if (splitsHost.dataset.keys !== splitKey) {
        splitsHost.replaceChildren();
        splitsHost.dataset.keys = splitKey;
        for (const [id, label] of LIBRARY_SPLITS) {
          const pill = document.createElement("button");
          pill.type = "button";
          pill.className = "split-pill";
          pill.dataset.split = id;
          const textEl = document.createElement("span");
          textEl.className = "pill-label";
          textEl.textContent = label;
          const countEl = document.createElement("span");
          countEl.className = "pill-count";
          countEl.textContent = "0";
          pill.append(textEl, countEl);
          pill.addEventListener("click", () => {
            if (id !== "effect" || this._librarySearch.trim() || this._librarySelectedOnly) {
              this._closeCustomEffectEditor({ restore: true });
              this._armedDeleteEffectKey = null;
            }
            this._librarySelectedOnly = false;
            if (this._librarySearch.trim()) {
              this._librarySearchSplit = this._librarySearchSplit === id ? null : id;
            } else {
              this._librarySplit = id;
            }
            this._clearError();
            this._renderLibrary();
          });
          splitsHost.appendChild(pill);
        }
      }
      for (const pill of splitsHost.querySelectorAll(".split-pill")) {
        const id = pill.dataset.split;
        const active = !this._librarySelectedOnly && (query ? this._librarySearchSplit === id : this._librarySplit === id);
        pill.classList.toggle("active", active);
        pill.setAttribute("aria-pressed", String(active));
        pill.querySelector(".pill-count").textContent = String(splitBuckets[id].length);
      }

      const chipsHost = root.querySelector(".library-chips");
      const showCategories = this._libraryStatus === "ready" && !query && !this._librarySelectedOnly && this._librarySplit === "dynamic";
      chipsHost.hidden = !showCategories;
      if (showCategories) {
        const chipKey = JSON.stringify(categoryChips.map(([id]) => id));
        const chipCounts = new Map(categoryChips.map(([id, , count]) => [id, count]));
        if (chipsHost.dataset.keys !== chipKey) {
          chipsHost.replaceChildren();
          chipsHost.dataset.keys = chipKey;
          for (const [id, label, count] of categoryChips) {
            const chip = document.createElement("button");
            chip.type = "button";
            chip.className = "chip";
            chip.dataset.category = id;
            const textEl = document.createElement("span");
            textEl.className = "chip-label";
            textEl.textContent = label;
            const countEl = document.createElement("span");
            countEl.className = "chip-count";
            countEl.textContent = String(count);
            chip.append(textEl, countEl);
            chip.addEventListener("click", () => {
              this._libraryCategory = id;
              this._clearError();
              this._renderLibrary();
            });
            chipsHost.appendChild(chip);
          }
        }
        for (const chip of chipsHost.querySelectorAll(".chip")) {
          const id = chip.dataset.category;
          const active = id === this._libraryCategory;
          chip.classList.toggle("active", active);
          chip.setAttribute("aria-pressed", String(active));
          chip.querySelector(".chip-count").textContent = String(chipCounts.get(id) ?? 0);
        }
      }

      this._updateLibrarySummary();
      if (this._mode === "library") this._updateLibrarySwatch();

      const statusEl = root.querySelector(".library-status");
      const effectsPanel = root.querySelector(".effects-panel");
      const grid = root.querySelector(".library-grid");
      const emptyEl = root.querySelector(".library-empty");

      if (this._libraryStatus === "loading") {
        statusEl.replaceChildren();
        statusEl.textContent = "Loading scenes…";
        statusEl.hidden = false;
        effectsPanel.hidden = true;
        grid.hidden = true;
        emptyEl.hidden = true;
        return;
      }

      if (this._libraryStatus === "error") {
        statusEl.replaceChildren();
        const msg = document.createElement("span");
        msg.textContent = this._libraryError || "Couldn't load scenes.";
        const retry = document.createElement("button");
        retry.type = "button";
        retry.textContent = "Try again";
        retry.addEventListener("click", () => this._loadLibrary());
        statusEl.append(msg, retry);
        statusEl.hidden = false;
        effectsPanel.hidden = true;
        grid.hidden = true;
        emptyEl.hidden = true;
        return;
      }

      statusEl.hidden = true;
      if (!query && !this._librarySelectedOnly && this._librarySplit === "effect") {
        grid.hidden = true;
        emptyEl.hidden = true;
        effectsPanel.hidden = false;
        this._renderEffectsPanel();
        return;
      }
      effectsPanel.hidden = true;

      let sections = [];
      if (this._librarySelectedOnly) {
        const candidates = pool.filter(
          (scene) => this._selectedKeys.has(scene.key) || this._initialLibraryKeys.has(scene.key),
        );
        const bySplit = { smart: [], static: [], effect: [], dynamic: [] };
        for (const scene of candidates) bySplit[librarySceneSplit(scene)].push(scene);
        sections = [
          ["smart", "24hr"],
          ["static", "Static"],
          ["effect", "Effects"],
          ["dynamic", "Dynamic"],
        ]
          .map(([id, label]) => ({ title: label, scenes: bySplit[id], showHeader: true }))
          .filter((group) => group.scenes.length > 0);
      } else if (query) {
        if (this._librarySearchSplit) {
          const narrowed = splitBuckets[this._librarySearchSplit];
          if (narrowed.length) {
            sections = [{ title: librarySplitLabel(this._librarySearchSplit), scenes: narrowed, showHeader: true }];
          }
        } else {
          sections = LIBRARY_SPLITS
            .map(([id, label]) => ({ title: label, scenes: splitBuckets[id], showHeader: true }))
            .filter((group) => group.scenes.length > 0);
        }
      } else if (this._librarySplit === "dynamic") {
        if (this._libraryCategory === "all") {
          if (customScenes.length) sections.push({ title: "Custom", scenes: customScenes, showHeader: true });
          for (const cat of orderedCategories) {
            const list = builtinByCategory.get(cat);
            if (list?.length) sections.push({ title: cat, scenes: list, showHeader: true });
          }
          if (uncategorizedBuiltins.length) {
            sections.push({ title: "Other", scenes: uncategorizedBuiltins, showHeader: true });
          }
        } else {
          let list = [];
          if (this._libraryCategory === "custom") list = customScenes;
          else if (this._libraryCategory === "uncategorized") list = uncategorizedBuiltins;
          else if (this._libraryCategory.startsWith("cat:")) {
            list = builtinByCategory.get(this._libraryCategory.slice(4)) || [];
          }
          if (list.length) sections = [{ title: "", scenes: list, showHeader: false }];
        }
      } else if (this._librarySplit === "smart") {
        const list = splitBuckets.smart;
        const customSmart = list.filter((s) => s.source === "custom");
        const builtinSmart = list.filter((s) => s.source !== "custom");
        if (customSmart.length && builtinSmart.length) {
          sections = [
            { title: "Custom", scenes: customSmart, showHeader: true },
            { title: "Built-in", scenes: builtinSmart, showHeader: true },
          ];
        } else if (list.length) {
          sections = [{ title: "", scenes: list, showHeader: false }];
        }
      } else if (this._librarySplit === "static") {
        const list = splitBuckets.static;
        const customStatic = list.filter((s) => isCustomLibraryScene(s));
        const builtinStatic = list.filter((s) => !isCustomLibraryScene(s));
        if (customStatic.length && builtinStatic.length) {
          sections = [
            { title: "Custom", scenes: customStatic, showHeader: true },
            { title: "Built-in", scenes: builtinStatic, showHeader: true },
          ];
        } else if (list.length) {
          sections = [{ title: "", scenes: list, showHeader: false }];
        }
      } else {
        const list = splitBuckets[this._librarySplit];
        if (list.length) sections = [{ title: "", scenes: list, showHeader: false }];
      }

      if (!sections.length) {
        grid.hidden = true;
        emptyEl.hidden = false;
        const emptyText = root.querySelector(".library-empty-text");
        if (this._librarySelectedOnly) {
          emptyText.textContent = query
            ? `No scenes match "${this._librarySearch.trim()}".`
            : "No scenes selected for this room yet.";
        } else if (query) {
          emptyText.textContent = this._librarySearchSplit
            ? `No ${librarySplitLabel(this._librarySearchSplit)} scenes match "${this._librarySearch.trim()}".`
            : `No scenes match "${this._librarySearch.trim()}".`;
        } else if (this._librarySplit === "dynamic" && this._libraryCategory !== "all") {
          emptyText.textContent = "No scenes in this category.";
        } else {
          emptyText.textContent = `No ${librarySplitLabel(this._librarySplit)} scenes available.`;
        }
        const emptyClear = root.querySelector(".empty-clear");
        const canClear = Boolean(query) || this._librarySelectedOnly || (this._librarySplit === "dynamic" && this._libraryCategory !== "all");
        emptyClear.hidden = !canClear;
        emptyClear.textContent = query
          ? (this._librarySearchSplit && pool.length ? "Show all matches" : "Clear search")
          : "Show all";
        return;
      }

      emptyEl.hidden = true;
      grid.hidden = false;
      const viewKey = JSON.stringify([query, this._librarySelectedOnly, this._librarySplit, this._librarySearchSplit, this._libraryCategory]);
      if (viewKey !== this._lastLibraryViewKey) {
        this._lastLibraryViewKey = viewKey;
        grid.scrollTop = 0;
      }
      grid.replaceChildren();
      for (const section of sections) {
        if (section.showHeader) grid.appendChild(this._makeGroupHeader(section.title, section.scenes.length));
        for (const scene of section.scenes) grid.appendChild(this._makeLibraryCard(scene));
      }
    }

    _clearError() {
      const el = this.shadowRoot?.querySelector(".error");
      if (el) el.textContent = "";
    }

    _resetDelete() {
      const btn = this.shadowRoot?.querySelector(".delete");
      if (btn && !btn.hidden) btn.textContent = "Delete";
    }

    _stopPreview(restore) {
      clearTimeout(this._trial);
      this._trying = false;
      this._tried = null;
      const checkbox = this.shadowRoot?.querySelector(".try input");
      if (checkbox) checkbox.checked = false;
      if (this._previewed) {
        this._previewed = false;
        const p = this._hass.callWS({ type: `${DOMAIN}/end_preview`, zone_id: this._zoneId, restore })
          .catch((err) => toast(`Couldn't put the lights back: ${errText(err)}`))
          .finally(() => { if (this._endingPreview === p) this._endingPreview = null; });
        this._endingPreview = p;
      }
    }

    _effectSceneBase(scene) {
      return scene?.base || scene?.key || "";
    }

    _effectSceneByKey(key) {
      return this._libraryScenes.find((s) => s.kind === "effect" && s.key === key) || null;
    }

    _baseEffectScene(base) {
      return this._libraryScenes.find(
        (s) => s.kind === "effect" && s.source !== "custom" && this._effectSceneBase(s) === base && (s.preset || 1) === 1,
      ) || this._libraryScenes.find(
        (s) => s.kind === "effect" && s.source !== "custom" && this._effectSceneBase(s) === base,
      ) || null;
    }

    _effectSavedSpeed(scene) {
      const range = effectSpeedRange(scene);
      return typeof scene?.speed === "number" && Number.isFinite(scene.speed)
        ? Math.min(1, Math.max(0, scene.speed))
        : range.def;
    }

    _effectCurrentSpeed(scene) {
      const pending = scene.source === "custom" ? this._pendingCustomSpeeds : this._pendingEffectSpeeds;
      return pending.has(scene.key) ? pending.get(scene.key) : this._effectSavedSpeed(scene);
    }

    _queueEffectSpeed(scene, nextSpeed) {
      const pending = scene.source === "custom" ? this._pendingCustomSpeeds : this._pendingEffectSpeeds;
      if (sameSpeed(nextSpeed, this._effectSavedSpeed(scene))) pending.delete(scene.key);
      else pending.set(scene.key, nextSpeed);
      this._updateLibrarySummary();
    }

    _suggestCustomEffectName(baseName) {
      const taken = new Set(this._libraryScenes.map((s) => String(s.name || "").trim().toLowerCase()));
      const stem = `Custom ${baseName || "effect"}`;
      if (!taken.has(stem.toLowerCase())) return truncateName(stem);
      for (let i = 2; i < 100; i++) {
        const candidate = truncateName(`${stem} ${i}`);
        if (!taken.has(candidate.toLowerCase())) return candidate;
      }
      return truncateName(stem);
    }

    _customEffectNameError(editor) {
      const trimmed = String(editor.name || "").trim();
      if (!trimmed) return "Give it a name.";
      if (Array.from(trimmed).length > 50) return "Keep the name to 50 characters.";
      const clash = this._libraryScenes.some(
        (s) => s.key !== editor.editKey && String(s.name || "").trim().toLowerCase() === trimmed.toLowerCase(),
      );
      return clash ? "A scene with that name already exists." : "";
    }

    _effectColorPayload(editor) {
      if (editor.colorMode === "white") {
        return { kelvin: Math.min(CT_MAX_KELVIN, Math.max(CT_MIN_KELVIN, Math.round(editor.kelvin))) };
      }
      if (Array.isArray(editor.xy) && editor.xy.length === 2) {
        return { xy: [editor.xy[0], editor.xy[1]] };
      }
      return { rgb: editor.rgb.map((c) => Math.max(0, Math.min(255, Math.round(c)))) };
    }

    _openCustomEffectEditor(base, existing = null) {
      const baseScene = this._baseEffectScene(base) || existing;
      const range = effectSpeedRange(baseScene);
      const source = existing || baseScene;
      const ct = colorTempFromScene(source);
      const rawRgb = Array.isArray(source?.rgb_colors?.[0]) && source.rgb_colors[0].length >= 3
        ? source.rgb_colors[0].map((c) => Math.max(0, Math.min(255, Math.round(Number(c) || 0))))
        : [255, 170, 90];
      const rawXy = Array.isArray(source?.xy_colors?.[0]) && source.xy_colors[0].length === 2
        ? [source.xy_colors[0][0], source.xy_colors[0][1]]
        : null;
      const rawBri = Number(source?.brightness?.[0]);
      const baseName = baseScene?.name || base;
      if (this._customEffectEditor?.editKey !== (existing?.key || null) && (this._effectPreviewing || this._effectPreviewed)) {
        this._stopEffectPreview(true);
      }
      this._armedDeleteEffectKey = null;
      this._customEffectEditor = {
        base,
        baseName,
        editKey: existing ? existing.key : null,
        name: existing ? truncateName(existing.name || existing.key) : this._suggestCustomEffectName(baseName),
        colorMode: ct ? "white" : "color",
        kelvin: ct ? Math.min(CT_MAX_KELVIN, Math.max(CT_MIN_KELVIN, Math.round(ct.kelvin))) : 2700,
        rgb: rawRgb,
        xy: ct ? null : rawXy,
        brightness: Number.isFinite(rawBri) && rawBri >= 1 ? Math.min(100, Math.round(rawBri)) : 100,
        speed: existing ? this._effectCurrentSpeed(existing) : range.def,
        range,
        applyToAll: false,
      };
      if (existing) this._focusedEffectKey = existing.key;
    }

    _stopEffectPreview(restore) {
      clearTimeout(this._effectTrial);
      this._effectTrial = null;
      this._effectPreviewing = false;
      this._effectTried = null;
      if (this._effectPreviewed) {
        this._effectPreviewed = false;
        return this._hass?.callWS({ type: `${DOMAIN}/end_preview`, zone_id: this._zoneId, restore })
          ?.catch((err) => toast(`Couldn't put the lights back: ${errText(err)}`))
          ?? Promise.resolve();
      }
      return Promise.resolve();
    }

    _closeCustomEffectEditor({ restore = true } = {}) {
      const done = (restore && (this._effectPreviewing || this._effectPreviewed))
        ? this._stopEffectPreview(true)
        : Promise.resolve();
      this._customEffectEditor = null;
      return done;
    }

    _scheduleEffectPreview() {
      const editor = this._customEffectEditor;
      if (!editor || !this._effectPreviewing || !this._hasLights || !this._hass?.callWS) return;
      const colorPayload = this._effectColorPayload(editor);
      const payload = {
        type: `${DOMAIN}/preview_effect`,
        zone_id: this._zoneId,
        base: editor.base,
        brightness: editor.brightness,
        speed: editor.speed,
        ...colorPayload,
      };
      const key = JSON.stringify(payload);
      if (key === this._effectTried) return;
      clearTimeout(this._effectTrial);
      this._effectTrial = setTimeout(() => {
        this._effectTried = key;
        this._effectPreviewed = true;
        this._hass.callWS(payload)
          .catch((err) => toast(`Couldn't preview effect: ${errText(err)}`));
      }, 300);
    }

    async _saveCustomEffect() {
      const editor = this._customEffectEditor;
      if (!editor || this._sending) return;
      const errTextMsg = this._customEffectNameError(editor);
      if (errTextMsg) {
        this.shadowRoot.querySelector(".error").textContent = errTextMsg;
        return;
      }
      const name = String(editor.name).trim();
      const isNew = !editor.editKey;
      const wasPreviewing = this._effectPreviewing;
      this._sending = true;
      this._clearError();
      clearTimeout(this._effectTrial);
      this._effectTrial = null;
      const submitBtn = this.shadowRoot?.querySelector(".fx-ce-submit");
      if (submitBtn) submitBtn.disabled = true;
      try {
        const res = await this._hass.callWS({
          type: `${DOMAIN}/save_custom_effect`,
          zone_id: this._zoneId,
          ...(editor.editKey ? { effect_key: editor.editKey } : {}),
          base: editor.base,
          name,
          brightness: editor.brightness,
          speed: editor.speed,
          ...this._effectColorPayload(editor),
          apply_to_all_zones: Boolean(editor.applyToAll),
        });
        const savedKey = res?.effect_key || editor.editKey;
        if (isNew && savedKey) {
          this._initialLibraryKeys.add(savedKey);
          this._selectedKeys.add(savedKey);
        } else if (editor.applyToAll && savedKey) {
          this._initialLibraryKeys.add(savedKey);
          this._selectedKeys.add(savedKey);
        }
        const shouldActivate = Boolean(wasPreviewing && savedKey && this._initialLibraryKeys.has(savedKey));
        if (this._effectPreviewed) {
          this._effectPreviewed = false;
          await this._hass.callWS({ type: `${DOMAIN}/end_preview`, zone_id: this._zoneId, restore: !shouldActivate }).catch(() => {});
        }
        this._effectPreviewing = false;
        this._effectTried = null;
        if (savedKey) {
          this._pendingCustomSpeeds.delete(savedKey);
          this._focusedEffectKey = savedKey;
        }
        if (shouldActivate) {
          await this._activateSavedPalette(savedKey, name);
        }
        this._customEffectEditor = null;
        this._sending = false;
        await this._loadLibrary();
      } catch (err) {
        this.shadowRoot.querySelector(".error").textContent = editorErrorText(err);
      } finally {
        this._sending = false;
        if (submitBtn && submitBtn.isConnected) submitBtn.disabled = Boolean(this._customEffectNameError(editor));
      }
    }

    async _deleteCustomEffect(scene) {
      if (!scene || this._sending) return;
      this._sending = true;
      this._clearError();
      try {
        await this._hass.callWS({
          type: `${DOMAIN}/delete_custom_effect`,
          zone_id: this._zoneId,
          effect_key: scene.key,
        });
        this._initialLibraryKeys.delete(scene.key);
        this._selectedKeys.delete(scene.key);
        this._pendingCustomSpeeds.delete(scene.key);
        this._armedDeleteEffectKey = null;
        if (this._customEffectEditor?.editKey === scene.key) {
          this._closeCustomEffectEditor({ restore: true });
        }
        if (this._focusedEffectKey === scene.key) this._focusedEffectKey = null;
        this._sending = false;
        await this._loadLibrary();
      } catch (err) {
        this.shadowRoot.querySelector(".error").textContent = editorErrorText(err);
      } finally {
        this._sending = false;
      }
    }

    _makeEffectSpeedBar(scene) {
      const range = effectSpeedRange(scene);
      const current = this._effectCurrentSpeed(scene);
      const pct = speedToSliderPct(current, range);
      const bar = document.createElement("div");
      bar.className = "fx-speedbar";
      const lbl = document.createElement("span");
      lbl.className = "fx-speed-lbl";
      lbl.textContent = "Speed";
      const slider = document.createElement("input");
      slider.type = "range";
      slider.className = "fx-speed-range";
      slider.min = "0";
      slider.max = "100";
      slider.step = "1";
      slider.value = String(pct);
      slider.setAttribute("aria-label", `Speed for ${scene.name || scene.base}`);
      const val = document.createElement("span");
      val.className = "fx-speed-val";
      val.textContent = `${pct}%`;
      const reset = document.createElement("button");
      reset.type = "button";
      reset.className = "fx-speed-reset";
      reset.title = "Reset to default speed";
      reset.setAttribute("aria-label", "Reset to default speed");
      reset.hidden = sameSpeed(current, range.def);
      const icon = document.createElement("ha-icon");
      icon.setAttribute("icon", "mdi:restore");
      reset.appendChild(icon);
      slider.addEventListener("input", () => {
        const nextPct = Math.max(0, Math.min(100, Math.round(Number(slider.value))));
        const nextSpeed = sliderPctToSpeed(nextPct, range);
        val.textContent = `${nextPct}%`;
        reset.hidden = sameSpeed(nextSpeed, range.def);
        this._queueEffectSpeed(scene, nextSpeed);
      });
      onActivate(reset, () => {
        const defPct = speedToSliderPct(range.def, range);
        slider.value = String(defPct);
        val.textContent = `${defPct}%`;
        reset.hidden = true;
        this._queueEffectSpeed(scene, range.def);
      });
      bar.append(lbl, slider, val, reset);
      return bar;
    }

    _makeCustomEffectEditor() {
      const editor = this._customEffectEditor;
      const box = document.createElement("div");
      box.className = "fx-custom-ed";
      const head = document.createElement("div");
      head.className = "fx-ce-head";
      const title = document.createElement("span");
      title.className = "fx-ce-title";
      title.textContent = editor.editKey ? `Edit ${editor.baseName}` : `Custom ${editor.baseName}`;
      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "fx-ce-close";
      closeBtn.setAttribute("aria-label", "Close custom effect editor");
      const closeIcon = document.createElement("ha-icon");
      closeIcon.setAttribute("icon", "mdi:close");
      closeBtn.appendChild(closeIcon);
      onActivate(closeBtn, () => {
        this._closeCustomEffectEditor({ restore: true });
        this._renderEffectsPanel();
      });
      head.append(title, closeBtn);

      const previewBar = document.createElement("div");
      previewBar.className = "fx-ce-preview";

      const colourRow = document.createElement("div");
      colourRow.className = "fx-row";
      const colourLbl = document.createElement("span");
      colourLbl.className = "fx-lbl";
      colourLbl.textContent = "Colour";
      const pickerWrap = document.createElement("label");
      pickerWrap.className = "fx-cchip picker";
      pickerWrap.title = "Pick colour";
      const colorInput = document.createElement("input");
      colorInput.type = "color";
      colorInput.value = hex(editor.rgb);
      colorInput.setAttribute("aria-label", "Effect colour");
      const pickerIcon = document.createElement("ha-icon");
      pickerIcon.setAttribute("icon", "mdi:eyedropper-variant");
      pickerWrap.append(pickerIcon, colorInput);

      const whiteBtn = document.createElement("button");
      whiteBtn.type = "button";
      whiteBtn.className = "fx-cchip white";
      whiteBtn.title = "White temperature";
      whiteBtn.setAttribute("aria-label", "White temperature");
      const whiteIcon = document.createElement("ha-icon");
      whiteIcon.setAttribute("icon", "mdi:white-balance-sunny");
      whiteBtn.appendChild(whiteIcon);

      const kelvinVal = document.createElement("span");
      kelvinVal.className = "fx-kelvin-val";
      colourRow.append(colourLbl, pickerWrap, whiteBtn, kelvinVal);

      const whiteControls = document.createElement("div");
      whiteControls.className = "fx-ce-foot";
      const kelvinRow = document.createElement("div");
      kelvinRow.className = "fx-row";
      const kelvinLbl = document.createElement("span");
      kelvinLbl.className = "fx-lbl";
      kelvinLbl.textContent = "White";
      const kelvinRangeWrap = document.createElement("div");
      kelvinRangeWrap.className = "fx-range";
      const kelvinSlider = document.createElement("input");
      kelvinSlider.type = "range";
      kelvinSlider.className = "fx-kelvin";
      kelvinSlider.min = String(CT_MIN_KELVIN);
      kelvinSlider.max = String(CT_MAX_KELVIN);
      kelvinSlider.step = "50";
      kelvinSlider.value = String(editor.kelvin);
      kelvinSlider.setAttribute("aria-label", "White temperature (K)");
      kelvinRangeWrap.appendChild(kelvinSlider);
      kelvinRow.append(kelvinLbl, kelvinRangeWrap);

      const presetRow = document.createElement("div");
      presetRow.className = "fx-presets";
      const presetBtns = QUICK_WHITES.map((qw) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "fx-preset-chip";
        b.dataset.kelvin = String(qw.kelvin);
        b.textContent = qw.name;
        onActivate(b, () => {
          editor.colorMode = "white";
          editor.kelvin = qw.kelvin;
          kelvinSlider.value = String(qw.kelvin);
          syncVisuals();
          this._scheduleEffectPreview();
        });
        presetRow.appendChild(b);
        return b;
      });
      whiteControls.append(kelvinRow, presetRow);

      const briRow = document.createElement("div");
      briRow.className = "fx-row";
      const briLbl = document.createElement("span");
      briLbl.className = "fx-lbl";
      briLbl.textContent = "Brightness";
      const briWrap = document.createElement("div");
      briWrap.className = "fx-range";
      const briSlider = document.createElement("input");
      briSlider.type = "range";
      briSlider.min = "1";
      briSlider.max = "100";
      briSlider.step = "1";
      briSlider.value = String(editor.brightness);
      briSlider.setAttribute("aria-label", "Effect brightness");
      const briVal = document.createElement("span");
      briVal.className = "fx-range-val";
      briWrap.append(briSlider, briVal);
      briRow.append(briLbl, briWrap);

      const speedRow = document.createElement("div");
      speedRow.className = "fx-row";
      const speedLbl = document.createElement("span");
      speedLbl.className = "fx-lbl";
      speedLbl.textContent = "Speed";
      const speedWrap = document.createElement("div");
      speedWrap.className = "fx-range";
      const speedSlider = document.createElement("input");
      speedSlider.type = "range";
      speedSlider.min = "0";
      speedSlider.max = "100";
      speedSlider.step = "1";
      speedSlider.value = String(speedToSliderPct(editor.speed, editor.range));
      speedSlider.setAttribute("aria-label", "Custom effect speed");
      const speedVal = document.createElement("span");
      speedVal.className = "fx-range-val";
      speedWrap.append(speedSlider, speedVal);
      speedRow.append(speedLbl, speedWrap);

      const foot = document.createElement("div");
      foot.className = "fx-ce-foot";
      const nameInput = document.createElement("input");
      nameInput.type = "text";
      nameInput.className = "fx-ce-name";
      nameInput.maxLength = 50;
      nameInput.value = editor.name;
      nameInput.placeholder = "Effect name";
      nameInput.setAttribute("aria-label", "Custom effect name");
      const nameHint = document.createElement("div");
      nameHint.className = "fx-ce-hint";

      const checks = document.createElement("div");
      checks.className = "fx-ce-checks";
      if (this._hasLights) {
        const prevLabel = document.createElement("label");
        prevLabel.className = "fx-ce-check";
        const prevInput = document.createElement("input");
        prevInput.type = "checkbox";
        prevInput.checked = Boolean(this._effectPreviewing);
        prevInput.addEventListener("change", () => {
          this._effectPreviewing = prevInput.checked;
          if (this._effectPreviewing) this._scheduleEffectPreview();
          else this._stopEffectPreview(true);
        });
        prevLabel.append(prevInput, document.createTextNode("Preview on lights"));
        checks.appendChild(prevLabel);
      }
      if ((lastSetup?.zones?.length || 0) > 1) {
        const allLabel = document.createElement("label");
        allLabel.className = "fx-ce-check";
        const allInput = document.createElement("input");
        allInput.type = "checkbox";
        allInput.checked = Boolean(editor.applyToAll);
        allInput.addEventListener("change", () => {
          editor.applyToAll = allInput.checked;
        });
        allLabel.append(allInput, document.createTextNode("Add to all rooms"));
        checks.appendChild(allLabel);
      }

      const acts = document.createElement("div");
      acts.className = "fx-ce-actions";
      const cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      cancelBtn.textContent = "Cancel";
      onActivate(cancelBtn, () => {
        this._closeCustomEffectEditor({ restore: true });
        this._renderEffectsPanel();
      });
      const submitBtn = document.createElement("button");
      submitBtn.type = "button";
      submitBtn.className = "fx-ce-submit";
      submitBtn.textContent = editor.editKey ? "Save" : "Add";
      onActivate(submitBtn, () => this._saveCustomEffect());
      acts.append(cancelBtn, submitBtn);

      foot.append(nameInput, nameHint, ...(checks.childNodes.length ? [checks] : []), acts);

      const syncVisuals = () => {
        const isWhite = editor.colorMode === "white";
        const chip = isWhite ? kelvinToRgb(editor.kelvin) : editor.rgb;
        const stops = effectBarGradient(editor.base, 1, isWhite ? chip : shownColour(chip), isWhite, true);
        previewBar.style.setProperty("--fx-g", `linear-gradient(90deg, ${stops.map((c) => `rgb(${c})`).join(", ")})`);
        previewBar.classList.toggle("white-swatch", isWhite || rgbToHsv(chip)[1] < 0.15);
        pickerWrap.classList.toggle("on", !isWhite);
        whiteBtn.classList.toggle("on", isWhite);
        whiteControls.hidden = !isWhite;
        kelvinVal.textContent = isWhite ? `${editor.kelvin} K` : hex(editor.rgb);
        for (const b of presetBtns) {
          b.classList.toggle("on", isWhite && Math.abs(Number(b.dataset.kelvin) - editor.kelvin) <= 25);
        }
        briVal.textContent = `${editor.brightness}%`;
        speedVal.textContent = `${speedToSliderPct(editor.speed, editor.range)}%`;
        const nameErr = this._customEffectNameError(editor);
        nameHint.textContent = nameErr;
        nameHint.hidden = !nameErr;
        submitBtn.disabled = Boolean(nameErr);
      };

      colorInput.addEventListener("input", () => {
        editor.colorMode = "color";
        editor.rgb = rgbOf(colorInput.value);
        editor.xy = null;
        syncVisuals();
        this._scheduleEffectPreview();
      });
      onActivate(whiteBtn, () => {
        editor.colorMode = "white";
        syncVisuals();
        this._scheduleEffectPreview();
      });
      kelvinSlider.addEventListener("input", () => {
        editor.colorMode = "white";
        editor.kelvin = Math.round(Number(kelvinSlider.value));
        syncVisuals();
        this._scheduleEffectPreview();
      });
      briSlider.addEventListener("input", () => {
        editor.brightness = Math.max(1, Math.min(100, Math.round(Number(briSlider.value))));
        syncVisuals();
        this._scheduleEffectPreview();
      });
      speedSlider.addEventListener("input", () => {
        const nextPct = Math.max(0, Math.min(100, Math.round(Number(speedSlider.value))));
        editor.speed = sliderPctToSpeed(nextPct, editor.range);
        syncVisuals();
        this._scheduleEffectPreview();
      });
      nameInput.addEventListener("input", () => {
        editor.name = nameInput.value;
        this._clearError();
        syncVisuals();
      });
      nameInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") {
          ev.preventDefault();
          this._saveCustomEffect();
        }
      });

      syncVisuals();
      box.append(head, previewBar, colourRow, whiteControls, briRow, speedRow, foot);
      return box;
    }

    _renderEffectsPanel() {
      const panel = this.shadowRoot?.querySelector(".effects-panel");
      if (!panel) return;
      panel.replaceChildren();
      const cats = this._effectCategories.length ? this._effectCategories : DEFAULT_EFFECT_CATEGORIES;
      let activeCat = cats.find((c) => c.key === this._effectCategory) || cats[0];
      this._effectCategory = activeCat.key;

      const tabs = document.createElement("div");
      tabs.className = "fx-cat-tabs";
      tabs.setAttribute("role", "tablist");
      tabs.setAttribute("aria-label", "Effect categories");
      for (const cat of cats) {
        const vis = EFFECT_CATEGORY_VISUALS[cat.key] || { icon: "mdi:shimmer", gradient: "linear-gradient(135deg, #888, #444)" };
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = cat.key === activeCat.key ? "fx-cat-tab on" : "fx-cat-tab";
        btn.setAttribute("role", "tab");
        btn.setAttribute("aria-selected", String(cat.key === activeCat.key));
        const orb = document.createElement("span");
        orb.className = "fx-orb";
        orb.style.setProperty("--fx-g", vis.gradient);
        const orbIcon = document.createElement("ha-icon");
        orbIcon.setAttribute("icon", vis.icon);
        orb.appendChild(orbIcon);
        const lbl = document.createElement("span");
        lbl.textContent = cat.name;
        btn.append(orb, lbl);
        btn.addEventListener("click", () => {
          if (cat.key === this._effectCategory) return;
          this._closeCustomEffectEditor({ restore: true });
          this._armedDeleteEffectKey = null;
          this._effectCategory = cat.key;
          this._focusedEffectKey = null;
          this._clearError();
          this._renderEffectsPanel();
        });
        tabs.appendChild(btn);
      }
      panel.appendChild(tabs);

      const allEffects = this._libraryScenes.filter((s) => s.kind === "effect");
      const customCount = allEffects.filter((s) => s.source === "custom").length;
      const catEffects = allEffects.filter((s) => activeCat.effects.includes(this._effectSceneBase(s)));
      let focused = this._focusedEffectKey ? catEffects.find((s) => s.key === this._focusedEffectKey) : null;
      if (!focused) {
        focused = catEffects.find((s) => this._selectedKeys.has(s.key)) || catEffects[0] || null;
        this._focusedEffectKey = focused ? focused.key : null;
      }

      for (const base of activeCat.effects) {
        const groupScenes = catEffects.filter((s) => this._effectSceneBase(s) === base);
        const baseScene = this._baseEffectScene(base) || groupScenes[0];
        if (!baseScene) continue;
        const group = document.createElement("div");
        group.className = "fx-group";
        const gh = document.createElement("div");
        gh.className = "fx-gh";
        const gIcon = document.createElement("ha-icon");
        gIcon.setAttribute("icon", baseScene.icon || "mdi:shimmer");
        const gLabel = document.createElement("span");
        gLabel.textContent = baseScene.name || base;
        gh.append(gIcon, gLabel);
        group.appendChild(gh);

        const grid = document.createElement("div");
        grid.className = "fx-grid";
        for (const scene of groupScenes) {
          const isSelected = this._selectedKeys.has(scene.key);
          const isFocused = !this._customEffectEditor && focused?.key === scene.key;
          const isCustom = scene.source === "custom";
          const ef = effectStops(scene);
          const card = document.createElement("div");
          card.className = `fx-card${isSelected ? " sel" : ""}${isFocused ? " focused" : ""}`;
          card.dataset.key = scene.key;
          card.setAttribute("role", "button");
          card.setAttribute("tabindex", "0");
          card.setAttribute("aria-pressed", String(isSelected));

          const bar = document.createElement("div");
          bar.className = ef.white ? "fx-bar white-swatch" : "fx-bar";
          bar.style.setProperty("--fx-g", `linear-gradient(90deg, ${ef.stops.map((c) => `rgb(${c})`).join(", ")})`);
          bar.style.setProperty("--fx-ink", inkFor(average(ef.stops)));
          const barIcon = document.createElement("ha-icon");
          barIcon.setAttribute("icon", scene.icon || baseScene.icon || "mdi:shimmer");
          bar.appendChild(barIcon);

          const tick = document.createElement("button");
          tick.type = "button";
          tick.className = "fx-tick";
          tick.setAttribute("aria-label", `${isSelected ? "Remove" : "Add"} ${scene.name || scene.key}`);
          tick.setAttribute("aria-pressed", String(isSelected));
          const tickIcon = document.createElement("ha-icon");
          tickIcon.setAttribute("icon", "mdi:check");
          tick.appendChild(tickIcon);
          tick.addEventListener("click", (ev) => {
            ev.stopPropagation();
            if (this._sending) return;
            this._armedDeleteEffectKey = null;
            if (this._selectedKeys.has(scene.key)) this._selectedKeys.delete(scene.key);
            else this._selectedKeys.add(scene.key);
            this._clearError();
            this._updateLibrarySummary();
            this._updateLibrarySwatch();
            this._renderEffectsPanel();
          });

          const foot = document.createElement("div");
          foot.className = "fx-row-foot";
          const ln = document.createElement("span");
          ln.className = "fx-ln";
          ln.textContent = isCustom ? (scene.name || scene.key) : (scene.chip_name || scene.name || scene.key);
          foot.appendChild(ln);

          if (isCustom) {
            const acts = document.createElement("span");
            acts.className = "fx-acts";
            const editBtn = document.createElement("button");
            editBtn.type = "button";
            editBtn.className = "fx-act-btn";
            editBtn.title = `Edit ${scene.name || scene.key}`;
            editBtn.setAttribute("aria-label", `Edit ${scene.name || scene.key}`);
            const editIcon = document.createElement("ha-icon");
            editIcon.setAttribute("icon", "mdi:pencil-outline");
            editBtn.appendChild(editIcon);
            editBtn.addEventListener("click", (ev) => {
              ev.stopPropagation();
              if (this._sending) return;
              this._openCustomEffectEditor(base, scene);
              this._clearError();
              this._renderEffectsPanel();
            });

            const armed = this._armedDeleteEffectKey === scene.key;
            const delBtn = document.createElement("button");
            delBtn.type = "button";
            delBtn.className = armed ? "fx-act-btn armed" : "fx-act-btn";
            delBtn.title = armed ? "Tap again to delete" : `Delete ${scene.name || scene.key}`;
            delBtn.setAttribute("aria-label", armed ? `Confirm delete ${scene.name || scene.key}` : `Delete ${scene.name || scene.key}`);
            const delIcon = document.createElement("ha-icon");
            delIcon.setAttribute("icon", armed ? "mdi:delete-alert" : "mdi:delete-outline");
            delBtn.appendChild(delIcon);
            delBtn.addEventListener("click", (ev) => {
              ev.stopPropagation();
              if (this._sending) return;
              if (armed) {
                this._deleteCustomEffect(scene);
              } else {
                this._armedDeleteEffectKey = scene.key;
                this._renderEffectsPanel();
              }
            });
            acts.append(editBtn, delBtn);
            foot.appendChild(acts);
          }

          const activateCard = () => {
            if (this._sending) return;
            this._armedDeleteEffectKey = null;
            const wasFocused = !this._customEffectEditor && this._focusedEffectKey === scene.key;
            this._closeCustomEffectEditor({ restore: true });
            this._focusedEffectKey = scene.key;
            if (wasFocused) {
              if (this._selectedKeys.has(scene.key)) this._selectedKeys.delete(scene.key);
              else this._selectedKeys.add(scene.key);
            } else if (!this._selectedKeys.has(scene.key)) {
              this._selectedKeys.add(scene.key);
            }
            this._clearError();
            this._updateLibrarySummary();
            this._updateLibrarySwatch();
            this._renderEffectsPanel();
          };
          card.addEventListener("click", activateCard);
          card.addEventListener("keydown", (ev) => {
            if (ev.target !== card) return;
            if (ev.key === "Enter" || ev.key === " ") {
              ev.preventDefault();
              activateCard();
            }
          });

          card.append(tick, bar, foot);
          grid.appendChild(card);
        }

        const addCard = document.createElement("button");
        addCard.type = "button";
        addCard.className = "fx-addcard";
        addCard.disabled = customCount >= MAX_CUSTOM_EFFECTS;
        addCard.title = customCount >= MAX_CUSTOM_EFFECTS ? "Custom effect limit reached" : `Create custom ${baseScene.name || base}`;
        const addIcon = document.createElement("ha-icon");
        addIcon.setAttribute("icon", "mdi:plus");
        const addLbl = document.createElement("span");
        addLbl.textContent = "Custom";
        addCard.append(addIcon, addLbl);
        addCard.addEventListener("click", () => {
          if (this._sending) return;
          this._openCustomEffectEditor(base, null);
          this._clearError();
          this._renderEffectsPanel();
        });
        grid.appendChild(addCard);
        group.appendChild(grid);

        if (this._customEffectEditor?.base === base) {
          group.appendChild(this._makeCustomEffectEditor());
        } else if (focused && this._effectSceneBase(focused) === base) {
          group.appendChild(this._makeEffectSpeedBar(focused));
        }
        panel.appendChild(group);
      }
    }

    _isLibraryDirty() {
      if (!this._isCreate) return false;
      if (this._customEffectEditor) return true;
      if (this._pendingEffectSpeeds.size > 0 || this._pendingCustomSpeeds.size > 0) return true;
      const before = [...this._initialLibraryKeys].sort();
      const after = [...this._selectedKeys].sort();
      return before.length !== after.length || before.some((k, i) => k !== after[i]);
    }

    _draftSnap(kind) {
      if (kind === "static") return JSON.stringify([this._name, this._staticColour, this._staticColorTemp, this._applyToAllZones]);
      if (kind === "dynamic") return JSON.stringify([this._name, this._colours, this._dynamicColorTemp, this._speed, this._applyToAllZones]);
      if (kind === "smart") return JSON.stringify([this._name, this._smartSlots, this._smartTransition, this._applyToAllZones]);
      return "";
    }

    _isDraftDirty(kind) {
      return this._draftSnap(kind) !== this._initialDrafts[kind];
    }

    _isDirty() {
      if (this._mode === "library") return this._isLibraryDirty();
      if (this._isCreate && (this._mode === "static" || this._mode === "dynamic" || this._mode === "smart")) {
        return this._isDraftDirty(this._mode);
      }
      return this._snapshot() !== this._opened;
    }

    _resetLibraryDraft() {
      this._selectedKeys = new Set(this._initialLibraryKeys);
      this._pendingEffectSpeeds.clear();
      this._pendingCustomSpeeds.clear();
      this._closeCustomEffectEditor({ restore: true });
      this._armedDeleteEffectKey = null;
      this._renderLibrary();
    }

    _resetStaticDraft({ keepName = false } = {}) {
      this._staticColour = defaultStaticColour();
      this._staticColorTemp = null;
      this._applyToAllZones = false;
      const root = this.shadowRoot;
      if (!keepName) {
        this._name = "";
        const nameInput = root?.querySelector(".name-input");
        if (nameInput) nameInput.value = "";
      }
      this._syncApplyAllCheckboxes();
      this._renderStatic();
    }

    _resetPaletteDraft({ keepName = false } = {}) {
      this._colours = defaultDynamicStops();
      this._dynamicColorTemp = null;
      this._speed = DEFAULT_SPEED;
      this._applyToAllZones = false;
      this._scaling = null;
      const root = this.shadowRoot;
      if (!keepName) {
        this._name = "";
        const nameInput = root?.querySelector(".name-input");
        if (nameInput) nameInput.value = "";
      }
      const speed = root?.querySelector(".speed");
      if (speed) speed.value = String(this._speed);
      this._syncApplyAllCheckboxes();
      this._rows();
    }

    _resetSmartDraft({ keepName = false } = {}) {
      this._smartSlots = defaultSmartSlots();
      this._smartTransition = DEFAULT_SMART_TRANSITION;
      this._applyToAllZones = false;
      this._smartSlotIds = new WeakMap();
      this._smartSlotUidCounter = 0;
      this._renderedSmartTemplatesKey = null;
      const root = this.shadowRoot;
      if (!keepName) {
        this._name = "";
        const nameInput = root?.querySelector(".name-input");
        if (nameInput) nameInput.value = "";
      }
      const transInput = root?.querySelector(".smart-transition");
      if (transInput) transInput.value = String(this._smartTransition);
      this._syncApplyAllCheckboxes();
      this._renderSmart();
    }

    _confirmDiscardModeSwitch(targetMode) {
      if (!this._isCreate) return true;
      if (this._mode === "library" && this._isLibraryDirty()) {
        if (!window.confirm("Discard changes?")) return false;
        this._resetLibraryDraft();
      } else if (
        (this._mode === "static" || this._mode === "dynamic" || this._mode === "smart")
        && targetMode === "library"
        && (this._isDraftDirty("static") || this._isDraftDirty("dynamic") || this._isDraftDirty("smart"))
      ) {
        if (!window.confirm("Discard this scene?")) return false;
        this._stopPreview(true);
        this._resetStaticDraft({ keepName: false });
        this._resetPaletteDraft({ keepName: false });
        this._resetSmartDraft({ keepName: false });
      }
      return true;
    }

    _canUseMode(mode) {
      if (mode === "library") return this._isCreate;
      if (mode === "saved") return this._isEditSaved;
      if (mode === "smart") return this._isCreate || this._isEditCustomSmart || (this._isCopyBuiltIn && this._sourceScene?.kind === "smart");
      if (mode === "static" || mode === "dynamic") {
        return this._isCreate || this._isEditCustomPalette || (this._isCopyBuiltIn && this._sourceScene?.kind !== "smart");
      }
      return false;
    }

    _syncNewKindBar(mode = this._mode) {
      const root = this.shadowRoot;
      if (!root) return;
      const bar = root.querySelector(".new-kind-bar");
      if (!bar) return;
      const showAll = this._isCreate && mode !== "library";
      const showPaletteKinds = !this._isCreate && (
        this._isEditCustomPalette || (this._isCopyBuiltIn && (mode === "static" || mode === "dynamic"))
      );
      bar.hidden = !showAll && !showPaletteKinds;
      bar.classList.toggle("two-col", showPaletteKinds);
      const smartPill = bar.querySelector('[data-kind="smart"]');
      if (smartPill) smartPill.hidden = showPaletteKinds;
      for (const pill of bar.querySelectorAll(".split-pill")) {
        const active = pill.dataset.kind === mode;
        pill.classList.toggle("active", active);
        pill.setAttribute("aria-pressed", String(active));
      }
    }

    _setMode(mode, { force = false } = {}) {
      if (this._sending) return false;
      if (!this._canUseMode(mode)) return false;
      if (!force && mode === this._mode) return true;
      if (!force && !this._confirmDiscardModeSwitch(mode)) return false;
      if (this._mode === "library" && mode !== "library") {
        this._closeCustomEffectEditor({ restore: true });
        this._armedDeleteEffectKey = null;
      }
      const isColourMode = (m) => m === "static" || m === "dynamic";
      if (isColourMode(this._mode) && !isColourMode(mode) && (this._trying || this._previewed)) {
        this._stopPreview(true);
      }
      if (!this._isCreate && this._mode === "static" && mode === "dynamic") {
        this._dynamicColorTemp = cloneColorTemp(this._staticColorTemp);
        if (this._seededDynamicFromStatic || this._colours.length < 2) {
          const first = cloneColourStop(this._staticColour);
          const second = this._colours[1]
            ? cloneColourStop(this._colours[1])
            : { rgb: shiftHue(first.rgb, 45), brightness: first.brightness };
          this._colours = [first, second];
          this._seededDynamicFromStatic = false;
          this._rows();
        }
      } else if (!this._isCreate && this._mode === "dynamic" && mode === "static") {
        this._staticColorTemp = cloneColorTemp(this._dynamicColorTemp);
      }
      this._mode = mode;
      if (this._isCreate && (mode === "static" || mode === "dynamic" || mode === "smart")) {
        this._lastNewMode = mode;
      }
      this._clearError();
      const root = this.shadowRoot;
      this._updateTitle();
      const isNewTab = mode === "static" || mode === "dynamic" || mode === "smart";
      for (const tab of root.querySelectorAll(".tab")) {
        const active = tab.dataset.tab === "library" ? mode === "library" : isNewTab;
        tab.classList.toggle("active", active);
        tab.setAttribute("aria-selected", String(active));
      }
      this._syncNewKindBar(mode);
      const swatchIcon = root.querySelector(".swatch-icon");
      if (mode === "library") {
        swatchIcon.setAttribute("icon", "mdi:palette-swatch-variant");
        swatchIcon.hidden = false;
      } else if (mode === "smart") {
        swatchIcon.setAttribute("icon", this._smartIcon || "mdi:theme-light-dark");
        swatchIcon.hidden = false;
      } else {
        swatchIcon.hidden = true;
      }
      root.querySelector(".field").hidden = mode === "library";
      root.querySelector(".library-section").hidden = mode !== "library";
      root.querySelector(".static-section").hidden = mode !== "static";
      root.querySelector(".palette-section").hidden = mode !== "dynamic";
      root.querySelector(".ct-section").hidden = mode !== "static" && mode !== "dynamic";
      root.querySelector(".colour-options").hidden = mode !== "static" && mode !== "dynamic";
      root.querySelector(".smart-section").hidden = mode !== "smart";
      root.querySelector(".saved-section").hidden = mode !== "saved";
      this._syncApplyAllCheckboxes();
      if (mode === "library") {
        this._updateLibrarySummary();
        this._updateLibrarySwatch();
      } else if (mode === "static") {
        this._renderStatic();
      } else if (mode === "dynamic") {
        this._showValues();
      } else if (mode === "smart") {
        this._renderSmart();
      } else {
        this._updateSavedPreview();
      }
      return true;
    }

    _smartTemplates() {
      const libByKey = new Map(
        this._libraryScenes
          .filter((s) => s.kind === "smart" && s.source !== "custom" && Array.isArray(s.slots) && s.slots.length >= 2)
          .map((s) => [s.key, s]),
      );
      return BUILTIN_SMART_TEMPLATES.map((tpl) => {
        const live = libByKey.get(tpl.key);
        if (live) {
          return {
            key: live.key,
            name: live.name || tpl.name,
            transition: typeof live.transition === "number" && Number.isFinite(live.transition) ? live.transition : tpl.transition,
            slots: live.slots.map(normalizeSmartSlot),
          };
        }
        return {
          key: tpl.key,
          name: tpl.name,
          transition: tpl.transition,
          slots: tpl.slots.map(normalizeSmartSlot),
        };
      });
    }

    _smartSlotSceneOptions() {
      const whites = [];
      const palettes = [];
      const byKey = new Map();
      const zone = findZone(lastSetup, { zone_id: this._zoneId });
      const sources = [
        this._libraryScenes,
        shared.data?.zone_scenes?.[this._zoneId] || [],
        zone?.scenes || [],
        ...(lastSetup?.zones || []).map((z) => z.scenes || []),
      ];
      for (const list of sources) {
        for (const scene of list || []) {
          if (!scene?.key || byKey.has(scene.key)) continue;
          if (scene.kind !== "standard" && scene.kind !== "palette") continue;
          byKey.set(scene.key, scene);
          if (scene.kind === "standard") whites.push(scene);
          else palettes.push(scene);
        }
      }
      return { whites, palettes, byKey };
    }

    _slotUid(slot) {
      if (!slot || typeof slot !== "object") return 0;
      let id = this._smartSlotIds.get(slot);
      if (!id) {
        id = ++this._smartSlotUidCounter;
        this._smartSlotIds.set(slot, id);
      }
      return id;
    }

    _smartControlFocusHint(el) {
      const container = this.shadowRoot?.querySelector(".smart-slots");
      if (!el || !container || !container.contains(el)) return null;
      const card = el.closest?.(".smart-slot");
      const uid = Number(card?.dataset?.uid);
      if (!uid) return null;
      for (const selector of [".slot-kind", ".slot-time", ".slot-offset", ".slot-scene", ".slot-up", ".slot-down", ".slot-remove"]) {
        if (el.matches?.(selector) || el.classList?.contains(selector.slice(1))) {
          return { uid, selector, fallback: ".slot-kind" };
        }
      }
      return null;
    }

    _nextAvailableSmartTime() {
      const used = new Set(
        this._smartSlots
          .filter((s) => isValidFixedSlotTime(s))
          .map((s) => s.hour * 60 + s.minute),
      );
      const fixedMins = [...used].sort((a, b) => a - b);
      const base = fixedMins.length ? fixedMins[fixedMins.length - 1] : 7 * 60;
      for (const step of [60, 30, 15, 5, 1]) {
        for (let offset = step; offset < 1440; offset += step) {
          const candidate = (base + offset) % 1440;
          if (!used.has(candidate)) {
            return { hour: Math.floor(candidate / 60), minute: candidate % 60 };
          }
        }
      }
      return { hour: 12, minute: 0 };
    }

    _nominalSmartMinutes(slot) {
      if (isValidFixedSlotTime(slot)) return slot.hour * 60 + slot.minute;
      if (slot?.kind === "sunrise") {
        const off = Number.isFinite(slot.offset_minutes) ? Math.trunc(slot.offset_minutes) : 0;
        return Math.max(0, Math.min(1439, 360 + off));
      }
      if (slot?.kind === "sunset") {
        const off = Number.isFinite(slot.offset_minutes) ? Math.trunc(slot.offset_minutes) : 0;
        return Math.max(0, Math.min(1439, 1080 + off));
      }
      return 720;
    }

    _placeFixedSmartSlot(slotIndex, { preferred = null } = {}) {
      const slot = this._smartSlots[slotIndex];
      if (!isValidFixedSlotTime(slot)) return false;
      const remaining = this._smartSlots.filter((_, idx) => idx !== slotIndex);
      const target = slot.hour * 60 + slot.minute;
      let lastBefore = -1;
      let firstAfter = -1;
      remaining.forEach((other, idx) => {
        if (!isValidFixedSlotTime(other)) return;
        const mins = other.hour * 60 + other.minute;
        if (mins < target) lastBefore = idx;
        else if (mins > target && firstAfter === -1) firstAfter = idx;
      });
      const minIndex = lastBefore === -1 ? 0 : lastBefore + 1;
      const maxIndex = firstAfter === -1 ? remaining.length : firstAfter;
      const clampedPreferred = preferred !== null ? Math.min(preferred, remaining.length) : null;
      let pos = maxIndex;
      if (clampedPreferred !== null && minIndex <= clampedPreferred && clampedPreferred <= maxIndex) {
        pos = clampedPreferred;
      } else {
        for (let idx = minIndex; idx < maxIndex; idx++) {
          if (this._nominalSmartMinutes(remaining[idx]) > target) {
            pos = idx;
            break;
          }
        }
      }
      remaining.splice(pos, 0, slot);
      const changed = remaining.some((item, idx) => item !== this._smartSlots[idx]);
      if (changed) this._smartSlots = remaining;
      return changed;
    }

    _sortFixedSmartSlots() {
      if (this._smartSlots.some((s) => s.kind === "time" && !isValidFixedSlotTime(s))) {
        return false;
      }
      const leading = [];
      const groups = [];
      for (const slot of this._smartSlots) {
        if (slot.kind === "time") {
          groups.push([slot]);
        } else if (groups.length) {
          groups[groups.length - 1].push(slot);
        } else {
          leading.push(slot);
        }
      }
      groups.sort((a, b) => (a[0].hour * 60 + a[0].minute) - (b[0].hour * 60 + b[0].minute));
      const sorted = [...leading, ...groups.flat()];
      const changed = sorted.some((slot, idx) => slot !== this._smartSlots[idx]);
      if (changed) this._smartSlots = sorted;
      return changed;
    }

    _canMoveSmartSlot(index, delta) {
      const target = index + delta;
      if (target < 0 || target >= this._smartSlots.length) return false;
      const slot = this._smartSlots[index];
      const other = this._smartSlots[target];
      if (slot.kind === "time" && other.kind === "time") return false;
      return true;
    }

    _updateSmartSwatch(byKey = null) {
      if (this._mode !== "smart" || !this._dialog) return;
      const lookup = byKey || this._smartSlotSceneOptions().byKey;
      const rgbs = [];
      for (const slot of this._smartSlots) {
        const scene = lookup.get(slot.scene_key);
        const first = scene?.rgb_colors?.find((c) => Array.isArray(c) && c.length >= 3);
        if (first) rgbs.push(first);
        if (rgbs.length >= 4) break;
      }
      const palette = rgbs.length ? rgbs : [[214, 232, 255], [255, 165, 80]];
      for (const [name, value] of Object.entries(sceneLook(palette))) {
        this._dialog.style.setProperty(name, value);
      }
    }

    _updateSmartTransitionHint() {
      const hint = this.shadowRoot?.querySelector(".smart-transition-hint");
      if (!hint) return;
      const minGap = smartFixedMinGapSeconds(this._smartSlots);
      if (minGap === 0) {
        hint.textContent = "· two slots share a time";
      } else if (minGap != null && minGap <= 1800) {
        const maxSec = smartMaxTransition(this._smartSlots);
        hint.textContent = `· up to ${maxSec} s`;
      } else {
        hint.textContent = "· 0–1800 s";
      }
    }

    _renderSmartLibraryStatus() {
      const root = this.shadowRoot;
      if (!root) return;
      const box = root.querySelector(".smart-library-status");
      if (!box) return;
      const showError = this._libraryStatus === "error";
      const hadFocus = !showError && root.activeElement && box.contains(root.activeElement);
      box.hidden = !showError;
      if (showError) {
        const msg = box.querySelector(".smart-library-msg");
        if (msg) {
          msg.textContent = "Couldn't load all scenes. Showing the ones already in your rooms.";
        }
      } else if (hadFocus) {
        const target = root.querySelector(".smart-slot .slot-kind") || root.querySelector(".smart-add");
        if (target && !target.disabled && typeof target.focus === "function") {
          target.focus();
        }
      }
    }

    _allKnownSceneMap() {
      const known = new Map();
      const zone = findZone(lastSetup, { zone_id: this._zoneId });
      for (const list of [
        this._libraryScenes,
        shared.data?.zone_scenes?.[this._zoneId] || [],
        zone?.scenes || [],
        ...(lastSetup?.zones || []).map((z) => z.scenes || []),
      ]) {
        for (const s of list || []) {
          if (s?.key && !known.has(s.key)) known.set(s.key, s);
        }
      }
      return known;
    }

    _populateSmartSceneSelect(sceneSelect, sceneKey, whites, palettes, byKey, knownByKey = null) {
      const children = [];
      if (whites.length) {
        const group = document.createElement("optgroup");
        group.label = "Static";
        for (const s of whites) {
          const opt = document.createElement("option");
          opt.value = s.key;
          opt.textContent = s.name || s.key;
          group.appendChild(opt);
        }
        children.push(group);
      }
      if (palettes.length) {
        const group = document.createElement("optgroup");
        group.label = "Dynamic";
        for (const s of palettes) {
          const opt = document.createElement("option");
          opt.value = s.key;
          opt.textContent = s.name || s.key;
          group.appendChild(opt);
        }
        children.push(group);
      }
      if (sceneKey && !byKey.has(sceneKey)) {
        const known = knownByKey?.get(sceneKey);
        const fallbackOpt = document.createElement("option");
        fallbackOpt.value = sceneKey;
        fallbackOpt.textContent = known
          ? `${known.name || humanizeSceneKey(sceneKey)} (${known.kind} — choose another)`
          : humanizeSceneKey(sceneKey);
        children.push(fallbackOpt);
      }
      sceneSelect.replaceChildren(...children);
      sceneSelect.value = sceneKey;
    }

    _refreshSmartSceneOptions() {
      const root = this.shadowRoot;
      if (!root) return;
      this._renderSmartLibraryStatus();
      this._renderSmartQuickstart();
      const container = root.querySelector(".smart-slots");
      const cards = container ? [...container.querySelectorAll(".smart-slot")] : [];
      if (cards.length !== this._smartSlots.length) {
        this._renderSmart();
        return;
      }
      const { whites, palettes, byKey } = this._smartSlotSceneOptions();
      const knownByKey = this._allKnownSceneMap();
      this._smartSlots.forEach((slot, i) => {
        const sceneSelect = cards[i]?.querySelector(".slot-scene");
        if (sceneSelect) {
          this._populateSmartSceneSelect(sceneSelect, slot.scene_key, whites, palettes, byKey, knownByKey);
        }
      });
      this._updateSmartSwatch(byKey);
    }

    _renderSmartQuickstart() {
      const root = this.shadowRoot;
      if (!root) return;
      const wrap = root.querySelector(".smart-quickstart");
      const host = root.querySelector(".smart-templates");
      wrap.hidden = !this._isCreate;
      if (!this._isCreate) return;
      const templates = this._smartTemplates();
      const sig = JSON.stringify(templates.map((t) => [t.key, t.name]));
      if (this._renderedSmartTemplatesKey === sig && host.children.length === templates.length) {
        return;
      }
      this._renderedSmartTemplatesKey = sig;
      host.replaceChildren();
      for (const tpl of templates) {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "chip";
        chip.dataset.template = tpl.key;
        chip.textContent = tpl.name;
        onActivate(chip, () => {
          const latest = this._smartTemplates().find((t) => t.key === tpl.key) || tpl;
          this._smartSlots = latest.slots.map(normalizeSmartSlot);
          this._smartTransition = latest.transition;
          const transInput = root.querySelector(".smart-transition");
          if (transInput) transInput.value = String(this._smartTransition);
          this._clearError();
          this._resetDelete();
          this._renderSmart(false);
        });
        host.appendChild(chip);
      }
    }

    _renderSmart(focusHint = undefined) {
      const root = this.shadowRoot;
      if (!root) return;
      this._renderSmartQuickstart();
      this._renderSmartLibraryStatus();
      const container = root.querySelector(".smart-slots");
      const targetFocus = focusHint === undefined
        ? this._smartControlFocusHint(root.activeElement)
        : (focusHint || null);
      container.replaceChildren();
      const { whites, palettes, byKey } = this._smartSlotSceneOptions();
      const knownByKey = this._allKnownSceneMap();

      this._smartSlots.forEach((slot, i) => {
        const uid = this._slotUid(slot);
        const card = document.createElement("div");
        card.className = "smart-slot";
        card.dataset.index = String(i);
        card.dataset.uid = String(uid);

        const top = document.createElement("div");
        top.className = "smart-slot-top";

        const kindSelect = document.createElement("select");
        kindSelect.className = "slot-kind";
        kindSelect.setAttribute("aria-label", `Slot ${i + 1} trigger`);
        for (const [val, label] of [["time", "At time"], ["sunrise", "Sunrise"], ["sunset", "Sunset"]]) {
          const opt = document.createElement("option");
          opt.value = val;
          opt.textContent = label;
          kindSelect.appendChild(opt);
        }
        kindSelect.value = slot.kind;
        kindSelect.addEventListener("change", () => {
          const nextKind = kindSelect.value;
          const slotId = this._slotUid(slot);
          if (nextKind === "time") {
            const nextTime = this._nextAvailableSmartTime();
            const nextSlot = {
              kind: "time",
              scene_key: slot.scene_key,
              hour: nextTime.hour,
              minute: nextTime.minute,
            };
            this._smartSlotIds.set(nextSlot, slotId);
            this._smartSlots[i] = nextSlot;
            this._placeFixedSmartSlot(i);
          } else {
            const nextSlot = {
              kind: nextKind,
              scene_key: slot.scene_key,
              offset_minutes: slot.kind === "time" ? 0 : (Number.isFinite(slot.offset_minutes) ? slot.offset_minutes : 0),
            };
            this._smartSlotIds.set(nextSlot, slotId);
            this._smartSlots[i] = nextSlot;
          }
          this._clearError();
          this._resetDelete();
          this._renderSmart({ uid: slotId, selector: ".slot-kind" });
        });
        top.appendChild(kindSelect);

        let solarHint = null;
        if (slot.kind === "time") {
          const timeInput = document.createElement("input");
          timeInput.type = "time";
          timeInput.className = "slot-time";
          timeInput.value = isValidFixedSlotTime(slot) ? formatSlotTime(slot.hour, slot.minute) : "";
          timeInput.setAttribute("aria-label", `Slot ${i + 1} time`);
          let focusedValue = timeInput.value;
          const syncSlotTime = () => {
            if (timeInput.value.trim() === "") {
              slot.hour = NaN;
              slot.minute = NaN;
              this._clearError();
              this._resetDelete();
              this._updateSmartTransitionHint();
              return;
            }
            const parsed = parseSlotTime(timeInput.value);
            if (parsed) {
              slot.hour = parsed.hour;
              slot.minute = parsed.minute;
              this._clearError();
              this._resetDelete();
              this._updateSmartTransitionHint();
            }
          };
          timeInput.addEventListener("focus", () => {
            focusedValue = timeInput.value;
          });
          timeInput.addEventListener("input", syncSlotTime);
          timeInput.addEventListener("change", syncSlotTime);
          timeInput.addEventListener("blur", (ev) => {
            const currentValue = timeInput.value;
            if (currentValue === focusedValue) return;
            focusedValue = currentValue;
            if (!isValidFixedSlotTime(slot)) return;
            const idx = this._smartSlots.indexOf(slot);
            if (idx < 0) return;
            const relatedFocus = this._smartControlFocusHint(ev.relatedTarget);
            if (this._placeFixedSmartSlot(idx, { preferred: idx })) {
              this._renderSmart(relatedFocus || false);
            }
          });
          top.appendChild(timeInput);
        } else {
          const offsetWrap = document.createElement("div");
          offsetWrap.className = "slot-offset-wrap";
          const offsetInput = document.createElement("input");
          offsetInput.type = "number";
          offsetInput.className = "slot-offset";
          offsetInput.min = "-720";
          offsetInput.max = "720";
          offsetInput.step = "1";
          offsetInput.value = Number.isFinite(slot.offset_minutes) ? String(slot.offset_minutes) : "";
          offsetInput.setAttribute("aria-label", `Slot ${i + 1} offset in minutes`);
          const unit = document.createElement("span");
          unit.className = "slot-offset-unit";
          unit.textContent = "min";
          offsetWrap.append(offsetInput, unit);
          top.appendChild(offsetWrap);

          solarHint = document.createElement("div");
          solarHint.className = "slot-offset-hint";
          solarHint.textContent = formatSolarOffset(slot.kind, slot.offset_minutes);

          offsetInput.addEventListener("input", () => {
            const raw = offsetInput.value.trim();
            if (raw === "" || raw === "-") {
              slot.offset_minutes = NaN;
            } else if (/^-?\d+$/.test(raw)) {
              slot.offset_minutes = Number(raw);
            } else {
              slot.offset_minutes = NaN;
            }
            solarHint.textContent = formatSolarOffset(slot.kind, slot.offset_minutes);
            this._clearError();
            this._resetDelete();
          });
          offsetInput.addEventListener("change", () => {
            const raw = offsetInput.value.trim();
            const parsed = raw !== "" && /^-?\d+$/.test(raw) ? Number(raw) : 0;
            slot.offset_minutes = Math.max(-720, Math.min(720, parsed));
            offsetInput.value = String(slot.offset_minutes);
            solarHint.textContent = formatSolarOffset(slot.kind, slot.offset_minutes);
          });
        }

        const actions = document.createElement("div");
        actions.className = "slot-actions";
        const slotBtn = (cls, icon, title, ariaLabel, disabled, onClick) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = `slot-btn ${cls}`;
          btn.title = title;
          btn.setAttribute("aria-label", ariaLabel);
          btn.disabled = disabled;
          btn.innerHTML = `<ha-icon icon="${icon}"></ha-icon>`;
          onActivate(btn, onClick);
          return btn;
        };
        const moveSlot = (dir) => () => {
          if (!this._canMoveSmartSlot(i, dir)) return;
          const movedSlot = this._smartSlots[i];
          const nextIdx = i + dir;
          [this._smartSlots[nextIdx], this._smartSlots[i]] = [this._smartSlots[i], this._smartSlots[nextIdx]];
          this._clearError();
          this._resetDelete();
          const sameSel = dir < 0 ? ".slot-up" : ".slot-down";
          const oppSel = dir < 0 ? ".slot-down" : ".slot-up";
          const nextSel = this._canMoveSmartSlot(nextIdx, dir)
            ? sameSel
            : (this._canMoveSmartSlot(nextIdx, -dir) ? oppSel : ".slot-kind");
          this._renderSmart({ uid: this._slotUid(movedSlot), selector: nextSel, fallback: ".slot-kind" });
        };
        actions.append(
          slotBtn("slot-up", "mdi:arrow-up", "Move slot up", `Move slot ${i + 1} up`, !this._canMoveSmartSlot(i, -1), moveSlot(-1)),
          slotBtn("slot-down", "mdi:arrow-down", "Move slot down", `Move slot ${i + 1} down`, !this._canMoveSmartSlot(i, 1), moveSlot(1)),
          slotBtn("slot-remove", "mdi:close", "Remove slot", `Remove slot ${i + 1}`, this._smartSlots.length <= 2, () => {
            if (this._smartSlots.length <= 2) return;
            this._smartSlots.splice(i, 1);
            const neighbor = this._smartSlots[Math.min(i, this._smartSlots.length - 1)];
            this._clearError();
            this._resetDelete();
            const nextSel = this._smartSlots.length > 2 ? ".slot-remove" : ".slot-kind";
            this._renderSmart(neighbor ? { uid: this._slotUid(neighbor), selector: nextSel, fallback: ".slot-kind" } : false);
          }),
        );
        top.appendChild(actions);

        const bottom = document.createElement("div");
        bottom.className = "smart-slot-bottom";
        const sceneSelect = document.createElement("select");
        sceneSelect.className = "slot-scene";
        sceneSelect.setAttribute("aria-label", `Slot ${i + 1} scene`);
        this._populateSmartSceneSelect(sceneSelect, slot.scene_key, whites, palettes, byKey, knownByKey);
        sceneSelect.addEventListener("change", () => {
          slot.scene_key = sceneSelect.value;
          this._clearError();
          this._resetDelete();
          this._updateSmartSwatch();
        });
        bottom.appendChild(sceneSelect);

        card.appendChild(top);
        if (solarHint) card.appendChild(solarHint);
        card.appendChild(bottom);
        container.appendChild(card);
      });

      const addBtn = root.querySelector(".smart-add");
      if (addBtn) addBtn.disabled = this._smartSlots.length >= 24;
      const transInput = root.querySelector(".smart-transition");
      if (transInput && root.activeElement !== transInput && Number.isFinite(this._smartTransition)) {
        transInput.value = String(this._smartTransition);
      }
      this._updateSmartTransitionHint();
      this._updateSmartSwatch(byKey);

      if (targetFocus?.uid) {
        const card = [...container.children].find((c) => Number(c.dataset?.uid) === targetFocus.uid);
        if (card) {
          const primary = targetFocus.selector ? card.querySelector(targetFocus.selector) : null;
          const fallback = targetFocus.fallback ? card.querySelector(targetFocus.fallback) : null;
          const targetEl = (primary && !primary.disabled) ? primary : ((fallback && !fallback.disabled) ? fallback : null);
          if (targetEl && typeof targetEl.focus === "function") {
            targetEl.focus();
          }
        }
      }
    }

    _liveLamps() {
      const states = this._hass?.states || {};
      const entries = this._lights
        .map((id) => ({ id, state: states[id] }))
        .filter((x) => x.state);
      const onLamps = entries.filter((x) => x.state.state === "on").map(({ id, state }) => {
        const rgb = Array.isArray(state.attributes?.rgb_color) ? state.attributes.rgb_color : AMBER;
        const bri = typeof state.attributes?.brightness === "number"
          ? Math.max(1, Math.round((state.attributes.brightness / 255) * 100))
          : null;
        return {
          id,
          name: state.attributes?.friendly_name || id,
          rgb,
          brightness: bri,
        };
      });
      return { total: entries.length, onLamps };
    }

    _updateSavedPreview() {
      const root = this.shadowRoot;
      const { total, onLamps } = this._liveLamps();
      const liveRgbs = onLamps.map((l) => l.rgb);
      const swatchRgbs = (!this._sceneKey || this._replace)
        ? liveRgbs
        : (this._existingRgbs.length ? this._existingRgbs : liveRgbs);
      for (const [name, value] of Object.entries(sceneLook(swatchRgbs))) this._dialog.style.setProperty(name, value);

      const summary = root.querySelector(".live-summary");
      const container = root.querySelector(".live-lamps");
      container.replaceChildren();
      if (!total) {
        summary.textContent = "No lights found in this zone";
        return;
      }
      if (!onLamps.length) {
        summary.textContent = `0 of ${total} lights on`;
        return;
      }
      summary.textContent = `${onLamps.length} of ${total} light${total === 1 ? "" : "s"} currently on`;
      for (const lamp of onLamps) {
        const chip = document.createElement("span");
        chip.className = "lamp-chip";
        const dot = document.createElement("span");
        dot.className = "lamp-dot";
        dot.style.background = `rgb(${shownColour(lamp.rgb).join(", ")})`;
        const label = document.createElement("span");
        label.textContent = lamp.brightness != null ? `${lamp.name} · ${lamp.brightness}%` : lamp.name;
        chip.append(dot, label);
        container.appendChild(chip);
      }
    }

    _snapshot() {
      if (this._mode === "library") {
        return JSON.stringify([
          "library",
          [...this._selectedKeys].sort(),
          [...this._pendingEffectSpeeds.entries()].sort(),
          [...this._pendingCustomSpeeds.entries()].sort(),
          Boolean(this._customEffectEditor),
        ]);
      }
      if (this._mode === "static") {
        return JSON.stringify(["static", this._name, this._staticColour, this._staticColorTemp, this._applyToAllZones]);
      }
      if (this._mode === "dynamic") {
        return JSON.stringify(["dynamic", this._name, this._colours, this._dynamicColorTemp, this._speed, this._applyToAllZones]);
      }
      if (this._mode === "smart") {
        return JSON.stringify(["smart", this._name, this._smartSlots, this._smartTransition, this._applyToAllZones]);
      }
      if (this._mode === "saved") {
        return JSON.stringify(["saved", this._name, this._replace]);
      }
      return "";
    }

    _mayDiscard() {
      if (!this._isDirty()) return true;
      return window.confirm(
        this._mode === "library"
          ? "Discard changes?"
          : "Discard this scene?",
      );
    }

    _renderStatic() {
      const root = this.shadowRoot;
      if (!root) return;
      const { rgb, brightness } = this._staticColour;
      const currentHex = hex(rgb).toLowerCase();
      const shown = shownColour(rgb);
      const shownHex = hex(shown);
      const matchedWhite = QUICK_WHITES.find((w) => w.hex === currentHex);
      if (this._mode === "static" && this._dialog) {
        for (const [name, value] of Object.entries(sceneLook([rgb]))) {
          this._dialog.style.setProperty(name, value);
        }
      }
      const input = root.querySelector(".static-colour-input");
      if (input) input.value = currentHex;
      const swatch = root.querySelector(".static-swatch");
      if (swatch) {
        swatch.style.background = currentHex;
        swatch.style.setProperty("--static-glow", `rgba(${shown.join(", ")}, 0.35)`);
      }
      const labelEl = root.querySelector(".static-label");
      if (labelEl) labelEl.textContent = matchedWhite ? matchedWhite.name : "Custom colour";
      const hexEl = root.querySelector(".static-hex");
      if (hexEl) hexEl.textContent = currentHex.toUpperCase();
      const slider = root.querySelector(".static-brightness");
      if (slider) {
        slider.value = String(brightness);
        slider.style.accentColor = shownHex;
      }
      const valueEl = root.querySelector(".static-brightness-value");
      if (valueEl) valueEl.textContent = `${brightness}%`;
      for (const btn of root.querySelectorAll(".quick-white:not(.ct-preset)")) {
        const active = btn.dataset.hex === currentHex;
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-pressed", String(active));
      }
      this._renderColorTemp({ preview: false });
      this._try();
    }

    _ctReferenceStop() {
      return this._mode === "dynamic" ? (this._colours[0] || defaultStaticColour()) : this._staticColour;
    }

    _activeColorTemp() {
      return this._mode === "dynamic" ? this._dynamicColorTemp : this._staticColorTemp;
    }

    _setActiveColorTemp(value) {
      const next = cloneColorTemp(value);
      if (this._mode === "dynamic") this._dynamicColorTemp = next;
      else this._staticColorTemp = next;
    }

    _renderColorTemp({ preview = false } = {}) {
      const root = this.shadowRoot;
      if (!root) return;
      const ct = this._activeColorTemp();
      const isCustom = Boolean(ct);
      for (const pill of root.querySelectorAll(".ct-mode-pill")) {
        const active = pill.dataset.ctMode === (isCustom ? "custom" : "auto");
        pill.classList.toggle("active", active);
        pill.setAttribute("aria-pressed", String(active));
      }
      const ref = this._ctReferenceStop();
      const autoK = nearestPlanckianKelvin(ref.rgb, ref.xy);
      const autoNote = root.querySelector(".ct-auto-note");
      if (autoNote) autoNote.hidden = isCustom;
      const autoDot = root.querySelector(".ct-auto-dot");
      if (autoDot) autoDot.style.background = hex(kelvinToRgb(autoK));
      const autoText = root.querySelector(".ct-auto-text");
      if (autoText) autoText.textContent = `Auto: ~${autoK} K`;

      const controls = root.querySelector(".ct-controls");
      if (controls) controls.hidden = !isCustom;
      if (isCustom) {
        const ctHex = hex(kelvinToRgb(ct.kelvin));
        const minK = Math.min(CT_MIN_KELVIN, ct.kelvin);
        const maxK = Math.max(CT_MAX_KELVIN, ct.kelvin);
        const slider = root.querySelector(".ct-kelvin");
        if (slider) {
          slider.min = String(minK);
          slider.max = String(maxK);
          slider.value = String(ct.kelvin);
          slider.style.setProperty("--ct-thumb", ctHex);
          const pct = (k) => `${(((k - minK) / Math.max(1, maxK - minK)) * 100).toFixed(1)}%`;
          slider.style.background = minK === CT_MIN_KELVIN && maxK === CT_MAX_KELVIN
            ? ""
            : `linear-gradient(to right, #ff7b1c 0%, #ff9933 ${pct(2000)}, #ffc987 ${pct(2990)}, #fff3e0 ${pct(3980)}, #ffffff ${pct(4790)}, #d4e8ff ${pct(5690)}, #a6d1ff ${pct(6500)}, #80bfff 100%)`;
        }
        const scaleMin = root.querySelector(".ct-scale-min");
        if (scaleMin) scaleMin.textContent = `Warm · ${minK} K`;
        const scaleMax = root.querySelector(".ct-scale-max");
        if (scaleMax) scaleMax.textContent = `${maxK} K · Cool`;
        const kDot = root.querySelector(".ct-kelvin-dot");
        if (kDot) kDot.style.background = ctHex;
        const kVal = root.querySelector(".ct-kelvin-value");
        if (kVal) kVal.textContent = `${ct.kelvin} K`;
        for (const btn of root.querySelectorAll(".ct-preset")) {
          const active = Math.abs(Number(btn.dataset.kelvin) - ct.kelvin) <= 25;
          btn.classList.toggle("active", active);
          btn.setAttribute("aria-pressed", String(active));
        }
        const briSlider = root.querySelector(".ct-brightness");
        if (briSlider) {
          briSlider.value = String(ct.brightness);
          briSlider.style.accentColor = ctHex;
        }
        const briVal = root.querySelector(".ct-brightness-value");
        if (briVal) briVal.textContent = `${ct.brightness}%`;
      }
      if (preview) this._try();
    }

    _rows() {
      const container = this.shadowRoot.querySelector(".colours");
      container.replaceChildren();
      this._colours.forEach((colour, i) => {
        const row = document.createElement("div");
        row.className = "row";
        row.innerHTML = `<input type="color"><input type="range" min="1" max="100" step="1"><span class="value"></span>
          <button type="button" class="remove"><ha-icon icon="mdi:close"></ha-icon></button>`;
        const [picker, slider] = row.querySelectorAll("input");
        picker.value = hex(colour.rgb);
        picker.setAttribute("aria-label", `Colour ${i + 1}`);
        picker.addEventListener("input", () => {
          colour.rgb = rgbOf(picker.value);
          delete colour.xy;
          this._clearError();
          this._resetDelete();
          this._showValues();
        });
        slider.setAttribute("aria-label", `Brightness of colour ${i + 1}`);
        slider.addEventListener("input", () => {
          colour.brightness = Number(slider.value);
          this._clearError();
          this._resetDelete();
          this._showValues();
        });
        const remove = row.querySelector(".remove");
        remove.setAttribute("aria-label", `Remove colour ${i + 1}`);
        remove.hidden = this._colours.length <= 2;
        onActivate(remove, () => {
          if (this._colours.length <= 2) return;
          this._colours.splice(i, 1);
          this._clearError();
          this._resetDelete();
          this._rows();
        });
        container.appendChild(row);
      });
      this.shadowRoot.querySelector(".more").hidden = this._colours.length >= 9;
      const countEl = this.shadowRoot.querySelector(".palette-count");
      if (countEl) countEl.textContent = `${this._colours.length} of 9`;
      if (this._mode === "dynamic") this._showValues();
    }

    _showValues() {
      const root = this.shadowRoot;
      if (this._mode === "dynamic" && this._dialog) {
        for (const [name, value] of Object.entries(sceneLook(this._colours.map((c) => c.rgb)))) {
          this._dialog.style.setProperty(name, value);
        }
      }
      root.querySelectorAll(".colours .row").forEach((row, i) => {
        const { rgb, brightness } = this._colours[i];
        const slider = row.querySelector('input[type="range"]');
        slider.value = brightness;
        slider.style.accentColor = hex(shownColour(rgb));
        row.querySelector(".value").textContent = `${brightness}%`;
      });
      const top = Math.max(...this._colours.map((c) => c.brightness));
      const all = root.querySelector(".all");
      if (!this._scaling) all.value = top;
      root.querySelector(".all-value").textContent = `${this._scaling ? all.value : top}%`;
      root.querySelector(".speed").value = String(this._speed);
      root.querySelector(".speed-value").textContent = `${Math.round(this._speed * 100)}%`;
      this._renderColorTemp({ preview: false });
      this._try();
    }

    _serializeColors() {
      if (this._mode === "static") return [cloneColourStop(this._staticColour)];
      return this._colours.map(cloneColourStop);
    }

    _serializeColorTemp() {
      return cloneColorTemp(this._activeColorTemp());
    }

    _try() {
      clearTimeout(this._trial);
      if ((this._mode !== "static" && this._mode !== "dynamic") || !this._trying || this._sending) {
        if (!this._trying) this._tried = null;
        return;
      }
      const colors = this._serializeColors();
      const color_temperature = this._serializeColorTemp();
      const key = JSON.stringify([colors, color_temperature]);
      if (key === this._tried) return;
      this._trial = setTimeout(() => {
        this._tried = key;
        this._previewed = true;
        this._hass.callWS({
          type: `${DOMAIN}/preview_palette`,
          zone_id: this._zoneId,
          colors,
          color_temperature,
        })
          .catch((err) => toast(`Couldn't try the colours on the lights: ${errText(err)}`));
      }, 300);
    }

    _save() {
      if (this._mode === "library") {
        this._saveLibrary();
        return;
      }
      const name = String(this._name || "").trim();
      if (!name || Array.from(name).length > 50) {
        this.shadowRoot.querySelector(".error").textContent = name
          ? "Keep the name to 50 characters."
          : "Give it a name.";
        return;
      }
      if (this._mode === "smart") {
        if (this._smartSlots.length < 2 || this._smartSlots.length > 24) {
          this.shadowRoot.querySelector(".error").textContent = "Use 2 to 24 slots.";
          return;
        }
        if (!this._smartSlots.some((s) => s.kind === "time")) {
          this.shadowRoot.querySelector(".error").textContent = "Add at least one slot at a set time.";
          return;
        }
        if (this._smartSlots.some((s) => s.kind === "time" && !isValidFixedSlotTime(s))) {
          this.shadowRoot.querySelector(".error").textContent = "Every timed slot needs a valid time.";
          return;
        }
        if (this._sortFixedSmartSlots()) {
          this._renderSmart(false);
        }
        const seenTimes = new Set();
        const seenSolar = new Set();
        const knownScenes = this._allKnownSceneMap();
        const serializedSlots = [];
        for (let idx = 0; idx < this._smartSlots.length; idx++) {
          const slot = this._smartSlots[idx];
          if (!slot.scene_key) {
            this.shadowRoot.querySelector(".error").textContent = "Choose a scene for every slot.";
            return;
          }
          const knownScene = knownScenes.get(slot.scene_key);
          if (knownScene && knownScene.kind !== "standard" && knownScene.kind !== "palette") {
            this.shadowRoot.querySelector(".error").textContent =
              `Slot ${idx + 1}: "${knownScene.name || slot.scene_key}" can't be used in a 24hr scene. Pick a static or dynamic scene.`;
            return;
          }
          if (slot.kind === "time") {
            const mins = slot.hour * 60 + slot.minute;
            if (seenTimes.has(mins)) {
              this.shadowRoot.querySelector(".error").textContent = `Two slots start at ${formatSlotTime(slot.hour, slot.minute)}.`;
              return;
            }
            seenTimes.add(mins);
            serializedSlots.push({
              kind: "time",
              scene_key: slot.scene_key,
              hour: slot.hour,
              minute: slot.minute,
            });
          } else {
            if (!Number.isInteger(slot.offset_minutes) || slot.offset_minutes < -720 || slot.offset_minutes > 720) {
              this.shadowRoot.querySelector(".error").textContent = "Offset must be −720 to 720 minutes.";
              return;
            }
            const solarKey = `${slot.kind}:${slot.offset_minutes}`;
            if (seenSolar.has(solarKey)) {
              this.shadowRoot.querySelector(".error").textContent =
                `Two slots start at ${formatSolarOffset(slot.kind, slot.offset_minutes)}.`;
              return;
            }
            seenSolar.add(solarKey);
            serializedSlots.push({
              kind: slot.kind,
              scene_key: slot.scene_key,
              offset_minutes: slot.offset_minutes,
            });
          }
        }
        const transition = this._smartTransition;
        if (!Number.isInteger(transition) || transition < 0 || transition > 1800) {
          this.shadowRoot.querySelector(".error").textContent = "Fade must be 0–1800 s.";
          return;
        }
        const minGap = smartFixedMinGapSeconds(serializedSlots);
        if (minGap != null && transition >= minGap) {
          this.shadowRoot.querySelector(".error").textContent = `Fade must be under ${minGap} s (max ${Math.max(0, minGap - 1)} s).`;
          return;
        }
        const message = {
          type: `${DOMAIN}/save_smart_scene`,
          zone_id: this._zoneId,
          ...(this._smartKey ? { scene_key: this._smartKey } : {}),
          name,
          slots: serializedSlots,
          transition,
          apply_to_all_zones: Boolean(this._applyToAllZones),
        };
        this._send(message);
        return;
      }
      if (this._mode === "saved") {
        const message = { type: `${DOMAIN}/save_captured_scene`, zone_id: this._zoneId, name };
        if (this._sceneKey) {
          message.scene_key = this._sceneKey;
          message.replace = Boolean(this._replace);
        }
        this._send(message);
        return;
      }
      const colors = this._serializeColors();
      const message = {
        type: `${DOMAIN}/save_palette`,
        zone_id: this._zoneId,
        name,
        colors,
        color_temperature: this._serializeColorTemp(),
        speed: this._mode === "static" ? DEFAULT_SPEED : this._speed,
        apply_to_all_zones: Boolean(this._applyToAllZones),
      };
      if (this._paletteId) message.palette_id = this._paletteId;
      this._send(message);
    }

    async _activateSavedPalette(paletteId, name) {
      let entityId = this._paletteId ? this._sceneEntityId : null;
      if (!entityId && paletteId) {
        const synced = await waitForZoneScene(this._zoneId, paletteId, 1500);
        entityId = synced?.scene_entity_id || null;
      }
      try {
        if (entityId) {
          await this._hass.callService("scene", "turn_on", {}, { entity_id: entityId });
        } else if (this._selectEntityId) {
          await this._hass.callService("select", "select_option", { option: name }, { entity_id: this._selectEntityId });
        }
      } catch (err) {
        toast(`Saved, but couldn't start the scene: ${errText(err)}`);
      }
    }

    async _saveLibrary() {
      if (this._sending) return;
      if (this._libraryStatus === "loading") {
        this.shadowRoot.querySelector(".error").textContent = "Still loading…";
        return;
      }
      if (this._libraryStatus !== "ready") {
        this.shadowRoot.querySelector(".error").textContent = "Couldn't load scenes. Try again.";
        return;
      }
      if (this._customEffectEditor) {
        if (!window.confirm("Save room scenes and discard the open custom effect?")) return;
        await this._closeCustomEffectEditor({ restore: true });
      }
      if (!this._isLibraryDirty()) {
        this._dialog.close();
        return;
      }
      this._sending = true;
      this._clearError();
      const buttons = this.shadowRoot.querySelectorAll(".save, .cancel, .tab");
      for (const b of buttons) b.disabled = true;
      let reloadOnUnknown = false;
      try {
        const before = [...this._initialLibraryKeys].sort();
        const after = [...this._selectedKeys].sort();
        const keysChanged = before.length !== after.length || before.some((k, i) => k !== after[i]);
        if (keysChanged) {
          const libraryOrder = this._libraryScenes.map((s) => s.key);
          const scenes = libraryOrder.filter((k) => this._selectedKeys.has(k));
          try {
            await this._hass.callWS({ type: `${DOMAIN}/set_zone_scenes`, zone_id: this._zoneId, scenes });
          } catch (err) {
            if (err?.code === "unknown_scene") reloadOnUnknown = true;
            throw err;
          }
          this._initialLibraryKeys = new Set(this._selectedKeys);
        }
        const activeNow = activeZoneScene(this._hass, this._zoneId, this._selectEntityId);
        for (const [effectKey, speed] of [...this._pendingEffectSpeeds.entries()]) {
          if (!this._selectedKeys.has(effectKey)) {
            this._pendingEffectSpeeds.delete(effectKey);
            continue;
          }
          await this._hass.callWS({
            type: `${DOMAIN}/save_effect_settings`,
            zone_id: this._zoneId,
            effect_key: effectKey,
            speed,
            apply: Boolean(this._hasLights && activeNow?.key === effectKey),
          });
          this._pendingEffectSpeeds.delete(effectKey);
        }
        for (const [effectKey, speed] of [...this._pendingCustomSpeeds.entries()]) {
          const scene = this._libraryScenes.find((s) => s.key === effectKey && s.kind === "effect" && s.source === "custom");
          if (!scene) {
            this._pendingCustomSpeeds.delete(effectKey);
            continue;
          }
          const ct = colorTempFromScene(scene);
          const colorPayload = ct
            ? { kelvin: Math.min(CT_MAX_KELVIN, Math.max(CT_MIN_KELVIN, Math.round(ct.kelvin))) }
            : (Array.isArray(scene.xy_colors?.[0]) && scene.xy_colors[0].length === 2
              ? { xy: [scene.xy_colors[0][0], scene.xy_colors[0][1]] }
              : { rgb: scene.rgb_colors?.[0] || [255, 170, 90] });
          const brightness = Math.min(100, Math.max(1, Math.round(Number(scene.brightness?.[0]) || 100)));
          await this._hass.callWS({
            type: `${DOMAIN}/save_custom_effect`,
            zone_id: this._zoneId,
            effect_key: effectKey,
            base: this._effectSceneBase(scene),
            name: scene.name || effectKey,
            brightness,
            speed,
            ...colorPayload,
          });
          this._pendingCustomSpeeds.delete(effectKey);
        }
        this._saved = true;
        this._dialog.close();
      } catch (err) {
        this.shadowRoot.querySelector(".error").textContent = editorErrorText(err);
        if (reloadOnUnknown) this._loadLibrary();
      } finally {
        this._sending = false;
        for (const b of buttons) b.disabled = false;
      }
    }

    async _send(message) {
      if (this._sending) return;
      this._sending = true;
      this._clearError();
      clearTimeout(this._trial);
      const buttons = this.shadowRoot.querySelectorAll(
        ".save, .delete, .cancel, .tab, .new-kind-bar .split-pill, .library-selected-chip, .static-colour-input, .static-brightness, .quick-white, .ct-mode-pill, .ct-kelvin, .ct-brightness, .copy-scene, .smart-add, .smart-library-retry, .smart-templates .chip, .smart-transition, .smart-slots input, .smart-slots select, .smart-slots button, .apply-all input",
      );
      for (const b of buttons) b.disabled = true;
      let sentOk = false;
      try {
        if (message.type === `${DOMAIN}/save_captured_scene` && this._endingPreview) {
          await this._endingPreview;
        }
        const result = await this._hass.callWS(message);
        if (message.type === `${DOMAIN}/save_palette`) {
          this._saved = true;
          if (this._previewed) {
            this._previewed = false;
            await this._hass.callWS({ type: `${DOMAIN}/end_preview`, zone_id: this._zoneId, restore: false }).catch(() => {});
          }
          if (this._trying) {
            await this._activateSavedPalette(result?.palette_id || this._paletteId, message.name);
          }
        } else if (
          message.type === `${DOMAIN}/save_smart_scene`
          || message.type === `${DOMAIN}/save_captured_scene`
          || message.type === `${DOMAIN}/set_zone_scenes`
        ) {
          this._saved = true;
        }
        this._dialog.close();
        sentOk = true;
      } catch (err) {
        this._resetDelete();
        this.shadowRoot.querySelector(".error").textContent = editorErrorText(err);
        if (message.type === `${DOMAIN}/set_zone_scenes` && err?.code === "unknown_scene") {
          this._loadLibrary();
        }
      } finally {
        this._sending = false;
        for (const b of buttons) b.disabled = false;
        if (this._mode === "smart") this._renderSmart(false);
        if (!sentOk && !this.shadowRoot.activeElement) {
          const saveBtn = this.shadowRoot.querySelector(".save");
          if (saveBtn && !saveBtn.disabled && typeof saveBtn.focus === "function") {
            saveBtn.focus();
          }
        }
      }
    }
  }

  // ---- Light card, for any dashboard ---------------------------------------

  class ZhaScenesLightCard extends ZhaScenesCard {
    setConfig(config) {
      if (!config?.zone_id && !config?.entity) {
        throw new Error("Choose a ZHA Scenes zone or light entity");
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

    async _build() {
      if (!this._hass || !this._config) return;
      const token = (this._token = {});
      const setup = await loadSetup(this._hass, this._tries > 0).catch(() => null);
      if (token !== this._token) return;
      const zone = setup && findZone(setup, this._config);
      if (!zone) {
        const note = document.createElement("ha-card");
        note.style.padding = "16px";
        note.textContent = setup ? "ZHA Scenes zone not found." : "ZHA Scenes isn't set up.";
        this.replaceChildren(note);
        if (++this._tries < CARD_TRIES) {
          this._retryTimer = setTimeout(() => {
            if (token !== this._token) return;
            this._token = null;
            this._build();
          }, CARD_RETRY_S * 1000);
        }
        return;
      }
      const block = zoneBlock(zone, areaCounts(setup.zones));
      this._inner = document.createElement("zha-scenes-rooms");
      this._inner.setConfig({
        type: "custom:zha-scenes-rooms",
        rooms: [block],
        toolbar: false,
        layout_key: `zha_scenes_card:${block.id}`,
      });
      this._inner.hass = this._hass;
      this.replaceChildren(this._inner);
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
      return document.createElement("zha-scenes-light-card-editor");
    }
  }

  class ZhaScenesLightCardEditor extends HTMLElement {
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

  window.__zhaScenesStrategy = ZhaScenesStrategy;
  for (const [tag, cls] of [
    ["ll-strategy-dashboard-zha-scenes", ZhaScenesStrategy],
    ["zha-scenes-light-card", ZhaScenesLightCard],
    ["zha-scenes-light-card-editor", ZhaScenesLightCardEditor],
    ["zha-scenes-light-bar", ZhaScenesLightBar],
    ["zha-scenes-scene-tile", ZhaScenesSceneTile],
    ["zha-scenes-rooms", ZhaScenesRooms],
    ["zha-scenes-automations", ZhaScenesAutomations],
    ["zha-scenes-scene-editor", ZhaScenesSceneEditor],
  ]) {
    if (!customElements.get(tag)) customElements.define(tag, cls);
  }
  window.customCards = window.customCards || [];
  if (!window.customCards.some((c) => c.type === "zha-scenes-light-card")) {
    window.customCards.push({
      type: "zha-scenes-light-card",
      name: "ZHA Scenes light",
      description: "One room: on/off, brightness and scenes.",
      preview: true,
    });
  }
  if (!window.customCards.some((c) => c.type === "zha-scenes-automations")) {
    window.customCards.push({
      type: "zha-scenes-automations",
      name: "ZHA Scenes automations",
      description: "Your automations and scripts, with their timers and helpers.",
      preview: true,
    });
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
      setup = await loadSetup(hass).catch(() => null);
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
      const urlPath = taken ? "zha-scenes-lights" : "lights";
      await hass.callWS({
        type: "lovelace/dashboards/create", url_path: urlPath, allow_single_word: true, mode: "storage",
        title: "Lights", icon: "mdi:lightbulb-group", show_in_sidebar: true, require_admin: false,
      });
      await hass.callWS({ type: "lovelace/config/save", url_path: urlPath, config: { strategy: { type: STRATEGY } } });
    } catch (err) {
      hass.callWS({ type: `${DOMAIN}/claim_dashboard`, release: true }).catch(() => {});
    }
  }

  if (!window.zhaScenesAddingDashboard) {
    window.zhaScenesAddingDashboard = true;
    addDashboard();
  }
})();
