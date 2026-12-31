import { html, nothing, type TemplateResult } from "lit";
import { live } from "lit/directives/live.js";
import { styleMap } from "lit/directives/style-map.js";
import { hsvToRgb, kelvinToRgb } from "./colors.ts";
import { t, type LangSource } from "./i18n.ts";
import { EFFECT_SPEED_STEPS, isEffectPresetActive } from "./library.ts";
import {
  COLOR_QUICK_SWATCHES,
  colorSwatchName,
  kelvinChipLabel,
  type ColorQuickSwatch,
  type KelvinQuickChip,
} from "./light-picker-math.ts";
import type { ScenicZhaSceneTile } from "./scene-tile.ts";
import type { EffectBaseKey, EffectSceneEntry, RgbTuple, XyTuple } from "./types.ts";

// ---- Light picker panel templates ----------------------------------------

export interface EffectDraft {
  base: EffectBaseKey;
  speed: number;
  white: boolean;
  kelvin?: number;
  xy: XyTuple | null;
  rgb: RgbTuple | null;
  fromLibrary: boolean;
}

export interface EffectButtonModel {
  base: EffectBaseKey;
  name: string;
  icon: string;
  imgUrl: string | null;
  imgFailed: boolean;
  imgReady: boolean;
  active: boolean;
}

export interface ColorPanelProps {
  hidden: boolean;
  inert: boolean;
  unavailable: boolean;
  hs: { h: number; s: number };
  thumbLeftPct: number;
  thumbTopPct: number;
  thumbRgb: RgbTuple;
  lang?: LangSource;
  onWheelPointerDown: (ev: PointerEvent) => void;
  onWheelPointerMove: (ev: PointerEvent) => void;
  onWheelPointerUp: (ev: PointerEvent) => void;
  onWheelPointerCancel: (ev: PointerEvent) => void;
  onWheelKeyDown: (ev: KeyboardEvent) => void;
  onSwatchClick: (sw: ColorQuickSwatch) => void;
}

export interface TempPanelProps {
  hidden: boolean;
  inert: boolean;
  unavailable: boolean;
  ctMin: number;
  ctMax: number;
  kelvin: number;
  ctGrad: string;
  thumbLeftPct: number;
  thumbTopPct: number;
  thumbRgb: RgbTuple;
  shownOn: boolean;
  chips: KelvinQuickChip[];
  lang?: LangSource;
  onDiscPointerDown: (ev: PointerEvent) => void;
  onDiscPointerMove: (ev: PointerEvent) => void;
  onDiscPointerUp: (ev: PointerEvent) => void;
  onDiscPointerCancel: (ev: PointerEvent) => void;
  onDiscKeyDown: (ev: KeyboardEvent) => void;
  onChipClick: (kelvin: number) => void;
}

export interface EffectsPanelProps {
  hidden: boolean;
  inert: boolean;
  unavailable: boolean;
  effectButtons: EffectButtonModel[];
  chosenBase: EffectBaseKey | null;
  activeBase: EffectBaseKey | null;
  presets: EffectSceneEntry[];
  draft: EffectDraft | null;
  hasColor: boolean;
  spdStep: number;
  lang?: LangSource;
  onSelectEffect: (base: EffectBaseKey) => void;
  onImgLoad: (imgUrl: string, ev: Event) => void;
  onImgError: (imgUrl: string) => void;
  onSelectPreset: (preset: EffectSceneEntry) => void;
  onSpeedInput: (step: number) => void;
  onSpeedChange: (step: number) => void;
  onStopEffect: () => void;
}

export interface ScenesPanelProps {
  hidden: boolean;
  inert: boolean;
  unavailable: boolean;
  tiles: ScenicZhaSceneTile[];
  lang?: LangSource;
}

