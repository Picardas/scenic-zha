import { sceneBri, sceneColours, sceneLook } from "./colors.js";
import { DOMAIN, PENDING_MS } from "./constants.js";
import { decodedSceneImages, sceneImageUrl } from "./images.js";
import { isDeliveryError, isLightOffline, isStateUnavailable, markLightUnresponsive } from "./offline.js";
import { pickedTiles, sceneTiles, shared } from "./state.js";
import { ScenicZhaCard, catchToast, refreshBars } from "./store.js";
import { TACTILE_CSS } from "./ui.js";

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

export { ScenicZhaSceneTile };
