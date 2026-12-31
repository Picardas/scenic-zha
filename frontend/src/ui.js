import { PICK_UP_MS, haIcon, mk } from "./constants.js";

function freeScroll(el, { skip } = {}) {
  let drag = null;
  const unbind = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", end);
    window.removeEventListener("pointercancel", end);
  };
  const cleanup = () => {
    drag = null;
    cancelAnimationFrame(el._glide);
    unbind();
  };
  el.addEventListener("pointerdown", (ev) => {
    cancelAnimationFrame(el._glide);
    if (drag || ev.pointerType !== "mouse" || ev.button !== 0 || skip?.(ev)) return;
    drag = { x: ev.clientX, left: el.scrollLeft, moved: false, v: 0, lx: ev.clientX, lt: ev.timeStamp };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
  });
  const move = (ev) => {
    if (!drag || el.isConnected === false) {
      cleanup();
      return;
    }
    const dx = ev.clientX - drag.x;
    if (!drag.moved && Math.abs(dx) > 5) drag.moved = true;
    if (!drag.moved || el._lock) return;
    el.scrollLeft = drag.left - dx;
    const dt = ev.timeStamp - drag.lt;
    if (dt > 0) {
      drag.v = 0.7 * (-(ev.clientX - drag.lx) / dt) + 0.3 * drag.v;
      drag.lx = ev.clientX;
      drag.lt = ev.timeStamp;
    }
  };
  const end = (ev) => {
    if (!drag) return;
    const { moved, v, lt } = drag;
    drag = null;
    unbind();
    if (!moved || el.isConnected === false) return;
    const stop = (e) => e.stopPropagation();
    el.addEventListener("click", stop, { capture: true, once: true });
    setTimeout(() => el.removeEventListener("click", stop, true), 0);
    if (ev.type === "pointerup" && ev.timeStamp - lt < 80) {
      let last = performance.now();
      let speed = v;
      const step = (now) => {
        if (el.isConnected === false) return;
        const dt = Math.min(32, now - last);
        const before = el.scrollLeft;
        last = now;
        el.scrollLeft += speed * dt;
        speed *= 0.994 ** dt;
        if (Math.abs(speed) > 0.02 && el.scrollLeft !== before) el._glide = requestAnimationFrame(step);
      };
      el._glide = requestAnimationFrame(step);
    }
  };
}


// ---- Shared card bits ----------------------------------------------------

// The tactile family: every card is a control that sits a hair above the
// page and goes in when pressed. Light themes get the depth from a soft
// shadow, dark ones from a faint top edge; the divider colour draws the rim.
const TACTILE_CSS = `
  :host { --tt-card: var(--ha-card-background, var(--card-background-color, #fff));
          --tt-rim: inset 0 0 0 1px var(--divider-color);
          --tt-raise: 0 1px 1px rgba(0, 0, 0, 0.06), 0 3px 6px -2px rgba(0, 0, 0, 0.1), 0 10px 20px -8px rgba(0, 0, 0, 0.24), inset 0 1px 0 rgba(255, 255, 255, 0.1);
          --tt-sink: inset 0 2px 5px rgba(0, 0, 0, 0.28), inset 0 0 0 1px rgba(0, 0, 0, 0.04);
          --tt-groove: inset 0 1px 2px rgba(0, 0, 0, 0.14); }`;

// Shared circular icon badge: tactile toggle for lights, rooms, plugs, and Light Picker,
// or decorative status badge for automation rows and routine sheets.
const BADGE_BASE_CSS = `
  .badge { position: relative; width: var(--badge, 40px); height: var(--badge, 40px); border-radius: 50%; flex: none;
           display: grid; place-items: center; --mdc-icon-size: var(--badge-ic, 22px);
           border: 0; padding: 0; margin: 0; font: inherit;
           background: color-mix(in srgb, var(--primary-text-color) 7%, var(--tt-card));
           color: var(--secondary-text-color);
           box-shadow: 0 2px 8px rgba(0, 0, 0, 0.14), inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 12%, transparent);
           -webkit-tap-highlight-color: transparent;
           transition: translate 80ms, scale 80ms, box-shadow 140ms, background 180ms, color 180ms; }
  @media (prefers-reduced-motion: reduce) { .badge { transition: none !important; } }`;

