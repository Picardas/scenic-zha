// Tests for the dashboard script's helpers, with stand-ins for the browser.
// Run from the repo root: `node tests/js/test_frontend.js`, or on a Mac without node:
// /System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc tests/js/test_frontend.js

const out = typeof print === "function" ? print : (text) => console.log(text);
const read = typeof readFile === "function"
  ? readFile
  : (path) => require("fs").readFileSync(require("path").join(__dirname, "../..", path), "utf8");

// ---- Browser stand-ins -------------------------------------------------------

let onPage = []; // what document.querySelectorAll finds
const fakeElement = (tag) => ({
  localName: tag,
  children: [],
  append(...kids) { this.children.push(...kids.flat()); },
  replaceChildren(...kids) { this.children = kids; },
  setAttribute() {},
  addEventListener() {},
});

// A customElements registry whose whenDefined resolves on define, as the browser's does.
function registry() {
  const classes = new Map();
  const waits = new Map();
  return {
    get: (tag) => classes.get(tag),
    define(tag, cls) {
      classes.set(tag, cls);
      waits.get(tag)?.();
    },
    whenDefined: (tag) => (classes.has(tag) ? Promise.resolve() : new Promise((resolve) => waits.set(tag, resolve))),
  };
}

Object.assign(globalThis, {
  window: globalThis,
  scenicZhaUiOptionsFollowing: true, // don't start the page's background tasks
  scenicZhaAddingDashboard: true,
  HTMLElement: class {},
  customElements: registry(),
  document: { createElement: fakeElement, querySelector: () => null, querySelectorAll: () => onPage },
  __scenicZhaTest: {},
});
globalThis.console ??= { log: out, warn() {}, error() {} };
globalThis.clearTimeout ??= () => {}; // jsc has setTimeout only
globalThis.queueMicrotask ??= (fn) => Promise.resolve().then(fn); // nor queueMicrotask

(0, eval)(read("custom_components/scenic_zha/frontend/scenic-zha.js"));
const T = globalThis.__scenicZhaTest;

// ---- Runner ------------------------------------------------------------------

const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const flush = async () => { for (let i = 0; i < 10; i++) await null; };
function check(ok, message) {
  if (!ok) throw new Error(message);
}
const equal = (a, b, what) => check(JSON.stringify(a) === JSON.stringify(b), `${what}: ${JSON.stringify(a)} != ${JSON.stringify(b)}`);

const shownHue = (h) => T.rgbToHsv(T.shownColour(T.hsvToRgb(h, 1, 255)))[0];
const toHex = (rgb) => `#${rgb.map((n) => n.toString(16).padStart(2, "0")).join("")}`;
const findAll = (node, pred, acc = []) => {
  if (pred(node)) acc.push(node);
  for (const child of node.children || []) findAll(child, pred, acc);
  return acc;
};

// ---- Colours -----------------------------------------------------------------

test("rgbToHsv and hsvToRgb round trip", () => {
  for (const rgb of [[255, 0, 0], [255, 128, 0], [10, 200, 90], [40, 40, 220], [128, 128, 128]]) {
    const [h, s, v] = T.rgbToHsv(rgb);
    equal(T.hsvToRgb(h, s, v), rgb, `round trip of ${rgb}`);
  }
  equal(T.rgbToHsv([255, 255, 0]), [60, 1, 255], "yellow");
});

test("shownColour preserves red/yellow and spreads oranges smoothly", () => {
  check(shownHue(0) < 1, `red shows at hue ${shownHue(0)}`);
  check(Math.abs(shownHue(60) - 60) < 1, `yellow shows at hue ${shownHue(60)}`);
  check(Math.abs(shownHue(30) - 30) < 1, `orange shows at hue ${shownHue(30)}`);
  for (let h = 1; h <= 70; h++) check(shownHue(h) >= shownHue(h - 1), `hue ${h} shows below hue ${h - 1}`);
  check(Math.abs(shownHue(61) - shownHue(60)) < 3, "a jump between hues 60 and 61");
  check(shownHue(40) - shownHue(20) > 30, "oranges 20 and 40 aren't spread apart");
});

// ---- Routine controls ------------------------------------------------------------

test("controlWidgetKind supports only the five routine helper domains", () => {
  equal(T.controlWidgetKind("input_datetime.wake", { state: "07:00:00", attributes: { has_time: true } }), "time", "input_datetime");
  equal(T.controlWidgetKind("time.quiet", { state: "22:00:00" }), "time", "time");
  equal(T.controlWidgetKind("input_number.fade", { state: "10", attributes: { mode: "box" } }), "box", "input_number");
  equal(T.controlWidgetKind("input_select.mode", { state: "Auto", attributes: { options: ["Auto"] } }), "select", "input_select");
  equal(T.controlWidgetKind("input_boolean.enabled", { state: "on" }), "toggle", "input_boolean");
  equal(T.controlWidgetKind("switch.reading_plug", { state: "on" }), "missing", "switch ignored");
  equal(T.controlWidgetKind("number.fade", { state: "10", attributes: { mode: "box" } }), "missing", "number ignored");
  equal(T.controlWidgetKind("select.mode", { state: "Auto", attributes: { options: ["Auto"] } }), "missing", "select ignored");
});

test("applyEntityOrder puts stored ids first, appends unseen items, and ignores unknown ids", () => {
  const items = [{ entity_id: "switch.a" }, { entity_id: "switch.b" }, { entity_id: "automation.c" }];
  equal(T.applyEntityOrder(items, ["automation.c", "missing.x", "switch.b"]).map((i) => i.entity_id), ["automation.c", "switch.b", "switch.a"], "ordered");
  equal(T.applyEntityOrder(items, []).map((i) => i.entity_id), ["switch.a", "switch.b", "automation.c"], "empty order");
  equal(T.applyEntityOrder(items, null).map((i) => i.entity_id), ["switch.a", "switch.b", "automation.c"], "missing order");
});

test("roomAutomationsFor filters by zone_id (string/number), applies shared automation_order, and omits non-matching zones", () => {
  const prevData = T.shared.data;
  try {
    T.shared.data = null;
    equal(T.roomAutomationsFor("1001"), [], "null shared data returns []");

    T.shared.data = {
      room_automations: [
        { entity_id: "automation.a", zone_ids: ["1001", "56722"] },
        { entity_id: "automation.b", zone_ids: [1001] },
        { entity_id: "script.c", zone_ids: ["1001", "1003"] },
        { entity_id: "automation.other", zone_ids: ["1002"] },
      ],
      automation_order: ["script.c", "automation.missing", "automation.b"],
    };
    equal(
      T.roomAutomationsFor("1001").map((a) => a.entity_id),
      ["script.c", "automation.b", "automation.a"],
      "string zone_id filters and applies shared order",
    );
    equal(
      T.roomAutomationsFor(1001).map((a) => a.entity_id),
      ["script.c", "automation.b", "automation.a"],
      "numeric zone_id matches string/number zone_ids and shared order",
    );
    equal(
      T.roomAutomationsFor("1003").map((a) => a.entity_id),
      ["script.c"],
      "single-item zone keeps order",
    );
    equal(T.roomAutomationsFor("9999"), [], "non-matching zone returns []");
  } finally {
    T.shared.data = prevData;
  }
});

// ---- Scene editor ----------------------------------------------------------------

test("SceneEditor White point clears on colour change and respects zone Kelvin bounds", () => {
  const baseScene = () => ({
    key: "custom:1", source: "custom", kind: "palette", name: "Night", rgb_colors: [[255, 140, 40]], brightness: [10],
    color_temperature: { kelvin: 2200, brightness: 10 },
  });

  // Brightness change preserves kelvin and updates brightness.
  const briEditor = new T.SceneEditor({}, { zone_id: "9" }, baseScene(), null, null);
  equal(briEditor.previewMessage().color_temperature, { kelvin: 2200, brightness: 10 }, "untouched");
  Object.assign(briEditor, { body: fakeElement("div"), saveBtn: {}, buttons: [] });
  briEditor.render();
  findAll(briEditor.body, (n) => n.type === "range")[0].oninput({ target: { value: "100" } });
  let saved = null;
  briEditor.send = (msg) => (saved = msg);
  briEditor.save();
  equal(briEditor.previewMessage().color_temperature, { kelvin: 2200, brightness: 100 }, "brightness preview keeps kelvin");
  equal(saved.color_temperature, { kelvin: 2200, brightness: 100 }, "brightness save keeps kelvin");

  // Colour change clears color_temperature to null.
  const colEditor = new T.SceneEditor({}, { zone_id: "9" }, baseScene(), null, null);
  Object.assign(colEditor, { body: fakeElement("div"), saveBtn: {}, buttons: [] });
  colEditor.render();
  findAll(colEditor.body, (n) => n.type === "color")[0].oninput({ target: { value: "#00ff00" } });
  saved = null;
  colEditor.send = (msg) => (saved = msg);
  colEditor.save();
  check(colEditor.previewMessage().color_temperature === null, "color: preview clears white point");
  check(saved.color_temperature === null && "color_temperature" in saved, "color: save clears white point");

  // White slider respects zone Kelvin bounds and preserves brightness edits.
  for (const [ctMin, ctMax, targetK] of [[1000, 20000, 1000], [2000, 6500, 2200]]) {
    const zone = { zone_id: "9", ct_min_kelvin: ctMin, ct_max_kelvin: ctMax, lamps: [] };
    const scene = {
      key: "custom:w", source: "custom", kind: "palette", name: "White", rgb_colors: [[255, 190, 120]], brightness: [40],
      color_temperature: { kelvin: 2700, brightness: 40 },
    };
    const editor = new T.SceneEditor({}, zone, scene, null, null);
    Object.assign(editor, { ctMin, ctMax, hasCt: true, body: fakeElement("div"), saveBtn: {}, buttons: [] });
    editor.render();
    const ranges = findAll(editor.body, (n) => n.type === "range");
    equal(ranges.length, 2, "brightness and white sliders");
    equal(ranges[1].min, ctMin, "white min");
    equal(ranges[1].max, ctMax, "white max");
    ranges[1].oninput({ target: { value: String(targetK) } });
    ranges[0].oninput({ target: { value: "80" } });
    saved = null;
    editor.send = (msg) => (saved = msg);
    editor.save();
    equal(editor.previewMessage().color_temperature, { kelvin: targetK, brightness: 80 }, "preview keeps white");
    equal(saved.color_temperature, { kelvin: targetK, brightness: 80 }, "save keeps white");
  }
});

// ---- Recolouring Home Assistant's light cards --------------------------------------

const TILE = "hui-tile-card";
const SLIDER = "ha-state-control-light-brightness";
const RED = [255, 0, 0];
const HA_RED = "#ff0000"; // Home Assistant's own colour for RED

class LitStub {
  updated() {}
  requestUpdate() { this.requests = (this.requests || 0) + 1; }
}
const styled = (values) => ({
  values,
  style: { getPropertyValue: (p) => values[p] ?? "", setProperty: (p, v) => { values[p] = v; } },
});
const shadow = (node) => ({ querySelector: () => node, querySelectorAll: () => [] });

// A fresh page: its own registry and tile and slider classes. `late`: the slider isn't defined yet.
function freshPage({ late = false } = {}) {
  globalThis.customElements = registry();
  onPage = [];
  const Tile = class extends LitStub {};
  const Slider = class extends LitStub {};
  customElements.define(TILE, Tile);
  if (!late) customElements.define(SLIDER, Slider);
  return { Tile, Slider };
}
function tile(Tile, value, config = {}) {
  const node = styled({ "--tile-color": value });
  const el = Object.assign(new Tile(), {
    _config: { entity: "light.x", ...config },
    hass: { states: { "light.x": { attributes: { rgb_color: RED } } } },
    shadowRoot: shadow(node),
  });
  return { el, node: node.values };
}
function slider(Slider, values) {
  const node = styled(values);
  const el = Object.assign(new Slider(), { localName: SLIDER, stateObj: { attributes: { rgb_color: RED } }, shadowRoot: shadow(node) });
  return { el, node: node.values };
}
const recolour = (opts = {}) => T.createLightRecolour({ colour: T.shownColour, log: { warn() {} }, ...opts });
const OURS = toHex(T.shownColour(RED));

test("recolours Home Assistant's colour, and puts it back when turned off", () => {
  const { Tile } = freshPage();
  const own = Tile.prototype.updated;
  const r = recolour();
  r.enable();
  const { el, node } = tile(Tile, HA_RED);
  el.updated();
  equal(node["--tile-color"], OURS, "recoloured");
  r.disable();
  equal(node["--tile-color"], HA_RED, "restored");
  check(Tile.prototype.updated === own, "updated() still wrapped");
});

test("leaves a card's own colour and unknown values alone", () => {
  const { Tile } = freshPage();
  recolour().enable();
  const custom = tile(Tile, "#123456", { color: "teal" });
  const variable = tile(Tile, "var(--state-light-active-color)");
  custom.el.updated();
  variable.el.updated();
  equal(custom.node["--tile-color"], "#123456", "custom colour");
  equal(variable.node["--tile-color"], "var(--state-light-active-color)", "variable");
});

test("backs off after a streak of colours it doesn't know", () => {
  const { Tile } = freshPage();
  const r = recolour({ maxMissStreak: 3 });
  r.enable();
  const ours = tile(Tile, HA_RED);
  ours.el.updated();
  const odd = tile(Tile, "#00ff00");
  for (let i = 0; i < 3; i++) odd.el.updated();
  check(r.status().backedOff, "not backed off");
  equal(ours.node["--tile-color"], HA_RED, "ours restored");
});

test("backing off on the slider's first colour leaves the second alone", () => {
  const { Slider } = freshPage();
  const r = recolour({ maxMissStreak: 1 });
  r.enable();
  const { el, node } = slider(Slider, { "--control-slider-color": "#123456", "--control-slider-background": HA_RED });
  el.updated();
  check(r.status().backedOff, "not backed off");
  equal(node["--control-slider-background"], HA_RED, "second colour");
});

test("turning off and on again under another script's wrapper doesn't wrap twice", () => {
  const { Tile } = freshPage();
  const r = recolour();
  r.enable();
  const ours = Tile.prototype.updated;
  const theirs = function (...args) { return ours.apply(this, args); };
  Tile.prototype.updated = theirs;
  r.disable();
  r.enable();
  check(Tile.prototype.updated === theirs, "wrapped again on top of the other script");
  const { el, node } = tile(Tile, HA_RED);
  el.updated();
  equal(node["--tile-color"], OURS, "recoloured through the other wrapper");
});

test("a slider defined late re-renders at once", async () => {
  const { Slider } = freshPage({ late: true });
  recolour().enable();
  const { el } = slider(Slider, { "--control-slider-color": HA_RED });
  onPage = [el];
  customElements.define(SLIDER, Slider);
  await flush();
  check(el.requests === 1, `requestUpdate called ${el.requests ?? 0} times`);
});

// ---- Shared settings and the setup -------------------------------------------------

test("the last card gone unsubscribes, and the next one subscribes afresh", async () => {
  let subscribed = 0;
  let unsubscribed = 0;
  const hass = { connection: { subscribeMessage: async () => { subscribed++; return () => { unsubscribed++; }; } } };
  const card = { _sharedChanged() {} };
  T.watchShared(hass, card);
  await flush();
  T.unwatchShared(card);
  await flush();
  check(subscribed === 1 && unsubscribed === 1, `subscribed ${subscribed}, unsubscribed ${unsubscribed}`);
  T.watchShared(hass, card);
  await flush();
  check(subscribed === 2, "not subscribed again");
  T.unwatchShared(card);
  await flush();
});

