import { css, html, nothing, type CSSResultGroup, type PropertyDeclarations, type PropertyValues, type TemplateResult } from "lit";
import { styleMap } from "lit/directives/style-map.js";
import { ScenicZhaCard } from "./base-card.ts";
import { isDynamicScene, sceneBri, sceneColours, sceneLook } from "./colors.ts";
import { DOMAIN, PENDING_MS, sceneIcon } from "./constants.ts";
import { t } from "./i18n.ts";
import { decodedSceneImages, sceneImageUrl } from "./images.ts";
import { isDeliveryError, isLightOffline, isStateUnavailable, markLightUnresponsive } from "./offline.ts";
import { pickedTiles, sceneTiles, shared } from "./state.ts";
import { catchToast, refreshBars } from "./store.ts";
import { TACTILE_CSS } from "./styles.ts";
import type { HomeAssistant, PickedTileEntry, SceneEntry, SceneTileConfig } from "./types.ts";

// ---- Scene tile ----------------------------------------------------------

export class ScenicZhaSceneTile extends ScenicZhaCard implements PickedTileEntry {
  static override styles: CSSResultGroup = [
    TACTILE_CSS,
    css`
      :host {
        display: block;
        height: 100%;
        --card-bg: var(--tt-card);
      }
      /* Hue-style scene tile: calm elevated card with centered circular medallion;
         when running, the whole tile illuminates in the scene's light colour. */
      .t {
        position: relative;
        box-sizing: border-box;
        height: 100%;
        border-radius: 16px;
        cursor: pointer;
        padding: 0;
        container-type: inline-size;
        user-select: none;
        -webkit-user-select: none;
        -webkit-tap-highlight-color: transparent;
        background: var(--card-bg);
        box-shadow: var(--tt-rim), var(--tt-raise);
        transition: translate 120ms, scale 120ms, box-shadow 160ms, background 180ms;
      }
      .t.unavailable {
        opacity: 0.48;
        filter: grayscale(0.8);
        cursor: default;
        box-shadow: var(--tt-rim);
      }
      :host([editing]) .t.unavailable {
        opacity: 1;
        filter: none;
      }
      .t-main {
        box-sizing: border-box;
        width: 100%;
        height: 100%;
        border: 0;
        border-radius: inherit;
        background: none;
        color: inherit;
        font: inherit;
        cursor: inherit;
        padding: 12px 8px 10px;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: flex-start;
        gap: 8px;
        text-align: center;
      }
      .t-main:focus {
        outline: none;
      }
      .t-main:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      :host(:not([editing])) .t:not(.unavailable):active:not(:has(.pp:active)) {
        translate: 0 2px;
        scale: 0.985;
        box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.08), var(--tt-sink);
      }
      .t.run {
        background: var(--wash, none), var(--card-bg);
        box-shadow:
          0 0 0 1.5px color-mix(in srgb, var(--c0) 55%, rgba(255, 255, 255, 0.4)),
          0 10px 24px -8px color-mix(in srgb, var(--c0) 58%, transparent),
          inset 0 1px 0 rgba(255, 255, 255, 0.35);
      }
      .t.run::after {
        content: "";
        position: absolute;
        inset: 0;
        border-radius: inherit;
        pointer-events: none;
        background: radial-gradient(circle at 50% 35%, rgba(255, 255, 255, 0.28), transparent 72%);
        opacity: 0;
        animation: breathe 5s ease-in-out infinite;
      }
      @keyframes breathe {
        50% {
          opacity: 0.7;
        }
      }
      @media (prefers-reduced-motion: reduce) {
        .t.run::after {
          animation: none;
          opacity: 0;
        }
        .t,
        .pp,
        .med {
          transition: none !important;
        }
      }
      :host(:not([editing])) .t.run:not(.unavailable):active:not(:has(.pp:active)) {
        box-shadow:
          0 0 0 1.5px color-mix(in srgb, var(--c0) 55%, rgba(255, 255, 255, 0.4)),
          var(--tt-sink);
      }
      .med {
        position: relative;
        width: 56px;
        height: 56px;
        border-radius: 50%;
        flex: none;
        overflow: hidden;
        display: grid;
        place-items: center;
        background: var(--swatch, var(--wash, none)), var(--card-bg);
        box-shadow:
          0 3px 10px rgba(0, 0, 0, 0.22),
          inset 0 0 0 1px rgba(255, 255, 255, 0.16);
        transition: width 140ms, height 140ms, box-shadow 160ms;
      }
      .t.img .med {
        background: var(--card-bg);
      }
      .t.run .med {
        box-shadow:
          0 4px 14px rgba(0, 0, 0, 0.26),
          0 0 0 2px rgba(255, 255, 255, 0.5);
      }
      .photo {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
        object-fit: cover;
        border-radius: 50%;
        opacity: 0;
      }
      .photo.ready {
        opacity: 1;
      }
      .icon {
        --mdc-icon-size: 26px;
        width: 26px;
        height: 26px;
        display: flex;
        align-items: center;
        justify-content: center;
        color: var(--ink);
        filter: drop-shadow(0 1px 2px rgba(0, 0, 0, 0.2));
      }
      .t.img .icon {
        display: none;
      }
      .meta {
        width: 100%;
        min-width: 0;
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 2px;
      }
      .name {
        width: 100%;
        font-size: 13px;
        font-weight: 500;
        line-height: 16px;
        display: -webkit-box;
        -webkit-box-orient: vertical;
        -webkit-line-clamp: 2;
        overflow: hidden;
        overflow-wrap: break-word;
        color: var(--primary-text-color);
      }
      .t.run .name {
        color: var(--ink);
      }
      .now {
        display: none;
        width: 100%;
        font-size: 11px;
        line-height: 13px;
        font-variant-numeric: tabular-nums;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
        color: var(--secondary-text-color);
      }
      .t.step .now {
        display: block;
      }
      .t.step .name {
        -webkit-line-clamp: 1;
      }
      .t.run .now {
        color: color-mix(in srgb, var(--ink) 78%, transparent);
      }
      /* Hue-style pause/play overlay centered directly over the circular medallion,
         semi-opaque so the scene photo or gradient remains visible underneath. */
      :host(:not([editing])) .t.run.dyn .icon {
        opacity: 0;
      }
      .pp {
        display: none;
        position: absolute;
        z-index: 3;
        top: 12px;
        left: 50%;
        translate: -50% 0;
        width: 56px;
        height: 56px;
        padding: 0;
        border: 0;
        border-radius: 50%;
        place-items: center;
        --mdc-icon-size: 28px;
        cursor: pointer;
        background: rgba(0, 0, 0, 0.24);
        color: rgba(255, 255, 255, 0.88);
        -webkit-backdrop-filter: blur(1px);
        backdrop-filter: blur(1px);
        box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.24);
        -webkit-tap-highlight-color: transparent;
        transition:
          width 140ms,
          height 140ms,
          background-color 140ms,
          color 140ms,
          scale 80ms,
          translate 80ms,
          box-shadow 120ms;
      }
      .pp ha-icon {
        filter: drop-shadow(0 1px 4px rgba(0, 0, 0, 0.45));
      }
      .pp:hover {
        background: rgba(0, 0, 0, 0.34);
        color: rgba(255, 255, 255, 0.96);
      }
      .pp:active {
        translate: -50% 1px;
        scale: 0.95;
        background: rgba(0, 0, 0, 0.42);
        box-shadow: inset 0 2px 5px rgba(0, 0, 0, 0.32);
      }
      .pp:focus {
        outline: none;
      }
      .pp:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .run.dyn .pp {
        display: grid;
      }
      :host([editing]) .t {
        cursor: grab;
        box-shadow: var(--tt-rim), var(--tt-raise);
        -webkit-touch-callout: none;
      }
      :host([editing]) .t-main {
        gap: 6px;
        padding-top: 10px;
      }
      :host([editing]) .name {
        display: block;
        white-space: nowrap;
        text-overflow: ellipsis;
      }
      :host([editing]) .pp,
      :host([editing]) .now {
        display: none !important;
      }
      :host(.dragging) .t {
        cursor: grabbing;
        scale: 1.04;
        box-shadow:
          var(--tt-rim),
          0 12px 28px -8px rgba(0, 0, 0, 0.45);
      }
      @container (max-width: 108px) {
        .med {
          width: 50px;
          height: 50px;
        }
        .pp {
          width: 50px;
          height: 50px;
          --mdc-icon-size: 26px;
        }
        .name {
          font-size: 12px;
          line-height: 15px;
        }
        .now {
          font-size: 10.5px;
        }
      }
    `,
  ];

