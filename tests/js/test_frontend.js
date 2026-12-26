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

// ---- Colours -----------------------------------------------------------------

test("rgbToHsv and hsvToRgb round trip", () => {
  for (const rgb of [[255, 0, 0], [255, 128, 0], [10, 200, 90], [40, 40, 220], [128, 128, 128]]) {
    const [h, s, v] = T.rgbToHsv(rgb);
    equal(T.hsvToRgb(h, s, v), rgb, `round trip of ${rgb}`);
  }
  equal(T.rgbToHsv([255, 255, 0]), [60, 1, 255], "yellow");
});

test("shownColour keeps red red and yellow yellow", () => {
  check(shownHue(0) < 1, `red shows at hue ${shownHue(0)}`);
  check(Math.abs(shownHue(60) - 60) < 1, `yellow shows at hue ${shownHue(60)}`);
  check(Math.abs(shownHue(30) - 30) < 1, `orange shows at hue ${shownHue(30)}`);
});

test("shownColour spreads oranges along a smooth, rising curve", () => {
  for (let h = 1; h <= 70; h++) check(shownHue(h) >= shownHue(h - 1), `hue ${h} shows below hue ${h - 1}`);
  check(Math.abs(shownHue(61) - shownHue(60)) < 3, "a jump between hues 60 and 61");
  check(shownHue(40) - shownHue(20) > 30, "oranges 20 and 40 aren't spread apart");
});