test("a renamed or added room loads the setup afresh for open cards", async () => {
  let asked = 0;
  const zone = { zone_id: 1, light_entity_id: "light.living", lamps: [{ entity_id: "light.a" }], plugs: [{ entity_id: "switch.plug_a" }] };
  const hass = (name, plugName = "Plug A") => ({
    states: {
      "light.living": { attributes: { friendly_name: name } },
      "switch.plug_a": { attributes: { friendly_name: plugName } },
    },
    callWS: async () => { asked++; return { zones: [zone] }; },
  });
  await T.loadSetup(hass("Living"), true);
  const card = { changed: 0, _sharedChanged() { this.changed++; } };
  T.shared.cards.add(card);
  try {
    T.checkRooms(hass("Living"));
    await flush();
    check(asked === 1 && card.changed === 0, "loaded again with nothing changed");
    T.checkRooms(hass("Lounge"));
    await flush();
    check(asked === 2 && card.changed === 1, `renamed: asked ${asked}, cards told ${card.changed}`);
    T.checkRooms(hass("Lounge", "Desk Plug"));
    await flush();
    check(asked === 3 && card.changed === 2, `plug renamed: asked ${asked}, cards told ${card.changed}`);
    T.shared.data = { zone_scenes: { 1: [], 2: [] } };
    T.checkRooms();
    await flush();
    check(asked === 4, "a new room didn't load the setup");
  } finally {
    T.shared.cards.delete(card);
    T.shared.data = null;
  }
});

test("checkRooms baselines config_revision passively and reloads when config_revision increments", async () => {
  let asked = 0;
  const zone = { zone_id: 1, light_entity_id: "light.living", lamps: [{ entity_id: "light.a" }] };
  const hass = {
    states: { "light.living": { attributes: { friendly_name: "Living" } } },
    callWS: async () => { asked++; return { zones: [zone] }; },
  };
  const card = { changed: 0, _sharedChanged() { this.changed++; } };
  T.shared.data = null;
  await T.loadSetup(hass, true);
  T.shared.cards.add(card);
  try {
    // Initial config_revision is baselined passively with no redundant /config fetch.
    T.shared.data = { zone_scenes: { 1: [] }, config_revision: 10 };
    T.checkRooms(hass);
    await flush();
    check(asked === 1 && card.changed === 0, `initial baseline should not refetch (asked ${asked}, changed ${card.changed})`);

    // Same revision does not refetch.
    T.checkRooms(hass);
    await flush();
    check(asked === 1 && card.changed === 0, "same revision should not refetch");

    // Incremented revision triggers loadSetup(hass, true) and notifies open cards.
    T.shared.data = { zone_scenes: { 1: [] }, config_revision: 11 };
    T.checkRooms(hass);
    await flush();
    check(asked === 2 && card.changed === 1, `incremented revision should refetch once (asked ${asked}, changed ${card.changed})`);

    // Re-checking at the same new revision does not refetch again.
    T.checkRooms(hass);
    await flush();
    check(asked === 2 && card.changed === 1, "settled new revision should not refetch again");
  } finally {
    T.shared.cards.delete(card);
    T.shared.data = null;
  }
});

// ---- Overview Lights redirect ----------------------------------------------

test("isOverviewLightsPath matches HA Overview light routes and avoids loops", () => {
  for (const path of ["/light", "/light/", "/light/0", "/home/lights", "/home/light", "/lovelace/lights"]) {
    check(T.isOverviewLightsPath(path, "/scenic-zha-lights") === true, `matches ${path}`);
  }
  for (const path of ["/lights", "/lights/lights", "/scenic-zha-lights", "/scenic-zha-lights/0", "/home", "/config/lights", "/"]) {
    check(T.isOverviewLightsPath(path, path === "/lights/lights" ? "/lights" : "/scenic-zha-lights") === false, `ignores ${path}`);
  }
  check(T.isOverviewLightsPath("/light", "") === false, "ignores empty target");
  check(T.isOverviewLightsPath("/light", null) === false, "ignores null target");
});

test("createOverviewLightsRedirect replaces matching routes and cleans up on disable", () => {
  const listeners = {};
  const dispatched = [];
  const replaced = [];
  const loc = { pathname: "/home/lights", search: "?historyBack=1" };
  const win = {
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); },
    removeEventListener(type, fn) { listeners[type] = (listeners[type] || []).filter((f) => f !== fn); },
    dispatchEvent(ev) {
      dispatched.push(ev);
      (listeners[ev.type] || []).forEach((fn) => fn(ev));
    },
  };
  const hist = {
    replaceState(_state, _title, url) {
      replaced.push(url);
      const [pathname, search = ""] = url.split("?");
      loc.pathname = pathname;
      loc.search = search ? `?${search}` : "";
    },
  };
  const redirect = T.createOverviewLightsRedirect({
    win,
    loc,
    hist,
    makeEvent: (type, detail) => ({ type, detail }),
  });

  check(redirect.enable("/scenic-zha-lights") === true, "redirects immediately on enable");
  equal(replaced, ["/scenic-zha-lights?historyBack=1"], "preserves query string");
  equal(dispatched, [{ type: "location-changed", detail: { replace: true } }], "dispatches once without looping");

  loc.pathname = "/light/0";
  loc.search = "";
  win.dispatchEvent({ type: "location-changed", detail: {} });
  equal(replaced, ["/scenic-zha-lights?historyBack=1", "/scenic-zha-lights"], "redirects on location-changed");

  loc.pathname = "/lovelace/lights";
  listeners.popstate.forEach((fn) => fn());
  equal(replaced.length, 3, "redirects on popstate");

  loc.pathname = "/home/lights";
  redirect.enable(null);
  equal(redirect.status(), { active: false, target: null }, "null target disables redirect");
  win.dispatchEvent({ type: "location-changed", detail: {} });
  equal(replaced.length, 3, "does not redirect after disable");
});

// ---- Desktop scroll buttons -------------------------------------------------------

test("attachScrollButtons hides when content fits and scrolls/disables at edges", () => {
  const prevCreate = document.createElement;
  const prevCancel = globalThis.cancelAnimationFrame;
  const cancelled = [];
  globalThis.cancelAnimationFrame = (id) => cancelled.push(id);
  document.createElement = (tag) => {
    const handlers = {};
    return Object.assign(fakeElement(tag), {
      addEventListener(type, fn) { (handlers[type] ||= []).push(fn); },
      click() { (handlers.click || []).forEach((fn) => fn()); },
    });
  };
  try {
    const slot = fakeElement("span");
    const el = {
      scrollWidth: 300,
      clientWidth: 300,
      scrollLeft: 0,
      _glide: 42,
      addEventListener() {},
      scrollTo({ left }) { this.scrollLeft = left; },
    };
    const { nav, prev, next, sync } = T.attachScrollButtons(el, slot, "Scenes");
    check(nav.hidden === true, "hidden when content fits");
    check(prev.disabled === true && next.disabled === true, "disabled when content fits");

    el.scrollWidth = 900;
    sync();
    check(nav.hidden === false, "shown when overflowing");
    check(prev.disabled === true && next.disabled === false, "left disabled, right enabled at start");

    next.click();
    equal(cancelled, [42], "cancels momentum glide");
    equal(el.scrollLeft, 240, "scrolls forward by 80% of width");
    check(prev.disabled === false && next.disabled === false, "both enabled mid-strip");

    next.click();
    next.click();
    equal(el.scrollLeft, 600, "clamps at right edge");
    check(next.disabled === true && prev.disabled === false, "right disabled at end");

    prev.click();
    prev.click();
    prev.click();
    equal(el.scrollLeft, 0, "clamps at left edge");
    check(prev.disabled === true && next.disabled === false, "left disabled back at start");

    el.scrollWidth = 300;
    sync();
    check(nav.hidden === true, "hides again when no longer overflowing");
  } finally {
    document.createElement = prevCreate;
    globalThis.cancelAnimationFrame = prevCancel;
  }
});

// ---- Scene order and drag-to-reorder ----------------------------------------------

test("sceneOrder orders saved keys, appends unseen keys, drops missing keys, and omits hidden", () => {
  const result = T.sceneOrder(
    ["bright", "relax", "read", "candle"],
    { order: ["read", "gone", "bright"], hidden: ["relax"] },
  );
  equal(result, { order: ["read", "bright", "relax", "candle"] }, "normalized order");
  check(!("hidden" in result), "hidden omitted");
  equal(Object.keys(result), ["order"], "only order key returned");

  const fallback = T.sceneOrder(["candle", "relax", "natural_light"], null);
  equal(fallback, { order: ["natural_light", "relax", "candle"] }, "default order");
  check(!("hidden" in fallback), "default omits hidden");
});

test("sortable without handle uses touch hold delay, cancels on swipe, skips buttons, and only fires moved on change", () => {
  const prevSetTimeout = globalThis.setTimeout;
  const prevClearTimeout = globalThis.clearTimeout;
  const prevRAF = globalThis.requestAnimationFrame;
  const prevCAF = globalThis.cancelAnimationFrame;

  let nextTimer = 1;
  const timers = new Map();
  globalThis.setTimeout = (fn, ms) => {
    const id = nextTimer++;
    timers.set(id, { fn, ms });
    return id;
  };
  globalThis.clearTimeout = (id) => timers.delete(id);
  globalThis.requestAnimationFrame = () => 1;
  globalThis.cancelAnimationFrame = () => {};

  try {
    const listHandlers = {};
    const order = [];
    const movedCalls = [];
    const makeItem = (id, index) => {
      const classes = new Set();
      const item = {
        dataset: { id },
        style: {},
        classList: {
          add: (c) => classes.add(c),
          remove: (c) => classes.delete(c),
          contains: (c) => classes.has(c),
        },
        getBoundingClientRect: () => {
          const i = order.indexOf(item);
          return { left: i * 100, right: i * 100 + 90, top: 0, bottom: 88 };
        },
        before(node) {
          const from = order.indexOf(node);
          if (from >= 0) order.splice(from, 1);
          order.splice(order.indexOf(item), 0, node);
        },
        after(node) {
          const from = order.indexOf(node);
          if (from >= 0) order.splice(from, 1);
          order.splice(order.indexOf(item) + 1, 0, node);
        },
        contains: (t) => t === item || t?._parent === item,
        closest: () => null,
      };
      return item;
    };
    const a = makeItem("a", 0);
    const b = makeItem("b", 1);
    order.push(a, b);
    const list = {
      scrollLeft: 0,
      addEventListener(type, fn) { (listHandlers[type] ||= []).push(fn); },
      removeEventListener(type, fn) { listHandlers[type] = (listHandlers[type] || []).filter((f) => f !== fn); },
      setPointerCapture() {},
      getBoundingClientRect: () => ({ left: 0, right: 300, top: 0, bottom: 100 }),
    };
    const fire = (type, ev) => (listHandlers[type] || []).forEach((fn) => fn(ev));
    const sorter = T.sortable(list, () => [...order], () => true, (ids) => movedCalls.push(ids));
    sorter.sync();

    // 1. Touch waits for PICK_UP_MS; moving >= 6px before it fires cancels drag.
    fire("pointerdown", { button: 0, pointerId: 1, pointerType: "touch", clientX: 20, clientY: 20, target: a });
    check(timers.size === 1 && [...timers.values()][0].ms === 250, "touch schedules 250 ms hold");
    check(sorter.isDragging() === false, "not dragging immediately on touch");
    fire("pointermove", { pointerId: 1, clientX: 40, clientY: 20 });
    check(timers.size === 0 && sorter.isDragging() === false, "swipe cancels hold timer");
    fire("pointerup", { pointerId: 1 });
    equal(movedCalls, [], "cancelled swipe does not fire moved");

    // 2. Touch held for PICK_UP_MS lifts, reorders across sibling, and fires moved on drop.
    fire("pointerdown", { button: 0, pointerId: 2, pointerType: "touch", clientX: 20, clientY: 20, target: a });
    const [pending] = [...timers.values()];
    pending.fn();
    check(sorter.isDragging() === true && a.classList.contains("dragging"), "hold timer picks up item");
    fire("pointermove", { pointerId: 2, clientX: 140, clientY: 20 });
    equal(order.map((el) => el.dataset.id), ["b", "a"], "dragging over sibling reorders DOM");
    fire("pointerup", { pointerId: 2 });
    check(sorter.isDragging() === false && !a.classList.contains("dragging"), "drop clears dragging");
    equal(movedCalls, [["b", "a"]], "drop fires moved when order changed");

    // 3. Lifting and dropping in the same position does NOT fire moved.
    fire("pointerdown", { button: 0, pointerId: 3, pointerType: "touch", clientX: 20, clientY: 20, target: b });
    [...timers.values()][0].fn();
    check(sorter.isDragging() === true, "picked up before no-op drop");
    fire("pointerup", { pointerId: 3 });
    equal(movedCalls, [["b", "a"]], "unchanged drop does not fire moved");

    // 4. Pressing a <button> inside a tile does NOT start drag.
    const btn = { _parent: b, closest: (sel) => (sel === "button" ? btn : null) };
    fire("pointerdown", { button: 0, pointerId: 4, pointerType: "touch", clientX: 20, clientY: 20, target: btn });
    check(timers.size === 0 && sorter.isDragging() === false, "button press does not schedule drag");
  } finally {
    globalThis.setTimeout = prevSetTimeout;
    globalThis.clearTimeout = prevClearTimeout;
    globalThis.requestAnimationFrame = prevRAF;
    globalThis.cancelAnimationFrame = prevCAF;
  }
});

// ---- Strategy dependencies & multi-scene adding -----------------------------------

test("dashboard strategy declares empty registryDependencies and no shouldRegenerate", () => {
  equal(T.ScenicZhaStrategy.registryDependencies, [], "ScenicZhaStrategy.registryDependencies");
  check(T.ScenicZhaStrategy.shouldRegenerate === undefined, "ScenicZhaStrategy must not define shouldRegenerate");
  const loader = read("custom_components/scenic_zha/frontend/scenic-zha-loader.js");
  check(/static\s+registryDependencies\s*=\s*\[\s*\]/.test(loader), "loader must declare static registryDependencies = []");
  check(!/shouldRegenerate/.test(loader), "loader must not declare shouldRegenerate");
});

// ---- Dynamic 12-step speed, library grouping & unified SceneEditor ----------------

test("effectStops keeps raw candle stops and gradients customized prism", () => {
  const { stops } = T.effectStops({ kind: "effect", key: "candle", rgb_colors: [[255, 120, 20]] });
  const look = T.sceneLook(stops, { raw: true });
  for (const stop of stops) check(look["--swatch"].includes(`rgb(${stop})`), `stop ${stop} changed`);

  const defaultRainbow = T.effectStops({
    kind: "effect", source: "builtin", base: "prism", preset: 1, key: "prism",
    rgb_colors: [[255, 0, 0]], xy_colors: [[0.2116, 0.0759]],
  });
  equal(defaultRainbow.stops, [[116, 86, 255], [255, 78, 176], [255, 192, 74], [52, 220, 214]], "default prism rainbow");

  const flagged = T.effectStops({
    kind: "effect", source: "builtin", base: "prism", preset: 1, key: "prism",
    customized: true, rgb_colors: [[255, 0, 0]], xy_colors: [[0.2116, 0.0759]],
  });
  check(flagged.stops.length === 3, "customized prism flag uses 3-stop gradient");
  check(JSON.stringify(flagged.stops) !== JSON.stringify(defaultRainbow.stops), "customized prism leaves rainbow");

  const shifted = T.effectStops({
    kind: "effect", source: "builtin", base: "prism", preset: 1, key: "prism",
    rgb_colors: [[255, 0, 0]], xy_colors: [[0.64, 0.33]],
  });
  check(shifted.stops.length === 3, "shifted prism xy uses 3-stop gradient");

  const white = T.effectStops({
    kind: "effect", source: "builtin", base: "prism", preset: 1, key: "prism",
    rgb_colors: [[255, 210, 160]], color_temperature: { kelvin: 3000, brightness: 100 },
  });
  check(white.stops.length === 3 && white.white === true, "kelvin prism uses 3-stop white gradient");
});