  static override properties: PropertyDeclarations = {
    _scene: { state: true },
    _pickedActive: { state: true },
    _imgFailed: { state: true },
    _imgReady: { state: true },
    _pendingPaused: { state: true },
  };

  declare _scene: SceneEntry | null;
  declare _pickedActive: boolean;
  declare _imgFailed: boolean;
  declare _imgReady: boolean;
  declare _pendingPaused: boolean | null;

  _imgUrl: string | null;
  _picked: ReturnType<typeof setTimeout> | null;
  _pickedToken: object | null;
  _pickedKey: string | null;
  _sceneKey: string | null;

  constructor() {
    super();
    this._scene = null;
    this._pickedActive = false;
    this._imgFailed = false;
    this._imgReady = false;
    this._pendingPaused = null;
    this._imgUrl = null;
    this._picked = null;
    this._pickedToken = null;
    this._pickedKey = null;
    this._sceneKey = null;
  }

  private get _tileConfig(): SceneTileConfig | null {
    return this._config as SceneTileConfig | null;
  }

  protected override _validate(config: Record<string, unknown>): void {
    const cfg = config as Partial<SceneTileConfig>;
    if (!cfg?.scene || typeof cfg.scene.key !== "string" || !cfg.scene.key) {
      throw new Error("scene with key is required");
    }
    const nextScene: SceneEntry = {
      ...cfg.scene,
      name: cfg.scene.name || cfg.scene.key,
    };
    const nextUrl = sceneImageUrl(nextScene);
    if (nextUrl !== this._imgUrl) {
      this._imgUrl = nextUrl;
      this._imgFailed = false;
      this._imgReady = Boolean(nextUrl && decodedSceneImages.has(nextUrl));
    }
    this._scene = nextScene;
  }

