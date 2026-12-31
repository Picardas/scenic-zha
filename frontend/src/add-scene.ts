import { LitElement, css, html, type CSSResultGroup, type PropertyDeclarations, type TemplateResult } from "lit";
import { TRIO_GRADIENTS, makeTrioDiscs, smartCardSlotStops } from "./add-scene-logic.ts";
import { rawEffectChip, sceneBri, sceneColours, sceneLook } from "./colors.ts";
import { DOMAIN, haIcon, mk, sceneIcon } from "./constants.ts";
import { t } from "./i18n.ts";
import { decodedSceneImages, sceneImageUrl } from "./images.ts";
import {
  buildEffectSections,
  buildGallerySections,
  groupLibraryScenes,
  librarySceneSplit,
  matchesLibrarySearch,
  matchesSubCategory,
  subCategoriesForSplit,
} from "./library.ts";
import { openSceneEditor, type EditorKind } from "./scene-editor.ts";
import { chipButton, gallerySection, openSheet } from "./sheet.ts";
import { shared } from "./state.ts";
import { errorText, toast } from "./store.ts";
import { CHIP_CSS, SNAV_CSS } from "./styles.ts";
import type { EffectCategory, HomeAssistant, LibraryPayload, SceneEntry, SheetLike } from "./types.ts";
import { freeScroll } from "./ui.ts";

export type AddSceneView = "hub" | "gallery" | "effects";

export interface AddSceneRoom {
  zone_id: string | number;
  name: string;
}

export interface AddSceneState {
  view?: AddSceneView;
  rootView?: AddSceneView;
  chip?: string;
  subChip?: string;
  effectChip?: string;
  query?: string;
  searchOpen?: boolean;
  libRes?: LibraryPayload | null;
  scrollTop?: number;
  onSheet?: ((sheet: SheetLike) => void) | null;
  isAlive?: (() => boolean) | null;
}

type CarouselStrip = HTMLDivElement & { _syncScrollNav?: () => void };

/**
 * Three-view Hue-style Add scene flow: "hub" ("Add a scene"), "gallery" ("Scene gallery"
 * with categorized 1-or-2-row horizontal carousels), and "effects" (dedicated Effects picker).
 */
class ScenicZhaAddScene extends LitElement {
  static override properties: PropertyDeclarations = {
    view: { state: true },
    chip: { state: true },
    subChip: { state: true },
    effectChip: { state: true },
    searchOpen: { state: true },
  };

