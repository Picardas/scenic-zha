import { css, html, nothing, unsafeCSS, type CSSResultGroup, type PropertyValues, type TemplateResult } from "lit";
import { live } from "lit/directives/live.js";
import { styleMap } from "lit/directives/style-map.js";
import { AMBER, inkFor } from "./colors.ts";
import { PICK_UP_MS } from "./constants.ts";
import { t } from "./i18n.ts";
import { ScenicZhaLightBarBase } from "./light-bar.ts";
import { lampScene } from "./store.ts";
import { FOCUS_CSS, ICON_BADGE_CSS, TACTILE_CSS } from "./styles.ts";
import type { SceneEntry } from "./types.ts";

// ---- Light tile ----------------------------------------------------------

type LockableParent = HTMLElement & { _lock?: boolean };

interface VerticalDragState {
  id: number;
  touch: boolean;
  x: number;
  y: number;
  h: number;
  start: number;
  locked: boolean;
  timer: ReturnType<typeof setTimeout> | null;
  parent?: LockableParent | null;
}

export class ScenicZhaLightTile extends ScenicZhaLightBarBase {
  static override styles: CSSResultGroup = [
    TACTILE_CSS,
    ICON_BADGE_CSS,
    FOCUS_CSS,
    css`
      :host {
        display: block;
        height: 100%;
        --light-rgb: ${unsafeCSS(AMBER.join(", "))};
      }
      /* Matches scene and remote cards: centered circular light bubble toggle above
         single-line name & state, with unbroken full-card brightness fill. */
      .lt {
        position: relative;
        box-sizing: border-box;
        height: 100%;
        min-width: 0;
        padding: 12px 8px 10px;
        overflow: hidden;
        isolation: isolate;
        container-type: inline-size;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: flex-start;
        gap: 8px;
        text-align: center;
        cursor: pointer;
        border-radius: 16px;
        background: var(--tt-card);
        box-shadow: var(--tt-rim), var(--tt-raise);
        user-select: none;
        -webkit-user-select: none;
        -webkit-touch-callout: none;
        -webkit-tap-highlight-color: transparent;
        touch-action: pan-x pan-y;
        transition: translate 80ms, box-shadow 120ms;
      }
      .lt.plug {
        touch-action: auto;
      }
      .lt:active:not(.adj):not(.unavailable):not(:has(button.light:active)) {
        translate: 0 1px;
        box-shadow: var(--tt-rim), var(--tt-sink);
      }
      .lt.unavailable {
        opacity: 0.5;
        filter: grayscale(1);
        cursor: default;
        box-shadow: var(--tt-rim);
      }
      .lv {
        position: absolute;
        left: 0;
        right: 0;
        top: 0;
        bottom: 0;
        z-index: -1;
        transform-origin: bottom;
        transform: scaleY(0);
        transition: transform 350ms;
        background: linear-gradient(
          0deg,
          color-mix(in srgb, rgb(var(--light-rgb)) 56%, transparent),
          color-mix(in srgb, rgb(var(--light-rgb)) 24%, transparent)
        );
      }
      .lt.dim .lv {
        background:
          linear-gradient(color-mix(in srgb, rgb(var(--light-rgb)) 92%, #fff) 0 2px, transparent 2px),
          linear-gradient(
            0deg,
            color-mix(in srgb, rgb(var(--light-rgb)) 56%, transparent),
            color-mix(in srgb, rgb(var(--light-rgb)) 24%, transparent)
          );
      }
      .lt.on .lv {
        transform: scaleY(var(--lvl-f, 1));
      }
      .lt.on {
        box-shadow:
          var(--tt-rim),
          var(--tt-raise),
          0 8px 18px -10px rgb(var(--light-rgb));
      }
      .lt.on:active:not(.adj):not(.unavailable):not(:has(button.light:active)) {
        box-shadow: var(--tt-rim), var(--tt-sink);
      }
      .lt.adj .lv {
        transition: none;
        background: linear-gradient(
          rgb(var(--light-rgb)) 0 3px,
          color-mix(in srgb, rgb(var(--light-rgb)) 40%, transparent) 3px
        );
      }
      .bulb {
        --badge: 56px;
        --badge-ic: 26px;
      }
      .lamp-ic {
        display: flex;
        align-items: center;
        justify-content: center;
        width: 26px;
        height: 26px;
        color: inherit;
      }
      .meta {
        width: 100%;
        min-width: 0;
        border: 0;
        background: none;
        padding: 0;
        margin: 0;
        font: inherit;
        color: inherit;
        cursor: inherit;
        border-radius: 8px;
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 2px;
        text-align: center;
      }
      button.meta:focus {
        outline: none;
      }
      button.meta:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .name {
        display: block;
        width: 100%;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
        font-size: 13px;
        font-weight: 500;
        line-height: 16px;
        color: var(--primary-text-color);
      }
      .state {
        font-size: 11.5px;
        line-height: 14px;
        color: var(--secondary-text-color);
        font-variant-numeric: tabular-nums;
      }
      .lt.on .state {
        color: color-mix(in srgb, rgb(var(--light-rgb)) 30%, var(--primary-text-color));
      }
      @container (max-width: 108px) {
        .bulb {
          --badge: 50px;
        }
        .name {
          font-size: 12px;
          line-height: 15px;
        }
        .state {
          font-size: 10.5px;
        }
      }
      @media (prefers-reduced-motion: reduce) {
        .lt,
        .lv {
          transition: none !important;
        }
      }
      :host([editing]) .lt {
        cursor: grab;
        box-shadow: var(--tt-rim);
        -webkit-touch-callout: none;
        padding-bottom: 30px;
      }
      :host([editing]) .lt:active {
        translate: none;
        box-shadow: var(--tt-rim);
      }
      :host([editing]) .state,
      :host([editing]) .sr-dim {
        display: none;
      }
      .sr-dim {
        position: absolute;
        width: 1px;
        height: 1px;
        margin: 0;
        padding: 0;
        border: 0;
        overflow: hidden;
        clip-path: inset(50%);
        opacity: 0;
        accent-color: rgb(var(--light-rgb));
      }
      .sr-dim:focus {
        outline: none;
      }
      .sr-dim:focus-visible {
        left: 8px;
        right: 8px;
        bottom: 4px;
        width: auto;
        height: 14px;
        clip-path: none;
        opacity: 1;
        z-index: 2;
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
        border-radius: 7px;
      }
      :host(.dragging) .lt {
        cursor: grabbing;
        scale: 1.04;
        box-shadow:
          var(--tt-rim),
          0 12px 28px -8px rgba(0, 0, 0, 0.45);
      }
    `,
  ];