  override getCardSize(): number {
    return 2;
  }

  get scene(): SceneEntry {
    return this._scene as SceneEntry;
  }

  // The lamp this tile starts the scene on (ScenicZhaLightPicker), or null for the room.
  get _lamp(): string | null {
    return this._tileConfig?.target?.kind === "lamp" ? this._tileConfig.target.entity_id : null;
  }

  override connectedCallback(): void {
    super.connectedCallback();
    sceneTiles.add(this);
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    queueMicrotask(() => {
      if (!this.isConnected) {
        sceneTiles.delete(this);
        this._settle();
      }
    });
  }

  override refreshShared(): void {
    this._pendingPaused = null;
    this.requestUpdate();
  }

  _update(): void {
    this.requestUpdate();
  }

  protected override _onHass(_hass: HomeAssistant | null, _prev: HomeAssistant | null): void {
    this._pendingPaused = null;
  }

  protected override _watching(): string[] {
    const cfg = this._tileConfig;
    if (!cfg) return [];
    return [
      ...new Set(
        [
          cfg.select_entity_id,
          cfg.room_light,
          cfg.dynamic_switch,
          this._lamp,
          ...(Array.isArray(cfg.member_entities) ? cfg.member_entities : []),
        ].filter((id): id is string => Boolean(id)),
      ),
    ];
  }

  _unavailable(): boolean {
    const cfg = this._tileConfig;
    if (!cfg || !this._hass) return false;
    const lamp = this._lamp;
    if (lamp) return isLightOffline(lamp, this._hass.states[lamp]);
    const members =
      Array.isArray(cfg.member_entities) && cfg.member_entities.length ? cfg.member_entities : null;
    if (members && members.every((id) => isLightOffline(id, this._hass?.states[id]))) return true;
    const light = cfg.room_light;
    if (!light) return false;
    return members ? isStateUnavailable(this._hass.states[light]) : isLightOffline(light, this._hass.states[light]);
  }

  // Running: the room's select shows this scene and the room is on, or the lamp's own scene is this one and it is on.
  _marked(): boolean {
    const cfg = this._tileConfig;
    const scene = this._scene;
    if (!cfg || !scene || !this._hass || this._unavailable()) return false;
    const lamp = this._lamp;
    if (lamp) {
      return shared.data?.lamp_scenes?.[lamp]?.key === scene.key && this._hass.states[lamp]?.state === "on";
    }
    const id = cfg.select_entity_id;
    const st = id ? this._hass.states[id] : undefined;
    const light = cfg.room_light;
    return Boolean(
      st &&
        !isStateUnavailable(st) &&
        st.state === scene.name &&
        (!light || this._hass.states[light]?.state === "on"),
    );
  }