  static override styles: CSSResultGroup = [
    CHIP_CSS,
    SNAV_CSS,
    css`
      :host { display: block; }
      [hidden] { display: none !important; }
      .sheet-wrap { --hub-bg: color-mix(in srgb, var(--primary-text-color) 6%, var(--ha-card-background, var(--card-background-color, #fff))); --sbtn-bg: var(--hub-bg); }
      .topbar { position: sticky; top: 0; z-index: 4; display: flex; align-items: center; gap: 8px; padding: 14px 20px 8px;
                background: color-mix(in srgb, var(--ha-card-background, var(--card-background-color, #fff)) 94%, transparent); }
      .spacer { flex: 1; }
      .ic-btn { position: relative; flex: none; width: 36px; height: 36px; padding: 0; border: 0; border-radius: 50%; cursor: pointer;
                display: grid; place-items: center; --mdc-icon-size: 20px; color: var(--primary-text-color);
                background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08);
                -webkit-tap-highlight-color: transparent; transition: background-color 140ms; }
      .ic-btn::before { content: ""; position: absolute; inset: -4px; border-radius: 50%; }
      .ic-btn:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.14); }
      .ic-btn:active { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.22); }
      .ic-btn[aria-pressed="true"] { color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 16%, transparent); }
      .hero { padding: 4px 24px 12px; }
      .hero-title { margin: 0; font-size: 26px; font-weight: 700; line-height: 32px; letter-spacing: -0.02em; color: var(--primary-text-color); }
      .hero-sub { margin: 6px 0 0; font-size: 14px; line-height: 20px; color: var(--secondary-text-color); }
      .hub-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; padding: 6px 24px calc(24px + var(--safe-area-inset-bottom, 0px)); }
      .hub-card { display: flex; flex-direction: column; justify-content: space-between; align-items: flex-start; gap: 14px;
                  min-height: 112px; padding: 16px; border-radius: 16px; text-align: left; cursor: pointer;
                  font: inherit; font-size: 14px; font-weight: 600; line-height: 18px; color: var(--primary-text-color);
                  background: var(--hub-bg); border: 1px solid color-mix(in srgb, var(--divider-color) 80%, transparent);
                  --mdc-icon-size: 24px; -webkit-tap-highlight-color: transparent;
                  transition: scale 100ms, background-color 140ms, border-color 140ms; }
      .hub-card:hover { background: color-mix(in srgb, var(--primary-text-color) 10%, var(--ha-card-background, var(--card-background-color, #fff)));
                        border-color: color-mix(in srgb, var(--primary-color) 42%, var(--divider-color)); }
      .hub-card:active { scale: 0.98; }
      .hub-card ha-icon { color: var(--primary-text-color); }
      .trio { display: flex; align-items: center; }
      .trio .disc { position: relative; width: 36px; height: 36px; border-radius: 50%; overflow: hidden; flex: none;
                    box-shadow: 0 0 0 2px var(--hub-bg), 0 3px 8px rgba(0, 0, 0, 0.24); }
      .trio .disc + .disc { margin-left: -10px; }
      .fx-badge { width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center; --mdc-icon-size: 20px;
                  background: radial-gradient(circle at 30% 25%, #ffd275, #ff70a6 52%, #6d5bff 100%);
                  box-shadow: 0 3px 10px rgba(109, 91, 255, 0.36); color: #fff; }
      .fx-badge ha-icon { color: #fff; }
      .q { padding: 0 24px 10px; }
      .q input { width: 100%; box-sizing: border-box; font: inherit; font-size: 14px; padding: 10px 14px; border-radius: 999px;
                 color: var(--primary-text-color); background: var(--hub-bg); border: 1px solid var(--divider-color); }
      @media (pointer: coarse) { .q input { font-size: 16px; } }
      .q input:focus { outline: none; border-color: var(--primary-color); }
      .chips { display: flex; gap: 8px; padding: 0 24px 10px; overflow-x: auto; scrollbar-width: none;
               touch-action: pan-x pan-y; -webkit-overflow-scrolling: touch; }
      .chips::-webkit-scrollbar { display: none; }
      .chips::after { content: ""; flex: none; width: 16px; }
      .subchips { padding-top: 0; }
      .subchips .chip { min-height: 30px; padding: 4px 12px; font-size: 13px; }
      .gal { padding: 2px 24px calc(24px + var(--safe-area-inset-bottom, 0px)); }
      .sec { margin-top: 16px; }
      .sec:first-child { margin-top: 4px; }
      .sec-head { display: flex; align-items: center; gap: 6px; margin-bottom: 8px; min-height: 26px; }
      .sec-head h3 { flex: 1; margin: 0; font-size: 12px; font-weight: 600; line-height: 18px; letter-spacing: 0.08em;
                     text-transform: uppercase; color: var(--secondary-text-color); }
      .gstrip-scroll { overflow-x: auto; overflow-y: hidden; margin: 0 -24px; scrollbar-width: none;
                       overscroll-behavior-x: contain; -webkit-overflow-scrolling: touch; touch-action: pan-x pan-y; }
      .gstrip-scroll::-webkit-scrollbar { display: none; }
      .gstrip { display: inline-grid; grid-auto-flow: column; grid-template-rows: repeat(var(--grows, 1), auto);
                grid-auto-columns: var(--gcw, 178px); gap: 10px; padding: 2px 24px 8px; box-sizing: border-box; }
      @media (max-width: 600px) { .topbar { padding-top: 6px; } .gstrip { --gcw: 154px; } }
      .grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
      .row { position: relative; display: block; width: 100%; aspect-ratio: 16 / 10; padding: 0; border: 0; border-radius: 14px;
             overflow: hidden; contain: layout paint style; text-align: left; cursor: pointer; font: inherit;
             background: var(--wash, none), var(--ha-card-background, var(--card-background-color, #fff));
             box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.12), 0 2px 8px rgba(0, 0, 0, 0.16);
             transition: scale 100ms, box-shadow 140ms; -webkit-tap-highlight-color: transparent; }
      .row:hover { box-shadow: inset 0 0 0 1.5px var(--primary-color), 0 4px 12px rgba(0, 0, 0, 0.22); }
      .row:active { scale: 0.98; }
      .sw-img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; }
      .smart-strips { position: absolute; inset: 0 -14%; display: flex; transform: skewX(-14deg); pointer-events: none; }
      .smart-strips > span { flex: 1; min-width: 0; }
      .smart-strips > span + span { border-left: 1.5px solid rgba(255, 255, 255, 0.3); }
      .card-scrim { display: none; position: absolute; inset: 0; pointer-events: none;
                    background: linear-gradient(180deg, rgba(0, 0, 0, 0.04) 0%, rgba(0, 0, 0, 0.18) 52%, rgba(0, 0, 0, 0.72) 100%); }
      .row.has-photo { background: var(--ha-card-background, var(--card-background-color, #fff)); }
      .row.has-photo .card-scrim { display: block; }
      .row.has-strips { background: var(--ha-card-background, var(--card-background-color, #fff)); }
      .row.has-strips .card-scrim { display: block; background: linear-gradient(180deg, transparent 48%, rgba(0, 0, 0, 0.50) 100%); }
      .card-med { position: absolute; left: 50%; top: calc(50% - 7px); translate: -50% -50%; width: 42px; height: 42px;
                  border-radius: 50%; display: grid; place-items: center; pointer-events: none;
                  background: radial-gradient(circle at 32% 28%, rgba(255, 255, 255, 0.28), color-mix(in srgb, var(--ink) 7%, rgba(255, 255, 255, 0.12)) 72%);
                  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--ink) 15%, rgba(255, 255, 255, 0.28)), 0 2px 8px rgba(0, 0, 0, 0.10); }
      .card-ic { --mdc-icon-size: 22px; width: 22px; height: 22px; color: var(--ink); opacity: 0.92; }
      .row.has-photo .card-med { display: none; }
      .row.has-strips .card-med { --ink: #fff; background: rgba(0, 0, 0, 0.36); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
                                  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.24), 0 2px 8px rgba(0, 0, 0, 0.18); }
      .badge-24h { position: absolute; top: 8px; left: 8px; padding: 2px 7px; border-radius: 999px;
                   font-size: 10px; font-weight: 700; letter-spacing: 0.04em; line-height: 14px;
                   color: #fff; background: rgba(0, 0, 0, 0.45); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
                   box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.22); pointer-events: none; }
      .fx-dots { position: absolute; top: 8px; right: 8px; display: flex; gap: 4px; pointer-events: none; }
      .fx-dot { width: 9px; height: 9px; border-radius: 50%; box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.55), 0 1px 2px rgba(0, 0, 0, 0.35); }
      .lbl { position: absolute; left: 10px; right: 10px; bottom: 8px; font-size: 13px; font-weight: 500; line-height: 16px;
             overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--ink); }
      .row.has-photo .lbl, .row.has-strips .lbl { color: #fff; text-shadow: 0 1px 3px rgba(0, 0, 0, 0.72); }
      .empty { padding: 18px 0; font-size: 14px; color: var(--secondary-text-color); }
      .fx-new { margin-top: 18px; }
      .hub-card.wide-btn { width: 100%; min-height: 60px; flex-direction: row; align-items: center; justify-content: flex-start; gap: 12px; padding: 14px 16px; }
      /* Desktop-only scroll arrows in gallery carousel headers. */
      @media (prefers-reduced-motion: reduce) { .hub-card, .row, .ic-btn, .sbtn { transition: none !important; } }
    `,
  ];