  _drag: VerticalDragState | null;
  _pct: number;
  private _wiredCard: HTMLElement | null;

  constructor() {
    super();
    this._drag = null;
    this._pct = 0;
    this._wiredCard = null;
  }

  protected override _activeScene(): SceneEntry | null {
    return lampScene(this._barConfig.entity);
  }

  override setConfig(config: Record<string, unknown>): void {
    this._clearDragTimer();
    if (this._drag?.parent) this._drag.parent._lock = false;
    this._drag = null;
    super.setConfig(config);
  }

  _clearDragTimer(): void {
    if (this._drag?.timer != null) clearTimeout(this._drag.timer);
    if (this._drag) this._drag.timer = null;
  }

  override disconnectedCallback(): void {
    this._clearDragTimer();
    if (this._drag?.parent) this._drag.parent._lock = false;
    this._drag = null;
    super.disconnectedCallback();
  }

  // Up or down sets the brightness, with the fill following. Touch waits for
  // PICK_UP_MS before locking so vertical/horizontal scroll wins on a swipe;
  // mouse locks after 8 px of vertical movement.
  private _wireDrag(card: HTMLElement): void {
    const lockDrag = (d: VerticalDragState): void => {
      d.timer = null;
      d.locked = true;
      try {
        card.setPointerCapture(d.id);
      } catch {
        // already up
      }
      d.parent = this.parentElement as LockableParent | null;
      if (d.parent) d.parent._lock = true;
    };

    card.addEventListener("pointerdown", (ev: PointerEvent) => {
      if (this._barConfig.plug) return;
      const id = this._barConfig.entity;
      const target = ev.target as Element | null;
      if (
        this._drag ||
        this.hasAttribute("editing") ||
        ev.button !== 0 ||
        target?.closest(".light, .sr-dim") ||
        card.classList.contains("unavailable") ||
        !this._memberDimmable(id, this._hass?.states[id])
      ) {
        return;
      }
      const d: VerticalDragState = {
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

    card.addEventListener(
      "touchmove",
      (ev: TouchEvent) => {
        if (this._drag?.locked) ev.preventDefault();
      },
      { passive: false },
    );

    card.addEventListener("contextmenu", (ev: MouseEvent) => {
      if (this._drag?.locked) ev.preventDefault();
    });

    card.addEventListener("pointermove", (ev: PointerEvent) => {
      const d = this._drag;
      if (!d || ev.pointerId !== d.id) return;
      const dx = ev.clientX - d.x;
      const dy = ev.clientY - d.y;
      if (!d.locked) {
        if (Math.hypot(dx, dy) < 8) return;
        if (d.touch) {
          if (d.timer != null) clearTimeout(d.timer);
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
    });

    const end = (ev: PointerEvent): void => {
      const d = this._drag;
      if (!d || ev.pointerId !== d.id) return;
      if (d.timer != null) clearTimeout(d.timer);
      this._drag = null;
      if (!d.locked) return;
      if (d.parent) d.parent._lock = false;
      const pct = this._dragging;
      this._dragging = null;
      if (pct == null) return;
      const stop = (e: Event): void => e.stopImmediatePropagation();
      card.addEventListener("click", stop, { capture: true, once: true });
      setTimeout(() => card.removeEventListener("click", stop, true), 0);
      if (ev.type === "pointerup" && this._hass) this._applyBrightness(pct);
    };

    card.addEventListener("pointerup", end);
    card.addEventListener("pointercancel", end);
  }

  private _onLightClick(ev: Event): void {
    ev.stopPropagation();
    const s = this._viewState;
    if (this.hasAttribute("editing") || s?.unavailable) return;
    this._toggle();
  }

  private _openTile(): void {
    if (this.hasAttribute("editing")) return;
    const cfg = this._barConfig;
    if (cfg.plug) {
      this.dispatchEvent(
        new CustomEvent("hass-more-info", {
          bubbles: true,
          composed: true,
          detail: { entityId: cfg.entity },
        }),
      );
      return;
    }
    this.dispatchEvent(
      new CustomEvent("scenic-zha-open-light", {
        bubbles: true,
        composed: true,
        detail: { entity_id: cfg.entity },
      }),
    );
  }

  private _onMetaClick(ev: Event): void {
    ev.stopPropagation();
    this._openTile();
  }

  private _onCardClick(ev: Event): void {
    const target = ev.target as Element | null;
    if (target?.closest(".light, .sr-dim")) return;
    ev.stopPropagation();
    this._openTile();
  }

  private _onSrDimKeyDown(ev: KeyboardEvent): void {
    if (
      ev.key === "ArrowUp" ||
      ev.key === "ArrowRight" ||
      ev.key === "ArrowDown" ||
      ev.key === "ArrowLeft" ||
      ev.key === "PageUp" ||
      ev.key === "PageDown" ||
      ev.key === "Home" ||
      ev.key === "End"
    ) {
      ev.stopPropagation();
    }
  }

  protected override updated(changed: PropertyValues): void {
    super.updated(changed);
    const card = this.renderRoot.querySelector<HTMLElement>(".lt");
    if (card && card !== this._wiredCard) {
      this._wiredCard = card;
      this._wireDrag(card);
    }
  }

  protected override render(): TemplateResult | typeof nothing {
    if (!this._config) return nothing;
    const cfg = this._barConfig;
    const s = this._viewState ?? this._reconcileAndBuildState();
    const { entityState, unavailable, unresponsive, actualOn, pending, dragged, pct, shownOn, rgb, name, icon } = s;

    const plug = Boolean(cfg.plug);
    const dimmable = !plug && this._memberDimmable(cfg.entity, entityState);
    const level = dimmable ? (dragged ?? pct) : 0;
    this._pct = actualOn ? pct : 0;

    const sliderPct =
      this._dragging != null && !unavailable
        ? this._dragging
        : unavailable
          ? 0
          : (dragged ?? (pending?.on === false ? 0 : actualOn ? pct : 0));
    const sliderVal = this._dragging != null && !unavailable ? null : sliderPct || 1;

    const stateText = unavailable
      ? unresponsive
        ? t("state_not_responding", this._hass)
        : t("state_unavailable", this._hass)
      : !shownOn
        ? t("state_off", this._hass)
        : level
          ? `${level}%`
          : t("state_on", this._hass);

    const cardClasses = [
      "lt",
      plug ? "plug" : "",
      dimmable ? "dim" : "",
      shownOn ? "on" : "",
      unavailable ? "unavailable" : "",
      this._dragging != null ? "adj" : "",
    ]
      .filter(Boolean)
      .join(" ");

    const cardStyles = {
      "--light-rgb": rgb.join(", "),
      "--bulb-ink": inkFor(rgb),
      "--lvl-f": String((level ? Math.max(4, level) : 100) / 100),
    };

    return html`
      <div class=${cardClasses} style=${styleMap(cardStyles)} @click=${this._onCardClick}>
        <span class="lv"></span>
        <button
          type="button"
          class="badge bulb light"
          ?disabled=${unavailable}
          aria-pressed=${String(shownOn)}
          aria-label=${t("state_toggle_name", this._hass, { name })}
          @click=${this._onLightClick}
        >
          <ha-icon class="lamp-ic" icon=${icon}></ha-icon>
        </button>
        <button
          type="button"
          class="meta"
          aria-label=${t("state_open_name", this._hass, { name })}
          @click=${this._onMetaClick}
        >
          <span class="name">${name}</span>
          <span class="state">${stateText}</span>
        </button>
        ${dimmable && !unavailable
          ? html`
              <input
                type="range"
                class="sr-dim"
                min="1"
                max="100"
                step="1"
                value=${sliderVal != null ? String(sliderVal) : nothing}
                .value=${sliderVal != null ? live(String(sliderVal)) : nothing}
                aria-label=${t("state_brightness_of_name", this._hass, { name })}
                aria-valuetext=${shownOn ? `${sliderPct}%` : t("state_off", this._hass)}
                @input=${this._onSliderInput}
                @change=${this._onSliderChange}
                @keydown=${this._onSrDimKeyDown}
                @click=${(e: Event) => e.stopPropagation()}
                @pointerdown=${(e: Event) => e.stopPropagation()}
              />
            `
          : nothing}
        <slot></slot>
      </div>
    `;
  }
}
