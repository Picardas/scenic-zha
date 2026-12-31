import { css, html, nothing, unsafeCSS, type CSSResultGroup, type TemplateResult } from "lit";
import { live } from "lit/directives/live.js";
import { styleMap } from "lit/directives/style-map.js";
import { AMBER, inkFor } from "./colors.ts";
import { t } from "./i18n.ts";
import { ScenicZhaLightBarBase } from "./light-bar.ts";
import { roomTileSubtitle } from "./light-bar-math.ts";
import { ICON_BADGE_CSS, SLIDER_CSS, TACTILE_CSS, THIN_SLIDER_CSS, TILE_CSS } from "./styles.ts";

// ---- Room tile -----------------------------------------------------------

// A room's 2-row HA-native card in the overview: left circular icon badge toggles it,
// tapping the title/card opens the room, and the bottom slider dims it directly. When on,
// it carries a faint tint of the running scene's colours (or of the lit lights). The app
// marks the open room with `sel`.
export class ScenicZhaRoomTile extends ScenicZhaLightBarBase {
  static override styles: CSSResultGroup = [
    TACTILE_CSS,
    ICON_BADGE_CSS,
    SLIDER_CSS,
    TILE_CSS,
    css`
      :host {
        display: block;
        --light-rgb: ${unsafeCSS(AMBER.join(", "))};
        --bar-h: 22px;
        --bar-r: 4px;
        --thumb-sz: 18px;
        --thumb-mt: -5px;
        --thumb-shadow-def: 0 1px 4px rgba(0, 0, 0, 0.35);
      }
      .tl {
        display: flex;
        flex-direction: column;
        align-items: stretch;
        gap: 0;
        padding: 10px 14px 8px;
      }
      .tl.plain {
        padding: 10px 14px;
      }
      .tl.on {
        background: var(--tint), var(--tt-card);
      }
      :host([house]) .name {
        font-size: 16px;
      }
      :host([sel]) .tl.on {
        --tt-ring: inset 0 0 0 1.5px color-mix(in srgb, rgb(var(--light-rgb)) 52%, var(--primary-text-color));
      }
      :host([sel]) .tl:not(.on) {
        --tt-ring: inset 0 0 0 1.5px color-mix(in srgb, var(--primary-text-color) 38%, var(--divider-color));
        background: color-mix(in srgb, var(--primary-text-color) 5%, var(--tt-card));
      }
      .top {
        display: flex;
        align-items: center;
        gap: 10px;
        min-height: 40px;
      }
      .tl.on .sub {
        color: color-mix(in srgb, rgb(var(--light-rgb)) 30%, var(--primary-text-color));
      }
      .tl:not(.on) input[type="range"] {
        --fill: 150, 150, 150;
        --thumb: transparent;
        --thumb-shadow: none;
      }
      input[type="range"] {
        flex: none;
        display: block;
        width: 100%;
        --bar-h: 22px;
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

  private _onLightClick(ev: Event): void {
    ev.stopPropagation();
    const s = this._viewState;
    if (!s?.unavailable) this._toggle();
  }

  private _openRoom(): void {
    this.dispatchEvent(
      new CustomEvent("scenic-zha-open", {
        bubbles: true,
        composed: true,
        detail: { kind: "room", id: this._barConfig.zone_id },
      }),
    );
  }

  private _onOpenClick(ev: Event): void {
    ev.stopPropagation();
    this._openRoom();
  }

  private _onCardClick(ev: Event): void {
    const target = ev.target as Element | null;
    if (target?.closest(".light") || target?.closest("input")) return;
    ev.stopPropagation();
    this._openRoom();
  }

  private _onSliderClick(ev: Event): void {
    ev.stopPropagation();
  }

  protected override render(): TemplateResult | typeof nothing {
    if (!this._config) return nothing;
    const cfg = this._barConfig;
    const s = this._viewState ?? this._reconcileAndBuildState();
    const {
      unavailable,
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

    const sliderPct =
      this._dragging != null && !unavailable
        ? this._dragging
        : unavailable
          ? 0
          : (dragged ?? (pending?.on === false ? 0 : actualOn ? pct : 0));
    const sliderVal = this._dragging != null && !unavailable ? null : sliderPct || 1;

    const subText = roomTileSubtitle(s, { house: Boolean(cfg.umbrella), lang: this._hass });

    const cardClasses = [
      "tl",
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
      <div class=${cardClasses} style=${styleMap(cardStyles)} @click=${this._onCardClick}>
        <div class="top">
          <button
            type="button"
            class="badge light"
            ?disabled=${unavailable}
            aria-pressed=${String(shownOn)}
            aria-label=${t("state_toggle_name", this._hass, { name })}
            @click=${this._onLightClick}
          >
            <ha-icon class="room-ic" icon=${icon}></ha-icon>
          </button>
          <button
            type="button"
            class="open"
            aria-label=${t("state_open_name", this._hass, { name })}
            @click=${this._onOpenClick}
          >
            <span class="meta">
              <span class="name">${name}</span>
              <span class="sub">${subText}</span>
            </span>
          </button>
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
          @click=${this._onSliderClick}
          @input=${this._onSliderInput}
          @change=${this._onSliderChange}
        />
      </div>
    `;
  }
}