  declare view: AddSceneView;
  declare chip: string;
  declare subChip: string;
  declare effectChip: string;
  declare searchOpen: boolean;

  hass!: HomeAssistant;
  room: AddSceneRoom;
  zid: string;
  initial: Set<string>;
  rootView: AddSceneView;
  query: string;
  onSheet: ((sheet: SheetLike) => void) | null;
  isAlive: (() => boolean) | null;
  libRes: LibraryPayload | null;
  scenes: SceneEntry[] | null;
  paletteCategories: string[];
  effectCategories: EffectCategory[];
  sheet: SheetLike | null;
  closed: boolean;
  lastHubKey: "gallery" | "effects";
  galleryCarousels: CarouselStrip[];
  searchTimer: ReturnType<typeof setTimeout> | null;
  initialScrollTop: number;
  private _cardCache: Map<string, HTMLButtonElement>;
  private _galRo: ResizeObserver | null;
  private _els: {
    backBtn: HTMLButtonElement;
    searchBtn: HTMLButtonElement;
    closeBtn: HTMLButtonElement;
    hubView: HTMLElement;
    hubSub: HTMLElement;
    hubGrid: HTMLElement;
    galView: HTMLElement;
    qWrap: HTMLElement;
    input: HTMLInputElement;
    galChips: HTMLElement;
    galSubChips: HTMLElement;
    galContent: HTMLElement;
    fxView: HTMLElement;
    fxChips: HTMLElement;
    fxContent: HTMLElement;
  } | null;

  constructor() {
    super();
    this.view = "hub";
    this.chip = "all";
    this.subChip = "all";
    this.effectChip = "all";
    this.searchOpen = false;
    this.room = { zone_id: "", name: "" };
    this.zid = "";
    this.initial = new Set();
    this.rootView = "hub";
    this.query = "";
    this.onSheet = null;
    this.isAlive = null;
    this.libRes = null;
    this.scenes = null;
    this.paletteCategories = [];
    this.effectCategories = [];
    this.sheet = null;
    this.closed = false;
    this.lastHubKey = "gallery";
    this.galleryCarousels = [];
    this.searchTimer = null;
    this.initialScrollTop = 0;
    this._cardCache = new Map();
    this._galRo = null;
    this._els = null;
  }

