import { cleanRgb, rawEffectChip, sceneBri, sceneColours, sceneLook } from "./colors.js";
import { DOMAIN, haIcon, mk } from "./constants.js";
import { decodedSceneImages, sceneImageUrl } from "./images.js";
import { buildEffectSections, buildGallerySections, groupLibraryScenes, librarySceneSplit, matchesLibrarySearch, matchesSubCategory, normalizeSmartSlot, subCategoriesForSplit } from "./library.js";
import { openSceneEditor } from "./scene-editor.js";
import { chipButton, gallerySection, openSheet } from "./sheet.js";
import { shared } from "./state.js";
import { errorText, toast } from "./store.js";
import { CHIP_CSS, SNAV_CSS, freeScroll } from "./ui.js";

const TRIO_GRADIENTS = [
  "linear-gradient(135deg, #c9b6f0, #7a6bc4)",
  "linear-gradient(135deg, #f3c4b2, #a86c6d)",
  "linear-gradient(135deg, #f5e29f, #4c9da8)",
];

function makeTrioDiscs(tag = "span") {
  const trio = mk(tag, { className: "trio" });
  for (const bg of TRIO_GRADIENTS) {
    const disc = mk("span", { className: "disc" });
    disc.style.background = bg;
    trio.append(disc);
  }
  return trio;
}

function smartCardSlotStops(scene, sceneByKey) {
  if (!scene || scene.kind !== "smart" || !Array.isArray(scene.slots) || scene.slots.length < 2 || !sceneByKey) {
    return [];
  }
  const lookup = (key) => (sceneByKey instanceof Map ? sceneByKey.get(key) : sceneByKey?.[key]) || null;
  const slotOrder = (slot) => {
    const rawH = slot.kind === "time"
      ? slot.hour + slot.minute / 60
      : (slot.kind === "sunrise" ? 6 : 18.5) + (slot.offset_minutes || 0) / 60;
    const modH = ((rawH % 24) + 24) % 24;
    return modH < 5 ? modH + 24 : modH;
  };
  const sorted = scene.slots
    .map((raw, idx) => ({ slot: normalizeSmartSlot(raw), idx }))
    .sort((a, b) => slotOrder(a.slot) - slotOrder(b.slot) || a.idx - b.idx)
    .map((entry) => entry.slot);
  const sampled = sorted.length <= 4
    ? sorted
    : [0, 1, 2, 3].map((i) => sorted[Math.round((i * (sorted.length - 1)) / 3)]);
  const stops = [];
  for (const slot of sampled) {
    const target = lookup(slot.scene_key);
    if (!target) continue;
    const rawColours = sceneColours(target, null);
    const colours = Array.isArray(rawColours)
      ? rawColours.map(cleanRgb).filter(Boolean)
      : [];
    if (!colours.length) continue;
    stops.push({ colours, bri: sceneBri(target) });
  }
  return stops.length >= 2 ? stops : [];
}

