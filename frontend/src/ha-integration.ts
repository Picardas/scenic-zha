import { hex, hsvToRgb, rgbToHsv, shownColour, stateRgb } from "./colors.ts";
import { DOMAIN, SHARED_RETRY_S, SHARED_TRIES, STRATEGY } from "./constants.ts";
import { listenOnlineWake, loadSetup } from "./store.ts";
import type { HassEntity, HomeAssistant, RgbTuple, UiOptionsPayload } from "./types.ts";

interface RecolourableElement extends HTMLElement {
  _config?: { entity?: string; color?: unknown };
  hass?: HomeAssistant;
  stateObj?: HassEntity;
  updated?: (...args: unknown[]) => unknown;
  requestUpdate?: () => void;
}

interface RecolourTarget {
  tag: string;
  props: readonly string[];
  find: (el: RecolourableElement) => HTMLElement | null | undefined;
  stateObj: (el: RecolourableElement) => HassEntity | undefined;
  skip: (el: RecolourableElement) => boolean;
}

interface InstalledPatch {
  proto: RecolourableElement;
  wrapper: (this: RecolourableElement, ...args: unknown[]) => unknown;
  previous: PropertyDescriptor | null;
}

export interface LightRecolourOptions {
  colour: (rgb: RgbTuple) => RgbTuple;
  log?: Pick<Console, "warn">;
  maxErrors?: number;
  maxMissStreak?: number;
}

export interface LightRecolourStatus {
  active: boolean;
  backedOff: boolean;
  reason: string;
  matched: number;
  missed: number;
  errors: number;
}

export interface LightRecolourController {
  enable: () => boolean;
  disable: () => void;
  status: () => LightRecolourStatus;
}

export interface OverviewLightsRedirectOptions {
  win?: Pick<Window, "addEventListener" | "removeEventListener" | "dispatchEvent">;
  loc?: Pick<Location, "pathname" | "search"> | null;
  hist?: Pick<History, "replaceState">;
  makeEvent?: (type: string, detail: unknown) => Event;
}

export interface OverviewLightsRedirectStatus {
  active: boolean;
  target: string | null;
}

export interface OverviewLightsRedirectController {
  enable: (targetPath: string) => boolean;
  disable: () => void;
  check: () => boolean;
  status: () => OverviewLightsRedirectStatus;
}

interface ScenicWindow extends Window {
  __scenicZhaRecolour?: LightRecolourController;
  __scenicZhaOverviewRedirect?: OverviewLightsRedirectController;
  scenicZhaUiOptionsFollowing?: boolean;
  scenicZhaAddingDashboard?: boolean;
}

interface HomeAssistantElement extends Element {
  hass?: HomeAssistant;
}

// ---- Our colours in Home Assistant's own light cards -----------------------
//
// Opt-in, through the "Recolour Home Assistant light cards" switch. Home
// Assistant works out a light's colour inside the tile card's and the light
// dialog's brightness slider's render() and writes it as an inline CSS
// variable. That code can't be replaced, so we wrap each element's updated()
// (Lit calls it after every render, before the browser paints, so nothing
// flickers). If the colour Home Assistant just wrote is exactly what its own
// rule gives for the light's rgb_color, we write shownColour's instead.
// Anything we don't recognise is left alone. If Home Assistant's colours stop
// matching its known rule, or we throw, we put its colours back and stop
// until the switch is turned on again.

/**
 * Patches HA's tile card and light brightness slider `updated()` hooks to apply
 * `colour()` when the inline CSS variable matches HA's own RGB formula, with
 * automatic back-off and full restoration on mismatch or error.
 */