test("Hue 12-step dynamic speed helpers and off-step preservation in SceneEditor", () => {
  equal(T.DYNAMIC_SPEED_STEPS.length, 12, "12 steps");
  equal(T.DEFAULT_SPEED, 0.6269841, "default is step 8");
  equal(T.nearestDynamicSpeedStep(0.6269841), 8, "step 8 exact");
  equal(T.nearestDynamicSpeedStep(0.3730158), 1, "step 1 exact");
  equal(T.nearestDynamicSpeedStep(0.8809523), 12, "step 12 exact");
  equal(T.dynamicSpeedFromStep(0), 0.3730158, "clamps low");
  equal(T.dynamicSpeedFromStep(15), 0.8809523, "clamps high");
  equal(T.dynamicSpeedFromStep(4), 0.5, "step 4");

  for (const offStep of [0.0515873, 0.5833333, 0.6111111, 0.6904761]) {
    const scene = {
      key: "off", source: "builtin", kind: "palette", name: "Off-step",
      rgb_colors: [[255, 80, 40], [40, 120, 255]], brightness: [80, 80], speed: offStep,
    };
    const editor = new T.SceneEditor({}, { zone_id: "9" }, scene, null, null, { mode: "add" });
    let previewCalls = 0;
    editor.queuePreview = () => { previewCalls++; };
    Object.assign(editor, { body: fakeElement("div"), saveBtn: {}, buttons: [] });
    editor.render();
    let saved = null;
    editor.send = (msg) => (saved = msg);
    editor.save();
    equal(saved.type, "scenic_zha/save_zone_scene", "uses save_zone_scene");
    equal(saved.speed, offStep, `preserves untouched off-step speed ${offStep}`);

    const slider = findAll(editor.body, (n) => n.type === "range")[0];
    equal(slider.min, 1, "slider min");
    equal(slider.max, 12, "slider max");
    equal(slider.step, 1, "slider step");
    slider.oninput({ target: { value: "10" } });
    equal(previewCalls, 0, "dynamic speed slider does not trigger preview");
    editor.save();
    equal(saved.speed, T.DYNAMIC_SPEED_STEPS[9], "moving slider snaps to step 10");
  }
});

test("groupLibraryScenes, subCategoriesForSplit, matchesSubCategory, and multi-category search", () => {
  const paletteCats = ["Cozy", "Relax", "Unused"];
  const effectCats = [
    { key: "flames", name: "Flames", effects: ["candle", "fire"] },
    { key: "loops", name: "Loops", effects: ["prism", "opal"] },
  ];
  const scenes = [
    { key: "saved_1", kind: "saved", name: "Saved One" },
    { key: "p_multi", kind: "palette", source: "builtin", name: "Warm Glow", categories: ["Cozy", "Relax"], rgb_colors: [[255, 100, 50], [200, 80, 40]] },
    { key: "p_in_room", kind: "palette", source: "builtin", name: "Already Here", categories: ["Cozy"], rgb_colors: [[255, 100, 50], [200, 80, 40]] },
    { key: "p_custom", kind: "palette", source: "custom", name: "My Dyn", rgb_colors: [[10, 20, 30], [40, 50, 60]] },
    { key: "candle:2", kind: "effect", source: "builtin", base: "candle", preset: 2, chip_name: "Orange", name: "Candle · Orange" },
    { key: "candle", kind: "effect", source: "builtin", base: "candle", preset: 1, chip_name: "Default", name: "Candle" },
    { key: "fire", kind: "effect", source: "builtin", base: "fire", preset: 1, chip_name: "Default", name: "Fireplace" },
    { key: "effect:custom1", kind: "effect", source: "custom", base: "candle", name: "My Candle" },
  ];

  const grouped = T.groupLibraryScenes(scenes, new Set(["p_in_room", "fire"]));
  equal(grouped.map((s) => s.key), ["p_multi", "p_custom", "candle", "effect:custom1"], "filters saved/present and groups built-in effects");
  const candleRow = grouped.find((s) => s.key === "candle");
  equal(candleRow.presets.map((p) => p.preset), [1, 2], "attaches sorted presets to primary effect row");

  equal(T.subCategoriesForSplit("all", grouped, paletteCats, effectCats), [], "all has no sub-categories");
  equal(T.subCategoriesForSplit("static", grouped, paletteCats, effectCats), [], "static has no sub-categories");
  equal(T.subCategoriesForSplit("smart", grouped, paletteCats, effectCats), [], "smart has no sub-categories");
  equal(
    T.subCategoriesForSplit("dynamic", grouped, paletteCats, effectCats),
    [["all", "All"], ["Cozy", "Cozy"], ["Relax", "Relax"], ["__custom__", "Custom"]],
    "dynamic sub-categories match available scenes + Custom",
  );
  equal(
    T.subCategoriesForSplit("effect", grouped, paletteCats, effectCats),
    [["all", "All"], ["flames", "Flames"], ["__custom__", "Custom"]],
    "effect sub-categories match available built-in bases + Custom",
  );

  check(T.matchesSubCategory(grouped[0], "dynamic", "Cozy", effectCats) === true, "multi-category Cozy");
  check(T.matchesSubCategory(grouped[0], "dynamic", "Relax", effectCats) === true, "multi-category Relax");
  check(T.matchesSubCategory(grouped[1], "dynamic", "__custom__", effectCats) === true, "custom dynamic");
  check(T.matchesSubCategory(grouped[0], "dynamic", "__custom__", effectCats) === false, "builtin not custom");
  check(T.matchesSubCategory(candleRow, "effect", "flames", effectCats) === true, "builtin candle in flames");
  check(T.matchesSubCategory(grouped[3], "effect", "flames", effectCats) === false, "custom candle not in flames");
  check(T.matchesSubCategory(grouped[3], "effect", "__custom__", effectCats) === true, "custom effect in Custom");

  equal(T.librarySceneSubtitle(grouped[0], effectCats), "Cozy · Relax", "subtitle joins categories");
  equal(T.librarySceneSubtitle(candleRow, effectCats), "Flames", "effect subtitle uses category name");
  check(T.matchesLibrarySearch(grouped[0], "relax", effectCats) === true, "search matches second category");
  check(T.matchesLibrarySearch(candleRow, "flames", effectCats) === true, "search matches effect category name");
  check(T.matchesLibrarySearch(candleRow, "orange", effectCats) === true, "search matches preset chip name");
});

test("SceneEditor handles CT-only rooms, Nightlight dual-mode, built-in effect presets, and add/edit dispatch", async () => {
  const prevZones = T.shared.data;
  const prevCreate = document.createElement;
  document.createElement = (tag) => {
    const attrs = {};
    return {
      ...fakeElement(tag),
      attrs,
      setAttribute(k, v) { attrs[k] = v; },
      getAttribute(k) { return attrs[k]; },
    };
  };

  try {
    // 1. Nightlight dual-mode preserves xy when untouched or brightness changes, clears on White slider.
    const nightlight = {
      key: "nightlight", source: "builtin", kind: "standard", name: "Nightlight",
      rgb_colors: [[255, 161, 40]], xy_colors: [[0.561, 0.4042]], brightness: [10],
      color_temperature: { kelvin: 2000, mirek: 500, brightness: 10 },
    };
    const nlEdit = new T.SceneEditor({}, { zone_id: "nl" }, nightlight, null, null, { mode: "edit" });
    Object.assign(nlEdit, { hasColor: true, hasCt: true, ctMin: 1000, ctMax: 20000, body: fakeElement("div"), saveBtn: {}, buttons: [] });
    nlEdit.render();
    let saved = null;
    nlEdit.send = (msg) => (saved = msg);
    nlEdit.save();
    equal(saved.type, "scenic_zha/save_zone_scene", "nightlight uses save_zone_scene");
    equal(saved.colors[0].xy, [0.561, 0.4042], "untouched nightlight preserves xy");
    equal(saved.color_temperature, { kelvin: 2000, brightness: 10 }, "untouched nightlight preserves ct");

    const nlRanges = findAll(nlEdit.body, (n) => n.type === "range");
    nlRanges[0].oninput({ target: { value: "25" } });
    nlEdit.save();
    equal(saved.colors[0].xy, [0.561, 0.4042], "brightness keeps nightlight xy");
    equal(saved.color_temperature, { kelvin: 2000, brightness: 25 }, "brightness updates ct brightness");

    nlRanges[1].oninput({ target: { value: "1000" } });
    nlEdit.save();
    check(!("xy" in saved.colors[0]), "white slider clears xy");
    equal(saved.color_temperature, { kelvin: 1000, brightness: 25 }, "white slider supports wide kelvin 1000 K");

    // 2. CT-only room static editor never throws TypeError on White slider (no color input rendered).
    const ctEditor = new T.SceneEditor({}, { zone_id: "ct" }, nightlight, null, null, { mode: "add" });
    Object.assign(ctEditor, { hasColor: false, hasCt: true, ctMin: 2000, ctMax: 6500, body: fakeElement("div"), saveBtn: {}, buttons: [] });
    ctEditor.render();
    equal(findAll(ctEditor.body, (n) => n.type === "color").length, 0, "CT-only hides color picker");
    const ctRanges = findAll(ctEditor.body, (n) => n.type === "range");
    ctRanges[1].oninput({ target: { value: "4000" } });
    ctEditor.send = (msg) => (saved = msg);
    ctEditor.save();
    equal(saved.color_temperature, { kelvin: 4000, brightness: 10 }, "CT-only white slider works without throwing");
    equal(ctEditor.title, "Add Nightlight", "add mode title");
    equal(ctEditor.saveLabel, "Add", "add mode button");

    // 3. Built-in effect on CT-only room filters XY-only chips (keeps Candle preset 1 + CT), hides base <select>, defaults to 2000 K.
    const candlePresets = [
      { key: "candle", kind: "effect", source: "builtin", base: "candle", preset: 1, chip_name: "Default", name: "Candle", rgb_colors: [[255, 160, 40]], xy_colors: [[0.49, 0.41]], brightness: [26], speed: 0.5, min_speed: 0, max_speed: 1 },
      { key: "candle:2", kind: "effect", source: "builtin", base: "candle", preset: 2, chip_name: "Orange", name: "Candle · Orange", rgb_colors: [[255, 120, 20]], xy_colors: [[0.58, 0.39]], brightness: [26], speed: 0.5, min_speed: 0, max_speed: 1 },
      { key: "candle:3", kind: "effect", source: "builtin", base: "candle", preset: 3, chip_name: "Warm White", name: "Candle · Warm White", rgb_colors: [[255, 200, 120]], color_temperature: { kelvin: 2200, brightness: 26 }, brightness: [26], speed: 0.5, min_speed: 0, max_speed: 1 },
    ];
    const fxEditor = new T.SceneEditor({}, { zone_id: "ct" }, { ...candlePresets[0], presets: candlePresets }, null, null, { mode: "edit", library: candlePresets });
    Object.assign(fxEditor, { hasColor: false, hasCt: true, ctMin: 2000, ctMax: 6500, hasLights: true, body: fakeElement("div"), saveBtn: {}, buttons: [] });
    fxEditor._initEffect();
    fxEditor.render();
    equal(findAll(fxEditor.body, (n) => n.localName === "select").length, 0, "base select hidden on built-in effect");
    const chips = findAll(fxEditor.body, (n) => n.className === "chip");
    equal(chips.map((c) => c.textContent), ["Default", "Warm White"], "CT-only keeps Candle preset 1 + CT chip");
    equal([fxEditor.fx.white, fxEditor.fx.xy, fxEditor.fx.rgb], [false, [0.49, 0.41], null], "CT-only Candle Default keeps base xy without white override");
    equal(chips[0].getAttribute("aria-pressed"), "true", "Default chip active on Default");
    equal(chips[1].getAttribute("aria-pressed"), "false", "Warm White chip inactive on Default");
    fxEditor.send = (msg) => (saved = msg);
    fxEditor.save();
    equal(saved.type, "scenic_zha/save_zone_scene", "effect edit uses save_zone_scene");
    equal(saved.xy, [0.49, 0.41], "CT-only Candle Default sends base xy");
    equal("kelvin" in saved || "rgb" in saved, false, "CT-only Candle Default omits kelvin/rgb");
    equal(saved.apply, false, "not live so apply false");
    fxEditor.queuePreview = () => {};
    chips[1].onclick();
    equal([fxEditor.fx.white, fxEditor.fx.kelvin], [true, 2200], "Warm White chip switches to white 2200 K");
    fxEditor.save();
    equal(saved.kelvin, 2200, "Warm White effect save sends kelvin");

    // 4. Built-in 24hr scene in add mode dispatches save_zone_scene with slots & transition.
    const smart = {
      key: "natural_light", source: "builtin", kind: "smart", name: "Natural light", transition: 60,
      slots: [
        { kind: "time", scene_key: "energize", hour: 7, minute: 0 },
        { kind: "sunset", scene_key: "relax", offset_minutes: 0 },
      ],
    };
    const smartEditor = new T.SceneEditor({}, { zone_id: "9" }, smart, null, null, { mode: "add" });
    smartEditor.send = (msg, startScene) => (saved = { msg, startScene });
    smartEditor.save();
    equal(saved.msg.type, "scenic_zha/save_zone_scene", "smart add uses save_zone_scene");
    equal(saved.startScene, false, "smart does not call startScene");
    equal(saved.msg.slots.length, 2, "smart includes slots");

    // 5. Shared custom scene in add mode: unmodified -> set_zone_scenes, modified -> save_palette with add_to_zone.
    T.shared.data = { zone_scenes: { 9: [{ key: "relax", kind: "standard", name: "Relax" }] } };
    const customDyn = {
      key: "custom:abc", source: "custom", kind: "palette", name: "My Palette",
      rgb_colors: [[255, 0, 0], [0, 0, 255]], brightness: [80, 80], speed: 0.5,
    };
    const custEditor = new T.SceneEditor({}, { zone_id: "9" }, customDyn, null, null, { mode: "add" });
    custEditor.send = (msg, startScene, explicitKey) => (saved = { msg, startScene, explicitKey });
    custEditor.save();
    equal(saved.msg.type, "scenic_zha/set_zone_scenes", "unmodified custom links via set_zone_scenes");
    equal(saved.msg.scenes, ["relax", "custom:abc"], "appends key");
    equal(saved.explicitKey, "custom:abc", "passes explicit key");
    custEditor.f.name = "My Palette 2";
    custEditor.save();
    equal(saved.msg.type, "scenic_zha/save_palette", "modified custom saves via save_palette");
    equal(saved.msg.add_to_zone, true, "modified custom sends add_to_zone: true");

    // 6. Deterministic activation even when previewed === false (<300ms) + res.scene_key resolution.
    const started = [];
    const calls = [];
    const detEditor = new T.SceneEditor(
      { callWS: async (m) => { calls.push(m); return { scene_key: "nightlight" }; } },
      { zone_id: "9" }, nightlight, null, null, { mode: "add" },
    );
    detEditor.hasLights = true;
    detEditor.previewed = false;
    detEditor.sheet = { close() {} };
    detEditor.saveBtn = {};
    detEditor.buttons = [];
    detEditor.start = async (key, name) => { started.push([key, name]); };
    await detEditor.send({ type: "scenic_zha/save_zone_scene", zone_id: "9", scene_key: "nightlight", name: "Nightlight" }, true);
    equal(started, [["nightlight", "Nightlight"]], "activates deterministically using res.scene_key without prior preview");

    // 7. Live effect edit skips scene.turn_on when apply: true (built-in) or backend auto-refreshes (custom).
    T.shared.data = { zone_scenes: { fx: [{ key: "candle:2", kind: "effect", name: "Candle · Orange" }, { key: "effect:c1", kind: "effect", source: "custom", name: "My Glow" }] } };
    const liveHass = { states: { "select.fx_scene": { state: "Candle · Orange" } } };
    const liveFxCalls = [];
    const liveBuiltin = new T.SceneEditor(liveHass, { zone_id: "fx" }, { ...candlePresets[1], presets: candlePresets }, null, null, { mode: "edit", library: candlePresets });
    Object.assign(liveBuiltin, { hasColor: true, hasCt: true, hasLights: true, selectEntityId: "select.fx_scene", previewed: false, body: fakeElement("div"), saveBtn: {}, buttons: [] });
    liveBuiltin._initEffect();
    liveBuiltin.send = (msg, startScene) => liveFxCalls.push({ msg, startScene });
    liveBuiltin.save();
    equal(liveFxCalls[0].msg.apply, true, "live unpreviewed built-in effect edit sends apply: true");
    equal(liveFxCalls[0].startScene, false, "live unpreviewed built-in effect edit skips scene.turn_on");

    liveBuiltin.previewed = true;
    liveBuiltin.save();
    equal(liveFxCalls[1].msg.apply, false, "previewed built-in effect edit sends apply: false");
    equal(liveFxCalls[1].startScene, true, "previewed built-in effect edit calls scene.turn_on");

    const addBuiltin = new T.SceneEditor(liveHass, { zone_id: "fx" }, { ...candlePresets[1], presets: candlePresets }, null, null, { mode: "add", library: candlePresets });
    Object.assign(addBuiltin, { hasColor: true, hasCt: true, hasLights: true, selectEntityId: "select.fx_scene", previewed: false, body: fakeElement("div"), saveBtn: {}, buttons: [] });
    addBuiltin._initEffect();
    addBuiltin.send = (msg, startScene) => liveFxCalls.push({ msg, startScene });
    addBuiltin.save();
    equal("apply" in liveFxCalls[2].msg, false, "built-in effect add omits apply");
    equal(liveFxCalls[2].startScene, true, "built-in effect add calls scene.turn_on");

    const customLiveHass = { states: { "select.fx_scene": { state: "My Glow" } } };
    const customFx = { key: "effect:c1", kind: "effect", source: "custom", base: "candle", name: "My Glow", rgb_colors: [[255, 100, 50]], brightness: [80], speed: 0.5 };
    const liveCustom = new T.SceneEditor(customLiveHass, { zone_id: "fx" }, customFx, null, null, { mode: "edit", library: candlePresets });
    Object.assign(liveCustom, { hasColor: true, hasCt: true, hasLights: true, selectEntityId: "select.fx_scene", previewed: false, body: fakeElement("div"), saveBtn: {}, buttons: [] });
    liveCustom._initEffect();
    liveCustom.send = (msg, startScene) => liveFxCalls.push({ msg, startScene });
    liveCustom.save();
    equal(liveFxCalls[3].msg.type, "scenic_zha/save_custom_effect", "custom effect edit uses save_custom_effect");
    equal(liveFxCalls[3].startScene, false, "live unpreviewed custom effect edit skips scene.turn_on");

    liveCustom.previewed = true;
    liveCustom.save();
    equal(liveFxCalls[4].startScene, true, "previewed custom effect edit calls scene.turn_on");

    // 8. New Effect changing base <select> updates fx colour/CT to the new base's default preset.
    const multiLib = [
      candlePresets[0],
      { key: "underwater", kind: "effect", source: "builtin", base: "underwater", preset: 1, chip_name: "Default", name: "Underwater", rgb_colors: [[0, 120, 255]], xy_colors: [[0.15, 0.12]], brightness: [70], speed: 0.4, min_speed: 0, max_speed: 1 },
      { key: "sparkle", kind: "effect", source: "builtin", base: "sparkle", preset: 1, chip_name: "Default", name: "Sparkle", rgb_colors: [[255, 255, 255]], color_temperature: { kelvin: 4000, brightness: 60 }, brightness: [60], speed: 0.3, min_speed: 0, max_speed: 1 },
    ];
    const newColorFx = new T.SceneEditor({}, { zone_id: "fx" }, null, "effect", null, { mode: "new", library: multiLib });
    Object.assign(newColorFx, { hasColor: true, hasCt: true, ctMin: 2000, ctMax: 6500, hasLights: false, body: fakeElement("div"), saveBtn: {}, buttons: [] });
    newColorFx.render();
    const colorBaseSelect = findAll(newColorFx.body, (n) => n.localName === "select")[0];
    colorBaseSelect.onchange({ target: { value: "underwater" } });
    equal(newColorFx.fx.white, false, "underwater on colour room uses colour mode");
    equal(newColorFx.fx.xy, [0.15, 0.12], "underwater updates xy to default preset");
    equal(newColorFx.fx.rgb, [0, 120, 255], "underwater updates rgb to default preset");
    equal(newColorFx.f.bri, 70, "underwater updates brightness to default preset");

    const newCtFx = new T.SceneEditor({}, { zone_id: "ct" }, null, "effect", null, { mode: "new", library: multiLib });
    Object.assign(newCtFx, { hasColor: false, hasCt: true, ctMin: 2000, ctMax: 6500, hasLights: false, body: fakeElement("div"), saveBtn: {}, buttons: [] });
    newCtFx.render();
    equal(newCtFx.fx.kelvin, 2000, "CT-only New Effect starts on Candle 2000 K");
    const ctBaseSelect = findAll(newCtFx.body, (n) => n.localName === "select")[0];
    ctBaseSelect.onchange({ target: { value: "sparkle" } });
    equal(newCtFx.fx.white, true, "sparkle on CT-only room stays white mode");
    equal(newCtFx.fx.kelvin, 4000, "sparkle updates kelvin to default preset");
    equal(newCtFx.f.bri, 60, "sparkle updates brightness to default preset");
  } finally {
    T.shared.data = prevZones;
    document.createElement = prevCreate;
  }
});