const ICON_BADGE_CSS = `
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
const RUN_BTN_CSS = `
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
const HA_SW_CSS = `
  ha-switch.ha-sw { flex: none; cursor: pointer; }
  ha-switch.ha-sw[disabled] { cursor: default; }
  input.ha-sw { flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
  input.ha-sw:disabled { cursor: default; }`;

function makeHaSwitch(className = "ha-sw") {
  return customElements.get("ha-switch")
    ? mk("ha-switch", { className })
    : mk("input", { type: "checkbox", className });
}

const FOCUS_CSS = `
  [tabindex]:focus { outline: none; }
  [tabindex]:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }`;

// Inline section-header pencil for admin Manage / Edit order, morphing to a tinted Done pill.
const HEAD_PEN_CSS = `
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

function syncEditPenButton(btn, editing, { editLabel = "Edit", doneLabel = "Done" } = {}) {
  const on = Boolean(editing);
  btn.classList.toggle("done", on);
  if (on) {
    btn.textContent = "Done";
    btn.title = "Done";
    btn.setAttribute("aria-label", doneLabel);
  } else {
    btn.replaceChildren(haIcon("mdi:pencil"));
    btn.title = editLabel;
    btn.setAttribute("aria-label", editLabel);
  }
  return btn;
}

function makeEditPenButton(editing, opts) {
  return syncEditPenButton(mk("button", { type: "button", className: "pen" }), editing, opts);
}

function keepFocus(host, active, container, fn) {
  const el = active && host?.shadowRoot?.activeElement;
  const id = el && (typeof container === "string" ? el.closest?.(container) : container?.contains(el))
    ? el.closest?.("[data-id]")?.dataset.id
    : null;
  const target = fn();
  if (id && target) [...target.children].find((node) => node.dataset.id === id)?.focus();
}


function onActivate(el, fn) {
  el.addEventListener("click", (ev) => { ev.stopPropagation(); fn(); });
  el.addEventListener("keydown", (ev) => {
    if (ev.target === el && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); ev.stopPropagation(); fn(); }
  });
}

function statesChanged(card, hass, ids) {
  const seen = card._seen;
  if (!seen || seen.length !== ids.length) {
    card._seen = ids.map((id) => hass.states[id]);
    return true;
  }
  let changed = false;
  for (let i = 0; i < ids.length; i++) {
    const state = hass.states[ids[i]];
    if (state !== seen[i]) {
      seen[i] = state;
      changed = true;
    }
  }
  return changed;
}


// ---- Drag to reorder -----------------------------------------------------

const under = (el, x, y) => {
  const r = el.getBoundingClientRect();
  return x >= r.left && x < r.right && y >= r.top && y < r.bottom;
};

/**
 * Wires pointer and keyboard reordering on `list` using rectangle hit-testing.
 * Supports optional drag `handle` selector, horizontal edge `autoScroll`, and `onDrop`.
 */
function sortable(list, items, active, moved, { handle = null, autoScroll = false, onDrop = null } = {}) {
  let drag = null;
  const cancel = () => {
    if (!drag) return;
    const { el, timer, raf } = drag;
    drag = null;
    clearTimeout(timer);
    cancelAnimationFrame(raf);
    el.classList.remove("dragging");
    el.style.transform = "";
  };
  const hover = () => {
    const all = items();
    const over = all.find((item) => item !== drag.el && under(item, drag.x, drag.y));
    if (over) over[all.indexOf(over) > all.indexOf(drag.el) ? "after" : "before"](drag.el);
    follow();
  };
  const edge = () => {
    if (!drag?.dragging || list.isConnected === false) {
      cancel();
      return;
    }
    const r = list.getBoundingClientRect();
    const d = drag.x > r.right - 56 ? 1 : drag.x < r.left + 56 ? -1 : 0;
    if (d) {
      list.scrollLeft += d * 9;
      hover();
    }
    drag.raf = requestAnimationFrame(edge);
  };
  const ids = () => items().map((el) => el.dataset.id);
  const follow = () => {
    const { el, grab, x, y } = drag;
    el.style.transform = "";
    const at = el.getBoundingClientRect();
    el.style.transform = `translate(${x - grab.x - at.left}px, ${y - grab.y - at.top}px)`;
  };
  const pickUp = () => {
    if (!drag || list.isConnected === false) {
      cancel();
      return;
    }
    clearTimeout(drag.timer);
    drag.timer = null;
    drag.dragging = true;
    drag.el.classList.add("dragging");
    try { list.setPointerCapture(drag.pointer); } catch (err) { /* already up */ }
    follow();
    if (autoScroll) drag.raf = requestAnimationFrame(edge);
  };
  const drop = (ev) => {
    if (!drag || ev.pointerId !== drag.pointer) return;
    const { el, timer, dragging, raf, startIds } = drag;
    drag = null;
    clearTimeout(timer);
    cancelAnimationFrame(raf);
    el.classList.remove("dragging");
    el.style.transform = "";
    const after = ids();
    if (dragging && after.some((id, i) => id !== startIds[i])) moved(after);
    if (dragging) onDrop?.();
  };
  list.addEventListener("pointerdown", (ev) => {
    if (drag) return;
    const el = active() && ev.button === 0 && items().find((item) => item.contains(ev.target));
    const button = ev.target.closest("button");
    const held = handle && ev.target.closest(handle);
    if (!el || (button && button !== el && !held)) return;
    const touch = ev.pointerType === "touch";
    if (handle && touch && !held) return;
    const at = el.getBoundingClientRect();
    drag = {
      el, pointer: ev.pointerId, x: ev.clientX, y: ev.clientY, from: [ev.clientX, ev.clientY],
      grab: { x: ev.clientX - at.left, y: ev.clientY - at.top }, dragging: false, startIds: ids(),
      timer: touch && !handle ? setTimeout(pickUp, PICK_UP_MS) : null,
    };
  });
  list.addEventListener("pointermove", (ev) => {
    if (!drag || ev.pointerId !== drag.pointer) return;
    drag.x = ev.clientX;
    drag.y = ev.clientY;
    if (!drag.dragging) {
      if (Math.hypot(drag.x - drag.from[0], drag.y - drag.from[1]) < 6) return;
      if (drag.timer) return drop(ev);
      pickUp();
    }
    hover();
  });
  list.addEventListener("pointerup", drop);
  list.addEventListener("pointercancel", drop);
  list.addEventListener("contextmenu", (ev) => { if (active()) ev.preventDefault(); });
  list.addEventListener("keydown", (ev) => {
    const step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[ev.key];
    const all = items();
    const from = all.indexOf(ev.target);
    if (!active() || !step || from < 0) return;
    ev.preventDefault();
    const to = all[from + step];
    if (!to) return;
    to[step > 0 ? "after" : "before"](ev.target);
    moved(ids());
    ev.target.focus();
  });
  const hold = (ev) => { if (drag?.dragging) ev.preventDefault(); };
  let holding = false;
  return {
    isDragging() {
      return Boolean(drag?.dragging);
    },
    sync() {
      if (active() === holding) return;
      holding = active();
      if (holding) list.addEventListener("touchmove", hold, { passive: false });
      else list.removeEventListener("touchmove", hold);
    },
    destroy() {
      cancel();
      if (holding) {
        holding = false;
        list.removeEventListener("touchmove", hold);
      }
    },
  };
}


const SNAV_CSS = `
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