  configure(hass: HomeAssistant, room: AddSceneRoom, initialState: AddSceneState = {}): void {
    this.hass = hass;
    this.room = room;
    this.zid = String(room.zone_id);
    this.initial = new Set((shared.data?.zone_scenes?.[this.zid] ?? []).map((s) => s.key));
    this.view = initialState.view ?? "hub";
    this.chip = initialState.chip ?? "all";
    this.subChip = initialState.subChip ?? "all";
    this.effectChip = initialState.effectChip ?? "all";
    this.query = initialState.query ?? "";
    this.searchOpen = Boolean(initialState.searchOpen) || Boolean(String(this.query).trim());
    this.onSheet = initialState.onSheet ?? null;
    this.isAlive = initialState.isAlive ?? null;
    this.rootView = initialState.rootView || this.view;
    this.libRes = initialState.libRes ?? null;
    this.scenes = Array.isArray(this.libRes?.scenes) ? this.libRes.scenes : null;
    this.paletteCategories = Array.isArray(this.libRes?.palette_categories) ? this.libRes.palette_categories : [];
    this.effectCategories = Array.isArray(this.libRes?.effect_categories) ? this.libRes.effect_categories : [];
    this.initialScrollTop = Number(initialState.scrollTop) || 0;
  }

  viewTitle(): string {
    return this.view === "gallery"
      ? t("add_scene_gallery", this.hass)
      : this.view === "effects"
        ? t("add_scene_effects", this.hass)
        : t("add_scene_title", this.hass);
  }

  onLibraryLoaded(res: LibraryPayload): void {
    if (this.closed) return;
    this.libRes = res;
    this.scenes = Array.isArray(res?.scenes) ? res.scenes : [];
    this._cardCache.clear();
    this.paletteCategories = Array.isArray(res?.palette_categories) ? res.palette_categories : [];
    this.effectCategories = Array.isArray(res?.effect_categories) ? res.effect_categories : [];
    if (!this._els) return;
    if (this.view === "gallery") this.renderGallery();
    else if (this.view === "effects") this.renderEffects();
  }

  markClosed(): void {
    this.closed = true;
    if (this.searchTimer !== null) {
      clearTimeout(this.searchTimer);
      this.searchTimer = null;
    }
    this._galRo?.disconnect();
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    if (this.searchTimer !== null) {
      clearTimeout(this.searchTimer);
      this.searchTimer = null;
    }
    this._galRo?.disconnect();
  }

  protected override render(): TemplateResult {
    return html`
      <div class="sheet-wrap">
        <div class="topbar">
          <button
            type="button"
            class="ic-btn back-btn"
            aria-label=${t("common_back", this.hass)}
            ?hidden=${this.view === this.rootView}
            @click=${this._onBackClick}
          >
            <ha-icon icon="mdi:arrow-left"></ha-icon>
          </button>
          <span class="spacer"></span>
          <button
            type="button"
            class="ic-btn search-btn"
            aria-label=${t("common_search", this.hass)}
            ?hidden=${this.view !== "gallery"}
            @click=${this._onSearchToggle}
          >
            <ha-icon icon="mdi:magnify"></ha-icon>
          </button>
          <button type="button" class="ic-btn close-btn" aria-label=${t("common_close", this.hass)} @click=${this._onCloseClick}>
            <ha-icon icon="mdi:close"></ha-icon>
          </button>
        </div>
        <div class="view-hub" ?hidden=${this.view !== "hub"}>
          <div class="hero">
            <h2 class="hero-title">${t("add_scene_title", this.hass)}</h2>
            <p class="hero-sub"></p>
          </div>
          <div class="hub-grid"></div>
        </div>
        <div class="view-gallery" ?hidden=${this.view !== "gallery"}>
          <div class="hero"><h2 class="hero-title">${t("add_scene_gallery", this.hass)}</h2></div>
          <div class="q">
            <input
              type="search"
              placeholder=${t("add_scene_search_placeholder", this.hass)}
              aria-label=${t("common_search", this.hass)}
              autocomplete="off"
              @input=${this._onSearchInput}
            />
          </div>
          <div class="chips gal-chips"></div>
          <div class="chips subchips gal-subchips" hidden></div>
          <div class="gal gal-content"></div>
        </div>
        <div class="view-effects" ?hidden=${this.view !== "effects"}>
          <div class="hero">
            <h2 class="hero-title">${t("add_scene_effects", this.hass)}</h2>
            <p class="hero-sub">${t("add_scene_effects_sub", this.hass)}</p>
          </div>
          <div class="chips fx-chips" hidden></div>
          <div class="gal fx-content"></div>
        </div>
      </div>
    `;
  }