// ---- Scene images & strip layout ---------------------------------------------

test("sceneImageUrl accepts local root-relative paths and rejects unsafe or missing values", () => {
  equal(T.sceneImageUrl({ image: "/local/scenic_zha/scenes/relax.webp?v=1a" }), "/local/scenic_zha/scenes/relax.webp?v=1a", "valid URL");
  for (const bad of ["", null, "https://evil.example/a.webp", "//evil.example/a.webp", "javascript:alert(1)", "relative/a.webp"]) {
    equal(T.sceneImageUrl({ image: bad }), null, `rejects ${JSON.stringify(bad)}`);
  }
  equal(T.sceneImageUrl({}), null, "missing key");
  equal(T.sceneImageUrl(null), null, "null scene");
});

test("sceneLook picks --ink from lower-half stops so bottom labels stay legible", () => {
  const darkBottom = T.sceneLook([[240, 240, 255], [240, 240, 255], [30, 20, 120], [20, 15, 90]], { raw: true });
  equal(darkBottom["--ink"], "#fff", "bright top / dark bottom uses white ink");
  const brightBottom = T.sceneLook([[40, 10, 60], [50, 15, 75], [240, 190, 90], [250, 210, 120]], { raw: true });
  equal(brightBottom["--ink"], "rgba(0, 0, 0, 0.87)", "dark top / bright bottom uses dark ink");
});

test("stripSizes caps rows at 2 and returns unified portrait card dimensions", () => {
  for (const n of [0, 1, 2, 3]) equal(T.stripRows(n), 1, `${n} tiles use 1 row`);
  for (const n of [4, 6, 7, 12, 30]) equal(T.stripRows(n), 2, `${n} tiles cap at 2 rows`);
  for (const width of [358, 600]) {
    const s = T.stripSizes(width);
    for (const k of ["cw", "rh"]) {
      check(typeof s[k] === "number" && Number.isFinite(s[k]) && s[k] > 0, `${width}px ${k} positive`);
    }
    check(!("lightRh" in s), `${width}px omits lightRh`);
    check(!("compactRh" in s), `${width}px omits compactRh`);
    check(s.rh > s.cw, `${width}px card is portrait (rh=${s.rh} > cw=${s.cw})`);
  }
});

test("gallerySectionRows, buildGallerySections, and buildEffectSections organize Hue picker views", () => {
  for (const n of [1, 2, 3, 4]) equal(T.gallerySectionRows(n), 1, `${n} cards use 1 row`);
  for (const n of [5, 6, 10, 20]) equal(T.gallerySectionRows(n), 2, `${n} cards use 2 rows`);

  const paletteCats = ["All-Day Scenes", "Pure", "Lush", "Unused"];
  const effectCats = [
    { key: "flames", name: "Flames", effects: ["candle", "fire"] },
    { key: "loops", name: "Loops", effects: ["prism"] },
  ];
  const scenes = [
    { key: "saved_1", kind: "saved", name: "Saved" },
    { key: "natural_light", kind: "smart", source: "builtin", name: "Natural light" },
    { key: "my_24h", kind: "smart", source: "custom", name: "My 24hr" },
    { key: "dimmed", kind: "standard", name: "Dimmed" },
    { key: "energize", kind: "standard", name: "Energize" },
    { key: "custom_stat", kind: "palette", source: "custom", name: "Warm White", rgb_colors: [[255, 200, 140]] },
    { key: "custom_dyn", kind: "palette", source: "custom", name: "My Dyn", rgb_colors: [[255, 0, 0], [0, 0, 255]] },
    { key: "hazy_days", kind: "palette", source: "builtin", name: "Hazy days", categories: ["All-Day Scenes", "Pure"], rgb_colors: [[200, 200, 200], [180, 180, 190]] },
    { key: "lily", kind: "palette", source: "builtin", name: "Lily", categories: ["Lush"], rgb_colors: [[220, 120, 160], [140, 200, 120]] },
    { key: "candle", kind: "effect", source: "builtin", base: "candle", name: "Candle" },
    { key: "effect:c1", kind: "effect", source: "custom", base: "candle", name: "My Flame" },
  ];

  const all = T.buildGallerySections(scenes, paletteCats, { chip: "all" });
  equal(all.map((s) => s.key), ["all_day", "defaults", "Pure", "Lush", "custom"], "all tab order skips duplicate All-Day dynamic section and excludes effects");
  equal(all[0].scenes.map((s) => s.key), ["natural_light", "my_24h"], "All-Day Scenes holds 24hr only");
  equal(all[1].scenes.map((s) => s.key), ["energize", "dimmed"], "Defaults ordered Hue-style");
  equal(all[4].scenes.map((s) => s.key), ["custom_stat", "custom_dyn"], "Custom holds custom palettes");
  check(all.every((s) => s.carousel === true), "all tab sections are carousels");

  const smart = T.buildGallerySections(scenes, paletteCats, { chip: "smart" });
  equal(smart.map((s) => [s.key, s.carousel]), [["smart", false], ["custom_smart", false]], "smart tab uses grids");

  const stat = T.buildGallerySections(scenes, paletteCats, { chip: "static" });
  equal(stat.map((s) => [s.key, s.carousel]), [["defaults", false], ["custom_static", false]], "static tab uses grids");

  const dyn = T.buildGallerySections(scenes, paletteCats, { chip: "dynamic" });
  equal(dyn.map((s) => s.key), ["All-Day Scenes", "Pure", "Lush", "custom_dynamic"], "dynamic tab includes All-Day dynamic category");
  check(dyn.every((s) => s.carousel === true), "dynamic tab sections are carousels");

  const eff = T.buildEffectSections(scenes, effectCats);
  equal(eff.map((s) => [s.key, s.scenes.map((x) => x.key)]), [["flames", ["candle"]], ["__custom__", ["effect:c1"]]], "effects grouped by category + Custom, omitting empty categories");
});

// ---- Brightness scaling, optimistic WS sync & smart slot helpers -------------

test("pctToBri and scaleBrightnessProportional handle floors, 255 pinning, and single-groupcast", () => {
  equal(T.pctToBri(0, true), 2, "Signify 0% clamps to floor 2");
  equal(T.pctToBri(1, true), 2, "Signify 1% uses floor 2");
  equal(T.pctToBri(1, false), 3, "non-Signify 1% uses floor 3");
  equal(T.pctToBri(100, true), 255, "100% caps at 255");
  equal(T.pctToBri(120, false), 255, "above 100% caps at 255");
  equal(T.pctToBri(50, true), 128, "50% rounds to 128");

  equal(T.scaleBrightnessProportional([], 50).size, 0, "empty returns empty map");
  const atMin = T.scaleBrightnessProportional(
    [{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 100, minBri: 3 }],
    1,
  );
  equal([atMin.get("a"), atMin.get("b")], [2, 3], "1% hits per-lamp floors");
  const atMax = T.scaleBrightnessProportional(
    [{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 100, minBri: 3 }],
    100,
  );
  equal([atMax.get("a"), atMax.get("b")], [255, 255], "100% hits 255");

  // Water-filling pins lamp `a` at 255 and allocates remaining budget to `b`.
  const up = T.scaleBrightnessProportional(
    [{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 40, minBri: 3 }],
    70,
  );
  equal(up.get("a"), 255, "high lamp pins at 255");
  equal(up.get("b"), 102, "free lamp gets remaining water-filled target (2*178.5 - 255 = 102)");

  // Scaling down pins low lamp at its floor (2 vs 3) and adjusts the free lamp.
  const downSignify = T.scaleBrightnessProportional(
    [{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 10, minBri: 2 }],
    10,
  );
  equal(downSignify.get("b"), 2, "low Signify lamp pins at floor 2");
  equal(downSignify.get("a"), 49, "free lamp gets remaining target (51 - 2 = 49)");

  const downGeneric = T.scaleBrightnessProportional(
    [{ id: "a", baseBri: 200, minBri: 3 }, { id: "b", baseBri: 10, minBri: 3 }],
    10,
  );
  equal(downGeneric.get("b"), 3, "low non-Signify lamp pins at floor 3");
  equal(downGeneric.get("a"), 48, "free lamp gets remaining target (51 - 3 = 48)");

  // Single-groupcast fast path sends one turn_on to the group entity when all lamps share target.
  const calls = [];
  const bar = Object.create(T.ScenicZhaLightBar.prototype);
  bar._config = { entity: "light.group", member_entities: ["light.a", "light.b"], has_signify: true };
  bar._hass = {
    states: {
      "light.a": { state: "on", attributes: { brightness: 120 } },
      "light.b": { state: "on", attributes: { brightness: 120 } },
    },
  };
  bar._pending = false;
  bar._propBase = null;
  bar._selectState = () => "Relax";
  bar._startDragHold = () => {};
  bar._clearDragged = () => {};
  bar._callLight = (svc, data, target) => calls.push({ svc, data, target });
  bar._applyBrightness(80);
  equal(calls, [{ svc: "turn_on", data: { brightness: 204 }, target: { entity_id: "light.group" } }], "uniform targets use single groupcast");
});