export function createLightRecolour({
  colour,
  log = console,
  maxErrors = 3,
  maxMissStreak = 12,
}: LightRecolourOptions): LightRecolourController {
  // Home Assistant's rule (hui-tile-card and ha-state-control-light-brightness):
  // in HSV, a saturation under 0.1 sets the value to 225, under 0.4 lifts the saturation to 0.4.
  const haRule = (rgb: RgbTuple): RgbTuple => {
    let [h, s, v] = rgbToHsv(rgb);
    if (s < 0.1) v = 225;
    else if (s < 0.4) s = 0.4;
    return hsvToRgb(h, s, v);
  };
  const fromHex = (text: string): RgbTuple | null => {
    const m = /^#([0-9a-f]{6})$/i.exec(text);
    return m ? ([0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)) as RgbTuple) : null;
  };
  const close = (a: readonly number[], b: readonly number[]): boolean =>
    a.every((n, i) => Math.abs(n - b[i]) <= 2);
  const validRgb = (v: unknown): v is RgbTuple =>
    Array.isArray(v) && v.length >= 3 && v.slice(0, 3).every((n) => typeof n === "number" && Number.isFinite(n));

  // find: the element Home Assistant writes the colour on; props: the variables it writes.
  // skip: the card has a colour of its own set by the user.
  const TARGETS: readonly RecolourTarget[] = [
    {
      tag: "hui-tile-card", // icon, border, ripple and the brightness slider feature all use --tile-color
      props: ["--tile-color"],
      find: (el) => el.shadowRoot?.querySelector<HTMLElement>('ha-card[style*="--tile-color"]'),
      stateObj: (el) => (el._config?.entity ? el.hass?.states?.[el._config.entity] : undefined),
      skip: (el) => Boolean(el._config?.color),
    },
    {
      tag: "ha-state-control-light-brightness", // the big slider in a light's dialog
      props: ["--control-slider-color", "--control-slider-background"],
      find: (el) => el.shadowRoot?.querySelector<HTMLElement>('ha-control-slider[style*="--control-slider-color"]'),
      stateObj: (el) => el.stateObj,
      skip: () => false,
    },
  ];

  const info: LightRecolourStatus = { active: false, backedOff: false, reason: "", matched: 0, missed: 0, errors: 0 };
  let missStreak = 0;
  const installed = new Map<string, InstalledPatch>(); // tag -> { proto, wrapper, previous }
  const pending = new Set<string>(); // tags waiting for customElements.whenDefined
  const original = new WeakMap<HTMLElement, Record<string, string>>(); // node -> { prop: Home Assistant's value }
  const ours = new WeakMap<HTMLElement, Record<string, string>>(); // node -> { prop: the value we wrote }
  const touched = new Set<WeakRef<HTMLElement>>(); // WeakRefs, to restore without walking the page
  let pruneAt = 200;
  const tracked = new WeakSet<HTMLElement>();
  const memo = new Map<string, string>();

  const newHex = (rgb: RgbTuple): string => {
    const key = rgb.slice(0, 3).join(",");
    const cached = memo.get(key);
    if (cached !== undefined) return cached;
    const out = colour(rgb.slice(0, 3) as RgbTuple);
    if (!validRgb(out)) throw new Error("colour() didn't return an rgb triple");
    if (memo.size > 500) memo.clear();
    const formatted = hex(out);
    memo.set(key, formatted);
    return formatted;
  };

  function backOff(reason: string): void {
    if (info.backedOff) return;
    info.backedOff = true;
    info.reason = reason;
    log.warn?.(`Scenic-ZHA: light cards are back in Home Assistant's own colours (${reason}).`);
    restoreAll();
  }

  function apply(target: RecolourTarget, el: RecolourableElement): void {
    if (!info.active || info.backedOff) return;
    try {
      if (target.skip(el)) return;
      const node = target.find(el);
      const stateObj = target.stateObj(el);
      const rgb = stateObj?.attributes?.rgb_color;
      if (!node || !validRgb(rgb)) return; // off, a dimmer-only lamp, or a shape we don't know
      const known = haRule(rgb.slice(0, 3) as RgbTuple);
      const sourceRgb = stateRgb(stateObj) || rgb;
      for (const prop of target.props) {
        const current = node.style.getPropertyValue(prop).trim();
        const mine = ours.get(node)?.[prop];
        if (current === mine) continue; // not rewritten this render
        const seen = fromHex(current);
        if (!seen) continue; // var(--state-…) and the like: not a light colour
        if (!close(seen, known)) {
          info.missed += 1;
          if (++missStreak >= maxMissStreak) return backOff("Home Assistant's light colours changed");
          continue;
        }
        info.matched += 1;
        missStreak = 0;
        const nextHex = newHex(sourceRgb);
        original.set(node, { ...original.get(node), [prop]: current });
        ours.set(node, { ...ours.get(node), [prop]: nextHex });
        if (!tracked.has(node)) {
          tracked.add(node);
          if (touched.size >= pruneAt) {
            for (const ref of touched) {
              if (!ref.deref()) touched.delete(ref);
            }
            pruneAt = Math.max(200, touched.size * 2);
          }
          touched.add(new WeakRef(node));
        }
        node.style.setProperty(prop, nextHex);
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      if (++info.errors >= maxErrors) backOff(`errors: ${msg}`);
    }
  }

  function restoreAll(): void {
    pruneAt = 200;
    for (const ref of touched) {
      const node = ref.deref();
      if (!node) continue;
      tracked.delete(node);
      try {
        const saved = original.get(node);
        for (const [prop, mine] of Object.entries(ours.get(node) ?? {})) {
          // Only undo what is still ours: if Home Assistant wrote since, its value stands.
          if (saved && prop in saved && node.style.getPropertyValue(prop).trim() === mine) {
            node.style.setProperty(prop, saved[prop]);
          }
        }
        original.delete(node);
        ours.delete(node);
      } catch { /* nothing to undo */ }
    }
    touched.clear();
  }

  function wrap(target: RecolourTarget, ctor: CustomElementConstructor | undefined): void {
    const proto = ctor?.prototype as RecolourableElement | undefined;
    if (!proto || installed.has(target.tag)) return;
    if (typeof proto.updated !== "function" || typeof proto.requestUpdate !== "function") {
      log.warn?.(`Scenic-ZHA: ${target.tag} isn't what it used to be, so its colours are left alone.`);
      return;
    }
    const previous = Object.getOwnPropertyDescriptor(proto, "updated") ?? null;
    const inherited = proto.updated;
    const wrapper = function (this: RecolourableElement, ...args: unknown[]): unknown {
      try {
        return inherited.apply(this, args);
      } finally {
        apply(target, this); // never throws
      }
    };
    Object.defineProperty(proto, "updated", { value: wrapper, writable: true, configurable: true });
    installed.set(target.tag, { proto, wrapper, previous });
  }

  function unwrap(tag: string): void {
    const rec = installed.get(tag);
    // Another script wrapped on top of ours: leave ours in place (it does nothing while off) and
    // keep its record, so turning back on reuses it instead of stacking a second wrapper.
    if (!rec || rec.proto.updated !== rec.wrapper) return;
    installed.delete(tag);
    if (rec.previous) Object.defineProperty(rec.proto, "updated", rec.previous);
    else delete rec.proto.updated;
  }

  // Re-render the elements already on the page so they take (or drop) our colours at once.
  function sweep(): void {
    const tags = new Set(TARGETS.map((t) => t.tag));
    const walk = (root: Document | ShadowRoot, depth: number): void => {
      if (depth > 40) return;
      for (const el of root.querySelectorAll("*")) {
        const recolourable = el as RecolourableElement;
        if (tags.has(el.localName) && typeof recolourable.requestUpdate === "function") recolourable.requestUpdate();
        if (el.shadowRoot) walk(el.shadowRoot, depth + 1);
      }
    };
    try { walk(document, 0); } catch { /* best effort */ }
  }

  function enable(): boolean {
    if (!window.customElements || typeof WeakRef !== "function") return false;
    Object.assign(info, { active: true, backedOff: false, reason: "", errors: 0 });
    missStreak = 0;
    for (const target of TARGETS) {
      if (installed.has(target.tag) || pending.has(target.tag)) continue;
      const ctor = customElements.get(target.tag);
      if (ctor) wrap(target, ctor);
      else {
        // Defined late: the dialog's slider only when a light's dialog first opens.
        pending.add(target.tag);
        void customElements.whenDefined(target.tag).then(() => {
          pending.delete(target.tag);
          if (!info.active || info.backedOff) return;
          wrap(target, customElements.get(target.tag));
          sweep(); // a slider already on the page (the dialog that defined it) takes our colours now
        });
      }
    }
    sweep();
    return true;
  }

  function disable(): void {
    info.active = false;
    restoreAll();
    for (const tag of [...installed.keys()]) unwrap(tag);
    sweep();
  }

  return { enable, disable, status: () => ({ ...info }) };
}

