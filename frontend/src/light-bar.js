import { AMBER, barColourState, cleanRgb, inkFor, sceneColours, sceneLook } from "./colors.js";
import { PENDING_MS, PICK_UP_MS } from "./constants.js";
import { isDeliveryError, isLampUnresponsive, isLightOffline, isStateUnavailable, markLightUnresponsive } from "./offline.js";
import { lightBars, pickedTiles } from "./state.js";
import { ScenicZhaCard, activeZoneScene, catchToast, lampScene } from "./store.js";
import { FOCUS_CSS, ICON_BADGE_CSS, TACTILE_CSS } from "./ui.js";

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

export { SLIDER_CSS, ScenicZhaLightBar, ScenicZhaLightTile, ScenicZhaRoomTile, TILE_CSS, pctToBri, roomTileSubtitle, scaleBrightnessProportional };
