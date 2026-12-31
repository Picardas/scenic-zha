// Tests for the dashboard's ES modules, with stand-ins for the browser.
// Run from the repo root: `node tests/js/test_frontend.js`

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
  HTMLElement: class {},
  customElements: registry(),
  document: { createElement: fakeElement, querySelector: () => null, querySelectorAll: () => onPage },
});

const mods = await Promise.all([
  import("../../frontend/src/add-scene.js"),
  import("../../frontend/src/app.js"),
  import("../../frontend/src/colors.js"),
  import("../../frontend/src/ha-integration.js"),
  import("../../frontend/src/images.js"),
  import("../../frontend/src/library.js"),
  import("../../frontend/src/light-bar.js"),
  import("../../frontend/src/light-picker.js"),
  import("../../frontend/src/offline.js"),
  import("../../frontend/src/room.js"),
  import("../../frontend/src/routines.js"),
  import("../../frontend/src/scene-editor.js"),
  import("../../frontend/src/scene-tile.js"),
  import("../../frontend/src/sheet.js"),
  import("../../frontend/src/state.js"),
  import("../../frontend/src/store.js"),
  import("../../frontend/src/ui.js"),
]);
const T = Object.assign({}, ...mods);
const { ScenicZhaLightTile } = T;

// ---- Runner & helpers --------------------------------------------------------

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

async function withDomMocks(fn, { create = makeDomNode, reg = null } = {}) {
  const prevCreate = document.createElement;
  const prevFrag = document.createDocumentFragment;
  const prevBody = document.body;
  const prevReg = globalThis.customElements;
  document.createElement = create;
  document.createDocumentFragment = () => fakeElement("#fragment");
  document.body = { appendChild() {} };
  if (reg) globalThis.customElements = reg;
  try {
    return await fn();
  } finally {
    document.createElement = prevCreate;
    document.createDocumentFragment = prevFrag;
    document.body = prevBody;
    globalThis.customElements = prevReg;
  }
}

function renderEditor(editor) {
  Object.assign(editor, { body: fakeElement("div"), saveBtn: {}, buttons: [] });
  editor.render();
  return editor;
}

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
    dataset: {},
    scrollTop: 0,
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
    addEventListener: (type, fn, opts) => {
      if (!listeners.has(type)) listeners.set(type, []);
      if (opts?.once) {
        const entry = (ev) => {
          node.removeEventListener(type, fn);
          fn(ev);
        };
        entry._orig = fn;
        listeners.get(type).push(entry);
      } else {
        listeners.get(type).push(fn);
      }
    },
    removeEventListener: (type, fn) => {
      const list = listeners.get(type);
      if (!list) return;
      listeners.set(type, list.filter((entry) => entry !== fn && entry._orig !== fn));
    },
    dispatchEvent: (ev) => {
      const event = {
        bubbles: false,
        composed: false,
        defaultPrevented: false,
        preventDefault() { this.defaultPrevented = true; },
        stopPropagation() {},
        ...ev,
      };
      for (const fn of [...(listeners.get(event.type) || [])]) fn(event);
      return true;
    },
    remove() {},
    click() { this.dispatchEvent({ type: "click" }); },
    append(...kids) {
      for (const kid of kids.flat()) {
        if (kid && typeof kid === "object") kid.parentNode = this;
        this.children.push(kid);
      }
    },
    get nextSibling() {
      if (!this.parentNode) return null;
      const idx = this.parentNode.children.indexOf(this);
      return idx >= 0 && idx + 1 < this.parentNode.children.length ? this.parentNode.children[idx + 1] : null;
    },
    insertBefore(child, ref) {
      if (child && typeof child === "object" && child.parentNode) {
        const oldIdx = child.parentNode.children.indexOf(child);
        if (oldIdx >= 0) child.parentNode.children.splice(oldIdx, 1);
      }
      if (ref == null) {
        this.children.push(child);
      } else {
        const idx = this.children.indexOf(ref);
        if (idx >= 0) this.children.splice(idx, 0, child);
        else this.children.push(child);
      }
      if (child && typeof child === "object") child.parentNode = this;
      return child;
    },
    contains(other) {
      let cur = other;
      while (cur) {
        if (cur === this) return true;
        cur = cur.parentNode ?? null;
      }
      return false;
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
  };
  return node;
}

const mockShadowRoot = (els) => ({
  html: "",
  set innerHTML(v) { this.html = v; },
  get innerHTML() { return this.html; },
  querySelector: (sel) => els[sel] || null,
});

const makeSheetDom = (tag) => {
  const el = makeDomNode(tag);
  const styleObj = {};
  Object.defineProperty(el, "style", {
    get: () => styleObj,
    set: (css) => { styleObj.cssText = css; },
  });
  return tag === "scenic-zha-sheet" ? Object.assign(el, { open() {}, close() {} }) : el;
};

// ---- Colours -----------------------------------------------------------------

test("rgbToHsv and hsvToRgb round trip", () => {
  for (const rgb of [[255, 0, 0], [255, 128, 0], [10, 200, 90], [40, 40, 220], [128, 128, 128]]) {
    const [h, s, v] = T.rgbToHsv(rgb);
    equal(T.hsvToRgb(h, s, v), rgb, `round trip of ${rgb}`);
  }
  equal(T.rgbToHsv([255, 255, 0]), [60, 1, 255], "yellow");
});

test("shownColour preserves hues monotonically, tints whites, and boosts pales", () => {
  check(shownHue(0) < 1, `red shows at hue ${shownHue(0)}`);
  check(Math.abs(shownHue(30) - 30) < 1, `orange shows at hue ${shownHue(30)}`);
  check(Math.abs(shownHue(60) - 60) < 1, `yellow shows at hue ${shownHue(60)}`);
  for (let h = 1; h <= 70; h++) check(shownHue(h) >= shownHue(h - 1), `hue ${h} shows below hue ${h - 1}`);
  check(Math.abs(shownHue(20) - 20) < 1 && Math.abs(shownHue(40) - 40) < 1, "oranges aren't distorted by tanh");
  const cool = T.shownColour([240, 245, 255]);
  const warm = T.shownColour([255, 246, 230]);
  check(cool[2] > cool[0], `cool white tinted blue: ${cool}`);
  check(warm[0] > warm[2], `warm white tinted creamy: ${warm}`);
  const [, paleS] = T.rgbToHsv(T.shownColour([255, 210, 210]));
  check(paleS >= 0.4, `pale colour saturation boosted: ${paleS}`);
});

test("xyToRgb and kelvinToRgb share sRGB D65 and fix Wake Up XY vs CT ordering", () => {
  equal(T.xyToRgb([0.5610, 0.4042]), [255, 119, 0], "nightlight XY");
  equal(T.kelvinToRgb(1698), [255, 119, 0], "1698 K matches nightlight XY");
  equal(T.kelvinToRgb(2000), [255, 139, 22], "2000 K sRGB");
  equal(T.kelvinToRgb(1000), [255, 23, 0], "1000 K deep ember");

  const bedroomXy = {
    state: "on",
    attributes: { color_mode: "xy", xy_color: [0.5610, 0.4042], rgb_color: [255, 161, 40] },
  };
  const bedsideCt2000 = {
    state: "on",
    attributes: { color_mode: "color_temp", color_temp_kelvin: 2000, rgb_color: [255, 137, 14] },
  };
  const bedsideCt1698 = {
    state: "on",
    attributes: { color_mode: "color_temp", color_temp_kelvin: 1698, rgb_color: [255, 121, 0] },
  };

  const xyBar = T.barColourState(null, bedroomXy, []).rgb;
  const ct2000Bar = T.barColourState(null, bedsideCt2000, []).rgb;
  const ct1698Bar = T.barColourState(null, bedsideCt1698, []).rgb;
  equal(xyBar, [242, 113, 0], "Bedroom XY ~1698 K badge");
  equal(ct2000Bar, [243, 131, 18], "Bedside CT 2000 K badge");
  equal(ct1698Bar, xyBar, "CT 1698 K matches XY ~1698 K identically");
  check(T.rgbToHsv(xyBar)[0] < T.rgbToHsv(ct2000Bar)[0], "warmer ~1698 K renders lower hue than 2000 K");

  const picker = new T.LightPickerSheet({}, {}, { entity_id: "light.bedroom" });
  equal(picker._liveRgb(bedroomXy, true), xyBar, "picker liveRgb XY");
  equal(picker._liveRgb(bedsideCt2000, true), ct2000Bar, "picker liveRgb CT 2000 K");
  equal(picker._liveRgb(bedsideCt1698, true), xyBar, "picker liveRgb CT 1698 K matches XY");
});

// ---- Routine controls --------------------------------------------------------

test("controlWidgetKind supports only the five routine helper domains", () => {
  const cases = [
    ["input_datetime.wake", { state: "07:00:00", attributes: { has_time: true } }, "time"],
    ["time.quiet", { state: "22:00:00" }, "time"],
    ["input_number.fade", { state: "10", attributes: { mode: "box" } }, "box"],
    ["input_select.mode", { state: "Auto", attributes: { options: ["Auto"] } }, "select"],
    ["input_boolean.enabled", { state: "on" }, "toggle"],
    ["switch.reading_plug", { state: "on" }, "missing"],
    ["number.fade", { state: "10", attributes: { mode: "box" } }, "missing"],
    ["select.mode", { state: "Auto", attributes: { options: ["Auto"] } }, "missing"],
  ];
  for (const [id, st, want] of cases) equal(T.controlWidgetKind(id, st), want, id);
});

test("roomAutomationsFor filters by zone_id and applies shared automation_order", () => {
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
    for (const [zid, want, label] of [
      ["1001", ["script.c", "automation.b", "automation.a"], "string zone_id"],
      [1001, ["script.c", "automation.b", "automation.a"], "numeric zone_id"],
      ["1003", ["script.c"], "single-item zone"],
      ["9999", [], "non-matching zone"],
    ]) {
      equal(T.roomAutomationsFor(zid).map((a) => a.entity_id), want, label);
    }
  } finally {
    T.shared.data = prevData;
  }
});

// ---- Scene editor ------------------------------------------------------------

test("SceneEditor White point clears on colour change and respects zone Kelvin bounds", () => {
  const baseScene = () => ({
    key: "custom:1", source: "custom", kind: "palette", name: "Night", rgb_colors: [[255, 140, 40]], brightness: [10],
    color_temperature: { kelvin: 2200, brightness: 10 },
  });

  const briEditor = renderEditor(new T.SceneEditor({}, { zone_id: "9" }, baseScene(), null, null));
  equal(briEditor.previewMessage().color_temperature, { kelvin: 2200, brightness: 10 }, "untouched");
  findAll(briEditor.body, (n) => n.type === "range")[0].oninput({ target: { value: "100" } });
  let saved = null;
  briEditor.send = (msg) => (saved = msg);
  briEditor.save();
  equal(briEditor.previewMessage().color_temperature, { kelvin: 2200, brightness: 100 }, "brightness preview keeps kelvin");
  equal(saved.color_temperature, { kelvin: 2200, brightness: 100 }, "brightness save keeps kelvin");

  const colEditor = renderEditor(new T.SceneEditor({}, { zone_id: "9" }, baseScene(), null, null));
  findAll(colEditor.body, (n) => n.type === "color")[0].oninput({ target: { value: "#00ff00" } });
  saved = null;
  colEditor.send = (msg) => (saved = msg);
  colEditor.save();
  check(colEditor.previewMessage().color_temperature === null, "color: preview clears white point");
  check(saved.color_temperature === null && "color_temperature" in saved, "color: save clears white point");

  for (const [ctMin, ctMax, targetK] of [[1000, 20000, 1000], [2000, 6500, 2200]]) {
    const scene = {
      key: "custom:w", source: "custom", kind: "palette", name: "White", rgb_colors: [[255, 190, 120]], brightness: [40],
      color_temperature: { kelvin: 2700, brightness: 40 },
    };
    const editor = new T.SceneEditor({}, { zone_id: "9", ct_min_kelvin: ctMin, ct_max_kelvin: ctMax, lamps: [] }, scene, null, null);
    Object.assign(editor, { ctMin, ctMax, hasCt: true });
    renderEditor(editor);
    const ranges = findAll(editor.body, (n) => n.type === "range");
    equal([ranges.length, ranges[1].min, ranges[1].max], [2, ctMin, ctMax], "white slider bounds");
    ranges[1].oninput({ target: { value: String(targetK) } });
    ranges[0].oninput({ target: { value: "80" } });
    saved = null;
    editor.send = (msg) => (saved = msg);
    editor.save();
    equal(editor.previewMessage().color_temperature, { kelvin: targetK, brightness: 80 }, "preview keeps white");
    equal(saved.color_temperature, { kelvin: targetK, brightness: 80 }, "save keeps white");
  }
});

// ---- Recolouring Home Assistant's light cards --------------------------------

const TILE = "hui-tile-card";
const SLIDER = "ha-state-control-light-brightness";
const RED = [255, 0, 0];
const HA_RED = "#ff0000";

class LitStub {
  updated() {}
  requestUpdate() { this.requests = (this.requests || 0) + 1; }
}
const styled = (values) => ({
  values,
  style: { getPropertyValue: (p) => values[p] ?? "", setProperty: (p, v) => { values[p] = v; } },
});
const shadow = (node) => ({ querySelector: () => node, querySelectorAll: () => [] });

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

test("recolours XY tile validating HA rgb_color rule and writing unified sRGB", () => {
  const { Tile } = freshPage();
  const r = recolour();
  r.enable();
  const haRgb = [255, 161, 40];
  const node = styled({ "--tile-color": toHex(haRgb) });
  const el = Object.assign(new Tile(), {
    _config: { entity: "light.xy" },
    hass: { states: { "light.xy": { attributes: { color_mode: "xy", xy_color: [0.5610, 0.4042], rgb_color: haRgb } } } },
    shadowRoot: shadow(node),
  });
  el.updated();
  equal(node.values["--tile-color"], toHex(T.shownColour([255, 119, 0])), "writes sRGB XY shownColour");
  check(!r.status().backedOff, "does not back off");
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

test("a slider defined late re-renders at once", async () => {
  const { Slider } = freshPage({ late: true });
  recolour().enable();
  const { el } = slider(Slider, { "--control-slider-color": HA_RED });
  onPage = [el];
  customElements.define(SLIDER, Slider);
  await flush();
  check(el.requests === 1, `requestUpdate called ${el.requests ?? 0} times`);
});

// ---- Shared settings and the setup -------------------------------------------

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

test("checkRooms reloads on rename, added room, and config_revision increment", async () => {
  let asked = 0;
  const zone = { zone_id: 1, light_entity_id: "light.living", lamps: [{ entity_id: "light.a" }], plugs: [{ entity_id: "switch.plug_a" }] };
  const hass = (name, plugName = "Plug A") => ({
    states: {
      "light.living": { attributes: { friendly_name: name } },
      "switch.plug_a": { attributes: { friendly_name: plugName } },
    },
    callWS: async () => { asked++; return { zones: [zone] }; },
  });
  T.shared.data = null;
  await T.loadSetup(hass("Living"), true);
  const card = { changed: 0, _sharedChanged() { this.changed++; } };
  T.shared.cards.add(card);
  try {
    T.checkRooms(hass("Living"));
    await flush();
    check(asked === 1 && card.changed === 0, "no reload when unchanged");
    T.checkRooms(hass("Lounge"));
    await flush();
    check(asked === 2 && card.changed === 1, `renamed: asked ${asked}, changed ${card.changed}`);
    T.checkRooms(hass("Lounge", "Desk Plug"));
    await flush();
    check(asked === 3 && card.changed === 2, `plug renamed: asked ${asked}, changed ${card.changed}`);
    T.shared.data = { zone_scenes: { 1: [], 2: [] }, config_revision: 10 };
    T.checkRooms(hass("Lounge", "Desk Plug"));
    await flush();
    check(asked === 4 && card.changed === 3, "new room reloads and baselines config_revision");
    T.shared.data = { zone_scenes: { 1: [], 2: [] }, config_revision: 10 };
    T.checkRooms(hass("Lounge", "Desk Plug"));
    await flush();
    check(asked === 4 && card.changed === 3, "same config_revision does not refetch");
    T.shared.data = { zone_scenes: { 1: [], 2: [] }, config_revision: 11 };
    T.checkRooms(hass("Lounge", "Desk Plug"));
    await flush();
    check(asked === 5 && card.changed === 4, "incremented config_revision refetches once");
  } finally {
    T.shared.cards.delete(card);
    T.shared.data = null;
  }
});

// ---- Overview Lights redirect ------------------------------------------------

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
    win, loc, hist, makeEvent: (type, detail) => ({ type, detail }),
  });

  check(redirect.enable("//evil.example") === false, "rejects protocol-relative target");
  check(redirect.enable("/\\evil.example") === false, "rejects backslash target");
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

// ---- Desktop scroll buttons --------------------------------------------------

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
      scrollWidth: 300, clientWidth: 300, scrollLeft: 0, _glide: 42,
      addEventListener() {}, scrollTo({ left }) { this.scrollLeft = left; },
    };
    const { nav, prev, next, sync } = T.attachScrollButtons(el, slot, "Scenes");
    check(nav.hidden === true && prev.disabled === true && next.disabled === true, "hidden and disabled when content fits");
    el.scrollWidth = 900;
    sync();
    check(nav.hidden === false && prev.disabled === true && next.disabled === false, "shown when overflowing");
    next.click();
    equal([cancelled, el.scrollLeft], [[42], 240], "cancels glide and scrolls forward");
    check(prev.disabled === false && next.disabled === false, "both enabled mid-strip");
    next.click(); next.click();
    equal(el.scrollLeft, 600, "clamps at right edge");
    check(next.disabled === true && prev.disabled === false, "right disabled at end");
    prev.click(); prev.click(); prev.click();
    equal(el.scrollLeft, 0, "clamps at left edge");
    check(prev.disabled === true && next.disabled === false, "left disabled at start");
    el.scrollWidth = 300;
    sync();
    check(nav.hidden === true, "hides again when no longer overflowing");
  } finally {
    document.createElement = prevCreate;
    globalThis.cancelAnimationFrame = prevCancel;
  }
});

// ---- Scene order and drag-to-reorder -----------------------------------------

test("sceneOrder orders saved keys, appends unseen keys, drops missing keys, and omits hidden", () => {
  const result = T.sceneOrder(["bright", "relax", "read", "candle"], { order: ["read", "gone", "bright"], hidden: ["relax"] });
  equal(result, { order: ["read", "bright", "relax", "candle"] }, "normalized order");
  const fallback = T.sceneOrder(["candle", "relax", "natural_light"], null);
  equal(fallback, { order: ["natural_light", "relax", "candle"] }, "default order");
});

test("sortable handles touch hold delay, swipe cancel, buttons, duplicate pointerdown, and drop gating", () => {
  const prevSetTimeout = globalThis.setTimeout;
  const prevClearTimeout = globalThis.clearTimeout;
  const prevRAF = globalThis.requestAnimationFrame;
  const prevCAF = globalThis.cancelAnimationFrame;
  let nextTimer = 1;
  const timers = new Map();
  globalThis.setTimeout = (fn, ms) => { const id = nextTimer++; timers.set(id, { fn, ms }); return id; };
  globalThis.clearTimeout = (id) => timers.delete(id);
  globalThis.requestAnimationFrame = () => 1;
  globalThis.cancelAnimationFrame = () => {};

  try {
    const listHandlers = {};
    const order = [];
    const movedCalls = [];
    const makeItem = (id) => {
      const classes = new Set();
      const item = {
        dataset: { id },
        style: {},
        classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c) },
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
    const a = makeItem("a");
    const b = makeItem("b");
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

    fire("pointerdown", { button: 0, pointerId: 1, pointerType: "touch", clientX: 20, clientY: 20, target: a });
    check(timers.size === 1 && [...timers.values()][0].ms === 250 && !sorter.isDragging(), "touch schedules 250 ms hold");
    fire("pointermove", { pointerId: 1, clientX: 40, clientY: 20 });
    check(timers.size === 0 && !sorter.isDragging(), "swipe cancels hold timer");
    fire("pointerup", { pointerId: 1 });
    equal(movedCalls, [], "cancelled swipe does not fire moved");

    fire("pointerdown", { button: 0, pointerId: 2, pointerType: "touch", clientX: 20, clientY: 20, target: a });
    [...timers.values()][0].fn();
    check(sorter.isDragging() && a.classList.contains("dragging"), "hold timer picks up item");
    // B18: second pointerdown while dragging is ignored.
    fire("pointerdown", { button: 0, pointerId: 9, pointerType: "mouse", clientX: 120, clientY: 20, target: b });
    fire("pointermove", { pointerId: 9, clientX: 20, clientY: 20 });
    fire("pointermove", { pointerId: 2, clientX: 140, clientY: 20 });
    equal(order.map((el) => el.dataset.id), ["b", "a"], "original pointer drags across sibling; second pointer ignored");
    fire("pointerup", { pointerId: 2 });
    check(!sorter.isDragging() && !a.classList.contains("dragging"), "drop clears dragging");
    equal(movedCalls, [["b", "a"]], "drop fires moved when order changed");

    fire("pointerdown", { button: 0, pointerId: 3, pointerType: "touch", clientX: 20, clientY: 20, target: b });
    [...timers.values()][0].fn();
    fire("pointerup", { pointerId: 3 });
    equal(movedCalls, [["b", "a"]], "unchanged drop does not fire moved");

    const btn = { _parent: b, closest: (sel) => (sel === "button" ? btn : null) };
    fire("pointerdown", { button: 0, pointerId: 4, pointerType: "touch", clientX: 20, clientY: 20, target: btn });
    check(timers.size === 0 && !sorter.isDragging(), "button press does not schedule drag");
  } finally {
    globalThis.setTimeout = prevSetTimeout;
    globalThis.clearTimeout = prevClearTimeout;
    globalThis.requestAnimationFrame = prevRAF;
    globalThis.cancelAnimationFrame = prevCAF;
  }
});

// ---- Strategy dependencies ---------------------------------------------------

// ---- Dynamic 12-step speed, library grouping & unified SceneEditor -----------

test("effectStops keeps raw candle stops and gradients customized prism", () => {
  const { stops } = T.effectStops({ kind: "effect", key: "candle", rgb_colors: [[255, 120, 20]] });
  const look = T.sceneLook(stops, { raw: true });
  for (const stop of stops) check(look["--swatch"].includes(`rgb(${stop})`), `stop ${stop} changed`);

  const defaultRainbow = T.effectStops({
    kind: "effect", source: "builtin", base: "prism", preset: 1, key: "prism",
    rgb_colors: [[255, 0, 0]], xy_colors: [[0.2116, 0.0759]],
  });
  equal(defaultRainbow.stops, [[116, 86, 255], [255, 78, 176], [255, 192, 74], [52, 220, 214]], "default prism rainbow");

  for (const [label, extra] of [
    ["flagged", { customized: true, xy_colors: [[0.2116, 0.0759]] }],
    ["shifted", { xy_colors: [[0.64, 0.33]] }],
    ["white", { color_temperature: { kelvin: 3000, brightness: 100 } }],
  ]) {
    const res = T.effectStops({ kind: "effect", source: "builtin", base: "prism", preset: 1, key: "prism", rgb_colors: [[255, 0, 0]], ...extra });
    check(res.stops.length === 3, `${label} prism uses 3-stop gradient`);
    if (label === "white") check(res.white === true, "kelvin prism marked white");
  }
});

