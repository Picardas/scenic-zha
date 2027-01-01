import { LitElement, css, html, type CSSResult, type TemplateResult } from "lit";
import { haIcon, mk } from "./constants.ts";
import { t, type LangSource } from "./i18n.ts";
import { gallerySectionRows } from "./library.ts";
import { openSheets } from "./state.ts";
import { errorText, toast } from "./store.ts";
import type { SheetLike } from "./types.ts";
import { attachScrollButtons, freeScroll, shouldDismissSheetDrag } from "./ui.ts";

// ---- Sheets & confirmations ----------------------------------------------

export type SheetDismissReason = "backdrop" | "escape" | "drag";

export interface SheetOpenOptions {
  title?: string;
  label?: string;
  body?: Node | string | null;
  footer?: Node | string | null;
  wide?: boolean;
  beforeClose?: ((reason: SheetDismissReason) => boolean | void | Promise<boolean | void>) | null;
  dragDismiss?: boolean;
}

export interface ChipButtonOptions {
  pressed?: boolean | null;
  data?: Record<string, string> | null;
}

export interface GallerySectionOptions {
  carousel?: boolean;
  lang?: LangSource;
}

export interface GallerySectionResult {
  wrap: HTMLElement;
  strip: HTMLElement | null;
}

interface HandleDragState {
  id: number;
  target: EventTarget | null;
  y: number;
  ly: number;
  lt: number;
  vy: number;
  moved: boolean;
}

interface BodyTouchDragState {
  id: number;
  x: number;
  y: number;
  ly: number;
  lt: number;
  vy: number;
  state: "pending" | "dragging" | "ignored";
}

export function deepActiveElement(root: Document | ShadowRoot = document): HTMLElement | null {
  let cur: Element | null = root?.activeElement ?? null;
  while (cur && (cur as HTMLElement).shadowRoot?.activeElement) {
    cur = (cur as HTMLElement).shadowRoot!.activeElement;
  }
  return (cur as HTMLElement | null) ?? null;
}

export function closeAllSheets(): void {
  for (const sheet of [...openSheets]) sheet.close();
}

const SHEET_DRAG_SKIP =
  'input, textarea, select, [role="slider"], ha-slider, ha-switch, .lp-wheel, .lp-ct-disc, .handle';

// One native <dialog>: a bottom sheet at 600px wide or less, a dialog above.
// Escape and a tap on the backdrop close it; closing removes it.
export class ScenicZhaSheet extends LitElement implements SheetLike {
  static override styles: CSSResult = css`
    dialog {
      border: none;
      padding: 0;
      width: 440px;
      max-width: 92vw;
      max-height: 82vh;
      max-height: calc(82dvh - var(--safe-area-inset-top, 0px));
      flex-direction: column;
      overflow: hidden;
      overscroll-behavior-y: contain;
      box-sizing: border-box;
      border-radius: var(--ha-dialog-border-radius, 24px);
      background: var(--ha-card-background, var(--card-background-color, #fff));
      color: var(--primary-text-color);
      font-family: var(--paper-font-body1_-_font-family, inherit);
      box-shadow: 0 12px 40px rgba(0, 0, 0, 0.3);
    }
    dialog.wide {
      width: 560px;
      max-height: 88vh;
      max-height: calc(88dvh - var(--safe-area-inset-top, 0px));
    }
    dialog[open] {
      display: flex;
    }
    dialog::backdrop {
      background: rgba(0, 0, 0, var(--sheet-backdrop-alpha, 0.42));
    }
    .grab {
      display: none;
    }
    .grab-pill {
      width: 36px;
      height: 4px;
      border-radius: 999px;
      background: color-mix(in srgb, var(--primary-text-color) 24%, transparent);
    }
    dialog.settling {
      transition: transform 200ms cubic-bezier(0.2, 0.9, 0.3, 1);
    }
    dialog.dismissing {
      transition: transform 180ms ease-in;
    }
    @media (prefers-reduced-motion: reduce) {
      dialog.settling,
      dialog.dismissing {
        transition: none !important;
      }
    }
    @media (max-width: 600px) {
      dialog,
      dialog.wide {
        width: 100%;
        max-width: 100%;
        max-height: 86vh;
        max-height: calc(86dvh - var(--safe-area-inset-top, 0px));
        margin: auto 0 0;
        border-radius: 24px 24px 0 0;
      }
      dialog.wide {
        max-height: 92vh;
        max-height: calc(92dvh - var(--safe-area-inset-top, 0px));
      }
      dialog.draggable .grab {
        display: flex;
        flex: none;
        justify-content: center;
        align-items: center;
        height: 22px;
        padding-top: 4px;
        box-sizing: border-box;
        touch-action: none;
        cursor: grab;
        user-select: none;
        -webkit-user-select: none;
        -webkit-tap-highlight-color: transparent;
      }
      dialog.draggable.dragging .grab {
        cursor: grabbing;
      }
      dialog.draggable h2 {
        padding-top: 8px;
        touch-action: none;
        user-select: none;
        -webkit-user-select: none;
      }
      dialog .foot {
        padding-bottom: calc(16px + env(safe-area-inset-bottom, 0px));
      }
      .body:has(+ .foot:empty) {
        padding-bottom: env(safe-area-inset-bottom, 0px);
      }
    }
    h2 {
      margin: 0;
      padding: 22px 24px 10px;
      font-size: 22px;
      font-weight: 500;
      line-height: 28px;
      letter-spacing: -0.01em;
    }
    h2:empty {
      display: none;
    }
    .body {
      flex: 1 1 auto;
      min-width: 0;
      min-height: 0;
      overflow-x: hidden;
      overflow-y: auto;
      overscroll-behavior-y: contain;
    }
    .foot {
      display: flex;
      justify-content: flex-end;
      align-items: center;
      gap: 4px;
      padding: 12px 16px 16px;
    }
    .foot:empty {
      display: none;
    }
    .foot > button {
      min-height: 40px;
      -webkit-tap-highlight-color: transparent;
    }
  `;