  // Pause or play: the zone's dynamic switch for a room, the lamp's own scene in ScenicZhaLightPicker.
  // Returns whether the scene is paused now, or null when there is nothing to pause.
  private _paused(): boolean | null {
    const cfg = this._tileConfig;
    const scene = this._scene;
    if (!cfg || !scene) return null;
    const dynamic = isDynamicScene(scene);
    if (!dynamic || !this._hass) return null;
    if (this._lamp) {
      const own = shared.data?.lamp_scenes?.[this._lamp];
      return own?.can_pause ? Boolean(own.paused) : null;
    }
    const st = cfg.dynamic_switch ? this._hass.states[cfg.dynamic_switch]?.state : undefined;
    return st === "on" || st === "off" ? st === "off" : null;
  }

  private _onPauseClick(ev: Event): void {
    ev.stopPropagation();
    this._pause();
  }

  private _pause(): void {
    const cfg = this._tileConfig;
    if (!cfg || !this._hass || this._unavailable()) return;
    const paused = this._paused();
    if (paused === null) return;
    this._pendingPaused = !paused;
    const lamp = this._lamp;
    const done = lamp
      ? this._hass.callWS({
          type: `${DOMAIN}/set_playing`,
          zone_id: String(cfg.zone_id ?? ""),
          entity_id: lamp,
          playing: paused,
        })
      : cfg.dynamic_switch
        ? this._hass.callService("switch", paused ? "turn_on" : "turn_off", {}, { entity_id: cfg.dynamic_switch })
        : null;
    if (done) {
      catchToast(done, (err) => {
        this._pendingPaused = null;
        if (lamp && isDeliveryError(err) && this._hass) {
          markLightUnresponsive(this._hass, lamp, { report: false });
        } else {
          this.requestUpdate();
        }
      });
    }
  }

  private _onMainClick(ev: Event): void {
    ev.stopPropagation();
    this._press();
  }

  private _onCardClick(ev: Event): void {
    const target = ev.target as Element | null;
    if (target?.closest(".pp")) return;
    ev.stopPropagation();
    this._press();
  }

  private _press(): void {
    const cfg = this._tileConfig;
    const scene = this._scene;
    if (!cfg || !scene || !this._hass || this.hasAttribute("editing") || this._unavailable()) return;
    const lamp = this._lamp;
    const members = Array.isArray(cfg.member_entities) ? cfg.member_entities : null;
    const singleTarget = lamp || (members?.length === 1 ? members[0] : null);
    const key = lamp || String(cfg.zone_id ?? cfg.select_entity_id ?? "");
    const last = pickedTiles.get(key);
    if (last && last !== this) {
      last._settle(false);
      last._update();
    }
    this._pickedKey = key;
    pickedTiles.set(key, this);
    if (this._picked != null) clearTimeout(this._picked);
    const token = (this._pickedToken = {});
    this._pickedActive = true;
    this._picked = setTimeout(() => {
      this._settle();
      this.requestUpdate();
    }, PENDING_MS);
    const call = lamp
      ? this._hass.callWS({
          type: `${DOMAIN}/start_lamp_scene`,
          zone_id: String(cfg.zone_id ?? ""),
          entity_id: lamp,
          scene_key: scene.key,
        })
      : scene.scene_entity_id
        ? this._hass.callService("scene", "turn_on", {}, { entity_id: scene.scene_entity_id })
        : cfg.select_entity_id
          ? this._hass.callService("select", "select_option", { option: scene.name }, { entity_id: cfg.select_entity_id })
          : null;
    if (call) {
      catchToast(call, (err) => {
        if (this._pickedToken === token) this._settle();
        if (singleTarget && isDeliveryError(err) && this._hass) {
          markLightUnresponsive(this._hass, singleTarget, { report: false });
        } else {
          this.requestUpdate();
        }
      });
    }
    this.requestUpdate();
    refreshBars(key);
  }

  _settle(notify = true): void {
    if (this._picked != null) clearTimeout(this._picked);
    this._picked = null;
    this._pickedToken = null;
    this._pickedActive = false;
    const key = this._pickedKey;
    if (key && pickedTiles.get(key) === this) {
      pickedTiles.delete(key);
      if (notify) refreshBars(key);
    }
  }