test("Hue 12-step dynamic speed helpers and off-step preservation in SceneEditor", () => {
  equal([T.nearestDynamicSpeedStep(0.6269841), T.nearestDynamicSpeedStep(0.3730158), T.nearestDynamicSpeedStep(0.8809523)], [8, 1, 12], "nearest steps");
  equal([T.dynamicSpeedFromStep(0), T.dynamicSpeedFromStep(15), T.dynamicSpeedFromStep(4)], [0.3730158, 0.8809523, 0.5], "step clamping");

  for (const offStep of [0.0515873, 0.5833333, 0.6111111, 0.6904761]) {
    const scene = {
      key: "off", source: "builtin", kind: "palette", name: "Off-step",
      rgb_colors: [[255, 80, 40], [40, 120, 255]], brightness: [80, 80], speed: offStep,
    };
    const editor = renderEditor(new T.SceneEditor({}, { zone_id: "9" }, scene, null, null, { mode: "add" }));
    let previewCalls = 0;
    editor.queuePreview = () => { previewCalls++; };
    let saved = null;
    editor.send = (msg) => (saved = msg);
    editor.save();
    equal([saved.type, saved.speed], ["scenic_zha/save_zone_scene", offStep], `preserves off-step speed ${offStep}`);

    const slider = findAll(editor.body, (n) => n.type === "range" && n.ariaLabel === "Speed")[0];
    equal([slider.min, slider.max, slider.step], [1, 12, 1], "speed slider bounds");
    slider.oninput({ target: { value: "10" } });
    equal(previewCalls, 0, "dynamic speed slider does not trigger preview");
    editor.save();
    equal(saved.speed, T.DYNAMIC_SPEED_STEPS[9], "moving slider snaps to step 10");
  }
});