  _dialog: HTMLDialogElement | null;
  _grab: HTMLElement | null;
  _title: HTMLElement | null;
  _body: HTMLElement | null;
  _foot: HTMLElement | null;
  _opener: HTMLElement | null;
  _beforeClose: ((reason: SheetDismissReason) => boolean | void | Promise<boolean | void>) | null;
  _closingGuard: boolean;
  _dismissedByUser: boolean;
  _dragDismiss: boolean;
  _animating: boolean;
  _dragTimer: ReturnType<typeof setTimeout> | null;
  _onTransEnd: ((ev: TransitionEvent) => void) | null;
  _cancelHandleDrag: (() => void) | null;
  _bodyDrag: BodyTouchDragState | null;
  _suppressBackdropClick: boolean;
  _suppressClickTimer: ReturnType<typeof setTimeout> | null;

  constructor() {
    super();
    this._dialog = null;
    this._grab = null;
    this._title = null;
    this._body = null;
    this._foot = null;
    this._opener = null;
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
  }

  protected override shouldUpdate(): boolean {
    return !this.hasUpdated;
  }

  protected override render(): TemplateResult {
    return html`<dialog aria-modal="true" aria-labelledby="title" tabindex="-1"><div class="grab" aria-hidden="true"><span class="grab-pill"></span></div><h2 id="title"></h2><div class="body"></div><div class="foot"></div></dialog>`;
  }