test("changeShared rolls back via structuredClone on WS rejection and waitForZoneScene resolves live push", async () => {
  const prevData = T.shared.data;
  const prevConn = T.shared.connection;
  const prevListeners = new Set(T.shared.listeners);
  const prevCards = new Set(T.shared.cards);
  try {
    let notified = 0;
    const card = { _sharedChanged() { notified++; } };
    T.shared.cards.clear();
    T.shared.cards.add(card);
    T.shared.listeners.clear();
    T.shared.data = { room_order: ["a", "b"], zone_scenes: { 1: [] } };
    T.shared.connection = {};

    let rejectWs;
    const wsHass = { callWS: () => new Promise((_res, rej) => { rejectWs = rej; }) };
    T.changeShared(wsHass, { type: "set_room_order", order: ["b", "a"] }, (d) => {
      d.room_order = ["b", "a"];
    });
    equal(T.shared.data.room_order, ["b", "a"], "optimistic update applied immediately");
    equal(notified, 1, "card notified on optimistic update");
    rejectWs(new Error("boom"));
    await flush();
    equal(T.shared.data.room_order, ["a", "b"], "rolled back on rejection");
    equal(notified, 2, "card notified on rollback");

    // waitForZoneScene resolves when a live push supplies the scene with scene_entity_id.
    let resolved = null;
    const pending = T.waitForZoneScene("1", "custom:new", 500).then((v) => { resolved = v; });
    for (const fn of T.shared.listeners) fn({ zone_scenes: { 1: [{ key: "custom:new" }] } });
    await flush();
    equal(resolved, null, "ignores entry without scene_entity_id");
    const target = { key: "custom:new", scene_entity_id: "scene.room_new" };
    for (const fn of T.shared.listeners) fn({ zone_scenes: { 1: [target] } });
    await pending;
    equal(resolved, target, "resolves once scene_entity_id arrives");
    equal(T.shared.listeners.size, 0, "listener cleaned up after resolve");

    // Already-present scene resolves immediately; missing connection returns null.
    T.shared.data = { zone_scenes: { 1: [target] } };
    equal(await T.waitForZoneScene("1", "custom:new"), target, "immediate match");
    T.shared.connection = null;
    equal(await T.waitForZoneScene("1", "custom:missing"), null, "no connection returns null");
  } finally {
    T.shared.data = prevData;
    T.shared.connection = prevConn;
    T.shared.listeners.clear();
    for (const fn of prevListeners) T.shared.listeners.add(fn);
    T.shared.cards.clear();
    for (const c of prevCards) T.shared.cards.add(c);
  }
});

test("smartFixedMinGapSeconds, parseSlotTime, and normalizeSmartSlot handle wraparound and bounds", () => {
  equal(T.parseSlotTime("7:05"), { hour: 7, minute: 5 }, "single-digit hour");
  equal(T.parseSlotTime("23:59"), { hour: 23, minute: 59 }, "latest time");
  equal(T.parseSlotTime("24:00"), null, "invalid hour 24");
  equal(T.parseSlotTime("12:60"), null, "invalid minute 60");
  equal(T.parseSlotTime("bad"), null, "malformed string");

  equal(
    T.normalizeSmartSlot({ kind: "time", scene_key: " energize ", hour: 29, minute: -4 }),
    { kind: "time", scene_key: "energize", hour: 23, minute: 0 },
    "clamps time bounds and trims scene_key",
  );
  equal(
    T.normalizeSmartSlot({ kind: "sunrise", scene_key: "", offset_minutes: -900 }),
    { kind: "sunrise", scene_key: "relax", offset_minutes: -720 },
    "defaults blank scene_key and clamps solar offset low",
  );
  equal(
    T.normalizeSmartSlot({ kind: "weird", scene_key: "dimmed", hour: 6, minute: 30 }),
    { kind: "time", scene_key: "dimmed", hour: 6, minute: 30 },
    "unknown kind falls back to time",
  );

  equal(
    T.smartFixedMinGapSeconds([{ kind: "time", hour: 8, minute: 0 }, { kind: "sunrise", offset_minutes: 0 }]),
    null,
    "fewer than two fixed slots returns null",
  );
  equal(
    T.smartFixedMinGapSeconds([
      { kind: "time", hour: 8, minute: 0 },
      { kind: "time", hour: 8, minute: 45 },
      { kind: "time", hour: 20, minute: 0 },
    ]),
    45 * 60,
    "daytime minimum gap",
  );
  equal(
    T.smartFixedMinGapSeconds([
      { kind: "time", hour: 0, minute: 5 },
      { kind: "time", hour: 23, minute: 50 },
    ]),
    15 * 60,
    "midnight wraparound gap (1440 - 1430 + 5 = 15 min)",
  );
});

// ---- Overview subtitle, 24hr 4-strip cards & gallery custom delete ------------

test("roomTileSubtitle formats room and Whole House umbrella states", () => {
  equal(T.roomTileSubtitle({ unavailable: true, shownOn: true, pct: 80 }), "Unavailable", "unavailable");
  equal(T.roomTileSubtitle({ unavailable: false, shownOn: false, useGroupCounts: true }), "Off", "room off");
  equal(
    T.roomTileSubtitle({ unavailable: false, shownOn: false, useGroupCounts: true }, { house: true }),
    "All lights off",
    "umbrella all lights off",
  );
  equal(
    T.roomTileSubtitle({ shownOn: true, scene: { name: "Savanna sunset" }, pct: 58 }),
    "Savanna sunset · 58%",
    "active scene and brightness",
  );
  equal(
    T.roomTileSubtitle({ shownOn: true, scene: null, pct: 0 }, { dimmable: false }),
    "On",
    "non-dimmable relay on",
  );
  equal(T.roomTileSubtitle({ shownOn: true, scene: null, pct: 72 }), "72%", "on without active scene");
  equal(
    T.roomTileSubtitle({ shownOn: true, scene: { name: "Relax" }, pct: 72, dragged: 35 }),
    "Relax · 35%",
    "live drag percentage overrides settled pct",
  );
  equal(
    T.roomTileSubtitle(
      { shownOn: true, useGroupCounts: true, scene: null, onCount: 2, availCount: 4, pct: 65 },
      { house: true },
    ),
    "2 of 4 on · 65%",
    "umbrella count and brightness",
  );
  equal(
    T.roomTileSubtitle(
      { shownOn: true, useGroupCounts: true, scene: { name: "Natural light" }, onCount: 4, availCount: 4, pct: 71 },
      { house: true },
    ),
    "Natural light · 71%",
    "umbrella prefers active scene name over counts",
  );
});

test("smartCardSlotStops rotates late-night slots, samples 4 stops, and requires >= 2 valid stops", () => {
  const catalog = new Map([
    ["nightlight", { key: "nightlight", kind: "standard", rgb_colors: [[255, 161, 40]], brightness: [10] }],
    ["energize", { key: "energize", kind: "standard", rgb_colors: [[255, 253, 248]], brightness: [100] }],
    ["concentrate", { key: "concentrate", kind: "standard", rgb_colors: [[255, 213, 179]], brightness: [95] }],
    ["read", { key: "read", kind: "standard", rgb_colors: [[255, 173, 102]], brightness: [85] }],
    ["relax", { key: "relax", kind: "standard", rgb_colors: [[255, 148, 43]], brightness: [56] }],
    ["rest", { key: "rest", kind: "standard", rgb_colors: [[255, 155, 50]], brightness: [35] }],
  ]);
  const naturalLight = {
    key: "natural_light",
    kind: "smart",
    slots: [
      { kind: "time", scene_key: "nightlight", hour: 0, minute: 0 },
      { kind: "time", scene_key: "energize", hour: 7, minute: 0 },
      { kind: "time", scene_key: "concentrate", hour: 10, minute: 0 },
      { kind: "sunset", scene_key: "read", offset_minutes: 0 },
      { kind: "time", scene_key: "relax", hour: 20, minute: 0 },
      { kind: "time", scene_key: "rest", hour: 22, minute: 0 },
    ],
  };
  const stops = T.smartCardSlotStops(naturalLight, catalog);
  equal(stops.length, 4, "samples 4 stops from 6-slot natural_light");
  equal(stops.map((s) => s.bri), [100, 85, 56, 10], "morning first, sunset/evening middle, 00:00 rotated last");
  equal(stops[0].colours, [[255, 253, 248]], "first stop is energize");
  equal(stops[3].colours, [[255, 161, 40]], "fourth stop is midnight nightlight");

  const plainLookup = Object.fromEntries(catalog);
  const threeSlot = T.smartCardSlotStops({
    key: "custom_24",
    kind: "smart",
    slots: [
      { kind: "time", scene_key: "nightlight", hour: 1, minute: 30 },
      { kind: "sunset", scene_key: "relax", offset_minutes: 0 },
      { kind: "sunrise", scene_key: "energize", offset_minutes: 0 },
    ],
  }, plainLookup);
  equal(threeSlot.map((s) => s.bri), [100, 56, 10], "orders sunrise -> sunset -> 01:30 with plain object map");

  equal(T.smartCardSlotStops({ kind: "palette", slots: naturalLight.slots }, catalog), [], "non-smart scene returns []");
  equal(
    T.smartCardSlotStops(
      {
        kind: "smart",
        slots: [
          { kind: "time", scene_key: "energize", hour: 8, minute: 0 },
          { kind: "time", scene_key: "missing_scene", hour: 20, minute: 0 },
        ],
      },
      new Map([
        ["energize", catalog.get("energize")],
        ["empty", { key: "empty", kind: "palette", rgb_colors: [] }],
      ]),
    ),
    [],
    "returns [] when fewer than 2 valid stops remain",
  );
});

test("SceneEditor shows Delete in add mode for custom scenes but not built-in or new scenes", async () => {
  const prevCreate = document.createElement;
  const prevFrag = document.createDocumentFragment;
  const prevBody = document.body;
  document.createDocumentFragment = () => fakeElement("#fragment");
  document.body = { appendChild() {} };
  document.createElement = (tag) => {
    const el = fakeElement(tag);
    const styleObj = {};
    Object.defineProperty(el, "style", {
      get: () => styleObj,
      set: (css) => { styleObj.cssText = css; },
    });
    return tag === "scenic-zha-sheet" ? Object.assign(el, { open() {}, close() {} }) : el;
  };
  try {
    const customPalette = {
      key: "custom:1", source: "custom", kind: "palette", name: "My Palette",
      rgb_colors: [[255, 80, 40], [40, 120, 255]], brightness: [80, 70], speed: 0.5,
    };
    const addCustom = new T.SceneEditor({}, { zone_id: "9" }, customPalette, null, null, { mode: "add" });
    await addCustom.open();
    equal(addCustom.buttons.map((b) => b.textContent), ["Delete", "Cancel", "Add"], "custom scene in add mode has Delete");

    const candleBase = {
      key: "candle", source: "builtin", kind: "effect", base: "candle", preset: 1,
      name: "Candle", rgb_colors: [[255, 160, 40]], brightness: [26], speed: 0.5,
    };
    const customFx = {
      key: "effect:c1", source: "custom", kind: "effect", base: "candle",
      name: "My Candle", rgb_colors: [[255, 100, 30]], brightness: [60], speed: 0.5,
    };
    const addCustomFx = new T.SceneEditor({}, { zone_id: "9" }, customFx, null, null, { mode: "add", library: [candleBase] });
    await addCustomFx.open();
    equal(addCustomFx.buttons.map((b) => b.textContent), ["Delete", "Cancel", "Add"], "custom effect in add mode has Delete");

    const builtinPalette = {
      key: "savanna_sunset", source: "builtin", kind: "palette", name: "Savanna sunset",
      rgb_colors: [[255, 94, 36], [255, 205, 90]], brightness: [58, 58], speed: 0.6,
    };
    const addBuiltin = new T.SceneEditor({}, { zone_id: "9" }, builtinPalette, null, null, { mode: "add" });
    await addBuiltin.open();
    equal(addBuiltin.buttons.map((b) => b.textContent), ["Cancel", "Add"], "built-in scene in add mode omits Delete");

    const newDyn = new T.SceneEditor({}, { zone_id: "9" }, null, "dynamic", null, { mode: "new" });
    await newDyn.open();
    equal(newDyn.buttons.map((b) => b.textContent), ["Cancel", "Save"], "new mode omits Delete");
  } finally {
    document.createElement = prevCreate;
    document.createDocumentFragment = prevFrag;
    document.body = prevBody;
  }
});

// ---- Light picker helpers ----------------------------------------------------

test("wheelPointToHs and hsToWheelPct round-trip cardinal angles, center, and clamp beyond radius", () => {
  for (const [h, s] of [[0, 100], [90, 100], [180, 100], [270, 100], [45, 50], [215, 75]]) {
    const { xPct, yPct } = T.hsToWheelPct(h, s);
    const back = T.wheelPointToHs(xPct - 50, yPct - 50, 50);
    const dh = Math.min(Math.abs(back.h - h), 360 - Math.abs(back.h - h));
    check(dh < 0.01, `hue ${h} round-tripped to ${back.h}`);
    check(Math.abs(back.s - s) < 0.01, `sat ${s} round-tripped to ${back.s}`);
  }
  const centerPct = T.hsToWheelPct(123, 0);
  equal(centerPct, { xPct: 50, yPct: 50 }, "s=0 sits at wheel center");
  const centerHs = T.wheelPointToHs(0, 0, 100);
  equal(centerHs.s, 0, "center point has saturation 0");

  const clamped = T.wheelPointToHs(240, 0, 100);
  equal(clamped, { h: 0, s: 100 }, "points beyond radius clamp saturation to 100");
  const clampedDiag = T.wheelPointToHs(-150, -150, 100);
  check(clampedDiag.s <= 100 && Math.abs(clampedDiag.s - 100) < 0.01, "diagonal outside radius clamps to 100");
  check(Math.abs(clampedDiag.h - 225) < 0.01, "diagonal angle preserved");
});

test("ctSliderFractionToKelvin and kelvinToCtSliderFraction round-trip in mired space", () => {
  for (const [ctMin, ctMax, samples] of [
    [2000, 6500, [2000, 2700, 3500, 4500, 6500]],
    [1000, 20000, [1000, 1500, 2000, 2700, 6500, 12000, 20000]],
  ]) {
    equal(T.ctSliderFractionToKelvin(0, ctMin, ctMax), ctMin, `${ctMin}-${ctMax} t=0 -> min`);
    equal(T.ctSliderFractionToKelvin(1, ctMin, ctMax), ctMax, `${ctMin}-${ctMax} t=1 -> max`);
    for (const k of samples) {
      const f = T.kelvinToCtSliderFraction(k, ctMin, ctMax);
      check(f >= 0 && f <= 1, `${k}K fraction in [0, 1]`);
      const back = T.ctSliderFractionToKelvin(f, ctMin, ctMax);
      check(Math.abs(back - k) <= 1, `${ctMin}-${ctMax} ${k}K round-tripped to ${back}K`);
    }
  }
  const midWide = T.ctSliderFractionToKelvin(0.5, 1000, 20000);
  check(midWide >= 1800 && midWide <= 2100, `wide midpoint sits near 2000 K in mired space (got ${midWide} K)`);
  equal(T.ctSliderFractionToKelvin(0.5, 3000, 3000), 3000, "degenerate range returns ctMin");
  equal(T.kelvinToCtSliderFraction(3000, 3000, 3000), 0, "degenerate range inverse returns 0");
});