  protected override firstUpdated(): void {
    const $ = <T extends HTMLElement = HTMLElement>(sel: string): T => this.renderRoot.querySelector(sel) as T;
    const els = {
      backBtn: $<HTMLButtonElement>(".back-btn"),
      searchBtn: $<HTMLButtonElement>(".search-btn"),
      closeBtn: $<HTMLButtonElement>(".close-btn"),
      hubView: $(".view-hub"),
      hubSub: $(".view-hub .hero-sub"),
      hubGrid: $(".hub-grid"),
      galView: $(".view-gallery"),
      qWrap: $(".q"),
      input: $<HTMLInputElement>(".q input"),
      galChips: $(".gal-chips"),
      galSubChips: $(".gal-subchips"),
      galContent: $(".gal-content"),
      fxView: $(".view-effects"),
      fxChips: $(".fx-chips"),
      fxContent: $(".fx-content"),
    };
    this._els = els;

    els.hubSub.textContent = t("add_scene_subtitle", this.hass, { room: this.room.name });
    els.input.value = this.query;
    freeScroll(els.galChips);
    freeScroll(els.galSubChips);
    freeScroll(els.fxChips);

    for (const [key, label] of [
      ["all", t("add_scene_chip_all", this.hass)],
      ["smart", t("add_scene_chip_24hr", this.hass)],
      ["static", t("add_scene_chip_static", this.hass)],
      ["dynamic", t("add_scene_chip_dynamic", this.hass)],
    ] as const) {
      els.galChips.append(
        chipButton(
          label,
          () => {
            this.chip = key;
            this.subChip = "all";
            this.renderGallery();
          },
          { data: { chip: key } },
        ),
      );
    }

    this._galRo =
      typeof ResizeObserver === "function"
        ? new ResizeObserver(() => this.galleryCarousels.forEach((s) => s._syncScrollNav?.()))
        : null;
    this._galRo?.observe(els.galContent);

    this.setView(this.view);
    if (this.initialScrollTop > 0 && this.parentElement) {
      this.parentElement.scrollTop = this.initialScrollTop;
      if (typeof requestAnimationFrame === "function") {
        requestAnimationFrame(() => {
          if (!this.closed && this.parentElement) this.parentElement.scrollTop = this.initialScrollTop;
        });
      }
    }
  }

  private _onBackClick = (): void => {
    this.setView("hub", { moveFocus: true });
  };

  private _onCloseClick = (): void => {
    this.sheet?.close();
  };

  private _onSearchToggle = (): void => {
    if (!this._els) return;
    const { qWrap, input, searchBtn } = this._els;
    if (qWrap.hidden) {
      this.searchOpen = true;
      if (!input.value.trim()) {
        qWrap.hidden = false;
        searchBtn.setAttribute("aria-pressed", "true");
      } else {
        this.renderGallery();
      }
      input.focus();
    } else {
      const hadQuery = Boolean(input.value.trim());
      this.searchOpen = false;
      input.value = "";
      if (this.searchTimer !== null) {
        clearTimeout(this.searchTimer);
        this.searchTimer = null;
      }
      if (hadQuery) {
        this.renderGallery();
      } else {
        qWrap.hidden = true;
        searchBtn.setAttribute("aria-pressed", "false");
      }
    }
  };