// ---- Overview Lights redirect -------------------------------------------

const OVERVIEW_LIGHTS_RE = /^\/(?:light|(?:home|lovelace)\/lights?)(?:\/|$)/;

export function isOverviewLightsPath(pathname: unknown, targetPath: unknown): boolean {
  if (typeof pathname !== "string" || typeof targetPath !== "string" || !targetPath.trim()) return false;
  const norm = (p: string): string => p.replace(/\/+$/, "") || "/";
  const p = norm(pathname);
  const t = norm(targetPath.trim());
  if (t === "/" || p === "/" || p === t || p.startsWith(`${t}/`)) return false;
  return OVERVIEW_LIGHTS_RE.test(p);
}

/**
 * Intercepts Home Assistant's built-in Overview Lights routes and redirects them
 * to a validated root-relative `targetPath` while preserving query parameters.
 */
export function createOverviewLightsRedirect({
  win = window,
  loc = globalThis.location,
  hist = globalThis.history,
  makeEvent = (type: string, detail: unknown) => new CustomEvent(type, { detail }),
}: OverviewLightsRedirectOptions = {}): OverviewLightsRedirectController {
  let active = false;
  let redirecting = false;
  let target: string | null = null;
  const check = (): boolean => {
    if (!active || redirecting || !target || !loc || !isOverviewLightsPath(loc.pathname, target)) {
      return false;
    }
    redirecting = true;
    try {
      hist.replaceState(null, "", `${target}${loc.search || ""}`);
      win.dispatchEvent(makeEvent("location-changed", { replace: true }));
      return true;
    } finally {
      redirecting = false;
    }
  };
  const enable = (targetPath: string): boolean => {
    const clean = typeof targetPath === "string" ? targetPath.trim().replace(/\/+$/, "") : "";
    if (!clean || !clean.startsWith("/") || /^\/[\/\\]/.test(clean)) {
      disable();
      return false;
    }
    target = clean;
    if (!active) {
      active = true;
      win.addEventListener("location-changed", check);
      win.addEventListener("popstate", check);
    }
    return check();
  };
  const disable = (): void => {
    target = null;
    if (!active) return;
    active = false;
    win.removeEventListener("location-changed", check);
    win.removeEventListener("popstate", check);
  };
  return { enable, disable, check, status: () => ({ active, target }) };
}

