import { css, html, nothing, unsafeCSS, type CSSResultGroup, type PropertyDeclarations, type PropertyValues, type TemplateResult } from "lit";
import { live } from "lit/directives/live.js";
import { styleMap } from "lit/directives/style-map.js";
import { ScenicZhaCard } from "./base-card.ts";
import { AMBER, barColourState, cleanRgb, inkFor, sceneColours, sceneLook } from "./colors.ts";
import { PENDING_MS } from "./constants.ts";
import { t } from "./i18n.ts";
import {
  DRAG_STRAGGLER_MS,
  PROP_TOLERANCE,
  computeLightSnapshot,
  groupBrightnessTargets,
  memberDimmable,
  memberMinBri,
  memberSignify,
  pctToBri,
  roomTileSubtitle,
  scaleBrightnessProportional,
  type LightSnapshot,
  type PropBaseState,
} from "./light-bar-math.ts";
import { isDeliveryError, isLightOffline, markLightUnresponsive } from "./offline.ts";
import { lightBars, pickedTiles } from "./state.ts";
import { activeZoneScene, catchToast, lampScene } from "./store.ts";
import { ICON_BADGE_CSS, SLIDER_CSS, TACTILE_CSS, THIN_SLIDER_CSS, TILE_CSS } from "./styles.ts";
import type { HassEntity, LightBarConfig, RgbTuple, SceneEntry } from "./types.ts";

// ---- Light bar -----------------------------------------------------------

interface PendingToggleState {
  on: boolean;
  seen: Map<string, HassEntity | undefined>;
  narrowed?: boolean;
  timer: ReturnType<typeof setTimeout> | null;
}

interface DragHoldState {
  pct: number;
  watch: string[];
  targets: Map<string, number>;
  seen: Map<string, HassEntity | undefined>;
  narrowed: boolean;
  timer: ReturnType<typeof setTimeout> | null;
}

export interface LightBarViewState extends LightSnapshot {
  pending: PendingToggleState | null;
  dragged: number | null;
  pct: number;
  shownOn: boolean;
  scene: SceneEntry | null;
  rgb: RgbTuple;
  gradient: RgbTuple[];
  onCount: number;
  availCount: number;
  dimmable: boolean;
  name: string;
  icon: string;
  tint: string | null;
  sliderFill: string | null;
}

export abstract class ScenicZhaLightBarBase extends ScenicZhaCard {
  static override properties: PropertyDeclarations = {
    _dragging: { state: true },
  };

  declare _dragging: number | null;

  _pending: PendingToggleState | null;
  _dragged: DragHoldState | null;
  _propBase: PropBaseState | null;
  _viewState: LightBarViewState | null;

  constructor() {
    super();
    this._dragging = null;
    this._pending = null;
    this._dragged = null;
    this._propBase = null;
    this._viewState = null;
  }

  protected get _barConfig(): LightBarConfig {
    return (this._config || { entity: "" }) as unknown as LightBarConfig;
  }

  protected override _validate(config: Record<string, unknown>): void {
    const cfg = config as Partial<LightBarConfig>;
    if (!cfg?.entity || typeof cfg.entity !== "string") {
      throw new Error("entity must be a light entity_id");
    }
  }

  override setConfig(config: Record<string, unknown>): void {
    this._settle();
    this._clearDragged();
    this._propBase = null;
    super.setConfig(config);
  }

  override getCardSize(): number {
    return 2;
  }

  get _members(): string[] | null {
    const cfg = this._barConfig;
    return Array.isArray(cfg.member_entities) && cfg.member_entities.length ? cfg.member_entities : null;
  }

  _lightIds(): string[] {
    return [...new Set([this._barConfig.entity, ...(this._members || [])])];
  }

  protected override _watching(): string[] {
    const cfg = this._barConfig;
    return [
      ...new Set([cfg.entity, ...(this._members || []), cfg.select_entity_id].filter((id): id is string => Boolean(id))),
    ];
  }