test("lampCapabilities resolves RGB+Hue effects, CT-only wide Kelvin, plain dimmable, and on/off", () => {
  const rgbHue = T.lampCapabilities(
    { entity_id: "light.a", kind: "dynamic", hue_effects: true },
    { attributes: { supported_color_modes: ["color_temp", "xy"], min_color_temp_kelvin: 2000, max_color_temp_kelvin: 6500 } },
    { ct_min_kelvin: 2200, ct_max_kelvin: 6000 },
  );
  equal(rgbHue, {
    dimmable: true,
    hasColor: true,
    hasCt: true,
    ctMin: 2000,
    ctMax: 6500,
    hasEffects: true,
    effectKeys: T.ALL_EFFECT_KEYS,
  }, "RGB + Hue effects has all 10 effects");
  equal(rgbHue.effectKeys.length, 10, "10 Hue effects");

  const ctHue = T.lampCapabilities(
    { entity_id: "light.b", kind: "color_temp", hue_effects: true },
    { attributes: { supported_color_modes: ["color_temp"], min_color_temp_kelvin: 1000, max_color_temp_kelvin: 20000 } },
    { ct_min_kelvin: 2000, ct_max_kelvin: 6500 },
  );
  equal(ctHue, {
    dimmable: true,
    hasColor: false,
    hasCt: true,
    ctMin: 1000,
    ctMax: 20000,
    hasEffects: true,
    effectKeys: T.CT_ONLY_EFFECTS,
  }, "CT-only + Hue effects has 3 effects and wide Kelvin from entity attributes");
  equal(ctHue.effectKeys.length, 3, "3 CT-only Hue effects");

  const plainDim = T.lampCapabilities(
    { entity_id: "light.c", kind: "plain", hue_effects: false },
    { attributes: { supported_color_modes: ["brightness"] } },
    {},
  );
  equal(plainDim.dimmable, true, "plain dimmable is dimmable");
  equal([plainDim.hasColor, plainDim.hasCt, plainDim.hasEffects, plainDim.effectKeys], [false, false, false, []], "plain dimmable has no colour/ct/effects");

  const onOff = T.lampCapabilities(
    { entity_id: "light.d", kind: "on_off", hue_effects: false },
    { attributes: { supported_color_modes: ["onoff"] } },
    {},
  );
  equal([onOff.dimmable, onOff.hasColor, onOff.hasCt, onOff.hasEffects], [false, false, false, false], "on/off relay has no dim/colour/ct/effects");
});

test("initialPickerTab prioritizes active effect, color_temp mode, colour, then scenes", () => {
  const fullCaps = { dimmable: true, hasColor: true, hasCt: true, hasEffects: true };
  equal(
    T.initialPickerTab(fullCaps, { state: "on", attributes: { color_mode: "xy" } }, { activeEffect: "candle", hasScenes: true }),
    "effects",
    "active effect when on -> effects",
  );
  equal(
    T.initialPickerTab(fullCaps, { state: "off", attributes: { color_mode: "xy" } }, { activeEffect: "candle", hasScenes: true }),
    "color",
    "inactive/off lamp ignores active effect -> color",
  );
  equal(
    T.initialPickerTab(fullCaps, { state: "on", attributes: { color_mode: "color_temp" } }, { hasScenes: true }),
    "temp",
    "color_temp mode -> temp",
  );
  equal(
    T.initialPickerTab(fullCaps, { state: "on", attributes: { color_mode: "xy" } }, { hasScenes: true }),
    "color",
    "colour bulb -> color",
  );
  equal(
    T.initialPickerTab({ dimmable: true, hasColor: false, hasCt: false, hasEffects: false }, { state: "on", attributes: {} }, { hasScenes: true }),
    "scenes",
    "plain bulb -> scenes",
  );
  equal(
    T.initialPickerTab({ dimmable: false, hasColor: false, hasCt: false, hasEffects: false }, { state: "on", attributes: {} }, { hasScenes: false }),
    null,
    "no tabs available -> null",
  );
});

test("kelvinQuickChips filters presets to bulb Kelvin bounds", () => {
  const std = T.kelvinQuickChips(2000, 6500);
  equal(std.map((c) => c.kelvin), [2000, 2700, 3500, 4500, 6500], "2000-6500 K chips");
  equal(std.map((c) => c.label), ["Warm", "Soft", "Neutral", "Bright", "Daylight"], "2000-6500 K labels");

  const wide = T.kelvinQuickChips(1000, 20000);
  equal(wide.map((c) => c.kelvin), [1000, 1500, 2000, 2700, 3500, 4500, 6500, 12000, 20000], "1000-20000 K chips");
  equal(wide.map((c) => c.label), ["Ember", "Candle", "Warm", "Soft", "Neutral", "Bright", "Daylight", "Sky", "Ice"], "1000-20000 K labels");
});

test("LightPickerSheet CT-only candle presets keep Default distinct from Warm White and cancel stale _exitEffectIfActive commands", async () => {
  const prevEffects = T.shared.data?.lamp_effects;
  const calls = [];
  const mockHass = {
    states: { "light.ct": { state: "on", attributes: { supported_color_modes: ["color_temp"], min_color_temp_kelvin: 1000, max_color_temp_kelvin: 20000, color_temp_kelvin: 2700, brightness: 180 } } },
    callWS: async (msg) => { calls.push(["ws", msg]); },
    callService: async (domain, service, data, target) => { calls.push(["svc", domain, service, data, target]); },
  };
  T.shared.data = { ...(T.shared.data || {}), lamp_effects: { "light.ct": "candle" } };
  const picker = new T.LightPickerSheet(
    mockHass,
    { zone_id: "z1", lamps: [{ entity_id: "light.ct", kind: "color_temp", hue_effects: true }] },
    { entity_id: "light.ct", kind: "color_temp", hue_effects: true },
  );
  picker._caps = T.lampCapabilities(picker.lamp, mockHass.states["light.ct"], picker.zone);

  const presetDefault = { key: "candle", base: "candle", preset: 1, xy_colors: [[0.49, 0.41]] };
  const presetWarm = { key: "candle:3", base: "candle", preset: 3, color_temperature: { kelvin: 2000, mirek: 500, brightness: 26 } };
  const dDefault = picker._draftFromPreset("candle", presetDefault);
  const dWarm = picker._draftFromPreset("candle", presetWarm);
  equal([dDefault.white, dDefault.kelvin, dDefault.xy, dDefault.rgb], [false, null, null, null], "CT-only Default omits colour override");
  equal(picker._isPresetActive(presetDefault, dDefault), true, "Default matches Default");
  equal(picker._isPresetActive(presetWarm, dDefault), false, "Warm White does not match Default");
  equal([dWarm.white, dWarm.kelvin], [true, 2000], "Warm White uses 2000 K");
  equal(picker._isPresetActive(presetWarm, dWarm), true, "Warm White matches Warm White");
  equal(picker._isPresetActive(presetDefault, dWarm), false, "Default does not match Warm White");

  await picker._sendLightCommand({ color_temp_kelvin: 3000 });
  equal(calls.length, 2, "exits effect then sends turn_on");
  equal(calls[0], ["ws", { type: "scenic_zha/set_lamp_effect", zone_id: "z1", entity_id: "light.ct", base: null }], "stops effect first");
  equal(calls[1], ["svc", "light", "turn_on", { color_temp_kelvin: 3000 }, { entity_id: "light.ct" }], "sends color_temp_kelvin second");
  equal(T.shared.data.lamp_effects["light.ct"], undefined, "optimistically clears lamp_effects");

  calls.length = 0;
  T.shared.data.lamp_effects["light.ct"] = "candle";
  const stopPromise = picker._sendLightCommand({ color_temp_kelvin: 4000 });
  picker._stopEffect();
  await stopPromise;
  equal(calls.some((c) => c[0] === "svc"), false, "superseded _sendLightCommand skips stale turn_on");

  if (prevEffects === undefined) delete T.shared.data.lamp_effects;
  else T.shared.data.lamp_effects = prevEffects;
});

test("zoneHead populates plug_entities for 1-light rooms and umbrellas, omits on normal groups", () => {
  const bedroom = {
    zone_id: "1003", is_group: false, umbrella: false, light_entity_id: "light.bedroom",
    lamps: [{ entity_id: "light.bedroom" }],
    plugs: [{ entity_id: "switch.bedroom_plug" }],
  };
  const study = {
    zone_id: "1005", is_group: false, umbrella: false, light_entity_id: "light.study",
    lamps: [{ entity_id: "light.study" }],
    plugs: [{ entity_id: "switch.study_plug" }, { entity_id: "switch.bedroom_plug" }],
  };
  const livingGroup = {
    zone_id: "1001", is_group: true, umbrella: false, light_entity_id: "light.living_group",
    lamps: [{ entity_id: "light.lr_a" }, { entity_id: "light.lr_b" }],
    plugs: [{ entity_id: "switch.lr_plug" }],
  };
  const outsideRoom = {
    zone_id: "1006", is_group: false, umbrella: false, light_entity_id: "light.shed",
    lamps: [{ entity_id: "light.shed" }],
    plugs: [{ entity_id: "switch.shed_plug" }],
  };
  const house = {
    zone_id: "56722", is_group: true, umbrella: true, light_entity_id: "light.whole_house",
    lamps: [{ entity_id: "light.bedroom" }, { entity_id: "light.study" }, { entity_id: "light.lr_a" }, { entity_id: "light.lr_b" }],
  };
  const all = [house, livingGroup, bedroom, study, outsideRoom];
  const disp = { name: "Test", icon: "mdi:lightbulb" };

  equal(T.zoneHead(bedroom, disp, all).plug_entities, ["switch.bedroom_plug"], "1-light room gets plug_entities");
  equal("plug_entities" in T.zoneHead(livingGroup, disp, all), false, "normal 2+-light group omits plug_entities");
  equal(
    T.zoneHead(house, disp, all).plug_entities,
    ["switch.bedroom_plug", "switch.study_plug"],
    "umbrella collects deduplicated plugs from inner 1-light rooms only",
  );
});

test("effect catalog helpers and SceneEditor CT-only Candle Default vs Warm White", () => {
  const lib = [
    { key: "custom_fx", kind: "effect", source: "custom", base: "candle", preset: 1 },
    { key: "candle:3", kind: "effect", base: "candle", preset: 3, chip_name: "Warm White", color_temperature: { kelvin: 2000, mirek: 500 } },
    { key: "candle", kind: "effect", base: "candle", preset: 1, chip_name: "Default", xy_colors: [[0.49, 0.41]] },
    { key: "candle:1_dup", kind: "effect", base: "candle", preset: 1, chip_name: "Dup" },
    { key: "candle:2", kind: "effect", base: "candle", preset: 2, chip_name: "Orange", xy_colors: [[0.58, 0.39]] },
    { key: "sparkle", kind: "effect", base: "sparkle", preset: 1, chip_name: "Default", xy_colors: [[0.3, 0.3]] },
    { key: "bright", kind: "standard", name: "Bright" },
  ];
  const { basesByKey, presetsByBase } = T.indexLibraryEffects(lib);
  equal([...basesByKey.keys()], ["candle", "sparkle"], "skips custom and non-effects");
  equal(basesByKey.get("candle").key, "candle", "prefers preset 1 as base entry");
  equal(presetsByBase.get("candle").map((p) => p.key), ["candle", "candle:2", "candle:3"], "dedupes and sorts presets");

  equal(T.filterEffectPresets(presetsByBase.get("candle"), "candle", true).length, 3, "colour room keeps all presets");
  equal(
    T.filterEffectPresets(presetsByBase.get("candle"), "candle", false).map((p) => p.key),
    ["candle", "candle:3"],
    "CT-only candle keeps Default and Kelvin presets",
  );
  equal(T.filterEffectPresets(presetsByBase.get("sparkle"), "sparkle", false), [], "CT-only non-candle filters non-CT presets");

  const editor = Object.create(T.SceneEditor.prototype);
  Object.assign(editor, {
    hasColor: false,
    hasCt: true,
    ctMin: 1000,
    ctMax: 20000,
    f: { base: "candle", bri: 100 },
    bases: basesByKey,
    presetsByBase,
  });
  const presetDefault = presetsByBase.get("candle")[0];
  const presetWarm = presetsByBase.get("candle")[2];

  editor._applyEffectSource(presetDefault);
  equal(editor.fx.white, false, "CT-only Candle Default sets white=false");
  equal(editor.fx.xy, [0.49, 0.41], "CT-only Candle Default keeps preset xy");
  equal(editor.fx.rgb, null, "CT-only Candle Default sets rgb=null");
  equal(editor.colourPayload(), { xy: [0.49, 0.41] }, "CT-only Candle Default sends base xy");
  equal(editor._isPresetActive(presetDefault), true, "Default active on Default");
  equal(editor._isPresetActive(presetWarm), false, "Warm White inactive on Default");

  editor._applyEffectSource(presetWarm, editor.fx.rgb ?? undefined);
  equal(editor.fx.white, true, "Warm White switches white=true");
  equal(editor.colourPayload(), { kelvin: 2000 }, "Warm White sends kelvin=2000");
  equal(editor._isPresetActive(presetWarm), true, "Warm White active on Warm White");
  equal(editor._isPresetActive(presetDefault), false, "Default inactive on Warm White");
});

test("LightPickerSheet._sharedChanged closes sheet when lamp disappears from lastSetup", async () => {
  await T.loadSetup({
    callWS: async () => ({
      zones: [{
        zone_id: "z_gone",
        lamps: [{ entity_id: "light.other", kind: "color_temp" }],
      }],
    }),
  }, true);
  let closed = false;
  const picker = new T.LightPickerSheet(
    { states: {}, callWS: async () => ({}), callService: async () => {} },
    { zone_id: "z_gone", lamps: [{ entity_id: "light.vanished", kind: "color_temp" }] },
    { entity_id: "light.vanished", kind: "color_temp" },
  );
  picker.sheet = { close() { closed = true; } };
  picker._sharedChanged();
  equal(closed, true, "closes sheet when lamp is missing from fresh zone");
});

test("ScenicZhaRoutine._sharedChanged dispatches scenic-zha-close when sheet item disappears", () => {
  const prevData = T.shared.data;
  const prevCustomEvent = globalThis.CustomEvent;
  if (typeof globalThis.CustomEvent !== "function") {
    globalThis.CustomEvent = class {
      constructor(type, init = {}) {
        this.type = type;
        this.bubbles = Boolean(init.bubbles);
        this.composed = Boolean(init.composed);
      }
    };
  }
  try {
    const events = [];
    const routine = Object.create(T.ScenicZhaRoutine.prototype);
    routine._config = { entity_id: "automation.vanished", sheet: true };
    routine.dispatchEvent = (ev) => events.push(ev);
    let updated = false;
    routine._update = () => { updated = true; };

    T.shared.data = { room_automations: [{ entity_id: "automation.other", zone_ids: ["1"] }] };
    routine._sharedChanged();
    equal(events.map((e) => e.type), ["scenic-zha-close"], "dispatches scenic-zha-close");
    equal(updated, false, "returns without updating after closing");
  } finally {
    T.shared.data = prevData;
    if (prevCustomEvent === undefined) delete globalThis.CustomEvent;
    else globalThis.CustomEvent = prevCustomEvent;
  }
});