test("SceneEditor orders Brightness above Speed, labels dynamic Colour N, and renders 12-step speed sliders", async () => {
  await withDomMocks(async () => {
    const dynScene = {
      key: "festive_fun", source: "builtin", kind: "palette", name: "Festive fun",
      rgb_colors: [[63, 79, 255], [255, 94, 71]], brightness: [35, 80], speed: T.DEFAULT_SPEED,
    };
    const dynEd = renderEditor(new T.SceneEditor({}, { zone_id: "9" }, dynScene, null, null, { mode: "add" }));
    let dynPreviews = 0;
    dynEd.queuePreview = () => { dynPreviews++; };
    let dynSaved = null;
    dynEd.send = (msg) => (dynSaved = msg);

    const stopWraps = findAll(dynEd.body, (n) => n.className === "stop-wrap");
    const briInput = findAll(dynEd.body, (n) => n.type === "range" && n.ariaLabel === "Brightness of colour 1")[0];
    const briWrap = findAll(dynEd.body, (n) => n.className === "rng" && n.children.includes(briInput))[0];
    const briRow = findAll(dynEd.body, (n) => n.localName === "label" && n.children.includes(briWrap))[0];
    const briReadout = findAll(briRow, (n) => n.className === "val-lbl")[0];
    const briLabelWrap = findAll(briRow, (n) => n.className === "r-lbl")[0];
    const briSub = findAll(briLabelWrap, (n) => n.className === "r-sub")[0];
    equal([briLabelWrap.children[0].textContent, briSub.textContent], ["Brightness", "Colour 1"], "dynamic Brightness stacked label");
    check(Math.abs(Number(briWrap.style.getPropertyValue("--frac")) - 34 / 99) < 1e-6, "initial colour 1 brightness --frac");

    const speedWrap = findAll(dynEd.body, (n) => n.className === "rng stepped")[0];
    check(Boolean(speedWrap), "dynamic Speed uses stepped slider wrapper");
    const speedRow = findAll(dynEd.body, (n) => n.localName === "label" && n.children.includes(speedWrap))[0];
    const dynRows = findAll(dynEd.body, (n) => n.localName === "label");
    check(dynRows.indexOf(briRow) >= 0 && dynRows.indexOf(briRow) < dynRows.indexOf(speedRow), "dynamic Brightness appears above Speed");

    stopWraps[1].dispatchEvent({ type: "click" });
    equal([briInput.value, briReadout.textContent, briSub.textContent], [80, "80%", "Colour 2"], "switching to stop 2 updates brightness value, readout, and sub-label");
    check(Math.abs(Number(briWrap.style.getPropertyValue("--frac")) - 79 / 99) < 1e-6, "switching to stop 2 updates brightness --frac");

    const ticks = findAll(speedWrap, (n) => n.className === "rng-tick");
    equal(ticks.map((t) => t.getAttribute("data-step")), ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12"], "renders 12 step ticks");
    equal(ticks.map((t) => t.getAttribute("data-passed")), ["true", "true", "true", "true", "true", "true", "true", "false", "false", "false", "false", "false"], "initial passed ticks for step 8");
    equal(ticks.map((t) => t.getAttribute("data-current")), ["false", "false", "false", "false", "false", "false", "false", "true", "false", "false", "false", "false"], "initial current tick for step 8");
    check(Math.abs(Number(speedWrap.style.getPropertyValue("--frac")) - 7 / 11) < 1e-6, "initial dynamic Speed --frac");
    const speedReadout = findAll(speedRow, (n) => n.className === "val-lbl")[0];
    equal(speedReadout.textContent, "8 / 12", "initial dynamic Speed readout");

    const speedInput = findAll(speedWrap, (n) => n.type === "range" && n.ariaLabel === "Speed")[0];
    speedInput.oninput({ target: { value: "10" } });
    equal(speedReadout.textContent, "10 / 12", "updated dynamic Speed readout");
    equal(ticks[8].getAttribute("data-passed"), "true", "step 9 marked passed");
    equal(ticks[9].getAttribute("data-current"), "true", "step 10 marked current");
    equal(ticks[7].getAttribute("data-current"), "false", "step 8 no longer current");
    check(Math.abs(Number(speedWrap.style.getPropertyValue("--frac")) - 9 / 11) < 1e-6, "updated dynamic Speed --frac");
    equal(dynPreviews, 0, "dynamic Speed change never queues preview");
    dynEd.save();
    equal(dynSaved.speed, T.DYNAMIC_SPEED_STEPS[9], "saves exact Hue step 10 speed");

    equal(T.EFFECT_SPEED_STEPS, 12, "effect speed uses 12 discrete steps");
    const allSteps = Array.from({ length: 12 }, (_, i) => String(i + 1));
    const fxCases = [
      [{ key: "glisten", kind: "effect", source: "builtin", base: "glisten", preset: 1, chip_name: "Default", name: "Glisten", brightness: [64], speed: 0.5, default_speed: 0.5, min_speed: 0, max_speed: 1 }, 6, 9, 42],
      [{ key: "underwater", kind: "effect", source: "builtin", base: "underwater", preset: 1, chip_name: "Blue", name: "Underwater", rgb_colors: [[0, 120, 255]], brightness: [100], speed: 0.5, default_speed: 0.5, min_speed: 0.1984, max_speed: 0.5 }, 12, 5, 70],
    ];
    for (const [fxScene, expectedStep, nextStep, nextBri] of fxCases) {
      const fxEd = new T.SceneEditor({}, { zone_id: "fx" }, { ...fxScene, presets: [fxScene] }, null, null, { mode: "add", library: [fxScene] });
      Object.assign(fxEd, { hasColor: true, hasCt: true, ctMin: 2000, ctMax: 6500, hasLights: true });
      fxEd._initEffect();
      renderEditor(fxEd);
      let fxPreviews = 0;
      fxEd.queuePreview = () => { fxPreviews++; };

      const fxBriInput = findAll(fxEd.body, (n) => n.type === "range" && n.ariaLabel === "Brightness")[0];
      const fxBriWrap = findAll(fxEd.body, (n) => n.className === "rng" && n.children.includes(fxBriInput))[0];
      const fxBriRow = findAll(fxEd.body, (n) => n.localName === "label" && n.children.includes(fxBriWrap))[0];
      const fxBriReadout = findAll(fxBriRow, (n) => n.className === "val-lbl")[0];
      equal([fxBriInput.min, fxBriInput.max, fxBriInput.step], [1, 100, 1], `${fxScene.key} effect Brightness bounds`);
      equal(findAll(fxBriWrap, (n) => n.className === "rng-tick").length, 0, `${fxScene.key} effect Brightness has no ticks`);
      equal(fxBriReadout.textContent, `${fxScene.brightness[0]}%`, `${fxScene.key} initial effect Brightness readout`);

      const fxWrap = findAll(fxEd.body, (n) => n.className === "rng stepped")[0];
      check(Boolean(fxWrap), `${fxScene.key} effect Speed uses stepped slider wrapper`);
      const fxRow = findAll(fxEd.body, (n) => n.localName === "label" && n.children.includes(fxWrap))[0];
      const fxRows = findAll(fxEd.body, (n) => n.localName === "label");
      check(fxRows.indexOf(fxBriRow) >= 0 && fxRows.indexOf(fxBriRow) < fxRows.indexOf(fxRow), `${fxScene.key} effect Brightness appears above Speed`);

      fxBriInput.oninput({ target: { value: String(nextBri) } });
      equal([fxBriReadout.textContent, fxEd.f.bri, fxEd.previewMessage().brightness, fxPreviews], [`${nextBri}%`, nextBri, nextBri, 1], `${fxScene.key} effect Brightness update`);
      check(Math.abs(Number(fxBriWrap.style.getPropertyValue("--frac")) - (nextBri - 1) / 99) < 1e-6, `${fxScene.key} effect Brightness --frac`);

      const fxTicks = findAll(fxWrap, (n) => n.className === "rng-tick");
      equal(fxTicks.map((t) => t.getAttribute("data-step")), allSteps, `${fxScene.key} renders 12 effect step ticks`);
      equal(fxTicks.map((t) => t.getAttribute("data-passed")), allSteps.map((_, i) => String(i < expectedStep - 1)), `${fxScene.key} initial passed ticks`);
      equal(fxTicks.map((t) => t.getAttribute("data-current")), allSteps.map((_, i) => String(i === expectedStep - 1)), `${fxScene.key} initial current tick`);
      check(Math.abs(Number(fxWrap.style.getPropertyValue("--frac")) - (expectedStep - 1) / 11) < 1e-6, `${fxScene.key} initial effect Speed --frac`);
      const fxInput = findAll(fxWrap, (n) => n.type === "range" && n.ariaLabel === "Speed")[0];
      equal([fxInput.min, fxInput.max, fxInput.step], [1, 12, 1], `${fxScene.key} effect Speed bounds`);
      const fxReadout = findAll(fxRow, (n) => n.className === "val-lbl")[0];
      equal(fxReadout.textContent, `${expectedStep} / 12`, `${fxScene.key} initial effect Speed readout`);

      fxInput.oninput({ target: { value: String(nextStep) } });
      const expectedSpeed = T.effectSpeedFromStep(nextStep, fxEd.range());
      equal([fxReadout.textContent, fxEd.f.speed, fxPreviews], [`${nextStep} / 12`, expectedSpeed, 2], `${fxScene.key} effect Speed update`);
      equal(fxTicks[nextStep - 1].getAttribute("data-current"), "true", `${fxScene.key} step ${nextStep} marked current`);
      check(Math.abs(Number(fxWrap.style.getPropertyValue("--frac")) - (nextStep - 1) / 11) < 1e-6, `${fxScene.key} effect Speed --frac`);

      fxInput.oninput({ target: { value: String(expectedStep) } });
      equal([fxReadout.textContent, fxEd.f.speed, fxPreviews], [`${expectedStep} / 12`, 0.5, 3], `${fxScene.key} moving back restores default_speed`);
    }

    for (const [min, max, def] of [[0, 1, 0.5], [0.1984, 0.5, 0.5], [0.25, 0.6151, 0.5], [0.3889, 0.5794, 0.5]]) {
      const range = { min, max, def };
      const vals = [];
      for (let s = 1; s <= 12; s++) {
        const v = T.effectSpeedFromStep(s, range);
        vals.push(v);
        equal(T.nearestEffectSpeedStep(v, range), s, `round-trip step ${s} for [${min}, ${max}]`);
        if (s > 1) check(v > vals[s - 2], `step ${s} strictly increases for [${min}, ${max}]`);
      }
      equal([vals[0], vals[11]], [min, max], `endpoints match [${min}, ${max}]`);
    }
  });
});

test("LightPickerSheet._syncEffects renders 12-step Effect speed slider and sends step updates", async () => {
  await withDomMocks(async () => {
    const cases = [
      [{ key: "candle", base: "candle", preset: 1, chip_name: "Default", name: "Candle", brightness: [26], default_speed: 0.5, min_speed: 0, max_speed: 1 }, "6 / 12", 9],
      [{ key: "underwater", base: "underwater", preset: 1, chip_name: "Blue", name: "Underwater", brightness: [100], default_speed: 0.5, min_speed: 0.1984, max_speed: 0.5 }, "12 / 12", 4],
    ];
    for (const [baseScene, expectedInitial, nextStep] of cases) {
      const ctlCalls = [];
      const mockHass = { states: { "light.fx": { state: "on", attributes: { supported_color_modes: ["xy"] } } } };
      const picker = new T.LightPickerSheet(
        mockHass,
        { zone_id: "z1", lamps: [{ entity_id: "light.fx", kind: "color", hue_effects: true }] },
        { entity_id: "light.fx", kind: "color", hue_effects: true },
      );
      picker._caps = T.lampCapabilities(picker.lamp, mockHass.states["light.fx"], picker.zone);
      picker._basesByKey = new Map([[baseScene.base, baseScene]]);
      picker._presetsByBase = new Map([[baseScene.base, [baseScene]]]);
      picker._libraryLoaded = true;
      picker._fxSpeedCtl = {
        dragging: false,
        input: (d) => ctlCalls.push(["input", d.speed]),
        commit: (d, opts) => ctlCalls.push(["commit", d.speed, opts]),
      };
      picker._sync = () => {};

      const fxGrid = makeDomNode("div");
      const fxCtl = makeDomNode("div");
      picker._syncEffects(picker._caps, baseScene.base, false, fxGrid, fxCtl);

      const wrap = findAll(fxCtl, (n) => n.className === "rng stepped")[0];
      check(Boolean(wrap), `${baseScene.base} uses stepped slider wrapper in LightPickerSheet`);
      equal(findAll(wrap, (n) => n.className === "rng-tick").length, 12, `${baseScene.base} renders 12 ticks`);
      const input = findAll(wrap, (n) => n.type === "range" && n.ariaLabel === "Effect speed")[0];
      equal([input.min, input.max, input.step, input.getAttribute("aria-label")], [1, 12, 1, "Effect speed"], `${baseScene.base} slider bounds and aria-label`);
      const rowEl = findAll(fxCtl, (n) => n.className === "lp-fx-row")[0];
      const readout = findAll(rowEl, (n) => n.className === "lp-pct")[0];
      equal(readout.textContent, expectedInitial, `${baseScene.base} initial readout`);

      const range = T.effectSpeedRange(baseScene);
      const expectedSpeed = T.effectSpeedFromStep(nextStep, range);
      input.oninput({ target: { value: String(nextStep) } });
      equal([readout.textContent, picker._fxDraft.speed, picker._fxSpeedTouched], [`${nextStep} / 12`, expectedSpeed, true], `${baseScene.base} oninput updates draft and readout`);
      equal(ctlCalls[0], ["input", expectedSpeed], `${baseScene.base} oninput calls _fxSpeedCtl.input`);
      input.onchange({ target: { value: String(nextStep) } });
      equal(ctlCalls[1], ["commit", expectedSpeed, { hold: false }], `${baseScene.base} onchange calls _fxSpeedCtl.commit`);
    }
  });
});

test("LightPickerSheet switches active effects directly without Stop, tracks pending state, and rolls back on failure", async () => {
  await withDomMocks(async () => {
    const prevSharedData = T.shared.data;
    const candle = { key: "candle", base: "candle", preset: 1, chip_name: "Default", name: "Candle", brightness: [26], default_speed: 0.5, min_speed: 0, max_speed: 1 };
    const underwater1 = { key: "underwater", base: "underwater", preset: 1, chip_name: "Blue", name: "Underwater", rgb_colors: [[0, 120, 255]], brightness: [100], default_speed: 0.5, min_speed: 0.1984, max_speed: 0.5 };
    const underwater2 = { key: "underwater:2", base: "underwater", preset: 2, chip_name: "Lagoon", name: "Underwater · Lagoon", rgb_colors: [[0, 200, 180]], brightness: [100], default_speed: 0.5, min_speed: 0.1984, max_speed: 0.5 };
    const fire = { key: "fire", base: "fire", preset: 1, chip_name: "Default", name: "Fireplace", brightness: [80], default_speed: 0.5, min_speed: 0, max_speed: 1 };

    const wsCalls = [];
    const deferred = [];
    const mockHass = {
      states: { "light.fx": { state: "on", attributes: { supported_color_modes: ["xy"], brightness: 164 } } },
      callWS: (msg) => {
        wsCalls.push(msg);
        return new Promise((resolve, reject) => deferred.push({ msg, resolve, reject }));
      },
      callService: async () => {},
    };
    const flush = () => new Promise((r) => setTimeout(r, 0));

    T.shared.data = { ...(prevSharedData || {}), lamp_effects: { "light.fx": "candle" } };
    const lamp = { entity_id: "light.fx", kind: "color", hue_effects: true };
    const picker = new T.LightPickerSheet(mockHass, { zone_id: "z1", lamps: [lamp] }, lamp);
    picker._caps = T.lampCapabilities(lamp, mockHass.states["light.fx"], picker.zone);
    picker._basesByKey = new Map([["candle", candle], ["underwater", underwater1], ["fire", fire]]);
    picker._presetsByBase = new Map([["candle", [candle]], ["underwater", [underwater1, underwater2]], ["fire", [fire]]]);
    picker._libraryLoaded = true;
    picker._tab = "effects";
    picker._buildDom();

    const fxBtn = (base) => findAll(picker._el.fxGrid, (n) => n.className === "lp-fx-btn" && n.dataset.base === base)[0];
    const spdReadout = () => findAll(picker._el.fxCtl, (n) => n.className === "lp-pct")[0]?.textContent;
    const stopBtn = () => findAll(picker._el.fxCtl, (n) => n.className === "lp-fx-stop")[0];

    try {
      picker._sync();
      equal([fxBtn("candle").getAttribute("aria-pressed"), fxBtn("underwater").getAttribute("aria-pressed"), spdReadout()], ["true", "false", "6 / 12"], "initial active effect is Candle");

      // 1. Direct switch Candle -> Underwater while Candle is still active in shared.data
      fxBtn("underwater").click();
      equal(wsCalls.at(-1).base, "underwater", "sends set_lamp_effect with underwater directly");
      equal([fxBtn("underwater").getAttribute("aria-pressed"), fxBtn("candle").getAttribute("aria-pressed"), spdReadout()], ["true", "false", "12 / 12"], "optimistically selects Underwater");
      check(picker._el.subEl.textContent.includes("Underwater"), "subtitle updates optimistically to Underwater");

      picker._sync();
      equal([fxBtn("underwater").getAttribute("aria-pressed"), fxBtn("candle").getAttribute("aria-pressed"), spdReadout()], ["true", "false", "12 / 12"], "survives intermediate _sync with stale Candle server state");

      // 2. Server catch-up clears _pendingEffect
      deferred[0].resolve(null);
      T.shared.data.lamp_effects["light.fx"] = "underwater";
      picker._sync();
      equal(picker._pendingEffect, null, "clears _pendingEffect once server catches up to Underwater");
      equal(fxBtn("underwater").getAttribute("aria-pressed"), "true", "Underwater remains active after catch-up");

      // 3. Rejection rolls back to Underwater
      fxBtn("fire").click();
      equal([wsCalls.at(-1).base, fxBtn("fire").getAttribute("aria-pressed"), fxBtn("underwater").getAttribute("aria-pressed")], ["fire", "true", "false"], "optimistically selects Fire");
      deferred[1].reject(new Error("boom"));
      await flush();
      equal(picker._pendingEffect, null, "clears _pendingEffect on rejection");
      equal([fxBtn("underwater").getAttribute("aria-pressed"), fxBtn("fire").getAttribute("aria-pressed"), spdReadout()], ["true", "false", "12 / 12"], "rolls back to Underwater on rejection");
      check(picker._el.subEl.textContent.includes("Underwater"), "subtitle rolls back to Underwater");

      // 4. Superseded switch ignores stale rejection and intermediate server push
      fxBtn("candle").click();
      const staleCandle = deferred[2];
      fxBtn("fire").click();
      const latestFire = deferred[3];
      equal([wsCalls[2].base, wsCalls[3].base, fxBtn("fire").getAttribute("aria-pressed")], ["candle", "fire", "true"], "latest switch wins immediately");
      staleCandle.reject(new Error("stale"));
      await flush();
      equal([fxBtn("fire").getAttribute("aria-pressed"), picker._pendingEffect?.base], ["true", "fire"], "stale rejection leaves pending Fire intact");
      T.shared.data.lamp_effects["light.fx"] = "candle";
      picker._sync();
      equal([fxBtn("fire").getAttribute("aria-pressed"), picker._pendingEffect?.base], ["true", "fire"], "intermediate Candle push leaves pending Fire intact");
      latestFire.resolve(null);
      T.shared.data.lamp_effects["light.fx"] = "fire";
      picker._sync();
      equal([picker._pendingEffect, fxBtn("fire").getAttribute("aria-pressed")], [null, "true"], "clears _pendingEffect when Fire lands");

      // 5. Direct Stop effect hides optimistically, rolls back on rejection, clears on server removal
      stopBtn().click();
      equal([wsCalls.at(-1).base, fxBtn("fire").getAttribute("aria-pressed"), stopBtn()], [null, "false", undefined], "optimistically stops Fire and hides Stop effect");
      deferred[4].reject(new Error("stop failed"));
      await flush();
      equal([picker._pendingEffect, fxBtn("fire").getAttribute("aria-pressed"), Boolean(stopBtn())], [null, "true", true], "rolls back to Fire when stop fails");

      stopBtn().click();
      equal([wsCalls.at(-1).base, stopBtn()], [null, undefined], "sends stop again");
      deferred[5].resolve(null);
      delete T.shared.data.lamp_effects["light.fx"];
      picker._sync();
      equal([picker._pendingEffect, fxBtn("fire").getAttribute("aria-pressed"), stopBtn()], [null, "false", undefined], "clears _pendingEffect when server removes effect");

      // 6. Pending throttled speed drag on Candle is cancelled before direct switch to Underwater
      T.shared.data.lamp_effects["light.fx"] = "candle";
      picker._sync();
      const countBefore = wsCalls.length;
      picker._fxSpeedCtl.input({ ...candle, speed: 0.9 });
      fxBtn("underwater").click();
      deferred[6].resolve(null);
      await new Promise((r) => setTimeout(r, 200));
      equal(wsCalls.slice(countBefore).map((m) => m.base), ["underwater"], "cancels pending Candle speed throttle on switch");
    } finally {
      picker._cleanup();
      if (prevSharedData === undefined) delete T.shared.data;
      else T.shared.data = prevSharedData;
    }
  });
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

  check(T.matchesSubCategory(grouped[0], "dynamic", "Cozy") === true, "multi-category Cozy");
  check(T.matchesSubCategory(grouped[0], "dynamic", "Relax") === true, "multi-category Relax");
  check(T.matchesSubCategory(grouped[1], "dynamic", "__custom__") === true, "custom dynamic");
  check(T.matchesSubCategory(grouped[0], "dynamic", "__custom__") === false, "builtin not custom");

  check(T.matchesLibrarySearch(grouped[0], "relax", effectCats) === true, "search matches second category");
  check(T.matchesLibrarySearch(candleRow, "flames", effectCats) === true, "search matches effect category name");
  check(T.matchesLibrarySearch(candleRow, "orange", effectCats) === true, "search matches preset chip name");
  check(T.matchesLibrarySearch(grouped[1], "custom dynamic", effectCats) === true, "search matches custom dynamic synonym");
});

test("SceneEditor handles CT-only rooms, Nightlight dual-mode, built-in effect presets, and add/edit dispatch", async () => {
  const prevZones = T.shared.data;
  await withDomMocks(async () => {
    const nightlight = {
      key: "nightlight", source: "builtin", kind: "standard", name: "Nightlight",
      rgb_colors: [[255, 161, 40]], xy_colors: [[0.561, 0.4042]], brightness: [10],
      color_temperature: { kelvin: 2000, brightness: 10 },
    };
    const nlEdit = new T.SceneEditor({}, { zone_id: "nl" }, nightlight, null, null, { mode: "edit" });
    Object.assign(nlEdit, { hasColor: true, hasCt: true, ctMin: 1000, ctMax: 20000 });
    renderEditor(nlEdit);
    let saved = null;
    nlEdit.send = (msg) => (saved = msg);
    nlEdit.save();
    equal(saved.type, "scenic_zha/save_zone_scene", "nightlight uses save_zone_scene");
    equal(saved.colors[0].xy, [0.561, 0.4042], "untouched nightlight preserves xy");
    equal(saved.color_temperature, { kelvin: 2000, brightness: 10 }, "untouched nightlight preserves ct");

    const nlRanges = findAll(nlEdit.body, (n) => n.type === "range");
    nlRanges[0].oninput({ target: { value: "25" } });
    nlEdit.save();
    equal([saved.colors[0].xy, saved.color_temperature], [[0.561, 0.4042], { kelvin: 2000, brightness: 25 }], "brightness keeps xy, updates ct bri");

    nlRanges[1].oninput({ target: { value: "1000" } });
    nlEdit.save();
    check(!("xy" in saved.colors[0]), "white slider clears xy");
    equal(saved.color_temperature, { kelvin: 1000, brightness: 25 }, "white slider updates kelvin");

    const ctEditor = new T.SceneEditor({}, { zone_id: "ct" }, nightlight, null, null, { mode: "add" });
    Object.assign(ctEditor, { hasColor: false, hasCt: true, ctMin: 2000, ctMax: 6500 });
    renderEditor(ctEditor);
    equal(findAll(ctEditor.body, (n) => n.type === "color").length, 0, "CT-only hides color picker");
    findAll(ctEditor.body, (n) => n.type === "range")[1].oninput({ target: { value: "4000" } });
    ctEditor.send = (msg) => (saved = msg);
    ctEditor.save();
    equal([saved.color_temperature, ctEditor.title, ctEditor.saveLabel], [{ kelvin: 4000, brightness: 10 }, "Add Nightlight", "Add"], "CT-only add works");

    const candlePresets = [
      { key: "candle", kind: "effect", source: "builtin", base: "candle", preset: 1, chip_name: "Default", name: "Candle", rgb_colors: [[255, 160, 40]], xy_colors: [[0.49, 0.41]], brightness: [26], speed: 0.5, min_speed: 0, max_speed: 1 },
      { key: "candle:2", kind: "effect", source: "builtin", base: "candle", preset: 2, chip_name: "Orange", name: "Candle · Orange", rgb_colors: [[255, 120, 20]], xy_colors: [[0.58, 0.39]], brightness: [26], speed: 0.5, min_speed: 0, max_speed: 1 },
      { key: "candle:3", kind: "effect", source: "builtin", base: "candle", preset: 3, chip_name: "Warm White", name: "Candle · Warm White", rgb_colors: [[255, 200, 120]], color_temperature: { kelvin: 2200, brightness: 26 }, brightness: [26], speed: 0.5, min_speed: 0, max_speed: 1 },
    ];
    const fxEditor = new T.SceneEditor({}, { zone_id: "ct" }, { ...candlePresets[0], presets: candlePresets }, null, null, { mode: "edit", library: candlePresets });
    Object.assign(fxEditor, { hasColor: false, hasCt: true, ctMin: 2000, ctMax: 6500, hasLights: true });
    fxEditor._initEffect();
    renderEditor(fxEditor);
    equal(findAll(fxEditor.body, (n) => n.localName === "select").length, 0, "base select hidden on built-in effect");
    const chips = findAll(fxEditor.body, (n) => n.className === "chip");
    equal(chips.map((c) => c.textContent), ["Default", "Warm White"], "CT-only keeps Candle preset 1 + CT chip");
    equal([fxEditor.fx.white, fxEditor.fx.xy, fxEditor.fx.rgb], [false, [0.49, 0.41], null], "CT-only Candle Default keeps base xy");
    equal([chips[0].getAttribute("aria-pressed"), chips[1].getAttribute("aria-pressed")], ["true", "false"], "chip aria-pressed");
    fxEditor.send = (msg) => (saved = msg);
    fxEditor.save();
    equal([saved.type, saved.xy, saved.apply], ["scenic_zha/save_zone_scene", [0.49, 0.41], false], "effect edit sends base xy");
    equal("kelvin" in saved || "rgb" in saved, false, "CT-only Candle Default omits kelvin/rgb");
    fxEditor.queuePreview = () => {};
    chips[1].onclick();
    equal([fxEditor.fx.white, fxEditor.fx.kelvin], [true, 2200], "Warm White chip switches to 2200 K");
    fxEditor.save();
    equal(saved.kelvin, 2200, "Warm White effect save sends kelvin");

    const smart = {
      key: "natural_light", source: "builtin", kind: "smart", name: "Natural light", transition: 60,
      slots: [{ kind: "time", scene_key: "energize", hour: 7, minute: 0 }, { kind: "sunset", scene_key: "relax", offset_minutes: 0 }],
    };
    const smartEditor = new T.SceneEditor({}, { zone_id: "9" }, smart, null, null, { mode: "add" });
    smartEditor.send = (msg, startScene) => (saved = { msg, startScene });
    smartEditor.save();
    equal([saved.msg.type, saved.startScene, saved.msg.slots.length], ["scenic_zha/save_zone_scene", false, 2], "smart add dispatch");

    T.shared.data = { zone_scenes: { 9: [{ key: "relax", kind: "standard", name: "Relax" }] } };
    const customDyn = {
      key: "custom:abc", source: "custom", kind: "palette", name: "My Palette",
      rgb_colors: [[255, 0, 0], [0, 0, 255]], brightness: [80, 80], speed: 0.5,
    };
    const custEditor = new T.SceneEditor({}, { zone_id: "9" }, customDyn, null, null, { mode: "add" });
    custEditor.send = (msg, startScene, explicitKey) => (saved = { msg, startScene, explicitKey });
    custEditor.save();
    equal([saved.msg.type, saved.msg.scenes, saved.explicitKey], ["scenic_zha/set_zone_scenes", ["relax", "custom:abc"], "custom:abc"], "unmodified custom links");
    custEditor.f.name = "My Palette 2";
    custEditor.save();
    equal([saved.msg.type, saved.msg.add_to_zone], ["scenic_zha/save_palette", true], "modified custom saves with add_to_zone");

    const started = [];
    const detEditor = new T.SceneEditor(
      { callWS: async () => ({ scene_key: "nightlight" }) },
      { zone_id: "9" }, nightlight, null, null, { mode: "add" },
    );
    Object.assign(detEditor, { hasLights: true, previewed: false, sheet: { close() {} }, saveBtn: {}, buttons: [], start: async (k, n) => started.push([k, n]) });
    await detEditor.send({ type: "scenic_zha/save_zone_scene", zone_id: "9", scene_key: "nightlight", name: "Nightlight" }, true);
    equal(started, [["nightlight", "Nightlight"]], "activates deterministically using res.scene_key");

    T.shared.data = { zone_scenes: { fx: [{ key: "candle:2", kind: "effect", name: "Candle · Orange" }, { key: "effect:c1", kind: "effect", source: "custom", name: "My Glow" }] } };
    const liveFxCalls = [];
    const liveBuiltin = new T.SceneEditor({ states: { "select.fx_scene": { state: "Candle · Orange" } } }, { zone_id: "fx" }, { ...candlePresets[1], presets: candlePresets }, null, null, { mode: "edit", library: candlePresets });
    Object.assign(liveBuiltin, { hasColor: true, hasCt: true, hasLights: true, selectEntityId: "select.fx_scene", previewed: false });
    liveBuiltin._initEffect();
    liveBuiltin.send = (msg, startScene) => liveFxCalls.push({ msg, startScene });
    liveBuiltin.save();
    equal([liveFxCalls[0].msg.apply, liveFxCalls[0].startScene], [true, false], "live unpreviewed built-in effect edit");
    liveBuiltin.previewed = true;
    liveBuiltin.save();
    equal([liveFxCalls[1].msg.apply, liveFxCalls[1].startScene], [false, true], "previewed built-in effect edit");

    const addBuiltin = new T.SceneEditor({ states: { "select.fx_scene": { state: "Candle · Orange" } } }, { zone_id: "fx" }, { ...candlePresets[1], presets: candlePresets }, null, null, { mode: "add", library: candlePresets });
    Object.assign(addBuiltin, { hasColor: true, hasCt: true, hasLights: true, selectEntityId: "select.fx_scene", previewed: false });
    addBuiltin._initEffect();
    addBuiltin.send = (msg, startScene) => liveFxCalls.push({ msg, startScene });
    addBuiltin.save();
    equal(["apply" in liveFxCalls[2].msg, liveFxCalls[2].startScene], [false, true], "built-in effect add");

    const customFx = { key: "effect:c1", kind: "effect", source: "custom", base: "candle", name: "My Glow", rgb_colors: [[255, 100, 50]], brightness: [80], speed: 0.5 };
    const liveCustom = new T.SceneEditor({ states: { "select.fx_scene": { state: "My Glow" } } }, { zone_id: "fx" }, customFx, null, null, { mode: "edit", library: candlePresets });
    Object.assign(liveCustom, { hasColor: true, hasCt: true, hasLights: true, selectEntityId: "select.fx_scene", previewed: false });
    liveCustom._initEffect();
    liveCustom.send = (msg, startScene) => liveFxCalls.push({ msg, startScene });
    liveCustom.save();
    equal([liveFxCalls[3].msg.type, liveFxCalls[3].startScene], ["scenic_zha/save_custom_effect", false], "live unpreviewed custom effect edit");
    liveCustom.previewed = true;
    liveCustom.save();
    equal(liveFxCalls[4].startScene, true, "previewed custom effect edit");

    const multiLib = [
      candlePresets[0],
      { key: "underwater", kind: "effect", source: "builtin", base: "underwater", preset: 1, chip_name: "Default", name: "Underwater", rgb_colors: [[0, 120, 255]], xy_colors: [[0.15, 0.12]], brightness: [70], speed: 0.4, min_speed: 0, max_speed: 1 },
      { key: "sparkle", kind: "effect", source: "builtin", base: "sparkle", preset: 1, chip_name: "Default", name: "Sparkle", rgb_colors: [[255, 255, 255]], color_temperature: { kelvin: 4000, brightness: 60 }, brightness: [60], speed: 0.3, min_speed: 0, max_speed: 1 },
    ];
    const newColorFx = new T.SceneEditor({}, { zone_id: "fx" }, null, "effect", null, { mode: "new", library: multiLib });
    Object.assign(newColorFx, { hasColor: true, hasCt: true, ctMin: 2000, ctMax: 6500, hasLights: false });
    renderEditor(newColorFx);
    findAll(newColorFx.body, (n) => n.localName === "select")[0].onchange({ target: { value: "underwater" } });
    equal([newColorFx.fx.white, newColorFx.fx.xy, newColorFx.fx.rgb, newColorFx.f.bri], [false, [0.15, 0.12], [0, 120, 255], 70], "underwater updates defaults");

    const newCtFx = new T.SceneEditor({}, { zone_id: "ct" }, null, "effect", null, { mode: "new", library: multiLib });
    Object.assign(newCtFx, { hasColor: false, hasCt: true, ctMin: 2000, ctMax: 6500, hasLights: false });
    renderEditor(newCtFx);
    equal(newCtFx.fx.kelvin, 2000, "CT-only New Effect starts on Candle 2000 K");
    findAll(newCtFx.body, (n) => n.localName === "select")[0].onchange({ target: { value: "sparkle" } });
    equal([newCtFx.fx.white, newCtFx.fx.kelvin, newCtFx.f.bri], [true, 4000, 60], "sparkle updates CT-only defaults");
  });
  T.shared.data = prevZones;
});

// ---- Scene images & strip layout ---------------------------------------------

test("sceneImageUrl accepts local root-relative paths and rejects unsafe values", () => {
  equal(T.sceneImageUrl({ image: "/local/scenic_zha/scenes/relax.webp?v=1a" }), "/local/scenic_zha/scenes/relax.webp?v=1a", "valid URL");
  for (const bad of ["", null, "https://evil.example/a.webp", "//evil.example/a.webp", "/\\evil.example/a.webp", "/\t/evil.example/a.webp", "javascript:alert(1)", "relative/a.webp"]) {
    equal(T.sceneImageUrl({ image: bad }), null, `rejects ${JSON.stringify(bad)}`);
  }
  equal([T.sceneImageUrl({}), T.sceneImageUrl(null)], [null, null], "missing/null scene");
});

test("sceneLook picks --ink from lower-half stops and sanitizes non-numeric raw RGB entries (S2)", () => {
  const darkBottom = T.sceneLook([[240, 240, 255], [240, 240, 255], [30, 20, 120], [20, 15, 90]], { raw: true });
  equal(darkBottom["--ink"], "#fff", "bright top / dark bottom uses white ink");
  const brightBottom = T.sceneLook([[40, 10, 60], [50, 15, 75], [240, 190, 90], [250, 210, 120]], { raw: true });
  equal(brightBottom["--ink"], "rgba(0, 0, 0, 0.87)", "dark top / bright bottom uses dark ink");

  const dirty = T.sceneLook([["1);background:red", 2, 3], [300, -10, 12.6]], { raw: true });
  check(!dirty["--wash"].includes("background:red") && dirty["--wash"].includes("255,0,13"), "clamps numeric RGB and drops injected entry");
  const allBad = T.sceneLook([["bad", NaN, Infinity]], { raw: true });
  check(allBad["--wash"].includes("255,193,7"), "all-invalid raw stops fall back to AMBER");
});

test("gallerySectionRows, buildGallerySections, and buildEffectSections organize Hue picker views", () => {
  const paletteCats = ["All-Day Scenes", "Pure", "Lush", "Unused"];
  const effectCats = [{ key: "flames", name: "Flames", effects: ["candle", "fire"] }, { key: "loops", name: "Loops", effects: ["prism"] }];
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
  equal(all.map((s) => s.key), ["all_day", "defaults", "Pure", "Lush", "custom"], "all tab order");
  equal(all[0].scenes.map((s) => s.key), ["natural_light", "my_24h"], "All-Day holds 24hr only");
  equal(all[1].scenes.map((s) => s.key), ["energize", "dimmed"], "Defaults ordered Hue-style");
  equal(all[4].scenes.map((s) => s.key), ["custom_stat", "custom_dyn"], "Custom holds custom palettes");
  check(all.every((s) => s.carousel === true), "all tab sections are carousels");
  equal(T.buildGallerySections(scenes, paletteCats, { chip: "smart" }).map((s) => [s.key, s.carousel]), [["smart", false], ["custom_smart", false]], "smart tab grids");
  equal(T.buildGallerySections(scenes, paletteCats, { chip: "static" }).map((s) => [s.key, s.carousel]), [["defaults", false], ["custom_static", false]], "static tab grids");
  equal(T.buildGallerySections(scenes, paletteCats, { chip: "dynamic" }).map((s) => s.key), ["All-Day Scenes", "Pure", "Lush", "custom_dynamic"], "dynamic tab");
  equal(T.buildEffectSections(scenes, effectCats).map((s) => [s.key, s.scenes.map((x) => x.key)]), [["flames", ["candle"]], ["__custom__", ["effect:c1"]]], "effect sections");
});

// ---- Brightness scaling, optimistic WS sync & smart slot helpers -------------

test("pctToBri and scaleBrightnessProportional handle floors, 255 pinning, and single-groupcast", () => {
  equal([T.pctToBri(0, true), T.pctToBri(1, true), T.pctToBri(1, false), T.pctToBri(100, true), T.pctToBri(120, false), T.pctToBri(50, true)], [2, 2, 3, 255, 255, 128], "pctToBri");
  equal(T.scaleBrightnessProportional([], 50).size, 0, "empty map");
  const atMin = T.scaleBrightnessProportional([{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 100, minBri: 3 }], 1);
  equal([atMin.get("a"), atMin.get("b")], [2, 3], "1% floors");
  const atMax = T.scaleBrightnessProportional([{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 100, minBri: 3 }], 100);
  equal([atMax.get("a"), atMax.get("b")], [255, 255], "100% caps");
  const up = T.scaleBrightnessProportional([{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 40, minBri: 3 }], 70);
  equal([up.get("a"), up.get("b")], [255, 102], "water-fill up");
  const downSignify = T.scaleBrightnessProportional([{ id: "a", baseBri: 200, minBri: 2 }, { id: "b", baseBri: 10, minBri: 2 }], 10);
  equal([downSignify.get("b"), downSignify.get("a")], [2, 49], "down Signify");
  const downGeneric = T.scaleBrightnessProportional([{ id: "a", baseBri: 200, minBri: 3 }, { id: "b", baseBri: 10, minBri: 3 }], 10);
  equal([downGeneric.get("b"), downGeneric.get("a")], [3, 48], "down generic");

  const calls = [];
  const bar = Object.create(T.ScenicZhaLightBar.prototype);
  Object.assign(bar, {
    _config: { entity: "light.group", member_entities: ["light.a", "light.b"], has_signify: true },
    _hass: { states: { "light.a": { state: "on", attributes: { brightness: 120 } }, "light.b": { state: "on", attributes: { brightness: 120 } } } },
    _pending: false, _propBase: null, _selectState: () => "Relax", _startDragHold: () => {}, _clearDragged: () => {},
    _callLight: (svc, data, target) => calls.push({ svc, data, target }),
  });
  bar._applyBrightness(80);
  equal(calls, [{ svc: "turn_on", data: { brightness: 204 }, target: { entity_id: "light.group" } }], "uniform targets use single groupcast");
});

test("changeShared rolls back on WS rejection and waitForZoneScene resolves live push", async () => {
  const prevData = T.shared.data;
  const prevConn = T.shared.connection;
  const prevListeners = new Set(T.shared.listeners);
  const prevCards = new Set(T.shared.cards);
  try {
    let notified = 0;
    T.shared.cards.clear();
    T.shared.cards.add({ _sharedChanged() { notified++; } });
    T.shared.listeners.clear();
    T.shared.data = { room_order: ["a", "b"], zone_scenes: { 1: [] } };
    T.shared.connection = {};

    let rejectWs;
    T.changeShared({ callWS: () => new Promise((_res, rej) => { rejectWs = rej; }) }, { type: "set_room_order", order: ["b", "a"] }, (d) => { d.room_order = ["b", "a"]; });
    equal([T.shared.data.room_order, notified], [["b", "a"], 1], "optimistic update");
    rejectWs(new Error("boom"));
    await flush();
    equal([T.shared.data.room_order, notified], [["a", "b"], 2], "rollback");

    let resolved = null;
    const pending = T.waitForZoneScene("1", "custom:new", 500).then((v) => { resolved = v; });
    for (const fn of T.shared.listeners) fn({ zone_scenes: { 1: [{ key: "custom:new" }] } });
    await flush();
    equal(resolved, null, "ignores entry without scene_entity_id");
    const target = { key: "custom:new", scene_entity_id: "scene.room_new" };
    for (const fn of T.shared.listeners) fn({ zone_scenes: { 1: [target] } });
    await pending;
    equal([resolved, T.shared.listeners.size], [target, 0], "resolves and cleans listener");
    T.shared.data = { zone_scenes: { 1: [target] } };
    equal(await T.waitForZoneScene("1", "custom:new"), target, "immediate match");
    T.shared.connection = null;
    equal(await T.waitForZoneScene("1", "custom:missing"), null, "no connection returns null");
  } finally {
    T.shared.data = prevData;
    T.shared.connection = prevConn;
    T.shared.listeners.clear(); for (const fn of prevListeners) T.shared.listeners.add(fn);
    T.shared.cards.clear(); for (const c of prevCards) T.shared.cards.add(c);
  }
});

test("smartFixedMinGapSeconds, parseSlotTime, and normalizeSmartSlot handle wraparound and bounds", () => {
  equal([T.parseSlotTime("7:05"), T.parseSlotTime("23:59"), T.parseSlotTime("24:00"), T.parseSlotTime("12:60"), T.parseSlotTime("bad")], [{ hour: 7, minute: 5 }, { hour: 23, minute: 59 }, null, null, null], "parseSlotTime");
  equal(T.normalizeSmartSlot({ kind: "time", scene_key: " energize ", hour: 29, minute: -4 }), { kind: "time", scene_key: "energize", hour: 23, minute: 0 }, "clamps time");
  equal(T.normalizeSmartSlot({ kind: "sunrise", scene_key: "", offset_minutes: -900 }), { kind: "sunrise", scene_key: "relax", offset_minutes: -720 }, "clamps solar");
  equal(T.normalizeSmartSlot({ kind: "weird", scene_key: "dimmed", hour: 6, minute: 30 }), { kind: "time", scene_key: "dimmed", hour: 6, minute: 30 }, "unknown kind");
  equal(T.smartFixedMinGapSeconds([{ kind: "time", hour: 8, minute: 0 }, { kind: "sunrise", offset_minutes: 0 }]), null, "<2 fixed slots");
  equal(T.smartFixedMinGapSeconds([{ kind: "time", hour: 8, minute: 0 }, { kind: "time", hour: 8, minute: 45 }, { kind: "time", hour: 20, minute: 0 }]), 45 * 60, "daytime gap");
  equal(T.smartFixedMinGapSeconds([{ kind: "time", hour: 0, minute: 5 }, { kind: "time", hour: 23, minute: 50 }]), 15 * 60, "midnight wraparound");
});

test("smartSlotNominalMinutes and sortSmartSlots sort clock and solar slots stably", () => {
  equal(
    [
      T.smartSlotNominalMinutes({ kind: "time", hour: 7, minute: 15 }),
      T.smartSlotNominalMinutes({ kind: "sunrise", offset_minutes: -30 }),
      T.smartSlotNominalMinutes({ kind: "sunrise", offset_minutes: 0 }),
      T.smartSlotNominalMinutes({ kind: "sunset", offset_minutes: -60 }),
      T.smartSlotNominalMinutes({ kind: "sunset", offset_minutes: 45 }),
    ],
    [435, 330, 360, 1020, 1125],
    "nominal minutes",
  );
  const slots = [
    { kind: "sunset", scene_key: "relax", offset_minutes: 0 },
    { kind: "time", scene_key: "first", hour: 6, minute: 0 },
    { kind: "sunrise", scene_key: "second", offset_minutes: 0 },
    { kind: "time", scene_key: "night", hour: 22, minute: 30 },
    { kind: "time", scene_key: "morning", hour: 5, minute: 15 },
  ];
  equal(
    T.sortSmartSlots(slots).map((s) => s.scene_key),
    ["morning", "first", "second", "relax", "night"],
    "sorted and tie-stable",
  );
});

test("SceneEditor 24hr slots auto-order live, preserve focus, sync DOM on focusout, and avoid stale indexes", async () => {
  await withDomMocks(async () => {
    const library = [
      { key: "energize", kind: "standard", name: "Energize" },
      { key: "concentrate", kind: "standard", name: "Concentrate" },
      { key: "relax", kind: "standard", name: "Relax" },
    ];
    const unsortedScene = {
      key: "smart:1",
      source: "custom",
      kind: "smart",
      name: "My Day",
      transition: 60,
      slots: [
        { kind: "sunset", scene_key: "relax", offset_minutes: 0 },
        { kind: "time", scene_key: "energize", hour: 7, minute: 0 },
      ],
    };
    const ed = new T.SceneEditor({}, { zone_id: "9" }, unsortedScene, null, null, { mode: "edit", library });
    await ed.open();
    equal(
      ed.f.slots.map((s) => `${s.kind}:${s.hour ?? s.offset_minutes}`),
      ["time:7", "sunset:0"],
      "sorts on open",
    );
    equal(ed._isDirty(), false, "clean after sorting on open");

    const slotsWrap = () => findAll(ed.body, (n) => n.className === "slots")[0];
    const slotRows = () => slotsWrap().children;
    const rowLabels = () => slotRows().map((r) => {
      const timeInp = findAll(r, (n) => n.localName === "input" && n.type === "time")[0];
      const offInp = findAll(r, (n) => n.localName === "input" && n.type === "number")[0];
      return timeInp ? `time:${timeInp.value}` : `solar:${offInp.value}`;
    });

    // Adding a time inserts 12:00 between 07:00 and Sunset 0.
    const addBtn = findAll(ed.body, (n) => n.localName === "button" && n.textContent === "Add time")[0];
    addBtn.onclick();
    equal(
      ed.f.slots.map((s) => `${s.kind}:${s.hour ?? s.offset_minutes}`),
      ["time:7", "time:12", "sunset:0"],
      "Add time places 12:00 in sorted position",
    );
    equal(rowLabels(), ["time:07:00", "time:12:00", "solar:0"], "DOM rows sorted after Add time");

    // Live edit 12:00 -> 21:30 reorders via style.order without replacing input node.
    const wrap = slotsWrap();
    const origMidRow = slotRows()[1];
    const origMidInput = findAll(origMidRow, (n) => n.localName === "input" && n.type === "time")[0];
    origMidInput.value = "21:30";
    origMidInput.oninput({ target: origMidInput });
    equal(
      ed.f.slots.map((s) => `${s.kind}:${s.hour ?? s.offset_minutes}`),
      ["time:7", "sunset:0", "time:21"],
      "21:30 sorted to end",
    );
    equal(wrap.children.map((r) => r.style.order), ["0", "2", "1"], "style.order updated for 21:30");
    equal(findAll(origMidRow, (n) => n.localName === "input" && n.type === "time")[0] === origMidInput, true, "same input element kept");

    // Edit further 21:30 -> 05:30 moves style.order to 0 while keeping same input element.
    origMidInput.value = "05:30";
    origMidInput.oninput({ target: origMidInput });
    equal(
      ed.f.slots.map((s) => `${s.kind}:${s.hour ?? s.offset_minutes}`),
      ["time:5", "time:7", "sunset:0"],
      "05:30 sorted to start",
    );
    equal(wrap.children.map((r) => r.style.order), ["1", "0", "2"], "style.order updated for 05:30");
    equal(findAll(origMidRow, (n) => n.localName === "input" && n.type === "time")[0] === origMidInput, true, "same input element still kept");

    // Clearing a time input restores the last valid value on blur.
    origMidInput.value = "";
    origMidInput.onblur({ target: origMidInput });
    equal(origMidInput.value, "05:30", "invalid empty time restored on blur");

    // Track insertBefore calls to verify focusout behavior.
    const movedNodes = [];
    const origInsertBefore = wrap.insertBefore.bind(wrap);
    wrap.insertBefore = (child, ref) => {
      movedNodes.push(child);
      return origInsertBefore(child, ref);
    };

    // focusout with relatedTarget inside same row or null does not reorder DOM.
    const midSceneSelect = findAll(origMidRow, (n) => n.localName === "select" && n.className === "sc")[0];
    origMidRow.dispatchEvent({ type: "focusout", relatedTarget: midSceneSelect });
    origMidRow.dispatchEvent({ type: "focusout", relatedTarget: null });
    equal(movedNodes.length, 0, "no DOM move for internal or null relatedTarget");
    equal(rowLabels(), ["time:07:00", "time:05:30", "solar:0"], "DOM order unchanged before leaving row");

    // focusout to a sibling row moves only the edited row and clears style.order.
    const siblingRow = wrap.children[0];
    origMidRow.dispatchEvent({ type: "focusout", relatedTarget: siblingRow });
    equal(movedNodes.length, 1, "only edited row moved on focusout");
    equal(movedNodes[0] === origMidRow, true, "moved node is edited row");
    equal(rowLabels(), ["time:05:30", "time:07:00", "solar:0"], "DOM order synced on focusout");
    equal(wrap.children.map((r) => r.style.order), ["", "", ""], "style.order cleared after DOM sync");

    // Editing solar offset: empty oninput does not jump; -720 moves before 07:00; empty onchange resets to 0.
    const solarRow = wrap.children[2];
    const solarInput = findAll(solarRow, (n) => n.localName === "input" && n.type === "number")[0];
    solarInput.value = "";
    solarInput.oninput({ target: solarInput });
    equal(ed.f.slots.map((s) => `${s.kind}:${s.hour ?? s.offset_minutes}`), ["time:5", "time:7", "sunset:0"], "empty offset oninput ignored");
    solarInput.value = "-720";
    solarInput.oninput({ target: solarInput });
    equal(ed.f.slots.map((s) => `${s.kind}:${s.hour ?? s.offset_minutes}`), ["time:5", "sunset:-720", "time:7"], "-720 offset moves sunset before 07:00");
    solarInput.value = "";
    solarInput.onchange({ target: solarInput });
    equal([solarInput.value, ed.f.slots.map((s) => `${s.kind}:${s.hour ?? s.offset_minutes}`)], ["0", ["time:5", "time:7", "sunset:0"]], "empty offset commits as 0 and re-sorts");

    // After live-reordering a row (stale original render index), kind switch mutates the moved slot.
    const row0700 = slotRows()[1];
    const input0700 = findAll(row0700, (n) => n.localName === "input" && n.type === "time")[0];
    input0700.value = "02:00";
    input0700.oninput({ target: input0700 });
    equal(ed.f.slots.map((s) => `${s.kind}:${s.hour ?? s.offset_minutes}`), ["time:2", "time:5", "sunset:0"], "07:00 moved to 02:00 at index 0");
    const kindSelect0700 = findAll(row0700, (n) => n.localName === "select" && n.className !== "sc")[0];
    kindSelect0700.onchange({ target: { value: "sunrise" } });
    equal(ed.f.slots.map((s) => `${s.kind}:${s.hour ?? s.offset_minutes}`), ["time:5", "sunrise:0", "sunset:0"], "kind switch acted on moved slot (energize)");
    equal(ed.f.slots[1].scene_key, "energize", "sunrise slot kept moved slot's scene_key");
    equal(rowLabels(), ["time:05:30", "solar:0", "solar:0"], "DOM sorted after kind switch");

    // After live-reordering a row again, Remove time removes the moved slot (not stale index).
    const row0530 = slotRows()[0];
    const input0530 = findAll(row0530, (n) => n.localName === "input" && n.type === "time")[0];
    input0530.value = "23:00";
    input0530.oninput({ target: input0530 });
    equal(ed.f.slots.map((s) => `${s.kind}:${s.hour ?? s.offset_minutes}`), ["sunrise:0", "sunset:0", "time:23"], "05:30 moved to 23:00 at index 2");
    const removeBtn0530 = findAll(row0530, (n) => n.localName === "button" && n.ariaLabel === "Remove time")[0];
    removeBtn0530.onclick();
    equal(ed.f.slots.map((s) => `${s.kind}:${s.hour ?? s.offset_minutes}`), ["sunrise:0", "sunset:0"], "Remove time deleted moved 23:00 slot");
  }, { create: makeSheetDom });
});

// ---- Overview subtitle, 24hr 4-strip cards & gallery custom delete -----------

test("roomTileSubtitle formats room and Whole House umbrella states", () => {
  const cases = [
    [{ unavailable: true, shownOn: true, pct: 80 }, {}, "Unavailable"],
    [{ unavailable: false, shownOn: false, useGroupCounts: true }, {}, "Off"],
    [{ unavailable: false, shownOn: false, useGroupCounts: true }, { house: true }, "All lights off"],
    [{ shownOn: true, scene: { name: "Savanna sunset" }, pct: 58 }, {}, "Savanna sunset · 58%"],
    [{ shownOn: true, scene: null, pct: 0 }, {}, "On"],
    [{ unavailable: true, unresponsive: true }, {}, "Not responding"],
    [{ shownOn: false, useGroupCounts: true, offlineCount: 1 }, {}, "Off · 1 offline"],
    [{ shownOn: true, useGroupCounts: true, pct: 60, offlineCount: 1 }, {}, "60% · 1 offline"],
    [{ shownOn: true, useGroupCounts: true, pct: 60, scene: { name: "Relax" }, offlineCount: 2 }, {}, "Relax · 60% · 2 offline"],
    [{ shownOn: true, useGroupCounts: true, pct: 60, onCount: 2, availCount: 2, offlineCount: 1 }, { house: true }, "2 of 2 on · 60% · 1 offline"],
    [{ shownOn: true, scene: null, pct: 72 }, {}, "72%"],
    [{ shownOn: true, scene: { name: "Relax" }, pct: 72, dragged: 35 }, {}, "Relax · 35%"],
    [{ shownOn: true, useGroupCounts: true, scene: null, onCount: 2, availCount: 4, pct: 65 }, { house: true }, "2 of 4 on · 65%"],
    [{ shownOn: true, useGroupCounts: true, scene: { name: "Natural light" }, onCount: 4, availCount: 4, pct: 71 }, { house: true }, "Natural light · 71%"],
  ];
  for (const [state, opts, want] of cases) equal(T.roomTileSubtitle(state, opts), want, want);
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
    key: "natural_light", kind: "smart",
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
  equal([stops.length, stops.map((s) => s.bri), stops[0].colours, stops[3].colours], [4, [100, 85, 56, 10], [[255, 253, 248]], [[255, 161, 40]]], "6-slot sampling");
  const threeSlot = T.smartCardSlotStops({
    key: "custom_24", kind: "smart",
    slots: [{ kind: "time", scene_key: "nightlight", hour: 1, minute: 30 }, { kind: "sunset", scene_key: "relax", offset_minutes: 0 }, { kind: "sunrise", scene_key: "energize", offset_minutes: 0 }],
  }, Object.fromEntries(catalog));
  equal(threeSlot.map((s) => s.bri), [100, 56, 10], "plain object lookup");
  equal(T.smartCardSlotStops({ kind: "palette", slots: naturalLight.slots }, catalog), [], "non-smart");
  equal(T.smartCardSlotStops({ kind: "smart", slots: [{ kind: "time", scene_key: "energize", hour: 8, minute: 0 }, { kind: "time", scene_key: "missing_scene", hour: 20, minute: 0 }] }, new Map([["energize", catalog.get("energize")]])), [], "<2 valid stops");
});

test("SceneEditor shows Delete in add mode for custom scenes but not built-in or new scenes", async () => {
  await withDomMocks(async () => {
    const customPalette = { key: "custom:1", source: "custom", kind: "palette", name: "My Palette", rgb_colors: [[255, 80, 40], [40, 120, 255]], brightness: [80, 70], speed: 0.5 };
    const candleBase = { key: "candle", source: "builtin", kind: "effect", base: "candle", preset: 1, name: "Candle", rgb_colors: [[255, 160, 40]], brightness: [26], speed: 0.5 };
    const customFx = { key: "effect:c1", source: "custom", kind: "effect", base: "candle", name: "My Candle", rgb_colors: [[255, 100, 30]], brightness: [60], speed: 0.5 };
    const builtinPalette = { key: "savanna_sunset", source: "builtin", kind: "palette", name: "Savanna sunset", rgb_colors: [[255, 94, 36], [255, 205, 90]], brightness: [58, 58], speed: 0.6 };
    for (const [args, want, label] of [
      [[customPalette, null, null, { mode: "add" }], ["Delete", "Cancel", "Add"], "custom palette add"],
      [[customFx, null, null, { mode: "add", library: [candleBase] }], ["Delete", "Cancel", "Add"], "custom effect add"],
      [[builtinPalette, null, null, { mode: "add" }], ["Cancel", "Add"], "builtin add"],
      [[null, "dynamic", null, { mode: "new" }], ["Cancel", "Save"], "new mode"],
    ]) {
      const ed = new T.SceneEditor({}, { zone_id: "9" }, ...args);
      await ed.open();
      equal(ed.buttons.map((b) => b.textContent), want, label);
    }
  }, { create: makeSheetDom });
});

// ---- Light picker helpers ----------------------------------------------------

test("wheelPointToHs and hsToWheelPct round-trip cardinal angles, center, and clamp beyond radius", () => {
  for (const [h, s] of [[0, 100], [90, 100], [180, 100], [270, 100], [45, 50], [215, 75]]) {
    const { xPct, yPct } = T.hsToWheelPct(h, s);
    const back = T.wheelPointToHs(xPct - 50, yPct - 50, 50);
    check(Math.min(Math.abs(back.h - h), 360 - Math.abs(back.h - h)) < 0.01 && Math.abs(back.s - s) < 0.01, `round-trip ${h},${s}`);
  }
  equal([T.hsToWheelPct(123, 0), T.wheelPointToHs(0, 0, 100).s, T.wheelPointToHs(240, 0, 100)], [{ xPct: 50, yPct: 50 }, 0, { h: 0, s: 100 }], "center and clamp");
  const diag = T.wheelPointToHs(-150, -150, 100);
  check(Math.abs(diag.s - 100) < 0.01 && Math.abs(diag.h - 225) < 0.01, "diagonal clamp");
});

test("ctSliderFractionToKelvin and kelvinToCtSliderFraction round-trip in mired space", () => {
  for (const [ctMin, ctMax, samples] of [[2000, 6500, [2000, 2700, 3500, 4500, 6500]], [1000, 20000, [1000, 1500, 2000, 2700, 6500, 12000, 20000]]]) {
    equal([T.ctSliderFractionToKelvin(0, ctMin, ctMax), T.ctSliderFractionToKelvin(1, ctMin, ctMax)], [ctMin, ctMax], `${ctMin}-${ctMax} endpoints`);
    for (const k of samples) {
      const f = T.kelvinToCtSliderFraction(k, ctMin, ctMax);
      check(f >= 0 && f <= 1 && Math.abs(T.ctSliderFractionToKelvin(f, ctMin, ctMax) - k) <= 1, `${ctMin}-${ctMax} ${k}K`);
    }
  }
  const midWide = T.ctSliderFractionToKelvin(0.5, 1000, 20000);
  check(midWide >= 1800 && midWide <= 2100, `wide midpoint ${midWide}`);
  equal([T.ctSliderFractionToKelvin(0.5, 3000, 3000), T.kelvinToCtSliderFraction(3000, 3000, 3000)], [3000, 0], "degenerate range");
  equal(T.ctDiscPointToKelvin(0, -108, 108, 2000, 6500), { kelvin: 2000, xPct: 50, yPct: 0 }, "disc top warmest");
  equal(T.ctDiscPointToKelvin(0, 108, 108, 2000, 6500), { kelvin: 6500, xPct: 50, yPct: 100 }, "disc bottom coolest");
  const centre = T.ctDiscPointToKelvin(0, 0, 108, 2000, 6500);
  equal([centre.kelvin, centre.xPct, centre.yPct], [T.ctSliderFractionToKelvin(0.5, 2000, 6500), 50, 50], "disc centre");
  const clamped = T.ctDiscPointToKelvin(216, 0, 108, 2000, 6500);
  check(Math.hypot(clamped.xPct - 50, clamped.yPct - 50) <= 50.01 && clamped.xPct === 100 && clamped.yPct === 50, "disc clamp");
});

test("lampCapabilities resolves RGB+Hue effects, CT-only wide Kelvin, plain dimmable, and on/off", () => {
  equal(
    T.lampCapabilities({ entity_id: "light.a", kind: "dynamic", hue_effects: true }, { attributes: { supported_color_modes: ["color_temp", "xy"], min_color_temp_kelvin: 2000, max_color_temp_kelvin: 6500 } }, { ct_min_kelvin: 2200, ct_max_kelvin: 6000 }),
    { dimmable: true, hasColor: true, hasCt: true, ctMin: 2000, ctMax: 6500, hasEffects: true, effectKeys: T.ALL_EFFECT_KEYS },
    "RGB+Hue",
  );
  equal(
    T.lampCapabilities({ entity_id: "light.b", kind: "color_temp", hue_effects: true }, { attributes: { supported_color_modes: ["color_temp"], min_color_temp_kelvin: 1000, max_color_temp_kelvin: 20000 } }, { ct_min_kelvin: 2000, ct_max_kelvin: 6500 }),
    { dimmable: true, hasColor: false, hasCt: true, ctMin: 1000, ctMax: 20000, hasEffects: true, effectKeys: T.CT_ONLY_EFFECTS },
    "CT-only+Hue",
  );
  const plain = T.lampCapabilities({ entity_id: "light.c", kind: "plain" }, { attributes: { supported_color_modes: ["brightness"] } }, {});
  equal([plain.dimmable, plain.hasColor, plain.hasCt, plain.hasEffects, plain.effectKeys], [true, false, false, false, []], "plain dimmable");
  const relay = T.lampCapabilities({ entity_id: "light.d", kind: "on_off" }, { attributes: { supported_color_modes: ["onoff"] } }, {});
  equal([relay.dimmable, relay.hasColor, relay.hasCt, relay.hasEffects], [false, false, false, false], "on/off relay");
});

test("initialPickerTab prioritizes active effect, color_temp mode, colour, then scenes", () => {
  const full = { dimmable: true, hasColor: true, hasCt: true, hasEffects: true };
  const plain = { dimmable: true, hasColor: false, hasCt: false, hasEffects: false };
  const cases = [
    [full, { state: "on", attributes: { color_mode: "xy" } }, { activeEffect: "candle", hasScenes: true }, "effects"],
    [full, { state: "off", attributes: { color_mode: "xy" } }, { activeEffect: "candle", hasScenes: true }, "color"],
    [full, { state: "on", attributes: { color_mode: "color_temp" } }, { hasScenes: true }, "temp"],
    [full, { state: "on", attributes: { color_mode: "xy" } }, { hasScenes: true }, "color"],
    [plain, { state: "on", attributes: {} }, { hasScenes: true }, "scenes"],
    [{ ...plain, dimmable: false }, { state: "on", attributes: {} }, { hasScenes: false }, null],
  ];
  for (const [caps, st, opts, want] of cases) equal(T.initialPickerTab(caps, st, opts), want, String(want));
});

test("LightPickerSheet CT-only presets, _exitEffectIfActive cancellation, and _ensureLibrary hydration (B16)", async () => {
  const prevEffects = T.shared.data?.lamp_effects;
  const calls = [];
  const mockHass = {
    states: { "light.ct": { state: "on", attributes: { supported_color_modes: ["color_temp"], min_color_temp_kelvin: 1000, max_color_temp_kelvin: 20000, color_temp_kelvin: 2700, brightness: 180 } } },
    callWS: async (msg) => {
      calls.push(["ws", msg]);
      if (msg.type === "scenic_zha/library") {
        return {
          scenes: [{
            key: "candle", kind: "effect", source: "builtin", base: "candle", preset: 1, chip_name: "Default",
            rgb_colors: [[255, 160, 40]], color_temperature: { kelvin: 2200, brightness: 26 },
            default_speed: 0.35, min_speed: 0.1, max_speed: 0.9,
          }],
        };
      }
    },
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
  const presetWarm = { key: "candle:3", base: "candle", preset: 3, color_temperature: { kelvin: 2000, brightness: 26 } };
  const dDefault = picker._draftFromPreset("candle", presetDefault);
  const dWarm = picker._draftFromPreset("candle", presetWarm);
  equal([dDefault.white, dDefault.kelvin, dDefault.xy, dDefault.rgb, dDefault.fromLibrary], [false, null, null, null, true], "CT-only Default");
  equal([dWarm.white, dWarm.kelvin], [true, 2000], "Warm White 2000 K");

  // B16: unhydrated initial draft hydrates from library once _ensureLibrary finishes.
  picker._fxDraft = picker._draftFromPreset("candle", undefined);
  equal(picker._fxDraft.fromLibrary, false, "initial draft unhydrated");
  await picker._ensureLibrary();
  equal([picker._fxDraft.fromLibrary, picker._fxDraft.white, picker._fxDraft.kelvin, picker._fxDraft.speed], [true, true, 2200, 0.35], "B16 hydrates draft from library");

  calls.length = 0;
  await picker._sendLightCommand({ color_temp_kelvin: 3000 });
  equal(calls, [
    ["ws", { type: "scenic_zha/set_lamp_effect", zone_id: "z1", entity_id: "light.ct", base: null }],
    ["svc", "light", "turn_on", { color_temp_kelvin: 3000 }, { entity_id: "light.ct" }],
  ], "stops effect before turn_on");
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
  const bedroom = { zone_id: "1003", is_group: false, umbrella: false, light_entity_id: "light.bedroom", lamps: [{ entity_id: "light.bedroom" }], plugs: [{ entity_id: "switch.bedroom_plug" }] };
  const study = { zone_id: "1005", is_group: false, umbrella: false, light_entity_id: "light.study", lamps: [{ entity_id: "light.study" }], plugs: [{ entity_id: "switch.study_plug" }, { entity_id: "switch.bedroom_plug" }] };
  const livingGroup = { zone_id: "1001", is_group: true, umbrella: false, light_entity_id: "light.living_group", lamps: [{ entity_id: "light.lr_a" }, { entity_id: "light.lr_b" }], plugs: [{ entity_id: "switch.lr_plug" }] };
  const house = { zone_id: "56722", is_group: true, umbrella: true, light_entity_id: "light.whole_house", lamps: [{ entity_id: "light.bedroom" }, { entity_id: "light.study" }, { entity_id: "light.lr_a" }, { entity_id: "light.lr_b" }] };
  const all = [house, livingGroup, bedroom, study];
  const disp = { name: "Test", icon: "mdi:lightbulb" };
  equal(T.zoneHead(bedroom, disp, all).plug_entities, ["switch.bedroom_plug"], "1-light room");
  equal("plug_entities" in T.zoneHead(livingGroup, disp, all), false, "normal group omits plug_entities");
  equal(T.zoneHead(house, disp, all).plug_entities, ["switch.bedroom_plug", "switch.study_plug"], "umbrella deduped");
});

test("mergeZonePlugs dedupes standalone labelled plugs without affecting zoneHead", () => {
  const groupPlugs = [{ entity_id: "switch.group_plug", name: "Group" }];
  const labelled = [
    { entity_id: "switch.group_plug", name: "Dup" },
    { entity_id: "switch.xmas_tree", name: "Xmas Tree" },
  ];
  equal(T.mergeZonePlugs(groupPlugs, labelled).map((p) => [p.entity_id, p.name]), [
    ["switch.group_plug", "Group"],
    ["switch.xmas_tree", "Xmas Tree"],
  ], "merges and keeps zone.plugs entry first");
  equal(T.mergeZonePlugs(null, undefined), [], "handles null/undefined");
  const room = { zone_id: "1003", is_group: false, umbrella: false, light_entity_id: "light.bedroom", lamps: [{ entity_id: "light.bedroom" }], plugs: groupPlugs };
  const house = { zone_id: "56722", is_group: true, umbrella: true, light_entity_id: "light.whole_house", lamps: [{ entity_id: "light.bedroom" }, { entity_id: "light.other" }] };
  const prevData = T.shared.data;
  try {
    T.shared.data = { labelled_plugs: { 1003: labelled, 56722: labelled } };
    equal(T.zoneHead(room, { name: "R", icon: "mdi:lightbulb" }, [house, room]).plug_entities, ["switch.group_plug"], "room header ignores labelled plugs");
    equal(T.zoneHead(house, { name: "H", icon: "mdi:home" }, [house, room]).plug_entities, ["switch.group_plug"], "umbrella header ignores labelled plugs");
  } finally {
    T.shared.data = prevData;
  }
});

test("indexLibraryEffects dedupes/sorts and filterEffectPresets filters CT-only sparkle", () => {
  const lib = [
    { key: "custom_fx", kind: "effect", source: "custom", base: "candle", preset: 1 },
    { key: "candle:3", kind: "effect", base: "candle", preset: 3, chip_name: "Warm White", color_temperature: { kelvin: 2000 } },
    { key: "candle", kind: "effect", base: "candle", preset: 1, chip_name: "Default", xy_colors: [[0.49, 0.41]] },
    { key: "candle:1_dup", kind: "effect", base: "candle", preset: 1, chip_name: "Dup" },
    { key: "candle:2", kind: "effect", base: "candle", preset: 2, chip_name: "Orange", xy_colors: [[0.58, 0.39]] },
    { key: "sparkle", kind: "effect", base: "sparkle", preset: 1, chip_name: "Default", xy_colors: [[0.3, 0.3]] },
    { key: "bright", kind: "standard", name: "Bright" },
  ];
  const { basesByKey, presetsByBase } = T.indexLibraryEffects(lib);
  equal([...basesByKey.keys()], ["candle", "sparkle"], "skips custom and non-effects");
  equal([basesByKey.get("candle").key, presetsByBase.get("candle").map((p) => p.key)], ["candle", ["candle", "candle:2", "candle:3"]], "dedupes and sorts presets");
  equal(T.filterEffectPresets(presetsByBase.get("sparkle"), "sparkle", false), [], "CT-only sparkle drops non-CT preset");
});

test("ScenicZhaRoomTile and ScenicZhaLightBar toggle .badge.light, update state, and handle unavailable", () => {
  const rEls = { ".tl": makeDomNode("div"), ".open": makeDomNode("button"), ".light": makeDomNode("button"), ".room-ic": makeDomNode("ha-icon"), ".name": makeDomNode("span"), ".sub": makeDomNode("span"), input: makeDomNode("input") };
  const rTile = Object.create(T.ScenicZhaRoomTile.prototype);
  const rCalls = [];
  const events = [];
  Object.assign(rTile, {
    _root: mockShadowRoot(rEls), _config: { zone_id: "1", entity: "light.living", name: "Living" },
    _clearDragged: () => {}, _wireSlider: () => {}, dispatchEvent: (ev) => events.push(ev),
    _hass: { states: { "light.living": { state: "on", attributes: { brightness: 180, rgb_color: [255, 255, 255], supported_color_modes: ["xy"] } } }, callService: async (d, s, data, target) => rCalls.push([d, s, data, target]) },
  });
  rTile._render();
  check(/class="badge light"/.test(rTile._root.html), "RoomTile renders .badge.light");
  rTile._update();
  check(Boolean(rEls[".tl"].style.getPropertyValue("--bulb-ink")), "RoomTile sets --bulb-ink");
  equal([rEls[".light"].getAttribute("aria-pressed"), rEls[".light"].disabled], ["true", false], "RoomTile on/enabled");
  rEls[".light"].click();
  equal(rCalls[0], ["light", "turn_off", {}, { entity_id: "light.living" }], "RoomTile toggles off");
  rEls[".open"].click();
  equal(events.map((e) => [e.type, e.detail]), [["scenic-zha-open", { kind: "room", id: "1" }]], "RoomTile opens room");
  Object.assign(rTile, { _pending: null, _seen: null, _hass: { ...rTile._hass, states: { "light.living": { state: "unavailable", attributes: { supported_color_modes: ["xy"] } } } } });
  rCalls.length = 0; rTile._update(); rEls[".light"].click();
  equal([rEls[".light"].disabled, rCalls.length], [true, 0], "RoomTile unavailable disabled");

  const bEls = { ".hd": makeDomNode("div"), ".light": makeDomNode("button"), ".room-ic": makeDomNode("ha-icon"), ".name": makeDomNode("div"), input: makeDomNode("input") };
  const bar = Object.create(T.ScenicZhaLightBar.prototype);
  const bCalls = [];
  Object.assign(bar, {
    _root: mockShadowRoot(bEls), _config: { entity: "light.relay", name: "Relay" },
    _clearDragged: () => {}, _wireSlider: () => {},
    _hass: { states: { "light.relay": { state: "off", attributes: { supported_color_modes: ["onoff"] } } }, callService: async (d, s, data, target) => bCalls.push([d, s, data, target]) },
  });
  bar._render();
  bar._update();
  equal([bEls[".hd"].classList.contains("plain"), bEls[".light"].getAttribute("aria-pressed")], [true, "false"], "LightBar plain off");
  bEls[".light"].click();
  equal(bCalls[0], ["light", "turn_on", {}, { entity_id: "light.relay" }], "LightBar toggles on");
  Object.assign(bar, { _pending: null, _seen: null, _hass: { ...bar._hass, states: { "light.relay": { state: "unavailable", attributes: { supported_color_modes: ["onoff"] } } } } });
  bCalls.length = 0; bar._update(); bEls[".light"].click();
  equal([bEls[".light"].disabled, bCalls.length], [true, 0], "LightBar unavailable disabled");
});

test("LightPickerSheet toggles .lp-ic and hides .lp-bar for non-dimmable lights", async () => {
  await withDomMocks(() => {
    const calls = [];
    const mockHass = {
      states: { "light.lamp": { state: "on", attributes: { supported_color_modes: ["onoff"] } } },
      callWS: async () => ({}),
      callService: async (d, s, data, target) => calls.push([d, s, data, target]),
    };
    const picker = new T.LightPickerSheet(mockHass, { zone_id: "z1", lamps: [{ entity_id: "light.lamp", kind: "on_off" }] }, { entity_id: "light.lamp", kind: "on_off" });
    picker._buildDom();
    picker._sync();
    equal([picker._el.bar.hidden, picker._el.iconBtn.getAttribute("aria-pressed")], [true, "true"], "hides .lp-bar when non-dimmable");
    picker._el.iconBtn.click();
    equal(calls[0], ["light", "turn_off", {}, { entity_id: "light.lamp" }], "toggles off");
    picker.lamp = { entity_id: "light.lamp", kind: "plain" };
    picker.hass = { ...mockHass, states: { "light.lamp": { state: "off", attributes: { supported_color_modes: ["brightness"] } } } };
    picker._sync();
    equal(picker._el.bar.hidden, false, "shows .lp-bar when dimmable");
    picker._el.iconBtn.click();
    equal(calls[1], ["light", "turn_on", {}, { entity_id: "light.lamp" }], "toggles on");
  });
});

test("ScenicZhaRoutine uses .ha-sw for automations and .run-btn for scripts", async () => {
  const localRegistry = registry();
  localRegistry.define("ha-switch", class {});
  await withDomMocks(() => {
    const setupRoutine = (entityId, state) => {
      const badge = makeDomNode("span");
      const icon = makeDomNode("ha-icon");
      badge.append(icon);
      const pen = makeDomNode("button");
      const top = makeDomNode("div");
      top.append(badge, pen);
      const last = makeDomNode("div");
      last.querySelector = () => makeDomNode("span");
      const els = { ".badge": badge, ".badge ha-icon": icon, ".name": makeDomNode("div"), ".pen": pen, ".rows": makeDomNode("div"), ".last": last };
      const routine = Object.create(T.ScenicZhaRoutine.prototype);
      const calls = [];
      Object.assign(routine, {
        _config: { entity_id: entityId, sheet: true }, toggleAttribute: () => {},
        _item: () => ({ entity_id: entityId, config_id: "cfg" }), _rowIds: () => [],
        _root: mockShadowRoot(els),
        _hass: { user: { is_admin: true }, states: { [entityId]: state }, callService: async (d, s, data, target) => calls.push([d, s, data, target]) },
      });
      routine._render();
      routine._update();
      return { routine, calls };
    };

    const auto = setupRoutine("automation.evening", { state: "on", attributes: { friendly_name: "Evening" } });
    equal([auto.routine._el.ctrl.localName, auto.routine._el.ctrl.className, auto.routine._el.ctrl.checked], ["ha-switch", "ha-sw", true], "automation ha-switch");
    auto.routine._el.ctrl.checked = false;
    auto.routine._el.ctrl.dispatchEvent({ type: "change" });
    equal(auto.calls[0], ["automation", "turn_off", {}, { entity_id: "automation.evening" }], "toggles automation off");
    auto.routine._hass = { ...auto.routine._hass, states: { "automation.evening": { state: "unavailable", attributes: { friendly_name: "Evening" } } } };
    auto.routine._update();
    equal(auto.routine._el.ctrl.disabled, true, "automation disabled when unavailable");

    const script = setupRoutine("script.movie", { state: "off", attributes: { friendly_name: "Movie" } });
    equal(script.routine._el.ctrl.className, "run-btn", "script .run-btn");
    script.routine._el.ctrl.click();
    equal(script.calls[0], ["script", "turn_on", {}, { entity_id: "script.movie" }], "runs script");
    script.routine._hass = { ...script.routine._hass, states: { "script.movie": { state: "unavailable", attributes: { friendly_name: "Movie" } } } };
    script.routine._update();
    equal(script.routine._el.ctrl.disabled, true, "script disabled when unavailable");
  }, { reg: localRegistry });
});

test("ScenicZhaSceneTile toggles dynamic playback via .pp without re-activating scene", () => {
  const card = makeDomNode("div");
  const ppIcon = makeDomNode("ha-icon");
  const pp = makeDomNode("button");
  pp.querySelector = (sel) => (sel === "ha-icon" ? ppIcon : null);
  const els = { ".icon": makeDomNode("ha-icon"), ".name": makeDomNode("span"), ".t": card, ".t-main": makeDomNode("button"), ".photo": makeDomNode("img"), ".now": makeDomNode("span"), ".pp": pp };
  const tile = Object.create(T.ScenicZhaSceneTile.prototype);
  const calls = [];
  Object.assign(tile, {
    _scene: { key: "savanna_sunset", name: "Savanna sunset", icon: "mdi:weather-sunset", kind: "palette", rgb_colors: [[255, 100, 50], [200, 50, 120]] },
    _config: { zone_id: "1001", select_entity_id: "select.living_scene", room_light: "light.living", dynamic_switch: "switch.living_dynamic" },
    hasAttribute: () => false, _root: mockShadowRoot(els),
    _hass: { states: { "select.living_scene": { state: "Savanna sunset" }, "light.living": { state: "on" }, "switch.living_dynamic": { state: "on" } }, callService: async (d, s, data, target) => calls.push([d, s, data, target]) },
  });
  tile._render();
  tile._update();
  equal([card.classList.contains("run"), card.classList.contains("dyn"), ppIcon.getAttribute("icon")], [true, true, "mdi:pause"], "active dynamic tile");
  pp.click();
  equal(calls, [["switch", "turn_off", {}, { entity_id: "switch.living_dynamic" }]], "pauses playback");
  calls.length = 0;
  tile._hass = { ...tile._hass, states: { ...tile._hass.states, "switch.living_dynamic": { state: "off" } } };
  tile._update();
  equal(ppIcon.getAttribute("icon"), "mdi:play", "shows play when paused");
  pp.click();
  equal(calls, [["switch", "turn_on", {}, { entity_id: "switch.living_dynamic" }]], "resumes playback");
});

test("ScenicZhaSceneTile updates in place on setConfig, skips icon for images, and falls back on error", () => {
  const card = makeDomNode("div");
  const icon = makeDomNode("ha-icon");
  const name = makeDomNode("span");
  const photo = makeDomNode("img");
  const ppIcon = makeDomNode("ha-icon");
  const pp = makeDomNode("button");
  pp.querySelector = (sel) => (sel === "ha-icon" ? ppIcon : null);
  let htmlWrites = 0;
  const baseRoot = mockShadowRoot({ ".icon": icon, ".name": name, ".t": card, ".t-main": makeDomNode("button"), ".photo": photo, ".now": makeDomNode("span"), ".pp": pp });
  const root = {
    querySelector: baseRoot.querySelector,
    get innerHTML() { return baseRoot.html; },
    set innerHTML(v) { htmlWrites += 1; baseRoot.html = v; },
  };
  const tile = Object.create(T.ScenicZhaSceneTile.prototype);
  Object.assign(tile, { hasAttribute: () => false, attachShadow: () => root });
  const scene = { key: "sunset", name: "Sunset", icon: "mdi:weather-sunset", image: "/local/scenic_zha/scenes/sunset.webp" };
  tile.setConfig({ zone_id: "1", scene });

  equal(htmlWrites, 1, "renders shadow DOM once");
  check(!root.innerHTML.includes('loading="lazy"') && !root.innerHTML.includes('decoding="async"'), "tile photo omits lazy/async attributes");
  equal([card.classList.contains("img"), photo.hidden, photo.src, icon.getAttribute("icon")], [true, false, scene.image, null], "image shown without loading ha-icon");

  tile.setConfig({ zone_id: "1", scene: { ...scene, name: "Warm Sunset" } });
  equal([htmlWrites, tile._photo === photo, name.textContent, icon.getAttribute("icon")], [1, true, "Warm Sunset", null], "setConfig updates in place without rebuilding img");

  photo.dispatchEvent({ type: "error" });
  equal([photo.hidden, photo.classList.contains("ready"), card.classList.contains("img"), icon.getAttribute("icon")], [true, false, false, "mdi:weather-sunset"], "error falls back to ha-icon");
});

test("preloadSceneImages marks decoded images ready immediately on ScenicZhaSceneTile", async () => {
  const prevImage = globalThis.Image;
  const created = [];
  globalThis.Image = class {
    constructor() { created.push(this); }
    addEventListener() {}
    decode() { return Promise.resolve(); }
  };
  try {
    const url = "/local/scenic_zha/scenes/preloaded_test.webp";
    T.preloadSceneImages([{ image: url }, { image: url }, { image: "https://bad.example/x.png" }]);
    equal(created.map((i) => [i.src, i.decoding]), [[url, "async"]], "preloads unique safe URLs once");
    await flush();

    const makeTile = (scene, photoProps = {}) => {
      const card = makeDomNode("div");
      const photo = Object.assign(makeDomNode("img"), photoProps);
      const pp = makeDomNode("button");
      pp.querySelector = () => makeDomNode("ha-icon");
      const root = mockShadowRoot({ ".icon": makeDomNode("ha-icon"), ".name": makeDomNode("span"), ".t": card, ".t-main": makeDomNode("button"), ".photo": photo, ".now": makeDomNode("span"), ".pp": pp });
      const tile = Object.create(T.ScenicZhaSceneTile.prototype);
      Object.assign(tile, { hasAttribute: () => false, attachShadow: () => root });
      tile.setConfig({ zone_id: "1", scene });
      return { tile, photo };
    };

    const preloaded = makeTile({ key: "p", name: "Preloaded", image: url });
    equal(preloaded.photo.classList.contains("ready"), true, "preloaded image is immediately .ready");

    const coldUrl = "/local/scenic_zha/scenes/cold_test.webp";
    const cold = makeTile({ key: "c", name: "Cold", image: coldUrl });
    equal(cold.photo.classList.contains("ready"), false, "cold image waits for load");
    cold.photo.dispatchEvent({ type: "load" });
    equal(cold.photo.classList.contains("ready"), true, "cold image becomes .ready on load");

    const complete = makeTile({ key: "k", name: "Complete", image: "/local/scenic_zha/scenes/complete_test.webp" }, { complete: true, naturalWidth: 56 });
    equal(complete.photo.classList.contains("ready"), true, "already-complete image is immediately .ready");
  } finally {
    globalThis.Image = prevImage;
  }
});

test("LightPickerSheet renders effect thumbnails with fallback, preload, and library hydration", async () => {
  await withDomMocks(async () => {
    const prevImage = globalThis.Image;
    const prevSharedData = T.shared.data;
    const preloadedUrl = "/local/scenic_zha/scenes/fx_candle_test.webp";
    const coldUrl = "/local/scenic_zha/scenes/fx_fire_test.webp";
    const zoneFallbackUrl = "/local/scenic_zha/scenes/fx_glisten_test.webp";
    const libHydratedUrl = "/local/scenic_zha/scenes/fx_cosmos_test.webp";
    const created = [];
    globalThis.Image = class {
      constructor() { created.push(this); }
      addEventListener() {}
      decode() { return new Promise(() => {}); }
    };
    const cleanupUrls = [preloadedUrl, coldUrl, zoneFallbackUrl, libHydratedUrl];
    try {
      T.decodedSceneImages.add(preloadedUrl);
      const mockHass = {
        states: { "light.fx": { state: "on", attributes: { supported_color_modes: ["xy"] } } },
        callWS: async (msg) => {
          if (msg.type === "scenic_zha/library") {
            return {
              scenes: [
                { key: "candle", kind: "effect", base: "candle", preset: 1, name: "Candle", image: preloadedUrl },
                { key: "fire", kind: "effect", base: "fire", preset: 1, name: "Fireplace", image: coldUrl },
                { key: "sparkle", kind: "effect", base: "sparkle", preset: 1, name: "Sparkle", image: "https://evil.example/s.webp" },
                { key: "cosmos", kind: "effect", base: "cosmos", preset: 1, name: "Cosmos", image: libHydratedUrl },
              ],
            };
          }
          return null;
        },
      };
      T.shared.data = {
        ...(prevSharedData || {}),
        zone_scenes: {
          z1: [{ key: "glisten", kind: "effect", base: "glisten", name: "Glisten", image: zoneFallbackUrl }],
        },
      };
      const lamp = { entity_id: "light.fx", kind: "color", hue_effects: true };
      const picker = new T.LightPickerSheet(mockHass, { zone_id: "z1", lamps: [lamp] }, lamp);
      picker._caps = T.lampCapabilities(lamp, mockHass.states["light.fx"], picker.zone);
      picker._tab = "effects";
      picker._buildDom();
      picker._sync();

      const fxBtn = (base) => findAll(picker._el.fxGrid, (n) => n.className === "lp-fx-btn" && n.dataset.base === base)[0];
      const findThumb = (btn) => findAll(btn, (n) => n.className === "lp-fx-thumb")[0];
      const findImg = (btn) => findAll(btn, (n) => n.className === "lp-fx-img")[0];
      const findIcon = (btn) => findAll(btn, (n) => n.localName === "ha-icon")[0];

      // Before library loads, glisten picks up safe zone scene image; cosmos has plain icon
      equal([fxBtn("glisten").classList.contains("has-img"), findImg(fxBtn("glisten"))?.src], [true, zoneFallbackUrl], "falls back to zone effect base image before library load");
      equal([fxBtn("cosmos").classList.contains("has-img"), Boolean(findThumb(fxBtn("cosmos")))], [false, false], "no thumbnail before library load when not in zone");

      // Hydrate from library -> preloads base effect images and rebuilds grid
      await picker._ensureLibrary();
      check(created.some((i) => i.src === libHydratedUrl), "_ensureLibrary preloads library effect base images");
      check(created.every((i) => !i.src.startsWith("https://")), "unsafe URLs are not preloaded");

      // Preloaded image is immediately .ready and hides fallback ha-icon
      const candleBtn = fxBtn("candle");
      equal([candleBtn.classList.contains("has-img"), findIcon(candleBtn).hidden, findImg(candleBtn).classList.contains("ready")], [true, true, true], "decoded image renders .ready immediately with hidden ha-icon");

      // Cold image waits for load, adds to decodedSceneImages, then sets .ready
      const fireBtn = fxBtn("fire");
      const fireImg = findImg(fireBtn);
      equal([fireBtn.classList.contains("has-img"), fireImg.classList.contains("ready"), T.decodedSceneImages.has(coldUrl)], [true, false, false], "cold image waits for load");
      fireImg.dispatchEvent({ type: "load" });
      equal([fireImg.classList.contains("ready"), T.decodedSceneImages.has(coldUrl)], [true, true], "load marks .ready and caches URL");

      // Library-only effect (not added to zone) receives its thumbnail
      const cosmosBtn = fxBtn("cosmos");
      equal([cosmosBtn.classList.contains("has-img"), findImg(cosmosBtn)?.src], [true, libHydratedUrl], "library hydration adds thumbnail for unoffered effect");

      // Unsafe URL and missing image stay plain ha-icon
      for (const base of ["sparkle", "prism"]) {
        const plain = fxBtn(base);
        equal([plain.classList.contains("has-img"), Boolean(findThumb(plain)), findIcon(plain).hidden], [false, false, false], `${base} uses plain ha-icon`);
      }

      // Error falls back cleanly to ha-icon
      const cosmosThumb = findThumb(cosmosBtn);
      findImg(cosmosBtn).dispatchEvent({ type: "error" });
      equal([cosmosBtn.classList.contains("has-img"), cosmosThumb.hidden, findIcon(cosmosBtn).hidden], [false, true, false], "image error falls back to ha-icon");
    } finally {
      for (const u of cleanupUrls) T.decodedSceneImages.delete(u);
      T.shared.data = prevSharedData;
      globalThis.Image = prevImage;
    }
  });
});

test("SceneEditor supports scope switching, Reset, and live previewed reset (B5)", async () => {
  await withDomMocks(async () => {
    const globalScene = {
      key: "natural_light", source: "builtin", kind: "smart", name: "Natural light", global_customized: true, transition: 120,
      slots: [{ kind: "time", scene_key: "energize", hour: 7, minute: 0 }, { kind: "sunset", scene_key: "relax", offset_minutes: 0 }],
    };
    const edGlobal = new T.SceneEditor({ callWS: async () => null }, { zone_id: "9" }, globalScene, null, null, { mode: "edit", library: [] });
    Object.assign(edGlobal, { options: [["energize", "Energize"], ["relax", "Relax"]], resetBtn: { hidden: false, textContent: "" } });
    renderEditor(edGlobal);
    equal([edGlobal.scope, edGlobal.resetBtn.hidden, edGlobal.resetBtn.textContent], ["global", false, "Reset to built-in"], "global defaults");
    equal(findAll(edGlobal.body, (n) => n.localName === "input" && n.className === "grow")[0].disabled, true, "Name disabled on global scope");
    let saved = null;
    edGlobal.send = (msg, startScene) => (saved = { msg, startScene });
    edGlobal.save();
    equal([saved.msg.scope, "name" in saved.msg], ["global", false], "global save omits name");

    findAll(edGlobal.body, (n) => n.className === "seg-btn")[0].onclick();
    clearTimeout(edGlobal.timer);
    equal([edGlobal.scope, edGlobal.resetBtn.hidden], ["zone", true], "switches to zone scope");
    equal(findAll(edGlobal.body, (n) => n.localName === "input" && n.className === "grow")[0].disabled, false, "Name enabled on zone scope");
    edGlobal.save();
    equal([saved.msg.scope, saved.msg.name], ["zone", "Natural light"], "zone save includes name");

    const roomScene = {
      key: "relax", source: "builtin", kind: "standard", name: "Cozy Sofa", default_name: "Relax",
      customized: true, global_customized: true, rgb_colors: [[255, 180, 100]], brightness: [50],
      color_temperature: { kelvin: 2200, brightness: 50 },
    };
    const edRoom = new T.SceneEditor({ callWS: async () => null }, { zone_id: "9" }, roomScene, null, null, { mode: "edit" });
    Object.assign(edRoom, { resetBtn: { hidden: false, textContent: "" } });
    renderEditor(edRoom);
    equal([edRoom.scope, edRoom.resetBtn.textContent], ["zone", "Reset"], "zone override default");
    const roomRadios = findAll(edRoom.body, (n) => n.className === "seg-btn");
    roomRadios[1].onclick();
    clearTimeout(edRoom.timer);
    equal(findAll(edRoom.body, (n) => n.localName === "input" && n.className === "grow")[0].value, "Relax", "global scope shows default_name");

    const origCreate = document.createElement;
    document.createElement = (tag) => {
      const el = origCreate(tag);
      if (tag === "scenic-zha-sheet") el.open = (opts) => findAll(opts?.footer || el, (n) => n.textContent === "Reset")[0]?.onclick();
      return el;
    };
    let sentReset = null;
    edRoom.send = (msg, startScene) => (sentReset = { msg, startScene });
    await edRoom.resetOverride();
    equal(sentReset, { msg: { type: "scenic_zha/save_zone_scene", zone_id: "9", scene_key: "relax", scope: "global", reset: true }, startScene: false }, "non-live global reset");

    // B5: live previewed static scene does NOT call endPreview before send and passes startScene = true.
    const prevData = T.shared.data;
    try {
      T.shared.data = { zone_scenes: { 9: [{ key: "relax", name: "Cozy Sofa", kind: "standard" }] } };
      let endedEarly = false;
      Object.assign(edRoom, {
        hass: { states: { "select.r": { state: "Cozy Sofa" } } },
        selectEntityId: "select.r", previewed: true, hasLights: true,
        endPreview: async () => { endedEarly = true; },
      });
      await edRoom.resetOverride();
      equal([endedEarly, sentReset.startScene], [false, true], "B5 defers endPreview and passes startScene=true");
    } finally {
      T.shared.data = prevData;
    }

    roomRadios[0].onclick();
    clearTimeout(edRoom.timer);
    edRoom.render();
    equal(findAll(edRoom.body, (n) => n.localName === "input" && n.className === "grow")[0].value, "Cozy Sofa", "restores room name");
  }, { create: makeSheetDom });
});

test("mergeAutomationOrder, formatClockTime, formatSolarOffset, formatWeekdays, formatRoutineSummary, and automationIcon", () => {
  equal(T.mergeAutomationOrder([], ["automation.c", "automation.a"], ["automation.a", "automation.b", "automation.c"]), ["automation.c", "automation.b", "automation.a"], "first merge");
  equal(T.mergeAutomationOrder(["automation.c", "automation.b", "automation.a"], ["automation.a", "automation.b"], ["automation.a", "automation.b", "automation.c"]), ["automation.c", "automation.a", "automation.b"], "swap subset");
  equal(T.mergeAutomationOrder(["automation.a"], [], ["automation.a"]), [], "empty clears");

  equal(T.formatClockTime("07:05", { locale: { language: "en-GB", time_format: "24" } }), "07:05", "24h");
  check(/7:05/.test(T.formatClockTime("07:05", { locale: { language: "en-US", time_format: "12" } })) && /am/i.test(T.formatClockTime("07:05", { locale: { language: "en-US", time_format: "12" } })), "12h am");
  check(/11:00/.test(T.formatClockTime("23:00", { locale: { language: "en-US", time_format: "12" } })) && /pm/i.test(T.formatClockTime("23:00", { locale: { language: "en-US", time_format: "12" } })), "12h pm");

  for (const [ev, off, want] of [["sunset", 0, "Sunset"], ["sunset", -3600, "Sunset \u22121h"], ["sunset", -5400, "Sunset \u22121h 30m"], ["sunrise", 900, "Sunrise +15m"]]) {
    equal(T.formatSolarOffset(ev, off), want, want);
  }
  for (const [days, want] of [
    [[], "No days"], [["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "Every day"],
    [["mon", "tue", "wed", "thu", "fri"], "Weekdays"], [["sat", "sun"], "Weekends"],
    [["sun", "mon", "tue", "wed", "thu"], "Sun\u2013Thu"], [["mon", "tue", "wed", "fri"], "Mon\u2013Wed, Fri"],
    [["tue", "thu"], "Tue, Thu"],
  ]) {
    equal(T.formatWeekdays(days), want, want);
  }

  const hass24 = {
    locale: { language: "en-GB", time_format: "24" },
    states: {
      "input_datetime.wake": { state: "2026-12-27 06:45:00" },
      "input_number.sunset_min": { state: "30" },
      "input_boolean.use_nl": { state: "off" },
      "input_datetime.bad": { state: "unavailable" },
    },
  };
  const summaryCases = [
    [{ kind: "wake_up", time: { value: "07:00", helper: "input_datetime.wake" }, weekdays: ["mon", "tue", "wed", "thu", "fri"] }, undefined, "06:45 \u00b7 Weekdays"],
    [{ kind: "wake_up", time: { value: "07:00", helper: "input_datetime.bad" }, weekdays: ["sat", "sun"] }, undefined, "07:00 \u00b7 Weekends"],
    [{ kind: "bedtime", time: { value: "23:00" }, weekdays: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] }, "1003", "23:00 \u00b7 Every day"],
    [{ kind: "nightlight", scene: { label: "Nightlight", by_zone: { 1003: "Soft Glow" } }, auto_off: { value: true }, auto_off_minutes: { value: 30 } }, "1003", "Soft Glow \u00b7 30 min"],
    [{ kind: "nightlight", scene: { label: "Nightlight" }, auto_off: { value: true, helper: "input_boolean.use_nl" }, auto_off_minutes: { value: 30 } }, "1003", "Nightlight"],
    [{ kind: "evening_lights", offset_sec: { value: -3600, helper: "input_number.sunset_min" } }, undefined, "Sunset \u221230m \u00b7 Every day"],
    [{ kind: "coming_home", offset_sec: { value: -3600 } }, undefined, "After sunset \u22121h"],
    [{ kind: "coming_home", offset_sec: { value: 0 } }, undefined, "After sunset"],
    [{ kind: "leaving_home", target_label: "Whole House" }, undefined, "Turn off Whole House"],
    [{ kind: "leaving_home" }, undefined, "Turn off lights"],
    [{ kind: "away", offset_sec: 0, stop_time: { value: "23:00" } }, undefined, "Sunset\u201323:00"],
    [{ kind: "schedule", triggers: [{ kind: "time", value: "22:30" }], workday: "on" }, undefined, "22:30 \u00b7 Workdays"],
    [{ kind: "schedule", triggers: [{ kind: "time", helper: "input_datetime.bad" }] }, undefined, ""],
  ];
  for (const [summary, zoneId, want] of summaryCases) {
    equal(T.formatRoutineSummary({ summary }, { hass: hass24, zoneId }), want, `${summary.kind}: ${want}`);
  }

  equal(T.summaryHelperIds({ kind: "nightlight", auto_off: { value: true, helper: "input_boolean.nl" }, auto_off_minutes: { value: 30, helper: "input_number.nl_min" } }), ["input_boolean.nl", "input_number.nl_min"], "summaryHelperIds");
  equal(T.automationIcon("automation.custom_nl_name", { attributes: {} }, { kind: "wake_up" }), "mdi:weather-sunset-up", "summary kind icon");
  equal(T.automationIcon("automation.custom_nl_name", { attributes: {} }, { kind: "nightlight" }), "mdi:weather-night", "nightlight kind icon");
  equal(T.automationIcon("automation.wake_up", { attributes: { icon: "mdi:alarm" } }, { kind: "wake_up" }), "mdi:alarm", "explicit icon wins");
});

// ---- Lifecycle regressions (B17, B18) ----------------------------------------

test("ScenicZhaLightTile plug toggles on icon click and opens more-info on card click", () => {
  const els = { ".lt": makeDomNode("div"), ".light": makeDomNode("button"), ".meta": makeDomNode("button"), ".lamp-ic": makeDomNode("ha-icon"), ".name": makeDomNode("span"), ".state": makeDomNode("span") };
  const attrs = new Set();
  const events = [];
  let toggles = 0;
  const tile = Object.create(ScenicZhaLightTile.prototype);
  Object.assign(tile, {
    _config: { entity: "switch.xmas_tree", plug: true },
    _root: mockShadowRoot(els),
    _clearDragged() {},
    _clearDragTimer() {},
    _toggle() { toggles++; },
    hasAttribute: (k) => attrs.has(k),
    dispatchEvent: (ev) => { events.push([ev.type, ev.detail]); return true; },
  });
  tile._render();
  els[".light"].dispatchEvent({ type: "click" });
  els[".meta"].dispatchEvent({ type: "click" });
  els[".lt"].dispatchEvent({ type: "click", target: { closest: () => null } });
  equal([toggles, events], [1, [["hass-more-info", { entityId: "switch.xmas_tree" }], ["hass-more-info", { entityId: "switch.xmas_tree" }]]], "normal clicks");
  attrs.add("editing");
  els[".light"].dispatchEvent({ type: "click" });
  els[".meta"].dispatchEvent({ type: "click" });
  els[".lt"].dispatchEvent({ type: "click", target: { closest: () => null } });
  equal([toggles, events.length], [1, 2], "ignored while editing");
});

// ---- Sheet pull-tab & drag-down-to-dismiss -----------------------------------

const matchesSheetSkipSelector = (el, sel) => {
  if (!el || typeof el !== "object") return false;
  return sel.split(",").map((s) => s.trim()).filter(Boolean).some((part) => {
    const attrMatch = /^\[([^=\]]+)(?:="([^"]*)")?\]$/.exec(part);
    if (attrMatch) {
      const val = el.getAttribute?.(attrMatch[1]) ?? null;
      return attrMatch[2] === undefined ? val !== null : val === attrMatch[2];
    }
    if (part.startsWith(".")) return Boolean(el.classList?.contains(part.slice(1)));
    return String(el.localName || "").toLowerCase() === part.toLowerCase();
  });
};

function makeSheetControl(tag, { cls = "", attrs = {}, scrollTop = 0 } = {}) {
  const el = makeDomNode(tag);
  el.tagName = tag.toUpperCase();
  el.scrollTop = scrollTop;
  if (cls) el.classList.add(...cls.split(/\s+/).filter(Boolean));
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  el.matches = (sel) => matchesSheetSkipSelector(el, sel);
  return el;
}

const makePointerEv = (type, target, { pointerId = 1, button = 0, isPrimary = true, clientX = 50, clientY = 100, timeStamp = 0 } = {}) => ({
  type,
  target,
  currentTarget: target,
  pointerId,
  button,
  isPrimary,
  clientX,
  clientY,
  timeStamp,
  defaultPrevented: false,
  preventDefault() { this.defaultPrevented = true; },
  stopPropagation() {},
});

const makeTouchEv = (type, target, { touches = [], changedTouches = touches, path = [target], timeStamp = 0, cancelable = true } = {}) => {
  const ev = {
    type,
    target,
    touches,
    changedTouches,
    timeStamp,
    cancelable,
    defaultPrevented: false,
    composedPath: () => path,
    stopPropagation() {},
  };
  ev.preventDefault = function () {
    ev.defaultPrevented = true;
    this.defaultPrevented = true;
  };
  return ev;
};

const touchPt = (clientX, clientY, identifier = 1) => ({ clientX, clientY, identifier });

async function withSheetEnv(fn, { mobile = true, reduced = false, height = 400 } = {}) {
  const prevAttachShadow = HTMLElement.prototype.attachShadow;
  const prevDispatch = HTMLElement.prototype.dispatchEvent;
  const prevRemove = HTMLElement.prototype.remove;
  const prevMatchMedia = window.matchMedia;
  const prevWinAdd = window.addEventListener;
  const prevWinRemove = window.removeEventListener;
  const prevSetTimeout = globalThis.setTimeout;
  const prevClearTimeout = globalThis.clearTimeout;

  const dialog = makeDomNode("dialog");
  const grab = makeDomNode("div");
  grab.classList.add("grab");
  const title = makeDomNode("h2");
  const body = makeDomNode("div");
  body.classList.add("body");
  const foot = makeDomNode("div");
  foot.classList.add("foot");
  dialog.append(grab, title, body, foot);
  dialog.open = false;
  dialog.style.transform = "";
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; dialog.dispatchEvent({ type: "close" }); };
  dialog.getBoundingClientRect = () => ({ height });
  const captures = { set: [], release: [] };
  grab.setPointerCapture = (id) => captures.set.push(id);
  grab.releasePointerCapture = (id) => captures.release.push(id);
  title.setPointerCapture = (id) => captures.set.push(id);
  title.releasePointerCapture = (id) => captures.release.push(id);

  const root = mockShadowRoot({ dialog, ".grab": grab, h2: title, ".body": body, ".foot": foot });
  const winListeners = new Map();
  const timers = new Map();
  let nextTimer = 1;

  HTMLElement.prototype.attachShadow = function () {
    this.shadowRoot = root;
    return root;
  };
  HTMLElement.prototype.dispatchEvent = () => true;
  HTMLElement.prototype.remove = function () { this._removed = true; };
  window.matchMedia = (query) => ({
    matches: query.includes("600px") ? mobile : query.includes("reduce") ? reduced : false,
  });
  window.addEventListener = (type, fn, opts) => {
    if (!winListeners.has(type)) winListeners.set(type, []);
    if (opts?.once) {
      const entry = (ev) => {
        window.removeEventListener(type, fn);
        fn(ev);
      };
      entry._orig = fn;
      winListeners.get(type).push(entry);
    } else {
      winListeners.get(type).push(fn);
    }
  };
  window.removeEventListener = (type, fn) => {
    const list = winListeners.get(type);
    if (!list) return;
    winListeners.set(type, list.filter((entry) => entry !== fn && entry._orig !== fn));
  };
  globalThis.setTimeout = (cb, ms = 0) => {
    const id = nextTimer++;
    timers.set(id, { cb, ms });
    return id;
  };
  globalThis.clearTimeout = (id) => { timers.delete(id); };

  const dispatchWin = (ev) => {
    for (const handler of [...(winListeners.get(ev.type) || [])]) handler(ev);
  };
  const activeWinListeners = () => {
    let count = 0;
    for (const list of winListeners.values()) count += list.length;
    return count;
  };
  const activeTimers = () => timers.size;
  const runTimers = (pred = () => true) => {
    const entries = [...timers.entries()].filter(([, t]) => pred(t));
    for (const [id, t] of entries) {
      if (timers.delete(id)) t.cb();
    }
  };

  const sheet = new T.ScenicZhaSheet();
  try {
    return await fn({
      sheet,
      dialog,
      grab,
      title,
      body,
      foot,
      winListeners,
      dispatchWin,
      activeWinListeners,
      activeTimers,
      runTimers,
      captures,
    });
  } finally {
    if (prevAttachShadow === undefined) delete HTMLElement.prototype.attachShadow;
    else HTMLElement.prototype.attachShadow = prevAttachShadow;
    if (prevDispatch === undefined) delete HTMLElement.prototype.dispatchEvent;
    else HTMLElement.prototype.dispatchEvent = prevDispatch;
    if (prevRemove === undefined) delete HTMLElement.prototype.remove;
    else HTMLElement.prototype.remove = prevRemove;
    if (prevMatchMedia === undefined) delete window.matchMedia;
    else window.matchMedia = prevMatchMedia;
    if (prevWinAdd === undefined) delete window.addEventListener;
    else window.addEventListener = prevWinAdd;
    if (prevWinRemove === undefined) delete window.removeEventListener;
    else window.removeEventListener = prevWinRemove;
    globalThis.setTimeout = prevSetTimeout;
    globalThis.clearTimeout = prevClearTimeout;
  }
}

function dragPointer({ target, dispatchWin, startY = 100, lockY = 110, endY = 240, moveTs = 400, endTs = moveTs + 10 }) {
  target.dispatchEvent(makePointerEv("pointerdown", target, { clientY: startY, timeStamp: 0 }));
  dispatchWin(makePointerEv("pointermove", target, { clientY: lockY, timeStamp: 10 }));
  const moveEv = makePointerEv("pointermove", target, { clientY: endY, timeStamp: moveTs });
  dispatchWin(moveEv);
  dispatchWin(makePointerEv("pointerup", target, { clientY: endY, timeStamp: endTs }));
  return moveEv;
}

function dragTouch({ body, path = [body], startX = 50, startY = 100, lockX = 50, lockY = 110, endX = 50, endY = 240, moveTs = 400, endTs = moveTs + 10, release = true }) {
  const target = path[0];
  body.dispatchEvent(makeTouchEv("touchstart", target, { touches: [touchPt(startX, startY)], path, timeStamp: 0 }));
  const lockEv = makeTouchEv("touchmove", target, { touches: [touchPt(lockX, lockY)], path, timeStamp: 10 });
  body.dispatchEvent(lockEv);
  const moveEv = makeTouchEv("touchmove", target, { touches: [touchPt(endX, endY)], path, timeStamp: moveTs });
  body.dispatchEvent(moveEv);
  if (release) {
    body.dispatchEvent(makeTouchEv("touchend", target, { touches: [], changedTouches: [touchPt(endX, endY)], path, timeStamp: endTs }));
  }
  return { lockEv, moveEv };
}

test("shouldDismissSheetDrag enforces height-clamped thresholds and flick velocity", () => {
  equal([
    T.shouldDismissSheetDrag(0, 2, 400),
    T.shouldDismissSheetDrag(-10, 2, 400),
  ], [false, false], "non-positive dy");
  equal([
    T.shouldDismissSheetDrag(119, 0.1, 700),
    T.shouldDismissSheetDrag(120, 0.1, 700),
  ], [false, true], "tall sheet clamped at 120");
  equal([
    T.shouldDismissSheetDrag(66, 0.1, 240),
    T.shouldDismissSheetDrag(67, 0.1, 240),
  ], [false, true], "short sheet uses 0.28 height");
  equal([
    T.shouldDismissSheetDrag(47, 0.1, 100),
    T.shouldDismissSheetDrag(48, 0.1, 100),
  ], [false, true], "very short sheet clamped at 48");
  equal([
    T.shouldDismissSheetDrag(24, 0.51, 700),
    T.shouldDismissSheetDrag(24, 0.5, 700),
    T.shouldDismissSheetDrag(23, 1.5, 700),
    T.shouldDismissSheetDrag(80, 0.1, 700),
  ], [true, false, false, false], "flick velocity and slow drag");
  equal([
    T.shouldDismissSheetDrag(111, 0.1, 0),
    T.shouldDismissSheetDrag(112, 0.1, 0),
  ], [false, true], "fallback height 400");
});

test("ScenicZhaSheet grab handle and h2 pointer drags dismiss, snap back, and suppress stray backdrop click", async () => {
  await withSheetEnv(({ sheet, dialog, grab, dispatchWin, activeWinListeners, activeTimers }) => {
    sheet.open({ title: "Demo", dragDismiss: true });
    check(dialog.classList.contains("draggable"), "draggable class added");
    dragPointer({ target: grab, dispatchWin, endY: 240, moveTs: 400 });
    equal([dialog.open, sheet._dismissedByUser, dialog.classList.contains("dismissing"), activeWinListeners(), activeTimers()], [false, true, false, 0, 0], "reduced motion closes immediately");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, grab, dispatchWin, activeWinListeners, activeTimers, captures }) => {
    sheet.open({ title: "Demo" });
    grab.dispatchEvent(makePointerEv("pointerdown", grab, { clientY: 100, timeStamp: 0 }));
    dispatchWin(makePointerEv("pointermove", grab, { clientY: 110, timeStamp: 10 }));
    dispatchWin(makePointerEv("pointermove", grab, { clientY: 240, timeStamp: 400 }));
    check(dialog.classList.contains("dragging"), "dragging class active");
    equal(captures.set, [1], "captures pointer during drag");
    equal(dialog.style.transform, "translateY(136px)", "translates during drag");
    const midAlpha = Number(dialog.style.getPropertyValue("--sheet-backdrop-alpha"));
    check(midAlpha > 0 && midAlpha < 1, `unexpected backdrop alpha ${midAlpha}`);

    dispatchWin(makePointerEv("pointerup", grab, { clientY: 240, timeStamp: 410 }));
    equal(captures.release, [1], "releases pointer on pointerup");
    check(dialog.classList.contains("dismissing"), "dismissing class added");
    equal([dialog.open, dialog.style.transform, dialog.style.getPropertyValue("--sheet-backdrop-alpha")], [true, "translateY(100%)", "0"], "animates out before closing");

    dialog.dispatchEvent({ type: "transitionend", target: dialog, propertyName: "opacity" });
    dialog.dispatchEvent({ type: "transitionend", target: grab, propertyName: "transform" });
    check(dialog.open, "ignores non-transform and wrong-target transitionend");

    dialog.dispatchEvent({ type: "transitionend", target: dialog, propertyName: "transform" });
    equal([dialog.open, sheet._dismissedByUser, dialog.classList.contains("dragging"), dialog.classList.contains("dismissing"), dialog.style.transform, dialog.style.getPropertyValue("--sheet-backdrop-alpha"), activeWinListeners(), activeTimers()], [false, true, false, false, "", "", 0, 0], "closes on transform transitionend");
  }, { mobile: true, reduced: false, height: 400 });

  await withSheetEnv(({ sheet, dialog, grab, dispatchWin, runTimers, activeWinListeners, activeTimers }) => {
    sheet.open({ title: "Demo" });
    dragPointer({ target: grab, dispatchWin, endY: 240, moveTs: 400 });
    check(dialog.open && dialog.classList.contains("dismissing"), "waits for transitionend or fallback timer");
    runTimers((t) => t.ms >= 200);
    equal([dialog.open, sheet._dismissedByUser, activeWinListeners(), activeTimers()], [false, true, 0, 0], "fallback timer closes sheet");
  }, { mobile: true, reduced: false, height: 400 });

  await withSheetEnv(({ sheet, dialog, grab, dispatchWin, runTimers, activeTimers }) => {
    sheet.open({ title: "Demo" });
    dragPointer({ target: grab, dispatchWin, endY: 160, moveTs: 310 });
    equal([dialog.open, sheet._dismissedByUser, dialog.classList.contains("settling"), dialog.style.transform, dialog.style.getPropertyValue("--sheet-backdrop-alpha")], [true, false, true, "translateY(0)", ""], "short drag snaps back");

    dialog.dispatchEvent({ type: "click", target: dialog });
    equal([dialog.open, sheet._dismissedByUser], [true, false], "suppresses stray backdrop click");

    runTimers((t) => t.ms === 0);
    dialog.dispatchEvent({ type: "transitionend", target: dialog, propertyName: "transform" });
    equal([dialog.classList.contains("settling"), dialog.style.transform, activeTimers()], [false, "", 0], "settling resets cleanly");

    dialog.dispatchEvent({ type: "click", target: dialog });
    equal([dialog.open, sheet._dismissedByUser], [false, true], "subsequent real backdrop click dismisses");
  }, { mobile: true, reduced: false, height: 400 });

  await withSheetEnv(({ sheet, dialog, title, dispatchWin }) => {
    sheet.open({ title: "Header Drag" });
    dragPointer({ target: title, dispatchWin, endY: 240, moveTs: 400 });
    equal([dialog.open, sheet._dismissedByUser], [false, true], "h2 drag dismisses sheet");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, grab, dispatchWin }) => {
    sheet.open({ title: "QuickFlick" });
    grab.dispatchEvent(makePointerEv("pointerdown", grab, { clientY: 100, timeStamp: 0 }));
    dispatchWin(makePointerEv("pointermove", grab, { clientY: 170, timeStamp: 16 }));
    dispatchWin(makePointerEv("pointerup", grab, { clientY: 170, timeStamp: 20 }));
    equal([dialog.open, sheet._dismissedByUser], [false, true], "1-frame fast flick on grab dismisses");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, grab, dispatchWin, captures }) => {
    sheet.open({ title: "UpwardGrab" });
    grab.dispatchEvent(makePointerEv("pointerdown", grab, { clientY: 100, timeStamp: 0 }));
    dispatchWin(makePointerEv("pointermove", grab, { clientY: 80, timeStamp: 20 }));
    check(!dialog.classList.contains("dragging"), "upward grab drag does not enter dragging");
    equal(captures.set, [], "upward grab drag does not capture pointer");
    dispatchWin(makePointerEv("pointerup", grab, { clientY: 80, timeStamp: 30 }));
    equal(captures.set, [], "upward grab release leaves pointer uncaptured");
    dialog.dispatchEvent({ type: "click", target: dialog });
    equal([dialog.open, sheet._dismissedByUser], [false, true], "upward grab drag does not suppress backdrop click");
  }, { mobile: true, reduced: false, height: 400 });
});