  private _onSearchInput = (): void => {
    if (this.searchTimer !== null) clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => {
      this.searchTimer = null;
      this.renderGallery();
    }, 120);
  };

  private _buildSceneByKey(): Map<string, SceneEntry> {
    const map = new Map<string, SceneEntry>();
    for (const sc of [...(this.scenes || []), ...(shared.data?.zone_scenes?.[this.zid] || [])]) {
      if (sc?.key) map.set(sc.key, sc);
    }
    return map;
  }

  private _openNewEditor(kind: EditorKind, backState: AddSceneState): void {
    const nextBack: AddSceneState = { rootView: this.rootView, ...backState, onSheet: this.onSheet, isAlive: this.isAlive };
    this.sheet?.close();
    void openSceneEditor(this.hass, this.room, {
      kind,
      mode: "new",
      library: this.libRes,
      onSheet: this.onSheet,
      isAlive: this.isAlive,
      back: () => addSceneSheet(this.hass, this.room, nextBack),
    });
  }

  private _makeHubCard(label: string, visual: HTMLElement, onClick: () => void): HTMLButtonElement {
    const btn = mk("button", { type: "button", className: "hub-card" }, visual, mk("span", { textContent: label }));
    btn.addEventListener("click", onClick);
    return btn;
  }

  renderHub(): void {
    if (!this._els) return;
    const trio = makeTrioDiscs("div");
    const fxBadge = mk("span", { className: "fx-badge" }, haIcon("mdi:shimmer"));
    const galleryCard = this._makeHubCard(t("add_scene_gallery", this.hass), trio, () => this.setView("gallery", { moveFocus: true }));
    galleryCard.dataset.hub = "gallery";
    const effectsCard = this._makeHubCard(t("add_scene_effects", this.hass), fxBadge, () => this.setView("effects", { moveFocus: true }));
    effectsCard.dataset.hub = "effects";

    this._els.hubGrid.replaceChildren(
      galleryCard,
      effectsCard,
      this._makeHubCard(t("add_scene_new_dynamic", this.hass), haIcon("mdi:animation-outline"), () =>
        this._openNewEditor("dynamic", { view: "hub", rootView: this.rootView, libRes: this.libRes }),
      ),
      this._makeHubCard(t("add_scene_new_static", this.hass), haIcon("mdi:pencil"), () =>
        this._openNewEditor("static", { view: "hub", rootView: this.rootView, libRes: this.libRes }),
      ),
      this._makeHubCard(t("add_scene_new_effect", this.hass), haIcon("mdi:auto-fix"), () =>
        this._openNewEditor("effect", { view: "hub", rootView: this.rootView, libRes: this.libRes }),
      ),
      this._makeHubCard(t("add_scene_new_24hr", this.hass), haIcon("mdi:sun-clock"), () =>
        this._openNewEditor("smart", { view: "hub", rootView: this.rootView, libRes: this.libRes }),
      ),
      this._makeHubCard(t("add_scene_save_current", this.hass), haIcon("mdi:camera-outline"), () =>
        this._openNewEditor("saved", { view: "hub", rootView: this.rootView, libRes: this.libRes }),
      ),
    );
  }

  private _currentBackState(): AddSceneState {
    return {
      view: this.view,
      rootView: this.rootView,
      chip: this.chip,
      subChip: this.subChip,
      effectChip: this.effectChip,
      query: this._els?.input.value ?? this.query,
      searchOpen: this.searchOpen,
      libRes: this.libRes,
      scrollTop: this.parentElement?.scrollTop || 0,
    };
  }

  private _makeSceneCard(
    scene: SceneEntry,
    { showPresets = false, sceneByKey = null }: { showPresets?: boolean; sceneByKey?: Map<string, SceneEntry> | null } = {},
  ): HTMLButtonElement {
    const row = mk("button", { type: "button", className: "row" });
    row.dataset.key = scene.key;
    const imgUrl = sceneImageUrl(scene);
    const icon = sceneIcon(scene);
    if (imgUrl) {
      row.innerHTML = `<span class="card-scrim"></span><span class="lbl"></span>`;
      const imgProps: Partial<HTMLImageElement> = { className: "sw-img", alt: "" };
      if (!decodedSceneImages.has(imgUrl)) {
        imgProps.loading = "lazy";
        imgProps.decoding = "async";
      }
      const img = mk("img", imgProps);
      row.classList.add("has-photo");
      img.addEventListener("load", () => decodedSceneImages.add(imgUrl), { once: true });
      img.addEventListener(
        "error",
        () => {
          img.remove();
          row.classList.remove("has-photo");
          if (!row.querySelector(".card-med")) {
            const ic = haIcon(icon);
            ic.className = "card-ic";
            row.insertBefore(mk("span", { className: "card-med" }, ic), row.querySelector(".lbl"));
          }
        },
        { once: true },
      );
      img.src = imgUrl;
      row.prepend(img);
    } else {
      row.innerHTML = `<span class="card-scrim"></span><span class="card-med"><ha-icon class="card-ic"></ha-icon></span><span class="lbl"></span>`;
      row.querySelector(".card-ic")?.setAttribute("icon", icon);
      if (scene.kind === "smart" && sceneByKey) {
        const stops = smartCardSlotStops(scene, sceneByKey);
        if (stops.length >= 2) {
          row.classList.add("has-strips");
          const strips = mk(
            "span",
            { className: "smart-strips" },
            ...stops.map((stop) => {
              const pane = mk("span");
              pane.style.background = `${sceneLook(stop.colours, { bri: stop.bri })["--wash"]}, var(--ha-card-background, var(--card-background-color, #fff))`;
              return pane;
            }),
          );
          row.prepend(strips);
        }
      }
    }
    if (scene.kind === "smart") row.append(mk("span", { className: "badge-24h", textContent: t("add_scene_badge_24h", this.hass) }));
    if (showPresets && scene.kind === "effect" && Array.isArray(scene.presets) && scene.presets.length > 1) {
      row.append(
        mk(
          "span",
          { className: "fx-dots" },
          ...scene.presets.slice(0, 4).map((p) => {
            const dot = mk("span", { className: "fx-dot" });
            dot.style.background = `rgb(${rawEffectChip(p).join(", ")})`;
            return dot;
          }),
        ),
      );
    }
    const lbl = row.querySelector(".lbl");
    if (lbl) lbl.textContent = scene.name || scene.key;
    for (const [name, value] of Object.entries(
      sceneLook(sceneColours(scene), { raw: scene.kind === "effect", bri: sceneBri(scene) }),
    )) {
      row.style.setProperty(name, value);
    }
    row.addEventListener("click", () => {
      const savedState: AddSceneState = { ...this._currentBackState(), onSheet: this.onSheet, isAlive: this.isAlive };
      this.sheet?.close();
      void openSceneEditor(this.hass, this.room, {
        scene,
        mode: "add",
        library: this.libRes,
        onSheet: this.onSheet,
        isAlive: this.isAlive,
        back: () => addSceneSheet(this.hass, this.room, savedState),
      });
    });
    return row;
  }

  private _getSceneCard(
    scene: SceneEntry,
    opts: { showPresets?: boolean; sceneByKey?: Map<string, SceneEntry> | null } = {},
    used: Set<string> | null = null,
  ): HTMLButtonElement {
    const baseKey = `${scene.key}:${opts.showPresets ? 1 : 0}`;
    let cacheKey = baseKey;
    if (used) {
      let n = 0;
      while (used.has(cacheKey)) cacheKey = `${baseKey}#${++n}`;
      used.add(cacheKey);
    }
    let row = this._cardCache.get(cacheKey);
    if (!row) {
      row = this._makeSceneCard(scene, opts);
      this._cardCache.set(cacheKey, row);
    }
    return row;
  }

  private _subChipLabel(key: string, fallback: string): string {
    if (key === "all") return t("common_all", this.hass);
    if (key === "__custom__") return t("common_custom", this.hass);
    return fallback;
  }

  private _sectionTitle(key: string, fallback: string): string {
    if (key === "smart" || key === "all_day") return t("lib_all_day_scenes", this.hass);
    if (key === "custom_smart") return t("lib_custom_24hr", this.hass);
    if (key === "defaults") return t("lib_defaults", this.hass);
    if (key === "custom_static") return t("lib_custom_static", this.hass);
    if (key === "custom_dynamic" || key === "custom" || key === "__custom__") return t("common_custom", this.hass);
    if (key === "__other__") return t("add_scene_effects", this.hass);
    return fallback;
  }

  renderGallery(): void {
    if (!this._els) return;
    const { input, qWrap, searchBtn, galSubChips, galChips, galContent } = this._els;
    const q = input.value.trim().toLowerCase();
    qWrap.hidden = !(this.searchOpen || q);
    searchBtn.setAttribute("aria-pressed", String(!qWrap.hidden));
    const available = this.scenes ? groupLibraryScenes(this.scenes, this.initial).filter((s) => s.kind !== "effect") : [];
    const sceneByKey = this.scenes ? this._buildSceneByKey() : null;
    const subItems = subCategoriesForSplit(this.chip, available, this.paletteCategories);
    if (this.subChip !== "all" && !subItems.some(([k]) => k === this.subChip)) this.subChip = "all";
    galSubChips.hidden = this.chip !== "dynamic" || subItems.length <= 1;
    galSubChips.replaceChildren(
      ...subItems.map(([key, label]) =>
        chipButton(
          this._subChipLabel(key, label),
          () => {
            this.subChip = key;
            this.renderGallery();
          },
          { pressed: key === this.subChip, data: { subchip: key } },
        ),
      ),
    );
    galChips.querySelectorAll<HTMLElement>(".chip").forEach((el) => {
      el.setAttribute("aria-pressed", String(el.dataset.chip === this.chip));
    });

    const used = new Set<string>();
    const flatMode = Boolean(q) || (this.chip === "dynamic" && this.subChip !== "all");
    if (flatMode) {
      this.galleryCarousels = [];
      const found = available.filter(
        (s) =>
          (this.chip === "all" || librarySceneSplit(s) === this.chip) &&
          matchesSubCategory(s, this.chip, this.subChip) &&
          matchesLibrarySearch(s, q),
      );
      if (!this.scenes) {
        galContent.replaceChildren();
        return;
      }
      if (!found.length) {
        galContent.replaceChildren(mk("div", { className: "empty", textContent: t("add_scene_no_matching_scenes", this.hass) }));
        return;
      }
      galContent.replaceChildren(
        mk("div", { className: "grid-2" }, ...found.map((s) => this._getSceneCard(s, { sceneByKey }, used))),
      );
      return;
    }

    const sections = buildGallerySections(available, this.paletteCategories, { chip: this.chip });
    if (!this.scenes) {
      this.galleryCarousels = [];
      galContent.replaceChildren();
      return;
    }
    if (!sections.length) {
      this.galleryCarousels = [];
      galContent.replaceChildren(mk("div", { className: "empty", textContent: t("add_scene_no_matching_scenes", this.hass) }));
      return;
    }
    const carousels: CarouselStrip[] = [];
    galContent.replaceChildren(
      ...sections.map((section) => {
        const cards = section.scenes.map((s) => this._getSceneCard(s, { sceneByKey }, used));
        const { wrap, strip } = gallerySection(this._sectionTitle(section.key, section.title), cards, {
          carousel: section.carousel,
          lang: this.hass,
        });
        if (strip) carousels.push(strip as CarouselStrip);
        return wrap;
      }),
    );
    this.galleryCarousels = carousels;
    if (carousels.length && typeof requestAnimationFrame === "function") {
      requestAnimationFrame(() => carousels.forEach((s) => s._syncScrollNav?.()));
    }
  }

  renderEffects(): void {
    if (!this._els) return;
    const { fxChips, fxContent } = this._els;
    const available = this.scenes ? groupLibraryScenes(this.scenes, this.initial).filter((s) => s.kind === "effect") : [];
    const subItems = subCategoriesForSplit("effect", available, this.paletteCategories, this.effectCategories);
    if (this.effectChip !== "all" && !subItems.some(([k]) => k === this.effectChip)) this.effectChip = "all";
    fxChips.hidden = subItems.length <= 1;
    fxChips.replaceChildren(
      ...subItems.map(([key, label]) =>
        chipButton(
          this._subChipLabel(key, label),
          () => {
            this.effectChip = key;
            this.renderEffects();
          },
          { pressed: key === this.effectChip, data: { fxchip: key } },
        ),
      ),
    );

    const allSections = buildEffectSections(available, this.effectCategories);
    const filtered = this.effectChip === "all" ? allSections : allSections.filter((sec) => sec.key === this.effectChip);
    const used = new Set<string>();
    const nodes: HTMLElement[] = [];
    if (this.scenes && !filtered.length) {
      nodes.push(
        mk("div", {
          className: "empty",
          textContent: t(available.length ? "add_scene_no_matching_effects" : "add_scene_all_effects_in_room", this.hass),
        }),
      );
    } else {
      for (const section of filtered) {
        const cards = section.scenes.map((s) => this._getSceneCard(s, { showPresets: true }, used));
        nodes.push(gallerySection(this._sectionTitle(section.key, section.title), cards, { lang: this.hass }).wrap);
      }
    }
    const newFxBtn = this._makeHubCard(t("add_scene_new_effect", this.hass), haIcon("mdi:auto-fix"), () =>
      this._openNewEditor("effect", {
        view: "effects",
        rootView: this.rootView,
        effectChip: this.effectChip,
        libRes: this.libRes,
        scrollTop: this.parentElement?.scrollTop || 0,
      }),
    );
    newFxBtn.classList.add("wide-btn");
    nodes.push(mk("div", { className: "fx-new" }, newFxBtn));
    fxContent.replaceChildren(...nodes);
  }

  setView(next: AddSceneView, { moveFocus = false }: { moveFocus?: boolean } = {}): void {
    this.view = next;
    if (next === "gallery" || next === "effects") this.lastHubKey = next;
    this.sheet?.setWide?.(next !== "hub");
    this.sheet?._dialog?.setAttribute("aria-label", this.viewTitle());
    if (!this._els) return;
    const { backBtn, searchBtn, hubView, galView, fxView, hubGrid, closeBtn } = this._els;
    backBtn.hidden = next === this.rootView;
    searchBtn.hidden = next !== "gallery";
    hubView.hidden = next !== "hub";
    galView.hidden = next !== "gallery";
    fxView.hidden = next !== "effects";
    if (this.parentElement) this.parentElement.scrollTop = 0;
    if (next === "hub") this.renderHub();
    else if (next === "gallery") this.renderGallery();
    else this.renderEffects();
    if (moveFocus) {
      if (next === "hub") {
        (hubGrid.querySelector<HTMLElement>(`[data-hub="${this.lastHubKey}"]`) || closeBtn).focus();
      } else {
        (!backBtn.hidden ? backBtn : closeBtn).focus();
      }
    }
  }
}