const CHIP_CSS = `
  .chip { flex: none; min-height: var(--chip-h, 34px); padding: var(--chip-pad, 5px 14px); border-radius: var(--chip-r, 17px);
          font: inherit; font-size: 13px; font-weight: var(--chip-w, 500); color: var(--primary-text-color);
          background: none; border: 1px solid var(--divider-color); cursor: pointer; }
  .chip[aria-pressed="true"] { color: var(--primary-color); border-color: var(--primary-color);
                               background: var(--chip-on-bg, color-mix(in srgb, var(--primary-color) 10%, transparent)); }`;


function attachScrollButtons(el, slot, label) {
  const nav = mk("div", { className: "snav", hidden: true });
  const makeBtn = (icon, dir, verb) => {
    const btn = mk("button", { type: "button", className: "sbtn", title: `Scroll ${verb}` }, haIcon(`mdi:${icon}`));
    btn.setAttribute("aria-label", `Scroll ${label} ${verb}`);
    btn.addEventListener("click", () => scrollByDir(dir));
    return btn;
  };
  const sync = () => {
    const max = Math.max(0, el.scrollWidth - el.clientWidth);
    const overflows = max > 2;
    nav.hidden = !overflows;
    prev.disabled = !overflows || el.scrollLeft <= 1;
    next.disabled = !overflows || el.scrollLeft >= max - 1;
  };
  let raf = null;
  const scheduleSync = () => {
    sync();
    if (typeof requestAnimationFrame !== "function" || raf !== null) return;
    raf = requestAnimationFrame(() => {
      raf = null;
      sync();
    });
  };
  const scrollByDir = (dir) => {
    if (typeof cancelAnimationFrame === "function") cancelAnimationFrame(el._glide);
    const max = Math.max(0, el.scrollWidth - el.clientWidth);
    const step = Math.max(120, Math.round(el.clientWidth * 0.8));
    const target = Math.max(0, Math.min(max, el.scrollLeft + dir * step));
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
    if (typeof el.scrollTo === "function") {
      el.scrollTo({ left: target, behavior: reduced ? "auto" : "smooth" });
    } else {
      el.scrollLeft = target;
    }
    sync();
  };
  const prev = makeBtn("chevron-left", -1, "left");
  const next = makeBtn("chevron-right", 1, "right");
  nav.append(prev, next);
  slot.append(nav);
  const finePointer = typeof matchMedia !== "function" || matchMedia("(hover: hover) and (pointer: fine)").matches;
  if (finePointer) el.addEventListener("scroll", sync, { passive: true });
  el._syncScrollNav = scheduleSync;
  scheduleSync();
  return { nav, prev, next, sync: scheduleSync };
}