const uiState: {
  dashboardPath: string | null;
  redirectEnabled: boolean;
  applyRedirect: (() => void) | null;
} = { dashboardPath: null, redirectEnabled: false, applyRedirect: null };

// Follows Configure > Home Assistant options live for every page.
async function followUiOptions(): Promise<void> {
  const hass = await pageHass();
  if (!hass) return;
  const recolour = createLightRecolour({ colour: shownColour });
  const redirect = createOverviewLightsRedirect();
  const win = window as ScenicWindow;
  win.__scenicZhaRecolour = recolour; // for checking from the browser console
  win.__scenicZhaOverviewRedirect = redirect;
  let recolourOn = false;
  const setRecolour = (want: boolean): void => {
    if (want === recolourOn) return;
    recolourOn = want;
    if (want) recolour.enable();
    else recolour.disable();
  };
  const applyRedirect = (): void => {
    if (uiState.redirectEnabled && uiState.dashboardPath) redirect.enable(uiState.dashboardPath);
    else redirect.disable();
  };
  uiState.applyRedirect = applyRedirect;
  let stopWake: (() => void) | null = null;
  const clearWake = (): void => {
    stopWake?.();
    stopWake = null;
  };
  const subscribe = (tries = 0): void => {
    clearWake();
    const haEl = document.querySelector("home-assistant") as HomeAssistantElement | null;
    const conn = haEl?.hass?.connection || hass.connection;
    if (!conn) return;
    conn.subscribeMessage<UiOptionsPayload>((msg) => {
      setRecolour(Boolean(msg.recolour_light_cards));
      uiState.redirectEnabled = Boolean(msg.redirect_overview_lights);
      uiState.dashboardPath = msg.dashboard_path || null;
      applyRedirect();
    }, { type: `${DOMAIN}/ui_options` }).catch(() => {
      if (tries < SHARED_TRIES) {
        setTimeout(() => subscribe(tries + 1), SHARED_RETRY_S * 1000);
        return;
      }
      stopWake = listenOnlineWake(() => {
        stopWake = null;
        subscribe(0);
      });
    });
  };
  subscribe();
}