if (typeof customElements !== "undefined" && !customElements.get("scenic-zha-add-scene")) {
  customElements.define("scenic-zha-add-scene", ScenicZhaAddScene);
}

function addSceneSheet(hass: HomeAssistant, room: AddSceneRoom, initialState: AddSceneState = {}): SheetLike {
  if (typeof customElements !== "undefined" && !customElements.get("scenic-zha-add-scene")) {
    customElements.define("scenic-zha-add-scene", ScenicZhaAddScene);
  }
  const el = document.createElement("scenic-zha-add-scene") as ScenicZhaAddScene;
  el.configure(hass, room, initialState);
  const sheet = openSheet({ title: "", label: el.viewTitle(), body: el, footer: null, wide: el.view !== "hub" });
  el.sheet = sheet;
  sheet.addEventListener("close", () => el.markClosed());

  if (!el.libRes) {
    hass.callWS({ type: `${DOMAIN}/library`, zone_id: el.zid }).then(
      (res) => el.onLibraryLoaded(res),
      (err) => {
        if (!el.closed) toast(errorText(err, hass));
      },
    );
  }
  initialState.onSheet?.(sheet);
  return sheet;
}

export { ScenicZhaAddScene, TRIO_GRADIENTS, addSceneSheet, makeTrioDiscs, smartCardSlotStops };