test("an effect's stops show as they are (raw)", () => {
  const { stops } = T.effectStops({ kind: "effect", key: "candle", rgb_colors: [[255, 120, 20]] });
  const look = T.sceneLook(stops, { raw: true });
  for (const stop of stops) check(look["--swatch"].includes(`rgb(${stop})`), `stop ${stop} changed`);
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

// ---- Scene editor ----------------------------------------------------------------

test("changing a scene's colour or brightness clears its white point", () => {
  const find = (node, type) => (node.type === type ? node : node.children?.map((c) => find(c, type)).find(Boolean));
  for (const [type, value] of [["color", "#00ff00"], ["range", "100"]]) {
    const scene = {
      key: "custom:1", source: "custom", kind: "palette", name: "Night", rgb_colors: [[255, 140, 40]], brightness: [10],
      color_temperature: { kelvin: 2200, brightness: 10 },
    };
    const editor = new T.SceneEditor({}, { zone_id: "9" }, scene, null, null);
    equal(editor.previewMessage().color_temperature, { kelvin: 2200, brightness: 10 }, "untouched");
    Object.assign(editor, { body: fakeElement("div"), saveBtn: {}, buttons: [] });
    editor.render();
    find(editor.body, type).oninput({ target: { value } });
    let saved = null;
    editor.send = (msg) => (saved = msg);
    editor.save();
    check(editor.previewMessage().color_temperature === null, `${type}: the preview keeps the old white point`);
    check(saved.color_temperature === null && "color_temperature" in saved, `${type}: save keeps the old white point`);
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
  const zone = { zone_id: 1, light_entity_id: "light.living", lamps: [{ entity_id: "light.a" }] };
  const hass = (name) => ({
    states: { "light.living": { attributes: { friendly_name: name } } },
    callWS: async () => { asked++; return { zones: [zone] }; },
  });
  await T.loadSetup(hass("Living"), true);
  const card = { changed: 0, _sharedChanged() { this.changed++; } };
  T.shared.cards.add(card);
  T.checkRooms(hass("Living"));
  await flush();
  check(asked === 1 && card.changed === 0, "loaded again with nothing changed");
  T.checkRooms(hass("Lounge"));
  await flush();
  check(asked === 2 && card.changed === 1, `renamed: asked ${asked}, cards told ${card.changed}`);
  T.shared.data = { zone_scenes: { 1: [], 2: [] } };
  T.checkRooms();
  await flush();
  check(asked === 3, "a new room didn't load the setup");
  T.shared.cards.delete(card);
  T.shared.data = null;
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

// ---- Room navigation from a group's lights ---------------------------------

test("roomForLight resolves single-light rooms and skips current/umbrella/multi-lamp rooms", () => {
  const zones = [
    { zone_id: "house", umbrella: true, light_entity_id: "light.house", lamps: [{ entity_id: "light.living" }, { entity_id: "light.bed_a" }, { entity_id: "light.bed_b" }, { entity_id: "light.office_bulb" }] },
    { zone_id: "living", umbrella: false, light_entity_id: "light.living", lamps: [{ entity_id: "light.living" }] },
    { zone_id: "office", umbrella: false, light_entity_id: "light.office_group", lamps: [{ entity_id: "light.office_bulb" }] },
    { zone_id: "bedroom", umbrella: false, light_entity_id: "light.bedroom", lamps: [{ entity_id: "light.bed_a" }, { entity_id: "light.bed_b" }] },
  ];
  equal(T.roomForLight(zones, "light.living", "house")?.zone_id, "living", "direct single-light room");
  equal(T.roomForLight(zones, "light.office_bulb", "house")?.zone_id, "office", "one-lamp group room");
  check(T.roomForLight(zones, "light.bed_a", "house") === null, "multi-lamp bulb stays inline");
  check(T.roomForLight(zones, "light.living", "living") === null, "skips current room");
  check(T.roomForLight(zones, "light.house", "living") === null, "skips umbrella zone");
});

test("roomAutomationsFor filters by zone_ids for rooms and light_entity_ids for lamps", () => {
  const items = [
    { entity_id: "automation.blinds", zone_ids: ["1001"], light_entity_ids: [] },
    { entity_id: "automation.floor_night", zone_ids: [], light_entity_ids: ["light.floor"] },
    { entity_id: "automation.both", zone_ids: [1001], light_entity_ids: ["light.floor"] },
  ];
  equal(
    T.roomAutomationsFor(items, 1001).map((a) => a.entity_id),
    ["automation.blinds", "automation.both"],
    "room mode matches string/number zone_id and excludes bulb-only items",
  );
  equal(
    T.roomAutomationsFor(items, "1001", "light.floor").map((a) => a.entity_id),
    ["automation.floor_night", "automation.both"],
    "lamp mode matches light_entity_ids only",
  );
  equal(T.roomAutomationsFor(null, "1001"), [], "null list");
  equal(T.roomAutomationsFor(items, ""), [], "empty zone_id");
  equal(T.roomAutomationsFor([], "1001", "light.floor"), [], "empty list");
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

test("createSceneAdder serializes, coalesces, undoes, skips no-ops, and rolls back on error", async () => {
  const deferred = () => {
    let resolve;
    let reject;
    const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
    return { promise, resolve, reject };
  };
  const sends = [];
  const changes = [];
  const errors = [];
  const baseKeys = ["relax"];
  const adder = T.createSceneAdder({
    getBaseKeys: () => baseKeys,
    send: (scenes) => {
      const d = deferred();
      sends.push({ scenes, ...d });
      return d.promise;
    },
    onChange: (snap) => changes.push({ keys: [...snap.picked], count: snap.count }),
    onError: (err) => errors.push(err),
  });

  // 1. Sequential adds while getBaseKeys() stays stale keep earlier additions.
  const p1 = adder.toggle("scene_a");
  check(adder.has("scene_a") && adder.count() === 1, "optimistic add A");
  equal(sends.length, 1, "first send issued immediately");
  equal(sends[0].scenes, ["relax", "scene_a"], "first send adds A");
  sends[0].resolve();
  await p1;

  // 2. Rapid taps while B is in-flight coalesce into one follow-up send.
  const p2 = adder.toggle("scene_b");
  const p3 = adder.toggle("scene_c");
  check(adder.has("scene_b") && adder.has("scene_c") && adder.count() === 3, "optimistic rapid adds B and C");
  equal(sends.length, 2, "C waits behind in-flight B");
  equal(sends[1].scenes, ["relax", "scene_a", "scene_b"], "second send has A and B");
  // Also tap D and untap D while B is in-flight (returns to A,B,C).
  const p4 = adder.toggle("scene_d");
  const p5 = adder.toggle("scene_d");
  sends[1].resolve();
  await flush();
  equal(sends.length, 3, "coalesced follow-up send issued");
  equal(sends[2].scenes, ["relax", "scene_a", "scene_b", "scene_c"], "follow-up includes B and C without D");
  sends[2].resolve();
  await Promise.all([p2, p3, p4, p5]);

  // 3. Tapping an already-added scene removes it.
  const p6 = adder.toggle("scene_b");
  equal(sends.length, 4, "undo send issued");
  equal(sends[3].scenes, ["relax", "scene_a", "scene_c"], "undo removes B");
  sends[3].resolve();
  await p6;

  // 4. Tap and untap D while a removal is in-flight so final state equals confirmed -> skips extra send.
  const p7 = adder.toggle("scene_c");
  equal(sends.length, 5, "remove C issued");
  const p8 = adder.toggle("scene_d");
  const p9 = adder.toggle("scene_d");
  sends[4].resolve();
  await Promise.all([p7, p8, p9]);
  equal(sends.length, 5, "no redundant send when back to confirmed order");

  // 5. Error rolls back to confirmedOrder, notifies onChange and onError, and subsequent add works.
  const failErr = new Error("scene_in_use");
  const p10 = adder.toggle("scene_e");
  check(adder.has("scene_e") && adder.count() === 2, "optimistic add E");
  sends[5].reject(failErr);
  await p10;
  equal(errors, [failErr], "onError receives rejection");
  equal(adder.has("scene_e"), false, "rollback clears E");
  equal(adder.has("scene_a") && adder.count() === 1, true, "rollback keeps confirmed A");
  equal(changes[changes.length - 1], { keys: ["scene_a"], count: 1 }, "onChange fired with rolled-back state");

  const p11 = adder.toggle("scene_f");
  equal(sends.length, 7, "subsequent add after error works");
  equal(sends[6].scenes, ["relax", "scene_a", "scene_f"], "uses clean confirmed state after rollback");
  sends[6].resolve();
  await p11;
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