// Three-view Hue-style Add scene flow: "hub" ("Add a scene"), "gallery" ("Scene gallery"
// with categorized 1-or-2-row horizontal carousels), and "effects" (dedicated Effects picker).
function addSceneSheet(hass, room, initialState = {}) {
  const zid = String(room.zone_id);
  const initial = new Set((shared.data?.zone_scenes?.[zid] ?? []).map((s) => s.key));
  let { view = "hub", chip = "all", subChip = "all", effectChip = "all", query = "", searchOpen = false } = initialState;
  const { onSheet = null, isAlive = null } = initialState;
  const rootView = initialState.rootView || view;
  let fxFrom = initialState.fxFrom || rootView;
  if (String(query).trim()) searchOpen = true;

  const body = document.createElement("div");
  body.innerHTML = `
    <style>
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
      .chip-fx { display: inline-flex; align-items: center; gap: 5px; --mdc-icon-size: 16px; }
      ${CHIP_CSS}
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
      ${SNAV_CSS}
      @media (prefers-reduced-motion: reduce) { .hub-card, .row, .ic-btn, .sbtn { transition: none !important; } }
    </style>
    <div class="sheet-wrap">
      <div class="topbar">
        <button type="button" class="ic-btn back-btn" aria-label="Back"><ha-icon icon="mdi:arrow-left"></ha-icon></button>
        <span class="spacer"></span>
        <button type="button" class="ic-btn search-btn" aria-label="Search"><ha-icon icon="mdi:magnify"></ha-icon></button>
        <button type="button" class="ic-btn close-btn" aria-label="Close"><ha-icon icon="mdi:close"></ha-icon></button>
      </div>
      <div class="view-hub">
        <div class="hero">
          <h2 class="hero-title">Add a scene</h2>
          <p class="hero-sub"></p>
        </div>
        <div class="hub-grid"></div>
      </div>
      <div class="view-gallery">
        <div class="hero"><h2 class="hero-title">Scene gallery</h2></div>
        <div class="q"><input type="search" placeholder="Search scenes, categories…" aria-label="Search" autocomplete="off"></div>
        <div class="chips gal-chips"></div>
        <div class="chips subchips gal-subchips" hidden></div>
        <div class="gal gal-content"></div>
      </div>
      <div class="view-effects">
        <div class="hero">
          <h2 class="hero-title">Effects</h2>
          <p class="hero-sub">Animations built into Hue bulbs.</p>
        </div>
        <div class="chips fx-chips" hidden></div>
        <div class="gal fx-content"></div>
      </div>
    </div>`;

  const $ = (sel) => body.querySelector(sel);
  const backBtn = $(".back-btn");
  const searchBtn = $(".search-btn");
  const closeBtn = $(".close-btn");
  const hubView = $(".view-hub");
  const hubSub = $(".view-hub .hero-sub");
  const hubGrid = $(".hub-grid");
  const galView = $(".view-gallery");
  const qWrap = $(".q");
  const input = $(".q input");
  const galChips = $(".gal-chips");
  const galSubChips = $(".gal-subchips");
  const galContent = $(".gal-content");
  const fxView = $(".view-effects");
  const fxChips = $(".fx-chips");
  const fxContent = $(".fx-content");

  hubSub.textContent = `Pick or create a scene for ${room.name}.`;
  input.value = query;
  freeScroll(galChips);
  freeScroll(galSubChips);
  freeScroll(fxChips);

  const viewTitle = () => (view === "gallery" ? "Scene gallery" : view === "effects" ? "Effects" : "Add a scene");
  const sheet = openSheet({ title: "", label: viewTitle(), body, footer: null, wide: view !== "hub" });

  let libRes = initialState.libRes || null;
  let scenes = Array.isArray(libRes?.scenes) ? libRes.scenes : null;
  let paletteCategories = Array.isArray(libRes?.palette_categories) ? libRes.palette_categories : [];
  let effectCategories = Array.isArray(libRes?.effect_categories) ? libRes.effect_categories : [];
  let closed = false;
  let lastHubKey = "gallery";
  let galleryCarousels = [];
  let searchTimer = null;
  const initialScrollTop = Number(initialState.scrollTop) || 0;
  const galRo = typeof ResizeObserver === "function"
    ? new ResizeObserver(() => galleryCarousels.forEach((s) => s._syncScrollNav?.()))
    : null;
  galRo?.observe(galContent);
  sheet.addEventListener("close", () => {
    closed = true;
    clearTimeout(searchTimer);
    galRo?.disconnect();
  });

  const buildSceneByKey = () => {
    const map = new Map();
    for (const sc of [...(scenes || []), ...(shared.data?.zone_scenes?.[zid] || [])]) {
      if (sc?.key) map.set(sc.key, sc);
    }
    return map;
  };

  const openNewEditor = (kind, backState) => {
    const nextBack = { rootView, ...backState, onSheet, isAlive };
    sheet.close();
    openSceneEditor(hass, room, {
      kind,
      mode: "new",
      library: libRes,
      onSheet,
      isAlive,
      back: () => addSceneSheet(hass, room, nextBack),
    });
  };

  const makeHubCard = (label, visual, onClick) => {
    const btn = mk("button", { type: "button", className: "hub-card" }, visual, mk("span", { textContent: label }));
    btn.addEventListener("click", onClick);
    return btn;
  };

  const renderHub = () => {
    const trio = makeTrioDiscs("div");

    const fxBadge = mk("span", { className: "fx-badge" }, haIcon("mdi:shimmer"));
    const galleryCard = makeHubCard("Scene gallery", trio, () => setView("gallery", { moveFocus: true }));
    galleryCard.dataset.hub = "gallery";
    const effectsCard = makeHubCard("Effects", fxBadge, () => { fxFrom = "hub"; setView("effects", { moveFocus: true }); });
    effectsCard.dataset.hub = "effects";

    hubGrid.replaceChildren(
      galleryCard,
      effectsCard,
      makeHubCard("New dynamic", haIcon("mdi:animation-outline"), () => openNewEditor("dynamic", { view: "hub", rootView, libRes })),
      makeHubCard("New static", haIcon("mdi:pencil"), () => openNewEditor("static", { view: "hub", rootView, libRes })),
      makeHubCard("New effect", haIcon("mdi:auto-fix"), () => openNewEditor("effect", { view: "hub", rootView, libRes })),
      makeHubCard("New 24hr", haIcon("mdi:sun-clock"), () => openNewEditor("smart", { view: "hub", rootView, libRes })),
      makeHubCard("Save current lights", haIcon("mdi:camera-outline"), () => openNewEditor("saved", { view: "hub", rootView, libRes })),
    );
  };

  const currentBackState = () => ({
    view, rootView, chip, subChip, fxFrom, effectChip,
    query: input.value, searchOpen, libRes,
    scrollTop: body.parentElement?.scrollTop || 0,
  });

  const cardCache = new Map();

  const makeSceneCard = (scene, { showPresets = false, sceneByKey = null } = {}) => {
    const row = mk("button", { type: "button", className: "row" });
    row.dataset.key = scene.key;
    const imgUrl = sceneImageUrl(scene);
    if (imgUrl) {
      row.innerHTML = `<span class="card-scrim"></span><span class="lbl"></span>`;
      const imgProps = { className: "sw-img", alt: "" };
      if (!decodedSceneImages.has(imgUrl)) {
        imgProps.loading = "lazy";
        imgProps.decoding = "async";
      }
      const img = mk("img", imgProps);
      row.classList.add("has-photo");
      img.addEventListener("load", () => decodedSceneImages.add(imgUrl), { once: true });
      img.addEventListener("error", () => {
        img.remove();
        row.classList.remove("has-photo");
        if (!row.querySelector(".card-med")) {
          const ic = haIcon(scene.icon || "mdi:palette");
          ic.className = "card-ic";
          row.insertBefore(mk("span", { className: "card-med" }, ic), row.querySelector(".lbl"));
        }
      }, { once: true });
      img.src = imgUrl;
      row.prepend(img);
    } else {
      row.innerHTML = `<span class="card-scrim"></span><span class="card-med"><ha-icon class="card-ic"></ha-icon></span><span class="lbl"></span>`;
      row.querySelector(".card-ic").setAttribute("icon", scene.icon || "mdi:palette");
      if (scene.kind === "smart" && sceneByKey) {
        const stops = smartCardSlotStops(scene, sceneByKey);
        if (stops.length >= 2) {
          row.classList.add("has-strips");
          const strips = mk("span", { className: "smart-strips" }, ...stops.map((stop) => {
            const pane = mk("span");
            pane.style.background = `${sceneLook(stop.colours, { bri: stop.bri })["--wash"]}, var(--ha-card-background, var(--card-background-color, #fff))`;
            return pane;
          }));
          row.prepend(strips);
        }
      }
    }
    if (scene.kind === "smart") row.append(mk("span", { className: "badge-24h", textContent: "24H" }));
    if (showPresets && Array.isArray(scene.presets) && scene.presets.length > 1) {
      row.append(mk("span", { className: "fx-dots" }, ...scene.presets.slice(0, 4).map((p) => {
        const dot = mk("span", { className: "fx-dot" });
        dot.style.background = `rgb(${rawEffectChip(p).join(", ")})`;
        return dot;
      })));
    }
    row.querySelector(".lbl").textContent = scene.name || scene.key;
    for (const [name, value] of Object.entries(sceneLook(sceneColours(scene, zid), { raw: scene.kind === "effect", bri: sceneBri(scene) }))) {
      row.style.setProperty(name, value);
    }
    row.addEventListener("click", () => {
      const savedState = { ...currentBackState(), onSheet, isAlive };
      sheet.close();
      openSceneEditor(hass, room, {
        scene,
        mode: "add",
        library: libRes,
        onSheet,
        isAlive,
        back: () => addSceneSheet(hass, room, savedState),
      });
    });
    return row;
  };

  const getSceneCard = (scene, opts = {}, used = null) => {
    const baseKey = `${scene.key}:${opts.showPresets ? 1 : 0}`;
    let cacheKey = baseKey;
    if (used) {
      let n = 0;
      while (used.has(cacheKey)) cacheKey = `${baseKey}#${++n}`;
      used.add(cacheKey);
    }
    let row = cardCache.get(cacheKey);
    if (!row) {
      row = makeSceneCard(scene, opts);
      cardCache.set(cacheKey, row);
    }
    return row;
  };

  const renderGallery = () => {
    const q = input.value.trim().toLowerCase();
    qWrap.hidden = !(searchOpen || q);
    searchBtn.setAttribute("aria-pressed", String(!qWrap.hidden));
    const available = scenes ? groupLibraryScenes(scenes, initial).filter((s) => s.kind !== "effect") : [];
    const sceneByKey = scenes ? buildSceneByKey() : null;
    const subItems = subCategoriesForSplit(chip, available, paletteCategories, effectCategories);
    if (subChip !== "all" && !subItems.some(([k]) => k === subChip)) subChip = "all";
    galSubChips.hidden = chip !== "dynamic" || subItems.length <= 1;
    galSubChips.replaceChildren(...subItems.map(([key, label]) =>
      chipButton(label, () => { subChip = key; renderGallery(); }, { pressed: key === subChip, data: { subchip: key } })));
    galChips.querySelectorAll(".chip").forEach((el) => {
      if (el.dataset.chip !== "effects") el.setAttribute("aria-pressed", String(el.dataset.chip === chip));
    });

    const used = new Set();
    const flatMode = Boolean(q) || (chip === "dynamic" && subChip !== "all");
    if (flatMode) {
      galleryCarousels = [];
      const found = available.filter((s) =>
        (chip === "all" || librarySceneSplit(s) === chip)
        && matchesSubCategory(s, chip, subChip)
        && matchesLibrarySearch(s, q, effectCategories));
      if (!scenes) {
        galContent.replaceChildren();
        return;
      }
      if (!found.length) {
        galContent.innerHTML = `<div class="empty">No matching scenes</div>`;
        return;
      }
      galContent.replaceChildren(mk("div", { className: "grid-2" }, ...found.map((s) => getSceneCard(s, { sceneByKey }, used))));
      return;
    }

    const sections = buildGallerySections(available, paletteCategories, { chip });
    if (!scenes) {
      galleryCarousels = [];
      galContent.replaceChildren();
      return;
    }
    if (!sections.length) {
      galleryCarousels = [];
      galContent.innerHTML = `<div class="empty">No matching scenes</div>`;
      return;
    }
    const carousels = [];
    galContent.replaceChildren(...sections.map((section) => {
      const cards = section.scenes.map((s) => getSceneCard(s, { sceneByKey }, used));
      const { wrap, strip } = gallerySection(section.title, cards, { carousel: section.carousel });
      if (strip) carousels.push(strip);
      return wrap;
    }));
    galleryCarousels = carousels;
    if (carousels.length && typeof requestAnimationFrame === "function") {
      requestAnimationFrame(() => carousels.forEach((s) => s._syncScrollNav?.()));
    }
  };

  const renderEffects = () => {
    const available = scenes ? groupLibraryScenes(scenes, initial).filter((s) => s.kind === "effect") : [];
    const subItems = subCategoriesForSplit("effect", available, paletteCategories, effectCategories);
    if (effectChip !== "all" && !subItems.some(([k]) => k === effectChip)) effectChip = "all";
    fxChips.hidden = subItems.length <= 1;
    fxChips.replaceChildren(...subItems.map(([key, label]) =>
      chipButton(label, () => { effectChip = key; renderEffects(); }, { pressed: key === effectChip, data: { fxchip: key } })));

    const allSections = buildEffectSections(available, effectCategories);
    const filtered = effectChip === "all"
      ? allSections
      : allSections.filter((sec) => sec.key === effectChip);
    const used = new Set();
    const nodes = [];
    if (scenes && !filtered.length) {
      nodes.push(mk("div", {
        className: "empty",
        textContent: available.length ? "No matching effects" : "All available effects are already in this room",
      }));
    } else {
      for (const section of filtered) {
        const cards = section.scenes.map((s) => getSceneCard(s, { showPresets: true }, used));
        nodes.push(gallerySection(section.title, cards).wrap);
      }
    }
    const newFxBtn = makeHubCard("New effect", haIcon("mdi:auto-fix"), () => openNewEditor("effect", {
      view: "effects", rootView, fxFrom, effectChip, libRes, scrollTop: body.parentElement?.scrollTop || 0,
    }));
    newFxBtn.classList.add("wide-btn");
    nodes.push(mk("div", { className: "fx-new" }, newFxBtn));
    fxContent.replaceChildren(...nodes);
  };

  const setView = (next, { moveFocus = false } = {}) => {
    const prevView = view;
    view = next;
    if (view === "gallery" || view === "effects") lastHubKey = view;
    sheet.setWide(view !== "hub");
    sheet._dialog?.setAttribute("aria-label", viewTitle());
    backBtn.hidden = view === rootView;
    searchBtn.hidden = view !== "gallery";
    hubView.hidden = view !== "hub";
    galView.hidden = view !== "gallery";
    fxView.hidden = view !== "effects";
    if (body.parentElement) body.parentElement.scrollTop = 0;
    if (view === "hub") renderHub();
    else if (view === "gallery") renderGallery();
    else renderEffects();
    if (moveFocus) {
      if (view === "hub") {
        (hubGrid.querySelector(`[data-hub="${lastHubKey}"]`) || closeBtn).focus();
      } else if (view === "gallery" && prevView === "effects") {
        (galChips.querySelector('[data-chip="effects"]') || (!backBtn.hidden ? backBtn : closeBtn)).focus();
      } else {
        (!backBtn.hidden ? backBtn : closeBtn).focus();
      }
    }
  };

  for (const [key, label] of [["all", "All"], ["smart", "24hr"], ["static", "Static"], ["dynamic", "Dynamic"]]) {
    galChips.append(chipButton(label, () => { chip = key; subChip = "all"; renderGallery(); }, { data: { chip: key } }));
  }
  const fxChipBtn = mk(
    "button",
    {
      type: "button",
      className: "chip chip-fx",
      onclick: () => { fxFrom = "gallery"; setView("effects", { moveFocus: true }); },
    },
    haIcon("mdi:shimmer"),
    mk("span", { textContent: "Effects" }),
  );
  fxChipBtn.dataset.chip = "effects";
  galChips.append(fxChipBtn);

  backBtn.addEventListener("click", () => {
    if (view === "effects") setView(fxFrom === "gallery" ? "gallery" : "hub", { moveFocus: true });
    else setView("hub", { moveFocus: true });
  });
  closeBtn.addEventListener("click", () => sheet.close());
  searchBtn.addEventListener("click", () => {
    if (qWrap.hidden) {
      searchOpen = true;
      if (!input.value.trim()) {
        qWrap.hidden = false;
        searchBtn.setAttribute("aria-pressed", "true");
      } else {
        renderGallery();
      }
      input.focus();
    } else {
      const hadQuery = Boolean(input.value.trim());
      searchOpen = false;
      input.value = "";
      clearTimeout(searchTimer);
      if (hadQuery) {
        renderGallery();
      } else {
        qWrap.hidden = true;
        searchBtn.setAttribute("aria-pressed", "false");
      }
    }
  });
  input.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(renderGallery, 120);
  });

  setView(view);
  if (initialScrollTop > 0 && body.parentElement) {
    body.parentElement.scrollTop = initialScrollTop;
    if (typeof requestAnimationFrame === "function") {
      requestAnimationFrame(() => {
        if (!closed && body.parentElement) body.parentElement.scrollTop = initialScrollTop;
      });
    }
  }
  if (!libRes) {
    hass.callWS({ type: `${DOMAIN}/library`, zone_id: zid }).then((res) => {
      if (closed) return;
      libRes = res;
      scenes = Array.isArray(res?.scenes) ? res.scenes : [];
      cardCache.clear();
      paletteCategories = Array.isArray(res?.palette_categories) ? res.palette_categories : [];
      effectCategories = Array.isArray(res?.effect_categories) ? res.effect_categories : [];
      if (view === "hub") renderHub();
      else if (view === "gallery") renderGallery();
      else renderEffects();
    }, (err) => {
      if (!closed) toast(errorText(err));
    });
  }
  onSheet?.(sheet);
  return sheet;
}

export { addSceneSheet, makeTrioDiscs, smartCardSlotStops };