test("ScenicZhaSheet body touch drag dismisses from scrollTop 0 and respects scroll/control conflicts", async () => {
  await withSheetEnv(({ sheet, dialog, body }) => {
    sheet.open({ title: "Touch" });
    const { moveEv } = dragTouch({ body, endY: 240, moveTs: 400, release: false });
    check(moveEv.defaultPrevented, "prevents default while dragging body");
    check(dialog.classList.contains("dragging"), "locks body touch drag");
    equal(dialog.style.transform, "translateY(132px)", "translates dialog on touch drag");
    check(Number(dialog.style.getPropertyValue("--sheet-backdrop-alpha")) < 1, "fades backdrop on touch drag");
    body.dispatchEvent(makeTouchEv("touchend", body, { touches: [], changedTouches: [touchPt(50, 240)], path: [body], timeStamp: 410 }));
    equal([dialog.open, sheet._dismissedByUser], [false, true], "threshold touch drag dismisses");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, body }) => {
    sheet.open({ title: "Flick" });
    dragTouch({ body, endY: 150, moveTs: 40, endTs: 45 });
    equal([dialog.open, sheet._dismissedByUser], [false, true], "fast downward touch flick dismisses");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, body }) => {
    sheet.open({ title: "QuickTouchFlick" });
    body.dispatchEvent(makeTouchEv("touchstart", body, { touches: [touchPt(50, 100)], path: [body], timeStamp: 0 }));
    body.dispatchEvent(makeTouchEv("touchmove", body, { touches: [touchPt(50, 170)], path: [body], timeStamp: 16 }));
    body.dispatchEvent(makeTouchEv("touchend", body, { touches: [], changedTouches: [touchPt(50, 170)], path: [body], timeStamp: 20 }));
    equal([dialog.open, sheet._dismissedByUser], [false, true], "1-frame fast flick on body dismisses");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, body }) => {
    body.scrollTop = 25;
    sheet.open({ title: "Scrolled" });
    const { moveEv } = dragTouch({ body, endY: 260, moveTs: 400 });
    equal([moveEv.defaultPrevented, dialog.open, dialog.classList.contains("dragging"), dialog.style.transform], [false, true, false, ""], "ignores drag when body.scrollTop > 0");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, body }) => {
    const inner = makeSheetControl("div", { scrollTop: 40 });
    sheet.open({ title: "Nested Scroll" });
    const { moveEv } = dragTouch({ body, path: [inner, body, dialog], endY: 260, moveTs: 400 });
    equal([moveEv.defaultPrevented, dialog.open, dialog.classList.contains("dragging")], [false, true, false], "ignores drag when nested scroller has scrollTop > 0");
  }, { mobile: true, reduced: true, height: 400 });

  const skipCases = [
    ["input", () => makeSheetControl("input")],
    [".lp-wheel", () => makeSheetControl("div", { cls: "lp-wheel" })],
    [".lp-ct-disc", () => makeSheetControl("div", { cls: "lp-ct-disc" })],
    ['[role="slider"]', () => makeSheetControl("div", { attrs: { role: "slider" } })],
    ["ha-switch", () => makeSheetControl("ha-switch")],
  ];
  for (const [label, makeTarget] of skipCases) {
    await withSheetEnv(({ sheet, dialog, body }) => {
      const control = makeTarget();
      const shadowBoundary = { host: makeSheetControl("custom-control") };
      sheet.open({ title: label });
      const { moveEv } = dragTouch({ body, path: [control, shadowBoundary, body, dialog], endY: 260, moveTs: 400 });
      equal([moveEv.defaultPrevented, dialog.open, dialog.classList.contains("dragging")], [false, true, false], `ignores touch on ${label}`);
    }, { mobile: true, reduced: true, height: 400 });
  }

  await withSheetEnv(({ sheet, dialog, body }) => {
    sheet.open({ title: "Upward" });
    const { moveEv } = dragTouch({ body, lockY: 85, endY: 20, moveTs: 120 });
    equal([moveEv.defaultPrevented, dialog.open, dialog.classList.contains("dragging")], [false, true, false], "ignores upward vertical scroll");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, body }) => {
    sheet.open({ title: "Horizontal" });
    const { moveEv } = dragTouch({ body, lockX: 80, lockY: 110, endX: 140, endY: 125, moveTs: 120 });
    equal([moveEv.defaultPrevented, dialog.open, dialog.classList.contains("dragging")], [false, true, false], "ignores horizontal carousel swipe");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, body }) => {
    sheet.open({ title: "MultiTouch" });
    body.dispatchEvent(makeTouchEv("touchstart", body, { touches: [touchPt(50, 100, 1), touchPt(90, 100, 2)], path: [body], timeStamp: 0 }));
    const moveEv = makeTouchEv("touchmove", body, { touches: [touchPt(50, 240, 1), touchPt(90, 240, 2)], path: [body], timeStamp: 100 });
    body.dispatchEvent(moveEv);
    body.dispatchEvent(makeTouchEv("touchend", body, { touches: [], changedTouches: [touchPt(50, 240, 1)], path: [body], timeStamp: 110 }));
    equal([moveEv.defaultPrevented, dialog.open, dialog.classList.contains("dragging")], [false, true, false], "ignores multi-touch gesture");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, body }) => {
    sheet.open({ title: "MidDragMultiTouch" });
    dragTouch({ body, endY: 240, moveTs: 400, release: false });
    check(dialog.classList.contains("dragging"), "started dragging before second finger");
    body.dispatchEvent(makeTouchEv("touchmove", body, { touches: [touchPt(50, 240, 1), touchPt(90, 240, 2)], path: [body], timeStamp: 410 }));
    equal([dialog.open, sheet._dismissedByUser, dialog.classList.contains("dragging"), dialog.style.transform], [true, false, false, ""], "mid-drag second finger cancels cleanly without closing");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, body }) => {
    sheet.open({ title: "Cancel" });
    dragTouch({ body, endY: 240, moveTs: 400, release: false });
    check(dialog.classList.contains("dragging"), "started dragging before cancel");
    body.dispatchEvent(makeTouchEv("touchcancel", body, { touches: [], path: [body], timeStamp: 410 }));
    equal([dialog.open, sheet._dismissedByUser, dialog.classList.contains("dragging"), dialog.style.transform], [true, false, false, ""], "touchcancel resets drag state without closing");
  }, { mobile: true, reduced: true, height: 400 });
});