function applyEntityOrder(items, order, getId = (item) => item.entity_id) {
  if (!Array.isArray(items) || !Array.isArray(order) || !order.length) return items ? [...items] : [];
  const at = new Map(order.map((id, i) => [String(id), i]));
  return [...items].sort((a, b) => (at.get(String(getId(a))) ?? order.length) - (at.get(String(getId(b))) ?? order.length));
}

function makeGripHandle(title = "Hold and drag to move") {
  const handle = mk("span", { className: "handle", title });
  handle.setAttribute("aria-hidden", "true");
  handle.innerHTML = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="9" cy="6" r="1.7"/><circle cx="15" cy="6" r="1.7"/><circle cx="9" cy="12" r="1.7"/><circle cx="15" cy="12" r="1.7"/><circle cx="9" cy="18" r="1.7"/><circle cx="15" cy="18" r="1.7"/></svg>`;
  return handle;
}

// Opens an automation or script in Home Assistant's own editor.
function openHaEditor(domain, configId) {
  const safeDomain = domain === "script" ? "script" : "automation";
  navigateHa(`/config/${safeDomain}/edit/${encodeURIComponent(String(configId))}`);
}


function scrollingAncestor(el) {
  let node = el;
  while (node) {
    if (node.scrollHeight > node.clientHeight + 1) {
      const oy = typeof getComputedStyle === "function" ? getComputedStyle(node).overflowY : "";
      if (oy === "auto" || oy === "scroll" || oy === "overlay") return node;
    }
    node = node.parentElement || node.getRootNode?.()?.host || null;
  }
  return document.scrollingElement || document.documentElement || null;
}

function navigateHa(path) {
  history.pushState(null, "", path);
  window.dispatchEvent(new CustomEvent("location-changed"));
}

const RANGE_SLIDER_CSS = `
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

function makeRangeSlider({ min, max, step = 1, value, ariaLabel = "", disabled = false, ticks = 0, onInput, onChange }) {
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
    ...(onChange ? {
      onchange: (e) => {
        const v = Number(e.target.value);
        sync(v);
        onChange(v, e);
      },
    } : {}),
  });
  if (ariaLabel) input.setAttribute("aria-label", ariaLabel);
  wrap.append(input);
  sync(value, min, max, disabled);
  return { wrap, input, sync };
}

export { BADGE_BASE_CSS, CHIP_CSS, FOCUS_CSS, HA_SW_CSS, HEAD_PEN_CSS, ICON_BADGE_CSS, RANGE_SLIDER_CSS, RUN_BTN_CSS, SNAV_CSS, TACTILE_CSS, applyEntityOrder, attachScrollButtons, freeScroll, keepFocus, makeEditPenButton, makeGripHandle, makeHaSwitch, makeRangeSlider, navigateHa, onActivate, openHaEditor, scrollingAncestor, sortable, statesChanged, syncEditPenButton };