export function renderColorPanel(opts: ColorPanelProps): TemplateResult {
  const lang = opts.lang ?? "en";
  const hue = Math.round(opts.hs.h);
  const sat = Math.round(opts.hs.s);

  return html`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-color"
      aria-labelledby="lp-tab-color"
      tabindex="0"
      ?hidden=${opts.hidden}
      ?inert=${opts.inert}
    >
      <div class="lp-wheel-wrap">
        <div
          class="lp-wheel"
          tabindex=${opts.unavailable ? -1 : 0}
          role="slider"
          aria-label=${t("picker_colour_wheel", lang)}
          aria-valuemin="0"
          aria-valuemax="360"
          aria-valuenow=${String(hue)}
          aria-valuetext=${t("picker_hue_sat_valuetext", lang, { hue, sat })}
          aria-disabled=${opts.unavailable ? "true" : "false"}
          @pointerdown=${opts.onWheelPointerDown}
          @pointermove=${opts.onWheelPointerMove}
          @pointerup=${opts.onWheelPointerUp}
          @pointercancel=${opts.onWheelPointerCancel}
          @keydown=${opts.onWheelKeyDown}
        >
          <span
            class="lp-thumb"
            style=${styleMap({
              left: `${opts.thumbLeftPct}%`,
              top: `${opts.thumbTopPct}%`,
              background: `rgb(${opts.thumbRgb.join(", ")})`,
            })}
          ></span>
        </div>
        <div class="lp-swatches">
          ${COLOR_QUICK_SWATCHES.map((sw) => {
            const rgb = hsvToRgb(sw.hs[0], sw.hs[1] / 100, 255);
            const swName = colorSwatchName(sw, lang);
            return html`
              <button
                type="button"
                class="lp-sw"
                title=${swName}
                aria-label=${swName}
                ?disabled=${opts.unavailable}
                style=${`background: rgb(${rgb.join(", ")})`}
                @click=${() => opts.onSwatchClick(sw)}
              ></button>
            `;
          })}
        </div>
      </div>
    </div>
  `;
}

export function renderTempPanel(opts: TempPanelProps): TemplateResult {
  const lang = opts.lang ?? "en";

  return html`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-temp"
      aria-labelledby="lp-tab-temp"
      tabindex="0"
      ?hidden=${opts.hidden}
      ?inert=${opts.inert}
    >
      <div class="lp-temp-wrap">
        <div
          class="lp-ct-disc"
          tabindex=${opts.unavailable ? -1 : 0}
          role="slider"
          aria-label=${t("picker_colour_temp", lang)}
          aria-valuemin=${String(opts.ctMin)}
          aria-valuemax=${String(opts.ctMax)}
          aria-valuenow=${String(opts.kelvin)}
          aria-valuetext=${`${opts.kelvin} K`}
          aria-disabled=${String(opts.unavailable)}
          style=${styleMap({ "--ct-grad": opts.ctGrad })}
          @pointerdown=${opts.onDiscPointerDown}
          @pointermove=${opts.onDiscPointerMove}
          @pointerup=${opts.onDiscPointerUp}
          @pointercancel=${opts.onDiscPointerCancel}
          @keydown=${opts.onDiscKeyDown}
        >
          <span
            class="lp-thumb"
            style=${styleMap({
              left: `${opts.thumbLeftPct}%`,
              top: `${opts.thumbTopPct}%`,
              background: `rgb(${opts.thumbRgb.join(", ")})`,
            })}
          ></span>
        </div>
        <div class="lp-k-val">${opts.kelvin} K</div>
        <div class="lp-k-chips">
          ${opts.chips.map((chip) => {
            const dotRgb = kelvinToRgb(chip.kelvin) || [255, 220, 180];
            const pressed = opts.shownOn && Math.abs(chip.kelvin - opts.kelvin) <= 60;
            const chipLabel = opts.lang !== undefined ? kelvinChipLabel(chip.kelvin, lang) : chip.label;
            return html`
              <button
                type="button"
                class="lp-k-chip"
                data-kelvin=${String(chip.kelvin)}
                ?disabled=${opts.unavailable}
                aria-pressed=${String(pressed)}
                @click=${() => opts.onChipClick(chip.kelvin)}
              >
                <span class="lp-k-dot" style=${`background: rgb(${dotRgb.join(", ")})`}></span>
                <span>${chipLabel}</span>
                <span class="lp-k-num">${chip.kelvin} K</span>
              </button>
            `;
          })}
        </div>
      </div>
    </div>
  `;
}