test("ScenicZhaSheet drag honors beforeClose, dragDismiss opt-out, and desktop width", async () => {
  await withSheetEnv(async ({ sheet, dialog, grab, dispatchWin }) => {
    const reasons = [];
    sheet.open({ title: "Guard", beforeClose: (reason) => { reasons.push(reason); return false; } });
    dragPointer({ target: grab, dispatchWin, endY: 240, moveTs: 400 });
    await flush();
    equal([reasons, dialog.open, sheet._dismissedByUser, dialog.classList.contains("dragging"), dialog.style.transform], [["drag"], true, false, false, ""], "beforeClose false keeps sheet open and resets style");
  }, { mobile: true, reduced: false, height: 400 });

  await withSheetEnv(async ({ sheet, dialog, grab, dispatchWin }) => {
    const reasons = [];
    sheet.open({ title: "Guard", beforeClose: async (reason) => { reasons.push(reason); return true; } });
    dragPointer({ target: grab, dispatchWin, endY: 240, moveTs: 400 });
    await flush();
    equal([reasons, dialog.open, sheet._dismissedByUser], [["drag"], false, true], "beforeClose true closes sheet");
  }, { mobile: true, reduced: false, height: 400 });

  await withSheetEnv(({ sheet, dialog, grab, body, dispatchWin, activeWinListeners }) => {
    sheet.open({ title: "NoDrag", dragDismiss: false });
    check(!dialog.classList.contains("draggable"), "draggable class omitted when dragDismiss is false");
    dragPointer({ target: grab, dispatchWin, endY: 260, moveTs: 400 });
    const { moveEv } = dragTouch({ body, endY: 260, moveTs: 400 });
    equal([dialog.open, dialog.classList.contains("dragging"), moveEv.defaultPrevented, activeWinListeners()], [true, false, false, 0], "dragDismiss false ignores grab and body drags");
  }, { mobile: true, reduced: true, height: 400 });

  await withSheetEnv(({ sheet, dialog, grab, body, dispatchWin, activeWinListeners }) => {
    sheet.open({ title: "Desktop" });
    dragPointer({ target: grab, dispatchWin, endY: 260, moveTs: 400 });
    const { moveEv } = dragTouch({ body, endY: 260, moveTs: 400 });
    equal([dialog.open, dialog.classList.contains("dragging"), moveEv.defaultPrevented, activeWinListeners()], [true, false, false, 0], "desktop width ignores grab and body drags");
  }, { mobile: false, reduced: true, height: 400 });
});