test("ScenicZhaSheet resets dialog.wide width on mobile and clamps .body horizontally", () => {
  let css = "";
  const prevAttachShadow = T.ScenicZhaSheet.prototype.attachShadow;
  T.ScenicZhaSheet.prototype.attachShadow = function () {
    return {
      set innerHTML(html) { css = html; },
      querySelector: () => fakeElement("dialog"),
    };
  };
  try {
    new T.ScenicZhaSheet();
  } finally {
    if (prevAttachShadow === undefined) delete T.ScenicZhaSheet.prototype.attachShadow;
    else T.ScenicZhaSheet.prototype.attachShadow = prevAttachShadow;
  }
  const mobile = css.match(/@media\s*\(max-width:\s*600px\)\s*\{([\s\S]*?)\n\s{10}\}/);
  check(Boolean(mobile), "has max-width: 600px media block");
  check(/dialog,\s*dialog\.wide\s*\{\s*width:\s*100%;\s*max-width:\s*100%;/.test(mobile[1]), "dialog.wide resets width and max-width to 100% on mobile");
  check(/\.body\s*\{[^}]*min-width:\s*0;[^}]*overflow-x:\s*hidden;/.test(css), ".body sets min-width: 0 and overflow-x: hidden");
});

function makeDomNode(tag) {
  const classes = new Set();
  const styles = new Map();
  const attrs = new Map();
  const listeners = new Map();
  const node = {
    localName: tag,
    className: "",
    children: [],
    hidden: false,
    disabled: false,
    checked: false,
    textContent: "",
    value: "",
    title: "",
    parentNode: null,
    style: {
      cssText: "",
      setProperty: (k, v) => styles.set(k, String(v)),
      getPropertyValue: (k) => styles.get(k) || "",
      removeProperty: (k) => styles.delete(k),
    },
    classList: {
      add: (...cs) => cs.forEach((c) => classes.add(c)),
      remove: (...cs) => cs.forEach((c) => classes.delete(c)),
      contains: (c) => classes.has(c) || node.className.split(/\s+/).includes(c),
      toggle: (c, force) => {
        const on = force === undefined ? !classes.has(c) : Boolean(force);
        if (on) classes.add(c); else classes.delete(c);
        return on;
      },
    },
    setAttribute: (k, v) => attrs.set(k, String(v)),
    getAttribute: (k) => attrs.get(k) ?? null,
    removeAttribute: (k) => attrs.delete(k),
    toggleAttribute: (k, force) => {
      const on = force === undefined ? !attrs.has(k) : Boolean(force);
      if (on) attrs.set(k, ""); else attrs.delete(k);
    },
    addEventListener: (type, fn) => {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener: () => {},
    dispatchEvent: (ev) => {
      const event = { bubbles: false, composed: false, preventDefault() {}, stopPropagation() {}, ...ev };
      for (const fn of listeners.get(event.type) || []) fn(event);
      return true;
    },
    click() { this.dispatchEvent({ type: "click" }); },
    append(...kids) {
      for (const kid of kids.flat()) {
        if (kid && typeof kid === "object") kid.parentNode = this;
        this.children.push(kid);
      }
    },
    before(...kids) {
      if (!this.parentNode) return;
      const idx = this.parentNode.children.indexOf(this);
      if (idx < 0) return;
      for (const kid of kids) if (kid && typeof kid === "object") kid.parentNode = this.parentNode;
      this.parentNode.children.splice(idx, 0, ...kids);
    },
    replaceChildren(...kids) {
      this.children = [];
      this.append(...kids);
    },
    querySelector: () => makeDomNode("span"),
    querySelectorAll: () => [],
    focus() {},
  };
  return node;
}

test("ScenicZhaRoomTile uses clickable .badge.light (no .sw-pill), updates --bulb-ink and aria-pressed, and opens room", () => {
  const prevCE = globalThis.CustomEvent;
  globalThis.CustomEvent = class {
    constructor(type, init = {}) {
      this.type = type;
      this.bubbles = Boolean(init.bubbles);
      this.composed = Boolean(init.composed);
      this.detail = init.detail;
    }
  };
  try {
    const els = {
      ".tl": makeDomNode("div"),
      ".open": makeDomNode("button"),
      ".light": makeDomNode("button"),
      ".room-ic": makeDomNode("ha-icon"),
      ".name": makeDomNode("span"),
      ".sub": makeDomNode("span"),
      input: makeDomNode("input"),
    };
    let html = "";
    const tile = Object.create(T.ScenicZhaRoomTile.prototype);
    tile._root = {
      set innerHTML(v) { html = v; },
      get innerHTML() { return html; },
      querySelector: (sel) => els[sel] || null,
    };
    tile._config = { zone_id: "1", entity: "light.living", name: "Living" };
    tile._clearDragged = () => {};
    tile._wireSlider = () => {};
    const calls = [];
    const events = [];
    tile.dispatchEvent = (ev) => events.push(ev);
    tile._hass = {
      states: {
        "light.living": {
          state: "on",
          attributes: { brightness: 180, rgb_color: [255, 255, 255], supported_color_modes: ["xy"] },
        },
      },
      callService: async (d, s, data, target) => calls.push([d, s, data, target]),
    };

    tile._render();
    check(/class="badge light"/.test(html), "renders .badge.light");
    check(!html.includes("sw-pill"), "removes .sw-pill");

    tile._update();
    check(Boolean(els[".tl"].style.getPropertyValue("--bulb-ink")), "sets --bulb-ink");
    equal(els[".light"].getAttribute("aria-pressed"), "true", "aria-pressed true when on");
    equal(els[".light"].disabled, false, "enabled when available");

    els[".light"].click();
    equal(calls[0], ["light", "turn_off", {}, { entity_id: "light.living" }], "clicking icon toggles light off");
    els[".open"].click();
    equal(events.map((e) => [e.type, e.detail]), [["scenic-zha-open", { kind: "room", id: "1" }]], "clicking .open opens room");

    tile._pending = null;
    tile._seen = null;
    tile._hass = {
      ...tile._hass,
      states: { "light.living": { state: "unavailable", attributes: { supported_color_modes: ["xy"] } } },
    };
    calls.length = 0;
    tile._update();
    equal(els[".light"].disabled, true, "disabled when unavailable");
    els[".light"].click();
    equal(calls.length, 0, "does not toggle when unavailable");
  } finally {
    if (prevCE === undefined) delete globalThis.CustomEvent;
    else globalThis.CustomEvent = prevCE;
  }
});

test("ScenicZhaLightBar uses clickable .badge.light (no .sw-pill) and marks plain when non-dimmable", () => {
  const els = {
    ".hd": makeDomNode("div"),
    ".light": makeDomNode("button"),
    ".room-ic": makeDomNode("ha-icon"),
    ".name": makeDomNode("div"),
    input: makeDomNode("input"),
  };
  let html = "";
  const bar = Object.create(T.ScenicZhaLightBar.prototype);
  bar._root = {
    set innerHTML(v) { html = v; },
    get innerHTML() { return html; },
    querySelector: (sel) => els[sel] || null,
  };
  bar._config = { entity: "light.relay", name: "Relay" };
  bar._clearDragged = () => {};
  bar._wireSlider = () => {};
  const calls = [];
  bar._hass = {
    states: { "light.relay": { state: "off", attributes: { supported_color_modes: ["onoff"] } } },
    callService: async (d, s, data, target) => calls.push([d, s, data, target]),
  };

  bar._render();
  check(/class="badge light"/.test(html), "renders .badge.light");
  check(!html.includes("sw-pill"), "removes .sw-pill");

  bar._update();
  equal(els[".hd"].classList.contains("plain"), true, "adds .plain when slider hidden");
  equal(els[".light"].getAttribute("aria-pressed"), "false", "aria-pressed false when off");
  els[".light"].click();
  equal(calls[0], ["light", "turn_on", {}, { entity_id: "light.relay" }], "clicking icon toggles light on");

  bar._pending = null;
  bar._seen = null;
  bar._hass = {
    ...bar._hass,
    states: { "light.relay": { state: "unavailable", attributes: { supported_color_modes: ["onoff"] } } },
  };
  calls.length = 0;
  bar._update();
  equal(els[".light"].disabled, true, "disabled when unavailable");
  els[".light"].click();
  equal(calls.length, 0, "does not toggle when unavailable");
});

test("LightPickerSheet uses clickable .lp-ic header button (no .pwr) and hides .lp-bar for non-dimmable lights", () => {
  const prevCreate = document.createElement;
  document.createElement = makeDomNode;
  try {
    const calls = [];
    const mockHass = {
      states: { "light.lamp": { state: "on", attributes: { supported_color_modes: ["onoff"] } } },
      callWS: async () => ({}),
      callService: async (d, s, data, target) => calls.push([d, s, data, target]),
    };
    const picker = new T.LightPickerSheet(
      mockHass,
      { zone_id: "z1", lamps: [{ entity_id: "light.lamp", kind: "on_off" }] },
      { entity_id: "light.lamp", kind: "on_off" },
    );
    picker._buildDom();
    const allNodes = findAll(picker._el.root, () => true);
    check(allNodes.some((n) => n.localName === "button" && n.className.includes("lp-ic")), "header icon is a button.lp-ic");
    check(!allNodes.some((n) => n.className.split(/\s+/).includes("pwr")), "no .pwr button exists");
    check(!picker._el.root.children[0].textContent.includes(".pwr"), "no .pwr CSS remains");

    picker._sync();
    equal(picker._el.bar.hidden, true, ".lp-bar hidden for non-dimmable light");
    equal(picker._el.iconBtn.getAttribute("aria-pressed"), "true", "header icon aria-pressed true when on");
    picker._el.iconBtn.click();
    equal(calls[0], ["light", "turn_off", {}, { entity_id: "light.lamp" }], "clicking .lp-ic turns light off");

    picker.lamp = { entity_id: "light.lamp", kind: "plain" };
    picker.hass = {
      ...mockHass,
      states: { "light.lamp": { state: "off", attributes: { supported_color_modes: ["brightness"] } } },
    };
    picker._sync();
    equal(picker._el.bar.hidden, false, ".lp-bar shown for dimmable light");
    picker._el.iconBtn.click();
    equal(calls[1], ["light", "turn_on", {}, { entity_id: "light.lamp" }], "clicking .lp-ic turns light on");
  } finally {
    document.createElement = prevCreate;
  }
});

test("ScenicZhaRoutine uses .ha-sw (no .disc) for automations and .run-btn for scripts", () => {
  const prevCreate = document.createElement;
  const prevRegistry = globalThis.customElements;
  document.createElement = makeDomNode;
  const localRegistry = registry();
  localRegistry.define("ha-switch", class {});
  globalThis.customElements = localRegistry;
  try {
    const setupRoutine = (entityId, state) => {
      const badge = makeDomNode("span");
      const icon = makeDomNode("ha-icon");
      badge.append(icon);
      const pen = makeDomNode("button");
      const top = makeDomNode("div");
      const lastVal = makeDomNode("span");
      const last = makeDomNode("div");
      last.querySelector = () => lastVal;
      const rows = makeDomNode("div");
      top.append(badge, pen);
      const els = { ".badge": badge, ".badge ha-icon": icon, ".name": makeDomNode("div"), ".pen": pen, ".rows": rows, ".last": last };
      let html = "";
      const routine = Object.create(T.ScenicZhaRoutine.prototype);
      routine._config = { entity_id: entityId, sheet: true };
      routine.toggleAttribute = () => {};
      routine._item = () => ({ entity_id: entityId, config_id: "cfg" });
      routine._rowIds = () => [];
      routine._root = {
        set innerHTML(v) { html = v; },
        get innerHTML() { return html; },
        querySelector: (sel) => els[sel] || null,
      };
      const calls = [];
      routine._hass = {
        user: { is_admin: true },
        states: { [entityId]: state },
        callService: async (d, s, data, target) => calls.push([d, s, data, target]),
      };
      routine._render();
      routine._update();
      return { routine, html, calls };
    };

    const auto = setupRoutine("automation.evening", { state: "on", attributes: { friendly_name: "Evening" } });
    check(/class="badge auto-ic"/.test(auto.html), "automation renders .badge.auto-ic");
    check(!auto.html.includes(".disc"), "automation removes .disc CSS");
    equal(auto.routine._el.ctrl.localName, "ha-switch", "automation uses ha-switch");
    equal(auto.routine._el.ctrl.className, "ha-sw", "automation switch has .ha-sw");
    equal(auto.routine._el.ctrl.checked, true, "automation switch checked when on");
    auto.routine._el.ctrl.checked = false;
    auto.routine._el.ctrl.dispatchEvent({ type: "change" });
    equal(auto.calls[0], ["automation", "turn_off", {}, { entity_id: "automation.evening" }], "toggling ha-switch turns automation off");

    auto.routine._hass = {
      ...auto.routine._hass,
      states: { "automation.evening": { state: "unavailable", attributes: { friendly_name: "Evening" } } },
    };
    auto.routine._update();
    equal(auto.routine._el.ctrl.disabled, true, "automation switch disabled when unavailable");

    const script = setupRoutine("script.movie", { state: "off", attributes: { friendly_name: "Movie" } });
    equal(script.routine._el.ctrl.className, "run-btn", "script uses .run-btn");
    script.routine._el.ctrl.click();
    equal(script.calls[0], ["script", "turn_on", {}, { entity_id: "script.movie" }], "clicking .run-btn runs script");
    script.routine._hass = {
      ...script.routine._hass,
      states: { "script.movie": { state: "unavailable", attributes: { friendly_name: "Movie" } } },
    };
    script.routine._update();
    equal(script.routine._el.ctrl.disabled, true, "script button disabled when unavailable");
  } finally {
    document.createElement = prevCreate;
    globalThis.customElements = prevRegistry;
  }
});

test("ScenicZhaSceneTile centers semi-opaque .pp overlay over medallion and toggles playback only", () => {
  const icon = makeDomNode("ha-icon");
  const name = makeDomNode("span");
  const card = makeDomNode("div");
  const main = makeDomNode("button");
  const photo = makeDomNode("img");
  const now = makeDomNode("span");
  const ppIcon = makeDomNode("ha-icon");
  const pp = makeDomNode("button");
  pp.querySelector = (sel) => (sel === "ha-icon" ? ppIcon : null);
  const els = { ".icon": icon, ".name": name, ".t": card, ".t-main": main, ".photo": photo, ".now": now, ".pp": pp };
  let html = "";
  const tile = Object.create(T.ScenicZhaSceneTile.prototype);
  tile._scene = {
    key: "savanna_sunset", name: "Savanna sunset", icon: "mdi:weather-sunset",
    kind: "palette", rgb_colors: [[255, 100, 50], [200, 50, 120]],
  };
  tile._config = {
    zone_id: "1001", select_entity_id: "select.living_scene",
    room_light: "light.living", dynamic_switch: "switch.living_dynamic",
  };
  tile.hasAttribute = () => false;
  tile._root = {
    set innerHTML(v) { html = v; },
    get innerHTML() { return html; },
    querySelector: (sel) => els[sel] || null,
  };
  const calls = [];
  tile._hass = {
    states: {
      "select.living_scene": { state: "Savanna sunset" },
      "light.living": { state: "on" },
      "switch.living_dynamic": { state: "on" },
    },
    callService: async (d, s, data, target) => calls.push([d, s, data, target]),
  };

  tile._render();
  tile._update();
  check(/\.pp\s*\{[^}]*top:\s*12px;[^}]*left:\s*50%;[^}]*translate:\s*-50%\s*0;[^}]*width:\s*56px;[^}]*height:\s*56px;/.test(html), ".pp centers 56px overlay over .med");
  check(/rgba\(0,\s*0,\s*0,\s*0\.24\)/.test(html) && /rgba\(255,\s*255,\s*255,\s*0\.88\)/.test(html), ".pp uses semi-opaque background and icon");
  check(/:host\(:not\(\[editing\]\)\)\s*\.t\.run\.dyn\s*\.icon\s*\{\s*opacity:\s*0;\s*\}/.test(html), "hides .icon while .t.run.dyn is active");
  check(/\.pp:active\s*\{[^}]*translate:\s*-50%\s*1px;/.test(html), ".pp:active preserves -50% horizontal centering");
  check(/@container\s*\(max-width:\s*108px\)\s*\{[\s\S]*?\.pp\s*\{\s*width:\s*50px;\s*height:\s*50px;/.test(html), ".pp shrinks to 50px under 108px container");
  equal([card.classList.contains("run"), card.classList.contains("dyn")], [true, true], "marks active dynamic tile");
  equal(ppIcon.getAttribute("icon"), "mdi:pause", "shows pause icon when playing");

  pp.click();
  equal(calls, [["switch", "turn_off", {}, { entity_id: "switch.living_dynamic" }]], "clicking .pp pauses playback without re-activating scene");

  calls.length = 0;
  tile._hass = {
    ...tile._hass,
    states: { ...tile._hass.states, "switch.living_dynamic": { state: "off" } },
  };
  tile._update();
  equal(ppIcon.getAttribute("icon"), "mdi:play", "shows play icon when paused");
  pp.click();
  equal(calls, [["switch", "turn_on", {}, { entity_id: "switch.living_dynamic" }]], "clicking .pp resumes playback without re-activating scene");
});

