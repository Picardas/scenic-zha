import { CT_MAX_KELVIN, CT_MIN_KELVIN, cloneColorTemp, colorTempFromScene, hex, kelvinToRgb, rgbOf, shiftHue } from "./colors.js";
import { DOMAIN, mk } from "./constants.js";
import { DEFAULT_SMART_TRANSITION, DEFAULT_SPEED, DYNAMIC_SPEED_STEPS, cloneColourStop, defaultDynamicStops, defaultSmartSlots, defaultStaticColour, dynamicSpeedFromStep, effectColourPayload, effectSpeedRange, filterEffectPresets, formatSlotTime, indexLibraryEffects, isBuiltinScene, isEffectPresetActive, isValidFixedSlotTime, nearestDynamicSpeedStep, normalizeSmartSlot, paletteStopsFromScene, parseSlotTime, sliderPctToSpeed, smartFixedMinGapSeconds, smartSlotsFromScene, sortSmartSlots, speedToSliderPct } from "./library.js";
import { chipButton, confirmAction, openSheet, sheetFooter, textButton } from "./sheet.js";
import { shared } from "./state.js";
import { activeZoneScene, catchToast, errorText, findZone, lastSetup, roomSceneKeys, toast, waitForZoneScene } from "./store.js";
import { CHIP_CSS } from "./ui.js";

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
  .r > span:first-child { flex: none; width: 84px; color: var(--secondary-text-color); }
  .presets { flex: 1; display: flex; flex-wrap: wrap; gap: 6px; min-width: 0;
             --chip-h: 30px; --chip-pad: 4px 12px; --chip-r: 15px; --chip-w: 400; --chip-on-bg: transparent; }
  ${CHIP_CSS}
  input, select { font: inherit; font-size: 14px; color: var(--primary-text-color); background: transparent; box-sizing: border-box;
                  min-width: 0; padding: 8px 10px; border: 1px solid var(--divider-color); border-radius: 8px; }
  select option { background: var(--card-background-color); }
  @media (pointer: coarse) { input:not([type="range"]):not([type="color"]), select { font-size: 16px; } }
  input[type="color"] { flex: none; width: 40px; height: 36px; padding: 2px; cursor: pointer; }
  .rng { position: relative; flex: 1; min-width: 0; height: 28px; display: flex; align-items: center;
         --thumb: 18px; --track-h: 6px; --frac: 0; }
  .rng.stepped { --track-h: 8px; }
  .rng[data-disabled="true"] { opacity: 0.5; }
  .rng-track { position: absolute; left: 0; right: 0; top: 50%; height: var(--track-h); transform: translateY(-50%);
               border-radius: 999px; pointer-events: none; overflow: hidden;
               background: color-mix(in srgb, var(--primary-text-color) 18%, transparent); }
  .rng-fill { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 999px; background: var(--primary-color);
              width: calc(var(--thumb) / 2 + var(--frac) * (100% - var(--thumb))); }
  .rng[data-empty="true"] .rng-fill { width: 0; }
  .rng[data-full="true"] .rng-fill { width: 100%; }
  .rng-ticks { position: absolute; left: calc(var(--thumb) / 2); right: calc(var(--thumb) / 2); top: 0; bottom: 0; }
  .rng-tick { position: absolute; top: 50%; width: 3px; height: 3px; border-radius: 50%;
              transform: translate(-50%, -50%);
              background: color-mix(in srgb, var(--primary-text-color) 48%, transparent); }
  .rng-tick[data-passed="true"] { background: rgba(0, 0, 0, 0.36); box-shadow: 0 0 0 0.5px rgba(255, 255, 255, 0.28); }
  .rng-tick[data-current="true"] { opacity: 0; }
  .rng input[type="range"] { position: relative; z-index: 1; -webkit-appearance: none; appearance: none;
                             width: 100%; height: 28px; margin: 0; padding: 0; border: 0;
                             background: transparent; cursor: pointer; touch-action: pan-y;
                             -webkit-tap-highlight-color: transparent; }
  .rng input[type="range"]::-webkit-slider-runnable-track { height: var(--track-h); background: transparent; border: 0; }
  .rng input[type="range"]::-moz-range-track { height: var(--track-h); background: transparent; border: 0; }
  .rng input[type="range"]::-moz-range-progress { height: var(--track-h); background: transparent; border: 0; }
  .rng input[type="range"]::-webkit-slider-thumb {
    -webkit-appearance: none; width: var(--thumb); height: var(--thumb); border-radius: 50%; border: 0;
    margin-top: calc((var(--track-h) - var(--thumb)) / 2);
    background: #fff; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.42), 0 0 0 0.5px rgba(0, 0, 0, 0.12);
  }
  .rng input[type="range"]::-moz-range-thumb {
    width: var(--thumb); height: var(--thumb); border-radius: 50%; border: 0;
    background: #fff; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.42), 0 0 0 0.5px rgba(0, 0, 0, 0.12);
  }
  .rng input[type="range"]:focus { outline: none; }
  .rng input[type="range"]:focus-visible::-webkit-slider-thumb { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .rng input[type="range"]:focus-visible::-moz-range-thumb { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .rng input[type="range"]:disabled { cursor: default; }
  .grow { flex: 1; }
  .stops { flex: 1; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; min-width: 0; }
  .stop-wrap { position: relative; display: inline-flex; padding: 2px; border-radius: 10px; border: 2px solid transparent; cursor: pointer; }
  .stop-wrap[data-active="true"] { border-color: var(--primary-color); }
  .stop-btn { width: 32px; height: 32px; padding: 0; border: 1px solid var(--divider-color); border-radius: 8px; background: none;
              color: var(--primary-text-color); font: inherit; font-size: 18px; line-height: 1; cursor: pointer;
              display: grid; place-items: center; }
  .stop-btn:disabled { opacity: 0.35; cursor: default; }
  .val-lbl { flex: none; min-width: 56px; text-align: right; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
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

function makeEditorSlider({ min, max, step = 1, value, ariaLabel = "", disabled = false, ticks = 0, onInput }) {
  const fill = mk("span", { className: "rng-fill" });
  const tickEls = [];
  const trackKids = [fill];
  if (ticks >= 2) {
    const ticksWrap = mk("span", { className: "rng-ticks" });
    for (let i = 0; i < ticks; i++) {
      const dot = mk("span", { className: "rng-tick" });
      if (dot.style) dot.style.left = `${(i / (ticks - 1)) * 100}%`;
      dot.setAttribute("data-step", String(i + 1));
      tickEls.push(dot);
      ticksWrap.append(dot);
    }
    trackKids.push(ticksWrap);
  }
  const track = mk("span", { className: "rng-track" }, ...trackKids);
  track.setAttribute("aria-hidden", "true");
  const wrap = mk("span", { className: ticks >= 2 ? "rng stepped" : "rng" }, track);
  const sync = (val, nextMin = Number(input.min), nextMax = Number(input.max), nextDisabled = input.disabled) => {
    const span = nextMax - nextMin;
    const frac = span > 0 ? Math.max(0, Math.min(1, (Number(val) - nextMin) / span)) : 0;
    wrap.style?.setProperty?.("--frac", String(frac));
    wrap.setAttribute("data-empty", String(span <= 0 || frac <= 0));
    wrap.setAttribute("data-full", String(span > 0 && frac >= 1));
    wrap.setAttribute("data-disabled", String(Boolean(nextDisabled)));
    if (tickEls.length) {
      const activeIdx = Math.round(frac * (tickEls.length - 1));
      tickEls.forEach((dot, i) => {
        dot.setAttribute("data-passed", String(i < activeIdx));
        dot.setAttribute("data-current", String(i === activeIdx));
      });
    }
  };
  const input = mk("input", {
    type: "range", min, max, step, value,
    ...(ariaLabel ? { ariaLabel } : {}),
    ...(disabled ? { disabled: true } : {}),
    oninput: (e) => {
      const v = Number(e.target.value);
      sync(v);
      onInput?.(v, e);
    },
  });
  wrap.append(input);
  sync(value, min, max, disabled);
  return { wrap, input, sync };
}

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
      const readout = mk("span", { className: "val-lbl", textContent: `${clampedK} K` });
      const { wrap } = makeEditorSlider({
        min: this.ctMin, max: this.ctMax, step: 100, value: clampedK, ariaLabel: "White temperature",
        onInput: (k) => {
          onChange(k);
          readout.textContent = `${k} K`;
          this.queuePreview();
        },
      });
      return row("White", wrap, readout);
    };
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
      let dynBriSync = null;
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
        dynBriSync?.(stop.brightness);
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
          rows.push(row("Colour", ...colorInputs));
        }
      }
      // Select the dynamic Speed slider by `ariaLabel === "Speed"` in tests,
      // and never call queuePreview() from Speed changes.
      if (kind === "static") {
        const { wrap } = makeEditorSlider({
          min: 1, max: 100, step: 1, value: f.colours[0].brightness, ariaLabel: "Brightness",
          onInput: (v) => {
            f.colours[0].brightness = v;
            if (this.ct) this.ct = { kelvin: this.ct.kelvin, brightness: v };
            this.queuePreview();
          },
        });
        rows.push(row("Brightness", wrap));
      } else {
        const stepCount = DYNAMIC_SPEED_STEPS.length;
        const initialStep = nearestDynamicSpeedStep(f.speed);
        const speedReadout = mk("span", { className: "val-lbl", textContent: `${initialStep} / ${stepCount}` });
        const { wrap } = makeEditorSlider({
          min: 1, max: stepCount, step: 1, value: initialStep, ariaLabel: "Speed", ticks: stepCount,
          onInput: (v) => {
            f.speed = dynamicSpeedFromStep(v);
            speedReadout.textContent = `${v} / ${stepCount}`;
          },
        });
        rows.push(row("Speed", wrap, speedReadout));
      }
      if (kind === "dynamic") {
        const stop = f.colours[this.selectedStop];
        dynBriLabel = mk("span", { textContent: f.colours.length > 1 ? `Stop ${this.selectedStop + 1}` : "Brightness" });
        dynBriReadout = mk("span", { className: "val-lbl", textContent: `${stop.brightness}%` });
        const { wrap, input, sync } = makeEditorSlider({
          min: 1, max: 100, step: 1, value: stop.brightness,
          ariaLabel: `Brightness of colour ${this.selectedStop + 1}`,
          onInput: (v) => {
            const cur = f.colours[this.selectedStop];
            cur.brightness = v;
            dynBriReadout.textContent = `${v}%`;
            this.queuePreview();
          },
        });
        dynBriInput = input;
        dynBriSync = sync;
        rows.push(mk("label", { className: "r" }, dynBriLabel, wrap, dynBriReadout));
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
      const presets = filterEffectPresets(this.presetsByBase?.get(f.base), f.base, this.hasColor);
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
      const initialPct = speedToSliderPct(f.speed, range);
      const speedReadout = mk("span", { className: "val-lbl", textContent: `${initialPct}%` });
      const { wrap } = makeEditorSlider({
        min: 0, max: 100, step: 1, value: initialPct, ariaLabel: "Speed",
        onInput: (pct) => {
          f.speed = sliderPctToSpeed(pct, range);
          speedReadout.textContent = `${pct}%`;
          this.queuePreview();
        },
      });
      rows.push(row("Speed", wrap, speedReadout));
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
    const { wrap: tWrap, input: tSlider, sync: tSync } = makeEditorSlider({
      min: 0, max: maxSec, step: maxSec >= 60 ? 5 : 1, value: this.f.transition,
      ariaLabel: "Transition duration",
      disabled: maxSec === 0,
      onInput: (raw) => {
        const v = Math.max(0, Math.min(maxSec, Math.round(raw || 0)));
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
      tSync(this.f.transition, 0, maxSec, maxSec === 0);
      tReadout.textContent = fmtTransition(this.f.transition);
    };
    rows.push(mk("label", { className: "r" }, mk("span", { textContent: "Transition" }), tWrap, tReadout));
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

export { SceneEditor, openSceneEditor };