test("ScenicZhaSheet cleans up active drag listeners and timers on close and disconnectedCallback", async () => {
  await withSheetEnv(({ sheet, dialog, grab, dispatchWin, activeWinListeners, activeTimers }) => {
    sheet.open({ title: "CloseMidDrag" });
    grab.dispatchEvent(makePointerEv("pointerdown", grab, { clientY: 100, timeStamp: 0 }));
    dispatchWin(makePointerEv("pointermove", grab, { clientY: 240, timeStamp: 400 }));
    check(activeWinListeners() > 0, "window pointer listeners attached during drag");

    sheet.close();
    equal([dialog.open, activeWinListeners(), activeTimers()], [false, 0, 0], "close removes listeners and timers");

    dispatchWin(makePointerEv("pointermove", grab, { clientY: 320, timeStamp: 500 }));
    dispatchWin(makePointerEv("pointerup", grab, { clientY: 320, timeStamp: 510 }));
    equal([sheet._dismissedByUser, activeTimers()], [false, 0], "stale window pointer events ignored after close");
  }, { mobile: true, reduced: false, height: 400 });

  await withSheetEnv(({ sheet, dialog, grab, dispatchWin, activeWinListeners, activeTimers }) => {
    sheet.open({ title: "DisconnectMidDrag" });
    grab.dispatchEvent(makePointerEv("pointerdown", grab, { clientY: 100, timeStamp: 0 }));
    dispatchWin(makePointerEv("pointermove", grab, { clientY: 240, timeStamp: 400 }));
    check(activeWinListeners() > 0, "window pointer listeners attached during drag");

    sheet.disconnectedCallback();
    equal([activeWinListeners(), activeTimers()], [0, 0], "disconnectedCallback clears active window listeners");
    check(dialog.open, "disconnectedCallback does not run dismiss transition");
  }, { mobile: true, reduced: false, height: 400 });

  await withSheetEnv(({ sheet, grab, dispatchWin, activeWinListeners, activeTimers }) => {
    sheet.open({ title: "DisconnectDuringTimer" });
    dragPointer({ target: grab, dispatchWin, endY: 240, moveTs: 400 });
    check(activeTimers() > 0, "dismiss fallback timer active");

    sheet.disconnectedCallback();
    equal([activeWinListeners(), activeTimers()], [0, 0], "disconnectedCallback clears pending transition timer");
  }, { mobile: true, reduced: false, height: 400 });
});