test("SceneEditor supports This room / All rooms scope, disabled global name, and Reset", async () => {
  const prevCreate = document.createElement;
  const prevFrag = document.createDocumentFragment;
  const prevBody = document.body;
  const prevConfirm = globalThis.confirm;
  document.createDocumentFragment = () => fakeElement("#fragment");
  document.body = { appendChild() {} };
  document.createElement = (tag) => {
    const attrs = {};
    const styleObj = {};
    const el = {
      ...fakeElement(tag),
      attrs,
      setAttribute(k, v) { attrs[k] = String(v); },
      getAttribute(k) { return attrs[k]; },
      removeAttribute(k) { delete attrs[k]; },
      showModal() {},
    };
    Object.defineProperty(el, "style", {
      get: () => styleObj,
      set: (css) => { styleObj.cssText = css; },
    });
    return tag === "scenic-zha-sheet" ? Object.assign(el, { open() {}, close() {} }) : el;
  };
  try {
    // Default scope is "global" when global_customized && !customized.
    const globalScene = {
      key: "natural_light", source: "builtin", kind: "smart", name: "Natural light",
      global_customized: true, transition: 120,
      slots: [
        { kind: "time", scene_key: "energize", hour: 7, minute: 0 },
        { kind: "sunset", scene_key: "relax", offset_minutes: 0 },
      ],
    };
    const edGlobal = new T.SceneEditor({}, { zone_id: "9" }, globalScene, null, null, { mode: "edit", library: [] });
    equal(edGlobal.scope, "global", "defaults to global when globally overridden without room override");
    Object.assign(edGlobal, { body: fakeElement("div"), options: [["energize", "Energize"], ["relax", "Relax"]], saveBtn: {}, buttons: [], resetBtn: { hidden: false, textContent: "" } });
    edGlobal.render();
    equal(edGlobal.resetBtn.hidden, false, "Reset visible on global scope when global_customized");
    equal(edGlobal.resetBtn.textContent, "Reset to built-in", "global reset label");
    const nameInput = findAll(edGlobal.body, (n) => n.localName === "input" && n.className === "grow")[0];
    equal(nameInput.disabled, true, "Name input disabled on global scope");
    let saved = null;
    edGlobal.send = (msg, startScene) => (saved = { msg, startScene });
    edGlobal.save();
    equal(saved.msg.scope, "global", "saves with scope global");
    equal("name" in saved.msg, false, "omits name on global save");

    // Switching to This room enables Name input and hides Reset (since !customized).
    const radios = findAll(edGlobal.body, (n) => n.className === "seg-btn");
    equal(radios.map((r) => [r.textContent, r.getAttribute("aria-checked")]), [["This room", "false"], ["All rooms", "true"]], "segmented radios reflect global scope");
    radios[0].onclick();
    equal(edGlobal.scope, "zone", "switches to zone scope");
    equal(edGlobal.resetBtn.hidden, true, "Reset hidden on zone scope without room override");
    const zoneNameInput = findAll(edGlobal.body, (n) => n.localName === "input" && n.className === "grow")[0];
    equal(zoneNameInput.disabled, false, "Name input enabled on zone scope");
    edGlobal.save();
    equal(saved.msg.scope, "zone", "saves with scope zone");
    equal(saved.msg.name, "Natural light", "includes name on zone save");

    // Room-customized scene defaults to "zone", preserves canonical name on global switch, and resets cleanly.
    const roomScene = {
      key: "relax", source: "builtin", kind: "standard", name: "Cozy Sofa", default_name: "Relax",
      customized: true, global_customized: true, rgb_colors: [[255, 180, 100]], brightness: [50],
      color_temperature: { kelvin: 2200, brightness: 50 },
    };
    const edRoom = new T.SceneEditor({}, { zone_id: "9" }, roomScene, null, null, { mode: "edit" });
    equal(edRoom.scope, "zone", "defaults to zone when room override exists");
    Object.assign(edRoom, { body: fakeElement("div"), saveBtn: {}, buttons: [], resetBtn: { hidden: false, textContent: "" } });
    edRoom.render();
    equal(edRoom.resetBtn.hidden, false, "Reset visible on zone scope when customized");
    equal(edRoom.resetBtn.textContent, "Reset", "room reset label");
    const roomRadios = findAll(edRoom.body, (n) => n.className === "seg-btn");
    roomRadios[1].onclick();
    const globalNameInput = findAll(edRoom.body, (n) => n.localName === "input" && n.className === "grow")[0];
    equal(globalNameInput.value, "Relax", "global scope displays canonical default_name");
    equal(globalNameInput.disabled, true, "global scope disables name");
    equal(edRoom.resetBtn.textContent, "Reset to built-in", "switching to global updates reset label");

    // Confirm sheet accepts immediately in fake DOM by stubbing confirmAction via shadow query; invoke reset path directly.
    let sentReset = null;
    edRoom.send = (msg, startScene) => (sentReset = { msg, startScene });
    edRoom.open = async () => {};
    // Build a minimal confirm mock: trigger Reset button click on any created scenic-zha-sheet.
    const origCreate = document.createElement;
    document.createElement = (tag) => {
      const el = origCreate(tag);
      if (tag === "scenic-zha-sheet") {
        el.open = (opts) => {
          const footerBtns = findAll(opts?.footer || el, (n) => n.textContent === "Reset");
          if (footerBtns[0]) footerBtns[0].onclick();
        };
      }
      return el;
    };
    await edRoom.resetOverride();
    equal(sentReset, {
      msg: { type: "scenic_zha/save_zone_scene", zone_id: "9", scene_key: "relax", scope: "global", reset: true },
      startScene: false,
    }, "global reset sends scope global + reset true without starting lights");

    roomRadios[0].onclick();
    edRoom.render();
    const backZoneInput = findAll(edRoom.body, (n) => n.localName === "input" && n.className === "grow")[0];
    equal(backZoneInput.value, "Cozy Sofa", "switching back to zone restores custom room name");
  } finally {
    document.createElement = prevCreate;
    document.createDocumentFragment = prevFrag;
    document.body = prevBody;
    globalThis.confirm = prevConfirm;
  }
});

test("mergeAutomationOrder, formatClockTime, formatSolarOffset, formatWeekdays, formatRoutineSummary, and automationIcon", () => {
  // Slot-preserving merge across rooms.
  equal(
    T.mergeAutomationOrder([], ["automation.c", "automation.a"], ["automation.a", "automation.b", "automation.c"]),
    ["automation.c", "automation.b", "automation.a"],
    "first drag preserves unseen automation.b in slot",
  );
  equal(
    T.mergeAutomationOrder(["automation.c", "automation.b", "automation.a"], ["automation.a", "automation.b"], ["automation.a", "automation.b", "automation.c"]),
    ["automation.c", "automation.a", "automation.b"],
    "subsequent drag swaps only subset slots",
  );
  equal(T.mergeAutomationOrder(["automation.a"], [], ["automation.a"]), [], "empty clears order");

  // Locale clock formatting.
  equal(T.formatClockTime("07:05", { locale: { language: "en-GB", time_format: "24" } }), "07:05", "24h leading zero");
  const t12 = T.formatClockTime("07:05", { locale: { language: "en-US", time_format: "12" } });
  check(/7:05/.test(t12) && /am/i.test(t12), `12h format (${t12})`);
  const m12 = T.formatClockTime("23:00", { locale: { language: "en-US", time_format: "12" } });
  check(/11:00/.test(m12) && /pm/i.test(m12), `12h pm format (${m12})`);

  // Solar offsets.
  equal(T.formatSolarOffset("sunset", 0), "Sunset", "zero offset");
  equal(T.formatSolarOffset("sunset", -3600), "Sunset \u22121h", "-1h");
  equal(T.formatSolarOffset("sunset", -5400), "Sunset \u22121h 30m", "-1h 30m");
  equal(T.formatSolarOffset("sunrise", 900), "Sunrise +15m", "+15m");

  // Weekday compression.
  equal(T.formatWeekdays([]), "No days", "empty");
  equal(T.formatWeekdays(["mon", "tue", "wed", "thu", "fri", "sat", "sun"]), "Every day", "all 7");
  equal(T.formatWeekdays(["mon", "tue", "wed", "thu", "fri"]), "Weekdays", "weekdays");
  equal(T.formatWeekdays(["sat", "sun"]), "Weekends", "weekends");
  equal(T.formatWeekdays(["sun", "mon", "tue", "wed", "thu"]), "Sun\u2013Thu", "cyclic Sun-Thu");
  equal(T.formatWeekdays(["mon", "tue", "wed", "fri"]), "Mon\u2013Wed, Fri", "run + single");
  equal(T.formatWeekdays(["tue", "thu"]), "Tue, Thu", "pairs");

  const hass24 = {
    locale: { language: "en-GB", time_format: "24" },
    states: {
      "input_datetime.wake": { state: "2026-12-27 06:45:00" },
      "input_number.sunset_min": { state: "30" },
      "input_boolean.use_nl": { state: "off" },
      "input_datetime.bad": { state: "unavailable" },
    },
  };

  // All 7 summary kinds + live helper overrides + unavailable fallback.
  equal(
    T.formatRoutineSummary({ summary: { kind: "wake_up", time: { value: "07:00", helper: "input_datetime.wake" }, weekdays: ["mon", "tue", "wed", "thu", "fri"] } }, { hass: hass24 }),
    "06:45 \u00b7 Weekdays",
    "wake_up uses live input_datetime helper",
  );
  equal(
    T.formatRoutineSummary({ summary: { kind: "wake_up", time: { value: "07:00", helper: "input_datetime.bad" }, weekdays: ["sat", "sun"] } }, { hass: hass24 }),
    "07:00 \u00b7 Weekends",
    "wake_up falls back when helper unavailable",
  );
  equal(
    T.formatRoutineSummary({
      summary: {
        kind: "bedtime",
        time: { value: "23:00" },
        weekdays: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
        nightlight_zone_ids: ["1003"],
        use_nightlights: { value: true },
        nightlight_scene: { label: "Nightlight", by_zone: { 1003: "Soft Glow" } },
      },
    }, { hass: hass24, zoneId: "1003" }),
    "23:00 \u00b7 Soft Glow \u00b7 Every day",
    "bedtime nightlight room shows per-zone renamed scene",
  );
  equal(
    T.formatRoutineSummary({
      summary: {
        kind: "bedtime",
        time: { value: "23:00" },
        weekdays: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
        nightlight_zone_ids: ["1003"],
        use_nightlights: { value: true, helper: "input_boolean.use_nl" },
        nightlight_scene: { label: "Nightlight" },
      },
    }, { hass: hass24, zoneId: "1003" }),
    "23:00 \u00b7 Every day",
    "bedtime switches off nightlight label live when helper is off",
  );
  equal(
    T.formatRoutineSummary({ summary: { kind: "evening_lights", offset_sec: { value: -3600, helper: "input_number.sunset_min" } } }, { hass: hass24 }),
    "Sunset \u221230m \u00b7 Every day",
    "evening_lights helper is minutes before sunset",
  );
  equal(
    T.formatRoutineSummary({ summary: { kind: "coming_home", offset_sec: { value: -3600 } } }, { hass: hass24 }),
    "After sunset \u22121h",
    "coming_home static offset",
  );
  equal(
    T.formatRoutineSummary({ summary: { kind: "coming_home", offset_sec: { value: 0 } } }, { hass: hass24 }),
    "After sunset",
    "coming_home zero offset",
  );
  equal(
    T.formatRoutineSummary({ summary: { kind: "leaving_home", target_label: "Whole House" } }, { hass: hass24 }),
    "Turn off Whole House",
    "leaving_home target label",
  );
  equal(
    T.formatRoutineSummary({ summary: { kind: "leaving_home" } }, { hass: hass24 }),
    "Turn off lights",
    "leaving_home default label",
  );
  equal(
    T.formatRoutineSummary({ summary: { kind: "away", offset_sec: 0, stop_time: { value: "23:00" } } }, { hass: hass24 }),
    "Sunset\u201323:00",
    "away range",
  );
  equal(
    T.formatRoutineSummary({ summary: { kind: "schedule", triggers: [{ kind: "time", value: "22:30" }], workday: "on" } }, { hass: hass24 }),
    "22:30 \u00b7 Workdays",
    "generic schedule with workday",
  );
  equal(
    T.formatRoutineSummary({ summary: { kind: "schedule", triggers: [{ kind: "time", helper: "input_datetime.bad" }] } }, { hass: hass24 }),
    "",
    "unavailable helper-only generic trigger returns empty string",
  );

  // summaryHelperIds & blueprint-aware icon lookup.
  equal(
    T.summaryHelperIds({
      kind: "bedtime",
      time: { value: "23:00", helper: "input_datetime.bed" },
      use_nightlights: { value: true, helper: "input_boolean.nl" },
    }),
    ["input_datetime.bed", "input_boolean.nl"],
    "summaryHelperIds collects referenced helpers",
  );
  equal(T.automationIcon("automation.custom_nl_name", { attributes: {} }, { kind: "wake_up" }), "mdi:weather-sunset-up", "summary kind drives icon regardless of name");
  equal(T.automationIcon("automation.wake_up", { attributes: { icon: "mdi:alarm" } }, { kind: "wake_up" }), "mdi:alarm", "explicit icon wins over summary kind");
});

// ---- Run ---------------------------------------------------------------------

let failed = 0;
let finished = false;
const run = (async () => {
  for (const [name, fn] of tests) {
    try {
      await fn();
      out(`ok   ${name}`);
    } catch (err) {
      failed++;
      out(`FAIL ${name}: ${err?.message ?? err}`);
    }
  }
  finished = true;
})();

function report() {
  if (!finished) failed++;
  out(`${tests.length - failed} passed, ${failed} failed${finished ? "" : " (did not finish)"}`);
  if (failed && typeof process !== "undefined") process.exitCode = 1;
  else if (failed) throw new Error("frontend tests failed");
}
if (typeof drainMicrotasks === "function") { // jsc: run the queued promises now
  drainMicrotasks();
  report();
} else run.then(report);
