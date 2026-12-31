import { PICK_UP_MS, haIcon, mk } from "./constants.ts";
import { t, type LangSource } from "./i18n.ts";
import type { HassState, HomeAssistant } from "./types.ts";

interface ScrollElement extends HTMLElement {
  _glide?: number;
  _lock?: boolean;
  _syncScrollNav?: () => void;
}

export type HaSwitchElement = (HTMLElement & { checked: boolean; disabled: boolean }) | HTMLInputElement;

export interface EditPenOptions {
  editLabel?: string;
  doneLabel?: string;
  lang?: LangSource;
}

export interface SortableOptions {
  handle?: string | null;
  autoScroll?: boolean;
  onDrop?: (() => void) | null;
}

export interface SortableHandle {
  isDragging(): boolean;
  sync(): void;
  destroy(): void;
}

export interface ScrollButtonsHandle {
  nav: HTMLDivElement;
  prev: HTMLButtonElement;
  next: HTMLButtonElement;
  sync: () => void;
}

export interface RangeSliderOptions {
  min: number;
  max: number;
  step?: number;
  value: number;
  ariaLabel?: string;
  disabled?: boolean;
  ticks?: number;
  onInput?: (value: number, ev: Event) => void;
  onChange?: (value: number, ev: Event) => void;
}

export interface RangeSliderHandle {
  wrap: HTMLSpanElement;
  input: HTMLInputElement;
  sync: (val: number, nextMin?: number, nextMax?: number, nextDisabled?: boolean) => void;
}