  protected override firstUpdated(): void {
    const root = this.renderRoot;
    this._dialog = root.querySelector<HTMLDialogElement>("dialog");
    this._grab = root.querySelector<HTMLElement>(".grab");
    this._title = root.querySelector<HTMLElement>("h2");
    this._body = root.querySelector<HTMLElement>(".body");
    this._foot = root.querySelector<HTMLElement>(".foot");

    const dialog = this._dialog;
    const grab = this._grab;
    const title = this._title;
    const body = this._body;
    if (!dialog || !grab || !title || !body) return;

    dialog.addEventListener("click", (ev) => {
      if (this._suppressBackdropClick) {
        this._suppressBackdropClick = false;
        return;
      }
      if (ev.target === dialog) void this._attemptDismiss("backdrop");
    });
    dialog.addEventListener("cancel", (ev) => {
      if (this._beforeClose) {
        ev.preventDefault();
        void this._attemptDismiss("escape");
      }
    });
    dialog.addEventListener("close", () => {
      this._cleanupDrag();
      openSheets.delete(this);
      this._restoreFocus();
      this.dispatchEvent(new CustomEvent("close"));
      this.remove();
    });

    const onHandleDown = (ev: PointerEvent): void => {
      if (
        !this._isBottomSheetDragEnabled() ||
        ev.isPrimary === false ||
        (ev.pointerType === "mouse" && ev.button !== 0) ||
        this._cancelHandleDrag
      ) {
        return;
      }
      const drag: HandleDragState = {
        id: ev.pointerId,
        target: ev.currentTarget,
        y: ev.clientY,
        ly: ev.clientY,
        lt: ev.timeStamp,
        vy: 0,
        moved: false,
      };
      const onMove = (me: PointerEvent): void => {
        if (me.pointerId !== drag.id) return;
        if (!drag.moved) {
          if (me.clientY - drag.y <= 4) return;
          drag.moved = true;
          drag.y = Math.min(me.clientY, drag.y + 4);
          try {
            (drag.target as Element | null)?.setPointerCapture?.(me.pointerId);
          } catch {
            // ignore
          }
        }
        const dt = me.timeStamp - drag.lt;
        if (dt > 0) {
          drag.vy = 0.7 * ((me.clientY - drag.ly) / dt) + 0.3 * drag.vy;
          drag.ly = me.clientY;
          drag.lt = me.timeStamp;
        }
        this._applyDrag(Math.max(0, me.clientY - drag.y));
      };
      const onEnd = (ee: PointerEvent): void => {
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
          try {
            (drag.target as Element | null)?.releasePointerCapture?.(drag.id);
          } catch {
            // ignore
          }
        }
      };
    };
    grab.addEventListener("pointerdown", onHandleDown);
    title.addEventListener("pointerdown", onHandleDown);

