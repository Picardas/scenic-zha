import { css, type CSSResult } from "lit";

// The tactile family: every card is a control that sits a hair above the
// page and goes in when pressed. Light themes get the depth from a soft
// shadow, dark ones from a faint top edge; the divider colour draws the rim.
export const TACTILE_CSS: CSSResult = css`
  :host { --tt-card: var(--ha-card-background, var(--card-background-color, #fff));
          --tt-rim: inset 0 0 0 1px var(--divider-color);
          --tt-raise: 0 1px 1px rgba(0, 0, 0, 0.06), 0 3px 6px -2px rgba(0, 0, 0, 0.1), 0 10px 20px -8px rgba(0, 0, 0, 0.24), inset 0 1px 0 rgba(255, 255, 255, 0.1);
          --tt-sink: inset 0 2px 5px rgba(0, 0, 0, 0.28), inset 0 0 0 1px rgba(0, 0, 0, 0.04);
          --tt-groove: inset 0 1px 2px rgba(0, 0, 0, 0.14); }`;

// Shared circular icon badge: tactile toggle for lights, rooms, plugs, and Light Picker,
// or decorative status badge for automation rows and routine sheets.
export const BADGE_BASE_CSS: CSSResult = css`
  .badge { position: relative; width: var(--badge, 40px); height: var(--badge, 40px); border-radius: 50%; flex: none;
           display: grid; place-items: center; --mdc-icon-size: var(--badge-ic, 22px);
           border: 0; padding: 0; margin: 0; font: inherit;
           background: color-mix(in srgb, var(--primary-text-color) 7%, var(--tt-card));
           color: var(--secondary-text-color);
           box-shadow: 0 2px 8px rgba(0, 0, 0, 0.14), inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 12%, transparent);
           -webkit-tap-highlight-color: transparent;
           transition: translate 80ms, scale 80ms, box-shadow 140ms, background 180ms, color 180ms; }
  @media (prefers-reduced-motion: reduce) { .badge { transition: none !important; } }`;

export const ICON_BADGE_CSS: CSSResult = css`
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
export const RUN_BTN_CSS: CSSResult = css`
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
export const HA_SW_CSS: CSSResult = css`
  ha-switch.ha-sw { flex: none; cursor: pointer; }
  ha-switch.ha-sw[disabled] { cursor: default; }
  input.ha-sw { flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
  input.ha-sw:disabled { cursor: default; }`;

export const FOCUS_CSS: CSSResult = css`
  [tabindex]:focus { outline: none; }
  [tabindex]:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }`;

// Inline section-header pencil for admin Manage / Edit order, morphing to a tinted Done pill.
export const HEAD_PEN_CSS: CSSResult = css`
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

export const SNAV_CSS: CSSResult = css`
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

export const CHIP_CSS: CSSResult = css`
  .chip { flex: none; min-height: var(--chip-h, 34px); padding: var(--chip-pad, 5px 14px); border-radius: var(--chip-r, 17px);
          font: inherit; font-size: 13px; font-weight: var(--chip-w, 500); color: var(--primary-text-color);
          background: none; border: 1px solid var(--divider-color); cursor: pointer; }
  .chip[aria-pressed="true"] { color: var(--primary-color); border-color: var(--primary-color);
                               background: var(--chip-on-bg, color-mix(in srgb, var(--primary-color) 10%, transparent)); }`;

export const RANGE_SLIDER_CSS: CSSResult = css`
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
                             width: 100%; min-width: 0; height: 28px; margin: 0; padding: 0; border: 0;
                             background: transparent; cursor: pointer; touch-action: pan-y;
                             -webkit-tap-highlight-color: transparent; }
  .rng input[type="range"]::-webkit-slider-runnable-track { height: var(--track-h); background: transparent; background-image: none; box-shadow: none; border-radius: 0; border: 0; }
  .rng input[type="range"]::-moz-range-track { height: var(--track-h); background: transparent; box-shadow: none; border-radius: 0; border: 0; }
  .rng input[type="range"]::-moz-range-progress { height: var(--track-h); background: transparent; box-shadow: none; border-radius: 0; border: 0; }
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
  .rng input[type="range"]:focus-visible { outline: none; }
  .rng input[type="range"]:focus-visible::-webkit-slider-thumb { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .rng input[type="range"]:focus-visible::-moz-range-thumb { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .rng input[type="range"]:disabled { cursor: default; }`;