  override connectedCallback(): void {
    super.connectedCallback();
    lightBars.add(this);
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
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

  override refreshShared(): void {
    this.requestUpdate();
  }

  _update(): void {
    this.requestUpdate();
  }

  // The scene whose colours the light shows: the room's running scene or the lamp's Own Scene.
  protected _activeScene(): SceneEntry | null {
    const cfg = this._barConfig;
    if (!cfg.zone_id && !cfg.select_entity_id) {
      return pickedTiles.get(cfg.entity)?.scene || lampScene(cfg.entity);
    }
    return activeZoneScene(this._hass, cfg.zone_id ?? null, cfg.select_entity_id ?? null, cfg.scenes ?? null);
  }

  _memberSignify(id: string): boolean {
    return memberSignify(this._barConfig, id);
  }

  _memberDimmable(id: string, state: HassEntity | null | undefined): boolean {
    return memberDimmable(this._barConfig, id, state);
  }

  _memberMinBri(id: string, baseBri: number): number {
    return memberMinBri(this._barConfig, id, baseBri);
  }

  _onDimmableMembers(): Array<{ id: string; state: HassEntity; bri: number }> {
    if (!this._members || !this._hass) return [];
    const out: Array<{ id: string; state: HassEntity; bri: number }> = [];
    for (const id of this._members) {
      const state = this._hass.states[id];
      if (
        !isLightOffline(id, state) &&
        state?.state === "on" &&
        this._memberDimmable(id, state) &&
        typeof state.attributes?.brightness === "number"
      ) {
        out.push({ id, state, bri: state.attributes.brightness });
      }
    }
    return out;
  }

  _selectState(): string | null {
    const selId = this._barConfig.select_entity_id;
    return selId ? (this._hass?.states[selId]?.state ?? null) : null;
  }

  _clearDragged(): void {
    if (this._dragged?.timer != null) clearTimeout(this._dragged.timer);
    this._dragged = null;
  }

  _startDragHold(pct: number, watch: string[], targets: Map<string, number>): void {
    this._settle();
    this._clearDragged();
    const seen = new Map(watch.map((id) => [id, this._hass?.states[id]]));
    this._dragged = {
      pct,
      watch,
      targets,
      seen,
      narrowed: false,
      timer: setTimeout(() => {
        this._dragged = null;
        this.requestUpdate();
      }, PENDING_MS),
    };
  }

  _callLight(service: string, data: Record<string, unknown>, target: { entity_id: string | string[] }): void {
    if (!this._hass) return;
    const hass = this._hass;
    const dragged = this._dragged;
    const propBase = this._propBase;
    catchToast(hass.callService("light", service, data, target), (err) => {
      let changed = false;
      if (dragged && this._dragged === dragged) {
        this._clearDragged();
        changed = true;
      }
      if (propBase && this._propBase === propBase) {
        this._propBase = null;
        changed = true;
      }
      const singleId = typeof target?.entity_id === "string" ? target.entity_id : null;
      if (singleId && (!this._members || singleId !== this._barConfig.entity) && isDeliveryError(err)) {
        markLightUnresponsive(hass, singleId);
      } else if (changed) {
        this.requestUpdate();
      }
    });
  }

  _applyBrightness(pct: number): void {
    if (!this._hass) return;
    const plan = groupBrightnessTargets(this._barConfig, this._hass.states, pct, {
      pending: Boolean(this._pending),
      propBase: this._propBase,
    });
    if (plan.kind === "noop") {
      if (plan.propBase !== undefined) {
        this._propBase = plan.propBase;
        if (plan.propBase) this._clearDragged();
      }
      return;
    }
    this._propBase = plan.propBase;
    if (plan.kind === "single") {
      this._startDragHold(plan.clampedPct, plan.watch, plan.watchTargets);
      this._callLight("turn_on", { brightness: plan.brightness }, { entity_id: plan.entityId });
      return;
    }
    this._startDragHold(plan.clampedPct, plan.ids, plan.targets);
    for (const group of plan.groups) {
      this._callLight(
        "turn_on",
        { brightness: group.brightness },
        { entity_id: group.entityIds.length === 1 ? group.entityIds[0] : group.entityIds },
      );
    }
  }

  _snapshot(): LightSnapshot {
    return computeLightSnapshot(this._barConfig.entity, this._members, this._hass?.states);
  }

  _toggle(): void {
    if (!this._hass) return;
    const hass = this._hass;
    const cfg = this._barConfig;
    const { unavailable, actualOn } = this._snapshot();
    if (unavailable) return;
    const nextOn = !(this._pending?.on ?? actualOn);
    this._settle();
    this._clearDragged();
    this._propBase = null;
    const seen = new Map(this._lightIds().map((id) => [id, hass.states[id]]));
    const pending: PendingToggleState = {
      on: nextOn,
      seen,
      timer: setTimeout(() => {
        this._settle();
        this.requestUpdate();
      }, PENDING_MS),
    };
    this._pending = pending;
    catchToast(
      hass.callService(cfg.entity.split(".")[0], nextOn ? "turn_on" : "turn_off", {}, { entity_id: cfg.entity }),
      (err) => {
        if (this._pending === pending) this._settle();
        if (!this._members && isDeliveryError(err)) {
          markLightUnresponsive(hass, cfg.entity);
        } else {
          this.requestUpdate();
        }
      },
    );
    const plugs = Array.isArray(cfg.plug_entities) ? cfg.plug_entities.filter(Boolean) : [];
    if (plugs.length) {
      catchToast(
        hass.callService(
          "switch",
          nextOn ? "turn_on" : "turn_off",
          {},
          { entity_id: plugs.length === 1 ? plugs[0] : plugs },
        ),
      );
    }
    this.requestUpdate();
  }

  _settle(): void {
    if (this._pending?.timer != null) clearTimeout(this._pending.timer);
    this._pending = null;
  }

  _syncPropBase(): void {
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
      const sent = prop.sent.get(id);
      if (sent !== undefined && Math.abs(bri - sent) <= PROP_TOLERANCE) {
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

  _name(): string {
    const cfg = this._barConfig;
    return cfg.name || this._hass?.states[cfg.entity]?.attributes?.friendly_name || cfg.entity;
  }

  _icon(snap: Pick<LightSnapshot, "entityState" | "useGroupCounts" | "actualOn" | "unavailable" | "unresponsive">): string {
    const cfg = this._barConfig;
    if (cfg.icon) return cfg.icon;
    if (snap.useGroupCounts) return snap.unavailable ? "mdi:lightbulb-group-off-outline" : "mdi:lightbulb-group";
    if (snap.entityState?.attributes?.icon) return snap.entityState.attributes.icon;
    if (cfg.plug) return "mdi:power-socket-eu";
    if (snap.unavailable) return snap.unresponsive ? "mdi:lightbulb-alert-outline" : "mdi:lightbulb-off-outline";
    return snap.actualOn ? "mdi:lightbulb" : "mdi:lightbulb-outline";
  }

  protected _reconcileAndBuildState(): LightBarViewState {
    const cfg = this._barConfig;
    const snap = this._snapshot();
    const { entityState, availableMembers, onMembers, unavailable, actualOn } = snap;
    const lightIds = this._lightIds();

    if (unavailable) {
      this._settle();
      this._clearDragged();
      this._dragging = null;
      this._propBase = null;
    } else {
      this._syncPropBase();
    }

    let brightnessVals = onMembers
      .map((s) => s.attributes?.brightness)
      .filter((b): b is number => typeof b === "number");
    if (!brightnessVals.length && actualOn && entityState?.state === "on" && typeof entityState.attributes?.brightness === "number") {
      brightnessVals = [entityState.attributes.brightness];
    }
    const pct = brightnessVals.length
      ? Math.max(1, Math.round((brightnessVals.reduce((a, b) => a + b, 0) / brightnessVals.length / 255) * 100))
      : 0;

    if (this._hass) {
      const allAvailableOn = availableMembers.length ? availableMembers.every((s) => s.state === "on") : actualOn;
      const reported = this._pending && lightIds.some((id) => this._hass?.states[id] !== this._pending?.seen.get(id));
      const pendingSettled = this._pending && (this._pending.on ? allAvailableOn : !actualOn);
      if (reported && pendingSettled) {
        this._settle();
      } else if (reported && this._pending && !this._pending.narrowed) {
        this._pending.narrowed = true;
        if (this._pending.timer != null) clearTimeout(this._pending.timer);
        this._pending.timer = setTimeout(() => {
          this._settle();
          this.requestUpdate();
        }, DRAG_STRAGGLER_MS);
      }

      if (this._dragged) {
        const { watch, seen, targets } = this._dragged;
        const settledCount = watch.filter((id) => {
          const cur = this._hass?.states[id];
          if (!cur || cur === seen.get(id)) return false;
          const want = targets.get(id);
          if (typeof want !== "number") return true;
          return (
            cur.state === "on" &&
            typeof cur.attributes?.brightness === "number" &&
            Math.abs(cur.attributes.brightness - want) <= PROP_TOLERANCE
          );
        }).length;
        if (settledCount >= watch.length) {
          this._clearDragged();
        } else if (settledCount > 0 && !this._dragged.narrowed) {
          this._dragged.narrowed = true;
          if (this._dragged.timer != null) clearTimeout(this._dragged.timer);
          this._dragged.timer = setTimeout(() => {
            this._dragged = null;
            this.requestUpdate();
          }, DRAG_STRAGGLER_MS);
        }
      }
    }

    const pending = this._pending;
    const dragged = unavailable || pending ? null : (this._dragging ?? this._dragged?.pct ?? null);
    const shownOn = unavailable ? false : pending ? pending.on : actualOn || dragged != null;

    const scene = cfg.plug || unavailable ? null : this._activeScene();
    const { rgb: rawRgb, gradient: rawGradient } = cfg.plug
      ? { rgb: AMBER as RgbTuple, gradient: [] as RgbTuple[] }
      : barColourState(scene, actualOn ? entityState : null, onMembers);
    const rgb: RgbTuple = cleanRgb(rawRgb) || [...AMBER] as RgbTuple;
    const gradient: RgbTuple[] = Array.isArray(rawGradient)
      ? rawGradient.map(cleanRgb).filter((c): c is RgbTuple => c !== null)
      : [];

    const dimmable = (this._members || [cfg.entity]).some((id) =>
      this._memberDimmable(id, this._hass?.states[id]),
    );
    const name = this._name();
    const icon = this._icon(snap);
    let tint: string | null = null;
    if (shownOn) {
      const colours = scene ? sceneColours(scene) : null;
      const look = colours?.length
        ? sceneLook(colours, { raw: scene?.kind === "effect" })
        : sceneLook([rgb], { raw: true });
      tint = look["--tint"] ?? null;
    }
    const sliderFill =
      shownOn && gradient.length >= 2
        ? `linear-gradient(90deg, ${gradient.map((c) => `rgb(${c})`).join(", ")})`
        : null;

    return {
      ...snap,
      pending,
      dragged,
      pct,
      shownOn,
      scene,
      rgb,
      gradient,
      onCount: onMembers.length,
      availCount: availableMembers.length,
      dimmable,
      name,
      icon,
      tint,
      sliderFill,
    };
  }

  protected override willUpdate(_changed: PropertyValues): void {
    if (this._config) {
      this._viewState = this._reconcileAndBuildState();
    } else {
      this._viewState = null;
    }
  }

  protected _onSliderInput(ev: Event): void {
    const input = ev.currentTarget as HTMLInputElement;
    this._dragging = Number(input.value);
  }

  protected _onSliderChange(ev: Event): void {
    if (!this._hass) return;
    const input = ev.currentTarget as HTMLInputElement;
    this._applyBrightness(Number(input.value));
    this._dragging = null;
  }
}

export class ScenicZhaLightBar extends ScenicZhaLightBarBase {
  static override styles: CSSResultGroup = [
    TACTILE_CSS,
    ICON_BADGE_CSS,
    SLIDER_CSS,
    css`
      :host {
        display: block;
        --light-rgb: ${unsafeCSS(AMBER.join(", "))};
        --bar-h: 34px;
        --bar-r: 4px;
      }
      .hd {
        user-select: none;
        -webkit-user-select: none;
        -webkit-touch-callout: none;
        -webkit-tap-highlight-color: transparent;
        border-radius: 16px;
        padding: 10px 14px 12px;
        margin-top: 8px;
        background: var(--tt-card);
        box-shadow: var(--tt-rim), var(--tt-raise);
        transition: background 220ms;
      }
      .hd.plain {
        padding: 10px 14px;
      }
      .hd.on {
        background: var(
            --tint,
            linear-gradient(115deg, color-mix(in srgb, rgb(var(--light-rgb)) 24%, transparent), transparent 85%)
          ),
          var(--tt-card);
      }
      .hd.unavailable {
        opacity: 0.5;
      }
      .top {
        display: flex;
        align-items: center;
        gap: 10px;
        min-height: 44px;
      }
      .back {
        position: relative;
        flex: none;
        width: 36px;
        height: 36px;
        margin: 0 2px 0 0;
        border: 0;
        border-radius: 50%;
        cursor: pointer;
        background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08);
        display: grid;
        place-items: center;
        color: var(--primary-text-color);
        --mdc-icon-size: 20px;
        -webkit-tap-highlight-color: transparent;
        transition: background-color 150ms;
      }
      .back::before {
        content: "";
        position: absolute;
        inset: -4px;
        border-radius: 50%;
      }
      .back:hover {
        background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.14);
      }
      .back:active {
        background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.2);
      }
      .room-ic {
        flex: none;
        --mdc-icon-size: 22px;
        width: 22px;
        height: 22px;
        display: flex;
        align-items: center;
        justify-content: center;
      }
      .head-meta {
        flex: 1;
        min-width: 0;
        display: flex;
        flex-direction: column;
        gap: 1px;
      }
      .name {
        min-width: 0;
        font-size: 20px;
        font-weight: 600;
        line-height: 26px;
        letter-spacing: -0.01em;
        color: var(--primary-text-color);
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }
      .sub {
        min-width: 0;
        font-size: 12px;
        line-height: 15px;
        color: var(--secondary-text-color);
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }
      .hd:not(.on) input[type="range"] {
        --fill: 150, 150, 150;
        --thumb: transparent;
        --thumb-shadow: none;
      }
      input[type="range"] {
        display: block;
        width: 100%;
        margin-top: 6px;
      }
    `,
    THIN_SLIDER_CSS,
    css`
      [hidden] {
        display: none !important;
      }
    `,
  ];

  private _onBackClick(): void {
    this.dispatchEvent(new CustomEvent("scenic-zha-back", { bubbles: true, composed: true }));
  }

  private _onToggleClick(ev: Event): void {
    ev.stopPropagation();
    const s = this._viewState;
    if (!s?.unavailable) this._toggle();
  }

  protected override render(): TemplateResult | typeof nothing {
    if (!this._config) return nothing;
    const cfg = this._barConfig;
    const s = this._viewState ?? this._reconcileAndBuildState();
    const {
      unavailable,
      unresponsive,
      useGroupCounts,
      offlineCount,
      actualOn,
      pending,
      dragged,
      pct,
      shownOn,
      rgb,
      dimmable,
      name,
      icon,
      tint,
      sliderFill,
    } = s;

    const note = unavailable
      ? unresponsive
        ? t("state_not_responding", this._hass)
        : t("state_unavailable", this._hass)
      : useGroupCounts && offlineCount > 0
        ? t(offlineCount === 1 ? "state_light_offline" : "state_lights_offline", this._hass, { n: offlineCount })
        : "";

    const sliderPct =
      this._dragging != null && !unavailable
        ? this._dragging
        : unavailable
          ? 0
          : (dragged ?? (pending?.on === false ? 0 : actualOn ? pct : 0));
    const sliderVal = this._dragging != null && !unavailable ? null : sliderPct || 1;

    const cardClasses = [
      "hd",
      shownOn ? "on" : "",
      unavailable ? "unavailable" : "",
      this._dragging != null ? "adj" : "",
      !dimmable ? "plain" : "",
    ]
      .filter(Boolean)
      .join(" ");

    const cardStyles = {
      "--light-rgb": rgb.join(", "),
      "--bulb-ink": inkFor(rgb),
      "--slider-fill": sliderFill,
      "--tint": tint,
    };

    return html`
      <div class=${cardClasses} style=${styleMap(cardStyles)}>
        <div class="top">
          ${cfg.back
            ? html`<button type="button" class="back" aria-label=${t("common_back", this._hass)} @click=${this._onBackClick}><ha-icon icon="mdi:arrow-left"></ha-icon></button>`
            : nothing}
          <button
            type="button"
            class="badge light"
            ?disabled=${unavailable}
            aria-pressed=${String(shownOn)}
            aria-label=${t("state_toggle_name", this._hass, { name })}
            @click=${this._onToggleClick}
          >
            <ha-icon class="room-ic" icon=${icon}></ha-icon>
          </button>
          <div class="head-meta">
            <div class="name">${name}</div>
            <div class="sub" ?hidden=${!note}>${note}</div>
          </div>
        </div>
        <input
          type="range"
          min="1"
          max="100"
          step="1"
          ?hidden=${!dimmable}
          ?disabled=${unavailable}
          aria-label=${t("state_brightness_of_name", this._hass, { name })}
          aria-valuetext=${unavailable ? t("state_unavailable", this._hass) : shownOn ? `${sliderPct}%` : t("state_off", this._hass)}
          value=${sliderVal != null ? String(sliderVal) : nothing}
          .value=${sliderVal != null ? live(String(sliderVal)) : nothing}
          style=${`--pct: ${sliderPct}%`}
          @input=${this._onSliderInput}
          @change=${this._onSliderChange}
        />
      </div>
    `;
  }
}

export { SLIDER_CSS, TILE_CSS, pctToBri, roomTileSubtitle, scaleBrightnessProportional };
