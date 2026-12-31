import { haIcon, mk } from "./constants.js";
import { gallerySectionRows } from "./library.js";
import { openSheets } from "./state.js";
import { errorText, toast } from "./store.js";
import { attachScrollButtons, freeScroll } from "./ui.js";

// ---- Sheets & confirmations ----------------------------------------------



function closeAllSheets() {
  for (const sheet of [...openSheets]) sheet.close();
}

const SHEET_DRAG_SKIP = 'input, textarea, select, [role="slider"], ha-slider, ha-switch, .lp-wheel, .lp-ct-disc, .handle';

function shouldDismissSheetDrag(dy, vy, height) {
  if (!(dy > 0)) return false;
  const h = Number(height) > 0 ? Number(height) : 400;
  const threshold = Math.min(120, Math.max(48, Math.round(h * 0.28)));
  return dy >= threshold || (dy >= 24 && vy > 0.5);
}

// One native <dialog>: a bottom sheet at 600px wide or less, a dialog above.
// Escape and a tap on the backdrop close it; closing removes it.
class ScenicZhaSheet extends HTMLElement {
  constructor() {
    super();
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        dialog { border: none; padding: 0; width: 440px; max-width: 92vw;
                 max-height: 82vh; max-height: calc(82dvh - var(--safe-area-inset-top, 0px));
                 flex-direction: column;
                 overflow: hidden; overscroll-behavior-y: contain; box-sizing: border-box; border-radius: var(--ha-dialog-border-radius, 24px);
                 background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color);
                 font-family: var(--paper-font-body1_-_font-family, inherit); box-shadow: 0 12px 40px rgba(0, 0, 0, 0.3); }
        dialog.wide { width: 560px; max-height: 88vh; max-height: calc(88dvh - var(--safe-area-inset-top, 0px)); }
        dialog[open] { display: flex; }
        dialog::backdrop { background: rgba(0, 0, 0, var(--sheet-backdrop-alpha, 0.42)); }
        .grab { display: none; }
        .grab-pill { width: 36px; height: 4px; border-radius: 999px;
                     background: color-mix(in srgb, var(--primary-text-color) 24%, transparent); }
        dialog.settling { transition: transform 200ms cubic-bezier(0.2, 0.9, 0.3, 1); }
        dialog.dismissing { transition: transform 180ms ease-in; }
        @media (prefers-reduced-motion: reduce) { dialog.settling, dialog.dismissing { transition: none !important; } }
        @media (max-width: 600px) {
          dialog, dialog.wide { width: 100%; max-width: 100%;
                   max-height: 86vh; max-height: calc(86dvh - var(--safe-area-inset-top, 0px));
                   margin: auto 0 0; border-radius: 24px 24px 0 0; }
          dialog.wide { max-height: 92vh; max-height: calc(92dvh - var(--safe-area-inset-top, 0px)); }
          dialog.draggable .grab { display: flex; flex: none; justify-content: center; align-items: center;
                                   height: 22px; padding-top: 4px; box-sizing: border-box; touch-action: none;
                                   cursor: grab; user-select: none; -webkit-user-select: none;
                                   -webkit-tap-highlight-color: transparent; }
          dialog.draggable.dragging .grab { cursor: grabbing; }
          dialog.draggable h2 { padding-top: 8px; touch-action: none; user-select: none; -webkit-user-select: none; }
          dialog .foot { padding-bottom: calc(16px + env(safe-area-inset-bottom, 0px)); }
          .body:has(+ .foot:empty) { padding-bottom: env(safe-area-inset-bottom, 0px); }
        }
        h2 { margin: 0; padding: 22px 24px 10px; font-size: 22px; font-weight: 500; line-height: 28px; letter-spacing: -0.01em; }
        h2:empty { display: none; }
        .body { flex: 1 1 auto; min-width: 0; min-height: 0; overflow-x: hidden; overflow-y: auto; overscroll-behavior-y: contain; }
        .foot { display: flex; justify-content: flex-end; align-items: center; gap: 4px; padding: 12px 16px 16px; }
        .foot:empty { display: none; }
        .foot > button { min-height: 40px; -webkit-tap-highlight-color: transparent; }
      </style>
      <dialog aria-labelledby="title"><div class="grab" aria-hidden="true"><span class="grab-pill"></span></div><h2 id="title"></h2><div class="body"></div><div class="foot"></div></dialog>`;
    this._dialog = root.querySelector("dialog");
    this._grab = root.querySelector(".grab");
    this._title = root.querySelector("h2");
    this._body = root.querySelector(".body");
    this._beforeClose = null;
    this._closingGuard = false;
    this._dismissedByUser = false;
    this._dragDismiss = true;
    this._animating = false;
    this._dragTimer = null;
    this._onTransEnd = null;
    this._cancelHandleDrag = null;
    this._bodyDrag = null;
    this._suppressBackdropClick = false;
    this._suppressClickTimer = null;
    this._dialog.addEventListener("click", (ev) => {
      if (this._suppressBackdropClick) {
        this._suppressBackdropClick = false;
        return;
      }
      if (ev.target === this._dialog) this._attemptDismiss("backdrop");
    });
    this._dialog.addEventListener("cancel", (ev) => {
      if (this._beforeClose) {
        ev.preventDefault();
        this._attemptDismiss("escape");
      }
    });
    this._dialog.addEventListener("close", () => {
      this._cleanupDrag();
      openSheets.delete(this);
      this.dispatchEvent(new CustomEvent("close"));
      this.remove();
    });

    const onHandleDown = (ev) => {
      if (!this._isBottomSheetDragEnabled() || ev.isPrimary === false || (ev.pointerType === "mouse" && ev.button !== 0) || this._cancelHandleDrag) return;
      const drag = { id: ev.pointerId, target: ev.currentTarget, y: ev.clientY, ly: ev.clientY, lt: ev.timeStamp, vy: 0, moved: false };
      const onMove = (me) => {
        if (me.pointerId !== drag.id) return;
        if (!drag.moved) {
          if (me.clientY - drag.y <= 4) return;
          drag.moved = true;
          drag.y = Math.min(me.clientY, drag.y + 4);
          try { drag.target?.setPointerCapture?.(me.pointerId); } catch {}
        }
        const dt = me.timeStamp - drag.lt;
        if (dt > 0) {
          drag.vy = 0.7 * ((me.clientY - drag.ly) / dt) + 0.3 * drag.vy;
          drag.ly = me.clientY;
          drag.lt = me.timeStamp;
        }
        this._applyDrag(Math.max(0, me.clientY - drag.y));
      };
      const onEnd = (ee) => {
        if (ee.pointerId !== drag.id) return;
        this._cancelHandleDrag?.();
        if (!drag.moved) return;
        this._suppressNextBackdropClick();
        const dy = Math.max(0, ee.clientY - drag.y);
        const vy = ee.timeStamp - drag.lt > 100 ? 0 : drag.vy;
        this._finishDrag(dy, vy, ee.type === "pointercancel");
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onEnd);
      window.addEventListener("pointercancel", onEnd);
      this._cancelHandleDrag = () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onEnd);
        window.removeEventListener("pointercancel", onEnd);
        this._cancelHandleDrag = null;
        if (drag.moved) {
          try { drag.target?.releasePointerCapture?.(drag.id); } catch {}
        }
      };
    };
    this._grab.addEventListener("pointerdown", onHandleDown);
    this._title.addEventListener("pointerdown", onHandleDown);

    this._body.addEventListener("touchstart", (ev) => {
      this._bodyDrag = null;
      if (!this._isBottomSheetDragEnabled() || ev.touches.length !== 1 || this._body.scrollTop > 0) return;
      const path = ev.composedPath?.() ?? (ev.target ? [ev.target] : []);
      if (path.some((n) => n?.matches?.(SHEET_DRAG_SKIP))) return;
      for (const n of path) {
        if (n === this._body) break;
        if (typeof n?.scrollTop === "number" && n.scrollTop > 0) return;
      }
      const t = ev.touches[0];
      this._bodyDrag = { id: t.identifier, x: t.clientX, y: t.clientY, ly: t.clientY, lt: ev.timeStamp, vy: 0, state: "pending" };
    }, { passive: true });
    this._body.addEventListener("touchmove", (ev) => {
      const d = this._bodyDrag;
      if (!d || d.state === "ignored") return;
      if (ev.touches.length !== 1) {
        if (d.state === "dragging") {
          this._finishDrag(0, 0, true);
          this._bodyDrag = null;
        } else {
          d.state = "ignored";
        }
        return;
      }
      const t = [...ev.touches].find((item) => item.identifier === d.id) || ev.touches[0];
      const dx = t.clientX - d.x;
      const dy = t.clientY - d.y;
      if (d.state === "pending") {
        if (this._body.scrollTop > 0) {
          d.state = "ignored";
          return;
        }
        if (Math.hypot(dx, dy) < 8) return;
        if (dy > 0 && dy > Math.abs(dx) * 1.2) {
          d.state = "dragging";
          d.y = Math.min(t.clientY, d.y + 8);
        } else {
          d.state = "ignored";
          return;
        }
      }
      ev.preventDefault();
      const dt = ev.timeStamp - d.lt;
      if (dt > 0) {
        d.vy = 0.7 * ((t.clientY - d.ly) / dt) + 0.3 * d.vy;
        d.ly = t.clientY;
        d.lt = ev.timeStamp;
      }
      this._applyDrag(Math.max(0, t.clientY - d.y));
    }, { passive: false });
    const onBodyTouchEnd = (ev) => {
      const d = this._bodyDrag;
      if (!d) return;
      this._bodyDrag = null;
      if (d.state !== "dragging") return;
      const t = [...(ev.changedTouches || [])].find((item) => item.identifier === d.id) || { clientY: d.ly };
      const dy = Math.max(0, t.clientY - d.y);
      const vy = ev.timeStamp - d.lt > 100 ? 0 : d.vy;
      if (dy > 0) this._suppressNextBackdropClick();
      this._finishDrag(dy, vy, ev.type === "touchcancel");
    };
    this._body.addEventListener("touchend", onBodyTouchEnd, { passive: true });
    this._body.addEventListener("touchcancel", onBodyTouchEnd, { passive: true });
  }

  disconnectedCallback() {
    openSheets.delete(this);
    this._cleanupDrag();
  }

  async _attemptDismiss(reason) {
    if (!this._beforeClose) {
      this._dismissedByUser = true;
      this.close();
      return;
    }
    if (this._closingGuard) return;
    this._closingGuard = true;
    try {
      const ok = await this._beforeClose(reason);
      if (ok !== false) {
        this._dismissedByUser = true;
        this.close();
      }
    } catch (err) {
      toast(errorText(err));
    } finally {
      this._closingGuard = false;
    }
  }

  _suppressNextBackdropClick() {
    if (this._suppressClickTimer != null) clearTimeout(this._suppressClickTimer);
    this._suppressBackdropClick = true;
    this._suppressClickTimer = setTimeout(() => {
      this._suppressBackdropClick = false;
      this._suppressClickTimer = null;
    }, 0);
  }

  _isBottomSheetDragEnabled() {
    return Boolean(this._dragDismiss && this._dialog.open && !this._closingGuard && !this._animating && window.matchMedia?.("(max-width: 600px)")?.matches);
  }

  _clearTransition() {
    if (this._dragTimer != null) {
      clearTimeout(this._dragTimer);
      this._dragTimer = null;
    }
    if (this._onTransEnd) {
      this._dialog.removeEventListener?.("transitionend", this._onTransEnd);
      this._onTransEnd = null;
    }
    this._animating = false;
  }

  _resetDragStyle() {
    this._clearTransition();
    this._dialog.classList.remove("dragging", "settling", "dismissing");
    this._dialog.style.transform = "";
    this._dialog.style.removeProperty?.("--sheet-backdrop-alpha");
  }

  _applyDrag(dy) {
    const y = Math.max(0, dy);
    this._clearTransition();
    this._dialog.classList.remove("settling", "dismissing");
    this._dialog.classList.add("dragging");
    this._dialog.style.transform = `translateY(${y}px)`;
    const h = this._dialog.getBoundingClientRect?.().height || 400;
    const alpha = Math.max(0, 0.42 * (1 - y / h));
    this._dialog.style.setProperty?.("--sheet-backdrop-alpha", alpha.toFixed(3));
  }

  _runTransition(cls, transform, backdropAlpha, fallbackMs, done) {
    this._animating = true;
    this._dialog.classList.add(cls);
    this._dialog.style.transform = transform;
    if (backdropAlpha === null) this._dialog.style.removeProperty?.("--sheet-backdrop-alpha");
    else this._dialog.style.setProperty?.("--sheet-backdrop-alpha", String(backdropAlpha));
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      this._clearTransition();
      done();
    };
    this._onTransEnd = (ev) => {
      if (ev.target === this._dialog && ev.propertyName === "transform") finish();
    };
    this._dialog.addEventListener("transitionend", this._onTransEnd);
    this._dragTimer = setTimeout(finish, fallbackMs);
  }

  _finishDrag(dy, vy, cancelled) {
    this._dialog.classList.remove("dragging");
    const h = this._dialog.getBoundingClientRect?.().height || 400;
    const dismiss = !cancelled && shouldDismissSheetDrag(dy, vy, h);
    const reduced = Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
    if (!dismiss) {
      if (dy <= 0 || reduced) {
        this._resetDragStyle();
        return;
      }
      this._runTransition("settling", "translateY(0)", null, 240, () => this._resetDragStyle());
    } else if (this._beforeClose) {
      this._resetDragStyle();
      this._attemptDismiss("drag");
    } else {
      if (reduced) {
        this._resetDragStyle();
        this._attemptDismiss("drag");
        return;
      }
      this._runTransition("dismissing", "translateY(100%)", "0", 220, () => {
        this._resetDragStyle();
        this._attemptDismiss("drag");
      });
    }
  }

  _cleanupDrag() {
    this._cancelHandleDrag?.();
    this._bodyDrag = null;
    if (this._suppressClickTimer != null) {
      clearTimeout(this._suppressClickTimer);
      this._suppressClickTimer = null;
    }
    this._suppressBackdropClick = false;
    this._resetDragStyle();
  }

  setWide(on) {
    this._dialog.classList.toggle("wide", Boolean(on));
  }

  open({ title = "", label = "", body = null, footer = null, wide = false, beforeClose = null, dragDismiss = true }) {
    const root = this.shadowRoot;
    this._beforeClose = beforeClose;
    this._dragDismiss = Boolean(dragDismiss);
    this._dialog.classList.toggle("draggable", this._dragDismiss);
    this.setWide(wide);
    this._title.textContent = title;
    if (!title && label) {
      this._dialog.removeAttribute("aria-labelledby");
      this._dialog.setAttribute("aria-label", label);
    } else {
      this._dialog.removeAttribute("aria-label");
      this._dialog.setAttribute("aria-labelledby", "title");
    }
    if (body) this._body.append(body);
    if (footer) root.querySelector(".foot").append(footer);
    openSheets.add(this);
    this._dialog.showModal();
  }

  close() {
    openSheets.delete(this);
    if (this._dialog.open) this._dialog.close();
    else {
      this._cleanupDrag();
      this.remove();
    }
  }
}

function openSheet({ title = "", label = "", body = null, footer = null, wide = false, beforeClose = null, dragDismiss = true }) {
  const sheet = document.createElement("scenic-zha-sheet");
  document.body.appendChild(sheet);
  sheet.open({ title, label, body, footer, wide, beforeClose, dragDismiss });
  return sheet;
}

const textButton = (label, onclick, color = "var(--primary-color)") => mk("button", {
  type: "button", textContent: label, onclick,
  style: `border: 0; background: none; font: inherit; font-weight: 500; font-size: 14px; padding: 8px 12px; border-radius: 18px;
          cursor: pointer; color: ${color};`,
});

function sheetFooter(buttons) {
  const frag = document.createDocumentFragment();
  frag.append(...buttons.filter(Boolean));
  return frag;
}

function penButton(label, onClick) {
  const btn = textButton("", onClick);
  btn.style.cssText += "margin-right: auto; display: grid; place-items: center;";
  btn.title = label;
  btn.setAttribute("aria-label", label);
  btn.append(haIcon("mdi:pencil"));
  return btn;
}

function chipButton(label, onClick, { pressed = null, data = null } = {}) {
  const btn = mk("button", { type: "button", className: "chip", textContent: label, onclick: onClick });
  if (data) Object.assign(btn.dataset, data);
  if (pressed != null) btn.setAttribute("aria-pressed", String(Boolean(pressed)));
  return btn;
}

function gallerySection(title, cards, { carousel = false } = {}) {
  const head = mk("div", { className: "sec-head" }, mk("h3", { textContent: title }));
  const wrap = mk("section", { className: "sec" }, head);
  if (carousel) {
    const slot = mk("span");
    head.append(slot);
    const strip = mk("div", { className: "gstrip" }, ...cards);
    strip.style.setProperty("--grows", gallerySectionRows(cards.length));
    const scroller = mk("div", { className: "gstrip-scroll" }, strip);
    freeScroll(scroller);
    attachScrollButtons(scroller, slot, title);
    wrap.append(scroller);
    return { wrap, strip: scroller };
  }
  wrap.append(mk("div", { className: "grid-2" }, ...cards));
  return { wrap, strip: null };
}

// Just the question, the action (in the destructive colour) and Cancel.
function confirmAction(question, actionLabel) {
  return new Promise((resolve) => {
    const q = mk("p", {
      textContent: question,
      style: "margin: 0; padding: 22px 24px 6px; font-size: 16px;",
    });
    let sheet = null;
    const footer = sheetFooter([
      ["Cancel", false],
      [actionLabel, true],
    ].map(([label, answer]) => textButton(
      label,
      () => { resolve(answer); sheet.close(); },
      answer ? "var(--error-color, #db4437)" : undefined,
    )));
    sheet = openSheet({ title: "", body: q, footer, dragDismiss: false });
    sheet.addEventListener("close", () => resolve(false));
  });
}

export { ScenicZhaSheet, chipButton, closeAllSheets, confirmAction, gallerySection, openSheet, penButton, sheetFooter, shouldDismissSheetDrag, textButton };