    body.addEventListener(
      "touchstart",
      (ev: TouchEvent) => {
        this._bodyDrag = null;
        if (!this._isBottomSheetDragEnabled() || ev.touches.length !== 1 || body.scrollTop > 0) return;
        const path = ev.composedPath?.() ?? (ev.target ? [ev.target] : []);
        if (
          path.some((n) =>
            Boolean((n as { matches?: (selector: string) => boolean } | null)?.matches?.(SHEET_DRAG_SKIP)),
          )
        ) {
          return;
        }
        for (const n of path) {
          if (n === body) break;
          const scrollTop = (n as { scrollTop?: unknown } | null)?.scrollTop;
          if (typeof scrollTop === "number" && scrollTop > 0) return;
        }
        const t = ev.touches[0];
        this._bodyDrag = {
          id: t.identifier,
          x: t.clientX,
          y: t.clientY,
          ly: t.clientY,
          lt: ev.timeStamp,
          vy: 0,
          state: "pending",
        };
      },
      { passive: true },
    );
    body.addEventListener(
      "touchmove",
      (ev: TouchEvent) => {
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
          if (body.scrollTop > 0) {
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
      },
      { passive: false },
    );
    const onBodyTouchEnd = (ev: TouchEvent): void => {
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
    body.addEventListener("touchend", onBodyTouchEnd, { passive: true });
    body.addEventListener("touchcancel", onBodyTouchEnd, { passive: true });
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    openSheets.delete(this);
    this._opener = null;
    this._cleanupDrag();
  }

  async _attemptDismiss(reason: SheetDismissReason): Promise<void> {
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

  _suppressNextBackdropClick(): void {
    if (this._suppressClickTimer != null) clearTimeout(this._suppressClickTimer);
    this._suppressBackdropClick = true;
    this._suppressClickTimer = setTimeout(() => {
      this._suppressBackdropClick = false;
      this._suppressClickTimer = null;
    }, 0);
  }

  _isBottomSheetDragEnabled(): boolean {
    return Boolean(
      this._dragDismiss &&
        this._dialog?.open &&
        !this._closingGuard &&
        !this._animating &&
        window.matchMedia?.("(max-width: 600px)")?.matches,
    );
  }

  _clearTransition(): void {
    if (this._dragTimer != null) {
      clearTimeout(this._dragTimer);
      this._dragTimer = null;
    }
    if (this._onTransEnd && this._dialog) {
      this._dialog.removeEventListener?.("transitionend", this._onTransEnd as EventListener);
      this._onTransEnd = null;
    }
    this._animating = false;
  }

  _resetDragStyle(): void {
    this._clearTransition();
    if (!this._dialog) return;
    this._dialog.classList.remove("dragging", "settling", "dismissing");
    this._dialog.style.transform = "";
    this._dialog.style.removeProperty?.("--sheet-backdrop-alpha");
  }

  _applyDrag(dy: number): void {
    if (!this._dialog) return;
    const y = Math.max(0, dy);
    this._clearTransition();
    this._dialog.classList.remove("settling", "dismissing");
    this._dialog.classList.add("dragging");
    this._dialog.style.transform = `translateY(${y}px)`;
    const h = this._dialog.getBoundingClientRect?.().height || 400;
    const alpha = Math.max(0, 0.42 * (1 - y / h));
    this._dialog.style.setProperty?.("--sheet-backdrop-alpha", alpha.toFixed(3));
  }

  _runTransition(
    cls: string,
    transform: string,
    backdropAlpha: string | null,
    fallbackMs: number,
    done: () => void,
  ): void {
    if (!this._dialog) return;
    this._animating = true;
    this._dialog.classList.add(cls);
    this._dialog.style.transform = transform;
    if (backdropAlpha === null) this._dialog.style.removeProperty?.("--sheet-backdrop-alpha");
    else this._dialog.style.setProperty?.("--sheet-backdrop-alpha", String(backdropAlpha));
    let finished = false;
    const finish = (): void => {
      if (finished) return;
      finished = true;
      this._clearTransition();
      done();
    };
    this._onTransEnd = (ev: TransitionEvent) => {
      if (ev.target === this._dialog && ev.propertyName === "transform") finish();
    };
    this._dialog.addEventListener("transitionend", this._onTransEnd as EventListener);
    this._dragTimer = setTimeout(finish, fallbackMs);
  }

  _finishDrag(dy: number, vy: number, cancelled: boolean): void {
    if (!this._dialog) return;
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
      void this._attemptDismiss("drag");
    } else {
      if (reduced) {
        this._resetDragStyle();
        void this._attemptDismiss("drag");
        return;
      }
      this._runTransition("dismissing", "translateY(100%)", "0", 220, () => {
        this._resetDragStyle();
        void this._attemptDismiss("drag");
      });
    }
  }

  _cleanupDrag(): void {
    this._cancelHandleDrag?.();
    this._bodyDrag = null;
    if (this._suppressClickTimer != null) {
      clearTimeout(this._suppressClickTimer);
      this._suppressClickTimer = null;
    }
    this._suppressBackdropClick = false;
    this._resetDragStyle();
  }

  setWide(on: boolean): void {
    this._dialog?.classList.toggle("wide", Boolean(on));
  }

  private _findFirstFocusable(dialog: HTMLDialogElement): HTMLElement | null {
    const candidates = dialog.querySelectorAll<HTMLElement>(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    );
    for (const el of candidates) {
      if (!el.closest("[hidden]")) return el;
    }
    return null;
  }

  _restoreFocus(): void {
    const opener = this._opener;
    this._opener = null;
    if (opener?.isConnected && typeof opener.focus === "function") {
      opener.focus();
    }
  }

  open({
    title = "",
    label = "",
    body = null,
    footer = null,
    wide = false,
    beforeClose = null,
    dragDismiss = true,
  }: SheetOpenOptions = {}): void {
    if (!this.hasUpdated) this.performUpdate();
    const dialog = this._dialog;
    if (!dialog) return;
    this._opener = deepActiveElement();
    this._beforeClose = beforeClose;
    this._dragDismiss = Boolean(dragDismiss);
    dialog.classList.toggle("draggable", this._dragDismiss);
    this.setWide(wide);
    if (this._title) this._title.textContent = title;
    if (!title && label) {
      dialog.removeAttribute("aria-labelledby");
      dialog.setAttribute("aria-label", label);
    } else {
      dialog.removeAttribute("aria-label");
      dialog.setAttribute("aria-labelledby", "title");
    }
    if (body) this._body?.append(body);
    if (footer) this._foot?.append(footer);
    openSheets.add(this);
    dialog.showModal();
    const active = deepActiveElement();
    if (!active || !dialog.contains(active)) {
      const firstFocusable = this._findFirstFocusable(dialog);
      if (firstFocusable) {
        firstFocusable.focus();
      } else {
        if (!dialog.hasAttribute("tabindex")) dialog.setAttribute("tabindex", "-1");
        dialog.focus();
      }
    }
  }

  close(): void {
    openSheets.delete(this);
    if (this._dialog?.open) {
      this._dialog.close();
      this._restoreFocus();
    } else {
      this._cleanupDrag();
      this._restoreFocus();
      this.remove();
    }
  }
}

export function openSheet({
  title = "",
  label = "",
  body = null,
  footer = null,
  wide = false,
  beforeClose = null,
  dragDismiss = true,
}: SheetOpenOptions = {}): ScenicZhaSheet {
  const sheet = document.createElement("scenic-zha-sheet") as ScenicZhaSheet;
  document.body.appendChild(sheet);
  sheet.open({ title, label, body, footer, wide, beforeClose, dragDismiss });
  return sheet;
}

export const textButton = (
  label: string,
  onclick: (ev: MouseEvent) => void,
  color = "var(--primary-color)",
): HTMLButtonElement =>
  mk("button", {
    type: "button",
    textContent: label,
    onclick,
    style: `border: 0; background: none; font: inherit; font-weight: 500; font-size: 14px; padding: 8px 12px; border-radius: 18px;
          cursor: pointer; color: ${color};`,
  });

export function sheetFooter(
  buttons: ReadonlyArray<Node | string | false | null | undefined>,
): DocumentFragment {
  const frag = document.createDocumentFragment();
  frag.append(...buttons.filter((b): b is Node | string => Boolean(b)));
  return frag;
}

export function penButton(label: string, onClick: (ev: MouseEvent) => void): HTMLButtonElement {
  const btn = textButton("", onClick);
  btn.style.cssText += "margin-right: auto; display: grid; place-items: center;";
  btn.title = label;
  btn.setAttribute("aria-label", label);
  btn.append(haIcon("mdi:pencil"));
  return btn;
}

export function chipButton(
  label: string,
  onClick: (ev: MouseEvent) => void,
  { pressed = null, data = null }: ChipButtonOptions = {},
): HTMLButtonElement {
  const btn = mk("button", { type: "button", className: "chip", textContent: label, onclick: onClick });
  if (data) Object.assign(btn.dataset, data);
  if (pressed != null) btn.setAttribute("aria-pressed", String(Boolean(pressed)));
  return btn;
}

export function gallerySection(
  title: string,
  cards: ReadonlyArray<Node>,
  { carousel = false, lang = "en" }: GallerySectionOptions = {},
): GallerySectionResult {
  const head = mk("div", { className: "sec-head" }, mk("h3", { textContent: title }));
  const wrap = mk("section", { className: "sec" }, head);
  if (carousel) {
    const slot = mk("span");
    head.append(slot);
    const strip = mk("div", { className: "gstrip" }, ...cards);
    strip.style.setProperty("--grows", String(gallerySectionRows(cards.length)));
    const scroller = mk("div", { className: "gstrip-scroll" }, strip);
    freeScroll(scroller);
    attachScrollButtons(scroller, slot, title, lang);
    wrap.append(scroller);
    return { wrap, strip: scroller };
  }
  wrap.append(mk("div", { className: "grid-2" }, ...cards));
  return { wrap, strip: null };
}

// Just the question, the action (in the destructive colour) and Cancel.
export function confirmAction(
  question: string,
  actionLabel: string,
  opts?: { lang?: LangSource },
): Promise<boolean> {
  return new Promise((resolve) => {
    const q = mk("p", {
      textContent: question,
      style: "margin: 0; padding: 22px 24px 6px; font-size: 16px;",
    });
    let sheet: ScenicZhaSheet | null = null;
    const choices: Array<[string, boolean]> = [
      [t("common_cancel", opts?.lang), false],
      [actionLabel, true],
    ];
    const footer = sheetFooter(
      choices.map(([label, answer]) =>
        textButton(
          label,
          () => {
            resolve(answer);
            sheet?.close();
          },
          answer ? "var(--error-color, #db4437)" : undefined,
        ),
      ),
    );
    sheet = openSheet({ title: "", label: question, body: q, footer, dragDismiss: false });
    sheet.addEventListener("close", () => resolve(false));
  });
}

export { shouldDismissSheetDrag };