export function freeScroll(
  el: ScrollElement,
  { skip }: { skip?: (ev: PointerEvent) => boolean } = {},
): void {
  let drag: {
    x: number;
    left: number;
    moved: boolean;
    v: number;
    lx: number;
    lt: number;
  } | null = null;
  const unbind = (): void => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", end);
    window.removeEventListener("pointercancel", end);
  };
  const cleanup = (): void => {
    drag = null;
    if (el._glide != null) cancelAnimationFrame(el._glide);
    unbind();
  };
  el.addEventListener("pointerdown", (ev: PointerEvent) => {
    if (el._glide != null) cancelAnimationFrame(el._glide);
    if (drag || ev.pointerType !== "mouse" || ev.button !== 0 || skip?.(ev)) return;
    drag = { x: ev.clientX, left: el.scrollLeft, moved: false, v: 0, lx: ev.clientX, lt: ev.timeStamp };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
  });
  const move = (ev: PointerEvent): void => {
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
  const end = (ev: PointerEvent): void => {
    if (!drag) return;
    const { moved, v, lt } = drag;
    drag = null;
    unbind();
    if (!moved || el.isConnected === false) return;
    const stop = (e: Event): void => e.stopPropagation();
    el.addEventListener("click", stop, { capture: true, once: true });
    setTimeout(() => el.removeEventListener("click", stop, true), 0);
    if (ev.type === "pointerup" && ev.timeStamp - lt < 80) {
      let last = performance.now();
      let speed = v;
      const step = (now: number): void => {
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

export function makeHaSwitch(className = "ha-sw"): HaSwitchElement {
  return customElements.get("ha-switch")
    ? (mk("ha-switch", { className }) as HaSwitchElement)
    : mk("input", { type: "checkbox", className });
}

export function syncEditPenButton(
  btn: HTMLButtonElement,
  editing: boolean,
  { editLabel, doneLabel, lang = "en" }: EditPenOptions = {},
): HTMLButtonElement {
  const resolvedEdit = editLabel ?? t("common_edit", lang);
  const resolvedDone = doneLabel ?? t("common_done", lang);
  const on = Boolean(editing);
  btn.classList.toggle("done", on);
  if (on) {
    btn.textContent = resolvedDone;
    btn.title = resolvedDone;
    btn.setAttribute("aria-label", resolvedDone);
  } else {
    btn.replaceChildren(haIcon("mdi:pencil"));
    btn.title = resolvedEdit;
    btn.setAttribute("aria-label", resolvedEdit);
  }
  return btn;
}

export function makeEditPenButton(editing: boolean, opts?: EditPenOptions): HTMLButtonElement {
  return syncEditPenButton(mk("button", { type: "button", className: "pen" }), editing, opts);
}

export function keepFocus(
  host: { shadowRoot?: ShadowRoot | null } | null | undefined,
  active: boolean,
  container: string | Element | null | undefined,
  fn: () => Element | null | undefined,
): void {
  const el = active ? host?.shadowRoot?.activeElement : null;
  const inContainer = el && (typeof container === "string" ? el.closest?.(container) : container?.contains(el));
  const id = inContainer ? el.closest?.<HTMLElement>("[data-id]")?.dataset.id : null;
  const target = fn();
  if (id && target) {
    const match = [...target.children].find((node): node is HTMLElement => (node as HTMLElement).dataset?.id === id);
    match?.focus();
  }
}

export function onActivate(el: HTMLElement, fn: () => void): void {
  el.addEventListener("click", (ev) => { ev.stopPropagation(); fn(); });
  el.addEventListener("keydown", (ev) => {
    if (ev.target === el && (ev.key === "Enter" || ev.key === " ")) {
      ev.preventDefault();
      ev.stopPropagation();
      fn();
    }
  });
}

export function statesChanged(
  card: { _seen: (HassState | undefined)[] | null },
  hass: HomeAssistant,
  ids: readonly string[],
): boolean {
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

export function shouldDismissSheetDrag(dy: number, vy: number, height: number): boolean {
  if (!(dy > 0)) return false;
  const h = Number(height) > 0 ? Number(height) : 400;
  const threshold = Math.min(120, Math.max(48, Math.round(h * 0.28)));
  return dy >= threshold || (dy >= 24 && vy > 0.5);
}

// ---- Drag to reorder -----------------------------------------------------

const under = (el: Element, x: number, y: number): boolean => {
  const r = el.getBoundingClientRect();
  return x >= r.left && x < r.right && y >= r.top && y < r.bottom;
};

/**
 * Wires pointer and keyboard reordering on `list` using rectangle hit-testing.
 * Supports optional drag `handle` selector, horizontal edge `autoScroll`, and `onDrop`.
 */
export function sortable(
  list: HTMLElement,
  items: () => HTMLElement[],
  active: () => boolean,
  moved: (ids: string[]) => void,
  { handle = null, autoScroll = false, onDrop = null }: SortableOptions = {},
): SortableHandle {
  let drag: {
    el: HTMLElement;
    pointer: number;
    x: number;
    y: number;
    from: [number, number];
    grab: { x: number; y: number };
    dragging: boolean;
    startIds: (string | undefined)[];
    timer: ReturnType<typeof setTimeout> | null;
    raf: number | null;
  } | null = null;

  const cancel = (): void => {
    if (!drag) return;
    const { el, timer, raf } = drag;
    drag = null;
    if (timer != null) clearTimeout(timer);
    if (raf != null) cancelAnimationFrame(raf);
    el.classList.remove("dragging");
    el.style.transform = "";
  };
  const follow = (): void => {
    if (!drag) return;
    const { el, grab, x, y } = drag;
    el.style.transform = "";
    const at = el.getBoundingClientRect();
    el.style.transform = `translate(${x - grab.x - at.left}px, ${y - grab.y - at.top}px)`;
  };
  const hover = (): void => {
    if (!drag) return;
    const current = drag;
    const all = items();
    const over = all.find((item) => item !== current.el && under(item, current.x, current.y));
    if (over) over[all.indexOf(over) > all.indexOf(current.el) ? "after" : "before"](current.el);
    follow();
  };
  const edge = (): void => {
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
    if (drag) drag.raf = requestAnimationFrame(edge);
  };
  const ids = (): string[] => items().map((el) => el.dataset.id ?? "");
  const pickUp = (): void => {
    if (!drag || list.isConnected === false) {
      cancel();
      return;
    }
    if (drag.timer != null) clearTimeout(drag.timer);
    drag.timer = null;
    drag.dragging = true;
    drag.el.classList.add("dragging");
    try { list.setPointerCapture(drag.pointer); } catch { /* already up */ }
    follow();
    if (autoScroll) drag.raf = requestAnimationFrame(edge);
  };
  const drop = (ev: PointerEvent): void => {
    if (!drag || ev.pointerId !== drag.pointer) return;
    const { el, timer, dragging, raf, startIds } = drag;
    drag = null;
    if (timer != null) clearTimeout(timer);
    if (raf != null) cancelAnimationFrame(raf);
    el.classList.remove("dragging");
    el.style.transform = "";
    const after = ids();
    if (dragging && after.some((id, i) => id !== startIds[i])) moved(after);
    if (dragging) onDrop?.();
  };

  list.addEventListener("pointerdown", (ev: PointerEvent) => {
    if (drag) return;
    const target = ev.target as Element | null;
    const el = active() && ev.button === 0 && target
      ? items().find((item) => item.contains(target))
      : undefined;
    const button = target?.closest("button") ?? null;
    const held = handle && target ? target.closest(handle) : null;
    if (!el || (button && button !== el && !held)) return;
    const touch = ev.pointerType === "touch";
    if (handle && touch && !held) return;
    const at = el.getBoundingClientRect();
    drag = {
      el, pointer: ev.pointerId, x: ev.clientX, y: ev.clientY, from: [ev.clientX, ev.clientY],
      grab: { x: ev.clientX - at.left, y: ev.clientY - at.top }, dragging: false, startIds: ids(),
      timer: touch && !handle ? setTimeout(pickUp, PICK_UP_MS) : null,
      raf: null,
    };
  });
  list.addEventListener("pointermove", (ev: PointerEvent) => {
    if (!drag || ev.pointerId !== drag.pointer) return;
    drag.x = ev.clientX;
    drag.y = ev.clientY;
    if (!drag.dragging) {
      if (Math.hypot(drag.x - drag.from[0], drag.y - drag.from[1]) < 6) return;
      if (drag.timer) {
        drop(ev);
        return;
      }
      pickUp();
    }
    hover();
  });
  list.addEventListener("pointerup", drop);
  list.addEventListener("pointercancel", drop);
  list.addEventListener("contextmenu", (ev) => { if (active()) ev.preventDefault(); });
  list.addEventListener("keydown", (ev: KeyboardEvent) => {
    const stepMap: Record<string, number> = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 };
    const step = stepMap[ev.key];
    const all = items();
    const target = ev.target as HTMLElement | null;
    const from = target ? all.indexOf(target) : -1;
    if (!active() || !step || from < 0 || !target) return;
    ev.preventDefault();
    const to = all[from + step];
    if (!to) return;
    to[step > 0 ? "after" : "before"](target);
    moved(ids());
    target.focus();
  });
  const hold = (ev: TouchEvent): void => { if (drag?.dragging) ev.preventDefault(); };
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

export function attachScrollButtons(
  el: ScrollElement,
  slot: Element,
  label: string,
  lang: LangSource = "en",
): ScrollButtonsHandle {
  const nav = mk("div", { className: "snav", hidden: true });
  const makeBtn = (
    icon: string,
    dir: number,
    titleKey: "ui_scroll_left" | "ui_scroll_right",
    labelKey: "ui_scroll_label_left" | "ui_scroll_label_right",
  ): HTMLButtonElement => {
    const btn = mk("button", { type: "button", className: "sbtn", title: t(titleKey, lang) }, haIcon(`mdi:${icon}`));
    btn.setAttribute("aria-label", t(labelKey, lang, { label }));
    btn.addEventListener("click", () => scrollByDir(dir));
    return btn;
  };
  const sync = (): void => {
    const max = Math.max(0, el.scrollWidth - el.clientWidth);
    const overflows = max > 2;
    nav.hidden = !overflows;
    prev.disabled = !overflows || el.scrollLeft <= 1;
    next.disabled = !overflows || el.scrollLeft >= max - 1;
  };
  let raf: number | null = null;
  const scheduleSync = (): void => {
    sync();
    if (typeof requestAnimationFrame !== "function" || raf !== null) return;
    raf = requestAnimationFrame(() => {
      raf = null;
      sync();
    });
  };
  const scrollByDir = (dir: number): void => {
    if (typeof cancelAnimationFrame === "function" && el._glide != null) cancelAnimationFrame(el._glide);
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
  const prev = makeBtn("chevron-left", -1, "ui_scroll_left", "ui_scroll_label_left");
  const next = makeBtn("chevron-right", 1, "ui_scroll_right", "ui_scroll_label_right");
  nav.append(prev, next);
  slot.append(nav);
  const finePointer = typeof matchMedia !== "function" || matchMedia("(hover: hover) and (pointer: fine)").matches;
  if (finePointer) el.addEventListener("scroll", sync, { passive: true });
  el._syncScrollNav = scheduleSync;
  scheduleSync();
  return { nav, prev, next, sync: scheduleSync };
}

export function applyEntityOrder<T>(
  items: readonly T[] | null | undefined,
  order: readonly string[] | null | undefined,
  getId: (item: T) => string = (item) => (item as { entity_id: string }).entity_id,
): T[] {
  if (!Array.isArray(items) || !Array.isArray(order) || !order.length) return items ? [...items] : [];
  const at = new Map(order.map((id, i) => [String(id), i]));
  return [...items].sort((a, b) => (at.get(String(getId(a))) ?? order.length) - (at.get(String(getId(b))) ?? order.length));
}

export function makeGripHandle(title?: string, lang: LangSource = "en"): HTMLSpanElement {
  const handle = mk("span", { className: "handle", title: title ?? t("ui_hold_drag_move", lang) });
  handle.setAttribute("aria-hidden", "true");
  handle.innerHTML = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="9" cy="6" r="1.7"/><circle cx="15" cy="6" r="1.7"/><circle cx="9" cy="12" r="1.7"/><circle cx="15" cy="12" r="1.7"/><circle cx="9" cy="18" r="1.7"/><circle cx="15" cy="18" r="1.7"/></svg>`;
  return handle;
}

// Opens an automation or script in Home Assistant's own editor.
export function openHaEditor(domain: string, configId: string): void {
  const safeDomain = domain === "script" ? "script" : "automation";
  navigateHa(`/config/${safeDomain}/edit/${encodeURIComponent(String(configId))}`);
}

export function scrollingAncestor(el: Element | null): Element | null {
  let node: Element | null = el;
  while (node) {
    if (node.scrollHeight > node.clientHeight + 1) {
      const oy = typeof getComputedStyle === "function" ? getComputedStyle(node).overflowY : "";
      if (oy === "auto" || oy === "scroll" || oy === "overlay") return node;
    }
    const root = node.getRootNode?.();
    node = node.parentElement || (root instanceof ShadowRoot ? root.host : null);
  }
  return document.scrollingElement || document.documentElement || null;
}

export function navigateHa(path: string): void {
  history.pushState(null, "", path);
  window.dispatchEvent(new CustomEvent("location-changed"));
}

export function makeRangeSlider({
  min,
  max,
  step = 1,
  value,
  ariaLabel = "",
  disabled = false,
  ticks = 0,
  onInput,
  onChange,
}: RangeSliderOptions): RangeSliderHandle {
  const fill = mk("span", { className: "rng-fill" });
  const tickEls: HTMLSpanElement[] = [];
  const trackKids: HTMLElement[] = [fill];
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
  const sync = (
    val: number,
    nextMin = Number(input.min),
    nextMax = Number(input.max),
    nextDisabled = input.disabled,
  ): void => {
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
    type: "range",
    min: String(min),
    max: String(max),
    step: String(step),
    value: String(value),
    ...(ariaLabel ? { ariaLabel } : {}),
    ...(disabled ? { disabled: true } : {}),
    oninput: (e: Event) => {
      const v = Number((e.target as HTMLInputElement).value);
      sync(v);
      onInput?.(v, e);
    },
    ...(onChange ? {
      onchange: (e: Event) => {
        const v = Number((e.target as HTMLInputElement).value);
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