// ---- Offline & unresponsive lights -------------------------------------------

test("offline helpers handle unavailable, unknown, shared unresponsive_lamps, and local state-ref auto-clear", () => {
  const prevData = T.shared.data;
  T.localUnresponsive.clear();
  try {
    T.shared.data = { unresponsive_lamps: ["light.shared_dead"] };
    const stOn = { state: "on", attributes: { brightness: 200 } };
    const stOff = { state: "off", attributes: {} };
    const stUnavail = { state: "unavailable", attributes: {} };
    const stUnk = { state: "unknown", attributes: {} };
    equal(
      [
        T.isStateUnavailable(null),
        T.isStateUnavailable(stUnavail),
        T.isStateUnavailable(stUnk),
        T.isStateUnavailable(stOn),
      ],
      [true, true, true, false],
      "isStateUnavailable covers missing, unavailable, unknown",
    );
    equal(
      [
        T.isLampUnresponsive("light.shared_dead", stOn),
        T.isLampUnresponsive("light.ok", stOn),
        T.isLightOffline("light.shared_dead", stOn),
        T.isLightOffline("light.unavail", stUnavail),
        T.isLightOffline("light.unk", stUnk),
        T.isLightOffline("light.ok", stOn),
      ],
      [true, false, true, true, true, false],
      "shared unresponsive_lamps and HA unavailability",
    );

    // Local unresponsive fallback auto-clears when HA state object reference changes.
    T.localUnresponsive.set("light.local_dead", stOn);
    equal(T.isLampUnresponsive("light.local_dead", stOn), true, "localUnresponsive active on matching ref");
    equal(T.isLampUnresponsive("light.local_dead", stOff), false, "localUnresponsive auto-clears on new state ref");
    equal(T.localUnresponsive.has("light.local_dead"), false, "stale localUnresponsive entry deleted");

    equal(
      [
        T.isDeliveryError({ message: "Failed to deliver message: MAC_NO_ACK" }),
        T.isDeliveryError({ message: "Failed to send request: device did not respond" }),
        T.isDeliveryError({ code: "home_assistant_error", translation_key: "send_failed", message: "Could not start the scene" }),
        T.isDeliveryError({ code: "timeout", message: "Request failed" }),
        T.isDeliveryError({ code: "unauthorized", message: "Unauthorized" }),
        T.isDeliveryError({ code: "invalid_format", message: "Invalid format" }),
        T.isDeliveryError({ code: "home_assistant_error", message: "This light has no moving scene of its own to pause or play." }),
        T.isDeliveryError({ code: "home_assistant_error", message: "light.lamp does not support candle" }),
        T.isDeliveryError({ code: "home_assistant_error", message: "Warm has nothing for this light." }),
        T.isDeliveryError({ code: "connection_lost", message: "Connection lost" }),
      ],
      [true, true, true, true, false, false, false, false, false, false],
      "isDeliveryError matches delivery errors and ignores business/connection errors",
    );
  } finally {
    T.shared.data = prevData;
    T.localUnresponsive.clear();
  }
});

test("ScenicZhaLightTile marks Not responding on delivery error and blocks further commands", async () => {
  const prevData = T.shared.data;
  T.localUnresponsive.clear();
  try {
    T.shared.data = { unresponsive_lamps: [] };
    const els = {
      ".lt": makeDomNode("div"),
      ".light": makeDomNode("button"),
      ".lamp-ic": makeDomNode("ha-icon"),
      ".meta": makeDomNode("button"),
      ".name": makeDomNode("span"),
      ".state": makeDomNode("span"),
    };
    const svcCalls = [];
    const wsCalls = [];
    const tile = Object.create(T.ScenicZhaLightTile.prototype);
    let failNext = true;
    Object.assign(tile, {
      _root: mockShadowRoot(els),
      _config: { entity: "light.lamp_a", name: "Lamp A" },
      hasAttribute: () => false,
      _clearDragged: () => {},
      _clearDragTimer: () => {},
      _wireDrag: () => {},
      _hass: {
        states: { "light.lamp_a": { state: "on", attributes: { brightness: 204, supported_color_modes: ["xy"] } } },
        callService: async (d, s, data, target) => {
          svcCalls.push([d, s, data, target]);
          if (failNext) throw new Error("Failed to deliver message: MAC_NO_ACK");
        },
        callWS: async (msg) => {
          wsCalls.push(msg);
          return null;
        },
      },
    });
    tile.connectedCallback();
    tile._render();
    tile._update();
    equal([els[".lt"].classList.contains("on"), els[".state"].textContent, els[".light"].disabled], [true, "80%", false], "initially online");

    els[".light"].click();
    await flush();
    equal(wsCalls, [{ type: "scenic_zha/report_lamp_unresponsive", entity_id: "light.lamp_a" }], "reports delivery error to backend");
    equal(
      [els[".lt"].classList.contains("on"), els[".state"].textContent, els[".light"].disabled, els[".lamp-ic"].getAttribute("icon")],
      [false, "Not responding", true, "mdi:lightbulb-alert-outline"],
      "renders Not responding and disables toggle",
    );

    // Further clicks do not issue commands while unresponsive.
    failNext = false;
    svcCalls.length = 0;
    els[".light"].click();
    await flush();
    equal(svcCalls.length, 0, "blocks commands while unresponsive");
  } finally {
    T.shared.data = prevData;
    T.localUnresponsive.clear();
  }
});

test("ScenicZhaLightBar and ScenicZhaRoomTile handle partial-offline and all-offline ZHA groups", async () => {
  const prevData = T.shared.data;
  T.localUnresponsive.clear();
  try {
    T.shared.data = { unresponsive_lamps: ["light.m2"] };
    const states = {
      "light.living_group": { state: "on", attributes: { brightness: 255, supported_color_modes: ["xy"] } },
      "light.m1": { state: "on", attributes: { brightness: 128, supported_color_modes: ["xy"] } },
      "light.m2": { state: "on", attributes: { brightness: 255, supported_color_modes: ["xy"] } },
    };

    // Partially offline room header excludes stale m2 from brightness average and shows offline count.
    const bEls = {
      ".hd": makeDomNode("div"),
      ".light": makeDomNode("button"),
      ".room-ic": makeDomNode("ha-icon"),
      ".name": makeDomNode("div"),
      ".sub": makeDomNode("div"),
      input: makeDomNode("input"),
    };
    const barCalls = [];
    const bar = Object.create(T.ScenicZhaLightBar.prototype);
    Object.assign(bar, {
      _root: mockShadowRoot(bEls),
      _config: { entity: "light.living_group", name: "Living", member_entities: ["light.m1", "light.m2"] },
      _clearDragged: () => {},
      _wireSlider: () => {},
      _hass: { states, callService: async (d, s, data, target) => barCalls.push([d, s, data, target]) },
    });
    bar._render();
    bar._update();
    equal([bEls[".hd"].classList.contains("on"), bEls[".light"].disabled, bEls[".sub"].textContent, bEls[".sub"].hidden], [true, false, "1 light offline", false], "partial-offline header remains controllable and shows subtitle");
    equal(Number(bEls.input.value), 50, "partial-offline brightness excludes unresponsive lamp");

    // Partial-offline room tile ignores stale on state of unresponsive member.
    const rEls = {
      ".tl": makeDomNode("div"),
      ".open": makeDomNode("button"),
      ".light": makeDomNode("button"),
      ".room-ic": makeDomNode("ha-icon"),
      ".name": makeDomNode("span"),
      ".sub": makeDomNode("span"),
      input: makeDomNode("input"),
    };
    const roomTile = Object.create(T.ScenicZhaRoomTile.prototype);
    Object.assign(roomTile, {
      _root: mockShadowRoot(rEls),
      _config: { zone_id: "1", entity: "light.living_group", name: "Living", member_entities: ["light.m1", "light.m2"] },
      _clearDragged: () => {},
      _wireSlider: () => {},
      _hass: {
        states: { ...states, "light.m1": { state: "off", attributes: { supported_color_modes: ["xy"] } } },
        callService: async () => {},
      },
    });
    roomTile._render();
    roomTile._update();
    equal([rEls[".tl"].classList.contains("on"), rEls[".sub"].textContent], [false, "Off · 1 offline"], "room tile ignores stale on state of unresponsive member");

    // All members offline (m1 unavailable, m2 unresponsive) -> group disabled even while group entity is stale on.
    bar._hass = {
      ...bar._hass,
      states: {
        ...states,
        "light.m1": { state: "unavailable", attributes: { supported_color_modes: ["xy"] } },
      },
    };
    bar._update();
    equal([bEls[".hd"].classList.contains("on"), bEls[".light"].disabled, bEls[".sub"].textContent], [false, true, "Unavailable"], "mixed unavailable+unresponsive group header disabled");
    // All members unresponsive -> shows "Not responding".
    T.shared.data = { unresponsive_lamps: ["light.m1", "light.m2"] };
    bar._hass = { ...bar._hass, states };
    bar._update();
    equal([bEls[".hd"].classList.contains("on"), bEls[".light"].disabled, bEls[".sub"].textContent], [false, true, "Not responding"], "all-unresponsive group header disabled");
    barCalls.length = 0;
    bar._toggle();
    bar._applyBrightness(50);
    await flush();
    equal(barCalls.length, 0, "all-offline group sends zero commands");
  } finally {
    T.shared.data = prevData;
    T.localUnresponsive.clear();
  }
});

test("ScenicZhaSceneTile disables and blocks activation when all room lights or target lamp are offline", async () => {
  const prevData = T.shared.data;
  T.localUnresponsive.clear();
  try {
    T.shared.data = { unresponsive_lamps: ["light.m1", "light.m2"] };
    const card = makeDomNode("div");
    const main = makeDomNode("button");
    const ppIcon = makeDomNode("ha-icon");
    const pp = makeDomNode("button");
    pp.querySelector = (sel) => (sel === "ha-icon" ? ppIcon : null);
    const els = {
      ".icon": makeDomNode("ha-icon"),
      ".name": makeDomNode("span"),
      ".t": card,
      ".t-main": main,
      ".photo": makeDomNode("img"),
      ".now": makeDomNode("span"),
      ".pp": pp,
    };
    const calls = [];
    let editing = false;
    const tile = Object.create(T.ScenicZhaSceneTile.prototype);
    Object.assign(tile, {
      _scene: { key: "savanna_sunset", name: "Savanna sunset", icon: "mdi:weather-sunset", kind: "palette", rgb_colors: [[255, 100, 50], [200, 50, 120]] },
      _config: {
        zone_id: "1001",
        select_entity_id: "select.living_scene",
        room_light: "light.living",
        member_entities: ["light.m1", "light.m2"],
        dynamic_switch: "switch.living_dynamic",
      },
      hasAttribute: (name) => (name === "editing" ? editing : false),
      _root: mockShadowRoot(els),
      _hass: {
        states: {
          "select.living_scene": { state: "Savanna sunset" },
          "light.living": { state: "on" },
          "light.m1": { state: "on" },
          "light.m2": { state: "on" },
          "switch.living_dynamic": { state: "on" },
        },
        callService: async (d, s, data, target) => calls.push([d, s, data, target]),
        callWS: async (msg) => calls.push(["ws", msg]),
      },
    });
    tile._render();
    tile._update();
    equal(
      [card.classList.contains("unavailable"), card.classList.contains("run"), main.disabled, pp.disabled],
      [true, false, true, true],
      "all-offline room disables scene tile and strips active state",
    );
    tile._press();
    tile._pause();
    await flush();
    equal(calls.length, 0, "all-offline scene tile issues zero commands");

    // In Manage mode, tile stays clickable for editing even while the room is offline.
    editing = true;
    tile._update();
    equal([main.disabled, card.classList.contains("unavailable")], [false, true], "editable in Manage mode");

    // Single-lamp picker mode: offline target lamp disables scene tile.
    editing = false;
    tile._config = { zone_id: "1001", target: { kind: "lamp", entity_id: "light.m1" } };
    tile._update();
    equal([card.classList.contains("unavailable"), main.disabled], [true, true], "offline target lamp disables picker scene tile");
    tile._press();
    await flush();
    equal(calls.length, 0, "offline picker scene tile issues zero commands");
  } finally {
    T.shared.data = prevData;
    T.localUnresponsive.clear();
  }
});

test("LightPickerSheet shows offline banner with Retry ping and marks unresponsive on delivery failure", async () => {
  const prevData = T.shared.data;
  T.localUnresponsive.clear();
  try {
    await withDomMocks(async () => {
      T.shared.data = { unresponsive_lamps: ["light.lamp"] };
      const svcCalls = [];
      const wsCalls = [];
      let pingReachable = false;
      let failService = false;
      const mockHass = {
        states: { "light.lamp": { state: "on", attributes: { brightness: 180, supported_color_modes: ["xy"] } } },
        callWS: async (msg) => {
          wsCalls.push(msg);
          if (msg.type === "scenic_zha/ping_lamp") {
            if (pingReachable) T.shared.data = { ...T.shared.data, unresponsive_lamps: [] };
            return { reachable: pingReachable };
          }
          return {};
        },
        callService: async (d, s, data, target) => {
          svcCalls.push([d, s, data, target]);
          if (failService) throw new Error("Failed to deliver message: MAC_NO_ACK");
        },
      };
      const picker = new T.LightPickerSheet(
        mockHass,
        { zone_id: "z1", lamps: [{ entity_id: "light.lamp", kind: "dynamic" }] },
        { entity_id: "light.lamp", kind: "dynamic" },
      );
      picker._buildDom();
      picker._sync();

      equal(
        [picker._el.offlineBar.hidden, picker._el.subEl.textContent, picker._el.iconBtn.disabled],
        [false, "Not responding", true],
        "shows offline banner and disables controls when unresponsive",
      );

      // Commands are blocked while offline.
      picker._el.iconBtn.click();
      await picker._sendLightCommand({ hs_color: [120, 80] });
      equal(svcCalls.length, 0, "blocks service calls while offline");

      // Retry with reachable: false keeps banner visible.
      picker._el.retryBtn.click();
      await flush();
      equal(wsCalls[0], { type: "scenic_zha/ping_lamp", entity_id: "light.lamp" }, "Retry pings backend");
      equal(picker._el.offlineBar.hidden, false, "stays offline when ping fails");

      // Retry with reachable: true restores controls.
      pingReachable = true;
      picker._el.retryBtn.click();
      await flush();
      equal([picker._el.offlineBar.hidden, picker._el.iconBtn.disabled], [true, false], "restores controls when ping succeeds");

      // Delivery error on toggle marks unresponsive and reveals banner again.
      failService = true;
      wsCalls.length = 0;
      picker._el.iconBtn.click();
      await flush();
      picker._sync();
      equal(wsCalls, [{ type: "scenic_zha/report_lamp_unresponsive", entity_id: "light.lamp" }], "reports picker delivery error");
      equal([picker._el.offlineBar.hidden, picker._el.iconBtn.disabled], [false, true], "re-enters offline state on delivery error");
    });
  } finally {
    T.shared.data = prevData;
    T.localUnresponsive.clear();
  }
});

