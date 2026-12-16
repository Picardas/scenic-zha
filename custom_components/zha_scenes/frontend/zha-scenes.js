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

  function shownColour(rgb) {
    if (!Array.isArray(rgb)) return AMBER;
    const [r, g, b] = rgb;
    let v = Math.max(r, g, b);
    const c = v - Math.min(r, g, b);
    const sector = c && (v === r ? (g - b) / c : v === g ? 2 + (b - r) / c : 4 + (r - g) / c);
    const h = 60 * (sector < 0 ? sector + 6 : sector);
    let s = v && c / v;
    if (s < 0.1) v = 225;
    else if (s < 0.4) s = 0.4;
    const channel = (n) => {
      const k = (n + h / 60) % 6;
      return Math.round(v - v * s * Math.max(Math.min(k, 4 - k, 1), 0));
    };
    return [channel(5), channel(3), channel(1)];
  }

  const average = (rgbs) => [0, 1, 2].map((i) => rgbs.reduce((sum, c) => sum + c[i], 0) / rgbs.length);

  // The colour of these lights (their average), as shown.
  function lightsColour(states) {
    const rgbs = states.map((s) => s.attributes?.rgb_color).filter(Array.isArray);
    return shownColour(rgbs.length ? average(rgbs) : null);
  }

  // How a scene tile looks, from its scene's colours (as shown): a tint that
  // runs through them, a fill for while it's on, a swatch, and the ink that
  // reads on the fill and swatch (white on dark ones).
  function sceneLook(rgbs) {
    const colours = (rgbs?.length ? rgbs : [null]).map(shownColour);
    if (colours.length === 1) colours.push(colours[0]);
    const last = colours.length - 1;
    const stops = (alpha, upTo) =>
      colours.map((c, i) => `rgba(${c}, ${alpha(i / last).toFixed(2)}) ${Math.round((i / last) * upTo)}%`).join(", ");
    const luminance = average(colours).reduce((sum, c, i) => sum + [0.2126, 0.7152, 0.0722][i] * (c / 255) ** 2.2, 0);
    return {
      "--tint": `linear-gradient(115deg, ${stops((f) => 0.32 - 0.28 * f, 85)})`,
      "--fill": `linear-gradient(115deg, ${stops((f) => 1 - 0.25 * f, 100)})`,
      "--swatch": `radial-gradient(circle at 35% 30%, rgba(255, 255, 255, 0.55), transparent 60%),
        conic-gradient(from 200deg, ${[...colours, colours[0]].map((c) => `rgb(${c})`).join(", ")})`,
      "--ink": luminance < 0.18 ? "#fff" : "rgba(0, 0, 0, 0.87)",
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
      ...(hasMembers ? { member_entities: lampIds } : {}),
      name: display.name,
      icon: display.icon,
      expandable: true,
      heading: true,
      ...(zone.dynamic_switch_entity_id ? { dynamic_switch: zone.dynamic_switch_entity_id } : {}),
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
              content: "No ZHA Scenes zones configured yet. Add a zone in **Settings → Devices & services → ZHA Scenes**.",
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
      background: linear-gradient(to right, rgb(var(--fill)) var(--pct), rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.12) var(--pct)); }
    input[type="range"]::-moz-range-track { height: 12px; border-radius: 6px; background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.12); }
    input[type="range"]::-moz-range-progress { height: 12px; border-radius: 6px; background: rgb(var(--fill)); }
    input[type="range"]::-webkit-slider-thumb { -webkit-appearance: none; width: 20px; height: 20px; margin-top: -4px; border-radius: 50%;
      background: #fff; box-shadow: 0 1px 3px rgba(0, 0, 0, 0.35); }
    input[type="range"]::-moz-range-thumb { width: 20px; height: 20px; border: none; border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0, 0, 0, 0.35); }`;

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
      return [...new Set([this._config.entity, ...(this._members || []), this._config.dynamic_switch].filter(Boolean))];
    }

    set expanded(open) {
      this._open = open;
      if (!this._el) return;
      this._el.card.classList.toggle("collapsed", !open);
      this._el.card.setAttribute("aria-expanded", String(open));
    }

    _render() {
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
          ha-card.on .light { background: rgba(var(--light-rgb), 0.25); color: rgb(var(--light-rgb)); }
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
        </style>
        <ha-card class="${this._config.heading ? "heading" : ""} ${sub ? "sub" : ""}" role="button" tabindex="0">
          <div class="circle light"${expandable ? ` role="button" tabindex="0"` : ""}><ha-icon></ha-icon></div>
          <div class="text">
            <div class="name"><span></span>${expandable ? `<ha-icon class="chev" icon="mdi:chevron-down"></ha-icon>` : ""}</div>
            <div class="state"></div>
          </div>
          <input type="range" min="1" max="100" step="1">
          ${hasDynamic ? `<div class="circle dynamic" role="button" tabindex="0"><ha-icon icon="mdi:animation-play-outline"></ha-icon></div>` : ""}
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
      card.title = `${expandable ? `Tap to show or hide ${this._single ? "its" : "the room's"} scenes` : `Tap to switch ${which}`}, hold for light controls`;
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
          const pct = Number(slider.value);
          const minBri = this._config.has_signify ? 2 : 1;
          const brightness = pct === 1 && this._config.has_signify
            ? 2
            : Math.max(minBri, Math.min(255, Math.round((pct / 100) * 255)));
          this._hass.callService("light", "turn_on", { brightness }, { entity_id: this._config.entity });
          clearTimeout(this._dragged?.timer);
          const seen = new Map(this._lightIds().map((id) => [id, this._hass.states[id]]));
          this._dragged = {
            pct,
            seen,
            timer: setTimeout(() => { this._dragged = null; this._update(); }, PENDING_MS),
          };
          this._dragging = null;
          this._update();
        });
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
      clearTimeout(this._dragged?.timer);
      this._dragged = null;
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
      this._settle();
      clearTimeout(this._dragged?.timer);
      this._dragged = null;
    }

    _update() {
      if (!this._el || !this._hass) return;
      const { card, icon, name, state, slider, dynamic, dynamicIcon } = this._el;
      const { entityState, memberStates, useGroupCounts, onMembers, unavailable, actualOn } = this._snapshot();
      const lightIds = this._lightIds();

      let brightnessVals = onMembers.map((s) => s.attributes?.brightness).filter((b) => typeof b === "number");
      if (!brightnessVals.length && entityState?.state === "on" && typeof entityState.attributes?.brightness === "number") {
        brightnessVals = [entityState.attributes.brightness];
      }
      const pct = brightnessVals.length
        ? Math.max(1, Math.round((brightnessVals.reduce((a, b) => a + b, 0) / brightnessVals.length / 255) * 100))
        : 0;

      const reported = this._pending && lightIds.some((id) => this._hass.states[id] !== this._pending.seen.get(id));
      if (reported && this._pending.on === actualOn) this._settle();
      const pending = this._pending;

      if (this._dragged && lightIds.some((id) => this._hass.states[id] !== this._dragged.seen.get(id))) {
        clearTimeout(this._dragged.timer);
        this._dragged = null;
      }
      const dragged = pending ? null : this._dragging ?? this._dragged?.pct;

      const shownOn = pending ? pending.on : actualOn || dragged != null;
      card.classList.toggle("on", shownOn);
      card.classList.toggle("unavailable", unavailable);
      card.classList.toggle("dragging-pct", dragged != null);

      const rgb = entityState?.state === "on" && Array.isArray(entityState.attributes?.rgb_color)
        ? shownColour(entityState.attributes.rgb_color)
        : lightsColour(onMembers);
      card.style.setProperty("--light-rgb", rgb.join(", "));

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
        const dynState = this._hass.states[this._config.dynamic_switch];
        const dynOn = dynState?.state === "on";
        const dynUnavailable = !dynState || dynState.state === "unavailable";
        dynamic.classList.toggle("on", dynOn);
        dynamic.classList.toggle("unavailable", dynUnavailable);
        dynamic.setAttribute("aria-pressed", String(dynOn));
        dynamic.setAttribute("aria-label", `Dynamic playback ${dynOn ? "on" : "off"}`);
        dynamic.title = dynOn
          ? "Dynamic playback is on. Tap to stop."
          : "Dynamic playback is off. Tap to start.";
        dynamicIcon.setAttribute("icon", dynOn ? "mdi:animation-play" : "mdi:animation-play-outline");
      }
    }
  }

  // ---- Scene tile ----------------------------------------------------------

  // The tile last tapped per zone_id, shown optimistically until the select
  // entity reports it or PENDING_MS elapses.
  const pickedTiles = new Map();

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
          .text { max-width: 100%; }
          .name, .now { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .name { font-size: 12px; font-weight: 500; line-height: 16px; color: var(--primary-text-color); }
          .now { font-size: 11px; line-height: 14px; color: var(--secondary-text-color); }
          .now:empty { display: none; }
          .check { display: none; position: absolute; top: 6px; right: 6px; --mdc-icon-size: 18px; }
          ha-card.on { background: var(--fill), var(--card-bg); }
          ha-card.on .circle { background: rgba(255, 255, 255, 0.3); }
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
          last._settle();
          last._update();
        }
        this._pickedKey = key;
        pickedTiles.set(key, this);
        clearTimeout(this._picked);
        this._picked = setTimeout(() => { this._settle(); this._update(); }, PENDING_MS);
        this._update();
      });
    }

    _settle() {
      clearTimeout(this._picked);
      this._picked = null;
      if (this._pickedKey && pickedTiles.get(this._pickedKey) === this) pickedTiles.delete(this._pickedKey);
    }

    disconnectedCallback() {
      this._settle();
    }

    _update() {
      if (!this._card) return;
      const rgbs = this.sceneColours();
      const colourKey = JSON.stringify(rgbs || null);
      if (colourKey !== this._colours) {
        this._colours = colourKey;
        for (const [name, value] of Object.entries(sceneLook(rgbs))) this._card.style.setProperty(name, value);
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
  const shared = { data: null, cards: new Set(), connection: null, onReady: null, unsub: null, generation: 0, retry: null };

  function watchShared(hass, card) {
    shared.cards.add(card);
    if (shared.data) card._sharedChanged();
    if (shared.connection === hass.connection) return;
    if (shared.connection && shared.onReady) shared.connection.removeEventListener?.("ready", shared.onReady);
    if (shared.unsub) { Promise.resolve().then(shared.unsub).catch(() => {}); shared.unsub = null; }
    shared.connection = hass.connection;
    shared.onReady = () => { shared.unsub = null; subscribeShared(hass.connection); };
    subscribeShared(hass.connection);
    hass.connection.addEventListener?.("ready", shared.onReady);
  }

  function subscribeShared(connection, tries = 0) {
    clearTimeout(shared.retry);
    const generation = ++shared.generation;
    const current = () => generation === shared.generation;
    connection.subscribeMessage((data) => {
      if (!current()) return;
      shared.data = data;
      for (const c of shared.cards) c._sharedChanged();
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
    const changed = () => { for (const c of shared.cards) c._sharedChanged(); };
    if (shared.data) {
      apply(shared.data);
      changed();
    }
    hass.callWS({ type: `${DOMAIN}/${type}`, ...message }).catch((err) => {
      if (before && shared.data === before.current) {
        shared.data = before.data;
        changed();
      }
      toast(`Couldn't save that: ${err?.message || err?.code || err}`);
    });
  }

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

  // ---- Scene sets ----------------------------------------------------------

  function sceneOrder(all, saved, fallback) {
    const s = saved || fallback || { order: [], hidden: [] };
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

  class SceneSet {
    constructor(holder, configs, { save, edit, editor = null, hint, resetTitle, more }) {
      this.holder = holder;
      this.save = save;
      // Extension seam for Wave 2 scene editor (null disables add/edit buttons).
      this.editor = editor;
      this.editing = false;
      this.more = Boolean(more);
      this.expanded = false;
      this.grid = document.createElement("div");
      this.grid.className = "scenes";
      this.tiles = [];
      this.grid.innerHTML = `${editor
        ? `<button class="add" title="Make a scene of your own"><ha-icon icon="mdi:plus"></ha-icon><span>New scene</span></button>` : ""}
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
          ${edit ? `<button class="edit" title="Put the scenes in another order or hide some"><ha-icon></ha-icon><span></span></button>` : ""}
        </div>`);
      this.grid.querySelector(".hint").textContent = hint
        || (editor
          ? "Drag the scenes into the order you want (those after More are behind it); the eye shows or hides one, the pencil changes or copies one."
          : "Drag the scenes into the order you want (those after More are behind it); the eye shows or hides one.");
      const reset = this.grid.querySelector(".reset");
      reset.title = resetTitle || "Back to the default order, with every scene shown";
      onActivate(reset, () => save(null));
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

    _add(config) {
      const cell = document.createElement("div");
      const card = this.holder._card(config);
      const tile = { id: card.scene.id, cell, card, config };
      cell.className = "cell";
      cell.dataset.id = tile.id;
      cell.innerHTML = `<button class="eye"><ha-icon></ha-icon></button>${this.editor && card.scene.kind !== "smart"
        ? `<button class="pen"><ha-icon icon="mdi:pencil-outline"></ha-icon></button>` : ""}`;
      cell.prepend(card);
      const eye = cell.querySelector(".eye");
      onActivate(eye, () => {
        const { order, hidden } = this.scenes;
        const nextHidden = hidden.includes(tile.id) ? hidden.filter((s) => s !== tile.id) : [...hidden, tile.id];
        this.save({ order, hidden: nextHidden, ...(this.scenes.more ? { more: this.scenes.more } : {}) });
        eye.focus();
      });
      const pen = cell.querySelector(".pen");
      if (pen) onActivate(pen, () => this.editor(tile.config));
      this._end.before(cell);
      this.tiles.push(tile);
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
        const eye = cell.querySelector(".eye");
        eye.title = `${off ? "Show" : "Hide"} ${card.scene.name}`;
        eye.setAttribute("aria-label", `${off ? "Show" : "Hide"} ${card.scene.name}`);
        eye.setAttribute("aria-pressed", String(!off));
        eye.querySelector("ha-icon").setAttribute("icon", off ? "mdi:eye-off-outline" : "mdi:eye-outline");
        const pen = cell.querySelector(".pen");
        if (pen) pen.title = `Edit ${card.scene.name}`;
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
        ? "Scenes after More are behind it: drag one in front to show it straight away"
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
        if (r.sub?.length || r.scenes?.length) {
          this._unbuilt.set(r.id, () => {
            const body = el.querySelector(".body");
            if (r.sub?.length) {
              const drawer = document.createElement("div");
              drawer.className = "sub-lights";
              for (const sub of r.sub) drawer.appendChild(this._card(sub));
              body.appendChild(drawer);
            }
            if (r.scenes?.length) this._sceneSet(r.id, r.scenes, body);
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

    _sceneSet(zoneId, configs, container) {
      const set = new SceneSet(this, configs, {
        save: (scenes) => setScenes(this._hass, zoneId, scenes),
        edit: () => {
          this._editing = this._editing === zoneId ? null : zoneId;
          this._arrange();
        },
        editor: null,
        more: true,
      });
      set.key = zoneId;
      container.appendChild(set.grid);
      this._sets.set(zoneId, set);
    }

    _sharedChanged() {
      this._arrange();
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
        const labels = { zone_id: "Zone", entity: "Light entity" };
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
  ]) {
    if (!customElements.get(tag)) customElements.define(tag, cls);
  }
  window.customCards = window.customCards || [];
  if (!window.customCards.some((c) => c.type === "zha-scenes-light-card")) {
    window.customCards.push({
      type: "zha-scenes-light-card",
      name: "ZHA Scenes light",
      description: "A ZHA Scenes zone as on the Lights dashboard: toggle, dim, dynamic playback, and scenes.",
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