// ---- Adding the dashboard ------------------------------------------------

async function pageHass(): Promise<HomeAssistant | null> {
  for (let i = 0; i < 120; i++) {
    const haEl = document.querySelector("home-assistant") as HomeAssistantElement | null;
    const hass = haEl?.hass;
    if (hass?.connection && hass.user) return hass;
    await new Promise((r) => setTimeout(r, 1000));
  }
  return null;
}

async function addDashboard(): Promise<void> {
  const hass = await pageHass();
  if (!hass?.user?.is_admin) return;
  let setup = null;
  for (let i = 0; i < 20 && !setup; i++) {
    setup = await loadSetup(hass, false, { preload: false }).catch(() => null);
    if (!setup) await new Promise((r) => setTimeout(r, 15000));
  }
  if (!setup?.add_dashboard) return;
  const { claimed } = await hass.callWS<{ claimed?: boolean }>({ type: `${DOMAIN}/claim_dashboard` })
    .catch(() => ({ claimed: false }));
  if (!claimed) return;
  try {
    const dashboards = await hass.callWS<Array<{ url_path: string }>>({ type: "lovelace/dashboards/list" });
    for (const d of dashboards) {
      const config = await hass.callWS<{ strategy?: { type?: string } } | null>({
        type: "lovelace/config",
        url_path: d.url_path,
      }).catch(() => null);
      if (config?.strategy?.type === STRATEGY) return;
    }
    const taken = dashboards.some((d) => d.url_path === "lights") || hass.panels?.lights;
    const urlPath = taken ? "scenic-zha-lights" : "lights";
    await hass.callWS({
      type: "lovelace/dashboards/create", url_path: urlPath, allow_single_word: true, mode: "storage",
      title: "Lights", icon: "mdi:lamps", show_in_sidebar: true, require_admin: false,
    });
    await hass.callWS({ type: "lovelace/config/save", url_path: urlPath, config: { strategy: { type: STRATEGY } } });
    uiState.dashboardPath = `/${urlPath}`;
    uiState.applyRedirect?.();
  } catch {
    hass.callWS({ type: `${DOMAIN}/claim_dashboard`, release: true }).catch(() => {});
  }
}

export function startHaIntegration(): void {
  const win = window as ScenicWindow;
  if (!win.scenicZhaUiOptionsFollowing) {
    win.scenicZhaUiOptionsFollowing = true;
    void followUiOptions();
  }
  if (!win.scenicZhaAddingDashboard) {
    win.scenicZhaAddingDashboard = true;
    void addDashboard();
  }
}