test("reconcileUnresponsive hands off and clears local marks on backend recovery without HA state change", () => {
  const prevData = T.shared.data;
  T.localUnresponsive.clear();
  try {
    const stOn = { state: "on", attributes: { brightness: 180 } };
    const hass = { states: { "light.lamp": stOn } };
    T.shared.data = { unresponsive_lamps: [] };

    // Local mark applies immediately when backend has not reported it yet.
    T.markLightUnresponsive(hass, "light.lamp", { report: false });
    equal([T.localUnresponsive.has("light.lamp"), T.isLampUnresponsive("light.lamp", stOn)], [true, true], "local mark active");

    // Backend confirms the unresponsive lamp -> local mark handed off to shared.data.
    const confirmed = { unresponsive_lamps: ["light.lamp"] };
    T.reconcileUnresponsive(T.shared.data, confirmed);
    T.shared.data = confirmed;
    equal([T.localUnresponsive.has("light.lamp"), T.isLampUnresponsive("light.lamp", stOn)], [false, true], "handed off to backend");

    // Backend recovers lamp (e.g. ZDO announce) with unchanged HA state object -> clears immediately.
    const recovered = { unresponsive_lamps: [] };
    T.reconcileUnresponsive(T.shared.data, recovered);
    T.shared.data = recovered;
    equal(T.isLampUnresponsive("light.lamp", stOn), false, "clears immediately on backend recovery");

    // If backend already lists the lamp, markLightUnresponsive does not duplicate into localUnresponsive.
    T.shared.data = confirmed;
    T.markLightUnresponsive(hass, "light.lamp", { report: false });
    equal(T.localUnresponsive.has("light.lamp"), false, "no local duplicate when backend already tracks lamp");

    // Backend clearing directly while an unconfirmed local mark existed also clears on prev->next drop.
    T.localUnresponsive.set("light.lamp", stOn);
    T.reconcileUnresponsive(confirmed, recovered);
    T.shared.data = recovered;
    equal([T.localUnresponsive.has("light.lamp"), T.isLampUnresponsive("light.lamp", stOn)], [false, false], "clears local mark when backend removes lamp");
  } finally {
    T.shared.data = prevData;
    T.localUnresponsive.clear();
  }
});

test("changeShared preserves concurrent mutation B when mutation A rejects", async () => {
  const prevData = T.shared.data;
  const prevCards = new Set(T.shared.cards);
  try {
    let rejA, rejB;
    T.shared.cards.clear();
    T.shared.data = { room_order: ["a", "b"], layouts: {} };
    T.changeShared({ callWS: () => new Promise((_, r) => { rejA = r; }) }, { type: "x" }, (d) => { d.room_order = ["b", "a"]; });
    T.changeShared({ callWS: () => new Promise((_, r) => { rejB = r; }) }, { type: "y" }, (d) => { d.room_order = ["c", "a"]; });
    rejA(new Error("fail A"));
    await flush();
    equal(T.shared.data.room_order, ["c", "a"], "mutation B is not clobbered by A rejection");
    rejB(new Error("fail B"));
    await flush();
    equal(T.shared.data.room_order, ["b", "a"], "mutation B rolls back to its own snapshot");
  } finally {
    T.shared.data = prevData;
    T.shared.cards.clear(); for (const c of prevCards) T.shared.cards.add(c);
  }
});

test("loadSetup ignores stale rejection and checkRooms retries after failure", async () => {
  const zone = { zone_id: 1, light_entity_id: "light.living", lamps: [], plugs: [] };
  let calls = 0;
  let rej1;
  const hass1 = { states: { "light.living": { attributes: { friendly_name: "Living" } } }, callWS: () => new Promise((_, r) => { calls++; rej1 = r; }) };
  const hass2 = { states: { "light.living": { attributes: { friendly_name: "Living" } } }, callWS: async () => { calls++; return { zones: [zone] }; } };
  const p1 = T.loadSetup(hass1, true).catch(() => "rej1");
  const p2 = T.loadSetup(hass2, true);
  equal(await p2, { zones: [zone] }, "newer load succeeds");
  rej1(new Error("stale"));
  equal(await p1, "rej1", "stale load rejects harmlessly");
  // Next non-forced loadSetup reuses the newer load instead of nulling setupAsked.
  await T.loadSetup({ states: {}, callWS: () => { throw new Error("should not refetch"); } });
  // Failed checkRooms reload restores roomNames so next call retries.
  let failNext = true;
  const hassRenamed = {
    states: { "light.living": { attributes: { friendly_name: "Den" } } },
    callWS: async () => {
      calls++;
      if (failNext) { failNext = false; throw new Error("offline"); }
      return { zones: [zone] };
    },
  };
  const before = calls;
  T.checkRooms(hassRenamed);
  await flush();
  T.checkRooms(hassRenamed);
  await flush();
  equal(calls - before, 2, "checkRooms retries after transient failure");
});

test("LightPickerSheet.open cleans up when closed synchronously during watchShared", async () => {
  const prevData = T.shared.data;
  const prevCards = new Set(T.shared.cards);
  try {
    const picker = new T.LightPickerSheet(
      { states: { "light.lamp": { state: "on", attributes: { supported_color_modes: ["brightness"] } } } },
      { zone_id: "z1", lamps: [{ entity_id: "light.lamp" }] },
      { entity_id: "light.lamp" },
    );
    picker._buildDom = () => { picker._wrap = fakeElement("div"); };
    const listeners = {};
    const makeSheet = (tag) => {
      const el = fakeElement(tag);
      if (tag === "scenic-zha-sheet") {
        el.open = () => {};
        el.addEventListener = (ev, fn) => { listeners[ev] = fn; };
        el.close = () => { listeners.close?.(); };
      }
      return el;
    };
    await T.loadSetup({ callWS: async () => ({ zones: [{ zone_id: "z1", lamps: [] }] }) }, true, { preload: false });
    await withDomMocks(() => {
      T.shared.data = { zone_scenes: {} };
      picker.open();
      equal([picker._closed, T.shared.cards.has(picker)], [true, false], "synchronous close runs _cleanup");
    }, { create: makeSheet });
  } finally {
    T.shared.data = prevData;
    T.shared.cards.clear(); for (const c of prevCards) T.shared.cards.add(c);
  }
});

test("toggleRoutine earlier failure does not clear a newer pending toggle", async () => {
  let rej1, res2;
  const hass = {
    states: { "automation.test": { state: "off", attributes: {} } },
    callService: (() => {
      let n = 0;
      return () => (++n === 1 ? new Promise((_, r) => { rej1 = r; }) : new Promise((r) => { res2 = r; }));
    })(),
  };
  T.toggleRoutine(hass, "automation.test", true);
  equal(T.routineOn("automation.test", hass.states["automation.test"]), true, "first pending");
  T.toggleRoutine(hass, "automation.test", false);
  rej1(new Error("boom"));
  await flush();
  // First rejection must not delete the second pending entry (whose value is false).
  hass.states["automation.test"].state = "on";
  equal(T.routineOn("automation.test", hass.states["automation.test"]), false, "second pending survives");
  res2();
  await flush();
});

test("subscribeShared recovers on online event after exhausting retries", async () => {
  const prevWin = globalThis.window;
  const prevDoc = globalThis.document;
  const prevConn = T.shared.connection;
  const prevCards = new Set(T.shared.cards);
  const origSetTimeout = globalThis.setTimeout;
  const listeners = new Map();
  globalThis.window = {
    addEventListener: (k, fn) => listeners.set(`w:${k}`, fn),
    removeEventListener: (k, fn) => { if (listeners.get(`w:${k}`) === fn) listeners.delete(`w:${k}`); },
  };
  globalThis.document = {
    visibilityState: "visible",
    addEventListener: (k, fn) => listeners.set(`d:${k}`, fn),
    removeEventListener: (k, fn) => { if (listeners.get(`d:${k}`) === fn) listeners.delete(`d:${k}`); },
  };
  globalThis.setTimeout = (fn) => { fn(); return 0; };
  try {
    let attempts = 0;
    const conn = {
      subscribeMessage: () => {
        attempts++;
        return attempts <= 2 ? Promise.reject(new Error("down")) : Promise.resolve(() => {});
      },
    };
    T.shared.cards.clear();
    T.shared.cards.add({ _sharedChanged() {} });
    T.shared.connection = conn;
    T.subscribeShared(conn, 35);
    await flush();
    check(listeners.has("w:online"), "attaches online wake listener");
    const before = attempts;
    listeners.get("w:online")({ type: "online" });
    await flush();
    check(attempts > before && !listeners.has("w:online"), "re-subscribes and clears wake listener");
  } finally {
    T.dropShared();
    T.shared.connection = prevConn;
    T.shared.cards.clear(); for (const c of prevCards) T.shared.cards.add(c);
    globalThis.window = prevWin;
    globalThis.document = prevDoc;
    globalThis.setTimeout = origSetTimeout;
  }
});

test("sortable destroy and freeScroll detach clean up without throwing", () => {
  const prevRaf = globalThis.cancelAnimationFrame;
  globalThis.cancelAnimationFrame = () => {};
  const removed = [];
  const list = {
    isConnected: true,
    addEventListener: () => {},
    removeEventListener: (ev) => removed.push(ev),
    getBoundingClientRect: () => ({ left: 0, right: 100, top: 0, bottom: 100 }),
    scrollLeft: 0,
  };
  const s = T.sortable(list, () => [], () => true, () => {}, { autoScroll: true });
  s.sync();
  s.destroy();
  equal(removed, ["touchmove"], "destroy removes touchmove hold listener");

  const winRemoved = [];
  const prevWin = globalThis.window;
  const winHandlers = {};
  globalThis.window = {
    addEventListener: (k, fn) => { winHandlers[k] = fn; },
    removeEventListener: (k) => { winRemoved.push(k); },
  };
  const elHandlers = {};
  const scroller = {
    isConnected: true,
    scrollLeft: 0,
    addEventListener: (k, fn) => { elHandlers[k] = fn; },
  };
  try {
    T.freeScroll(scroller);
    elHandlers.pointerdown({ pointerType: "mouse", button: 0, clientX: 10, timeStamp: 1 });
    scroller.isConnected = false;
    winHandlers.pointermove({ clientX: 30, timeStamp: 10 });
    check(winRemoved.includes("pointermove") && winRemoved.includes("pointerup"), "detach unbinds window listeners");
  } finally {
    globalThis.window = prevWin;
    globalThis.cancelAnimationFrame = prevRaf;
  }
});

test("SceneEditor Lights chips cover all scene kinds, guards, previews, and saves", async () => {
  await withDomMocks(async () => {
    const lamps3 = [
      { entity_id: "light.ceiling", name: "Ceiling" },
      { entity_id: "light.floor", name: "Floor" },
      { entity_id: "light.desk", name: "Desk" },
    ];
    await T.loadSetup({
      callWS: async () => ({
        zones: [
          { zone_id: "z_multi", name: "Living", lamps: lamps3, has_color: true, ct_min_kelvin: 2000, ct_max_kelvin: 6500 },
          { zone_id: "z_single", name: "Study", lamps: [lamps3[0]], has_color: true, ct_min_kelvin: 2000, ct_max_kelvin: 6500 },
        ],
      }),
    }, true, { preload: false });

    const lightsRow = (ed) => findAll(ed.body, (n) => n.className === "r").find((r) => r.children?.[0]?.textContent === "Lights");
    const lightChips = (ed) => {
      const row = lightsRow(ed);
      return row ? findAll(row, (n) => n.localName === "button") : [];
    };

    // Single-lamp room hides Lights chips and omits excluded_lights from save/preview.
    const singleStatic = {
      key: "relax", source: "builtin", kind: "standard", name: "Relax",
      rgb_colors: [[255, 180, 100]], brightness: [50], color_temperature: { kelvin: 2700, brightness: 50 },
    };
    const edSingle = new T.SceneEditor({}, { zone_id: "z_single" }, singleStatic, null, null, { mode: "edit" });
    renderEditor(edSingle);
    equal(lightsRow(edSingle), undefined, "hidden in 1-lamp room");
    let singleSaved = null;
    edSingle.send = (msg) => (singleSaved = msg);
    edSingle.save();
    equal("excluded_lights" in singleSaved, false, "1-lamp save omits excluded_lights");
    equal("excluded_lights" in edSingle.previewMessage(), false, "1-lamp preview omits excluded_lights");

    // Multi-lamp built-in static scene: initializes from excluded_lights, toggles, last-lamp guard, scope hide.
    const multiStatic = {
      ...singleStatic,
      excluded_lights: ["light.floor"],
    };
    const edStatic = new T.SceneEditor({ callWS: async () => null }, { zone_id: "z_multi" }, multiStatic, null, null, { mode: "edit" });
    renderEditor(edStatic);
    let chips = lightChips(edStatic);
    equal(chips.map((c) => c.getAttribute("aria-pressed")), ["true", "false", "true"], "initial pressed state");
    equal(chips.map((c) => Boolean(c.disabled)), [false, false, false], "none disabled with 2 included");
    equal(edStatic._isDirty(), false, "clean initially");

    // Exclude Desk -> only Ceiling remains, so Ceiling becomes disabled.
    chips[2].onclick();
    clearTimeout(edStatic.timer);
    chips = lightChips(edStatic);
    equal(chips.map((c) => c.getAttribute("aria-pressed")), ["true", "false", "false"], "Desk unchecked");
    equal(chips.map((c) => Boolean(c.disabled)), [true, false, false], "last included chip disabled");
    equal(edStatic._isDirty(), true, "dirty after toggling lamp");
    equal(edStatic.previewMessage().excluded_lights, ["light.desk", "light.floor"], "preview sends sorted excluded_lights");

    // Clicking disabled Ceiling guard does not empty the included set.
    chips[0].onclick();
    clearTimeout(edStatic.timer);
    equal(edStatic.previewMessage().excluded_lights, ["light.desk", "light.floor"], "guard keeps at least 1 lamp");

    let savedMsg = null;
    edStatic.send = (msg) => (savedMsg = msg);
    edStatic.save();
    equal(savedMsg.excluded_lights, ["light.desk", "light.floor"], "static save includes excluded_lights");

    // Switching to All rooms hides Lights row, omits excluded_lights, and re-queues preview.
    let previewQueued = 0;
    edStatic.queuePreview = () => { previewQueued++; };
    findAll(edStatic.body, (n) => n.className === "seg-btn")[1].onclick();
    equal(lightsRow(edStatic), undefined, "hidden on global scope");
    equal(previewQueued, 1, "scope switch re-queues preview");
    edStatic.save();
    equal("excluded_lights" in savedMsg, false, "global save omits excluded_lights");
    equal("excluded_lights" in edStatic.previewMessage(), false, "global preview omits excluded_lights");

    // Dynamic palette, effect, smart, and saved scenes (incl. Update to current lights) all send excluded_lights.
    const dynScene = {
      key: "savanna_sunset", source: "builtin", kind: "palette", name: "Savanna sunset",
      rgb_colors: [[255, 120, 40], [200, 50, 90]], brightness: [80, 70], speed: 0.5, excluded_lights: ["light.desk"],
    };
    const edDyn = new T.SceneEditor({}, { zone_id: "z_multi" }, dynScene, null, null, { mode: "edit" });
    renderEditor(edDyn);
    let dynSaved = null;
    edDyn.send = (msg) => (dynSaved = msg);
    edDyn.save();
    equal(dynSaved.excluded_lights, ["light.desk"], "dynamic save includes excluded_lights");

    const effScene = {
      key: "candle", source: "builtin", kind: "effect", base: "candle", name: "Candle",
      rgb_colors: [[255, 160, 80]], brightness: [60], speed: 0.5, min_speed: 0, max_speed: 1, excluded_lights: ["light.floor"],
    };
    const edEff = new T.SceneEditor({}, { zone_id: "z_multi" }, effScene, null, null, { mode: "edit", library: [effScene] });
    renderEditor(edEff);
    let effSaved = null;
    edEff.send = (msg) => (effSaved = msg);
    edEff.save();
    equal(effSaved.excluded_lights, ["light.floor"], "effect save includes excluded_lights");

    const smartScene = {
      key: "natural_light", source: "builtin", kind: "smart", name: "Natural light", transition: 60,
      slots: [{ kind: "time", scene_key: "relax", hour: 7, minute: 0 }, { kind: "sunset", scene_key: "read", offset_minutes: 0 }],
      excluded_lights: ["light.desk"],
    };
    const edSmart = new T.SceneEditor({}, { zone_id: "z_multi" }, smartScene, null, null, { mode: "edit", library: [] });
    edSmart.options = [["relax", "Relax"], ["read", "Read"]];
    renderEditor(edSmart);
    let smartSaved = null;
    edSmart.send = (msg) => (smartSaved = msg);
    edSmart.save();
    equal(smartSaved.excluded_lights, ["light.desk"], "smart save includes excluded_lights");

    const capturedScene = {
      key: "captured:1", kind: "saved", name: "Movie", rgb_colors: [[255, 200, 150]], brightness: [40], excluded_lights: ["light.floor"],
    };
    const edSaved = new T.SceneEditor({}, { zone_id: "z_multi" }, capturedScene, null, null, { mode: "edit" });
    renderEditor(edSaved);
    let capSaved = null;
    edSaved.send = (msg) => (capSaved = msg);
    edSaved.save();
    equal(capSaved.excluded_lights, ["light.floor"], "captured save includes excluded_lights");
    findAll(edSaved.body, (n) => n.textContent === "Update to current lights")[0].onclick();
    equal([capSaved.replace, capSaved.excluded_lights], [true, ["light.floor"]], "Update to current lights includes excluded_lights");
  }, { create: makeSheetDom });
});

test("ScenicZhaRoom._openSwitch renders detached lights, standalone sync, merged sync, and admin edit actions", async () => {
  const opened = [];
  const pushed = [];
  const prevHistory = globalThis.history;
  const prevDispatch = globalThis.dispatchEvent;
  globalThis.history = { pushState(_s, _t, path) { pushed.push(path); } };
  globalThis.dispatchEvent = () => {};
  const create = (tag) => {
    const el = makeSheetDom(tag);
    if (tag === "scenic-zha-sheet") {
      el.open = (opts) => opened.push({ el, opts });
      el.close = () => { el.closed = true; };
    }
    return el;
  };
  const texts = (node) => findAll(node, (n) => typeof n.textContent === "string" && n.textContent).map((n) => n.textContent);
  const footerLabels = (node) => findAll(node, (n) => n.localName === "button").map((n) => n.textContent || n.title);
  try {
    await withDomMocks(async () => {
      const open = (sw, isAdmin = true) => {
        opened.length = 0;
        pushed.length = 0;
        const room = Object.create(T.ScenicZhaRoom.prototype);
        room._hass = { user: { is_admin: isAdmin } };
        room._trackSheet = () => {};
        room._openSwitch(sw);
        return opened[0];
      };

      const detached = open({
        entity_id: "automation.wall",
        name: "Wall Switch",
        kind: "detached_switch",
        scenes: [],
        lights: ["Ceiling Lamp"],
        config_id: "wall_cfg",
      });
      equal(texts(detached.opts.body), ["Toggles", "Last state", "Ceiling Lamp"], "detached-only body");
      equal(footerLabels(detached.opts.footer), ["Edit in Home Assistant", "Close"], "detached-only admin footer");

      const syncDelayed = open({
        entity_id: "automation.sync_hall",
        name: "Hall Sync",
        kind: "bound_switch_sync",
        scenes: [],
        config_id: "sync_hall_cfg",
        sync: [{ entity_id: "automation.sync_hall", name: "Hall Sync", lights: ["Floor Lamp"], delay: 1.5, config_id: "sync_hall_cfg" }],
      });
      equal(texts(syncDelayed.opts.body), ["State sync", "Floor Lamp", "Polls after 1.5 s"], "standalone sync delayed");
      equal(findAll(syncDelayed.opts.body, (n) => n.localName === "button").length, 0, "standalone sync has no row pencil");
      equal(footerLabels(syncDelayed.opts.footer), ["Edit in Home Assistant", "Close"], "standalone sync admin footer");

      const syncImmediate = open({
        entity_id: "automation.sync_now",
        name: "Instant Sync",
        kind: "bound_switch_sync",
        scenes: [],
        sync: [{ entity_id: "automation.sync_now", name: "Instant Sync", lights: ["Desk Lamp"], delay: 0 }],
      });
      equal(texts(syncImmediate.opts.body), ["State sync", "Desk Lamp", "Polls immediately"], "standalone sync delay 0");

      const merged = open({
        entity_id: "automation.wall",
        name: "Wall Switch",
        kind: "detached_switch",
        lights: ["Ceiling Lamp"],
        scenes: [{ zone_id: "z1", key: "relax", name: "Relax" }],
        config_id: "sw_cfg",
        sync: [{ entity_id: "automation.sync_wall", name: "Wall Sync", lights: ["Ceiling Lamp", "Floor Lamp"], delay: 1, config_id: "sync_cfg" }],
      });
      equal(
        texts(merged.opts.body),
        ["Toggles", "Relax", "Ceiling Lamp", "State sync", "Ceiling Lamp, Floor Lamp", "Wall Sync · Polls after 1 s"],
        "merged detached + sync body",
      );
      const [pencil] = findAll(merged.opts.body, (n) => n.localName === "button");
      check(Boolean(pencil), "admin sees inline sync pencil");
      pencil.onclick();
      equal([merged.el.closed, pushed], [true, ["/config/automation/edit/sync_cfg"]], "pencil opens sync editor");
      merged.el.closed = false;
      pushed.length = 0;
      const [editFooter] = findAll(merged.opts.footer, (n) => n.title === "Edit in Home Assistant");
      editFooter.onclick();
      equal([merged.el.closed, pushed], [true, ["/config/automation/edit/sw_cfg"]], "footer opens primary editor");

      const dimmerNonAdmin = open({
        entity_id: "automation.dimmer",
        name: "Hall Dimmer",
        kind: "hue_dimmer",
        scenes: [{ zone_id: "z1", key: "relax", name: "Relax" }],
        sync: [{ entity_id: "automation.sync_dimmer", name: "Dimmer Sync", lights: ["Hall Lamp"], delay: 1 }],
      }, false);
      equal(
        texts(dimmerNonAdmin.opts.body),
        ["Steps through", "1", "Relax", "State sync", "Hall Lamp", "Dimmer Sync · Polls after 1 s"],
        "non-admin dimmer + sync body",
      );
      equal(findAll(dimmerNonAdmin.opts.body, (n) => n.localName === "button").length, 0, "non-admin sees no sync pencil");
      equal(footerLabels(dimmerNonAdmin.opts.footer), ["Close"], "non-admin sees only Close");
    }, { create });
  } finally {
    globalThis.history = prevHistory;
    globalThis.dispatchEvent = prevDispatch;
  }
});

// ---- Run ---------------------------------------------------------------------

let failed = 0;
for (const [name, fn] of tests) {
  try {
    await fn();
    console.log(`ok   ${name}`);
  } catch (err) {
    failed++;
    console.log(`FAIL ${name}: ${err?.message ?? err}`);
  }
}
console.log(`${tests.length - failed} passed, ${failed} failed`);
if (failed) process.exitCode = 1;