export function renderEffectsPanel(opts: EffectsPanelProps): TemplateResult {
  const lang = opts.lang ?? "en";
  const showCtl = Boolean(opts.chosenBase);
  const span = EFFECT_SPEED_STEPS - 1;
  const frac = span > 0 ? Math.max(0, Math.min(1, (opts.spdStep - 1) / span)) : 0;
  const activeIdx = Math.round(frac * span);

  return html`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-effects"
      aria-labelledby="lp-tab-effects"
      tabindex="0"
      ?hidden=${opts.hidden}
      ?inert=${opts.inert}
    >
      <div class="lp-fx-grid">
        ${opts.effectButtons.map((btn) => {
          const hasImg = Boolean(btn.imgUrl && !btn.imgFailed);
          return html`
            <button
              type="button"
              class=${hasImg ? "lp-fx-btn has-img" : "lp-fx-btn"}
              data-base=${btn.base}
              ?disabled=${opts.unavailable}
              aria-pressed=${String(btn.active)}
              @click=${() => opts.onSelectEffect(btn.base)}
            >
              ${hasImg && btn.imgUrl
                ? html`
                    <span class="lp-fx-thumb">
                      <img
                        class=${btn.imgReady ? "lp-fx-img ready" : "lp-fx-img"}
                        alt=""
                        width="26"
                        height="26"
                        src=${btn.imgUrl}
                        loading=${btn.imgReady ? nothing : "lazy"}
                        decoding=${btn.imgReady ? nothing : "async"}
                        @load=${(ev: Event) => opts.onImgLoad(btn.imgUrl as string, ev)}
                        @error=${() => opts.onImgError(btn.imgUrl as string)}
                      />
                    </span>
                  `
                : nothing}
              <ha-icon icon=${btn.icon} ?hidden=${hasImg}></ha-icon>
              <span>${btn.name}</span>
            </button>
          `;
        })}
      </div>
      <div class="lp-fx-ctl" ?hidden=${!showCtl}>
        ${showCtl && opts.presets.length
          ? html`
              <div class="lp-fx-presets">
                ${opts.presets.map((p) => {
                  const pressed = isEffectPresetActive(p, opts.draft, {
                    hasColor: opts.hasColor,
                    base: opts.draft?.base,
                  });
                  return html`
                    <button
                      type="button"
                      class="chip"
                      ?disabled=${opts.unavailable}
                      aria-pressed=${String(Boolean(pressed))}
                      @click=${() => opts.onSelectPreset(p)}
                    >
                      ${p.chip_name || p.name || t("common_default", lang)}
                    </button>
                  `;
                })}
              </div>
            `
          : nothing}
        ${showCtl
          ? html`
              <label class="lp-fx-row">
                <span class="lp-fx-lbl">${t("picker_speed", lang)}</span>
                <span
                  class="rng stepped"
                  style=${`--frac: ${frac}`}
                  data-empty=${String(span <= 0 || frac <= 0)}
                  data-full=${String(span > 0 && frac >= 1)}
                  data-disabled=${String(Boolean(opts.unavailable))}
                >
                  <span class="rng-track" aria-hidden="true">
                    <span class="rng-fill"></span>
                    <span class="rng-ticks">
                      ${Array.from({ length: EFFECT_SPEED_STEPS }, (_, i) => html`
                        <span
                          class="rng-tick"
                          style=${`left: ${(i / span) * 100}%`}
                          data-step=${String(i + 1)}
                          data-passed=${String(i < activeIdx)}
                          data-current=${String(i === activeIdx)}
                        ></span>
                      `)}
                    </span>
                  </span>
                  <input
                    type="range"
                    min="1"
                    max=${String(EFFECT_SPEED_STEPS)}
                    step="1"
                    value=${String(opts.spdStep)}
                    .value=${live(String(opts.spdStep))}
                    aria-label=${t("picker_effect_speed", lang)}
                    aria-valuetext=${`${opts.spdStep} / ${EFFECT_SPEED_STEPS}`}
                    ?disabled=${opts.unavailable}
                    @input=${(ev: Event) => {
                      const val = Number((ev.currentTarget as HTMLInputElement).value);
                      opts.onSpeedInput(val);
                    }}
                    @change=${(ev: Event) => {
                      const val = Number((ev.currentTarget as HTMLInputElement).value);
                      opts.onSpeedChange(val);
                    }}
                  />
                </span>
                <span class="lp-pct">${opts.spdStep} / ${EFFECT_SPEED_STEPS}</span>
              </label>
            `
          : nothing}
        ${showCtl && opts.activeBase
          ? html`
              <button
                type="button"
                class="lp-fx-stop"
                ?disabled=${opts.unavailable}
                @click=${opts.onStopEffect}
              >
                ${t("picker_stop_effect", lang)}
              </button>
            `
          : nothing}
      </div>
    </div>
  `;
}

export function renderScenesPanel(opts: ScenesPanelProps): TemplateResult {
  const lang = opts.lang ?? "en";

  return html`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-scenes"
      aria-labelledby="lp-tab-scenes"
      tabindex="0"
      ?hidden=${opts.hidden}
      ?inert=${opts.inert}
    >
      <div class="lp-scenes" aria-label=${t("picker_own_scenes", lang)} aria-disabled=${String(opts.unavailable)}>
        ${opts.tiles}
      </div>
    </div>
  `;
}