export const SLIDER_CSS: CSSResult = css`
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

export const THIN_SLIDER_CSS: CSSResult = css`
  input[type="range"]::-webkit-slider-runnable-track { height: 8px; border-radius: 4px; }
  input[type="range"]::-moz-range-track { height: 8px; border-radius: 4px; }
  input[type="range"]::-moz-range-progress { height: 8px; border-radius: 4px; }
  input[type="range"]::-webkit-slider-thumb { width: var(--thumb-sz, 22px); height: var(--thumb-sz, 22px); margin-top: var(--thumb-mt, -7px); border-radius: 50%;
    background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, var(--thumb-shadow-def, 0 1px 5px rgba(0, 0, 0, 0.35))); }
  input[type="range"]::-moz-range-thumb { width: var(--thumb-sz, 22px); height: var(--thumb-sz, 22px); border: none; border-radius: 50%;
    background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, var(--thumb-shadow-def, 0 1px 5px rgba(0, 0, 0, 0.35))); }`;

// The overview's tactile card surface and metadata layout, shared by room and routine tiles.
export const TILE_CSS: CSSResult = css`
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

export const STRIP_CSS: CSSResult = css`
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

export const EDIT_ROW_BASE_CSS: CSSResult = css`
  .tl.edit { box-sizing: border-box; min-width: 0; border-radius: 16px; background: var(--tt-card);
             box-shadow: var(--tt-ring, var(--tt-rim)), var(--tt-raise);
             display: flex; align-items: center; gap: 10px; height: 56px; min-height: 56px; padding: 0 14px;
             cursor: default; user-select: none; -webkit-user-select: none; -webkit-tap-highlight-color: transparent; }
  .tl.edit .room-ic { flex: none; --mdc-icon-size: 22px; width: 22px; height: 22px;
                      display: flex; align-items: center; justify-content: center; }
  .tl.edit .name { flex: 1; min-width: 0; font-size: 15px; font-weight: 600; line-height: 19px;
                   color: var(--primary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }`;

export const EDIT_ROW_HANDLE_CSS: CSSResult = css`
  .tl.dragging { position: relative; z-index: 2; cursor: grabbing; translate: 0 -2px;
                 box-shadow: var(--tt-rim), 0 10px 24px -6px rgba(0, 0, 0, 0.35); }
  .handle { margin: 0 -10px 0 auto; flex: none; width: 44px; height: 44px; display: grid; place-items: center; border: 0;
            border-radius: 50%; background: none; color: var(--secondary-text-color); --mdc-icon-size: 22px;
            cursor: grab; touch-action: none; -webkit-tap-highlight-color: transparent; }
  .handle svg { display: block; width: 20px; height: 20px; }
  .tl.dragging .handle { cursor: grabbing; }`;

export const EDIT_ROW_CSS: CSSResult = css`
  ${EDIT_ROW_BASE_CSS}
  ${EDIT_ROW_HANDLE_CSS}`;

export const AUTO_EDIT_ROW_CSS: CSSResult = css`
  ${EDIT_ROW_BASE_CSS}
  .auto-list .tl.dragging { position: relative; z-index: 2; cursor: grabbing; translate: 0 -2px;
                            box-shadow: var(--tt-rim), 0 10px 24px -6px rgba(0, 0, 0, 0.35); }
  .auto-list .handle { position: static; z-index: auto; left: auto; bottom: auto; opacity: 1;
                       margin: 0 -10px 0 auto; flex: none; width: 44px; height: 44px; display: grid; place-items: center; border: 0;
                       border-radius: 50%; background: none; color: var(--secondary-text-color); --mdc-icon-size: 22px;
                       cursor: grab; touch-action: none; -webkit-tap-highlight-color: transparent; }
  .auto-list .handle svg { display: block; width: 20px; height: 20px; }
  .auto-list .tl.dragging .handle { cursor: grabbing; }`;