  private _onImgLoad(): void {
    if (!this._imgUrl) return;
    decodedSceneImages.add(this._imgUrl);
    this._imgReady = true;
  }

  private _onImgError(): void {
    if (!this._imgUrl) return;
    this._imgFailed = true;
  }

  protected override willUpdate(_changed: PropertyValues): void {
    if (!this._scene || !this._hass) return;
    const unavailable = this._unavailable();
    if (unavailable) this._settle();
    const actual = this._marked();
    if (actual) this._settle();
  }

  protected override updated(_changed: PropertyValues): void {
    if (this._imgUrl && !this._imgFailed && !this._imgReady) {
      const img = this.renderRoot.querySelector<HTMLImageElement>(".photo");
      if (img?.complete && img.naturalWidth > 0) {
        decodedSceneImages.add(this._imgUrl);
        this._imgReady = true;
      }
    }
  }

  protected override render(): TemplateResult | typeof nothing {
    const cfg = this._tileConfig;
    const scene = this._scene;
    if (!cfg || !scene) return nothing;

    const rgbs = sceneColours(scene);
    const raw = scene.kind === "effect";
    const bri = sceneBri(scene);
    const look = sceneLook(rgbs, { raw, bri });

    const hasHass = Boolean(this._hass);
    const unavailable = hasHass ? this._unavailable() : false;
    const actual = hasHass ? this._marked() : false;
    const marked = hasHass && !unavailable && (actual || this._pickedActive);

    let step = "";
    if (hasHass && scene.kind === "smart") {
      const id = cfg.select_entity_id;
      const st = id ? this._hass?.states[id] : undefined;
      const slotAttr = typeof st?.attributes?.smart_scene_slot === "string" ? st.attributes.smart_scene_slot : "";
      step = scene.slot_label || (actual ? slotAttr : "") || "";
    }

    const rawPaused = !hasHass || unavailable ? null : this._paused();
    const paused = rawPaused === null ? null : (this._pendingPaused ?? rawPaused);
    const ppLabel = paused === null ? "" : paused ? t("scene_play", this._hass) : t("scene_pause", this._hass);
    const ppIcon = paused ? "mdi:play" : "mdi:pause";

    const showImg = Boolean(this._imgUrl && !this._imgFailed);
    const imgReady = showImg && (this._imgReady || (this._imgUrl ? decodedSceneImages.has(this._imgUrl) : false));
    const iconName = showImg ? null : sceneIcon(scene);

    const editing = this.hasAttribute("editing");
    const title = unavailable
      ? t("scene_title_unavailable", this._hass, { name: scene.name })
      : marked
        ? t("scene_title_current", this._hass, { name: scene.name })
        : scene.name;

    const cardClasses = [
      "t",
      marked ? "run" : "",
      unavailable ? "unavailable" : "",
      showImg ? "img" : "",
      step ? "step" : "",
      paused !== null ? "dyn" : "",
    ]
      .filter(Boolean)
      .join(" ");

    return html`
      <div class=${cardClasses} style=${styleMap(look)} @click=${this._onCardClick}>
        <button
          type="button"
          class="t-main"
          ?disabled=${unavailable && !editing}
          aria-pressed=${String(marked)}
          title=${title}
          @click=${this._onMainClick}
        >
          <div class="med">
            <img
              class=${imgReady ? "photo ready" : "photo"}
              alt=""
              width="56"
              height="56"
              ?hidden=${!showImg}
              src=${showImg && this._imgUrl ? this._imgUrl : nothing}
              @load=${this._onImgLoad}
              @error=${this._onImgError}
            />
            <ha-icon class="icon" icon=${iconName ?? nothing}></ha-icon>
          </div>
          <div class="meta">
            <span class="name">${scene.name}</span>
            <span class="now">${step}</span>
          </div>
        </button>
        <button
          type="button"
          class="pp"
          ?disabled=${unavailable}
          aria-label=${ppLabel || nothing}
          title=${ppLabel || nothing}
          @click=${this._onPauseClick}
        >
          <ha-icon icon=${ppIcon}></ha-icon>
        </button>
        <slot></slot>
      </div>
    `;
  }
}
