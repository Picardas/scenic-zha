// GENERATED FILE — do not edit directly.
// Edit modules under frontend/src/ and run `npm run build:frontend`.
"use strict";
(() => {
  // node_modules/@lit/reactive-element/css-tag.js
  /**
   * @license
   * Copyright 2019 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   */
  var t = globalThis;
  var e = t.ShadowRoot && (void 0 === t.ShadyCSS || t.ShadyCSS.nativeShadow) && "adoptedStyleSheets" in Document.prototype && "replace" in CSSStyleSheet.prototype;
  var s = /* @__PURE__ */ Symbol();
  var o = /* @__PURE__ */ new WeakMap();
  var n = class {
    constructor(t6, e5, o6) {
      if (this._$cssResult$ = true, o6 !== s) throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");
      this.cssText = t6, this.t = e5;
    }
    get styleSheet() {
      let t6 = this.o;
      const s4 = this.t;
      if (e && void 0 === t6) {
        const e5 = void 0 !== s4 && 1 === s4.length;
        e5 && (t6 = o.get(s4)), void 0 === t6 && ((this.o = t6 = new CSSStyleSheet()).replaceSync(this.cssText), e5 && o.set(s4, t6));
      }
      return t6;
    }
    toString() {
      return this.cssText;
    }
  };
  var r = (t6) => new n("string" == typeof t6 ? t6 : t6 + "", void 0, s);
  var i = (t6, ...e5) => {
    const o6 = 1 === t6.length ? t6[0] : e5.reduce((e6, s4, o7) => e6 + ((t7) => {
      if (true === t7._$cssResult$) return t7.cssText;
      if ("number" == typeof t7) return t7;
      throw Error("Value passed to 'css' function must be a 'css' function result: " + t7 + ". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.");
    })(s4) + t6[o7 + 1], t6[0]);
    return new n(o6, t6, s);
  };
  var S = (s4, o6) => {
    if (e) s4.adoptedStyleSheets = o6.map((t6) => t6 instanceof CSSStyleSheet ? t6 : t6.styleSheet);
    else for (const e5 of o6) {
      const o7 = document.createElement("style"), n5 = t.litNonce;
      void 0 !== n5 && o7.setAttribute("nonce", n5), o7.textContent = e5.cssText, s4.appendChild(o7);
    }
  };
  var c = e ? (t6) => t6 : (t6) => t6 instanceof CSSStyleSheet ? ((t7) => {
    let e5 = "";
    for (const s4 of t7.cssRules) e5 += s4.cssText;
    return r(e5);
  })(t6) : t6;

  // node_modules/@lit/reactive-element/reactive-element.js
  /**
   * @license
   * Copyright 2017 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   */
  var { is: i2, defineProperty: e2, getOwnPropertyDescriptor: h, getOwnPropertyNames: r2, getOwnPropertySymbols: o2, getPrototypeOf: n2 } = Object;
  var a = globalThis;
  var c2 = a.trustedTypes;
  var l = c2 ? c2.emptyScript : "";
  var p = a.reactiveElementPolyfillSupport;
  var d = (t6, s4) => t6;
  var u = { toAttribute(t6, s4) {
    switch (s4) {
      case Boolean:
        t6 = t6 ? l : null;
        break;
      case Object:
      case Array:
        t6 = null == t6 ? t6 : JSON.stringify(t6);
    }
    return t6;
  }, fromAttribute(t6, s4) {
    let i7 = t6;
    switch (s4) {
      case Boolean:
        i7 = null !== t6;
        break;
      case Number:
        i7 = null === t6 ? null : Number(t6);
        break;
      case Object:
      case Array:
        try {
          i7 = JSON.parse(t6);
        } catch (t7) {
          i7 = null;
        }
    }
    return i7;
  } };
  var f = (t6, s4) => !i2(t6, s4);
  var b = { attribute: true, type: String, converter: u, reflect: false, useDefault: false, hasChanged: f };
  Symbol.metadata ??= /* @__PURE__ */ Symbol("metadata"), a.litPropertyMetadata ??= /* @__PURE__ */ new WeakMap();
  var y = class extends HTMLElement {
    static addInitializer(t6) {
      this._$Ei(), (this.l ??= []).push(t6);
    }
    static get observedAttributes() {
      return this.finalize(), this._$Eh && [...this._$Eh.keys()];
    }
    static createProperty(t6, s4 = b) {
      if (s4.state && (s4.attribute = false), this._$Ei(), this.prototype.hasOwnProperty(t6) && ((s4 = Object.create(s4)).wrapped = true), this.elementProperties.set(t6, s4), !s4.noAccessor) {
        const i7 = /* @__PURE__ */ Symbol(), h3 = this.getPropertyDescriptor(t6, i7, s4);
        void 0 !== h3 && e2(this.prototype, t6, h3);
      }
    }
    static getPropertyDescriptor(t6, s4, i7) {
      const { get: e5, set: r5 } = h(this.prototype, t6) ?? { get() {
        return this[s4];
      }, set(t7) {
        this[s4] = t7;
      } };
      return { get: e5, set(s5) {
        const h3 = e5?.call(this);
        r5?.call(this, s5), this.requestUpdate(t6, h3, i7);
      }, configurable: true, enumerable: true };
    }
    static getPropertyOptions(t6) {
      return this.elementProperties.get(t6) ?? b;
    }
    static _$Ei() {
      if (this.hasOwnProperty(d("elementProperties"))) return;
      const t6 = n2(this);
      t6.finalize(), void 0 !== t6.l && (this.l = [...t6.l]), this.elementProperties = new Map(t6.elementProperties);
    }
    static finalize() {
      if (this.hasOwnProperty(d("finalized"))) return;
      if (this.finalized = true, this._$Ei(), this.hasOwnProperty(d("properties"))) {
        const t7 = this.properties, s4 = [...r2(t7), ...o2(t7)];
        for (const i7 of s4) this.createProperty(i7, t7[i7]);
      }
      const t6 = this[Symbol.metadata];
      if (null !== t6) {
        const s4 = litPropertyMetadata.get(t6);
        if (void 0 !== s4) for (const [t7, i7] of s4) this.elementProperties.set(t7, i7);
      }
      this._$Eh = /* @__PURE__ */ new Map();
      for (const [t7, s4] of this.elementProperties) {
        const i7 = this._$Eu(t7, s4);
        void 0 !== i7 && this._$Eh.set(i7, t7);
      }
      this.elementStyles = this.finalizeStyles(this.styles);
    }
    static finalizeStyles(s4) {
      const i7 = [];
      if (Array.isArray(s4)) {
        const e5 = new Set(s4.flat(1 / 0).reverse());
        for (const s5 of e5) i7.unshift(c(s5));
      } else void 0 !== s4 && i7.push(c(s4));
      return i7;
    }
    static _$Eu(t6, s4) {
      const i7 = s4.attribute;
      return false === i7 ? void 0 : "string" == typeof i7 ? i7 : "string" == typeof t6 ? t6.toLowerCase() : void 0;
    }
    constructor() {
      super(), this._$Ep = void 0, this.isUpdatePending = false, this.hasUpdated = false, this._$Em = null, this._$Ev();
    }
    _$Ev() {
      this._$ES = new Promise((t6) => this.enableUpdating = t6), this._$AL = /* @__PURE__ */ new Map(), this._$E_(), this.requestUpdate(), this.constructor.l?.forEach((t6) => t6(this));
    }
    addController(t6) {
      (this._$EO ??= /* @__PURE__ */ new Set()).add(t6), void 0 !== this.renderRoot && this.isConnected && t6.hostConnected?.();
    }
    removeController(t6) {
      this._$EO?.delete(t6);
    }
    _$E_() {
      const t6 = /* @__PURE__ */ new Map(), s4 = this.constructor.elementProperties;
      for (const i7 of s4.keys()) this.hasOwnProperty(i7) && (t6.set(i7, this[i7]), delete this[i7]);
      t6.size > 0 && (this._$Ep = t6);
    }
    createRenderRoot() {
      const t6 = this.shadowRoot ?? this.attachShadow(this.constructor.shadowRootOptions);
      return S(t6, this.constructor.elementStyles), t6;
    }
    connectedCallback() {
      this.renderRoot ??= this.createRenderRoot(), this.enableUpdating(true), this._$EO?.forEach((t6) => t6.hostConnected?.());
    }
    enableUpdating(t6) {
    }
    disconnectedCallback() {
      this._$EO?.forEach((t6) => t6.hostDisconnected?.());
    }
    attributeChangedCallback(t6, s4, i7) {
      this._$AK(t6, i7);
    }
    _$ET(t6, s4) {
      const i7 = this.constructor.elementProperties.get(t6), e5 = this.constructor._$Eu(t6, i7);
      if (void 0 !== e5 && true === i7.reflect) {
        const h3 = (void 0 !== i7.converter?.toAttribute ? i7.converter : u).toAttribute(s4, i7.type);
        this._$Em = t6, null == h3 ? this.removeAttribute(e5) : this.setAttribute(e5, h3), this._$Em = null;
      }
    }
    _$AK(t6, s4) {
      const i7 = this.constructor, e5 = i7._$Eh.get(t6);
      if (void 0 !== e5 && this._$Em !== e5) {
        const t7 = i7.getPropertyOptions(e5), h3 = "function" == typeof t7.converter ? { fromAttribute: t7.converter } : void 0 !== t7.converter?.fromAttribute ? t7.converter : u;
        this._$Em = e5;
        const r5 = h3.fromAttribute(s4, t7.type);
        this[e5] = r5 ?? this._$Ej?.get(e5) ?? r5, this._$Em = null;
      }
    }
    requestUpdate(t6, s4, i7, e5 = false, h3) {
      if (void 0 !== t6) {
        const r5 = this.constructor;
        if (false === e5 && (h3 = this[t6]), i7 ??= r5.getPropertyOptions(t6), !((i7.hasChanged ?? f)(h3, s4) || i7.useDefault && i7.reflect && h3 === this._$Ej?.get(t6) && !this.hasAttribute(r5._$Eu(t6, i7)))) return;
        this.C(t6, s4, i7);
      }
      false === this.isUpdatePending && (this._$ES = this._$EP());
    }
    C(t6, s4, { useDefault: i7, reflect: e5, wrapped: h3 }, r5) {
      i7 && !(this._$Ej ??= /* @__PURE__ */ new Map()).has(t6) && (this._$Ej.set(t6, r5 ?? s4 ?? this[t6]), true !== h3 || void 0 !== r5) || (this._$AL.has(t6) || (this.hasUpdated || i7 || (s4 = void 0), this._$AL.set(t6, s4)), true === e5 && this._$Em !== t6 && (this._$Eq ??= /* @__PURE__ */ new Set()).add(t6));
    }
    async _$EP() {
      this.isUpdatePending = true;
      try {
        await this._$ES;
      } catch (t7) {
        Promise.reject(t7);
      }
      const t6 = this.scheduleUpdate();
      return null != t6 && await t6, !this.isUpdatePending;
    }
    scheduleUpdate() {
      return this.performUpdate();
    }
    performUpdate() {
      if (!this.isUpdatePending) return;
      if (!this.hasUpdated) {
        if (this.renderRoot ??= this.createRenderRoot(), this._$Ep) {
          for (const [t8, s5] of this._$Ep) this[t8] = s5;
          this._$Ep = void 0;
        }
        const t7 = this.constructor.elementProperties;
        if (t7.size > 0) for (const [s5, i7] of t7) {
          const { wrapped: t8 } = i7, e5 = this[s5];
          true !== t8 || this._$AL.has(s5) || void 0 === e5 || this.C(s5, void 0, i7, e5);
        }
      }
      let t6 = false;
      const s4 = this._$AL;
      try {
        t6 = this.shouldUpdate(s4), t6 ? (this.willUpdate(s4), this._$EO?.forEach((t7) => t7.hostUpdate?.()), this.update(s4)) : this._$EM();
      } catch (s5) {
        throw t6 = false, this._$EM(), s5;
      }
      t6 && this._$AE(s4);
    }
    willUpdate(t6) {
    }
    _$AE(t6) {
      this._$EO?.forEach((t7) => t7.hostUpdated?.()), this.hasUpdated || (this.hasUpdated = true, this.firstUpdated(t6)), this.updated(t6);
    }
    _$EM() {
      this._$AL = /* @__PURE__ */ new Map(), this.isUpdatePending = false;
    }
    get updateComplete() {
      return this.getUpdateComplete();
    }
    getUpdateComplete() {
      return this._$ES;
    }
    shouldUpdate(t6) {
      return true;
    }
    update(t6) {
      this._$Eq &&= this._$Eq.forEach((t7) => this._$ET(t7, this[t7])), this._$EM();
    }
    updated(t6) {
    }
    firstUpdated(t6) {
    }
  };
  y.elementStyles = [], y.shadowRootOptions = { mode: "open" }, y[d("elementProperties")] = /* @__PURE__ */ new Map(), y[d("finalized")] = /* @__PURE__ */ new Map(), p?.({ ReactiveElement: y }), (a.reactiveElementVersions ??= []).push("2.1.2");

  // node_modules/lit-html/lit-html.js
  /**
   * @license
   * Copyright 2017 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   */
  var t2 = globalThis;
  var i3 = (t6) => t6;
  var s2 = t2.trustedTypes;
  var e3 = s2 ? s2.createPolicy("lit-html", { createHTML: (t6) => t6 }) : void 0;
  var h2 = "$lit$";
  var o3 = `lit$${Math.random().toFixed(9).slice(2)}$`;
  var n3 = "?" + o3;
  var r3 = `<${n3}>`;
  var l2 = document;
  var c3 = () => l2.createComment("");
  var a2 = (t6) => null === t6 || "object" != typeof t6 && "function" != typeof t6;
  var u2 = Array.isArray;
  var d2 = (t6) => u2(t6) || "function" == typeof t6?.[Symbol.iterator];
  var f2 = "[ 	\n\f\r]";
  var v = /<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g;
  var _ = /-->/g;
  var m = />/g;
  var p2 = RegExp(`>|${f2}(?:([^\\s"'>=/]+)(${f2}*=${f2}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`, "g");
  var g = /'/g;
  var $ = /"/g;
  var y2 = /^(?:script|style|textarea|title)$/i;
  var x = (t6) => (i7, ...s4) => ({ _$litType$: t6, strings: i7, values: s4 });
  var b2 = x(1);
  var w = x(2);
  var T = x(3);
  var E = /* @__PURE__ */ Symbol.for("lit-noChange");
  var A = /* @__PURE__ */ Symbol.for("lit-nothing");
  var C = /* @__PURE__ */ new WeakMap();
  var P = l2.createTreeWalker(l2, 129);
  function V(t6, i7) {
    if (!u2(t6) || !t6.hasOwnProperty("raw")) throw Error("invalid template strings array");
    return void 0 !== e3 ? e3.createHTML(i7) : i7;
  }
  var N = (t6, i7) => {
    const s4 = t6.length - 1, e5 = [];
    let n5, l4 = 2 === i7 ? "<svg>" : 3 === i7 ? "<math>" : "", c4 = v;
    for (let i8 = 0; i8 < s4; i8++) {
      const s5 = t6[i8];
      let a3, u3, d3 = -1, f3 = 0;
      for (; f3 < s5.length && (c4.lastIndex = f3, u3 = c4.exec(s5), null !== u3); ) f3 = c4.lastIndex, c4 === v ? "!--" === u3[1] ? c4 = _ : void 0 !== u3[1] ? c4 = m : void 0 !== u3[2] ? (y2.test(u3[2]) && (n5 = RegExp("</" + u3[2], "g")), c4 = p2) : void 0 !== u3[3] && (c4 = p2) : c4 === p2 ? ">" === u3[0] ? (c4 = n5 ?? v, d3 = -1) : void 0 === u3[1] ? d3 = -2 : (d3 = c4.lastIndex - u3[2].length, a3 = u3[1], c4 = void 0 === u3[3] ? p2 : '"' === u3[3] ? $ : g) : c4 === $ || c4 === g ? c4 = p2 : c4 === _ || c4 === m ? c4 = v : (c4 = p2, n5 = void 0);
      const x2 = c4 === p2 && t6[i8 + 1].startsWith("/>") ? " " : "";
      l4 += c4 === v ? s5 + r3 : d3 >= 0 ? (e5.push(a3), s5.slice(0, d3) + h2 + s5.slice(d3) + o3 + x2) : s5 + o3 + (-2 === d3 ? i8 : x2);
    }
    return [V(t6, l4 + (t6[s4] || "<?>") + (2 === i7 ? "</svg>" : 3 === i7 ? "</math>" : "")), e5];
  };
  var S2 = class _S {
    constructor({ strings: t6, _$litType$: i7 }, e5) {
      let r5;
      this.parts = [];
      let l4 = 0, a3 = 0;
      const u3 = t6.length - 1, d3 = this.parts, [f3, v2] = N(t6, i7);
      if (this.el = _S.createElement(f3, e5), P.currentNode = this.el.content, 2 === i7 || 3 === i7) {
        const t7 = this.el.content.firstChild;
        t7.replaceWith(...t7.childNodes);
      }
      for (; null !== (r5 = P.nextNode()) && d3.length < u3; ) {
        if (1 === r5.nodeType) {
          if (r5.hasAttributes()) for (const t7 of r5.getAttributeNames()) if (t7.endsWith(h2)) {
            const i8 = v2[a3++], s4 = r5.getAttribute(t7).split(o3), e6 = /([.?@])?(.*)/.exec(i8);
            d3.push({ type: 1, index: l4, name: e6[2], strings: s4, ctor: "." === e6[1] ? I : "?" === e6[1] ? L : "@" === e6[1] ? z : H }), r5.removeAttribute(t7);
          } else t7.startsWith(o3) && (d3.push({ type: 6, index: l4 }), r5.removeAttribute(t7));
          if (y2.test(r5.tagName)) {
            const t7 = r5.textContent.split(o3), i8 = t7.length - 1;
            if (i8 > 0) {
              r5.textContent = s2 ? s2.emptyScript : "";
              for (let s4 = 0; s4 < i8; s4++) r5.append(t7[s4], c3()), P.nextNode(), d3.push({ type: 2, index: ++l4 });
              r5.append(t7[i8], c3());
            }
          }
        } else if (8 === r5.nodeType) if (r5.data === n3) d3.push({ type: 2, index: l4 });
        else {
          let t7 = -1;
          for (; -1 !== (t7 = r5.data.indexOf(o3, t7 + 1)); ) d3.push({ type: 7, index: l4 }), t7 += o3.length - 1;
        }
        l4++;
      }
    }
    static createElement(t6, i7) {
      const s4 = l2.createElement("template");
      return s4.innerHTML = t6, s4;
    }
  };
  function M(t6, i7, s4 = t6, e5) {
    if (i7 === E) return i7;
    let h3 = void 0 !== e5 ? s4._$Co?.[e5] : s4._$Cl;
    const o6 = a2(i7) ? void 0 : i7._$litDirective$;
    return h3?.constructor !== o6 && (h3?._$AO?.(false), void 0 === o6 ? h3 = void 0 : (h3 = new o6(t6), h3._$AT(t6, s4, e5)), void 0 !== e5 ? (s4._$Co ??= [])[e5] = h3 : s4._$Cl = h3), void 0 !== h3 && (i7 = M(t6, h3._$AS(t6, i7.values), h3, e5)), i7;
  }
  var R = class {
    constructor(t6, i7) {
      this._$AV = [], this._$AN = void 0, this._$AD = t6, this._$AM = i7;
    }
    get parentNode() {
      return this._$AM.parentNode;
    }
    get _$AU() {
      return this._$AM._$AU;
    }
    u(t6) {
      const { el: { content: i7 }, parts: s4 } = this._$AD, e5 = (t6?.creationScope ?? l2).importNode(i7, true);
      P.currentNode = e5;
      let h3 = P.nextNode(), o6 = 0, n5 = 0, r5 = s4[0];
      for (; void 0 !== r5; ) {
        if (o6 === r5.index) {
          let i8;
          2 === r5.type ? i8 = new k(h3, h3.nextSibling, this, t6) : 1 === r5.type ? i8 = new r5.ctor(h3, r5.name, r5.strings, this, t6) : 6 === r5.type && (i8 = new Z(h3, this, t6)), this._$AV.push(i8), r5 = s4[++n5];
        }
        o6 !== r5?.index && (h3 = P.nextNode(), o6++);
      }
      return P.currentNode = l2, e5;
    }
    p(t6) {
      let i7 = 0;
      for (const s4 of this._$AV) void 0 !== s4 && (void 0 !== s4.strings ? (s4._$AI(t6, s4, i7), i7 += s4.strings.length - 2) : s4._$AI(t6[i7])), i7++;
    }
  };
  var k = class _k {
    get _$AU() {
      return this._$AM?._$AU ?? this._$Cv;
    }
    constructor(t6, i7, s4, e5) {
      this.type = 2, this._$AH = A, this._$AN = void 0, this._$AA = t6, this._$AB = i7, this._$AM = s4, this.options = e5, this._$Cv = e5?.isConnected ?? true;
    }
    get parentNode() {
      let t6 = this._$AA.parentNode;
      const i7 = this._$AM;
      return void 0 !== i7 && 11 === t6?.nodeType && (t6 = i7.parentNode), t6;
    }
    get startNode() {
      return this._$AA;
    }
    get endNode() {
      return this._$AB;
    }
    _$AI(t6, i7 = this) {
      t6 = M(this, t6, i7), a2(t6) ? t6 === A || null == t6 || "" === t6 ? (this._$AH !== A && this._$AR(), this._$AH = A) : t6 !== this._$AH && t6 !== E && this._(t6) : void 0 !== t6._$litType$ ? this.$(t6) : void 0 !== t6.nodeType ? this.T(t6) : d2(t6) ? this.k(t6) : this._(t6);
    }
    O(t6) {
      return this._$AA.parentNode.insertBefore(t6, this._$AB);
    }
    T(t6) {
      this._$AH !== t6 && (this._$AR(), this._$AH = this.O(t6));
    }
    _(t6) {
      this._$AH !== A && a2(this._$AH) ? this._$AA.nextSibling.data = t6 : this.T(l2.createTextNode(t6)), this._$AH = t6;
    }
    $(t6) {
      const { values: i7, _$litType$: s4 } = t6, e5 = "number" == typeof s4 ? this._$AC(t6) : (void 0 === s4.el && (s4.el = S2.createElement(V(s4.h, s4.h[0]), this.options)), s4);
      if (this._$AH?._$AD === e5) this._$AH.p(i7);
      else {
        const t7 = new R(e5, this), s5 = t7.u(this.options);
        t7.p(i7), this.T(s5), this._$AH = t7;
      }
    }
    _$AC(t6) {
      let i7 = C.get(t6.strings);
      return void 0 === i7 && C.set(t6.strings, i7 = new S2(t6)), i7;
    }
    k(t6) {
      u2(this._$AH) || (this._$AH = [], this._$AR());
      const i7 = this._$AH;
      let s4, e5 = 0;
      for (const h3 of t6) e5 === i7.length ? i7.push(s4 = new _k(this.O(c3()), this.O(c3()), this, this.options)) : s4 = i7[e5], s4._$AI(h3), e5++;
      e5 < i7.length && (this._$AR(s4 && s4._$AB.nextSibling, e5), i7.length = e5);
    }
    _$AR(t6 = this._$AA.nextSibling, s4) {
      for (this._$AP?.(false, true, s4); t6 !== this._$AB; ) {
        const s5 = i3(t6).nextSibling;
        i3(t6).remove(), t6 = s5;
      }
    }
    setConnected(t6) {
      void 0 === this._$AM && (this._$Cv = t6, this._$AP?.(t6));
    }
  };
  var H = class {
    get tagName() {
      return this.element.tagName;
    }
    get _$AU() {
      return this._$AM._$AU;
    }
    constructor(t6, i7, s4, e5, h3) {
      this.type = 1, this._$AH = A, this._$AN = void 0, this.element = t6, this.name = i7, this._$AM = e5, this.options = h3, s4.length > 2 || "" !== s4[0] || "" !== s4[1] ? (this._$AH = Array(s4.length - 1).fill(new String()), this.strings = s4) : this._$AH = A;
    }
    _$AI(t6, i7 = this, s4, e5) {
      const h3 = this.strings;
      let o6 = false;
      if (void 0 === h3) t6 = M(this, t6, i7, 0), o6 = !a2(t6) || t6 !== this._$AH && t6 !== E, o6 && (this._$AH = t6);
      else {
        const e6 = t6;
        let n5, r5;
        for (t6 = h3[0], n5 = 0; n5 < h3.length - 1; n5++) r5 = M(this, e6[s4 + n5], i7, n5), r5 === E && (r5 = this._$AH[n5]), o6 ||= !a2(r5) || r5 !== this._$AH[n5], r5 === A ? t6 = A : t6 !== A && (t6 += (r5 ?? "") + h3[n5 + 1]), this._$AH[n5] = r5;
      }
      o6 && !e5 && this.j(t6);
    }
    j(t6) {
      t6 === A ? this.element.removeAttribute(this.name) : this.element.setAttribute(this.name, t6 ?? "");
    }
  };
  var I = class extends H {
    constructor() {
      super(...arguments), this.type = 3;
    }
    j(t6) {
      this.element[this.name] = t6 === A ? void 0 : t6;
    }
  };
  var L = class extends H {
    constructor() {
      super(...arguments), this.type = 4;
    }
    j(t6) {
      this.element.toggleAttribute(this.name, !!t6 && t6 !== A);
    }
  };
  var z = class extends H {
    constructor(t6, i7, s4, e5, h3) {
      super(t6, i7, s4, e5, h3), this.type = 5;
    }
    _$AI(t6, i7 = this) {
      if ((t6 = M(this, t6, i7, 0) ?? A) === E) return;
      const s4 = this._$AH, e5 = t6 === A && s4 !== A || t6.capture !== s4.capture || t6.once !== s4.once || t6.passive !== s4.passive, h3 = t6 !== A && (s4 === A || e5);
      e5 && this.element.removeEventListener(this.name, this, s4), h3 && this.element.addEventListener(this.name, this, t6), this._$AH = t6;
    }
    handleEvent(t6) {
      "function" == typeof this._$AH ? this._$AH.call(this.options?.host ?? this.element, t6) : this._$AH.handleEvent(t6);
    }
  };
  var Z = class {
    constructor(t6, i7, s4) {
      this.element = t6, this.type = 6, this._$AN = void 0, this._$AM = i7, this.options = s4;
    }
    get _$AU() {
      return this._$AM._$AU;
    }
    _$AI(t6) {
      M(this, t6);
    }
  };
  var j = { M: h2, P: o3, A: n3, C: 1, L: N, R, D: d2, V: M, I: k, H, N: L, U: z, B: I, F: Z };
  var B = t2.litHtmlPolyfillSupport;
  B?.(S2, k), (t2.litHtmlVersions ??= []).push("3.3.3");
  var D = (t6, i7, s4) => {
    const e5 = s4?.renderBefore ?? i7;
    let h3 = e5._$litPart$;
    if (void 0 === h3) {
      const t7 = s4?.renderBefore ?? null;
      e5._$litPart$ = h3 = new k(i7.insertBefore(c3(), t7), t7, void 0, s4 ?? {});
    }
    return h3._$AI(t6), h3;
  };

  // node_modules/lit-element/lit-element.js
  /**
   * @license
   * Copyright 2017 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   */
  var s3 = globalThis;
  var i4 = class extends y {
    constructor() {
      super(...arguments), this.renderOptions = { host: this }, this._$Do = void 0;
    }
    createRenderRoot() {
      const t6 = super.createRenderRoot();
      return this.renderOptions.renderBefore ??= t6.firstChild, t6;
    }
    update(t6) {
      const r5 = this.render();
      this.hasUpdated || (this.renderOptions.isConnected = this.isConnected), super.update(t6), this._$Do = D(r5, this.renderRoot, this.renderOptions);
    }
    connectedCallback() {
      super.connectedCallback(), this._$Do?.setConnected(true);
    }
    disconnectedCallback() {
      super.disconnectedCallback(), this._$Do?.setConnected(false);
    }
    render() {
      return E;
    }
  };
  i4._$litElement$ = true, i4["finalized"] = true, s3.litElementHydrateSupport?.({ LitElement: i4 });
  var o4 = s3.litElementPolyfillSupport;
  o4?.({ LitElement: i4 });
  (s3.litElementVersions ??= []).push("4.2.2");

  // node_modules/lit-html/is-server.js
  /**
   * @license
   * Copyright 2022 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   */

  // frontend/src/colors.ts
  var AMBER = [255, 193, 7];
  var DEFAULT_WARM_MIREDS = 370;
  var CT_MIN_KELVIN = 2e3;
  var CT_MAX_KELVIN = 6500;
  var CT_HARD_MIN_KELVIN = 1e3;
  var CT_HARD_MAX_KELVIN = 2e4;
  var PLANCKIAN_MAX_KELVIN = 25e3;
  var PLANCKIAN_KANG_MIN_KELVIN = 1667;
  var LOW_PLANCKIAN_XY = [
    [1e3, 0.6528, 0.3445],
    [1100, 0.6383, 0.3567],
    [1200, 0.625, 0.3675],
    [1300, 0.6119, 0.3772],
    [1400, 0.5987, 0.3858],
    [1500, 0.5857, 0.3931],
    [1600, 0.5732, 0.3993],
    [1667, 0.564638, 0.402887]
  ];
  function cleanRgb(c4) {
    if (!Array.isArray(c4) || c4.length < 3) return null;
    const out = [0, 1, 2].map((i7) => Number(c4[i7]));
    return out.every(Number.isFinite) ? out.map((n5) => Math.max(0, Math.min(255, Math.round(n5)))) : null;
  }
  function rgbToHsv(rgb) {
    const [r5, g2, b3] = rgb;
    const v2 = Math.max(r5, g2, b3);
    const c4 = v2 - Math.min(r5, g2, b3);
    const sector = c4 && (v2 === r5 ? (g2 - b3) / c4 : v2 === g2 ? 2 + (b3 - r5) / c4 : 4 + (r5 - g2) / c4);
    return [60 * (sector < 0 ? sector + 6 : sector), v2 && c4 / v2, v2];
  }
  function hsvToRgb(h3, s4, v2) {
    const hue = (h3 % 360 + 360) % 360;
    const channel = (n5) => {
      const k2 = (n5 + hue / 60) % 6;
      return Math.round(v2 - v2 * s4 * Math.max(Math.min(k2, 4 - k2, 1), 0));
    };
    return [channel(5), channel(3), channel(1)];
  }
  function shownColour(rgb) {
    const clean = cleanRgb(rgb);
    if (!clean) return AMBER;
    const [h3, rawS, rawV] = rgbToHsv(clean);
    if (rawS < 0.1) {
      const t6 = Math.max(0, Math.min(1, (clean[0] - clean[2]) / 255 / 0.12));
      return t6 < 0.35 ? hsvToRgb(205, 0.2 + 0.2 * (0.35 - t6) / 0.35, 242) : hsvToRgb(46, 0.18 + 0.3 * t6, 245);
    }
    let s4 = rawS;
    let v2 = rawV;
    if (s4 < 0.4) s4 = 0.4 + (s4 - 0.1) * 0.35;
    else {
      s4 = Math.min(1, Math.pow(s4, 1.35) + 0.04);
      v2 = Math.round(v2 * (0.95 + 0.05 * (1 - s4)));
    }
    return hsvToRgb((h3 + 360) % 360, s4, v2);
  }
  function shiftHue(rgb, deg) {
    const base = shownColour(rgb);
    const [h3, s4, v2] = rgbToHsv(base);
    return hsvToRgb(h3 + deg, s4 > 0.08 ? Math.max(s4, 0.25) : s4, v2);
  }
  function rawShiftHue(rgb, deg) {
    const [h3, s4, v2] = rgbToHsv(rgb);
    return hsvToRgb(h3 + deg, s4, v2);
  }
  function coloursDiffer(a3, b3) {
    const [ha, sa] = rgbToHsv(a3);
    const [hb, sb] = rgbToHsv(b3);
    const dh = Math.min(Math.abs(ha - hb), 360 - Math.abs(ha - hb));
    return sa >= 0.15 && sb >= 0.15 && dh >= 24 || Math.abs(sa - sb) >= 0.35;
  }
  function paletteColoursDiffer(a3, b3) {
    return Math.max(Math.abs(a3[0] - b3[0]), Math.abs(a3[1] - b3[1]), Math.abs(a3[2] - b3[2])) > 18;
  }
  function distinctShownColours(rgbs, max = 4, differ = coloursDiffer) {
    const out = [];
    for (const raw of rgbs || []) {
      const rgb = cleanRgb(raw);
      if (!rgb) continue;
      const shown = shownColour(rgb);
      if (out.every((prev) => differ(shown, prev))) {
        out.push(shown);
        if (out.length >= max) break;
      }
    }
    return out;
  }
  function miredsToRgb(mireds) {
    const valid = Number.isFinite(mireds) && mireds > 0 ? mireds : DEFAULT_WARM_MIREDS;
    return kelvinToRgb(1e6 / valid);
  }
  function swatchRgbColors(swatch) {
    if (Array.isArray(swatch?.xy_colors) && swatch.xy_colors.length) {
      const rgbs = swatch.xy_colors.map((xy) => xyToRgb(xy)).filter((c4) => c4 !== null);
      if (rgbs.length) return rgbs;
    }
    const rawCt = swatch?.color_temperature;
    if (rawCt && typeof rawCt === "object") {
      const k2 = Number(rawCt.kelvin);
      if (Number.isFinite(k2) && k2 > 0) return [kelvinToRgb(k2)];
    }
    return [miredsToRgb(DEFAULT_WARM_MIREDS)];
  }
  function sceneRgbColors(scene) {
    if (!scene) return [miredsToRgb(DEFAULT_WARM_MIREDS)];
    if (scene.kind === "smart") {
      return scene.slot_swatch ? swatchRgbColors(scene.slot_swatch) : [miredsToRgb(DEFAULT_WARM_MIREDS)];
    }
    if (scene.kind === "saved") {
      const lamps = Array.isArray(scene.lamps) ? scene.lamps : [];
      if (!lamps.length) return [miredsToRgb(DEFAULT_WARM_MIREDS)];
      return lamps.map((lamp) => {
        if (lamp.xy != null) {
          const rgb = xyToRgb(lamp.xy);
          if (rgb) return rgb;
        }
        if (lamp.mireds != null) return miredsToRgb(lamp.mireds);
        return miredsToRgb(DEFAULT_WARM_MIREDS);
      });
    }
    return swatchRgbColors(scene);
  }
  function sceneBrightness(scene) {
    if (!scene) return [100];
    if (scene.kind === "smart") {
      return scene.slot_swatch?.brightness?.length ? [...scene.slot_swatch.brightness] : [100];
    }
    if (scene.kind === "saved") {
      return scene.lamps?.length ? scene.lamps.map((l4) => l4.brightness) : [1];
    }
    return scene.brightness?.length ? [...scene.brightness] : [100];
  }
  function isDynamicScene(scene) {
    return scene.kind === "palette" && (scene.xy_colors?.length ?? 0) >= 2;
  }
  function effectBarGradient(key, preset, chipRgb, rawWhite = false, isCustom = false) {
    if (key === "prism" && !isCustom) {
      return Number(preset) === 2 ? [[255, 148, 204], [255, 210, 134], [132, 232, 204], [142, 148, 255]] : [[116, 86, 255], [255, 78, 176], [255, 192, 74], [52, 220, 214]];
    }
    const shift = rawWhite ? rawShiftHue : shiftHue;
    if (key === "opal") {
      return [shift(chipRgb, -36), chipRgb, shift(chipRgb, 48)];
    }
    return [shift(chipRgb, -18), chipRgb, shift(chipRgb, 24)];
  }
  function rawEffectChip(scene) {
    const rgbs = sceneRgbColors(scene).map(cleanRgb).filter((c4) => c4 !== null);
    if (rgbs.length) return rgbs[0];
    const ct = colorTempFromScene(scene);
    if (ct) return kelvinToRgb(ct.kelvin);
    return AMBER;
  }
  function isWhiteEffectChip(chip, scene) {
    if ("color_temperature" in scene && scene.color_temperature) return true;
    const [, s4] = rgbToHsv(chip);
    return s4 < 0.15;
  }
  var PRISM_DEFAULT_XY = [0.2116, 0.0759];
  function isPrismCustomized(scene) {
    if (scene?.customized) return true;
    const fx = scene.kind === "effect" ? scene : null;
    if (Number(fx?.preset || 1) === 1) {
      if (fx?.color_temperature) return true;
      const xy = fx?.xy_colors?.[0];
      if (Array.isArray(xy) && xy.length === 2) {
        return Math.abs(xy[0] - PRISM_DEFAULT_XY[0]) > 2e-3 || Math.abs(xy[1] - PRISM_DEFAULT_XY[1]) > 2e-3;
      }
    }
    return false;
  }
  function effectStops(scene) {
    const raw = rawEffectChip(scene);
    const white = isWhiteEffectChip(raw, scene);
    const chip = white ? raw : shownColour(raw);
    const fx = scene.kind === "effect" ? scene : null;
    const base = fx?.base || scene?.key || "";
    const preset = Number(fx?.preset) || 1;
    const isCustom = scene?.source === "custom" || base === "prism" && isPrismCustomized(scene);
    return { chip, white, stops: effectBarGradient(base, preset, chip, white, isCustom) };
  }
  function liveLightStates(entityState, onMembers) {
    if (onMembers.length) return [...onMembers];
    return entityState?.state === "on" ? [entityState] : [];
  }
  function barColourState(scene, entityState, onMembers) {
    if (scene?.kind === "effect") {
      const { chip, stops } = effectStops(scene);
      return { rgb: chip, gradient: stops };
    }
    if (scene?.kind === "smart" || scene?.kind === "palette") {
      const slotKey = scene.kind === "smart" ? scene.slot_key : null;
      const isCapturedSlot = typeof slotKey === "string" && slotKey.startsWith("captured:");
      const raw = sceneRgbColors(scene);
      const validRaw = raw.map(cleanRgb).filter((c4) => c4 !== null);
      const stops = distinctShownColours(validRaw, 4, isCapturedSlot ? coloursDiffer : paletteColoursDiffer);
      if (stops.length >= 2) return { rgb: stops[0], gradient: stops };
      if (!isCapturedSlot && validRaw.length >= 2 && stops.length) return { rgb: stops[0], gradient: [] };
    } else if (scene?.kind === "saved") {
      const stops = distinctShownColours(sceneRgbColors(scene));
      if (stops.length >= 2) return { rgb: stops[0], gradient: stops };
    }
    const live = liveLightStates(entityState, onMembers);
    const rgb = lightsColour(live);
    const gradient = live.length >= 2 ? distinctShownColours(live.map(stateRgb)) : [];
    return { rgb, gradient };
  }
  var average = (rgbs) => [0, 1, 2].map((i7) => rgbs.reduce((sum, c4) => sum + c4[i7], 0) / rgbs.length);
  var hex = (rgb) => `#${rgb.map((c4) => Math.max(0, Math.min(255, Math.round(c4))).toString(16).padStart(2, "0")).join("")}`;
  var rgbOf = (value) => [
    parseInt(value.slice(1, 3), 16),
    parseInt(value.slice(3, 5), 16),
    parseInt(value.slice(5, 7), 16)
  ];
  function lightsColour(states) {
    const rgbs = states.map(stateRgb).filter((c4) => Array.isArray(c4));
    return shownColour(rgbs.length ? average(rgbs) : null);
  }
  var rgbLuminance = (rgb) => rgb.reduce((sum, c4, i7) => sum + [0.2126, 0.7152, 0.0722][i7] * (c4 / 255) ** 2.2, 0);
  var inkFor = (rgb) => rgbLuminance(rgb) < 0.18 ? "#fff" : "rgba(0, 0, 0, 0.87)";
  function gradientStops(colours, alpha, upTo = 100) {
    const last = colours.length - 1;
    return colours.map((c4, i7) => `rgba(${c4}, ${alpha(i7 / last).toFixed(2)}) ${Math.round(i7 / last * upTo)}%`).join(", ");
  }
  var SPREAD = 1.5;
  var toLin = (c4) => {
    const norm = c4 / 255;
    return norm > 0.04045 ? ((norm + 0.055) / 1.055) ** 2.4 : norm / 12.92;
  };
  var fromLin = (c4) => Math.round(255 * Math.max(0, Math.min(1, c4 <= 31308e-7 ? 12.92 * c4 : 1.055 * c4 ** (1 / 2.4) - 0.055)));
  function rgbToOklab([r5, g2, b3]) {
    const rl = toLin(r5);
    const gl = toLin(g2);
    const bl = toLin(b3);
    const l4 = Math.cbrt(0.4122214708 * rl + 0.5363325363 * gl + 0.0514459929 * bl);
    const m3 = Math.cbrt(0.2119034982 * rl + 0.6806995451 * gl + 0.1073969566 * bl);
    const s4 = Math.cbrt(0.0883024619 * rl + 0.2817188376 * gl + 0.6299787005 * bl);
    return [
      0.2104542553 * l4 + 0.793617785 * m3 - 0.0040720468 * s4,
      1.9779984951 * l4 - 2.428592205 * m3 + 0.4505937099 * s4,
      0.0259040371 * l4 + 0.7827717662 * m3 - 0.808675766 * s4
    ];
  }
  function oklabToRgb([L2, a3, b3]) {
    const l4 = (L2 + 0.3963377774 * a3 + 0.2158037573 * b3) ** 3;
    const m3 = (L2 - 0.1055613458 * a3 - 0.0638541728 * b3) ** 3;
    const s4 = (L2 - 0.0894841775 * a3 - 1.291485548 * b3) ** 3;
    return [
      fromLin(4.0767416621 * l4 - 3.3077115913 * m3 + 0.2309699292 * s4),
      fromLin(-1.2684380046 * l4 + 2.6097574011 * m3 - 0.3413193965 * s4),
      fromLin(-0.0041960863 * l4 - 0.7034186147 * m3 + 1.707614701 * s4)
    ];
  }
  function sceneContrast(colours, bri) {
    const labs = colours.map(rgbToOklab);
    const mean = [0, 1, 2].map((i7) => labs.reduce((sum, x2) => sum + x2[i7], 0) / labs.length);
    const k2 = labs.length > 1 ? SPREAD : 1;
    const light = typeof bri === "number" && Number.isFinite(bri) ? 0.9 + 0.1 * Math.min(100, Math.max(0, bri)) / 80 : 1;
    return labs.map(
      ([L2, a3, b3]) => oklabToRgb([L2 * light, mean[1] + (a3 - mean[1]) * k2, mean[2] + (b3 - mean[2]) * k2])
    );
  }
  var sceneBri = (scene) => {
    if (!scene) return null;
    const list = sceneBrightness(scene).filter(Number.isFinite);
    return list.length ? list.reduce((a3, b3) => a3 + b3, 0) / list.length : null;
  };
  function sceneLook(rgbs, { raw = false, bri = null } = {}) {
    const valid = Array.isArray(rgbs) ? rgbs.map(cleanRgb).filter((c4) => c4 !== null) : [];
    const colours = raw ? valid.length ? valid : [AMBER] : rgbs?.length ? rgbs.map((c4) => shownColour(cleanRgb(c4))) : [AMBER];
    const shown = raw ? colours : sceneContrast(colours, bri);
    colours.splice(0, colours.length, ...shown);
    if (colours.length === 1) colours.push(colours[0]);
    const lower = colours.slice(Math.floor(colours.length / 2));
    return {
      "--tint": `linear-gradient(115deg, ${gradientStops(colours, (f3) => 0.32 - 0.28 * f3, 85)})`,
      "--wash": `linear-gradient(180deg, rgba(255, 255, 255, 0.28), rgba(255, 255, 255, 0) 45%, rgba(0, 0, 0, 0.1)), linear-gradient(135deg, ${gradientStops(colours, (f3) => 0.94 - 0.08 * f3, 100)})`,
      "--c0": `rgb(${colours.reduce((a3, c4) => rgbToHsv(c4)[1] > rgbToHsv(a3)[1] ? c4 : a3)})`,
      "--swatch": `radial-gradient(circle at 35% 30%, rgba(255, 255, 255, 0.55), transparent 60%),
      conic-gradient(from 200deg, ${[...colours, colours[0]].map((c4) => `rgb(${c4})`).join(", ")})`,
      "--ink": inkFor(average(lower))
    };
  }
  function sceneColours(scene) {
    if (scene.kind === "effect") return effectStops(scene).stops;
    return sceneRgbColors(scene);
  }
  function planckianXy(kelvin) {
    const num = Number(kelvin);
    const k2 = Math.min(PLANCKIAN_MAX_KELVIN, Math.max(CT_HARD_MIN_KELVIN, Number.isFinite(num) && num > 0 ? num : 2700));
    if (k2 < PLANCKIAN_KANG_MIN_KELVIN) {
      for (let i7 = 0; i7 < LOW_PLANCKIAN_XY.length - 1; i7++) {
        const [k0, x0, y0] = LOW_PLANCKIAN_XY[i7];
        const [k1, x1, y1] = LOW_PLANCKIAN_XY[i7 + 1];
        if (k2 >= k0 && k2 <= k1) {
          const frac = (k2 - k0) / (k1 - k0);
          return [x0 + (x1 - x0) * frac, y0 + (y1 - y0) * frac];
        }
      }
      return [LOW_PLANCKIAN_XY[0][1], LOW_PLANCKIAN_XY[0][2]];
    }
    const t6 = 1e3 / k2;
    const x2 = k2 <= 4e3 ? -0.2661239 * t6 ** 3 - 0.2343589 * t6 ** 2 + 0.8776956 * t6 + 0.17991 : -3.0258469 * t6 ** 3 + 2.1070379 * t6 ** 2 + 0.2226347 * t6 + 0.24039;
    let y3;
    if (k2 <= 2222) {
      y3 = -1.1063814 * x2 ** 3 - 1.3481102 * x2 ** 2 + 2.18555832 * x2 - 0.20219683;
    } else if (k2 <= 4e3) {
      y3 = -0.9549476 * x2 ** 3 - 1.37418593 * x2 ** 2 + 2.09137015 * x2 - 0.16748867;
    } else {
      y3 = 3.081758 * x2 ** 3 - 5.8733867 * x2 ** 2 + 3.75112997 * x2 - 0.37001483;
    }
    return [x2, y3];
  }
  function xyToRgb(xy) {
    if (!Array.isArray(xy) || xy.length < 2) return null;
    const x2 = Number(xy[0]);
    const y3 = Number(xy[1]);
    if (!Number.isFinite(x2) || !Number.isFinite(y3)) return null;
    const vy = Math.max(y3, 1e-11);
    const X = x2 / vy;
    const Y = 1;
    const Z2 = (1 - x2 - y3) / vy;
    const r5 = Math.max(0, 3.2404542 * X - 1.5371385 * Y - 0.4985314 * Z2);
    const g2 = Math.max(0, -0.969266 * X + 1.8760108 * Y + 0.041556 * Z2);
    const b3 = Math.max(0, 0.0556434 * X - 0.2040259 * Y + 1.0572252 * Z2);
    const peak = Math.max(r5, g2, b3);
    if (peak <= 0) return [0, 0, 0];
    return [fromLin(r5 / peak), fromLin(g2 / peak), fromLin(b3 / peak)];
  }
  function kelvinToRgb(kelvin) {
    return xyToRgb(planckianXy(kelvin)) ?? [...AMBER];
  }
  function stateRgb(state) {
    const attrs = state?.attributes;
    if (!attrs) return null;
    const k2 = Number(attrs.color_temp_kelvin);
    const validK = Number.isFinite(k2) && k2 > 0;
    if (attrs.color_mode === "color_temp" && validK) return kelvinToRgb(k2);
    if (attrs.color_mode === "xy") {
      const rgb = xyToRgb(attrs.xy_color);
      if (rgb) return rgb;
    }
    return cleanRgb(attrs.rgb_color) || (validK ? kelvinToRgb(k2) : null) || xyToRgb(attrs.xy_color);
  }
  function colorTempFromScene(scene) {
    const raw = scene && "color_temperature" in scene ? scene.color_temperature : void 0;
    if (!raw || typeof raw !== "object") return null;
    const kelvin = Number(raw.kelvin);
    if (!Number.isFinite(kelvin) || kelvin <= 0) return null;
    const briArr = scene && "brightness" in scene ? scene.brightness : void 0;
    const fallbackBri = Array.isArray(briArr) && Number.isFinite(Number(briArr[0])) ? Number(briArr[0]) : 70;
    const bri = Number.isFinite(Number(raw.brightness)) ? Number(raw.brightness) : fallbackBri;
    return {
      kelvin: Math.min(CT_HARD_MAX_KELVIN, Math.max(CT_HARD_MIN_KELVIN, Math.round(kelvin))),
      brightness: Math.min(100, Math.max(1, Math.round(bri)))
    };
  }
  var cloneColorTemp = (ct) => ct ? { kelvin: ct.kelvin, brightness: ct.brightness } : null;

  // frontend/src/constants.ts
  var DOMAIN = "scenic_zha";
  var STRATEGY = "custom:scenic-zha";
  var PENDING_MS = 5e3;
  var PICK_UP_MS = 250;
  var SHARED_RETRY_S = 5;
  var SHARED_TRIES = 36;
  var CARD_RETRY_S = 5;
  var CARD_TRIES = 36;
  var SMART_ICONS = {
    natural_light: "mdi:sun-clock",
    golden_hours: "mdi:weather-sunset",
    natures_colours: "mdi:leaf"
  };
  var STANDARD_ICONS = {
    dimmed: "mdi:brightness-4",
    relax: "mdi:sofa",
    read: "mdi:book-open-variant",
    bright: "mdi:brightness-7",
    nightlight: "mdi:weather-night",
    concentrate: "mdi:lightbulb-on",
    energize: "mdi:lightning-bolt",
    rest: "mdi:candle",
    cool_bright: "mdi:white-balance-sunny",
    daylight_bright: "mdi:weather-sunny"
  };
  var EFFECT_ICONS = {
    candle: "mdi:candle",
    fire: "mdi:fire",
    glisten: "mdi:shimmer",
    sparkle: "mdi:creation",
    underwater: "mdi:waves",
    cosmos: "mdi:star-four-points",
    sunbeam: "mdi:weather-sunny",
    enchant: "mdi:auto-fix",
    prism: "mdi:diamond-stone",
    opal: "mdi:blur"
  };
  var KIND_DEFAULT_ICONS = {
    smart: "mdi:sun-clock",
    standard: "mdi:lightbulb-outline",
    saved: "mdi:bookmark-outline",
    effect: "mdi:shimmer",
    palette: "mdi:palette"
  };
  function sceneIcon(scene) {
    const { kind, key, base } = scene;
    if (kind === "smart") return SMART_ICONS[key] ?? KIND_DEFAULT_ICONS.smart;
    if (kind === "standard") return STANDARD_ICONS[key] ?? KIND_DEFAULT_ICONS.standard;
    if (kind === "effect") {
      const effectKey = base || key;
      return EFFECT_ICONS[effectKey] ?? KIND_DEFAULT_ICONS.effect;
    }
    return KIND_DEFAULT_ICONS[kind] ?? "mdi:palette";
  }
  function mk(tag, props = {}, ...kids) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...kids);
    return node;
  }
  function haIcon(icon) {
    const el = document.createElement("ha-icon");
    el.setAttribute("icon", icon);
    return el;
  }

  // frontend/src/library.ts
  function effectSpeedRange(scene) {
    const num = (v2, fallback) => typeof v2 === "number" && Number.isFinite(v2) ? Math.min(1, Math.max(0, v2)) : fallback;
    const min = num(scene?.min_speed, 0);
    const rawMax = num(scene?.max_speed, 1);
    const max = rawMax > min ? rawMax : 1;
    const minSafe = rawMax > min ? min : 0;
    const def = Math.min(max, Math.max(minSafe, num(scene?.default_speed, 0.5)));
    return { min: minSafe, max, def };
  }
  var EFFECT_SPEED_STEPS = 12;
  function nearestEffectSpeedStep(speed, range) {
    const val = typeof speed === "number" && Number.isFinite(speed) ? speed : range.def;
    const clamped = Math.min(range.max, Math.max(range.min, val));
    const span = range.max - range.min;
    if (span <= 0) return 1;
    const pos = (clamped - range.min) / span * (EFFECT_SPEED_STEPS - 1);
    return Math.max(1, Math.min(EFFECT_SPEED_STEPS, Math.ceil(pos - 0.5) + 1));
  }
  function effectSpeedFromStep(step, range) {
    const n5 = Number(step);
    const defStep = nearestEffectSpeedStep(range.def, range);
    const clamped = Math.max(1, Math.min(EFFECT_SPEED_STEPS, Math.round(Number.isFinite(n5) ? n5 : defStep)));
    if (clamped === defStep) return range.def;
    const raw = range.min + (clamped - 1) / (EFFECT_SPEED_STEPS - 1) * (range.max - range.min);
    return Math.round(raw * 1e4) / 1e4;
  }
  var DEFAULT_FRONT_SCENES = [
    "natural_light",
    "cool_bright",
    "read",
    "concentrate",
    "energize",
    "relax",
    "rest",
    "nightlight"
  ];
  function defaultSceneOrder(all) {
    const front = DEFAULT_FRONT_SCENES.filter((id) => all.includes(id));
    const rest = all.filter((id) => !front.includes(id));
    return { order: [...front, ...rest] };
  }
  function sceneOrder(all, saved) {
    const s4 = saved || defaultSceneOrder(all);
    const savedOrder = Array.isArray(s4.order) ? s4.order : [];
    const unseen = all.filter((id) => !savedOrder.includes(id));
    const order = [...savedOrder.filter((id) => all.includes(id)), ...unseen];
    return { order };
  }
  function stripRows(count) {
    return count <= 3 ? 1 : 2;
  }
  function stripSizes(width) {
    const cw = Math.max(96, Math.min(132, (width - 3 * 10) / 3.35));
    return {
      cw,
      rh: Math.round(Math.max(116, Math.min(138, cw * 1.14)))
    };
  }
  var DYNAMIC_SPEED_STEPS = [
    0.3730158,
    0.4365079,
    0.4841269,
    0.5,
    0.5396825,
    0.563492,
    0.6031746,
    0.6269841,
    0.7301587,
    0.7539682,
    0.8174603,
    0.8809523
  ];
  var DEFAULT_SPEED = DYNAMIC_SPEED_STEPS[7];
  function nearestDynamicSpeedStep(speed) {
    const val = typeof speed === "number" && Number.isFinite(speed) ? speed : DEFAULT_SPEED;
    let best = 0;
    let bestDist = Math.abs(DYNAMIC_SPEED_STEPS[0] - val);
    for (let i7 = 1; i7 < DYNAMIC_SPEED_STEPS.length; i7++) {
      const dist = Math.abs(DYNAMIC_SPEED_STEPS[i7] - val);
      if (dist < bestDist) {
        bestDist = dist;
        best = i7;
      }
    }
    return best + 1;
  }
  function dynamicSpeedFromStep(step) {
    const n5 = Number(step);
    const clamped = Math.max(1, Math.min(12, Math.round(Number.isFinite(n5) ? n5 : 8)));
    return DYNAMIC_SPEED_STEPS[clamped - 1];
  }
  function paletteStopsFromScene(scene) {
    if (!scene) return [{ rgb: [255, 170, 90], brightness: 70 }];
    const rgbs = sceneRgbColors(scene).map((c4, i7) => ({ rgb: cleanRgb(c4), i: i7 })).filter((e5) => e5.rgb !== null);
    const bris = sceneBrightness(scene);
    const xys = "xy_colors" in scene && Array.isArray(scene.xy_colors) ? scene.xy_colors : [];
    let stops = rgbs.slice(0, 9).map(({ rgb, i: i7 }) => {
      const stop = {
        rgb,
        brightness: Math.min(100, Math.max(1, Math.round(Number(bris[i7]) || 70)))
      };
      const xy = xys[i7];
      if (Array.isArray(xy) && xy.length === 2) {
        const [x2, y3] = xy;
        if (typeof x2 === "number" && typeof y3 === "number" && Number.isFinite(x2) && Number.isFinite(y3)) {
          stop.xy = [x2, y3];
        }
      }
      return stop;
    });
    if (stops.length === 0) {
      stops = [{ rgb: [255, 170, 90], brightness: 70 }];
    }
    return stops;
  }
  var DEFAULT_SMART_TRANSITION = 60;
  function defaultSmartSlots() {
    return [
      { kind: "time", scene_key: "energize", hour: 7, minute: 0 },
      { kind: "sunset", scene_key: "relax", offset_minutes: 0 }
    ];
  }
  function normalizeSmartSlot(raw) {
    const kind = raw?.kind === "sunrise" || raw?.kind === "sunset" ? raw.kind : "time";
    const scene_key = typeof raw?.scene_key === "string" && raw.scene_key.trim() ? raw.scene_key.trim() : "relax";
    if (kind === "time") {
      const hourVal = raw && "hour" in raw ? raw.hour : void 0;
      const minVal = raw && "minute" in raw ? raw.minute : void 0;
      const hour = Math.max(0, Math.min(23, Math.trunc(Number(hourVal) || 0)));
      const minute = Math.max(0, Math.min(59, Math.trunc(Number(minVal) || 0)));
      return { kind: "time", scene_key, hour, minute };
    }
    const offsetVal = raw && "offset_minutes" in raw ? raw.offset_minutes : void 0;
    const offset_minutes = Math.max(-720, Math.min(720, Math.trunc(Number(offsetVal) || 0)));
    return { kind, scene_key, offset_minutes };
  }
  function smartSlotNominalMinutes(slot) {
    return slot.kind === "time" ? slot.hour * 60 + slot.minute : (slot.kind === "sunrise" ? 360 : 1080) + (slot.offset_minutes || 0);
  }
  function sortSmartSlots(slots) {
    return slots.sort((a3, b3) => smartSlotNominalMinutes(a3) - smartSlotNominalMinutes(b3));
  }
  function smartSlotsFromScene(scene) {
    if (scene?.kind === "smart" && Array.isArray(scene.slots) && scene.slots.length >= 2) {
      return sortSmartSlots(scene.slots.slice(0, 24).map(normalizeSmartSlot));
    }
    return defaultSmartSlots();
  }
  function formatSlotTime(hour, minute) {
    const h3 = Math.max(0, Math.min(23, Math.trunc(Number(hour) || 0)));
    const m3 = Math.max(0, Math.min(59, Math.trunc(Number(minute) || 0)));
    return `${String(h3).padStart(2, "0")}:${String(m3).padStart(2, "0")}`;
  }
  function parseSlotTime(value) {
    const match = /^(\d{1,2}):(\d{2})$/.exec(String(value || "").trim());
    if (!match) return null;
    const hour = Number(match[1]);
    const minute = Number(match[2]);
    if (!Number.isInteger(hour) || !Number.isInteger(minute) || hour < 0 || hour > 23 || minute < 0 || minute > 59) {
      return null;
    }
    return { hour, minute };
  }
  function isValidFixedSlotTime(slot) {
    return slot?.kind === "time" && typeof slot.hour === "number" && Number.isInteger(slot.hour) && slot.hour >= 0 && slot.hour <= 23 && typeof slot.minute === "number" && Number.isInteger(slot.minute) && slot.minute >= 0 && slot.minute <= 59;
  }
  function smartFixedMinGapSeconds(slots) {
    const mins = (slots || []).filter((s4) => isValidFixedSlotTime(s4)).map((s4) => s4.hour * 60 + s4.minute).sort((a3, b3) => a3 - b3);
    if (mins.length < 2) return null;
    let minGap = Infinity;
    for (let i7 = 1; i7 < mins.length; i7++) {
      const gap = mins[i7] - mins[i7 - 1];
      if (gap < minGap) minGap = gap;
    }
    const wrap = 1440 - mins[mins.length - 1] + mins[0];
    if (wrap < minGap) minGap = wrap;
    return minGap * 60;
  }
  var defaultStaticColour = () => ({ rgb: [255, 178, 94], brightness: 75 });
  var defaultDynamicStops = () => [
    { rgb: [255, 106, 61], brightness: 90 },
    { rgb: [255, 181, 71], brightness: 80 },
    { rgb: [122, 75, 224], brightness: 75 }
  ];
  var cloneColourStop = (stop) => ({
    rgb: [...stop.rgb],
    brightness: stop.brightness,
    ...stop.xy ? { xy: [...stop.xy] } : {}
  });
  var LIBRARY_SPLITS = [
    ["dynamic", "Dynamic"],
    ["effect", "Effects"],
    ["static", "Static"],
    ["smart", "24hr"]
  ];
  var LIBRARY_SPLIT_LABELS = Object.fromEntries(LIBRARY_SPLITS);
  var librarySplitLabel = (split) => LIBRARY_SPLIT_LABELS[split] ?? "Dynamic";
  function isCustomLibraryScene(scene) {
    return scene?.kind === "palette" && scene?.source === "custom";
  }
  function isStaticCustomScene(scene) {
    return Boolean(scene && isCustomLibraryScene(scene) && !isDynamicScene(scene));
  }
  function librarySceneSplit(scene) {
    if (scene?.kind === "smart") return "smart";
    if (scene?.kind === "effect") return "effect";
    if (scene?.kind === "standard" || isStaticCustomScene(scene)) return "static";
    return "dynamic";
  }
  function isBuiltinScene(scene) {
    return Boolean(scene && (scene.kind === "standard" || scene.source === "builtin"));
  }
  function sceneCategories(scene) {
    const cats = "categories" in scene ? scene.categories : void 0;
    return Array.isArray(cats) ? cats.filter((c4) => typeof c4 === "string" && Boolean(c4.trim())).map((c4) => c4.trim()) : [];
  }
  function sceneEffectCategoryName(scene, effectCategories = []) {
    if (scene?.kind !== "effect" || scene?.source === "custom" || !Array.isArray(effectCategories)) return "";
    const base = scene.base || scene.key;
    const cat = effectCategories.find((c4) => Array.isArray(c4?.effects) && c4.effects.includes(base));
    return cat?.name || "";
  }
  function groupLibraryScenes(scenes, initialKeys) {
    const have = initialKeys instanceof Set ? initialKeys : new Set(initialKeys || []);
    const list = Array.isArray(scenes) ? scenes : [];
    const presetsByBase = /* @__PURE__ */ new Map();
    for (const s4 of list) {
      if (s4?.kind === "effect" && s4.source !== "custom") {
        const base = s4.base || s4.key;
        const bucket = presetsByBase.get(base);
        if (bucket) bucket.push(s4);
        else presetsByBase.set(base, [s4]);
      }
    }
    const seenBases = /* @__PURE__ */ new Set();
    const out = [];
    for (const s4 of list) {
      if (!s4 || s4.kind === "saved") continue;
      if (s4.kind === "effect" && s4.source !== "custom") {
        const base = s4.base || s4.key;
        if (seenBases.has(base)) continue;
        seenBases.add(base);
        if (have.has(base)) continue;
        const presets = [...presetsByBase.get(base) || [s4]].sort(
          (a3, b3) => (Number(a3.preset) || 1) - (Number(b3.preset) || 1)
        );
        const primary = presets.find((p4) => (Number(p4.preset) || 1) === 1) || presets[0];
        out.push({ ...primary, presets });
      } else {
        if (have.has(s4.key)) continue;
        out.push(s4);
      }
    }
    return out;
  }
  function subCategoriesForSplit(split, availableScenes, paletteCategories = [], effectCategories = []) {
    const list = Array.isArray(availableScenes) ? availableScenes : [];
    if (split === "dynamic") {
      const dyn = list.filter((s4) => librarySceneSplit(s4) === "dynamic");
      const matchingGalleryCats = (Array.isArray(paletteCategories) ? paletteCategories : []).filter(
        (cat) => dyn.some((s4) => "categories" in s4 && Array.isArray(s4.categories) && s4.categories.includes(cat))
      );
      const hasCustomDyn = dyn.some((s4) => isCustomLibraryScene(s4));
      return [
        ["all", "All"],
        ...matchingGalleryCats.map((c4) => [c4, c4]),
        ...hasCustomDyn ? [["__custom__", "Custom"]] : []
      ];
    }
    if (split === "effect") {
      const eff = list.filter((s4) => librarySceneSplit(s4) === "effect");
      const matchingEffectCats = (Array.isArray(effectCategories) ? effectCategories : []).filter(
        (cat) => Array.isArray(cat?.effects) && eff.some((s4) => s4.source !== "custom" && cat.effects.includes(s4.base || s4.key))
      );
      const hasCustomEff = eff.some((s4) => s4.source === "custom");
      return [
        ["all", "All"],
        ...matchingEffectCats.map((c4) => [c4.key, c4.name]),
        ...hasCustomEff ? [["__custom__", "Custom"]] : []
      ];
    }
    return [];
  }
  function matchesSubCategory(scene, split, subChip) {
    if (!subChip || subChip === "all") return true;
    if (split === "dynamic") {
      return subChip === "__custom__" ? isCustomLibraryScene(scene) : Boolean(scene && "categories" in scene && scene.categories?.includes(subChip));
    }
    return true;
  }
  function matchesLibraryPrefix(text, query) {
    if (!text) return false;
    const lower = String(text).toLowerCase();
    return lower.startsWith(query) || lower.split(/[\s\-·]+/).some((word) => word.startsWith(query));
  }
  function matchesLibrarySearch(scene, query, effectCategories = []) {
    if (!scene) return false;
    if (!query) return true;
    const q = String(query).toLowerCase();
    const cats = sceneCategories(scene);
    const effCatName = sceneEffectCategoryName(scene, effectCategories);
    const fx = scene.kind === "effect" ? scene : null;
    const presetNames = Array.isArray(fx?.presets) ? fx.presets.map((p4) => p4?.chip_name) : [];
    const identityFields = [
      scene.name,
      scene.key,
      ...cats,
      effCatName,
      scene.kind === "smart" ? scene.slot_label : void 0,
      fx?.chip_name,
      fx?.base,
      ...presetNames
    ];
    if (identityFields.some((value) => value && String(value).toLowerCase().includes(q))) {
      return true;
    }
    const split = librarySceneSplit(scene);
    const kindSynonyms = [librarySplitLabel(split)];
    if (scene.kind === "smart") {
      kindSynonyms.push("smart", "24hr", "24hr scene", "24-hour", "24 hour");
      if (scene.source === "custom") kindSynonyms.push("custom", "custom 24hr", "custom smart");
    } else if (scene.kind === "standard") kindSynonyms.push("standard", "white");
    else if (scene.kind === "effect") {
      kindSynonyms.push("effect", "effects", "hue effect");
      if (scene.source === "custom") kindSynonyms.push("custom", "custom effect");
    } else if (isCustomLibraryScene(scene)) {
      if (isStaticCustomScene(scene)) kindSynonyms.push("custom", "static", "custom static");
      else kindSynonyms.push("custom", "custom dynamic", "custom palette");
    } else kindSynonyms.push("dynamic scene");
    return kindSynonyms.some((term) => matchesLibraryPrefix(term, q));
  }
  function gallerySectionRows(count) {
    return count <= 4 ? 1 : 2;
  }
  var GALLERY_DEFAULT_ORDER = [
    "energize",
    "read",
    "rest",
    "relax",
    "concentrate",
    "nightlight",
    "cool_bright",
    "bright",
    "dimmed",
    "daylight_bright"
  ];
  function sortGalleryDefaults(scenes) {
    const rank = (s4) => {
      const idx = GALLERY_DEFAULT_ORDER.indexOf(s4.key);
      return idx < 0 ? GALLERY_DEFAULT_ORDER.length : idx;
    };
    return [...scenes].sort((a3, b3) => rank(a3) - rank(b3));
  }
  function buildGallerySections(availableScenes, paletteCategories = [], { chip = "all" } = {}) {
    const pool = (Array.isArray(availableScenes) ? availableScenes : []).filter((s4) => s4 && s4.kind !== "effect" && s4.kind !== "saved");
    const cats = Array.isArray(paletteCategories) ? paletteCategories : [];
    const sections = [];
    const push = (key, title, scenes, carousel) => {
      if (scenes.length) sections.push({ key, title, scenes, carousel });
    };
    if (chip === "smart") {
      push("smart", "All-Day Scenes", pool.filter((s4) => s4.kind === "smart" && s4.source !== "custom"), false);
      push("custom_smart", "Custom 24hr", pool.filter((s4) => s4.kind === "smart" && s4.source === "custom"), false);
      return sections;
    }
    if (chip === "static") {
      push("defaults", "Defaults", sortGalleryDefaults(pool.filter((s4) => s4.kind === "standard")), false);
      push("custom_static", "Custom static", pool.filter((s4) => isStaticCustomScene(s4)), false);
      return sections;
    }
    if (chip === "dynamic") {
      const dyn2 = pool.filter((s4) => librarySceneSplit(s4) === "dynamic");
      for (const cat of cats) {
        push(cat, cat, dyn2.filter((s4) => "categories" in s4 && Array.isArray(s4.categories) && s4.categories.includes(cat)), true);
      }
      push("custom_dynamic", "Custom", dyn2.filter((s4) => isCustomLibraryScene(s4)), true);
      return sections;
    }
    push("all_day", "All-Day Scenes", pool.filter((s4) => s4.kind === "smart"), true);
    push("defaults", "Defaults", sortGalleryDefaults(pool.filter((s4) => s4.kind === "standard")), true);
    const dyn = pool.filter((s4) => librarySceneSplit(s4) === "dynamic");
    for (const cat of cats) {
      if (cat === "All-Day Scenes") continue;
      push(cat, cat, dyn.filter((s4) => "categories" in s4 && Array.isArray(s4.categories) && s4.categories.includes(cat)), true);
    }
    push("custom", "Custom", pool.filter((s4) => isCustomLibraryScene(s4)), true);
    return sections;
  }
  function buildEffectSections(availableScenes, effectCategories = []) {
    const eff = (Array.isArray(availableScenes) ? availableScenes : []).filter((s4) => s4?.kind === "effect");
    const cats = Array.isArray(effectCategories) ? effectCategories : [];
    const matched = /* @__PURE__ */ new Set();
    const sections = [];
    for (const cat of cats) {
      const list = eff.filter(
        (s4) => s4.source !== "custom" && Array.isArray(cat?.effects) && cat.effects.includes(s4.base || s4.key)
      );
      for (const s4 of list) matched.add(s4.key);
      if (list.length) sections.push({ key: cat.key, title: cat.name, scenes: list });
    }
    const other = eff.filter((s4) => s4.source !== "custom" && !matched.has(s4.key));
    if (other.length) sections.push({ key: "__other__", title: "Effects", scenes: other });
    const custom = eff.filter((s4) => s4.source === "custom");
    if (custom.length) sections.push({ key: "__custom__", title: "Custom", scenes: custom });
    return sections;
  }
  function indexLibraryEffects(scenes) {
    const basesByKey = /* @__PURE__ */ new Map();
    const presetsByBase = /* @__PURE__ */ new Map();
    const seenPresetKeys = /* @__PURE__ */ new Set();
    for (const sc of scenes || []) {
      if (sc?.kind !== "effect" || sc.source === "custom") continue;
      const base = sc.base || sc.key;
      const preset = Number(sc.preset) || 1;
      const pk = `${base}:${preset}`;
      if (!seenPresetKeys.has(pk)) {
        seenPresetKeys.add(pk);
        const bucket = presetsByBase.get(base);
        if (bucket) bucket.push(sc);
        else presetsByBase.set(base, [sc]);
      }
    }
    for (const [base, list] of presetsByBase) {
      list.sort((a3, b3) => (Number(a3.preset) || 1) - (Number(b3.preset) || 1));
      basesByKey.set(base, list[0]);
    }
    return { basesByKey, presetsByBase };
  }
  function filterEffectPresets(presets, base, hasColor) {
    const all = Array.isArray(presets) ? [...presets] : [];
    if (hasColor) return all;
    return all.filter((p4) => Boolean(colorTempFromScene(p4)) || base === "candle" && (Number(p4.preset) || 1) === 1);
  }
  function isEffectPresetActive(preset, state, { hasColor = true, base = null } = {}) {
    if (!state) return false;
    const pct = colorTempFromScene(preset);
    if (state.white) {
      return Boolean(pct && state.kelvin !== void 0 && Math.abs(Math.round(pct.kelvin) - state.kelvin) <= 10);
    }
    if (!state.xy && !state.rgb) {
      const fxBase = base ?? state.base;
      return !pct && !hasColor && fxBase === "candle" && (Number(preset.preset) || 1) === 1;
    }
    const pxy = preset?.xy_colors?.[0];
    if (state.xy && Array.isArray(pxy) && pxy.length === 2) {
      return Math.abs(pxy[0] - state.xy[0]) < 2e-3 && Math.abs(pxy[1] - state.xy[1]) < 2e-3;
    }
    return false;
  }
  function effectColourPayload(fx) {
    if (fx.white && fx.kelvin !== void 0) return { kelvin: fx.kelvin };
    if (fx.xy) return { xy: [...fx.xy] };
    return fx.rgb ? { rgb: [...fx.rgb] } : {};
  }

  // frontend/src/add-scene-logic.ts
  var TRIO_GRADIENTS = [
    "linear-gradient(135deg, #c9b6f0, #7a6bc4)",
    "linear-gradient(135deg, #f3c4b2, #a86c6d)",
    "linear-gradient(135deg, #f5e29f, #4c9da8)"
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
    const lookup = (key) => (sceneByKey instanceof Map ? sceneByKey.get(key) : sceneByKey[key]) || null;
    const slotOrder = (slot) => {
      const rawH = slot.kind === "time" ? slot.hour + slot.minute / 60 : (slot.kind === "sunrise" ? 6 : 18.5) + (slot.offset_minutes || 0) / 60;
      const modH = (rawH % 24 + 24) % 24;
      return modH < 5 ? modH + 24 : modH;
    };
    const sorted = scene.slots.map((raw, idx) => ({ slot: normalizeSmartSlot(raw), idx })).sort((a3, b3) => slotOrder(a3.slot) - slotOrder(b3.slot) || a3.idx - b3.idx).map((entry) => entry.slot);
    const sampled = sorted.length <= 4 ? sorted : [0, 1, 2, 3].map((i7) => sorted[Math.round(i7 * (sorted.length - 1) / 3)]);
    const stops = [];
    for (const slot of sampled) {
      const target = lookup(slot.scene_key);
      if (!target) continue;
      const rawColours = sceneColours(target);
      const colours = Array.isArray(rawColours) ? rawColours.map(cleanRgb).filter((c4) => c4 !== null) : [];
      if (!colours.length) continue;
      stops.push({ colours, bri: sceneBri(target) });
    }
    return stops.length >= 2 ? stops : [];
  }

  // frontend/src/i18n.ts
  function resolveLanguage(source) {
    const raw = typeof source === "string" ? source : source?.language || source?.locale?.language || "";
    const prefix = raw.trim().toLowerCase().split(/[-_]/)[0];
    return prefix === "nl" ? "nl" : "en";
  }
  var EN_STRINGS = {
    // Common actions & labels
    common_cancel: "Cancel",
    common_save: "Save",
    common_delete: "Delete",
    common_remove: "Remove",
    common_reset: "Reset",
    common_discard: "Discard",
    common_close: "Close",
    common_back: "Back",
    common_search: "Search",
    common_edit: "Edit",
    common_done: "Done",
    common_add: "Add",
    common_run: "Run",
    common_default: "Default",
    common_custom: "Custom",
    common_all: "All",
    // Device / room / light states & ARIA
    state_off: "Off",
    state_on: "On",
    state_unavailable: "Unavailable",
    state_not_responding: "Not responding",
    state_offline: "Offline",
    state_all_off: "All off",
    state_all_lights_off: "All lights off",
    state_n_of_total_on: "{n} of {total} on",
    state_n_offline: "{n} offline",
    state_light_offline: "{n} light offline",
    state_lights_offline: "{n} lights offline",
    state_toggle_name: "Toggle {name}",
    state_open_name: "Open {name}",
    state_brightness_of_name: "Brightness of {name}",
    // App & overview
    app_rooms: "Rooms",
    app_edit_order: "Edit order",
    app_done_editing_order: "Done editing order",
    app_starting: "Scenic-ZHA is starting…",
    app_not_set_up: "Scenic-ZHA isn't set up.",
    app_open_integration: "Open Scenic-ZHA integration",
    app_no_rooms: "No rooms yet. Create a ZHA group or configure Scenic-ZHA to add rooms.",
    app_configure_zha_groups: "Configure ZHA groups",
    app_room_not_found: "Scenic-ZHA room not found.",
    app_card_editor_room: "Room",
    app_card_editor_light: "Light",
    app_card_choose_error: "Choose a Scenic-ZHA room or light entity",
    // Room page, sections & switches
    room_scenes: "Scenes",
    room_lights: "Lights",
    room_accessories: "Accessories",
    room_automations: "Automations",
    room_manage: "Manage room",
    room_manage_done: "Done managing room",
    room_drag_to_reorder: "Drag to reorder",
    room_scene_gallery: "Scene gallery",
    room_create_or_add_scene: "Create or add scene",
    room_switch_buttons: "Buttons",
    room_switch_toggles: "Toggles",
    room_switch_steps_through: "Steps through",
    room_switch_last_state: "Last state",
    room_switch_empty: "Empty",
    room_switch_off_target: "{name} · Off {off}",
    room_switch_state_sync: "State sync",
    room_switch_immediately: "Immediately",
    room_switch_seconds: "{n} s",
    room_switch_polls_after: "Polls after {delay}",
    room_switch_polls_immediately: "Polls immediately",
    room_switch_bound_lights: "Bound lights",
    room_switch_edit_sync: "Edit state sync in Home Assistant",
    // Scene tile & strip
    scene_play: "Play",
    scene_pause: "Pause",
    scene_title_unavailable: "{name} (unavailable)",
    scene_title_current: "{name} (current)",
    scene_change_name: "Change {name}",
    scene_delete_name: "Delete {name}",
    scene_remove_name: "Remove {name}",
    scene_delete_confirm: "Delete {name}?",
    scene_remove_from_room_confirm: "Remove {name} from {room}?",
    // Light picker
    picker_tab_color: "Colour",
    picker_tab_temp: "Temp",
    picker_tab_effects: "Effects",
    picker_tab_scenes: "Scenes",
    picker_colour_wheel: "Colour wheel",
    picker_colour_temp: "Colour temperature",
    picker_hue_sat_valuetext: "Hue {hue}°, saturation {sat}%",
    picker_speed: "Speed",
    picker_effect_speed: "Effect speed",
    picker_stop_effect: "Stop effect",
    picker_own_scenes: "Own Scenes",
    picker_entity_settings: "Entity settings",
    picker_not_responding_msg: "Light isn't responding to commands",
    picker_offline_msg: "Light is offline or unavailable",
    picker_still_not_responding: "{name} is still not responding",
    picker_checking: "Checking…",
    picker_retry: "Retry",
    // Effect names
    effect_candle: "Candle",
    effect_fire: "Fireplace",
    effect_glisten: "Glisten",
    effect_sparkle: "Sparkle",
    effect_underwater: "Underwater",
    effect_cosmos: "Cosmos",
    effect_sunbeam: "Sunbeam",
    effect_enchant: "Enchant",
    effect_prism: "Prism",
    effect_opal: "Opal",
    // Kelvin quick presets
    kelvin_1000: "Ember",
    kelvin_1500: "Candle",
    kelvin_2000: "Warm",
    kelvin_2700: "Soft",
    kelvin_3500: "Neutral",
    kelvin_4500: "Bright",
    kelvin_6500: "Daylight",
    kelvin_12000: "Sky",
    kelvin_20000: "Ice",
    // Colour quick swatches
    swatch_red: "Red",
    swatch_coral: "Coral",
    swatch_amber: "Amber",
    swatch_mint: "Mint",
    swatch_cyan: "Cyan",
    swatch_azure: "Azure",
    swatch_violet: "Violet",
    swatch_magenta: "Magenta",
    // Add scene flow & gallery sections
    add_scene_title: "Add a scene",
    add_scene_subtitle: "Pick or create a scene for {room}.",
    add_scene_gallery: "Scene gallery",
    add_scene_effects: "Effects",
    add_scene_effects_sub: "Animations built into Hue bulbs.",
    add_scene_search_placeholder: "Search scenes, categories…",
    add_scene_chip_all: "All",
    add_scene_chip_24hr: "24hr",
    add_scene_chip_static: "Static",
    add_scene_chip_dynamic: "Dynamic",
    add_scene_badge_24h: "24H",
    add_scene_new_dynamic: "New dynamic",
    add_scene_new_static: "New static",
    add_scene_new_effect: "New effect",
    add_scene_new_24hr: "New 24hr",
    add_scene_save_current: "Save current lights",
    add_scene_no_matching_scenes: "No matching scenes",
    add_scene_no_matching_effects: "No matching effects",
    add_scene_all_effects_in_room: "All available effects are already in this room",
    lib_all_day_scenes: "All-Day Scenes",
    lib_custom_24hr: "Custom 24hr",
    lib_defaults: "Defaults",
    lib_custom_static: "Custom static",
    // Scene editor
    editor_new_dynamic: "New dynamic",
    editor_new_static: "New static",
    editor_new_smart: "New 24hr",
    editor_new_effect: "New effect",
    editor_new_saved: "Save current lights",
    editor_add_name: "Add {name}",
    editor_change_name: "Change {name}",
    editor_applies_to: "Applies to",
    editor_this_room: "This room",
    editor_all_rooms: "All rooms",
    editor_reset_to_builtin: "Reset to built-in",
    editor_name: "Name",
    editor_builtin_name_hint: "Built-in scenes keep their standard name across all rooms",
    editor_lights: "Lights",
    editor_white: "White",
    editor_white_temp: "White temperature",
    editor_brightness: "Brightness",
    editor_brightness_of_colour: "Brightness of colour {n}",
    editor_colour: "Colour",
    editor_colours: "Colours",
    editor_colour_n: "Colour {n}",
    editor_remove_selected_stop: "Remove selected stop",
    editor_remove_selected_colour_stop: "Remove selected colour stop",
    editor_add_colour_stop: "Add colour stop",
    editor_speed: "Speed",
    editor_effect: "Effect",
    editor_presets: "Presets",
    editor_transition: "Transition",
    editor_transition_duration: "Transition duration",
    editor_instant: "Instant",
    editor_sec: "{n} s",
    editor_min: "{n} min",
    editor_min_unit: "min",
    editor_times: "Times",
    editor_clock: "Clock",
    editor_sunrise: "Sunrise",
    editor_sunset: "Sunset",
    editor_time: "Time",
    editor_offset_minutes: "Offset in minutes",
    editor_remove_time: "Remove time",
    editor_add_time: "Add time",
    editor_update_current_lights: "Update to current lights",
    editor_discard_confirm: "Discard unsaved changes?",
    editor_delete_confirm: "Delete {name}?",
    editor_delete_all_rooms_confirm: "Delete {name} from all rooms?",
    editor_reset_all_rooms_confirm: "Reset {name} to the built-in default for all rooms?",
    editor_reset_to_global_confirm: "Reset {name} in this room to the All rooms setting?",
    editor_reset_room_confirm: "Reset {name} in this room to the built-in default?",
    // Routines
    routine_never: "Never",
    routine_just_now: "Just now",
    routine_mins_ago: "{n}m ago",
    routine_last_ran: "Last ran",
    routine_missing: "Missing",
    routine_running: "Running",
    routine_running_summary: "Running · {summary}",
    routine_script: "Script",
    routine_sunrise: "Sunrise",
    routine_sunset: "Sunset",
    routine_dur_hm: "{h}h {m}m",
    routine_dur_h: "{h}h",
    routine_dur_m: "{m}m",
    routine_every_day: "Every day",
    routine_weekdays: "Weekdays",
    routine_weekends: "Weekends",
    routine_no_days: "No days",
    routine_workdays: "Workdays",
    routine_days_off: "Days off",
    routine_nightlight: "Nightlight",
    routine_turn_off_target: "Turn off {target}",
    routine_turn_off_lights: "Turn off lights",
    routine_after_sun: "After {sun}",
    routine_solar_every_day: "{solar} · Every day",
    routine_nightlight_mins: "{label} · {mins} min",
    routine_day_mon: "Mon",
    routine_day_tue: "Tue",
    routine_day_wed: "Wed",
    routine_day_thu: "Thu",
    routine_day_fri: "Fri",
    routine_day_sat: "Sat",
    routine_day_sun: "Sun",
    routine_month_jan: "Jan",
    routine_month_feb: "Feb",
    routine_month_mar: "Mar",
    routine_month_apr: "Apr",
    routine_month_may: "May",
    routine_month_jun: "Jun",
    routine_month_jul: "Jul",
    routine_month_aug: "Aug",
    routine_month_sep: "Sep",
    routine_month_oct: "Oct",
    routine_month_nov: "Nov",
    routine_month_dec: "Dec",
    routine_run_name: "Run {name}",
    routine_toggle_name: "Toggle {name}",
    routine_open_name: "Open {name}",
    routine_edit_ha: "Edit in Home Assistant",
    // UI helpers
    ui_scroll_left: "Scroll left",
    ui_scroll_right: "Scroll right",
    ui_scroll_label_left: "Scroll {label} left",
    ui_scroll_label_right: "Scroll {label} right",
    ui_hold_drag_move: "Hold and drag to move",
    // Store & WS errors
    err_could_not_save: "Couldn't save that: {error}",
    err_name_taken: "A scene with that name already exists",
    err_too_many: "Scene limit reached. Delete one first.",
    err_scene_in_use: "This scene is in use",
    err_unknown_scene: "One of those scenes is no longer available",
    err_unauthorized: "You can't edit these scenes",
    err_not_found: "Room or scene not found",
    err_not_loaded: "Scenic-ZHA isn't loaded right now"
  };
  var NL_STRINGS = {
    // Common actions & labels
    common_cancel: "Annuleren",
    common_save: "Opslaan",
    common_delete: "Verwijderen",
    common_remove: "Verwijderen",
    common_reset: "Herstellen",
    common_discard: "Verwerpen",
    common_close: "Sluiten",
    common_back: "Terug",
    common_search: "Zoeken",
    common_edit: "Bewerken",
    common_done: "Klaar",
    common_add: "Toevoegen",
    common_run: "Uitvoeren",
    common_default: "Standaard",
    common_custom: "Aangepast",
    common_all: "Alle",
    // Device / room / light states & ARIA
    state_off: "Uit",
    state_on: "Aan",
    state_unavailable: "Niet beschikbaar",
    state_not_responding: "Reageert niet",
    state_offline: "Offline",
    state_all_off: "Alles uit",
    state_all_lights_off: "Alle lampen uit",
    state_n_of_total_on: "{n} van {total} aan",
    state_n_offline: "{n} offline",
    state_light_offline: "{n} lamp offline",
    state_lights_offline: "{n} lampen offline",
    state_toggle_name: "{name} schakelen",
    state_open_name: "{name} openen",
    state_brightness_of_name: "Helderheid van {name}",
    // App & overview
    app_rooms: "Kamers",
    app_edit_order: "Volgorde bewerken",
    app_done_editing_order: "Klaar met volgorde bewerken",
    app_starting: "Scenic-ZHA wordt gestart…",
    app_not_set_up: "Scenic-ZHA is niet ingesteld.",
    app_open_integration: "Scenic-ZHA-integratie openen",
    app_no_rooms: "Nog geen kamers. Maak een ZHA-groep aan of configureer Scenic-ZHA om kamers toe te voegen.",
    app_configure_zha_groups: "ZHA-groepen configureren",
    app_room_not_found: "Scenic-ZHA-kamer niet gevonden.",
    app_card_editor_room: "Kamer",
    app_card_editor_light: "Lamp",
    app_card_choose_error: "Kies een Scenic-ZHA-kamer of -lampentiteit",
    // Room page, sections & switches
    room_scenes: "Scènes",
    room_lights: "Lampen",
    room_accessories: "Accessoires",
    room_automations: "Automatiseringen",
    room_manage: "Kamer beheren",
    room_manage_done: "Kamer beheren gereed",
    room_drag_to_reorder: "Slepen om te herschikken",
    room_scene_gallery: "Scènegalerij",
    room_create_or_add_scene: "Scène maken of toevoegen",
    room_switch_buttons: "Knoppen",
    room_switch_toggles: "Schakelaars",
    room_switch_steps_through: "Doorloopt",
    room_switch_last_state: "Laatste status",
    room_switch_empty: "Leeg",
    room_switch_off_target: "{name} · Uit {off}",
    room_switch_state_sync: "Statussynchronisatie",
    room_switch_immediately: "Direct",
    room_switch_seconds: "{n} s",
    room_switch_polls_after: "Pollt na {delay}",
    room_switch_polls_immediately: "Pollt direct",
    room_switch_bound_lights: "Gekoppelde lampen",
    room_switch_edit_sync: "Statussynchronisatie bewerken in Home Assistant",
    // Scene tile & strip
    scene_play: "Afspelen",
    scene_pause: "Pauzeren",
    scene_title_unavailable: "{name} (niet beschikbaar)",
    scene_title_current: "{name} (huidig)",
    scene_change_name: "{name} aanpassen",
    scene_delete_name: "{name} verwijderen",
    scene_remove_name: "{name} verwijderen",
    scene_delete_confirm: "{name} verwijderen?",
    scene_remove_from_room_confirm: "{name} verwijderen uit {room}?",
    // Light picker
    picker_tab_color: "Kleur",
    picker_tab_temp: "Temp",
    picker_tab_effects: "Effecten",
    picker_tab_scenes: "Scènes",
    picker_colour_wheel: "Kleurwiel",
    picker_colour_temp: "Kleurtemperatuur",
    picker_hue_sat_valuetext: "Tint {hue}°, verzadiging {sat}%",
    picker_speed: "Snelheid",
    picker_effect_speed: "Effectsnelheid",
    picker_stop_effect: "Stop effect",
    picker_own_scenes: "Eigen scènes",
    picker_entity_settings: "Entiteitsinstellingen",
    picker_not_responding_msg: "Lamp reageert niet op opdrachten",
    picker_offline_msg: "Lamp is offline of niet beschikbaar",
    picker_still_not_responding: "{name} reageert nog steeds niet",
    picker_checking: "Controleren…",
    picker_retry: "Opnieuw proberen",
    // Effect names
    effect_candle: "Kaars",
    effect_fire: "Haardvuur",
    effect_glisten: "Glinstering",
    effect_sparkle: "Sprankeling",
    effect_underwater: "Onderwater",
    effect_cosmos: "Kosmos",
    effect_sunbeam: "Zonnestraal",
    effect_enchant: "Betovering",
    effect_prism: "Prisma",
    effect_opal: "Opaal",
    // Kelvin quick presets
    kelvin_1000: "Gloed",
    kelvin_1500: "Kaars",
    kelvin_2000: "Warm",
    kelvin_2700: "Zacht",
    kelvin_3500: "Neutraal",
    kelvin_4500: "Helder",
    kelvin_6500: "Daglicht",
    kelvin_12000: "Hemel",
    kelvin_20000: "IJs",
    // Colour quick swatches
    swatch_red: "Rood",
    swatch_coral: "Koraal",
    swatch_amber: "Amber",
    swatch_mint: "Mint",
    swatch_cyan: "Cyaan",
    swatch_azure: "Azuur",
    swatch_violet: "Violet",
    swatch_magenta: "Magenta",
    // Add scene flow & gallery sections
    add_scene_title: "Scène toevoegen",
    add_scene_subtitle: "Kies of maak een scène voor {room}.",
    add_scene_gallery: "Scènegalerij",
    add_scene_effects: "Effecten",
    add_scene_effects_sub: "Animaties ingebouwd in Hue-lampen.",
    add_scene_search_placeholder: "Zoek scènes, categorieën…",
    add_scene_chip_all: "Alle",
    add_scene_chip_24hr: "24-uurs",
    add_scene_chip_static: "Statisch",
    add_scene_chip_dynamic: "Dynamisch",
    add_scene_badge_24h: "24U",
    add_scene_new_dynamic: "Nieuwe dynamische",
    add_scene_new_static: "Nieuwe statische",
    add_scene_new_effect: "Nieuw effect",
    add_scene_new_24hr: "Nieuwe 24-uurs",
    add_scene_save_current: "Huidige lampen opslaan",
    add_scene_no_matching_scenes: "Geen overeenkomende scènes",
    add_scene_no_matching_effects: "Geen overeenkomende effecten",
    add_scene_all_effects_in_room: "Alle beschikbare effecten staan al in deze kamer",
    lib_all_day_scenes: "Hele-dag-scènes",
    lib_custom_24hr: "Aangepaste 24-uurs",
    lib_defaults: "Standaard",
    lib_custom_static: "Aangepaste statische",
    // Scene editor
    editor_new_dynamic: "Nieuwe dynamische",
    editor_new_static: "Nieuwe statische",
    editor_new_smart: "Nieuwe 24-uurs",
    editor_new_effect: "Nieuw effect",
    editor_new_saved: "Huidige lampen opslaan",
    editor_add_name: "{name} toevoegen",
    editor_change_name: "{name} aanpassen",
    editor_applies_to: "Geldt voor",
    editor_this_room: "Deze kamer",
    editor_all_rooms: "Alle kamers",
    editor_reset_to_builtin: "Herstellen naar standaard",
    editor_name: "Naam",
    editor_builtin_name_hint: "Ingebouwde scènes behouden hun standaardnaam in alle kamers",
    editor_lights: "Lampen",
    editor_white: "Wit",
    editor_white_temp: "Wittemperatuur",
    editor_brightness: "Helderheid",
    editor_brightness_of_colour: "Helderheid van kleur {n}",
    editor_colour: "Kleur",
    editor_colours: "Kleuren",
    editor_colour_n: "Kleur {n}",
    editor_remove_selected_stop: "Geselecteerde kleur verwijderen",
    editor_remove_selected_colour_stop: "Geselecteerde kleurstop verwijderen",
    editor_add_colour_stop: "Kleurstop toevoegen",
    editor_speed: "Snelheid",
    editor_effect: "Effect",
    editor_presets: "Voorinstellingen",
    editor_transition: "Overgang",
    editor_transition_duration: "Overgangsduur",
    editor_instant: "Direct",
    editor_sec: "{n} s",
    editor_min: "{n} min",
    editor_min_unit: "min",
    editor_times: "Tijden",
    editor_clock: "Klok",
    editor_sunrise: "Zonsopgang",
    editor_sunset: "Zonsondergang",
    editor_time: "Tijd",
    editor_offset_minutes: "Afwijking in minuten",
    editor_remove_time: "Tijd verwijderen",
    editor_add_time: "Tijd toevoegen",
    editor_update_current_lights: "Bijwerken naar huidige lampen",
    editor_discard_confirm: "Niet-opgeslagen wijzigingen verwerpen?",
    editor_delete_confirm: "{name} verwijderen?",
    editor_delete_all_rooms_confirm: "{name} uit alle kamers verwijderen?",
    editor_reset_all_rooms_confirm: "{name} herstellen naar de standaardwaarde voor alle kamers?",
    editor_reset_to_global_confirm: "{name} in deze kamer herstellen naar de instelling voor alle kamers?",
    editor_reset_room_confirm: "{name} in deze kamer herstellen naar de standaardwaarde?",
    // Routines
    routine_never: "Nooit",
    routine_just_now: "Zojuist",
    routine_mins_ago: "{n}m geleden",
    routine_last_ran: "Laatst uitgevoerd",
    routine_missing: "Ontbreekt",
    routine_running: "Actief",
    routine_running_summary: "Actief · {summary}",
    routine_script: "Script",
    routine_sunrise: "Zonsopgang",
    routine_sunset: "Zonsondergang",
    routine_dur_hm: "{h}u {m}m",
    routine_dur_h: "{h}u",
    routine_dur_m: "{m}m",
    routine_every_day: "Elke dag",
    routine_weekdays: "Werkdagen",
    routine_weekends: "Weekenden",
    routine_no_days: "Geen dagen",
    routine_workdays: "Werkdagen",
    routine_days_off: "Vrije dagen",
    routine_nightlight: "Nachtlamp",
    routine_turn_off_target: "{target} uitschakelen",
    routine_turn_off_lights: "Lampen uitschakelen",
    routine_after_sun: "Na {sun}",
    routine_solar_every_day: "{solar} · Elke dag",
    routine_nightlight_mins: "{label} · {mins} min",
    routine_day_mon: "Ma",
    routine_day_tue: "Di",
    routine_day_wed: "Wo",
    routine_day_thu: "Do",
    routine_day_fri: "Vr",
    routine_day_sat: "Za",
    routine_day_sun: "Zo",
    routine_month_jan: "jan",
    routine_month_feb: "feb",
    routine_month_mar: "mrt",
    routine_month_apr: "apr",
    routine_month_may: "mei",
    routine_month_jun: "jun",
    routine_month_jul: "jul",
    routine_month_aug: "aug",
    routine_month_sep: "sep",
    routine_month_oct: "okt",
    routine_month_nov: "nov",
    routine_month_dec: "dec",
    routine_run_name: "{name} uitvoeren",
    routine_toggle_name: "{name} schakelen",
    routine_open_name: "{name} openen",
    routine_edit_ha: "Bewerken in Home Assistant",
    // UI helpers
    ui_scroll_left: "Naar links scrollen",
    ui_scroll_right: "Naar rechts scrollen",
    ui_scroll_label_left: "{label} naar links scrollen",
    ui_scroll_label_right: "{label} naar rechts scrollen",
    ui_hold_drag_move: "Vasthouden en slepen om te verplaatsen",
    // Store & WS errors
    err_could_not_save: "Kon dat niet opslaan: {error}",
    err_name_taken: "Er bestaat al een scène met die naam",
    err_too_many: "Scènelimiet bereikt. Verwijder er eerst een.",
    err_scene_in_use: "Deze scène is in gebruik",
    err_unknown_scene: "Een van die scènes is niet meer beschikbaar",
    err_unauthorized: "Je kunt deze scènes niet bewerken",
    err_not_found: "Kamer of scène niet gevonden",
    err_not_loaded: "Scenic-ZHA is momenteel niet geladen"
  };
  var STRINGS = {
    en: EN_STRINGS,
    nl: NL_STRINGS
  };
  function t3(key, source, params) {
    const lang = resolveLanguage(source);
    const template = STRINGS[lang][key] ?? STRINGS.en[key];
    if (!params) return template;
    return template.replace(
      /\{(\w+)\}/g,
      (match, token) => Object.prototype.hasOwnProperty.call(params, token) ? String(params[token]) : match
    );
  }

  // frontend/src/images.ts
  function sceneImageUrl(scene) {
    const s4 = scene?.image;
    return typeof s4 === "string" && s4.startsWith("/") && !/^\/[\/\\]/.test(s4) && !/[\x00-\x1f\x7f\\]/.test(s4) ? s4 : null;
  }
  var SCENE_IMAGE_CACHE_MAX = 200;
  var sceneImageCache = /* @__PURE__ */ new Map();
  var decodedSceneImages = /* @__PURE__ */ new Set();
  function preloadSceneImages(scenesIterable) {
    if (typeof Image !== "function" || !scenesIterable) return;
    for (const s4 of scenesIterable) {
      const url = sceneImageUrl(s4);
      if (!url || sceneImageCache.has(url)) continue;
      if (sceneImageCache.size >= SCENE_IMAGE_CACHE_MAX) {
        const oldest = sceneImageCache.keys().next().value;
        if (oldest !== void 0) {
          sceneImageCache.delete(oldest);
          decodedSceneImages.delete(oldest);
        }
      }
      const img = new Image();
      img.decoding = "async";
      sceneImageCache.set(url, img);
      const markDecoded = () => {
        if (sceneImageCache.get(url) === img) decodedSceneImages.add(url);
      };
      img.addEventListener?.("load", markDecoded, { once: true });
      img.addEventListener?.(
        "error",
        () => {
          if (sceneImageCache.get(url) === img) sceneImageCache.delete(url);
        },
        { once: true }
      );
      img.src = url;
      if (img.complete && img.naturalWidth > 0) decodedSceneImages.add(url);
      img.decode?.()?.then(markDecoded, () => {
      });
    }
  }

  // frontend/src/state.ts
  var lightBars = /* @__PURE__ */ new Set();
  var sceneTiles = /* @__PURE__ */ new Set();
  var localUnresponsive = /* @__PURE__ */ new Map();
  var pickedTiles = /* @__PURE__ */ new Map();
  var shared = {
    data: null,
    cards: /* @__PURE__ */ new Set(),
    listeners: /* @__PURE__ */ new Set(),
    connection: null,
    onReady: null,
    unsub: null,
    generation: 0,
    retry: null,
    onWake: null
  };
  var openRoutineSheets = /* @__PURE__ */ new Set();
  var openSheets = /* @__PURE__ */ new Set();
  var openPickers = /* @__PURE__ */ new Set();

  // frontend/src/offline.ts
  var NON_DELIVERY_ERROR_CODES = /* @__PURE__ */ new Set([
    "unauthorized",
    "invalid",
    "invalid_format",
    "not_found",
    "not_loaded",
    "scene_in_use",
    "unknown_scene",
    "name_taken",
    "too_many",
    "service_validation_error"
  ]);
  function isStateUnavailable(state) {
    return !state || state.state === "unavailable" || state.state === "unknown";
  }
  function isLampUnresponsive(entityId, state) {
    if (!entityId) return false;
    if (isStateUnavailable(state)) {
      if (localUnresponsive.has(entityId) && localUnresponsive.get(entityId) !== state) {
        localUnresponsive.delete(entityId);
      }
      return false;
    }
    if (localUnresponsive.has(entityId)) {
      if (localUnresponsive.get(entityId) === state) return true;
      localUnresponsive.delete(entityId);
    }
    const list = shared.data?.unresponsive_lamps;
    return Array.isArray(list) && list.includes(entityId);
  }
  function isLightOffline(entityId, state) {
    return isStateUnavailable(state) || isLampUnresponsive(entityId, state);
  }
  var DELIVERY_ERROR_RE = /failed to (?:deliver|send|issue cluster command)|device did not respond|no[_\s-]?ack|no[_\s-]?route|delivery[_\s-]?fail|request failed after|not responding|unreachable|timed?\s*out|could not (?:start the scene|set light\.|send)|kon niet worden gestart|device has left/i;
  function isDeliveryError(err) {
    if (!err) return false;
    if (typeof err === "string") return Boolean(err && DELIVERY_ERROR_RE.test(err));
    const e5 = err;
    const code = typeof e5.code === "string" ? e5.code : "";
    if (code && NON_DELIVERY_ERROR_CODES.has(code)) return false;
    if (e5.translation_key === "send_failed" || code === "timeout") return true;
    const msg = typeof e5.message === "string" ? e5.message : "";
    return Boolean(msg && DELIVERY_ERROR_RE.test(msg));
  }
  function reconcileUnresponsive(prevData, nextData) {
    if (!localUnresponsive.size) return;
    const prevSet = new Set(Array.isArray(prevData?.unresponsive_lamps) ? prevData.unresponsive_lamps : []);
    const nextSet = new Set(Array.isArray(nextData?.unresponsive_lamps) ? nextData.unresponsive_lamps : []);
    for (const id of [...localUnresponsive.keys()]) {
      if (nextSet.has(id) || prevSet.has(id) && !nextSet.has(id)) {
        localUnresponsive.delete(id);
      }
    }
  }
  function refreshOfflineViews() {
    for (const bar of lightBars) bar.refreshShared();
    for (const tile of sceneTiles) tile.refreshShared();
    for (const picker of openPickers) picker._sync();
  }
  function markLightUnresponsive(hass, entityId, { report = true } = {}) {
    if (!entityId) return;
    const st = hass?.states?.[entityId];
    if (isStateUnavailable(st) || !st) return;
    const backendList = shared.data?.unresponsive_lamps;
    if (!(Array.isArray(backendList) && backendList.includes(entityId))) {
      localUnresponsive.set(entityId, st);
    }
    refreshOfflineViews();
    if (report && entityId.startsWith("light.") && typeof hass?.callWS === "function") {
      Promise.resolve(
        hass.callWS({ type: `${DOMAIN}/report_lamp_unresponsive`, entity_id: entityId })
      ).catch(() => {
      });
    }
  }
  function clearLocalUnresponsive(entityId) {
    if (!entityId) return;
    if (localUnresponsive.delete(entityId)) refreshOfflineViews();
  }

  // frontend/src/store.ts
  var setupAsked = null;
  var lastSetup = null;
  var setupSeq = 0;
  var setupPreloaded = false;
  var preloadWanted = false;
  function loadSetup(hass, force = false, { preload = true } = {}) {
    if (hass) roomsHass = hass;
    if (preload) preloadWanted = true;
    if (force || !setupAsked) {
      const seq = ++setupSeq;
      setupPreloaded = false;
      const revBefore = shared.data?.config_revision ?? null;
      const req = hass.callWS({ type: `${DOMAIN}/config` }).then((setup) => {
        if (seq !== setupSeq) return lastSetup || setup;
        const fresh = Boolean(lastSetup);
        lastSetup = setup;
        if (preloadWanted) {
          setupPreloaded = true;
          preloadSceneImages((setup?.zones || []).flatMap((z2) => z2.scenes || []));
        }
        roomNames = setupNames(hass, setup);
        if (revBefore != null && lastConfigRevision == null) lastConfigRevision = revBefore;
        if (fresh) notifySharedCards();
        return setup;
      }).catch((err) => {
        if (setupAsked === req) setupAsked = null;
        throw err;
      });
      setupAsked = req;
    } else if (preloadWanted && lastSetup && !setupPreloaded) {
      setupPreloaded = true;
      preloadSceneImages((lastSetup?.zones || []).flatMap((z2) => z2.scenes || []));
    }
    return setupAsked;
  }
  var roomNames = null;
  var roomIdsTried = null;
  var roomsHass = null;
  var lastConfigRevision = null;
  var setupNames = (hass, setup) => JSON.stringify((setup?.zones ?? []).map((z2) => [
    hass?.states?.[z2.light_entity_id]?.attributes?.friendly_name ?? null,
    (z2.area_id ? hass?.areas?.[z2.area_id]?.name : null) ?? null,
    ...(z2.lamps ?? []).map((l4) => hass?.states?.[l4.entity_id]?.attributes?.friendly_name ?? null),
    ...(z2.plugs ?? []).map((p4) => hass?.states?.[p4.entity_id]?.attributes?.friendly_name ?? null)
  ]));
  function checkRooms(hass = roomsHass) {
    roomsHass = hass;
    const setup = lastSetup;
    if (!hass || !setup) return;
    const ids = shared.data && Object.keys(shared.data.zone_scenes || {}).sort().join();
    const newIds = Boolean(
      ids && ids !== setup.zones.map((z2) => String(z2.zone_id)).sort().join() && ids !== roomIdsTried
    );
    const rev = shared.data?.config_revision ?? null;
    if (rev != null && lastConfigRevision == null) lastConfigRevision = rev;
    const revChanged = rev != null && lastConfigRevision != null && rev !== lastConfigRevision;
    const names = setupNames(hass, setup);
    if (!newIds && !revChanged && names === roomNames) return;
    const prevIds = roomIdsTried;
    const prevRev = lastConfigRevision;
    const prevNames = roomNames;
    if (newIds && ids) roomIdsTried = ids;
    if (revChanged) lastConfigRevision = rev;
    roomNames = names;
    loadSetup(hass, true).catch(() => {
      if (newIds && roomIdsTried === ids) roomIdsTried = prevIds;
      if (revChanged && lastConfigRevision === rev) lastConfigRevision = prevRev;
      if (roomNames === names) roomNames = prevNames;
    });
  }
  function areaCounts(zones) {
    const counts = /* @__PURE__ */ new Map();
    for (const z2 of zones || []) {
      if (!z2.umbrella && z2.area_id) {
        counts.set(z2.area_id, (counts.get(z2.area_id) || 0) + 1);
      }
    }
    return counts;
  }
  function zoneDisplay(zone, counts) {
    if (!zone.umbrella && zone.area_id && counts.get(zone.area_id) === 1 && zone.area_name) {
      return {
        name: zone.area_name,
        icon: zone.area_icon || zone.icon || "mdi:lightbulb-group"
      };
    }
    return {
      name: zone.name,
      icon: zone.icon || (zone.umbrella ? "mdi:home" : "mdi:lightbulb-group")
    };
  }
  function mergeZonePlugs(zonePlugs, labelledPlugs) {
    const seen = /* @__PURE__ */ new Set();
    const out = [];
    for (const plug of [...zonePlugs ?? [], ...labelledPlugs ?? []]) {
      if (!plug?.entity_id || seen.has(plug.entity_id)) continue;
      seen.add(plug.entity_id);
      out.push(plug);
    }
    return out;
  }
  function zoneHead(zone, display, allZones = lastSetup?.zones) {
    const lamps = Array.isArray(zone.lamps) ? zone.lamps : [];
    const lampIds = lamps.map((l4) => l4.entity_id).filter(Boolean);
    const hasMembers = lampIds.length > 1 || zone.is_group && lampIds.length === 1 && lampIds[0] !== zone.light_entity_id;
    let plugEntities = [];
    if (!zone.is_group) {
      plugEntities = [...new Set((zone.plugs || []).map((p4) => p4.entity_id).filter(Boolean))];
    } else if (zone.umbrella && allZones?.length) {
      const zoneLampIds = new Set(lampIds);
      const seen = /* @__PURE__ */ new Set();
      for (const z2 of allZones) {
        if (z2.is_group || !z2.plugs?.length) continue;
        const innerMatch = z2.light_entity_id && zoneLampIds.has(z2.light_entity_id) || Array.isArray(z2.lamps) && z2.lamps.some((l4) => l4.entity_id && zoneLampIds.has(l4.entity_id));
        if (!innerMatch) continue;
        for (const p4 of z2.plugs) {
          if (p4?.entity_id && !seen.has(p4.entity_id)) {
            seen.add(p4.entity_id);
            plugEntities.push(p4.entity_id);
          }
        }
      }
    }
    return {
      type: "custom:scenic-zha-light-bar",
      entity: zone.light_entity_id,
      ...hasMembers ? {
        member_entities: lampIds,
        member_meta: Object.fromEntries(
          lamps.filter((l4) => l4.entity_id).map((l4) => [l4.entity_id, { signify: Boolean(l4.signify), dimmable: l4.kind !== "on_off" }])
        )
      } : {},
      ...plugEntities.length ? { plug_entities: plugEntities } : {},
      name: display.name,
      icon: display.icon,
      zone_id: String(zone.zone_id),
      select_entity_id: zone.select_entity_id || null,
      scenes: zone.scenes || [],
      has_signify: Boolean(zone.has_signify),
      umbrella: Boolean(zone.umbrella)
    };
  }
  function findZone(setup, config) {
    const zones = setup?.zones || [];
    if (config.zone_id != null && config.zone_id !== "") {
      const want = String(config.zone_id);
      return zones.find((z2) => String(z2.zone_id) === want) || null;
    }
    if (config.entity) {
      return zones.find((z2) => z2.light_entity_id === config.entity) || null;
    }
    return null;
  }
  function defaultRoomOrder(zones) {
    const counts = areaCounts(zones);
    return (zones || []).filter((z2) => !z2.umbrella).sort((a3, b3) => {
      const fa = a3.floor_level ?? Infinity;
      const fb = b3.floor_level ?? Infinity;
      if (fa !== fb) return fa - fb;
      return zoneDisplay(a3, counts).name.localeCompare(zoneDisplay(b3, counts).name);
    });
  }
  var ScenicZhaStrategy = class extends HTMLElement {
    // generate() always returns the same static panel view and scenic-zha-app
    // handles live updates itself, so registry/entity changes must not reset it.
    static registryDependencies = [];
    static async generate() {
      return {
        views: [{
          title: "Lights",
          path: "lights",
          icon: "mdi:lamps",
          panel: true,
          cards: [{ type: "custom:scenic-zha-app" }]
        }]
      };
    }
  };
  async function retryLoad(el, onReady, onMiss) {
    if (!el._hass || !el._config) return;
    const token = el._token = {};
    const setup = await loadSetup(el._hass, el._tries > 0).catch(() => null);
    if (token !== el._token) return;
    if (onReady(setup)) return;
    onMiss(setup);
    if (++el._tries < CARD_TRIES) {
      el._retryTimer = setTimeout(() => {
        if (token !== el._token) return;
        el._token = null;
        void retryLoad(el, onReady, onMiss);
      }, CARD_RETRY_S * 1e3);
    }
  }
  function refreshBars(zoneId) {
    const want = zoneId != null ? String(zoneId) : "";
    for (const bar of lightBars) {
      if (!want || String(bar._config?.zone_id ?? "") === want || String(bar._config?.entity ?? "") === want) {
        bar.refreshShared();
      }
    }
  }
  function activeZoneScene(hass, zoneId, selectEntityId, fallbackScenes = null) {
    const zid = zoneId != null && zoneId !== "" ? String(zoneId) : "";
    const scenes = zid && shared.data?.zone_scenes?.[zid] || zid && findZone(lastSetup, { zone_id: zid })?.scenes || fallbackScenes || [];
    const pickedKey = String(zoneId ?? selectEntityId ?? "");
    const picked = pickedKey ? pickedTiles.get(pickedKey) : null;
    if (picked) return scenes.find((s4) => s4.key === picked.scene?.key) || picked.scene || null;
    if (!selectEntityId) return null;
    const selectEntity = hass?.states?.[selectEntityId] || null;
    if (isStateUnavailable(selectEntity) || !selectEntity) return null;
    return scenes.find((s4) => s4.name === selectEntity.state || s4.key === selectEntity.state) || null;
  }
  function lampScene(entityId) {
    const own = shared.data?.lamp_scenes?.[entityId];
    return own ? shared.data?.zone_scenes?.[own.zone_id]?.find((s4) => s4.key === own.key) || null : null;
  }
  function listenOnlineWake(onTrigger) {
    let stopped = false;
    const stop = () => {
      if (stopped) return;
      stopped = true;
      if (typeof window !== "undefined") window.removeEventListener?.("online", onWake);
      if (typeof document !== "undefined") document.removeEventListener?.("visibilitychange", onWake);
    };
    const onWake = (ev) => {
      if (ev?.type === "visibilitychange" && typeof document !== "undefined" && document.visibilityState !== "visible") return;
      stop();
      onTrigger();
    };
    if (typeof window !== "undefined") window.addEventListener?.("online", onWake);
    if (typeof document !== "undefined") document.addEventListener?.("visibilitychange", onWake);
    return stop;
  }
  function clearSharedWake() {
    shared.onWake?.();
    shared.onWake = null;
  }
  function notifySharedCards() {
    for (const c4 of [...shared.cards]) {
      c4._sharedChanged();
    }
  }
  function dropShared() {
    if (shared.retry != null) clearTimeout(shared.retry);
    clearSharedWake();
    shared.generation += 1;
    if (shared.onReady) shared.connection?.removeEventListener?.("ready", shared.onReady);
    if (shared.unsub) Promise.resolve().then(shared.unsub).catch(() => {
    });
    Object.assign(shared, { connection: null, onReady: null, unsub: null });
  }
  function ensureSharedConnection(hass) {
    const conn = hass?.connection;
    if (!conn || shared.connection === conn) return;
    dropShared();
    shared.connection = conn;
    shared.onReady = () => {
      shared.unsub = null;
      subscribeShared(conn);
    };
    subscribeShared(conn);
    conn.addEventListener?.("ready", shared.onReady);
  }
  function watchShared(hass, card) {
    shared.cards.add(card);
    if (shared.data) card._sharedChanged();
    ensureSharedConnection(hass);
  }
  function unwatchShared(card) {
    shared.cards.delete(card);
    Promise.resolve().then(() => {
      if (shared.cards.size || !shared.connection) return;
      dropShared();
      shared.data = null;
    });
  }
  function subscribeShared(connection, tries = 0) {
    if (shared.retry != null) clearTimeout(shared.retry);
    clearSharedWake();
    const generation = ++shared.generation;
    const current = () => generation === shared.generation;
    connection.subscribeMessage((data) => {
      if (!current()) return;
      const prev = shared.data;
      shared.data = data;
      reconcileUnresponsive(prev, data);
      preloadSceneImages(Object.values(data?.zone_scenes || {}).flat());
      notifySharedCards();
      checkRooms();
      for (const fn of [...shared.listeners]) fn(data);
    }, { type: `${DOMAIN}/subscribe` }, { resubscribe: false }).then(
      (unsubscribe) => {
        if (!current()) Promise.resolve().then(unsubscribe).catch(() => {
        });
        else shared.unsub = unsubscribe;
      },
      () => {
        if (!current()) return;
        if (tries < SHARED_TRIES) {
          shared.retry = setTimeout(() => subscribeShared(connection, tries + 1), SHARED_RETRY_S * 1e3);
          return;
        }
        shared.onWake = listenOnlineWake(() => {
          shared.onWake = null;
          if (current() && shared.cards.size && shared.connection === connection) {
            subscribeShared(connection, 0);
          }
        });
      }
    );
  }
  function changeShared(hass, { type, ...message }, apply) {
    const prev = shared.data;
    const next = prev && structuredClone(prev);
    if (next) {
      apply(next);
      shared.data = next;
      notifySharedCards();
    }
    hass.callWS({ type: `${DOMAIN}/${type}`, ...message }).catch((err) => {
      if (next && shared.data === next) {
        shared.data = prev;
        notifySharedCards();
      }
      toast(t3("err_could_not_save", hass, { error: errorText(err, hass) }));
    });
  }
  function waitForZoneScene(zoneId, sceneKey, timeoutMs = 1500) {
    const id = String(zoneId);
    const findMatch = (data) => {
      const list = data?.zone_scenes?.[id];
      return Array.isArray(list) ? list.find((s4) => s4.key === sceneKey && s4.scene_entity_id) || null : null;
    };
    const existing = findMatch(shared.data);
    if (existing) return Promise.resolve(existing);
    if (!shared.connection) return Promise.resolve(null);
    return new Promise((resolve) => {
      let done = false;
      let timer = null;
      const onUpdate = (data) => {
        const match = findMatch(data);
        if (match) finish(match);
      };
      const finish = (value) => {
        if (done) return;
        done = true;
        if (timer != null) clearTimeout(timer);
        shared.listeners.delete(onUpdate);
        resolve(value);
      };
      shared.listeners.add(onUpdate);
      timer = setTimeout(() => finish(null), timeoutMs);
    });
  }
  var ERROR_KEYS = {
    name_taken: "err_name_taken",
    too_many: "err_too_many",
    scene_in_use: "err_scene_in_use",
    unknown_scene: "err_unknown_scene",
    unauthorized: "err_unauthorized",
    not_found: "err_not_found",
    not_loaded: "err_not_loaded"
  };
  var errorText = (err, lang = "en") => {
    const e5 = err;
    const key = e5?.code && Object.prototype.hasOwnProperty.call(ERROR_KEYS, e5.code) ? ERROR_KEYS[e5.code] : void 0;
    return e5?.message || (key ? t3(key, lang) : void 0) || e5?.code || String(err);
  };
  function toast(message) {
    document.querySelector("home-assistant")?.dispatchEvent(
      new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true })
    );
  }
  function catchToast(promise, onErr) {
    return Promise.resolve(promise).catch((err) => {
      onErr?.(err);
      toast(errorText(err));
    });
  }
  function setScenes(hass, zoneId, scenes) {
    changeShared(hass, { type: "set_scenes", zone_id: zoneId, scenes }, (data) => {
      data.layouts = data.layouts || {};
      data.layouts[zoneId] = scenes;
    });
  }
  var roomSceneKeys = (zoneId) => (shared.data?.zone_scenes?.[zoneId] ?? []).filter((s4) => s4.kind !== "saved").map((s4) => s4.key);
  function setRoomsHass(hass) {
    roomsHass = hass;
  }

  // frontend/src/ui.ts
  function freeScroll(el, { skip } = {}) {
    let drag = null;
    const unbind = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
    };
    const cleanup = () => {
      drag = null;
      if (el._glide != null) cancelAnimationFrame(el._glide);
      unbind();
    };
    el.addEventListener("pointerdown", (ev) => {
      if (el._glide != null) cancelAnimationFrame(el._glide);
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
      const { moved, v: v2, lt } = drag;
      drag = null;
      unbind();
      if (!moved || el.isConnected === false) return;
      const stop = (e5) => e5.stopPropagation();
      el.addEventListener("click", stop, { capture: true, once: true });
      setTimeout(() => el.removeEventListener("click", stop, true), 0);
      if (ev.type === "pointerup" && ev.timeStamp - lt < 80) {
        let last = performance.now();
        let speed = v2;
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
  function makeHaSwitch(className = "ha-sw") {
    return customElements.get("ha-switch") ? mk("ha-switch", { className }) : mk("input", { type: "checkbox", className });
  }
  function syncEditPenButton(btn, editing, { editLabel, doneLabel, lang = "en" } = {}) {
    const resolvedEdit = editLabel ?? t3("common_edit", lang);
    const resolvedDone = doneLabel ?? t3("common_done", lang);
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
  function makeEditPenButton(editing, opts) {
    return syncEditPenButton(mk("button", { type: "button", className: "pen" }), editing, opts);
  }
  function keepFocus(host, active, container, fn) {
    const el = active ? host?.shadowRoot?.activeElement : null;
    const inContainer = el && (typeof container === "string" ? el.closest?.(container) : container?.contains(el));
    const id = inContainer ? el.closest?.("[data-id]")?.dataset.id : null;
    const target = fn();
    if (id && target) {
      const match = [...target.children].find((node) => node.dataset?.id === id);
      match?.focus();
    }
  }
  function onActivate(el, fn) {
    el.addEventListener("click", (ev) => {
      ev.stopPropagation();
      fn();
    });
    el.addEventListener("keydown", (ev) => {
      if (ev.target === el && (ev.key === "Enter" || ev.key === " ")) {
        ev.preventDefault();
        ev.stopPropagation();
        fn();
      }
    });
  }
  function statesChanged(card, hass, ids) {
    const seen = card._seen;
    if (!seen || seen.length !== ids.length) {
      card._seen = ids.map((id) => hass.states[id]);
      return true;
    }
    let changed = false;
    for (let i7 = 0; i7 < ids.length; i7++) {
      const state = hass.states[ids[i7]];
      if (state !== seen[i7]) {
        seen[i7] = state;
        changed = true;
      }
    }
    return changed;
  }
  function shouldDismissSheetDrag(dy, vy, height) {
    if (!(dy > 0)) return false;
    const h3 = Number(height) > 0 ? Number(height) : 400;
    const threshold = Math.min(120, Math.max(48, Math.round(h3 * 0.28)));
    return dy >= threshold || dy >= 24 && vy > 0.5;
  }
  var under = (el, x2, y3) => {
    const r5 = el.getBoundingClientRect();
    return x2 >= r5.left && x2 < r5.right && y3 >= r5.top && y3 < r5.bottom;
  };
  function sortable(list, items, active, moved, { handle = null, autoScroll = false, onDrop = null } = {}) {
    let drag = null;
    const cancel = () => {
      if (!drag) return;
      const { el, timer, raf } = drag;
      drag = null;
      if (timer != null) clearTimeout(timer);
      if (raf != null) cancelAnimationFrame(raf);
      el.classList.remove("dragging");
      el.style.transform = "";
    };
    const follow = () => {
      if (!drag) return;
      const { el, grab, x: x2, y: y3 } = drag;
      el.style.transform = "";
      const at = el.getBoundingClientRect();
      el.style.transform = `translate(${x2 - grab.x - at.left}px, ${y3 - grab.y - at.top}px)`;
    };
    const hover = () => {
      if (!drag) return;
      const current = drag;
      const all = items();
      const over = all.find((item) => item !== current.el && under(item, current.x, current.y));
      if (over) over[all.indexOf(over) > all.indexOf(current.el) ? "after" : "before"](current.el);
      follow();
    };
    const edge = () => {
      if (!drag?.dragging || list.isConnected === false) {
        cancel();
        return;
      }
      const r5 = list.getBoundingClientRect();
      const d3 = drag.x > r5.right - 56 ? 1 : drag.x < r5.left + 56 ? -1 : 0;
      if (d3) {
        list.scrollLeft += d3 * 9;
        hover();
      }
      if (drag) drag.raf = requestAnimationFrame(edge);
    };
    const ids = () => items().map((el) => el.dataset.id ?? "");
    const pickUp = () => {
      if (!drag || list.isConnected === false) {
        cancel();
        return;
      }
      if (drag.timer != null) clearTimeout(drag.timer);
      drag.timer = null;
      drag.dragging = true;
      drag.el.classList.add("dragging");
      try {
        list.setPointerCapture(drag.pointer);
      } catch {
      }
      follow();
      if (autoScroll) drag.raf = requestAnimationFrame(edge);
    };
    const drop = (ev) => {
      if (!drag || ev.pointerId !== drag.pointer) return;
      const { el, timer, dragging, raf, startIds } = drag;
      drag = null;
      if (timer != null) clearTimeout(timer);
      if (raf != null) cancelAnimationFrame(raf);
      el.classList.remove("dragging");
      el.style.transform = "";
      const after = ids();
      if (dragging && after.some((id, i7) => id !== startIds[i7])) moved(after);
      if (dragging) onDrop?.();
    };
    list.addEventListener("pointerdown", (ev) => {
      if (drag) return;
      const target = ev.target;
      const el = active() && ev.button === 0 && target ? items().find((item) => item.contains(target)) : void 0;
      const button = target?.closest("button") ?? null;
      const held = handle && target ? target.closest(handle) : null;
      if (!el || button && button !== el && !held) return;
      const touch = ev.pointerType === "touch";
      if (handle && touch && !held) return;
      const at = el.getBoundingClientRect();
      drag = {
        el,
        pointer: ev.pointerId,
        x: ev.clientX,
        y: ev.clientY,
        from: [ev.clientX, ev.clientY],
        grab: { x: ev.clientX - at.left, y: ev.clientY - at.top },
        dragging: false,
        startIds: ids(),
        timer: touch && !handle ? setTimeout(pickUp, PICK_UP_MS) : null,
        raf: null
      };
    });
    list.addEventListener("pointermove", (ev) => {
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
    list.addEventListener("contextmenu", (ev) => {
      if (active()) ev.preventDefault();
    });
    list.addEventListener("keydown", (ev) => {
      const stepMap = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 };
      const step = stepMap[ev.key];
      const all = items();
      const target = ev.target;
      const from = target ? all.indexOf(target) : -1;
      if (!active() || !step || from < 0 || !target) return;
      ev.preventDefault();
      const to = all[from + step];
      if (!to) return;
      to[step > 0 ? "after" : "before"](target);
      moved(ids());
      target.focus();
    });
    const hold = (ev) => {
      if (drag?.dragging) ev.preventDefault();
    };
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
      }
    };
  }
  function attachScrollButtons(el, slot, label, lang = "en") {
    const nav = mk("div", { className: "snav", hidden: true });
    const makeBtn = (icon, dir, titleKey, labelKey) => {
      const btn = mk("button", { type: "button", className: "sbtn", title: t3(titleKey, lang) }, haIcon(`mdi:${icon}`));
      btn.setAttribute("aria-label", t3(labelKey, lang, { label }));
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
  function applyEntityOrder(items, order, getId = (item) => item.entity_id) {
    if (!Array.isArray(items) || !Array.isArray(order) || !order.length) return items ? [...items] : [];
    const at = new Map(order.map((id, i7) => [String(id), i7]));
    return [...items].sort((a3, b3) => (at.get(String(getId(a3))) ?? order.length) - (at.get(String(getId(b3))) ?? order.length));
  }
  function makeGripHandle(title, lang = "en") {
    const handle = mk("span", { className: "handle", title: title ?? t3("ui_hold_drag_move", lang) });
    handle.setAttribute("aria-hidden", "true");
    handle.innerHTML = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="9" cy="6" r="1.7"/><circle cx="15" cy="6" r="1.7"/><circle cx="9" cy="12" r="1.7"/><circle cx="15" cy="12" r="1.7"/><circle cx="9" cy="18" r="1.7"/><circle cx="15" cy="18" r="1.7"/></svg>`;
    return handle;
  }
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
      const root = node.getRootNode?.();
      node = node.parentElement || (root instanceof ShadowRoot ? root.host : null);
    }
    return document.scrollingElement || document.documentElement || null;
  }
  function navigateHa(path) {
    history.pushState(null, "", path);
    window.dispatchEvent(new CustomEvent("location-changed"));
  }
  function makeRangeSlider({
    min,
    max,
    step = 1,
    value,
    ariaLabel = "",
    disabled = false,
    ticks = 0,
    onInput,
    onChange
  }) {
    const fill = mk("span", { className: "rng-fill" });
    const tickEls = [];
    const trackKids = [fill];
    if (ticks >= 2) {
      const ticksWrap = mk("span", { className: "rng-ticks" });
      for (let i7 = 0; i7 < ticks; i7++) {
        const dot = mk("span", { className: "rng-tick" });
        if (dot.style) dot.style.left = `${i7 / (ticks - 1) * 100}%`;
        dot.setAttribute("data-step", String(i7 + 1));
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
        tickEls.forEach((dot, i7) => {
          dot.setAttribute("data-passed", String(i7 < activeIdx));
          dot.setAttribute("data-current", String(i7 === activeIdx));
        });
      }
    };
    const input = mk("input", {
      type: "range",
      min: String(min),
      max: String(max),
      step: String(step),
      value: String(value),
      ...ariaLabel ? { ariaLabel } : {},
      ...disabled ? { disabled: true } : {},
      oninput: (e5) => {
        const v2 = Number(e5.target.value);
        sync(v2);
        onInput?.(v2, e5);
      },
      ...onChange ? {
        onchange: (e5) => {
          const v2 = Number(e5.target.value);
          sync(v2);
          onChange(v2, e5);
        }
      } : {}
    });
    if (ariaLabel) input.setAttribute("aria-label", ariaLabel);
    wrap.append(input);
    sync(value, min, max, disabled);
    return { wrap, input, sync };
  }

  // frontend/src/sheet.ts
  function deepActiveElement(root = document) {
    let cur = root?.activeElement ?? null;
    while (cur && cur.shadowRoot?.activeElement) {
      cur = cur.shadowRoot.activeElement;
    }
    return cur ?? null;
  }
  function closeAllSheets() {
    for (const sheet of [...openSheets]) sheet.close();
  }
  var SHEET_DRAG_SKIP = 'input, textarea, select, [role="slider"], ha-slider, ha-switch, .lp-wheel, .lp-ct-disc, .handle';
  var ScenicZhaSheet = class extends i4 {
    static styles = i`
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
    _dialog;
    _grab;
    _title;
    _body;
    _foot;
    _opener;
    _beforeClose;
    _closingGuard;
    _dismissedByUser;
    _dragDismiss;
    _animating;
    _dragTimer;
    _onTransEnd;
    _cancelHandleDrag;
    _bodyDrag;
    _suppressBackdropClick;
    _suppressClickTimer;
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
    shouldUpdate() {
      return !this.hasUpdated;
    }
    render() {
      return b2`<dialog aria-modal="true" aria-labelledby="title" tabindex="-1"><div class="grab" aria-hidden="true"><span class="grab-pill"></span></div><h2 id="title"></h2><div class="body"></div><div class="foot"></div></dialog>`;
    }
    firstUpdated() {
      const root = this.renderRoot;
      this._dialog = root.querySelector("dialog");
      this._grab = root.querySelector(".grab");
      this._title = root.querySelector("h2");
      this._body = root.querySelector(".body");
      this._foot = root.querySelector(".foot");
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
      const onHandleDown = (ev) => {
        if (!this._isBottomSheetDragEnabled() || ev.isPrimary === false || ev.pointerType === "mouse" && ev.button !== 0 || this._cancelHandleDrag) {
          return;
        }
        const drag = {
          id: ev.pointerId,
          target: ev.currentTarget,
          y: ev.clientY,
          ly: ev.clientY,
          lt: ev.timeStamp,
          vy: 0,
          moved: false
        };
        const onMove = (me) => {
          if (me.pointerId !== drag.id) return;
          if (!drag.moved) {
            if (me.clientY - drag.y <= 4) return;
            drag.moved = true;
            drag.y = Math.min(me.clientY, drag.y + 4);
            try {
              drag.target?.setPointerCapture?.(me.pointerId);
            } catch {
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
            try {
              drag.target?.releasePointerCapture?.(drag.id);
            } catch {
            }
          }
        };
      };
      grab.addEventListener("pointerdown", onHandleDown);
      title.addEventListener("pointerdown", onHandleDown);
      body.addEventListener(
        "touchstart",
        (ev) => {
          this._bodyDrag = null;
          if (!this._isBottomSheetDragEnabled() || ev.touches.length !== 1 || body.scrollTop > 0) return;
          const path = ev.composedPath?.() ?? (ev.target ? [ev.target] : []);
          if (path.some(
            (n5) => Boolean(n5?.matches?.(SHEET_DRAG_SKIP))
          )) {
            return;
          }
          for (const n5 of path) {
            if (n5 === body) break;
            const scrollTop = n5?.scrollTop;
            if (typeof scrollTop === "number" && scrollTop > 0) return;
          }
          const t6 = ev.touches[0];
          this._bodyDrag = {
            id: t6.identifier,
            x: t6.clientX,
            y: t6.clientY,
            ly: t6.clientY,
            lt: ev.timeStamp,
            vy: 0,
            state: "pending"
          };
        },
        { passive: true }
      );
      body.addEventListener(
        "touchmove",
        (ev) => {
          const d3 = this._bodyDrag;
          if (!d3 || d3.state === "ignored") return;
          if (ev.touches.length !== 1) {
            if (d3.state === "dragging") {
              this._finishDrag(0, 0, true);
              this._bodyDrag = null;
            } else {
              d3.state = "ignored";
            }
            return;
          }
          const t6 = [...ev.touches].find((item) => item.identifier === d3.id) || ev.touches[0];
          const dx = t6.clientX - d3.x;
          const dy = t6.clientY - d3.y;
          if (d3.state === "pending") {
            if (body.scrollTop > 0) {
              d3.state = "ignored";
              return;
            }
            if (Math.hypot(dx, dy) < 8) return;
            if (dy > 0 && dy > Math.abs(dx) * 1.2) {
              d3.state = "dragging";
              d3.y = Math.min(t6.clientY, d3.y + 8);
            } else {
              d3.state = "ignored";
              return;
            }
          }
          ev.preventDefault();
          const dt = ev.timeStamp - d3.lt;
          if (dt > 0) {
            d3.vy = 0.7 * ((t6.clientY - d3.ly) / dt) + 0.3 * d3.vy;
            d3.ly = t6.clientY;
            d3.lt = ev.timeStamp;
          }
          this._applyDrag(Math.max(0, t6.clientY - d3.y));
        },
        { passive: false }
      );
      const onBodyTouchEnd = (ev) => {
        const d3 = this._bodyDrag;
        if (!d3) return;
        this._bodyDrag = null;
        if (d3.state !== "dragging") return;
        const t6 = [...ev.changedTouches || []].find((item) => item.identifier === d3.id) || { clientY: d3.ly };
        const dy = Math.max(0, t6.clientY - d3.y);
        const vy = ev.timeStamp - d3.lt > 100 ? 0 : d3.vy;
        if (dy > 0) this._suppressNextBackdropClick();
        this._finishDrag(dy, vy, ev.type === "touchcancel");
      };
      body.addEventListener("touchend", onBodyTouchEnd, { passive: true });
      body.addEventListener("touchcancel", onBodyTouchEnd, { passive: true });
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      openSheets.delete(this);
      this._opener = null;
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
      return Boolean(
        this._dragDismiss && this._dialog?.open && !this._closingGuard && !this._animating && window.matchMedia?.("(max-width: 600px)")?.matches
      );
    }
    _clearTransition() {
      if (this._dragTimer != null) {
        clearTimeout(this._dragTimer);
        this._dragTimer = null;
      }
      if (this._onTransEnd && this._dialog) {
        this._dialog.removeEventListener?.("transitionend", this._onTransEnd);
        this._onTransEnd = null;
      }
      this._animating = false;
    }
    _resetDragStyle() {
      this._clearTransition();
      if (!this._dialog) return;
      this._dialog.classList.remove("dragging", "settling", "dismissing");
      this._dialog.style.transform = "";
      this._dialog.style.removeProperty?.("--sheet-backdrop-alpha");
    }
    _applyDrag(dy) {
      if (!this._dialog) return;
      const y3 = Math.max(0, dy);
      this._clearTransition();
      this._dialog.classList.remove("settling", "dismissing");
      this._dialog.classList.add("dragging");
      this._dialog.style.transform = `translateY(${y3}px)`;
      const h3 = this._dialog.getBoundingClientRect?.().height || 400;
      const alpha = Math.max(0, 0.42 * (1 - y3 / h3));
      this._dialog.style.setProperty?.("--sheet-backdrop-alpha", alpha.toFixed(3));
    }
    _runTransition(cls, transform, backdropAlpha, fallbackMs, done) {
      if (!this._dialog) return;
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
      if (!this._dialog) return;
      this._dialog.classList.remove("dragging");
      const h3 = this._dialog.getBoundingClientRect?.().height || 400;
      const dismiss = !cancelled && shouldDismissSheetDrag(dy, vy, h3);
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
      this._dialog?.classList.toggle("wide", Boolean(on));
    }
    _findFirstFocusable(dialog) {
      const candidates = dialog.querySelectorAll(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      );
      for (const el of candidates) {
        if (!el.closest("[hidden]")) return el;
      }
      return null;
    }
    _restoreFocus() {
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
      dragDismiss = true
    } = {}) {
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
    close() {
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
  };
  function openSheet({
    title = "",
    label = "",
    body = null,
    footer = null,
    wide = false,
    beforeClose = null,
    dragDismiss = true
  } = {}) {
    const sheet = document.createElement("scenic-zha-sheet");
    document.body.appendChild(sheet);
    sheet.open({ title, label, body, footer, wide, beforeClose, dragDismiss });
    return sheet;
  }
  var textButton = (label, onclick, color = "var(--primary-color)") => mk("button", {
    type: "button",
    textContent: label,
    onclick,
    style: `border: 0; background: none; font: inherit; font-weight: 500; font-size: 14px; padding: 8px 12px; border-radius: 18px;
          cursor: pointer; color: ${color};`
  });
  function sheetFooter(buttons) {
    const frag = document.createDocumentFragment();
    frag.append(...buttons.filter((b3) => Boolean(b3)));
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
  function gallerySection(title, cards, { carousel = false, lang = "en" } = {}) {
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
  function confirmAction(question, actionLabel, opts) {
    return new Promise((resolve) => {
      const q = mk("p", {
        textContent: question,
        style: "margin: 0; padding: 22px 24px 6px; font-size: 16px;"
      });
      let sheet = null;
      const choices = [
        [t3("common_cancel", opts?.lang), false],
        [actionLabel, true]
      ];
      const footer = sheetFooter(
        choices.map(
          ([label, answer]) => textButton(
            label,
            () => {
              resolve(answer);
              sheet?.close();
            },
            answer ? "var(--error-color, #db4437)" : void 0
          )
        )
      );
      sheet = openSheet({ title: "", label: question, body: q, footer, dragDismiss: false });
      sheet.addEventListener("close", () => resolve(false));
    });
  }

  // frontend/src/styles.ts
  var TACTILE_CSS = i`
  :host { --tt-card: var(--ha-card-background, var(--card-background-color, #fff));
          --tt-rim: inset 0 0 0 1px var(--divider-color);
          --tt-raise: 0 1px 1px rgba(0, 0, 0, 0.06), 0 3px 6px -2px rgba(0, 0, 0, 0.1), 0 10px 20px -8px rgba(0, 0, 0, 0.24), inset 0 1px 0 rgba(255, 255, 255, 0.1);
          --tt-sink: inset 0 2px 5px rgba(0, 0, 0, 0.28), inset 0 0 0 1px rgba(0, 0, 0, 0.04);
          --tt-groove: inset 0 1px 2px rgba(0, 0, 0, 0.14); }`;
  var BADGE_BASE_CSS = i`
  .badge { position: relative; width: var(--badge, 40px); height: var(--badge, 40px); border-radius: 50%; flex: none;
           display: grid; place-items: center; --mdc-icon-size: var(--badge-ic, 22px);
           border: 0; padding: 0; margin: 0; font: inherit;
           background: color-mix(in srgb, var(--primary-text-color) 7%, var(--tt-card));
           color: var(--secondary-text-color);
           box-shadow: 0 2px 8px rgba(0, 0, 0, 0.14), inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 12%, transparent);
           -webkit-tap-highlight-color: transparent;
           transition: translate 80ms, scale 80ms, box-shadow 140ms, background 180ms, color 180ms; }
  @media (prefers-reduced-motion: reduce) { .badge { transition: none !important; } }`;
  var ICON_BADGE_CSS = i`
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
  var RUN_BTN_CSS = i`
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
  var HA_SW_CSS = i`
  ha-switch.ha-sw { flex: none; cursor: pointer; }
  ha-switch.ha-sw[disabled] { cursor: default; }
  input.ha-sw { flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
  input.ha-sw:disabled { cursor: default; }`;
  var FOCUS_CSS = i`
  [tabindex]:focus { outline: none; }
  [tabindex]:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }`;
  var HEAD_PEN_CSS = i`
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
  var SNAV_CSS = i`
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
  var CHIP_CSS = i`
  .chip { flex: none; min-height: var(--chip-h, 34px); padding: var(--chip-pad, 5px 14px); border-radius: var(--chip-r, 17px);
          font: inherit; font-size: 13px; font-weight: var(--chip-w, 500); color: var(--primary-text-color);
          background: none; border: 1px solid var(--divider-color); cursor: pointer; }
  .chip[aria-pressed="true"] { color: var(--primary-color); border-color: var(--primary-color);
                               background: var(--chip-on-bg, color-mix(in srgb, var(--primary-color) 10%, transparent)); }`;
  var RANGE_SLIDER_CSS = i`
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
  var SLIDER_CSS = i`
  input[type="range"] { -webkit-appearance: none; appearance: none; flex: 1; min-width: 60px; height: var(--bar-h, 36px); margin: 0;
                        border-radius: var(--bar-r, 10px); background: transparent; cursor: pointer; touch-action: pan-y; -webkit-tap-highlight-color: transparent;
                        --pct: 0%; --fill: var(--light-rgb, var(--primary-color)); }
  input[type="range"]::-webkit-slider-runnable-track { height: var(--bar-h, 36px); border-radius: var(--bar-r, 10px);
    box-shadow: var(--tt-groove, none);
    background-image:
      var(--slider-fill, linear-gradient(rgb(var(--fill)), rgb(var(--fill)))),
      linear-gradient(rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08), rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08));
    background-size: var(--pct) 100%, 100% 100%;
    background-repeat: no-repeat; }
  input[type="range"]::-moz-range-track { height: var(--bar-h, 36px); border-radius: var(--bar-r, 10px);
    box-shadow: var(--tt-groove, none); background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08); }
  input[type="range"]::-moz-range-progress { height: var(--bar-h, 36px); border-radius: var(--bar-r, 10px) 0 0 var(--bar-r, 10px);
    background: var(--slider-fill, rgb(var(--fill))); }
  input[type="range"]::-webkit-slider-thumb { -webkit-appearance: none; width: 4px; height: calc(var(--bar-h, 36px) * 0.46);
    margin-top: calc(var(--bar-h, 36px) * 0.27); border-radius: 2px; background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, 0 0 2px rgba(0, 0, 0, 0.3)); }
  input[type="range"]::-moz-range-thumb { width: 4px; height: calc(var(--bar-h, 36px) * 0.46); border: none; border-radius: 2px;
    background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, 0 0 2px rgba(0, 0, 0, 0.3)); }
  input[type="range"]:focus { outline: none; }
  input[type="range"]:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }`;
  var THIN_SLIDER_CSS = i`
  input[type="range"]::-webkit-slider-runnable-track { height: 8px; border-radius: 4px; }
  input[type="range"]::-moz-range-track { height: 8px; border-radius: 4px; }
  input[type="range"]::-moz-range-progress { height: 8px; border-radius: 4px; }
  input[type="range"]::-webkit-slider-thumb { width: var(--thumb-sz, 22px); height: var(--thumb-sz, 22px); margin-top: var(--thumb-mt, -7px); border-radius: 50%;
    background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, var(--thumb-shadow-def, 0 1px 5px rgba(0, 0, 0, 0.35))); }
  input[type="range"]::-moz-range-thumb { width: var(--thumb-sz, 22px); height: var(--thumb-sz, 22px); border: none; border-radius: 50%;
    background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, var(--thumb-shadow-def, 0 1px 5px rgba(0, 0, 0, 0.35))); }`;
  var TILE_CSS = i`
  .tl { box-sizing: border-box; min-width: 0; border-radius: 16px; cursor: pointer;
        background: var(--tt-card); box-shadow: var(--tt-ring, var(--tt-rim)), var(--tt-raise);
        user-select: none; -webkit-user-select: none; -webkit-tap-highlight-color: transparent;
        transition: translate 80ms, box-shadow 120ms, background 180ms; }
  .tl:not(.edit):not(.unavailable):active:not(:has(input:active, .light:active, .ha-sw:active, .run-btn:active, .handle:active)) {
        translate: 0 1px; box-shadow: var(--tt-ring, var(--tt-rim)), var(--tt-sink); }
  .tl.unavailable { opacity: 0.5; cursor: default; }
  button.open { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px;
                border: 0; background: none; padding: 0; margin: 0; text-align: left;
                font: inherit; color: inherit; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  button.open:focus { outline: none; }
  button.open:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; border-radius: 8px; }
  .room-ic { flex: none; --mdc-icon-size: 22px; width: 22px; height: 22px;
             display: flex; align-items: center; justify-content: center; }
  .meta { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
  .name { min-width: 0; font-size: 15px; font-weight: 600; line-height: 19px; color: var(--primary-text-color);
          white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .sub { min-width: 0; font-size: 12px; line-height: 14px; font-variant-numeric: tabular-nums;
         color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }`;
  var STRIP_CSS = i`
  .strip { position: relative; display: grid; grid-auto-flow: column; grid-template-rows: repeat(var(--rows, 1), var(--rh, 120px));
           grid-auto-columns: var(--cw, 108px); gap: 10px; overflow-x: auto; overflow-y: hidden; margin: 0 calc(-1 * var(--pad));
           padding: 6px var(--pad) 10px; scrollbar-width: none; overscroll-behavior-x: contain; user-select: none; -webkit-user-select: none; }
  .strip::-webkit-scrollbar { display: none; }
  .strip.scrolls { cursor: grab; }
  .strip > * { min-width: 0; }
  .strip > .dragging { z-index: 5; }
  /* Manage: small round buttons sitting on the tile, in the card's colour. */
  .eb { position: absolute; z-index: 5; width: 28px; height: 28px; padding: 0; border: 0; border-radius: 50%; display: grid;
        place-items: center; --mdc-icon-size: 16px; cursor: pointer;
        background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color);
        box-shadow: 0 0 0 1px var(--divider-color), 0 1px 2px rgba(0, 0, 0, 0.14);
        -webkit-tap-highlight-color: transparent; transition: translate 80ms, box-shadow 120ms; }
  .eb:active { translate: 0 1px; box-shadow: 0 0 0 1px var(--divider-color), inset 0 1px 2px rgba(0, 0, 0, 0.2); }
  .rm { top: 5px; right: 5px; }
  .eb.pen { right: 5px; bottom: 5px; }
  .eb::before { content: ""; position: absolute; inset: -8px; border-radius: 50%; }
  .handle { position: absolute; z-index: 4; left: 7px; bottom: 7px; width: 24px; height: 24px; display: grid;
            place-items: center; color: var(--primary-text-color); opacity: 0.55; cursor: grab; }
  .handle svg { display: block; width: 16px; height: 16px; }
  .strip > .dragging .handle { cursor: grabbing; }
  .strip { -webkit-tap-highlight-color: transparent; }
  ${SNAV_CSS}`;
  var EDIT_ROW_BASE_CSS = i`
  .tl.edit { box-sizing: border-box; min-width: 0; border-radius: 16px; background: var(--tt-card);
             box-shadow: var(--tt-ring, var(--tt-rim)), var(--tt-raise);
             display: flex; align-items: center; gap: 10px; height: 56px; min-height: 56px; padding: 0 14px;
             cursor: default; user-select: none; -webkit-user-select: none; -webkit-tap-highlight-color: transparent; }
  .tl.edit .room-ic { flex: none; --mdc-icon-size: 22px; width: 22px; height: 22px;
                      display: flex; align-items: center; justify-content: center; }
  .tl.edit .name { flex: 1; min-width: 0; font-size: 15px; font-weight: 600; line-height: 19px;
                   color: var(--primary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }`;
  var EDIT_ROW_HANDLE_CSS = i`
  .tl.dragging { position: relative; z-index: 2; cursor: grabbing; translate: 0 -2px;
                 box-shadow: var(--tt-rim), 0 10px 24px -6px rgba(0, 0, 0, 0.35); }
  .handle { margin: 0 -10px 0 auto; flex: none; width: 44px; height: 44px; display: grid; place-items: center; border: 0;
            border-radius: 50%; background: none; color: var(--secondary-text-color); --mdc-icon-size: 22px;
            cursor: grab; touch-action: none; -webkit-tap-highlight-color: transparent; }
  .handle svg { display: block; width: 20px; height: 20px; }
  .tl.dragging .handle { cursor: grabbing; }`;
  var EDIT_ROW_CSS = i`
  ${EDIT_ROW_BASE_CSS}
  ${EDIT_ROW_HANDLE_CSS}`;
  var AUTO_EDIT_ROW_CSS = i`
  ${EDIT_ROW_BASE_CSS}
  .auto-list .tl.dragging { position: relative; z-index: 2; cursor: grabbing; translate: 0 -2px;
                            box-shadow: var(--tt-rim), 0 10px 24px -6px rgba(0, 0, 0, 0.35); }
  .auto-list .handle { position: static; z-index: auto; left: auto; bottom: auto; opacity: 1;
                       margin: 0 -10px 0 auto; flex: none; width: 44px; height: 44px; display: grid; place-items: center; border: 0;
                       border-radius: 50%; background: none; color: var(--secondary-text-color); --mdc-icon-size: 22px;
                       cursor: grab; touch-action: none; -webkit-tap-highlight-color: transparent; }
  .auto-list .handle svg { display: block; width: 20px; height: 20px; }
  .auto-list .tl.dragging .handle { cursor: grabbing; }`;

  // frontend/src/scene-editor.ts
  var pendingEditorOpen = null;
  var NEW_TITLE_KEYS = {
    dynamic: "editor_new_dynamic",
    static: "editor_new_static",
    smart: "editor_new_smart",
    effect: "editor_new_effect",
    saved: "editor_new_saved"
  };
  var ScenicZhaSceneEditor = class extends i4 {
    static properties = {
      scope: { state: true },
      busy: { state: true }
    };
    static styles = [
      CHIP_CSS,
      RANGE_SLIDER_CSS,
      i`
      :host { display: block; }
      [hidden] { display: none !important; }
      .f { display: flex; flex-direction: column; gap: 12px; padding: 8px 24px 12px; }
      .r { display: flex; align-items: center; gap: 10px; min-height: 40px; font-size: 14px; }
      .r > span:first-child { flex: none; width: 84px; color: var(--secondary-text-color); }
      .r-lbl { display: flex; flex-direction: column; gap: 1px; line-height: 1.2; }
      .r-sub { font-size: 11.5px; opacity: 0.72; }
      .presets { flex: 1; display: flex; flex-wrap: wrap; gap: 6px; min-width: 0;
                 --chip-h: 30px; --chip-pad: 4px 12px; --chip-r: 15px; --chip-w: 400; --chip-on-bg: transparent; }
      input, select { font: inherit; font-size: 14px; color: var(--primary-text-color); background: transparent; box-sizing: border-box;
                      min-width: 0; padding: 8px 10px; border: 1px solid var(--divider-color); border-radius: 8px; }
      select option { background: var(--card-background-color); }
      @media (pointer: coarse) { input:not([type="range"]):not([type="color"]), select { font-size: 16px; } }
      input[type="color"] { flex: none; width: 40px; height: 36px; padding: 2px; cursor: pointer; }
      .grow { flex: 1; }
      .stops { flex: 1; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; min-width: 0; }
      .stop-wrap { position: relative; display: inline-flex; padding: 2px; border-radius: 10px; border: 2px solid transparent; cursor: pointer; }
      .stop-wrap[data-active="true"] { border-color: var(--primary-color); }
      .stop-btn { width: 32px; height: 32px; padding: 0; border: 1px solid var(--divider-color); border-radius: 8px; background: none;
                  color: var(--primary-text-color); font: inherit; font-size: 18px; line-height: 1; cursor: pointer;
                  display: grid; place-items: center; }
      .stop-btn:disabled { opacity: 0.35; cursor: default; }
      .val-lbl { flex: none; min-width: 56px; text-align: right; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
      .slots { display: flex; flex-direction: column; gap: 12px; }
      .slot { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
      .slot .sc { flex: 1 1 130px; }
      .slot input[type="number"] { width: 72px; }
      .slot button { border: 0; background: none; padding: 4px; cursor: pointer; color: var(--secondary-text-color); }
      .seg { flex: 1; display: grid; grid-template-columns: 1fr 1fr; gap: 4px; padding: 3px;
             border-radius: 10px; background: var(--secondary-background-color); border: 1px solid var(--divider-color); }
      .seg-btn { border: 0; border-radius: 7px; padding: 6px 10px; font: inherit; font-size: 13px; font-weight: 500;
                 background: transparent; color: var(--secondary-text-color); cursor: pointer; }
      .seg-btn[aria-checked="true"] { background: var(--card-background-color); color: var(--primary-text-color);
                                      box-shadow: 0 1px 2px rgba(0, 0, 0, 0.16); }
      input:disabled { opacity: 0.6; cursor: default; }
      .presets .chip:disabled { opacity: 0.72; cursor: default; }
    `
    ];
    hass;
    zid;
    scene;
    back;
    own;
    mode;
    isBuiltinEdit;
    defaultName;
    _zoneName;
    _hasAnyOverride;
    hasLights;
    zoneLamps;
    excludedLights;
    selectEntityId;
    hasColor;
    ctMin;
    ctMax;
    hasCt;
    lib;
    _initialLib;
    _initialSig;
    onSheet;
    isAlive;
    previewed;
    previewPromise;
    tried;
    timer;
    buttons;
    saveBtn;
    resetBtn;
    sheet;
    _prepared;
    selectedStop;
    _savedOrDeleted;
    _cancelledViaBtn;
    kind;
    f;
    ct;
    fx;
    bases;
    presetsByBase;
    options;
    sheetTitle;
    saveLabel;
    _formEl;
    constructor() {
      super();
      this.scope = "zone";
      this.busy = false;
      this.zid = "";
      this.scene = null;
      this.back = null;
      this.own = false;
      this.mode = "new";
      this.isBuiltinEdit = false;
      this.defaultName = "";
      this._zoneName = "";
      this._hasAnyOverride = false;
      this.hasLights = false;
      this.zoneLamps = [];
      this.excludedLights = /* @__PURE__ */ new Set();
      this.selectEntityId = null;
      this.hasColor = true;
      this.ctMin = CT_MIN_KELVIN;
      this.ctMax = CT_MAX_KELVIN;
      this.hasCt = false;
      this.lib = [];
      this._initialLib = [];
      this._initialSig = null;
      this.onSheet = null;
      this.isAlive = null;
      this.previewed = false;
      this.previewPromise = null;
      this.tried = null;
      this.timer = null;
      this.buttons = [];
      this.saveBtn = null;
      this.resetBtn = null;
      this.sheet = null;
      this._prepared = false;
      this.selectedStop = 0;
      this._savedOrDeleted = false;
      this._cancelledViaBtn = false;
      this.kind = "dynamic";
      this.f = {
        name: "",
        colours: [],
        speed: DEFAULT_SPEED,
        slots: [],
        transition: DEFAULT_SMART_TRANSITION,
        base: "candle",
        bri: 100
      };
      this.ct = null;
      this.fx = { white: false, kelvin: 2700, rgb: [255, 170, 90], xy: null };
      this.bases = null;
      this.presetsByBase = null;
      this.options = [];
      this.sheetTitle = "";
      this.saveLabel = "Save";
      this._formEl = null;
    }
    configure(hass, room, scene = null, kind = null, back = null, opts = {}) {
      const zid = String(room.zone_id);
      const zone = findZone(lastSetup, { zone_id: zid });
      const own = Boolean(scene && (scene.source === "custom" || scene.kind === "saved"));
      const mode = opts.mode || (scene ? "edit" : "new");
      const isBuiltinEdit = Boolean(isBuiltinScene(scene) && (mode === "add" || mode === "edit"));
      const defaultName = scene?.default_name || scene?.name || scene?.key || "";
      const zoneName = scene?.name || scene?.key || "";
      const scope = isBuiltinEdit && !scene?.customized && scene?.global_customized ? "global" : "zone";
      const hasAnyOverride = Boolean(isBuiltinEdit && (scene?.customized || scene?.global_customized));
      const rawLib = opts.library;
      const initialLib = Array.isArray(rawLib) ? rawLib : Array.isArray(rawLib?.scenes) ? rawLib.scenes : [];
      const zoneLamps = Array.isArray(zone?.lamps) ? zone.lamps : [];
      const validIds = new Set(zoneLamps.map((l4) => l4.entity_id));
      const rawExcluded = Array.isArray(scene?.excluded_lights) ? scene.excluded_lights.filter((id) => validIds.has(id)) : [];
      this.hass = hass;
      this.zid = zid;
      this.scene = scene;
      this.back = back;
      this.own = own;
      this.mode = mode;
      this.isBuiltinEdit = isBuiltinEdit;
      this.defaultName = defaultName;
      this._zoneName = zoneName;
      this.scope = scope;
      this._hasAnyOverride = hasAnyOverride;
      this.hasLights = Boolean(zoneLamps.length || zone?.light_entity_id);
      this.zoneLamps = zoneLamps;
      this.excludedLights = new Set(rawExcluded.length < zoneLamps.length ? rawExcluded : []);
      this.selectEntityId = zone?.select_entity_id || null;
      this.hasColor = zone ? Boolean(zone.has_color) : true;
      this.ctMin = zone?.ct_min_kelvin ?? CT_MIN_KELVIN;
      this.ctMax = zone?.ct_max_kelvin ?? CT_MAX_KELVIN;
      this.hasCt = zone?.ct_min_kelvin != null && zone?.ct_max_kelvin != null;
      this.lib = initialLib;
      this._initialLib = initialLib;
      this._initialSig = null;
      this.onSheet = opts.onSheet || null;
      this.isAlive = opts.isAlive || null;
      this.busy = false;
      this.previewed = false;
      this.previewPromise = null;
      this.tried = null;
      this.timer = null;
      this.selectedStop = 0;
      this._savedOrDeleted = false;
      this._cancelledViaBtn = false;
      const stops = scene ? paletteStopsFromScene(scene) : [];
      const resolvedKind = !scene ? kind ?? "dynamic" : scene.kind === "effect" ? "effect" : scene.kind === "saved" || scene.kind === "smart" ? scene.kind : scene.kind === "standard" || stops.length <= 1 ? "static" : "dynamic";
      this.kind = resolvedKind;
      const name = scene?.name || scene?.key || "";
      this.f = {
        name,
        colours: [],
        speed: DEFAULT_SPEED,
        slots: [],
        transition: DEFAULT_SMART_TRANSITION,
        base: "candle",
        bri: 100
      };
      this.sheetTitle = mode === "new" ? t3(NEW_TITLE_KEYS[resolvedKind], hass) : mode === "add" ? t3("editor_add_name", hass, { name }) : t3("editor_change_name", hass, { name });
      this.saveLabel = mode === "add" ? t3("common_add", hass) : t3("common_save", hass);
      if (this.kind === "static" || this.kind === "dynamic") {
        this.f.colours = scene ? stops.slice(0, this.kind === "static" ? 1 : 9) : this.kind === "static" ? [defaultStaticColour()] : defaultDynamicStops();
        const sceneSpeed = scene && "speed" in scene ? scene.speed : void 0;
        this.f.speed = typeof sceneSpeed === "number" ? Math.min(1, Math.max(0, sceneSpeed)) : DEFAULT_SPEED;
        this.ct = colorTempFromScene(scene);
        if (!scene && this.kind === "static" && !this.hasColor && this.hasCt) {
          const k2 = Math.min(this.ctMax, Math.max(this.ctMin, 2700));
          this.ct = { kelvin: k2, brightness: 75 };
          this.f.colours[0] = { rgb: kelvinToRgb(k2) ?? [255, 178, 94], brightness: 75 };
        }
      }
      if (this.kind === "smart") {
        this.f.slots = scene ? smartSlotsFromScene(scene) : defaultSmartSlots();
        const transition = scene && "transition" in scene ? scene.transition : void 0;
        this.f.transition = typeof transition === "number" ? Math.max(0, Math.min(1800, Math.round(transition))) : DEFAULT_SMART_TRANSITION;
      }
      if (this.kind === "effect" && initialLib.length) this._initEffect();
      this._initialSig = this._stateSignature();
    }
    bindFooter({ buttons, saveBtn, resetBtn = null }) {
      this.buttons = buttons;
      this.saveBtn = saveBtn;
      this.resetBtn = resetBtn;
      this.sync();
    }
    async prepare() {
      if (this._prepared) return false;
      this._prepared = true;
      const token = pendingEditorOpen = {};
      const { kind } = this;
      if (kind === "smart" || kind === "effect") {
        if (!this._initialLib.length) {
          try {
            const res = await this.hass.callWS({ type: `${DOMAIN}/library`, zone_id: this.zid });
            if (pendingEditorOpen !== token) return false;
            this.lib = res?.scenes ?? [];
          } catch (err) {
            if (pendingEditorOpen === token) {
              pendingEditorOpen = null;
              toast(errorText(err, this.hass));
            }
            return false;
          }
        }
      }
      if (pendingEditorOpen !== token) return false;
      pendingEditorOpen = null;
      if (this.isAlive && !this.isAlive()) return false;
      if (kind === "smart") {
        const byKey = /* @__PURE__ */ new Map();
        for (const sc of [...this.lib, ...shared.data?.zone_scenes?.[this.zid] ?? []]) {
          if ((sc.kind === "standard" || sc.kind === "palette") && !byKey.has(sc.key)) byKey.set(sc.key, sc);
        }
        this.options = [...byKey.values()].map((sc) => [sc.key, sc.name || sc.key]);
      }
      if (kind === "effect") this._initEffect();
      this._initialSig = this._stateSignature();
      return true;
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      if (this.timer !== null) {
        clearTimeout(this.timer);
        this.timer = null;
      }
    }
    render() {
      return b2`<div class="f"></div>`;
    }
    firstUpdated() {
      this._formEl = this.renderRoot.querySelector(".f");
      this.renderForm();
    }
    updated(_changed) {
      this.sync();
    }
    _excludedLightsPayload() {
      if (this.zoneLamps.length <= 1 || this.isBuiltinEdit && this.scope === "global") return {};
      return { excluded_lights: [...this.excludedLights].sort() };
    }
    _stateSignature() {
      const { kind, f: f3 } = this;
      const excluded = [...this.excludedLights].sort();
      if (kind === "static" || kind === "dynamic") {
        return JSON.stringify({ name: f3.name.trim(), colours: f3.colours, speed: f3.speed, ct: this.ct, excluded });
      }
      if (kind === "effect") {
        return JSON.stringify({ name: f3.name.trim(), base: f3.base, bri: f3.bri, speed: f3.speed, fx: this.fx, excluded });
      }
      if (kind === "smart") {
        return JSON.stringify({ name: f3.name.trim(), slots: f3.slots, transition: f3.transition, excluded });
      }
      return JSON.stringify({ name: f3.name.trim(), excluded });
    }
    _isDirty() {
      return this._initialSig != null && this._stateSignature() !== this._initialSig;
    }
    _initEffect() {
      const { f: f3, scene: s4 } = this;
      const effectPresets = s4?.kind === "effect" && Array.isArray(s4.presets) ? s4.presets : [];
      const sourceList = [...this.lib, ...effectPresets];
      const { basesByKey, presetsByBase } = indexLibraryEffects(sourceList);
      this.bases = basesByKey;
      this.presetsByBase = presetsByBase;
      const baseFromScene = s4?.kind === "effect" ? s4.base : void 0;
      f3.base = baseFromScene || ([...basesByKey.keys()][0] ?? "candle");
      f3.bri = 100;
      this._applyEffectSource(s4 ?? basesByKey.get(f3.base) ?? null);
      const sceneSpeed = s4?.kind === "effect" && typeof s4.speed === "number" ? s4.speed : void 0;
      f3.speed = typeof sceneSpeed === "number" ? Math.min(1, Math.max(0, sceneSpeed)) : this.range().def;
    }
    _applyEffectSource(src, fallbackRgb = [255, 170, 90]) {
      const { f: f3 } = this;
      const ct = colorTempFromScene(src ?? null);
      const rgb = src ? sceneRgbColors(src)[0] : void 0;
      const xy = src && "xy_colors" in src ? src.xy_colors?.[0] : void 0;
      const bri = src ? Number(sceneBrightness(src)[0]) : Number.NaN;
      const ctOnlyCandleDefault = !this.hasColor && this.hasCt && !ct && f3.base === "candle";
      const useWhite = !ctOnlyCandleDefault && (Boolean(ct) || !this.hasColor && this.hasCt);
      const fallbackKelvin = f3.base === "candle" ? 2e3 : 2700;
      const kelvin = ct ? Math.min(this.ctMax, Math.max(this.ctMin, Math.round(ct.kelvin))) : Math.min(this.ctMax, Math.max(this.ctMin, fallbackKelvin));
      const nextRgb = ctOnlyCandleDefault ? null : Array.isArray(rgb) && rgb.length >= 3 ? [
        Math.max(0, Math.min(255, Math.round(Number(rgb[0]) || 0))),
        Math.max(0, Math.min(255, Math.round(Number(rgb[1]) || 0))),
        Math.max(0, Math.min(255, Math.round(Number(rgb[2]) || 0)))
      ] : useWhite ? kelvinToRgb(kelvin) ?? [...fallbackRgb] : [...fallbackRgb];
      const baseXy = this.bases?.get(f3.base)?.xy_colors?.[0];
      const defaultXy = Array.isArray(xy) && xy.length === 2 ? [xy[0], xy[1]] : Array.isArray(baseXy) && baseXy.length === 2 ? [baseXy[0], baseXy[1]] : null;
      this.fx = {
        white: useWhite,
        kelvin,
        rgb: useWhite && ct ? kelvinToRgb(kelvin) ?? nextRgb : nextRgb,
        xy: ctOnlyCandleDefault ? defaultXy : !useWhite && Array.isArray(xy) && xy.length === 2 ? [xy[0], xy[1]] : null
      };
      if (Number.isFinite(bri) && bri >= 1) f3.bri = Math.min(100, Math.round(bri));
    }
    _isPresetActive(p4) {
      return isEffectPresetActive(p4, this.fx, { hasColor: this.hasColor, base: this.f.base });
    }
    range() {
      const fallback = this.scene?.kind === "effect" ? this.scene : null;
      return effectSpeedRange(this.bases?.get(this.f.base) ?? fallback);
    }
    colourPayload() {
      return effectColourPayload(this.fx);
    }
    previewMessage() {
      const { kind, f: f3, zid } = this;
      if (kind === "static" || kind === "dynamic") {
        return {
          type: `${DOMAIN}/preview_palette`,
          zone_id: zid,
          colors: f3.colours.map(cloneColourStop),
          color_temperature: cloneColorTemp(this.ct),
          ...this._excludedLightsPayload()
        };
      }
      if (kind === "effect") {
        return {
          type: `${DOMAIN}/preview_effect`,
          zone_id: zid,
          base: f3.base,
          brightness: f3.bri,
          speed: f3.speed,
          ...this.colourPayload(),
          ...this._excludedLightsPayload()
        };
      }
      return null;
    }
    queuePreview() {
      const msg = this.hasLights ? this.previewMessage() : null;
      if (!msg) return;
      const key = JSON.stringify(msg);
      if (key === this.tried) return;
      if (this.timer !== null) clearTimeout(this.timer);
      this.timer = setTimeout(() => {
        this.timer = null;
        this.tried = key;
        this.previewed = true;
        const p4 = Promise.resolve(this.hass.callWS(msg)).catch((err) => toast(errorText(err, this.hass))).finally(() => {
          if (this.previewPromise === p4) this.previewPromise = null;
        });
        this.previewPromise = p4;
      }, 300);
    }
    async endPreview(restore) {
      if (this.timer !== null) {
        clearTimeout(this.timer);
        this.timer = null;
      }
      const pending = this.previewPromise;
      this.previewPromise = null;
      if (pending) await pending;
      if (!this.previewed) return;
      this.previewed = false;
      await Promise.resolve(this.hass.callWS({ type: `${DOMAIN}/end_preview`, zone_id: this.zid, restore })).catch(
        (err) => toast(errorText(err, this.hass))
      );
    }
    sync() {
      for (const b3 of this.buttons) b3.disabled = this.busy;
      if (this.saveBtn) {
        this.saveBtn.disabled = this.busy || this.scope !== "global" && !this.f.name.trim();
      }
      if (this.resetBtn) {
        const canReset = this.scope === "global" ? Boolean(this.scene?.global_customized) : Boolean(this.scene?.customized);
        this.resetBtn.hidden = !canReset;
        this.resetBtn.textContent = t3(this.scope === "global" ? "editor_reset_to_builtin" : "common_reset", this.hass);
      }
    }
    renderForm() {
      if (!this._formEl) return;
      const { f: f3, kind } = this;
      const row = (label, ...kids) => mk("label", { className: "r" }, mk("span", { textContent: label }), ...kids);
      const whiteRow = (initialK, onChange) => {
        const clampedK = Math.min(this.ctMax, Math.max(this.ctMin, Math.round(initialK ?? 2700)));
        const readout = mk("span", { className: "val-lbl", textContent: `${clampedK} K` });
        const { wrap } = makeRangeSlider({
          min: this.ctMin,
          max: this.ctMax,
          step: 100,
          value: clampedK,
          ariaLabel: t3("editor_white_temp", this.hass),
          onInput: (k2) => {
            onChange(k2);
            readout.textContent = `${k2} K`;
            this.queuePreview();
          }
        });
        return row(t3("editor_white", this.hass), wrap, readout);
      };
      const select = (items, value, onchange, className = "") => mk(
        "select",
        {
          className,
          onchange: (e5) => onchange(e5.target.value)
        },
        ...items.map(([v2, label]) => mk("option", { value: v2, textContent: label, selected: v2 === value }))
      );
      const isGlobal = this.isBuiltinEdit && this.scope === "global";
      const rows = [
        row(
          t3("editor_name", this.hass),
          mk("input", {
            className: "grow",
            value: isGlobal ? this.defaultName : f3.name,
            maxLength: 50,
            autocomplete: "off",
            disabled: isGlobal,
            title: isGlobal ? t3("editor_builtin_name_hint", this.hass) : "",
            oninput: (e5) => {
              f3.name = e5.target.value;
              if (this.saveBtn) {
                this.saveBtn.disabled = this.busy || this.scope !== "global" && !f3.name.trim();
              }
            }
          })
        )
      ];
      if (this.zoneLamps.length > 1 && !isGlobal) {
        const includedCount = this.zoneLamps.filter((l4) => !this.excludedLights.has(l4.entity_id)).length;
        const chips = this.zoneLamps.map((lamp) => {
          const included = !this.excludedLights.has(lamp.entity_id);
          const chip = chipButton(
            lamp.name || lamp.entity_id,
            () => {
              if (included) {
                if (includedCount <= 1) return;
                this.excludedLights.add(lamp.entity_id);
              } else {
                this.excludedLights.delete(lamp.entity_id);
              }
              this.renderForm();
              this.queuePreview();
            },
            { pressed: included }
          );
          if (included && includedCount <= 1) chip.disabled = true;
          return chip;
        });
        rows.push(
          mk("div", { className: "r" }, mk("span", { textContent: t3("editor_lights", this.hass) }), mk("div", { className: "presets" }, ...chips))
        );
      }
      if (this.isBuiltinEdit) {
        const scopeOptions = [
          ["zone", t3("editor_this_room", this.hass)],
          ["global", t3("editor_all_rooms", this.hass)]
        ];
        const appliesToLabel = t3("editor_applies_to", this.hass);
        const seg = mk(
          "div",
          { className: "seg", role: "radiogroup", ariaLabel: appliesToLabel },
          ...scopeOptions.map(([val, label]) => {
            const btn = mk("button", {
              type: "button",
              className: "seg-btn",
              role: "radio",
              textContent: label,
              onclick: () => {
                if (this.scope === val) return;
                if (val === "global") {
                  this._zoneName = this.f.name;
                  this.f.name = this.defaultName;
                } else {
                  this.f.name = this._zoneName;
                }
                this.scope = val;
                this.renderForm();
                this.queuePreview();
              }
            });
            btn.setAttribute("aria-checked", String(this.scope === val));
            return btn;
          })
        );
        seg.setAttribute("aria-label", appliesToLabel);
        rows.unshift(mk("div", { className: "r" }, mk("span", { textContent: appliesToLabel }), seg));
      }
      if (kind === "static" || kind === "dynamic") {
        const showColor = kind === "dynamic" || this.hasColor;
        if (kind === "dynamic") {
          this.selectedStop = Math.max(0, Math.min(f3.colours.length - 1, this.selectedStop || 0));
        }
        let dynBriSub = null;
        let dynBriInput = null;
        let dynBriSync = null;
        let dynBriReadout = null;
        let stopWraps = [];
        const syncSelectedStop = (idx) => {
          this.selectedStop = Math.max(0, Math.min(f3.colours.length - 1, idx));
          stopWraps.forEach((w2, j2) => w2.setAttribute("data-active", String(j2 === this.selectedStop)));
          const stop = f3.colours[this.selectedStop];
          if (dynBriSub) dynBriSub.textContent = t3("editor_colour_n", this.hass, { n: this.selectedStop + 1 });
          if (dynBriInput) {
            dynBriInput.value = String(stop.brightness);
            dynBriInput.setAttribute("aria-label", t3("editor_brightness_of_colour", this.hass, { n: this.selectedStop + 1 }));
          }
          dynBriSync?.(stop.brightness);
          if (dynBriReadout) dynBriReadout.textContent = `${stop.brightness}%`;
        };
        const colorInputs = showColor ? f3.colours.map((c4, i7) => {
          const label = t3("editor_colour_n", this.hass, { n: i7 + 1 });
          const inp = mk("input", {
            type: "color",
            value: hex(c4.rgb),
            ariaLabel: label,
            onfocus: () => {
              if (kind === "dynamic" && this.selectedStop !== i7) syncSelectedStop(i7);
            },
            oninput: (e5) => {
              c4.rgb = rgbOf(e5.target.value);
              delete c4.xy;
              this.ct = null;
              if (kind === "dynamic" && this.selectedStop !== i7) syncSelectedStop(i7);
              this.queuePreview();
            }
          });
          inp.setAttribute("aria-label", label);
          return inp;
        }) : [];
        if (showColor) {
          if (kind === "dynamic") {
            stopWraps = colorInputs.map((inp, i7) => {
              const wrap = mk("span", { className: "stop-wrap" }, inp);
              wrap.setAttribute("data-active", String(i7 === this.selectedStop));
              wrap.addEventListener("click", () => {
                if (this.selectedStop !== i7) syncSelectedStop(i7);
              });
              return wrap;
            });
            const removeStopAria = t3("editor_remove_selected_colour_stop", this.hass);
            const minusBtn = mk("button", {
              type: "button",
              className: "stop-btn",
              textContent: "−",
              title: t3("editor_remove_selected_stop", this.hass),
              ariaLabel: removeStopAria,
              disabled: f3.colours.length <= 1,
              onclick: () => {
                if (f3.colours.length <= 1) return;
                f3.colours.splice(this.selectedStop, 1);
                this.selectedStop = Math.max(0, Math.min(f3.colours.length - 1, this.selectedStop));
                this.ct = null;
                this.renderForm();
                this.queuePreview();
              }
            });
            minusBtn.setAttribute("aria-label", removeStopAria);
            const addStopLabel = t3("editor_add_colour_stop", this.hass);
            const plusBtn = mk("button", {
              type: "button",
              className: "stop-btn",
              textContent: "+",
              title: addStopLabel,
              ariaLabel: addStopLabel,
              disabled: f3.colours.length >= 9,
              onclick: () => {
                if (f3.colours.length >= 9) return;
                const ref = f3.colours[this.selectedStop] || defaultStaticColour();
                f3.colours.push({ rgb: shiftHue(ref.rgb, 36), brightness: ref.brightness });
                this.selectedStop = f3.colours.length - 1;
                this.ct = null;
                this.renderForm();
                this.queuePreview();
              }
            });
            plusBtn.setAttribute("aria-label", addStopLabel);
            rows.push(
              mk(
                "div",
                { className: "r" },
                mk("span", { textContent: t3(f3.colours.length > 1 ? "editor_colours" : "editor_colour", this.hass) }),
                mk("div", { className: "stops" }, ...stopWraps, minusBtn, plusBtn)
              )
            );
          } else {
            rows.push(row(t3("editor_colour", this.hass), ...colorInputs));
          }
        }
        if (kind === "static") {
          const briReadout = mk("span", { className: "val-lbl", textContent: `${f3.colours[0].brightness}%` });
          const { wrap } = makeRangeSlider({
            min: 1,
            max: 100,
            step: 1,
            value: f3.colours[0].brightness,
            ariaLabel: t3("editor_brightness", this.hass),
            onInput: (v2) => {
              f3.colours[0].brightness = v2;
              if (this.ct) this.ct = { kelvin: this.ct.kelvin, brightness: v2 };
              briReadout.textContent = `${v2}%`;
              this.queuePreview();
            }
          });
          rows.push(row(t3("editor_brightness", this.hass), wrap, briReadout));
        } else {
          const stop = f3.colours[this.selectedStop];
          let dynBriLabel;
          if (f3.colours.length > 1) {
            dynBriSub = mk("span", { className: "r-sub", textContent: t3("editor_colour_n", this.hass, { n: this.selectedStop + 1 }) });
            dynBriLabel = mk("span", { className: "r-lbl" }, mk("span", { textContent: t3("editor_brightness", this.hass) }), dynBriSub);
          } else {
            dynBriLabel = mk("span", { textContent: t3("editor_brightness", this.hass) });
          }
          const readoutEl = mk("span", { className: "val-lbl", textContent: `${stop.brightness}%` });
          dynBriReadout = readoutEl;
          const {
            wrap: briWrap,
            input: briInput,
            sync: briSync
          } = makeRangeSlider({
            min: 1,
            max: 100,
            step: 1,
            value: stop.brightness,
            ariaLabel: t3("editor_brightness_of_colour", this.hass, { n: this.selectedStop + 1 }),
            onInput: (v2) => {
              const cur = f3.colours[this.selectedStop];
              cur.brightness = v2;
              readoutEl.textContent = `${v2}%`;
              this.queuePreview();
            }
          });
          dynBriInput = briInput;
          dynBriSync = briSync;
          rows.push(mk("label", { className: "r" }, dynBriLabel, briWrap, readoutEl));
          const stepCount = DYNAMIC_SPEED_STEPS.length;
          const initialStep = nearestDynamicSpeedStep(f3.speed);
          const speedReadout = mk("span", { className: "val-lbl", textContent: `${initialStep} / ${stepCount}` });
          const { wrap } = makeRangeSlider({
            min: 1,
            max: stepCount,
            step: 1,
            value: initialStep,
            ariaLabel: t3("editor_speed", this.hass),
            ticks: stepCount,
            onInput: (v2) => {
              f3.speed = dynamicSpeedFromStep(v2);
              speedReadout.textContent = `${v2} / ${stepCount}`;
            }
          });
          rows.push(row(t3("editor_speed", this.hass), wrap, speedReadout));
        }
        if (kind === "static" && this.hasCt) {
          rows.push(
            whiteRow(this.ct?.kelvin, (k2) => {
              this.ct = { kelvin: k2, brightness: f3.colours[0].brightness };
              f3.colours[0].rgb = kelvinToRgb(k2) ?? f3.colours[0].rgb;
              delete f3.colours[0].xy;
              if (colorInputs[0]) colorInputs[0].value = hex(f3.colours[0].rgb);
            })
          );
        }
      }
      if (kind === "effect") {
        const fx = this.fx;
        if (!this.scene || this.scene.source === "custom") {
          const baseItems = this.bases ? [...this.bases].map(([base, sc]) => [base, sc.name || base]) : [];
          rows.push(
            row(
              t3("editor_effect", this.hass),
              select(
                baseItems,
                f3.base,
                (base) => {
                  f3.base = base;
                  f3.speed = this.range().def;
                  if (!this.scene) {
                    f3.bri = 100;
                    this._applyEffectSource(this.bases?.get(f3.base));
                  }
                  this.renderForm();
                  this.queuePreview();
                },
                "grow"
              )
            )
          );
        }
        const presets = filterEffectPresets(this.presetsByBase?.get(f3.base), f3.base, this.hasColor);
        const presetButtons = presets.map(
          (p4) => chipButton(
            p4.chip_name || p4.name || t3("common_default", this.hass),
            () => {
              this._applyEffectSource(p4, this.fx.rgb ?? void 0);
              this.renderForm();
              this.queuePreview();
            },
            { pressed: this._isPresetActive(p4) }
          )
        );
        if (presetButtons.length) {
          rows.push(
            mk("div", { className: "r" }, mk("span", { textContent: t3("editor_presets", this.hass) }), mk("div", { className: "presets" }, ...presetButtons))
          );
        }
        const syncPresetActive = () => {
          presetButtons.forEach((btn, i7) => btn.setAttribute("aria-pressed", String(this._isPresetActive(presets[i7]))));
        };
        let colorInput = null;
        if (this.hasColor) {
          const initialRgb = (fx.white ? kelvinToRgb(fx.kelvin) : fx.rgb) ?? [255, 170, 90];
          const colourLabel = t3("editor_colour", this.hass);
          colorInput = mk("input", {
            type: "color",
            value: hex(initialRgb),
            ariaLabel: colourLabel,
            oninput: (e5) => {
              Object.assign(fx, { white: false, xy: null, rgb: rgbOf(e5.target.value) });
              syncPresetActive();
              this.queuePreview();
            }
          });
          colorInput.setAttribute("aria-label", colourLabel);
          rows.push(row(colourLabel, colorInput));
        }
        if (this.hasCt) {
          rows.push(
            whiteRow(fx.kelvin, (k2) => {
              Object.assign(fx, { white: true, kelvin: k2, xy: null, rgb: kelvinToRgb(k2) ?? fx.rgb });
              if (colorInput && fx.rgb) colorInput.value = hex(fx.rgb);
              syncPresetActive();
            })
          );
        }
        const briReadout = mk("span", { className: "val-lbl", textContent: `${f3.bri}%` });
        const { wrap: briWrap } = makeRangeSlider({
          min: 1,
          max: 100,
          step: 1,
          value: f3.bri,
          ariaLabel: t3("editor_brightness", this.hass),
          onInput: (v2) => {
            f3.bri = v2;
            briReadout.textContent = `${v2}%`;
            this.queuePreview();
          }
        });
        rows.push(row(t3("editor_brightness", this.hass), briWrap, briReadout));
        const range = this.range();
        const initialStep = nearestEffectSpeedStep(f3.speed, range);
        const speedReadout = mk("span", { className: "val-lbl", textContent: `${initialStep} / ${EFFECT_SPEED_STEPS}` });
        const { wrap } = makeRangeSlider({
          min: 1,
          max: EFFECT_SPEED_STEPS,
          step: 1,
          value: initialStep,
          ariaLabel: t3("editor_speed", this.hass),
          ticks: EFFECT_SPEED_STEPS,
          onInput: (step) => {
            f3.speed = effectSpeedFromStep(step, range);
            speedReadout.textContent = `${step} / ${EFFECT_SPEED_STEPS}`;
            this.queuePreview();
          }
        });
        rows.push(row(t3("editor_speed", this.hass), wrap, speedReadout));
      }
      if (kind === "saved" && this.scene) {
        const savedScene = this.scene;
        rows.push(
          mk(
            "div",
            {},
            textButton(t3("editor_update_current_lights", this.hass), () => {
              void this.send({
                type: `${DOMAIN}/save_captured_scene`,
                zone_id: this.zid,
                scene_key: savedScene.key,
                name: f3.name.trim() || savedScene.name,
                replace: true,
                ...this._excludedLightsPayload()
              });
            })
          )
        );
      }
      if (kind === "smart") this._renderSlots(rows, select);
      this._formEl.replaceChildren(...rows);
      this.sync();
    }
    _preparedSlots() {
      const { f: f3 } = this;
      const slots = sortSmartSlots(f3.slots.map(normalizeSmartSlot));
      const gap = smartFixedMinGapSeconds(slots);
      return { slots, transition: gap == null ? f3.transition : Math.min(f3.transition, Math.max(0, gap - 1)) };
    }
    _renderSlots(rows, select) {
      const { slots } = this.f;
      sortSmartSlots(slots);
      const fmtTransition = (sec) => {
        if (sec <= 0) return t3("editor_instant", this.hass);
        if (sec < 60) return t3("editor_sec", this.hass, { n: sec });
        const m3 = sec / 60;
        return t3("editor_min", this.hass, { n: Number.isInteger(m3) ? m3 : m3.toFixed(1) });
      };
      const computeMax = () => {
        const gap = smartFixedMinGapSeconds(slots);
        return gap == null ? 1800 : Math.min(1800, Math.max(0, gap - 1));
      };
      let maxSec = computeMax();
      this.f.transition = Math.max(0, Math.min(maxSec, Math.round(Number(this.f.transition) || 0)));
      const tReadout = mk("span", { className: "val-lbl", textContent: fmtTransition(this.f.transition) });
      const {
        wrap: tWrap,
        input: tSlider,
        sync: tSync
      } = makeRangeSlider({
        min: 0,
        max: maxSec,
        step: maxSec >= 60 ? 5 : 1,
        value: this.f.transition,
        ariaLabel: t3("editor_transition_duration", this.hass),
        disabled: maxSec === 0,
        onInput: (raw) => {
          const v2 = Math.max(0, Math.min(maxSec, Math.round(raw || 0)));
          this.f.transition = v2;
          tReadout.textContent = fmtTransition(v2);
        }
      });
      const syncTransitionBounds = () => {
        maxSec = computeMax();
        this.f.transition = Math.max(0, Math.min(maxSec, Math.round(Number(this.f.transition) || 0)));
        tSlider.max = String(maxSec);
        tSlider.step = String(maxSec >= 60 ? 5 : 1);
        tSlider.disabled = maxSec === 0;
        tSlider.value = String(this.f.transition);
        tSync(this.f.transition, 0, maxSec, maxSec === 0);
        tReadout.textContent = fmtTransition(this.f.transition);
      };
      rows.push(mk("label", { className: "r" }, mk("span", { textContent: t3("editor_transition", this.hass) }), tWrap, tReadout));
      rows.push(mk("div", { className: "r" }, mk("span", { textContent: t3("editor_times", this.hass) })));
      const slotsWrap = mk("div", { className: "slots" });
      const rowEntries = [];
      const syncSlotOrder = (syncDom = false, movedEl = null) => {
        sortSmartSlots(slots);
        rowEntries.sort((a3, b3) => slots.indexOf(a3.slot) - slots.indexOf(b3.slot));
        if (syncDom && slotsWrap.insertBefore) {
          const place = (idx) => {
            const { el } = rowEntries[idx];
            const expectedNext = rowEntries[idx + 1]?.el ?? null;
            if (el.nextSibling !== expectedNext) slotsWrap.insertBefore(el, expectedNext);
          };
          if (movedEl) {
            const movedIdx = rowEntries.findIndex((r5) => r5.el === movedEl);
            if (movedIdx >= 0) place(movedIdx);
          }
          for (let i7 = rowEntries.length - 1; i7 >= 0; i7--) place(i7);
          for (const { el } of rowEntries) {
            if (el.style) el.style.order = "";
          }
        } else {
          rowEntries.forEach(({ el }, idx) => {
            if (el.style) el.style.order = String(idx);
          });
        }
      };
      slots.forEach((slot) => {
        const items = this.options.some(([key]) => key === slot.scene_key) ? this.options : [...this.options, [slot.scene_key, slot.scene_key]];
        const when = select(
          [
            ["time", t3("editor_clock", this.hass)],
            ["sunrise", t3("editor_sunrise", this.hass)],
            ["sunset", t3("editor_sunset", this.hass)]
          ],
          slot.kind,
          (nextKind) => {
            const idx = slots.indexOf(slot);
            if (idx < 0) return;
            const base = {
              ...slot.kind === "time" ? { hour: slot.hour, minute: slot.minute } : { offset_minutes: slot.offset_minutes },
              hour: slot.kind === "time" ? slot.hour : 12,
              scene_key: slot.scene_key,
              kind: nextKind
            };
            slots[idx] = normalizeSmartSlot(base);
            this.renderForm();
          }
        );
        const onTime = (e5) => {
          if (slot.kind !== "time") return;
          const t6 = parseSlotTime(e5.target.value);
          if (t6 && (t6.hour !== slot.hour || t6.minute !== slot.minute)) {
            slot.hour = t6.hour;
            slot.minute = t6.minute;
            syncTransitionBounds();
            syncSlotOrder();
          }
        };
        const commitOffset = (e5) => {
          if (slot.kind === "time") return;
          const inputEl = e5.target;
          const raw = String(inputEl.value ?? "").trim();
          const num = raw === "" ? 0 : Number(raw);
          const next = Number.isFinite(num) ? Math.max(-720, Math.min(720, Math.trunc(num))) : slot.offset_minutes;
          inputEl.value = String(next);
          if (next !== slot.offset_minutes) {
            slot.offset_minutes = next;
            syncSlotOrder();
          }
        };
        const timeLabel = t3("editor_time", this.hass);
        const offsetLabel = t3("editor_offset_minutes", this.hass);
        const at = slot.kind === "time" ? [
          (() => {
            const inp = mk("input", {
              type: "time",
              value: formatSlotTime(slot.hour, slot.minute),
              ariaLabel: timeLabel,
              oninput: onTime,
              onchange: onTime,
              onblur: (e5) => {
                const inputEl = e5.target;
                if (!parseSlotTime(inputEl.value)) inputEl.value = formatSlotTime(slot.hour, slot.minute);
              }
            });
            inp.setAttribute("aria-label", timeLabel);
            return inp;
          })()
        ] : [
          (() => {
            const inp = mk("input", {
              type: "number",
              step: "5",
              min: "-720",
              max: "720",
              value: String(slot.offset_minutes),
              ariaLabel: offsetLabel,
              oninput: (e5) => {
                const raw = String(e5.target.value ?? "").trim();
                if (raw === "") return;
                const num = Number(raw);
                if (!Number.isFinite(num)) return;
                const next = Math.max(-720, Math.min(720, Math.trunc(num)));
                if (next !== slot.offset_minutes) {
                  slot.offset_minutes = next;
                  syncSlotOrder();
                }
              },
              onchange: commitOffset,
              onblur: commitOffset
            });
            inp.setAttribute("aria-label", offsetLabel);
            return inp;
          })(),
          mk("span", { textContent: t3("editor_min_unit", this.hass) })
        ];
        const removeTimeLabel = t3("editor_remove_time", this.hass);
        const removeBtn = slots.length > 2 ? [
          (() => {
            const btn = mk("button", {
              type: "button",
              title: removeTimeLabel,
              ariaLabel: removeTimeLabel,
              innerHTML: `<ha-icon icon="mdi:close"></ha-icon>`,
              onclick: () => {
                const idx = slots.indexOf(slot);
                if (idx >= 0) slots.splice(idx, 1);
                this.renderForm();
              }
            });
            btn.setAttribute("aria-label", removeTimeLabel);
            return btn;
          })()
        ] : [];
        const rowEl = mk(
          "div",
          { className: "slot" },
          when,
          ...at,
          select(items, slot.scene_key, (key) => {
            slot.scene_key = key;
          }, "sc"),
          ...removeBtn
        );
        rowEl.addEventListener("focusout", (e5) => {
          const related = e5.relatedTarget;
          if (!related || rowEl.contains?.(related)) return;
          syncSlotOrder(true, rowEl);
        });
        rowEntries.push({ slot, el: rowEl });
        slotsWrap.append(rowEl);
      });
      rows.push(slotsWrap);
      if (slots.length < 24) {
        rows.push(
          mk(
            "div",
            {},
            textButton(t3("editor_add_time", this.hass), () => {
              const used = new Set(slots.filter((s4) => isValidFixedSlotTime(s4)).map((s4) => s4.hour));
              let hour = 12;
              while (used.has(hour) && used.size < 24) hour = (hour + 1) % 24;
              const newSlot = { kind: "time", scene_key: this.options[0]?.[0] ?? "relax", hour, minute: 0 };
              slots.push(newSlot);
              this.renderForm();
            })
          )
        );
      }
    }
    save() {
      const { f: f3, kind, scene: s4, zid, mode } = this;
      const name = f3.name.trim();
      const common = { zone_id: zid, name };
      if (s4 && isBuiltinScene(s4) && (mode === "add" || mode === "edit")) {
        const msg = {
          type: `${DOMAIN}/save_zone_scene`,
          zone_id: zid,
          scene_key: s4.key,
          scope: this.scope,
          ...this.scope === "global" ? {} : { name },
          ...this._excludedLightsPayload()
        };
        if (kind === "static" || kind === "dynamic") {
          msg.colors = f3.colours.map(cloneColourStop);
          msg.color_temperature = cloneColorTemp(this.ct);
          msg.speed = kind === "static" ? DEFAULT_SPEED : f3.speed;
          void this.send(msg, true);
          return;
        }
        if (kind === "effect") {
          const live = activeZoneScene(this.hass, zid, this.selectEntityId)?.key === s4.key;
          const apply = mode === "edit" && this.hasLights && live && !this.previewed;
          Object.assign(msg, {
            speed: f3.speed,
            brightness: f3.bri,
            ...this.colourPayload(),
            ...mode === "edit" ? { apply } : {}
          });
          void this.send(msg, !apply);
          return;
        }
        if (kind === "smart") {
          Object.assign(msg, this._preparedSlots());
          void this.send(msg, false);
          return;
        }
      }
      const addToZone = mode === "add" && s4?.source === "custom";
      if (addToZone && s4 && this._stateSignature() === this._initialSig) {
        const nextKeys = [.../* @__PURE__ */ new Set([...roomSceneKeys(zid), s4.key])];
        void this.send({ type: `${DOMAIN}/set_zone_scenes`, zone_id: zid, scenes: nextKeys }, kind !== "smart", s4.key);
        return;
      }
      const addFlag = addToZone ? { add_to_zone: true } : {};
      const excludedFlag = this._excludedLightsPayload();
      if (kind === "static" || kind === "dynamic") {
        void this.send(
          {
            type: `${DOMAIN}/save_palette`,
            ...common,
            colors: f3.colours.map(cloneColourStop),
            color_temperature: cloneColorTemp(this.ct),
            speed: kind === "static" ? DEFAULT_SPEED : f3.speed,
            ...this.own && s4 ? { palette_id: s4.key } : {},
            ...addFlag,
            ...excludedFlag
          },
          true
        );
        return;
      }
      if (kind === "smart") {
        const { slots, transition } = this._preparedSlots();
        void this.send({
          type: `${DOMAIN}/save_smart_scene`,
          ...common,
          slots,
          transition,
          ...this.own && s4 ? { scene_key: s4.key } : {},
          ...addFlag,
          ...excludedFlag
        });
        return;
      }
      if (kind === "saved") {
        void this.send({
          type: `${DOMAIN}/save_captured_scene`,
          ...common,
          ...s4 ? { scene_key: s4.key } : {},
          ...excludedFlag
        });
        return;
      }
      const liveCustomEdit = mode === "edit" && !this.previewed && activeZoneScene(this.hass, zid, this.selectEntityId)?.key === s4?.key;
      void this.send(
        {
          type: `${DOMAIN}/save_custom_effect`,
          ...common,
          ...s4 ? { effect_key: s4.key } : {},
          base: f3.base,
          brightness: f3.bri,
          speed: f3.speed,
          ...this.colourPayload(),
          ...addFlag,
          ...excludedFlag
        },
        !liveCustomEdit
      );
    }
    async resetOverride() {
      const s4 = this.scene;
      if (!s4) return;
      const isGlobal = this.scope === "global";
      const name = isGlobal ? this.defaultName : s4.name || s4.key;
      const question = isGlobal ? t3("editor_reset_all_rooms_confirm", this.hass, { name }) : s4.global_customized ? t3("editor_reset_to_global_confirm", this.hass, { name }) : t3("editor_reset_room_confirm", this.hass, { name });
      if (!await confirmAction(question, t3("common_reset", this.hass), { lang: this.hass })) return;
      const live = activeZoneScene(this.hass, this.zid, this.selectEntityId)?.key === s4.key;
      const msg = {
        type: `${DOMAIN}/save_zone_scene`,
        zone_id: this.zid,
        scene_key: s4.key,
        scope: this.scope,
        reset: true,
        ...this.kind === "effect" ? { apply: this.hasLights && live && !this.previewed } : {}
      };
      void this.send(msg, live && this.kind !== "smart" && !(this.kind === "effect" && !this.previewed));
    }
    async removeScene() {
      const s4 = this.scene;
      if (!s4) return;
      const name = s4.name || s4.key;
      const question = t3(s4.kind === "saved" ? "editor_delete_confirm" : "editor_delete_all_rooms_confirm", this.hass, { name });
      if (!await confirmAction(question, t3("common_delete", this.hass), { lang: this.hass })) return;
      if (s4.kind === "saved") {
        void this.send({ type: `${DOMAIN}/delete_captured_scene`, zone_id: this.zid, scene_key: s4.key });
      } else if (s4.kind === "smart") {
        void this.send({ type: `${DOMAIN}/delete_smart_scene`, zone_id: this.zid, scene_key: s4.key });
      } else if (s4.kind === "effect") {
        void this.send({ type: `${DOMAIN}/delete_custom_effect`, zone_id: this.zid, effect_key: s4.key });
      } else {
        void this.send({ type: `${DOMAIN}/delete_palette`, zone_id: this.zid, palette_id: s4.key });
      }
    }
    // Sends one command. On a failure the editor stays open and the message goes to a toast.
    async send(msg, startScene = false, explicitKey = null) {
      if (this.busy) return;
      this.busy = true;
      if (this.timer !== null) {
        clearTimeout(this.timer);
        this.timer = null;
      }
      this.sync();
      try {
        const res = await this.hass.callWS(msg);
        if (startScene && this.hasLights) {
          if (this.previewed) await this.endPreview(false);
          const targetKey = explicitKey ?? res?.scene_key ?? res?.palette_id ?? res?.effect_key ?? this.scene?.key;
          if (targetKey) await this.start(targetKey, msg.name ?? this.f.name.trim());
        }
        this._savedOrDeleted = true;
        this.sheet?.close();
      } catch (err) {
        toast(errorText(err, this.hass));
        this.busy = false;
        this.sync();
      }
    }
    // After saving or adding a scene, start it deterministically on the room's lights.
    async start(key, name) {
      const entityId = (await waitForZoneScene(this.zid, key, 1500))?.scene_entity_id;
      try {
        if (entityId) await this.hass.callService("scene", "turn_on", {}, { entity_id: entityId });
        else if (this.selectEntityId) {
          await this.hass.callService("select", "select_option", { option: name }, { entity_id: this.selectEntityId });
        }
      } catch (err) {
        toast(errorText(err, this.hass));
      }
    }
  };
  if (typeof customElements !== "undefined" && !customElements.get("scenic-zha-scene-editor")) {
    customElements.define("scenic-zha-scene-editor", ScenicZhaSceneEditor);
  }
  async function openSceneEditor(hass, room, { scene = null, kind = null, back = null, mode = null, library = null, onSheet = null, isAlive = null } = {}) {
    if (typeof customElements !== "undefined" && !customElements.get("scenic-zha-scene-editor")) {
      customElements.define("scenic-zha-scene-editor", ScenicZhaSceneEditor);
    }
    const editor = document.createElement("scenic-zha-scene-editor");
    editor.configure(hass, room, scene, kind, back, { mode, library, onSheet, isAlive });
    if (!await editor.prepare()) return null;
    const delBtn = editor.mode !== "new" && editor.own ? textButton(t3("common_delete", hass), () => {
      void editor.removeScene();
    }, "var(--error-color, #db4437)") : null;
    if (delBtn) delBtn.style.marginRight = "auto";
    const resetBtn = editor._hasAnyOverride ? textButton("", () => {
      void editor.resetOverride();
    }, "var(--error-color, #db4437)") : null;
    if (resetBtn) resetBtn.style.marginRight = "auto";
    const cancelBtn = textButton(t3("common_cancel", hass), async () => {
      if (editor.busy) return;
      if (editor._isDirty() && !await confirmAction(t3("editor_discard_confirm", hass), t3("common_discard", hass), { lang: hass })) return;
      editor._cancelledViaBtn = true;
      editor.sheet?.close();
      editor.back?.();
    });
    const saveBtn = textButton(editor.saveLabel, () => {
      editor.save();
    });
    const buttons = [delBtn, resetBtn, cancelBtn, saveBtn].filter((btn) => Boolean(btn));
    const footer = sheetFooter(buttons);
    editor.bindFooter({ buttons, saveBtn, resetBtn });
    const beforeClose = async () => {
      if (editor.busy) return false;
      if (editor._isDirty()) return confirmAction(t3("editor_discard_confirm", hass), t3("common_discard", hass), { lang: hass });
      return true;
    };
    const sheet = openSheet({ title: editor.sheetTitle, body: editor, footer, wide: true, beforeClose });
    editor.sheet = sheet;
    onSheet?.(sheet);
    sheet.addEventListener("close", () => {
      void editor.endPreview(true);
      if (!editor._savedOrDeleted && !editor._cancelledViaBtn && sheet._dismissedByUser) editor.back?.();
    });
    editor.queuePreview();
    return sheet;
  }

  // frontend/src/add-scene.ts
  var ScenicZhaAddScene = class extends i4 {
    static properties = {
      view: { state: true },
      chip: { state: true },
      subChip: { state: true },
      effectChip: { state: true },
      searchOpen: { state: true }
    };
    static styles = [
      CHIP_CSS,
      SNAV_CSS,
      i`
      :host { display: block; }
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
      @media (prefers-reduced-motion: reduce) { .hub-card, .row, .ic-btn, .sbtn { transition: none !important; } }
    `
    ];
    hass;
    room;
    zid;
    initial;
    rootView;
    query;
    onSheet;
    isAlive;
    libRes;
    scenes;
    paletteCategories;
    effectCategories;
    sheet;
    closed;
    lastHubKey;
    galleryCarousels;
    searchTimer;
    initialScrollTop;
    _cardCache;
    _galRo;
    _els;
    constructor() {
      super();
      this.view = "hub";
      this.chip = "all";
      this.subChip = "all";
      this.effectChip = "all";
      this.searchOpen = false;
      this.room = { zone_id: "", name: "" };
      this.zid = "";
      this.initial = /* @__PURE__ */ new Set();
      this.rootView = "hub";
      this.query = "";
      this.onSheet = null;
      this.isAlive = null;
      this.libRes = null;
      this.scenes = null;
      this.paletteCategories = [];
      this.effectCategories = [];
      this.sheet = null;
      this.closed = false;
      this.lastHubKey = "gallery";
      this.galleryCarousels = [];
      this.searchTimer = null;
      this.initialScrollTop = 0;
      this._cardCache = /* @__PURE__ */ new Map();
      this._galRo = null;
      this._els = null;
    }
    configure(hass, room, initialState = {}) {
      this.hass = hass;
      this.room = room;
      this.zid = String(room.zone_id);
      this.initial = new Set((shared.data?.zone_scenes?.[this.zid] ?? []).map((s4) => s4.key));
      this.view = initialState.view ?? "hub";
      this.chip = initialState.chip ?? "all";
      this.subChip = initialState.subChip ?? "all";
      this.effectChip = initialState.effectChip ?? "all";
      this.query = initialState.query ?? "";
      this.searchOpen = Boolean(initialState.searchOpen) || Boolean(String(this.query).trim());
      this.onSheet = initialState.onSheet ?? null;
      this.isAlive = initialState.isAlive ?? null;
      this.rootView = initialState.rootView || this.view;
      this.libRes = initialState.libRes ?? null;
      this.scenes = Array.isArray(this.libRes?.scenes) ? this.libRes.scenes : null;
      this.paletteCategories = Array.isArray(this.libRes?.palette_categories) ? this.libRes.palette_categories : [];
      this.effectCategories = Array.isArray(this.libRes?.effect_categories) ? this.libRes.effect_categories : [];
      this.initialScrollTop = Number(initialState.scrollTop) || 0;
    }
    viewTitle() {
      return this.view === "gallery" ? t3("add_scene_gallery", this.hass) : this.view === "effects" ? t3("add_scene_effects", this.hass) : t3("add_scene_title", this.hass);
    }
    onLibraryLoaded(res) {
      if (this.closed) return;
      this.libRes = res;
      this.scenes = Array.isArray(res?.scenes) ? res.scenes : [];
      this._cardCache.clear();
      this.paletteCategories = Array.isArray(res?.palette_categories) ? res.palette_categories : [];
      this.effectCategories = Array.isArray(res?.effect_categories) ? res.effect_categories : [];
      if (!this._els) return;
      if (this.view === "gallery") this.renderGallery();
      else if (this.view === "effects") this.renderEffects();
    }
    markClosed() {
      this.closed = true;
      if (this.searchTimer !== null) {
        clearTimeout(this.searchTimer);
        this.searchTimer = null;
      }
      this._galRo?.disconnect();
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      if (this.searchTimer !== null) {
        clearTimeout(this.searchTimer);
        this.searchTimer = null;
      }
      this._galRo?.disconnect();
    }
    render() {
      return b2`
      <div class="sheet-wrap">
        <div class="topbar">
          <button
            type="button"
            class="ic-btn back-btn"
            aria-label=${t3("common_back", this.hass)}
            ?hidden=${this.view === this.rootView}
            @click=${this._onBackClick}
          >
            <ha-icon icon="mdi:arrow-left"></ha-icon>
          </button>
          <span class="spacer"></span>
          <button
            type="button"
            class="ic-btn search-btn"
            aria-label=${t3("common_search", this.hass)}
            ?hidden=${this.view !== "gallery"}
            @click=${this._onSearchToggle}
          >
            <ha-icon icon="mdi:magnify"></ha-icon>
          </button>
          <button type="button" class="ic-btn close-btn" aria-label=${t3("common_close", this.hass)} @click=${this._onCloseClick}>
            <ha-icon icon="mdi:close"></ha-icon>
          </button>
        </div>
        <div class="view-hub" ?hidden=${this.view !== "hub"}>
          <div class="hero">
            <h2 class="hero-title">${t3("add_scene_title", this.hass)}</h2>
            <p class="hero-sub"></p>
          </div>
          <div class="hub-grid"></div>
        </div>
        <div class="view-gallery" ?hidden=${this.view !== "gallery"}>
          <div class="hero"><h2 class="hero-title">${t3("add_scene_gallery", this.hass)}</h2></div>
          <div class="q">
            <input
              type="search"
              placeholder=${t3("add_scene_search_placeholder", this.hass)}
              aria-label=${t3("common_search", this.hass)}
              autocomplete="off"
              @input=${this._onSearchInput}
            />
          </div>
          <div class="chips gal-chips"></div>
          <div class="chips subchips gal-subchips" hidden></div>
          <div class="gal gal-content"></div>
        </div>
        <div class="view-effects" ?hidden=${this.view !== "effects"}>
          <div class="hero">
            <h2 class="hero-title">${t3("add_scene_effects", this.hass)}</h2>
            <p class="hero-sub">${t3("add_scene_effects_sub", this.hass)}</p>
          </div>
          <div class="chips fx-chips" hidden></div>
          <div class="gal fx-content"></div>
        </div>
      </div>
    `;
    }
    firstUpdated() {
      const $2 = (sel) => this.renderRoot.querySelector(sel);
      const els = {
        backBtn: $2(".back-btn"),
        searchBtn: $2(".search-btn"),
        closeBtn: $2(".close-btn"),
        hubView: $2(".view-hub"),
        hubSub: $2(".view-hub .hero-sub"),
        hubGrid: $2(".hub-grid"),
        galView: $2(".view-gallery"),
        qWrap: $2(".q"),
        input: $2(".q input"),
        galChips: $2(".gal-chips"),
        galSubChips: $2(".gal-subchips"),
        galContent: $2(".gal-content"),
        fxView: $2(".view-effects"),
        fxChips: $2(".fx-chips"),
        fxContent: $2(".fx-content")
      };
      this._els = els;
      els.hubSub.textContent = t3("add_scene_subtitle", this.hass, { room: this.room.name });
      els.input.value = this.query;
      freeScroll(els.galChips);
      freeScroll(els.galSubChips);
      freeScroll(els.fxChips);
      for (const [key, label] of [
        ["all", t3("add_scene_chip_all", this.hass)],
        ["smart", t3("add_scene_chip_24hr", this.hass)],
        ["static", t3("add_scene_chip_static", this.hass)],
        ["dynamic", t3("add_scene_chip_dynamic", this.hass)]
      ]) {
        els.galChips.append(
          chipButton(
            label,
            () => {
              this.chip = key;
              this.subChip = "all";
              this.renderGallery();
            },
            { data: { chip: key } }
          )
        );
      }
      this._galRo = typeof ResizeObserver === "function" ? new ResizeObserver(() => this.galleryCarousels.forEach((s4) => s4._syncScrollNav?.())) : null;
      this._galRo?.observe(els.galContent);
      this.setView(this.view);
      if (this.initialScrollTop > 0 && this.parentElement) {
        this.parentElement.scrollTop = this.initialScrollTop;
        if (typeof requestAnimationFrame === "function") {
          requestAnimationFrame(() => {
            if (!this.closed && this.parentElement) this.parentElement.scrollTop = this.initialScrollTop;
          });
        }
      }
    }
    _onBackClick = () => {
      this.setView("hub", { moveFocus: true });
    };
    _onCloseClick = () => {
      this.sheet?.close();
    };
    _onSearchToggle = () => {
      if (!this._els) return;
      const { qWrap, input, searchBtn } = this._els;
      if (qWrap.hidden) {
        this.searchOpen = true;
        if (!input.value.trim()) {
          qWrap.hidden = false;
          searchBtn.setAttribute("aria-pressed", "true");
        } else {
          this.renderGallery();
        }
        input.focus();
      } else {
        const hadQuery = Boolean(input.value.trim());
        this.searchOpen = false;
        input.value = "";
        if (this.searchTimer !== null) {
          clearTimeout(this.searchTimer);
          this.searchTimer = null;
        }
        if (hadQuery) {
          this.renderGallery();
        } else {
          qWrap.hidden = true;
          searchBtn.setAttribute("aria-pressed", "false");
        }
      }
    };
    _onSearchInput = () => {
      if (this.searchTimer !== null) clearTimeout(this.searchTimer);
      this.searchTimer = setTimeout(() => {
        this.searchTimer = null;
        this.renderGallery();
      }, 120);
    };
    _buildSceneByKey() {
      const map = /* @__PURE__ */ new Map();
      for (const sc of [...this.scenes || [], ...shared.data?.zone_scenes?.[this.zid] || []]) {
        if (sc?.key) map.set(sc.key, sc);
      }
      return map;
    }
    _openNewEditor(kind, backState) {
      const nextBack = { rootView: this.rootView, ...backState, onSheet: this.onSheet, isAlive: this.isAlive };
      this.sheet?.close();
      void openSceneEditor(this.hass, this.room, {
        kind,
        mode: "new",
        library: this.libRes,
        onSheet: this.onSheet,
        isAlive: this.isAlive,
        back: () => addSceneSheet(this.hass, this.room, nextBack)
      });
    }
    _makeHubCard(label, visual, onClick) {
      const btn = mk("button", { type: "button", className: "hub-card" }, visual, mk("span", { textContent: label }));
      btn.addEventListener("click", onClick);
      return btn;
    }
    renderHub() {
      if (!this._els) return;
      const trio = makeTrioDiscs("div");
      const fxBadge = mk("span", { className: "fx-badge" }, haIcon("mdi:shimmer"));
      const galleryCard = this._makeHubCard(t3("add_scene_gallery", this.hass), trio, () => this.setView("gallery", { moveFocus: true }));
      galleryCard.dataset.hub = "gallery";
      const effectsCard = this._makeHubCard(t3("add_scene_effects", this.hass), fxBadge, () => this.setView("effects", { moveFocus: true }));
      effectsCard.dataset.hub = "effects";
      this._els.hubGrid.replaceChildren(
        galleryCard,
        effectsCard,
        this._makeHubCard(
          t3("add_scene_new_dynamic", this.hass),
          haIcon("mdi:animation-outline"),
          () => this._openNewEditor("dynamic", { view: "hub", rootView: this.rootView, libRes: this.libRes })
        ),
        this._makeHubCard(
          t3("add_scene_new_static", this.hass),
          haIcon("mdi:pencil"),
          () => this._openNewEditor("static", { view: "hub", rootView: this.rootView, libRes: this.libRes })
        ),
        this._makeHubCard(
          t3("add_scene_new_effect", this.hass),
          haIcon("mdi:auto-fix"),
          () => this._openNewEditor("effect", { view: "hub", rootView: this.rootView, libRes: this.libRes })
        ),
        this._makeHubCard(
          t3("add_scene_new_24hr", this.hass),
          haIcon("mdi:sun-clock"),
          () => this._openNewEditor("smart", { view: "hub", rootView: this.rootView, libRes: this.libRes })
        ),
        this._makeHubCard(
          t3("add_scene_save_current", this.hass),
          haIcon("mdi:camera-outline"),
          () => this._openNewEditor("saved", { view: "hub", rootView: this.rootView, libRes: this.libRes })
        )
      );
    }
    _currentBackState() {
      return {
        view: this.view,
        rootView: this.rootView,
        chip: this.chip,
        subChip: this.subChip,
        effectChip: this.effectChip,
        query: this._els?.input.value ?? this.query,
        searchOpen: this.searchOpen,
        libRes: this.libRes,
        scrollTop: this.parentElement?.scrollTop || 0
      };
    }
    _makeSceneCard(scene, { showPresets = false, sceneByKey = null } = {}) {
      const row = mk("button", { type: "button", className: "row" });
      row.dataset.key = scene.key;
      const imgUrl = sceneImageUrl(scene);
      const icon = sceneIcon(scene);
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
        img.addEventListener(
          "error",
          () => {
            img.remove();
            row.classList.remove("has-photo");
            if (!row.querySelector(".card-med")) {
              const ic = haIcon(icon);
              ic.className = "card-ic";
              row.insertBefore(mk("span", { className: "card-med" }, ic), row.querySelector(".lbl"));
            }
          },
          { once: true }
        );
        img.src = imgUrl;
        row.prepend(img);
      } else {
        row.innerHTML = `<span class="card-scrim"></span><span class="card-med"><ha-icon class="card-ic"></ha-icon></span><span class="lbl"></span>`;
        row.querySelector(".card-ic")?.setAttribute("icon", icon);
        if (scene.kind === "smart" && sceneByKey) {
          const stops = smartCardSlotStops(scene, sceneByKey);
          if (stops.length >= 2) {
            row.classList.add("has-strips");
            const strips = mk(
              "span",
              { className: "smart-strips" },
              ...stops.map((stop) => {
                const pane = mk("span");
                pane.style.background = `${sceneLook(stop.colours, { bri: stop.bri })["--wash"]}, var(--ha-card-background, var(--card-background-color, #fff))`;
                return pane;
              })
            );
            row.prepend(strips);
          }
        }
      }
      if (scene.kind === "smart") row.append(mk("span", { className: "badge-24h", textContent: t3("add_scene_badge_24h", this.hass) }));
      if (showPresets && scene.kind === "effect" && Array.isArray(scene.presets) && scene.presets.length > 1) {
        row.append(
          mk(
            "span",
            { className: "fx-dots" },
            ...scene.presets.slice(0, 4).map((p4) => {
              const dot = mk("span", { className: "fx-dot" });
              dot.style.background = `rgb(${rawEffectChip(p4).join(", ")})`;
              return dot;
            })
          )
        );
      }
      const lbl = row.querySelector(".lbl");
      if (lbl) lbl.textContent = scene.name || scene.key;
      for (const [name, value] of Object.entries(
        sceneLook(sceneColours(scene), { raw: scene.kind === "effect", bri: sceneBri(scene) })
      )) {
        row.style.setProperty(name, value);
      }
      row.addEventListener("click", () => {
        const savedState = { ...this._currentBackState(), onSheet: this.onSheet, isAlive: this.isAlive };
        this.sheet?.close();
        void openSceneEditor(this.hass, this.room, {
          scene,
          mode: "add",
          library: this.libRes,
          onSheet: this.onSheet,
          isAlive: this.isAlive,
          back: () => addSceneSheet(this.hass, this.room, savedState)
        });
      });
      return row;
    }
    _getSceneCard(scene, opts = {}, used = null) {
      const baseKey = `${scene.key}:${opts.showPresets ? 1 : 0}`;
      let cacheKey = baseKey;
      if (used) {
        let n5 = 0;
        while (used.has(cacheKey)) cacheKey = `${baseKey}#${++n5}`;
        used.add(cacheKey);
      }
      let row = this._cardCache.get(cacheKey);
      if (!row) {
        row = this._makeSceneCard(scene, opts);
        this._cardCache.set(cacheKey, row);
      }
      return row;
    }
    _subChipLabel(key, fallback) {
      if (key === "all") return t3("common_all", this.hass);
      if (key === "__custom__") return t3("common_custom", this.hass);
      return fallback;
    }
    _sectionTitle(key, fallback) {
      if (key === "smart" || key === "all_day") return t3("lib_all_day_scenes", this.hass);
      if (key === "custom_smart") return t3("lib_custom_24hr", this.hass);
      if (key === "defaults") return t3("lib_defaults", this.hass);
      if (key === "custom_static") return t3("lib_custom_static", this.hass);
      if (key === "custom_dynamic" || key === "custom" || key === "__custom__") return t3("common_custom", this.hass);
      if (key === "__other__") return t3("add_scene_effects", this.hass);
      return fallback;
    }
    renderGallery() {
      if (!this._els) return;
      const { input, qWrap, searchBtn, galSubChips, galChips, galContent } = this._els;
      const q = input.value.trim().toLowerCase();
      qWrap.hidden = !(this.searchOpen || q);
      searchBtn.setAttribute("aria-pressed", String(!qWrap.hidden));
      const available = this.scenes ? groupLibraryScenes(this.scenes, this.initial).filter((s4) => s4.kind !== "effect") : [];
      const sceneByKey = this.scenes ? this._buildSceneByKey() : null;
      const subItems = subCategoriesForSplit(this.chip, available, this.paletteCategories);
      if (this.subChip !== "all" && !subItems.some(([k2]) => k2 === this.subChip)) this.subChip = "all";
      galSubChips.hidden = this.chip !== "dynamic" || subItems.length <= 1;
      galSubChips.replaceChildren(
        ...subItems.map(
          ([key, label]) => chipButton(
            this._subChipLabel(key, label),
            () => {
              this.subChip = key;
              this.renderGallery();
            },
            { pressed: key === this.subChip, data: { subchip: key } }
          )
        )
      );
      galChips.querySelectorAll(".chip").forEach((el) => {
        el.setAttribute("aria-pressed", String(el.dataset.chip === this.chip));
      });
      const used = /* @__PURE__ */ new Set();
      const flatMode = Boolean(q) || this.chip === "dynamic" && this.subChip !== "all";
      if (flatMode) {
        this.galleryCarousels = [];
        const found = available.filter(
          (s4) => (this.chip === "all" || librarySceneSplit(s4) === this.chip) && matchesSubCategory(s4, this.chip, this.subChip) && matchesLibrarySearch(s4, q)
        );
        if (!this.scenes) {
          galContent.replaceChildren();
          return;
        }
        if (!found.length) {
          galContent.replaceChildren(mk("div", { className: "empty", textContent: t3("add_scene_no_matching_scenes", this.hass) }));
          return;
        }
        galContent.replaceChildren(
          mk("div", { className: "grid-2" }, ...found.map((s4) => this._getSceneCard(s4, { sceneByKey }, used)))
        );
        return;
      }
      const sections = buildGallerySections(available, this.paletteCategories, { chip: this.chip });
      if (!this.scenes) {
        this.galleryCarousels = [];
        galContent.replaceChildren();
        return;
      }
      if (!sections.length) {
        this.galleryCarousels = [];
        galContent.replaceChildren(mk("div", { className: "empty", textContent: t3("add_scene_no_matching_scenes", this.hass) }));
        return;
      }
      const carousels = [];
      galContent.replaceChildren(
        ...sections.map((section) => {
          const cards = section.scenes.map((s4) => this._getSceneCard(s4, { sceneByKey }, used));
          const { wrap, strip } = gallerySection(this._sectionTitle(section.key, section.title), cards, {
            carousel: section.carousel,
            lang: this.hass
          });
          if (strip) carousels.push(strip);
          return wrap;
        })
      );
      this.galleryCarousels = carousels;
      if (carousels.length && typeof requestAnimationFrame === "function") {
        requestAnimationFrame(() => carousels.forEach((s4) => s4._syncScrollNav?.()));
      }
    }
    renderEffects() {
      if (!this._els) return;
      const { fxChips, fxContent } = this._els;
      const available = this.scenes ? groupLibraryScenes(this.scenes, this.initial).filter((s4) => s4.kind === "effect") : [];
      const subItems = subCategoriesForSplit("effect", available, this.paletteCategories, this.effectCategories);
      if (this.effectChip !== "all" && !subItems.some(([k2]) => k2 === this.effectChip)) this.effectChip = "all";
      fxChips.hidden = subItems.length <= 1;
      fxChips.replaceChildren(
        ...subItems.map(
          ([key, label]) => chipButton(
            this._subChipLabel(key, label),
            () => {
              this.effectChip = key;
              this.renderEffects();
            },
            { pressed: key === this.effectChip, data: { fxchip: key } }
          )
        )
      );
      const allSections = buildEffectSections(available, this.effectCategories);
      const filtered = this.effectChip === "all" ? allSections : allSections.filter((sec) => sec.key === this.effectChip);
      const used = /* @__PURE__ */ new Set();
      const nodes = [];
      if (this.scenes && !filtered.length) {
        nodes.push(
          mk("div", {
            className: "empty",
            textContent: t3(available.length ? "add_scene_no_matching_effects" : "add_scene_all_effects_in_room", this.hass)
          })
        );
      } else {
        for (const section of filtered) {
          const cards = section.scenes.map((s4) => this._getSceneCard(s4, { showPresets: true }, used));
          nodes.push(gallerySection(this._sectionTitle(section.key, section.title), cards, { lang: this.hass }).wrap);
        }
      }
      const newFxBtn = this._makeHubCard(
        t3("add_scene_new_effect", this.hass),
        haIcon("mdi:auto-fix"),
        () => this._openNewEditor("effect", {
          view: "effects",
          rootView: this.rootView,
          effectChip: this.effectChip,
          libRes: this.libRes,
          scrollTop: this.parentElement?.scrollTop || 0
        })
      );
      newFxBtn.classList.add("wide-btn");
      nodes.push(mk("div", { className: "fx-new" }, newFxBtn));
      fxContent.replaceChildren(...nodes);
    }
    setView(next, { moveFocus = false } = {}) {
      this.view = next;
      if (next === "gallery" || next === "effects") this.lastHubKey = next;
      this.sheet?.setWide?.(next !== "hub");
      this.sheet?._dialog?.setAttribute("aria-label", this.viewTitle());
      if (!this._els) return;
      const { backBtn, searchBtn, hubView, galView, fxView, hubGrid, closeBtn } = this._els;
      backBtn.hidden = next === this.rootView;
      searchBtn.hidden = next !== "gallery";
      hubView.hidden = next !== "hub";
      galView.hidden = next !== "gallery";
      fxView.hidden = next !== "effects";
      if (this.parentElement) this.parentElement.scrollTop = 0;
      if (next === "hub") this.renderHub();
      else if (next === "gallery") this.renderGallery();
      else this.renderEffects();
      if (moveFocus) {
        if (next === "hub") {
          (hubGrid.querySelector(`[data-hub="${this.lastHubKey}"]`) || closeBtn).focus();
        } else {
          (!backBtn.hidden ? backBtn : closeBtn).focus();
        }
      }
    }
  };
  if (typeof customElements !== "undefined" && !customElements.get("scenic-zha-add-scene")) {
    customElements.define("scenic-zha-add-scene", ScenicZhaAddScene);
  }
  function addSceneSheet(hass, room, initialState = {}) {
    if (typeof customElements !== "undefined" && !customElements.get("scenic-zha-add-scene")) {
      customElements.define("scenic-zha-add-scene", ScenicZhaAddScene);
    }
    const el = document.createElement("scenic-zha-add-scene");
    el.configure(hass, room, initialState);
    const sheet = openSheet({ title: "", label: el.viewTitle(), body: el, footer: null, wide: el.view !== "hub" });
    el.sheet = sheet;
    sheet.addEventListener("close", () => el.markClosed());
    if (!el.libRes) {
      hass.callWS({ type: `${DOMAIN}/library`, zone_id: el.zid }).then(
        (res) => el.onLibraryLoaded(res),
        (err) => {
          if (!el.closed) toast(errorText(err, hass));
        }
      );
    }
    initialState.onSheet?.(sheet);
    return sheet;
  }

  // frontend/src/base-card.ts
  var ScenicZhaCard = class extends i4 {
    static properties = {
      _config: { state: true }
    };
    _hass;
    _seen;
    _watchIds;
    constructor() {
      super();
      this._config = null;
      this._hass = null;
      this._seen = null;
      this._watchIds = null;
    }
    setConfig(config) {
      this._validate(config);
      this._config = config;
      this._seen = null;
      this._watchIds = null;
      this.requestUpdate();
    }
    get hass() {
      return this._hass;
    }
    set hass(hass) {
      const prev = this._hass;
      this._hass = hass;
      this._onHass(hass, prev);
      if (!this._config || !hass) return;
      const ids = this._watchIds = this._watchIds ?? this._watching();
      if (statesChanged(this, hass, ids) || hass.language !== prev?.language || hass.locale?.language !== prev?.locale?.language) {
        this.requestUpdate("hass", prev);
      }
    }
    _validate(_config) {
    }
    _watching() {
      return [];
    }
    _onHass(_hass, _prev) {
    }
    getGridOptions() {
      return { columns: "full", rows: "auto" };
    }
    getCardSize() {
      return 1;
    }
    refreshShared() {
      this.requestUpdate();
    }
  };

  // node_modules/lit-html/directive.js
  /**
   * @license
   * Copyright 2017 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   */
  var t4 = { ATTRIBUTE: 1, CHILD: 2, PROPERTY: 3, BOOLEAN_ATTRIBUTE: 4, EVENT: 5, ELEMENT: 6 };
  var e4 = (t6) => (...e5) => ({ _$litDirective$: t6, values: e5 });
  var i5 = class {
    constructor(t6) {
    }
    get _$AU() {
      return this._$AM._$AU;
    }
    _$AT(t6, e5, i7) {
      this._$Ct = t6, this._$AM = e5, this._$Ci = i7;
    }
    _$AS(t6, e5) {
      return this.update(t6, e5);
    }
    update(t6, e5) {
      return this.render(...e5);
    }
  };

  // node_modules/lit-html/directive-helpers.js
  /**
   * @license
   * Copyright 2020 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   */
  var { I: t5 } = j;
  var r4 = (o6) => void 0 === o6.strings;
  var m2 = {};
  var p3 = (o6, t6 = m2) => o6._$AH = t6;

  // node_modules/lit-html/directives/live.js
  /**
   * @license
   * Copyright 2020 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   */
  var l3 = e4(class extends i5 {
    constructor(r5) {
      if (super(r5), r5.type !== t4.PROPERTY && r5.type !== t4.ATTRIBUTE && r5.type !== t4.BOOLEAN_ATTRIBUTE) throw Error("The `live` directive is not allowed on child or event bindings");
      if (!r4(r5)) throw Error("`live` bindings can only contain a single expression");
    }
    render(r5) {
      return r5;
    }
    update(i7, [t6]) {
      if (t6 === E || t6 === A) return t6;
      const o6 = i7.element, l4 = i7.name;
      if (i7.type === t4.PROPERTY) {
        if (t6 === o6[l4]) return E;
      } else if (i7.type === t4.BOOLEAN_ATTRIBUTE) {
        if (!!t6 === o6.hasAttribute(l4)) return E;
      } else if (i7.type === t4.ATTRIBUTE && o6.getAttribute(l4) === t6 + "") return E;
      return p3(i7), t6;
    }
  });

  // node_modules/lit-html/directives/style-map.js
  /**
   * @license
   * Copyright 2018 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   */
  var n4 = "important";
  var i6 = " !" + n4;
  var o5 = e4(class extends i5 {
    constructor(t6) {
      if (super(t6), t6.type !== t4.ATTRIBUTE || "style" !== t6.name || t6.strings?.length > 2) throw Error("The `styleMap` directive must be used in the `style` attribute and must be the only part in the attribute.");
    }
    render(t6) {
      return Object.keys(t6).reduce((e5, r5) => {
        const s4 = t6[r5];
        return null == s4 ? e5 : e5 + `${r5 = r5.includes("-") ? r5 : r5.replace(/(?:^(webkit|moz|ms|o)|)(?=[A-Z])/g, "-$&").toLowerCase()}:${s4};`;
      }, "");
    }
    update(e5, [r5]) {
      const { style: s4 } = e5.element;
      if (void 0 === this.ft) return this.ft = new Set(Object.keys(r5)), this.render(r5);
      for (const t6 of this.ft) null == r5[t6] && (this.ft.delete(t6), t6.includes("-") ? s4.removeProperty(t6) : s4[t6] = null);
      for (const t6 in r5) {
        const e6 = r5[t6];
        if (null != e6) {
          this.ft.add(t6);
          const r6 = "string" == typeof e6 && e6.endsWith(i6);
          t6.includes("-") || r6 ? s4.setProperty(t6, r6 ? e6.slice(0, -11) : e6, r6 ? n4 : "") : s4[t6] = e6;
        }
      }
      return E;
    }
  });

  // frontend/src/light-bar-math.ts
  var PROP_TOLERANCE = 4;
  var DRAG_STRAGGLER_MS = 800;
  function pctToBri(pct, signify) {
    const clamped = Math.max(1, Math.min(100, Math.round(pct)));
    if (clamped <= 1 && signify) return 2;
    const minBri = signify ? 2 : 3;
    return Math.max(minBri, Math.min(255, Math.round(clamped * 255 / 100)));
  }
  function scaleBrightnessProportional(entries, targetPct) {
    const out = /* @__PURE__ */ new Map();
    if (!entries.length) return out;
    const clampedPct = Math.max(1, Math.min(100, Math.round(targetPct)));
    if (clampedPct <= 1) {
      for (const entry of entries) out.set(entry.id, entry.minBri);
      return out;
    }
    if (clampedPct >= 100) {
      for (const entry of entries) out.set(entry.id, 255);
      return out;
    }
    const items = entries.map(
      ({ id, baseBri, minBri }) => ({
        id,
        minBri,
        base: Math.max(minBri, Math.min(255, Number.isFinite(baseBri) ? baseBri : minBri)),
        pinned: null
      })
    );
    const minSum = items.reduce((sum, item) => sum + item.minBri, 0);
    const maxSum = items.length * 255;
    const baseSum = items.reduce((sum, item) => sum + item.base, 0);
    const targetSum = Math.max(minSum, Math.min(maxSum, items.length * clampedPct * 255 / 100));
    const scalingUp = targetSum >= baseSum;
    let remTarget = targetSum;
    let remBase = baseSum;
    for (let iter = 0; iter <= items.length; iter++) {
      let pinnedSum = 0;
      let freeBaseSum = 0;
      const free = [];
      for (const item of items) {
        if (item.pinned != null) {
          pinnedSum += item.pinned;
        } else {
          freeBaseSum += item.base;
          free.push(item);
        }
      }
      remTarget = targetSum - pinnedSum;
      remBase = freeBaseSum;
      if (!free.length || freeBaseSum <= 0) break;
      let changed = false;
      for (const item of free) {
        const scaled = remTarget * item.base / remBase;
        if (scalingUp && scaled >= 255) {
          item.pinned = 255;
          changed = true;
        } else if (!scalingUp && scaled <= item.minBri) {
          item.pinned = item.minBri;
          changed = true;
        }
      }
      if (!changed) break;
    }
    for (const item of items) {
      const raw = item.pinned != null ? item.pinned : remBase > 0 ? remTarget * item.base / remBase : item.minBri;
      out.set(item.id, Math.max(item.minBri, Math.min(255, Math.round(raw))));
    }
    return out;
  }
  function roomTileSubtitle(s4, { house = false, lang = "en" } = {}) {
    if (s4?.unavailable) return s4.unresponsive ? t3("state_not_responding", lang) : t3("state_unavailable", lang);
    const offlineCount = s4?.offlineCount ?? 0;
    const offlineNote = s4?.useGroupCounts && offlineCount > 0 ? t3("state_n_offline", lang, { n: offlineCount }) : null;
    if (!s4?.shownOn) {
      const base = house && s4?.useGroupCounts ? t3("state_all_lights_off", lang) : t3("state_off", lang);
      return [base, offlineNote].filter(Boolean).join(" · ");
    }
    const level = s4.dragged != null ? s4.dragged : s4.pct;
    const onCount = s4.onCount ?? 0;
    const availCount = s4.availCount ?? 0;
    const prefix = house && s4.useGroupCounts && !s4.scene ? onCount > 0 && availCount > 0 ? t3("state_n_of_total_on", lang, { n: onCount, total: availCount }) : t3("state_on", lang) : s4.scene?.name || null;
    const main = [prefix, level ? `${level}%` : null].filter(Boolean).join(" · ") || t3("state_on", lang);
    return [main, offlineNote].filter(Boolean).join(" · ");
  }
  function memberSignify(config, id) {
    const meta = config.member_meta;
    if (meta && Object.prototype.hasOwnProperty.call(meta, id)) return Boolean(meta[id]?.signify);
    return Boolean(config.has_signify);
  }
  function memberDimmable(config, id, state) {
    const meta = config.member_meta;
    if (meta && Object.prototype.hasOwnProperty.call(meta, id) && !meta[id]?.dimmable) return false;
    if (state?.state === "on") return typeof state.attributes?.brightness === "number";
    const modes = state?.attributes?.supported_color_modes;
    if (Array.isArray(modes) && modes.length && modes.every((m3) => m3 === "onoff")) return false;
    return true;
  }
  function memberMinBri(config, id, baseBri) {
    if (memberSignify(config, id)) return 2;
    return Math.min(3, Math.max(1, Math.round(Number.isFinite(baseBri) ? baseBri : 3)));
  }
  function computeLightSnapshot(entityId, memberIds, states, isUnresponsive = isLampUnresponsive) {
    const entityState = states?.[entityId];
    const memberEntries = memberIds ? memberIds.map((id) => {
      const state = states?.[id];
      const unavail = isStateUnavailable(state);
      const unresp = !unavail && isUnresponsive(id, state);
      return { id, state, unavailable: unavail, unresponsive: unresp, offline: unavail || unresp };
    }) : [];
    const memberStates = memberEntries.map((m3) => m3.state).filter((s4) => Boolean(s4));
    const useGroupCounts = memberIds !== null && memberStates.length > 0;
    const availableMembers = useGroupCounts ? memberEntries.filter((m3) => !m3.offline).map((m3) => m3.state).filter((s4) => Boolean(s4)) : [];
    const offlineMembers = useGroupCounts ? memberEntries.filter((m3) => m3.offline) : [];
    const entityUnavail = isStateUnavailable(entityState);
    const entityUnresp = !entityUnavail && !useGroupCounts && isUnresponsive(entityId, entityState);
    const onMembers = useGroupCounts ? availableMembers.filter((s4) => s4.state === "on") : !entityUnavail && !entityUnresp && entityState?.state === "on" && entityState ? [entityState] : [];
    const unavailable = useGroupCounts ? availableMembers.length === 0 || entityUnavail : entityUnavail || entityUnresp;
    const unresponsive = useGroupCounts ? unavailable && !entityUnavail && offlineMembers.length > 0 && offlineMembers.every((m3) => m3.unresponsive) : entityUnresp;
    const actualOn = !unavailable && (useGroupCounts ? onMembers.length > 0 : entityState?.state === "on");
    return {
      entityState,
      memberStates,
      availableMembers,
      useGroupCounts,
      onMembers,
      unavailable,
      unresponsive,
      offlineCount: useGroupCounts ? offlineMembers.length : unavailable ? 1 : 0,
      totalCount: useGroupCounts ? memberEntries.length : 1,
      actualOn
    };
  }
  function canReusePropBase(prop, onDim, selectState, now) {
    if (!prop || prop.selectState !== selectState) return false;
    if (prop.baseline.size !== onDim.length || !onDim.every(({ id }) => prop.baseline.has(id))) return false;
    const fresh = now - prop.at <= PENDING_MS;
    for (const { id, bri } of onDim) {
      const want = prop.sent.get(id);
      if (want !== void 0 && Math.abs(bri - want) <= PROP_TOLERANCE) continue;
      const prior = prop.prior.get(id) || [];
      if (!prop.reported.has(id) && fresh && prior.some((v2) => Math.abs(bri - v2) <= PROP_TOLERANCE)) continue;
      return false;
    }
    return true;
  }
  function bucketByBri(ids, targets) {
    const byBri = /* @__PURE__ */ new Map();
    for (const id of ids) {
      const brightness = targets.get(id);
      if (brightness === void 0) continue;
      let bucket = byBri.get(brightness);
      if (!bucket) {
        bucket = [];
        byBri.set(brightness, bucket);
      }
      bucket.push(id);
    }
    return [...byBri.entries()].map(([brightness, entityIds]) => ({ brightness, entityIds }));
  }
  function groupBrightnessTargets(config, states, pct, options = {}) {
    const clampedPct = Math.max(1, Math.min(100, Math.round(pct)));
    const members = Array.isArray(config.member_entities) && config.member_entities.length ? config.member_entities : null;
    const offlineCheck = options.isOffline ?? isLightOffline;
    const now = options.now ?? Date.now();
    if (!members) {
      if (offlineCheck(config.entity, states?.[config.entity])) return { kind: "noop" };
      const brightness = pctToBri(clampedPct, Boolean(config.has_signify));
      return {
        kind: "single",
        clampedPct,
        entityId: config.entity,
        brightness,
        watch: [config.entity],
        watchTargets: /* @__PURE__ */ new Map([[config.entity, brightness]]),
        propBase: null
      };
    }
    const availableMembers = members.filter((id) => !offlineCheck(id, states?.[id]));
    if (!availableMembers.length) return { kind: "noop" };
    const onDim = [];
    for (const id of members) {
      const state = states?.[id];
      if (!offlineCheck(id, state) && state?.state === "on" && memberDimmable(config, id, state) && typeof state.attributes?.brightness === "number") {
        onDim.push({ id, bri: state.attributes.brightness });
      }
    }
    const selectState = config.select_entity_id ? states?.[config.select_entity_id]?.state ?? null : null;
    if (!options.pending && onDim.length > 0) {
      const reuse = canReusePropBase(options.propBase, onDim, selectState, now);
      const prevProp = reuse ? options.propBase ?? null : null;
      const baseline = prevProp ? prevProp.baseline : new Map(onDim.map(({ id, bri }) => [id, bri]));
      const minBris = prevProp ? prevProp.minBris : new Map(onDim.map(({ id, bri }) => [id, memberMinBri(config, id, bri)]));
      const entries = onDim.map(({ id }) => ({
        id,
        baseBri: baseline.get(id) ?? minBris.get(id) ?? 3,
        minBri: minBris.get(id) ?? 3
      }));
      const targets2 = scaleBrightnessProportional(entries, clampedPct);
      const alreadyAtTarget = (id, bri) => {
        const target = targets2.get(id);
        if (bri !== target) return false;
        if (!prevProp) return true;
        return prevProp.reported.has(id) || prevProp.sent.get(id) === target;
      };
      const prior = new Map(
        onDim.map(({ id, bri }) => {
          const prevSent = prevProp?.sent.get(id);
          const vals = prevProp ? [...prevProp.prior.get(id) || [], ...prevSent !== void 0 ? [prevSent] : [], bri] : [bri];
          return [id, [...new Set(vals)]];
        })
      );
      const reported = new Set(onDim.filter(({ id, bri }) => alreadyAtTarget(id, bri)).map(({ id }) => id));
      const nextPropBase = {
        baseline,
        minBris,
        sent: targets2,
        prior,
        reported,
        selectState,
        at: now
      };
      const changed = onDim.filter(({ id, bri }) => !alreadyAtTarget(id, bri));
      if (!changed.length) {
        return { kind: "noop", propBase: nextPropBase };
      }
      const uniqueTargets = new Set(targets2.values());
      if (onDim.length === availableMembers.length && uniqueTargets.size === 1) {
        const brightness = [...uniqueTargets][0];
        return {
          kind: "single",
          clampedPct,
          entityId: config.entity,
          brightness,
          watch: [config.entity],
          watchTargets: /* @__PURE__ */ new Map([[config.entity, brightness]]),
          propBase: nextPropBase
        };
      }
      const ids = changed.map(({ id }) => id);
      return {
        kind: "grouped",
        clampedPct,
        ids,
        targets: targets2,
        groups: bucketByBri(ids, targets2),
        propBase: nextPropBase
      };
    }
    const availDim = availableMembers.filter((id) => memberDimmable(config, id, states?.[id]));
    if (availDim.length === availableMembers.length || !availDim.length) {
      const brightness = pctToBri(clampedPct, Boolean(config.has_signify));
      const watchTargets = availDim.length ? /* @__PURE__ */ new Map([[config.entity, brightness]]) : /* @__PURE__ */ new Map();
      return {
        kind: "single",
        clampedPct,
        entityId: config.entity,
        brightness,
        watch: [config.entity],
        watchTargets,
        propBase: null
      };
    }
    const targets = new Map(availDim.map((id) => [id, pctToBri(clampedPct, memberSignify(config, id))]));
    return {
      kind: "grouped",
      clampedPct,
      ids: availDim,
      targets,
      groups: bucketByBri(availDim, targets),
      propBase: null
    };
  }

  // frontend/src/light-picker-math.ts
  var CT_ONLY_EFFECTS = ["candle", "sparkle", "glisten"];
  var ALL_EFFECT_KEYS = [
    "candle",
    "fire",
    "glisten",
    "sparkle",
    "underwater",
    "cosmos",
    "sunbeam",
    "enchant",
    "prism",
    "opal"
  ];
  var EFFECT_META = {
    candle: { name: "Candle", icon: EFFECT_ICONS.candle },
    fire: { name: "Fireplace", icon: EFFECT_ICONS.fire },
    glisten: { name: "Glisten", icon: EFFECT_ICONS.glisten },
    sparkle: { name: "Sparkle", icon: EFFECT_ICONS.sparkle },
    underwater: { name: "Underwater", icon: EFFECT_ICONS.underwater },
    cosmos: { name: "Cosmos", icon: EFFECT_ICONS.cosmos },
    sunbeam: { name: "Sunbeam", icon: EFFECT_ICONS.sunbeam },
    enchant: { name: "Enchant", icon: EFFECT_ICONS.enchant },
    prism: { name: "Prism", icon: EFFECT_ICONS.prism },
    opal: { name: "Opal", icon: EFFECT_ICONS.opal }
  };
  var COLOR_MODES = ["hs", "xy", "rgb", "rgbw", "rgbww"];
  var KELVIN_QUICK_PRESETS = [
    [1e3, "Ember"],
    [1500, "Candle"],
    [2e3, "Warm"],
    [2700, "Soft"],
    [3500, "Neutral"],
    [4500, "Bright"],
    [6500, "Daylight"],
    [12e3, "Sky"],
    [2e4, "Ice"]
  ];
  var COLOR_QUICK_SWATCHES = [
    { name: "Red", hs: [0, 96] },
    { name: "Coral", hs: [16, 85] },
    { name: "Amber", hs: [38, 92] },
    { name: "Mint", hs: [152, 72] },
    { name: "Cyan", hs: [188, 86] },
    { name: "Azure", hs: [220, 88] },
    { name: "Violet", hs: [272, 82] },
    { name: "Magenta", hs: [318, 84] }
  ];
  var EFFECT_NAME_KEYS = {
    candle: "effect_candle",
    fire: "effect_fire",
    glisten: "effect_glisten",
    sparkle: "effect_sparkle",
    underwater: "effect_underwater",
    cosmos: "effect_cosmos",
    sunbeam: "effect_sunbeam",
    enchant: "effect_enchant",
    prism: "effect_prism",
    opal: "effect_opal"
  };
  var KELVIN_CHIP_KEYS = {
    1e3: "kelvin_1000",
    1500: "kelvin_1500",
    2e3: "kelvin_2000",
    2700: "kelvin_2700",
    3500: "kelvin_3500",
    4500: "kelvin_4500",
    6500: "kelvin_6500",
    12e3: "kelvin_12000",
    2e4: "kelvin_20000"
  };
  var SWATCH_NAME_KEYS = {
    Red: "swatch_red",
    Coral: "swatch_coral",
    Amber: "swatch_amber",
    Mint: "swatch_mint",
    Cyan: "swatch_cyan",
    Azure: "swatch_azure",
    Violet: "swatch_violet",
    Magenta: "swatch_magenta"
  };
  function effectName(base, lang = "en") {
    const key = Object.prototype.hasOwnProperty.call(EFFECT_NAME_KEYS, base) ? EFFECT_NAME_KEYS[base] : void 0;
    return key ? t3(key, lang) : EFFECT_META[base]?.name || base;
  }
  function kelvinChipLabel(kelvin, lang = "en") {
    const key = Object.prototype.hasOwnProperty.call(KELVIN_CHIP_KEYS, kelvin) ? KELVIN_CHIP_KEYS[kelvin] : void 0;
    if (key) return t3(key, lang);
    return KELVIN_QUICK_PRESETS.find(([k2]) => k2 === kelvin)?.[1] ?? `${kelvin} K`;
  }
  function colorSwatchName(swatch, lang = "en") {
    const raw = typeof swatch === "string" ? swatch : swatch.name;
    const key = Object.prototype.hasOwnProperty.call(SWATCH_NAME_KEYS, raw) ? SWATCH_NAME_KEYS[raw] : void 0;
    return key ? t3(key, lang) : raw;
  }
  function wheelPointToHs(dx, dy, radius) {
    const x2 = Number(dx) || 0;
    const y3 = Number(dy) || 0;
    const r5 = Number(radius) || 0;
    const dist = Math.hypot(x2, y3);
    const s4 = r5 > 0 ? Math.min(1, dist / r5) * 100 : 0;
    const h3 = dist > 0 ? (Math.atan2(y3, x2) * 180 / Math.PI + 360) % 360 : 0;
    return { h: h3, s: s4 };
  }
  function hsToWheelPct(h3, s4) {
    const rad = ((Number(h3) || 0) % 360 + 360) % 360 * (Math.PI / 180);
    const r5 = Math.max(0, Math.min(1, (Number(s4) || 0) / 100));
    return { xPct: 50 + r5 * 50 * Math.cos(rad), yPct: 50 + r5 * 50 * Math.sin(rad) };
  }
  function ctSliderFractionToKelvin(t6, ctMin = CT_MIN_KELVIN, ctMax = CT_MAX_KELVIN) {
    const lo = Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Number(ctMin) || CT_MIN_KELVIN));
    const hi = Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Number(ctMax) || CT_MAX_KELVIN));
    if (hi <= lo) return Math.round(lo);
    const f3 = Math.max(0, Math.min(1, Number(t6) || 0));
    const maxMired = 1e6 / lo;
    const minMired = 1e6 / hi;
    const mired = maxMired + f3 * (minMired - maxMired);
    return Math.max(Math.round(lo), Math.min(Math.round(hi), Math.round(1e6 / mired)));
  }
  function kelvinToCtSliderFraction(kelvin, ctMin = CT_MIN_KELVIN, ctMax = CT_MAX_KELVIN) {
    const lo = Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Number(ctMin) || CT_MIN_KELVIN));
    const hi = Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Number(ctMax) || CT_MAX_KELVIN));
    if (hi <= lo) return 0;
    const k2 = Math.max(lo, Math.min(hi, Number(kelvin) || lo));
    const maxMired = 1e6 / lo;
    const minMired = 1e6 / hi;
    const mired = 1e6 / k2;
    return Math.max(0, Math.min(1, (maxMired - mired) / (maxMired - minMired)));
  }
  function ctDiscPointToKelvin(dx, dy, radius, ctMin = CT_MIN_KELVIN, ctMax = CT_MAX_KELVIN) {
    const x2 = Number(dx) || 0;
    const y3 = Number(dy) || 0;
    const r5 = Number(radius) || 0;
    const dist = Math.hypot(x2, y3);
    const scale = r5 > 0 && dist > r5 ? r5 / dist : 1;
    const cx = x2 * scale;
    const cy = y3 * scale;
    const frac = r5 > 0 ? Math.max(0, Math.min(1, (cy + r5) / (2 * r5))) : 0;
    return {
      kelvin: ctSliderFractionToKelvin(frac, ctMin, ctMax),
      xPct: r5 > 0 ? 50 + cx / r5 * 50 : 50,
      yPct: r5 > 0 ? 50 + cy / r5 * 50 : 50
    };
  }
  function lampCapabilities(lamp, entityState, zone) {
    const attrs = entityState?.attributes;
    const modes = Array.isArray(attrs?.supported_color_modes) ? attrs.supported_color_modes : [];
    const dimmable = lamp?.kind !== "on_off" && !(modes.length > 0 && modes.every((m3) => m3 === "onoff"));
    const kindColor = lamp?.kind === "dynamic" || lamp?.kind === "color";
    let hasColor;
    let hasCt;
    if (modes.length) {
      hasColor = modes.some((m3) => COLOR_MODES.includes(m3));
      hasCt = modes.includes("color_temp");
    } else {
      hasColor = kindColor;
      hasCt = lamp?.kind === "color_temp" || kindColor && zone?.ct_min_kelvin != null && zone?.ct_max_kelvin != null;
    }
    const validKelvin = (v2) => {
      const n5 = Number(v2);
      return Number.isFinite(n5) && n5 > 0 ? Math.max(CT_HARD_MIN_KELVIN, Math.min(CT_HARD_MAX_KELVIN, Math.round(n5))) : null;
    };
    let ctMin = validKelvin(attrs?.min_color_temp_kelvin) ?? validKelvin(zone?.ct_min_kelvin) ?? CT_MIN_KELVIN;
    let ctMax = validKelvin(attrs?.max_color_temp_kelvin) ?? validKelvin(zone?.ct_max_kelvin) ?? CT_MAX_KELVIN;
    if (ctMin > ctMax) [ctMin, ctMax] = [ctMax, ctMin];
    const hasEffects = Boolean(lamp?.hue_effects) && (hasColor || hasCt);
    const effectKeys = !hasEffects ? [] : hasColor ? [...ALL_EFFECT_KEYS] : [...CT_ONLY_EFFECTS];
    return { dimmable, hasColor, hasCt, ctMin, ctMax, hasEffects, effectKeys };
  }
  function initialPickerTab(caps, entityState, { activeEffect = null, hasScenes = false } = {}) {
    if (activeEffect && entityState?.state === "on" && caps?.hasEffects) return "effects";
    if (entityState?.attributes?.color_mode === "color_temp" && caps?.hasCt) return "temp";
    if (caps?.hasColor) return "color";
    if (caps?.hasCt) return "temp";
    if (caps?.hasEffects) return "effects";
    if (hasScenes) return "scenes";
    return null;
  }
  function kelvinQuickChips(ctMin = CT_MIN_KELVIN, ctMax = CT_MAX_KELVIN, lang = "en") {
    const lo = Number(ctMin) || CT_MIN_KELVIN;
    const hi = Number(ctMax) || CT_MAX_KELVIN;
    return KELVIN_QUICK_PRESETS.filter(([kelvin]) => kelvin >= lo && kelvin <= hi).map(([kelvin]) => ({
      kelvin,
      label: kelvinChipLabel(kelvin, lang)
    }));
  }
  function makeThrottledControl(onSend, { onExpire = null, holdMs = 1200, throttleMs = 150 } = {}) {
    let timer = null;
    let holdTimer = null;
    const ctl = {
      dragging: false,
      value: null,
      input(val, { drag = true } = {}) {
        if (drag) ctl.dragging = true;
        ctl.value = val;
        if (holdTimer !== null) {
          clearTimeout(holdTimer);
          holdTimer = null;
        }
        if (timer === null) {
          timer = setTimeout(() => {
            timer = null;
            if (ctl.value != null) onSend(ctl.value);
          }, throttleMs);
        }
      },
      commit(val, { hold = holdMs > 0 } = {}) {
        if (timer !== null) {
          clearTimeout(timer);
          timer = null;
        }
        ctl.dragging = false;
        ctl.value = val;
        onSend(val);
        if (holdTimer !== null) {
          clearTimeout(holdTimer);
          holdTimer = null;
        }
        holdTimer = hold ? setTimeout(() => {
          holdTimer = null;
          ctl.value = null;
          onExpire?.();
        }, holdMs) : null;
        if (!hold) ctl.value = null;
      },
      cancelThrottle() {
        if (timer !== null) {
          clearTimeout(timer);
          timer = null;
        }
      },
      cancel() {
        if (timer !== null) {
          clearTimeout(timer);
          timer = null;
        }
        if (holdTimer !== null) {
          clearTimeout(holdTimer);
          holdTimer = null;
        }
        ctl.dragging = false;
        ctl.value = null;
      }
    };
    return ctl;
  }

  // frontend/src/light-picker-panels.ts
  function renderColorPanel(opts) {
    const lang = opts.lang ?? "en";
    const hue = Math.round(opts.hs.h);
    const sat = Math.round(opts.hs.s);
    return b2`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-color"
      aria-labelledby="lp-tab-color"
      tabindex="0"
      ?hidden=${opts.hidden}
      ?inert=${opts.inert}
    >
      <div class="lp-wheel-wrap">
        <div
          class="lp-wheel"
          tabindex=${opts.unavailable ? -1 : 0}
          role="slider"
          aria-label=${t3("picker_colour_wheel", lang)}
          aria-valuemin="0"
          aria-valuemax="360"
          aria-valuenow=${String(hue)}
          aria-valuetext=${t3("picker_hue_sat_valuetext", lang, { hue, sat })}
          aria-disabled=${opts.unavailable ? "true" : "false"}
          @pointerdown=${opts.onWheelPointerDown}
          @pointermove=${opts.onWheelPointerMove}
          @pointerup=${opts.onWheelPointerUp}
          @pointercancel=${opts.onWheelPointerCancel}
          @keydown=${opts.onWheelKeyDown}
        >
          <span
            class="lp-thumb"
            style=${o5({
      left: `${opts.thumbLeftPct}%`,
      top: `${opts.thumbTopPct}%`,
      background: `rgb(${opts.thumbRgb.join(", ")})`
    })}
          ></span>
        </div>
        <div class="lp-swatches">
          ${COLOR_QUICK_SWATCHES.map((sw) => {
      const rgb = hsvToRgb(sw.hs[0], sw.hs[1] / 100, 255);
      const swName = colorSwatchName(sw, lang);
      return b2`
              <button
                type="button"
                class="lp-sw"
                title=${swName}
                aria-label=${swName}
                ?disabled=${opts.unavailable}
                style=${`background: rgb(${rgb.join(", ")})`}
                @click=${() => opts.onSwatchClick(sw)}
              ></button>
            `;
    })}
        </div>
      </div>
    </div>
  `;
  }
  function renderTempPanel(opts) {
    const lang = opts.lang ?? "en";
    return b2`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-temp"
      aria-labelledby="lp-tab-temp"
      tabindex="0"
      ?hidden=${opts.hidden}
      ?inert=${opts.inert}
    >
      <div class="lp-temp-wrap">
        <div
          class="lp-ct-disc"
          tabindex=${opts.unavailable ? -1 : 0}
          role="slider"
          aria-label=${t3("picker_colour_temp", lang)}
          aria-valuemin=${String(opts.ctMin)}
          aria-valuemax=${String(opts.ctMax)}
          aria-valuenow=${String(opts.kelvin)}
          aria-valuetext=${`${opts.kelvin} K`}
          aria-disabled=${String(opts.unavailable)}
          style=${o5({ "--ct-grad": opts.ctGrad })}
          @pointerdown=${opts.onDiscPointerDown}
          @pointermove=${opts.onDiscPointerMove}
          @pointerup=${opts.onDiscPointerUp}
          @pointercancel=${opts.onDiscPointerCancel}
          @keydown=${opts.onDiscKeyDown}
        >
          <span
            class="lp-thumb"
            style=${o5({
      left: `${opts.thumbLeftPct}%`,
      top: `${opts.thumbTopPct}%`,
      background: `rgb(${opts.thumbRgb.join(", ")})`
    })}
          ></span>
        </div>
        <div class="lp-k-val">${opts.kelvin} K</div>
        <div class="lp-k-chips">
          ${opts.chips.map((chip) => {
      const dotRgb = kelvinToRgb(chip.kelvin) || [255, 220, 180];
      const pressed = opts.shownOn && Math.abs(chip.kelvin - opts.kelvin) <= 60;
      const chipLabel = opts.lang !== void 0 ? kelvinChipLabel(chip.kelvin, lang) : chip.label;
      return b2`
              <button
                type="button"
                class="lp-k-chip"
                data-kelvin=${String(chip.kelvin)}
                ?disabled=${opts.unavailable}
                aria-pressed=${String(pressed)}
                @click=${() => opts.onChipClick(chip.kelvin)}
              >
                <span class="lp-k-dot" style=${`background: rgb(${dotRgb.join(", ")})`}></span>
                <span>${chipLabel}</span>
                <span class="lp-k-num">${chip.kelvin} K</span>
              </button>
            `;
    })}
        </div>
      </div>
    </div>
  `;
  }
  function renderEffectsPanel(opts) {
    const lang = opts.lang ?? "en";
    const showCtl = Boolean(opts.chosenBase);
    const span = EFFECT_SPEED_STEPS - 1;
    const frac = span > 0 ? Math.max(0, Math.min(1, (opts.spdStep - 1) / span)) : 0;
    const activeIdx = Math.round(frac * span);
    return b2`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-effects"
      aria-labelledby="lp-tab-effects"
      tabindex="0"
      ?hidden=${opts.hidden}
      ?inert=${opts.inert}
    >
      <div class="lp-fx-grid">
        ${opts.effectButtons.map((btn) => {
      const hasImg = Boolean(btn.imgUrl && !btn.imgFailed);
      return b2`
            <button
              type="button"
              class=${hasImg ? "lp-fx-btn has-img" : "lp-fx-btn"}
              data-base=${btn.base}
              ?disabled=${opts.unavailable}
              aria-pressed=${String(btn.active)}
              @click=${() => opts.onSelectEffect(btn.base)}
            >
              ${hasImg && btn.imgUrl ? b2`
                    <span class="lp-fx-thumb">
                      <img
                        class=${btn.imgReady ? "lp-fx-img ready" : "lp-fx-img"}
                        alt=""
                        width="26"
                        height="26"
                        src=${btn.imgUrl}
                        loading=${btn.imgReady ? A : "lazy"}
                        decoding=${btn.imgReady ? A : "async"}
                        @load=${(ev) => opts.onImgLoad(btn.imgUrl, ev)}
                        @error=${() => opts.onImgError(btn.imgUrl)}
                      />
                    </span>
                  ` : A}
              <ha-icon icon=${btn.icon} ?hidden=${hasImg}></ha-icon>
              <span>${btn.name}</span>
            </button>
          `;
    })}
      </div>
      <div class="lp-fx-ctl" ?hidden=${!showCtl}>
        ${showCtl && opts.presets.length ? b2`
              <div class="lp-fx-presets">
                ${opts.presets.map((p4) => {
      const pressed = isEffectPresetActive(p4, opts.draft, {
        hasColor: opts.hasColor,
        base: opts.draft?.base
      });
      return b2`
                    <button
                      type="button"
                      class="chip"
                      ?disabled=${opts.unavailable}
                      aria-pressed=${String(Boolean(pressed))}
                      @click=${() => opts.onSelectPreset(p4)}
                    >
                      ${p4.chip_name || p4.name || t3("common_default", lang)}
                    </button>
                  `;
    })}
              </div>
            ` : A}
        ${showCtl ? b2`
              <label class="lp-fx-row">
                <span class="lp-fx-lbl">${t3("picker_speed", lang)}</span>
                <span
                  class="rng stepped"
                  style=${`--frac: ${frac}`}
                  data-empty=${String(span <= 0 || frac <= 0)}
                  data-full=${String(span > 0 && frac >= 1)}
                  data-disabled=${String(Boolean(opts.unavailable))}
                >
                  <span class="rng-track" aria-hidden="true">
                    <span class="rng-fill"></span>
                    <span class="rng-ticks">
                      ${Array.from({ length: EFFECT_SPEED_STEPS }, (_2, i7) => b2`
                        <span
                          class="rng-tick"
                          style=${`left: ${i7 / span * 100}%`}
                          data-step=${String(i7 + 1)}
                          data-passed=${String(i7 < activeIdx)}
                          data-current=${String(i7 === activeIdx)}
                        ></span>
                      `)}
                    </span>
                  </span>
                  <input
                    type="range"
                    min="1"
                    max=${String(EFFECT_SPEED_STEPS)}
                    step="1"
                    value=${String(opts.spdStep)}
                    .value=${l3(String(opts.spdStep))}
                    aria-label=${t3("picker_effect_speed", lang)}
                    aria-valuetext=${`${opts.spdStep} / ${EFFECT_SPEED_STEPS}`}
                    ?disabled=${opts.unavailable}
                    @input=${(ev) => {
      const val = Number(ev.currentTarget.value);
      opts.onSpeedInput(val);
    }}
                    @change=${(ev) => {
      const val = Number(ev.currentTarget.value);
      opts.onSpeedChange(val);
    }}
                  />
                </span>
                <span class="lp-pct">${opts.spdStep} / ${EFFECT_SPEED_STEPS}</span>
              </label>
            ` : A}
        ${showCtl && opts.activeBase ? b2`
              <button
                type="button"
                class="lp-fx-stop"
                ?disabled=${opts.unavailable}
                @click=${opts.onStopEffect}
              >
                ${t3("picker_stop_effect", lang)}
              </button>
            ` : A}
      </div>
    </div>
  `;
  }
  function renderScenesPanel(opts) {
    const lang = opts.lang ?? "en";
    return b2`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-scenes"
      aria-labelledby="lp-tab-scenes"
      tabindex="0"
      ?hidden=${opts.hidden}
      ?inert=${opts.inert}
    >
      <div class="lp-scenes" aria-label=${t3("picker_own_scenes", lang)} aria-disabled=${String(opts.unavailable)}>
        ${opts.tiles}
      </div>
    </div>
  `;
  }

  // frontend/src/light-picker.ts
  var TAB_DEFS = [
    ["color", "picker_tab_color", "mdi:palette"],
    ["temp", "picker_tab_temp", "mdi:white-balance-sunny"],
    ["effects", "picker_tab_effects", "mdi:shimmer"],
    ["scenes", "picker_tab_scenes", "mdi:palette-swatch-outline"]
  ];
  function openLightPicker(hass, zone, lamp, { host = null } = {}) {
    const picker = typeof customElements !== "undefined" && customElements.get("scenic-zha-light-picker") ? document.createElement("scenic-zha-light-picker") : new ScenicZhaLightPicker();
    picker.configure(hass, zone ?? null, lamp ?? null, { host });
    picker.open();
    return picker;
  }
  var ScenicZhaLightPicker = class extends i4 {
    static styles = [
      ICON_BADGE_CSS,
      SLIDER_CSS,
      CHIP_CSS,
      RANGE_SLIDER_CSS,
      i`
      :host {
        display: block;
      }
      .lp {
        --tt-card: var(--ha-card-background, var(--card-background-color, #fff));
        --tt-groove: inset 0 1px 2px rgba(0, 0, 0, 0.14);
        --light-rgb: ${r(AMBER.join(", "))};
        display: flex;
        flex-direction: column;
        color: var(--primary-text-color);
        padding-bottom: 16px;
      }
      .lp [hidden] {
        display: none !important;
      }
      .lp-head {
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 16px 16px 14px 20px;
        border-bottom: 1px solid var(--divider-color);
        transition: background 200ms;
      }
      .lp.on .lp-head {
        background: linear-gradient(
          120deg,
          color-mix(in srgb, rgb(var(--light-rgb)) 22%, transparent),
          transparent 84%
        );
      }
      .lp-ic:disabled {
        opacity: 0.45;
      }
      .lp-titles {
        flex: 1;
        min-width: 0;
        display: flex;
        flex-direction: column;
        gap: 1px;
      }
      .lp-name {
        font-size: 18px;
        font-weight: 600;
        line-height: 22px;
        letter-spacing: -0.01em;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }
      .lp-sub {
        font-size: 12.5px;
        line-height: 16px;
        color: var(--secondary-text-color);
        font-variant-numeric: tabular-nums;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }
      .lp.on .lp-sub {
        color: color-mix(in srgb, rgb(var(--light-rgb)) 36%, var(--primary-text-color));
      }
      .lp-act {
        flex: none;
        width: 34px;
        height: 34px;
        border: 0;
        border-radius: 50%;
        padding: 0;
        cursor: pointer;
        display: grid;
        place-items: center;
        --mdc-icon-size: 19px;
        color: var(--secondary-text-color);
        background: color-mix(in srgb, var(--primary-text-color) 7%, transparent);
        -webkit-tap-highlight-color: transparent;
        transition: background-color 140ms, color 140ms;
      }
      .lp-act:hover {
        background: color-mix(in srgb, var(--primary-text-color) 13%, transparent);
        color: var(--primary-text-color);
      }
      .lp-act:focus {
        outline: none;
      }
      .lp-act:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .lp-bar {
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 14px 20px 10px;
      }
      .lp-pct {
        flex: none;
        min-width: 38px;
        text-align: right;
        font-size: 13px;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
        color: var(--secondary-text-color);
      }
      .lp.on .lp-pct {
        color: var(--primary-text-color);
      }
      .lp-bri {
        --bar-h: 32px;
        --bar-r: 10px;
      }
      .lp:not(.on) .lp-bri {
        --fill: 150, 150, 150;
        --thumb: transparent;
        --thumb-shadow: none;
      }
      .lp-tabs {
        display: flex;
        gap: 4px;
        margin: 4px 20px 0;
        padding: 4px;
        border-radius: 14px;
        background: color-mix(in srgb, var(--primary-text-color) 6%, transparent);
      }
      .lp-tab {
        flex: 1;
        min-width: 0;
        border: 0;
        border-radius: 10px;
        padding: 7px 6px;
        cursor: pointer;
        background: transparent;
        color: var(--secondary-text-color);
        font: inherit;
        font-size: 12.5px;
        font-weight: 600;
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 5px;
        --mdc-icon-size: 16px;
        -webkit-tap-highlight-color: transparent;
        transition: background 150ms, color 150ms, box-shadow 150ms;
      }
      .lp-tab[aria-selected="true"] {
        background: var(--tt-card);
        color: var(--primary-text-color);
        box-shadow:
          0 1px 3px rgba(0, 0, 0, 0.14),
          inset 0 0 0 1px color-mix(in srgb, var(--divider-color) 70%, transparent);
      }
      .lp-tab:focus {
        outline: none;
      }
      .lp-tab:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 1px;
      }
      .lp-panel {
        padding: 16px 20px 4px;
      }
      .lp-panel:focus {
        outline: none;
      }
      .lp-panel:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: -2px;
      }
      .lp.unavailable .lp-panel {
        opacity: 0.45;
        pointer-events: none;
      }
      .lp-offline {
        display: flex;
        align-items: center;
        gap: 10px;
        margin: 12px 20px 0;
        padding: 10px 12px;
        border-radius: 12px;
        background: color-mix(in srgb, var(--primary-text-color) 6%, transparent);
        font-size: 13px;
        line-height: 17px;
        color: var(--secondary-text-color);
      }
      .lp-offline ha-icon {
        flex: none;
        --mdc-icon-size: 18px;
        color: var(--warning-color, var(--secondary-text-color));
      }
      .lp-offline-msg {
        flex: 1;
        min-width: 0;
      }
      .lp-retry {
        flex: none;
        border: 1px solid var(--divider-color);
        border-radius: 999px;
        padding: 5px 12px;
        background: var(--tt-card);
        color: var(--primary-color);
        font: inherit;
        font-size: 12.5px;
        font-weight: 600;
        cursor: pointer;
        -webkit-tap-highlight-color: transparent;
        transition: background 140ms, border-color 140ms;
      }
      .lp-retry:hover:not(:disabled) {
        border-color: color-mix(in srgb, var(--primary-color) 45%, var(--divider-color));
      }
      .lp-retry:disabled {
        opacity: 0.55;
        cursor: default;
      }
      .lp-retry:focus {
        outline: none;
      }
      .lp-retry:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      /* Colour wheel */
      .lp-wheel-wrap {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 16px;
      }
      .lp-wheel {
        position: relative;
        width: 216px;
        height: 216px;
        border-radius: 50%;
        touch-action: none;
        cursor: crosshair;
        background:
          radial-gradient(circle, #fff 0%, rgba(255, 255, 255, 0) 70%),
          conic-gradient(from 90deg, #ff0000, #ffff00, #00ff00, #00ffff, #0000ff, #ff00ff, #ff0000);
        box-shadow:
          0 4px 18px rgba(0, 0, 0, 0.2),
          inset 0 0 0 1px rgba(0, 0, 0, 0.14);
      }
      .lp-wheel:focus {
        outline: none;
      }
      .lp-wheel:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .lp-thumb {
        position: absolute;
        width: 28px;
        height: 28px;
        border-radius: 50%;
        box-sizing: border-box;
        border: 3px solid #fff;
        transform: translate(-50%, -50%);
        pointer-events: none;
        box-shadow:
          0 2px 8px rgba(0, 0, 0, 0.36),
          inset 0 0 0 1px rgba(0, 0, 0, 0.14);
      }
      .lp-swatches {
        display: flex;
        flex-wrap: wrap;
        justify-content: center;
        gap: 10px;
        width: 100%;
      }
      .lp-sw {
        width: 32px;
        height: 32px;
        border-radius: 50%;
        border: 0;
        padding: 0;
        cursor: pointer;
        box-shadow:
          0 2px 6px rgba(0, 0, 0, 0.2),
          inset 0 0 0 2px rgba(255, 255, 255, 0.55);
        -webkit-tap-highlight-color: transparent;
        transition: scale 90ms;
      }
      .lp-sw:active:not(:disabled) {
        scale: 0.92;
      }
      .lp-sw:focus {
        outline: none;
      }
      .lp-sw:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      /* Temp */
      .lp-temp-wrap {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 14px;
      }
      .lp-ct-disc {
        position: relative;
        width: 216px;
        height: 216px;
        border-radius: 50%;
        touch-action: none;
        cursor: crosshair;
        background: var(--ct-grad);
        box-shadow:
          0 4px 18px rgba(0, 0, 0, 0.2),
          inset 0 0 0 1px rgba(0, 0, 0, 0.14);
      }
      .lp-ct-disc:focus {
        outline: none;
      }
      .lp-ct-disc:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .lp-k-val {
        text-align: center;
        font-size: 15px;
        font-weight: 600;
        line-height: 20px;
        color: var(--secondary-text-color);
        font-variant-numeric: tabular-nums;
      }
      .lp-k-chips {
        display: flex;
        flex-wrap: wrap;
        justify-content: center;
        gap: 8px;
      }
      .lp-k-chip {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 6px 11px;
        border-radius: 999px;
        border: 1px solid var(--divider-color);
        background: var(--tt-card);
        color: var(--primary-text-color);
        font: inherit;
        font-size: 12.5px;
        font-weight: 500;
        cursor: pointer;
        -webkit-tap-highlight-color: transparent;
        transition: border-color 140ms, background 140ms;
      }
      .lp-k-chip[aria-pressed="true"] {
        border-color: var(--primary-color);
        color: var(--primary-color);
        background: color-mix(in srgb, var(--primary-color) 11%, var(--tt-card));
      }
      .lp-k-chip:focus {
        outline: none;
      }
      .lp-k-chip:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .lp-k-dot {
        width: 12px;
        height: 12px;
        border-radius: 50%;
        flex: none;
        box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.18);
      }
      .lp-k-num {
        font-size: 11.5px;
        color: var(--secondary-text-color);
        font-variant-numeric: tabular-nums;
      }
      .lp-k-chip[aria-pressed="true"] .lp-k-num {
        color: color-mix(in srgb, var(--primary-color) 80%, var(--secondary-text-color));
      }
      /* Effects */
      .lp-fx-grid {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(106px, 1fr));
        gap: 8px;
      }
      .lp-fx-btn {
        display: flex;
        align-items: center;
        gap: 8px;
        padding: 10px 10px;
        border-radius: 12px;
        border: 1px solid var(--divider-color);
        background: var(--tt-card);
        color: var(--primary-text-color);
        font: inherit;
        font-size: 13px;
        font-weight: 500;
        cursor: pointer;
        text-align: left;
        min-width: 0;
        --mdc-icon-size: 18px;
        -webkit-tap-highlight-color: transparent;
        transition: border-color 140ms, background 140ms, box-shadow 140ms;
      }
      .lp-fx-btn span {
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
        min-width: 0;
      }
      .lp-fx-btn ha-icon {
        flex: none;
        color: var(--secondary-text-color);
      }
      .lp-fx-btn[aria-pressed="true"] {
        border-color: var(--primary-color);
        background: color-mix(in srgb, var(--primary-color) 12%, var(--tt-card));
        box-shadow: 0 2px 8px -3px color-mix(in srgb, var(--primary-color) 45%, transparent);
      }
      .lp-fx-btn[aria-pressed="true"] ha-icon {
        color: var(--primary-color);
      }
      .lp-fx-btn.has-img {
        padding: 7px 10px 7px 8px;
        gap: 7px;
      }
      .lp-fx-thumb {
        position: relative;
        width: 26px;
        height: 26px;
        border-radius: 50%;
        flex: none;
        overflow: hidden;
        display: grid;
        place-items: center;
        background: color-mix(in srgb, var(--primary-text-color) 8%, transparent);
        box-shadow:
          0 1px 4px rgba(0, 0, 0, 0.28),
          inset 0 0 0 1px rgba(255, 255, 255, 0.22);
      }
      .lp-fx-img {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
        object-fit: cover;
        border-radius: 50%;
        opacity: 0;
      }
      .lp-fx-img.ready {
        opacity: 1;
      }
      .lp-fx-btn[aria-pressed="true"] .lp-fx-thumb {
        box-shadow:
          0 0 0 1.5px var(--primary-color),
          0 2px 6px rgba(0, 0, 0, 0.28);
      }
      .lp-fx-btn:focus {
        outline: none;
      }
      .lp-fx-btn:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .lp-fx-ctl {
        margin-top: 14px;
        padding: 12px 14px;
        border-radius: 14px;
        display: flex;
        flex-direction: column;
        gap: 12px;
        background: color-mix(in srgb, var(--primary-text-color) 4%, var(--tt-card));
        border: 1px solid var(--divider-color);
      }
      .lp-fx-row {
        display: flex;
        align-items: center;
        gap: 10px;
      }
      .lp-fx-lbl {
        font-size: 12.5px;
        font-weight: 600;
        color: var(--secondary-text-color);
        flex: none;
        min-width: 48px;
      }
      .lp-fx-presets {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
      }
      .lp-fx-ctl .chip {
        --chip-h: 30px;
        --chip-pad: 4px 11px;
        --chip-r: 15px;
        font-size: 12.5px;
      }
      .lp-fx-row .lp-pct {
        min-width: 52px;
      }
      .lp-fx-stop {
        align-self: flex-start;
        border: 1px solid var(--divider-color);
        border-radius: 999px;
        padding: 6px 14px;
        background: var(--tt-card);
        color: var(--primary-text-color);
        font: inherit;
        font-size: 13px;
        font-weight: 500;
        cursor: pointer;
      }
      .lp-fx-stop:hover:not(:disabled) {
        border-color: var(--error-color, #db4437);
        color: var(--error-color, #db4437);
      }
      .lp-fx-stop:focus {
        outline: none;
      }
      .lp-fx-stop:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      /* Scenes */
      .lp-scenes {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 10px;
      }
      .lp-scenes > scenic-zha-scene-tile {
        height: 118px;
        min-width: 0;
      }
      @media (max-width: 600px) {
        .lp-head {
          padding-top: 10px;
        }
      }
      @media (prefers-reduced-motion: reduce) {
        .lp-head,
        .lp-tab,
        .lp-sw {
          transition: none !important;
        }
      }
    `
    ];
    static properties = {
      hass: { attribute: false },
      zone: { attribute: false },
      lamp: { attribute: false },
      host: { attribute: false },
      _tab: { state: true },
      _pinging: { state: true },
      _libraryLoaded: { state: true },
      _syncRev: { state: true }
    };
    zid;
    entityId;
    sheet;
    _closed;
    _wheelPointer;
    _ctPointer;
    _ctX;
    _briCtl;
    _hsCtl;
    _ctCtl;
    _fxSpeedCtl;
    _cmdSeq;
    _clearingEffect;
    _libraryLoading;
    _presetsByBase;
    _basesByKey;
    _selectedEffectBase;
    _pendingEffect;
    _fxDraft;
    _fxSpeedTouched;
    _sceneTiles;
    _scenesSig;
    _caps;
    _failedEffectImages;
    constructor(hass, zone, lamp, { host = null } = {}) {
      super();
      this.hass = null;
      this.zone = null;
      this.lamp = null;
      this.host = null;
      this._tab = null;
      this._pinging = false;
      this._libraryLoaded = false;
      this._syncRev = 0;
      this.zid = "";
      this.entityId = "";
      this.sheet = null;
      this._closed = false;
      this._wheelPointer = null;
      this._ctPointer = null;
      this._ctX = null;
      const expire = () => this._sync();
      this._briCtl = makeThrottledControl((pct) => this._sendBrightness(pct), { onExpire: expire });
      this._hsCtl = makeThrottledControl(
        (hs) => this._sendLightCommand({ hs_color: [Math.round(hs.h * 10) / 10, Math.round(hs.s * 10) / 10] }),
        { onExpire: expire }
      );
      this._ctCtl = makeThrottledControl(
        (k2) => this._sendLightCommand({ color_temp_kelvin: k2 }),
        {
          onExpire: () => {
            this._ctX = null;
            this._sync();
          }
        }
      );
      this._fxSpeedCtl = makeThrottledControl((draft) => this._sendEffect(draft), { holdMs: 0 });
      this._cmdSeq = 0;
      this._clearingEffect = null;
      this._libraryLoading = false;
      this._presetsByBase = /* @__PURE__ */ new Map();
      this._basesByKey = /* @__PURE__ */ new Map();
      this._selectedEffectBase = null;
      this._pendingEffect = null;
      this._fxDraft = null;
      this._fxSpeedTouched = false;
      this._sceneTiles = [];
      this._scenesSig = null;
      this._caps = null;
      this._failedEffectImages = /* @__PURE__ */ new Set();
      if (hass !== void 0 || zone !== void 0 || lamp !== void 0) {
        this.configure(hass ?? null, zone ?? null, lamp ?? null, { host });
      }
    }
    configure(hass, zone, lamp, { host = null } = {}) {
      this.hass = hass;
      this.zone = zone;
      this.zid = String(zone?.zone_id ?? "");
      this.lamp = lamp;
      this.entityId = lamp?.entity_id || "";
      this.host = host;
    }
    _entityState() {
      return this.hass?.states?.[this.entityId] || null;
    }
    _lampName() {
      return this.lamp?.name || this._entityState()?.attributes?.friendly_name || this.entityId;
    }
    _zoneScenes() {
      const list = shared.data?.zone_scenes?.[this.zid] ?? this.zone?.scenes;
      return Array.isArray(list) ? list : [];
    }
    _activeEffect() {
      const raw = shared.data?.lamp_effects?.[this.entityId];
      return typeof raw === "string" && raw ? raw : null;
    }
    _effectBaseName(base) {
      return base in EFFECT_META ? effectName(base, this.hass) : this._basesByKey.get(base)?.name || effectName(base, this.hass);
    }
    _effectBaseIcon(base) {
      const entry = this._basesByKey.get(base);
      return (entry ? sceneIcon(entry) : null) || EFFECT_META[base]?.icon || "mdi:shimmer";
    }
    _effectBaseImage(base) {
      return sceneImageUrl(this._basesByKey.get(base)) || sceneImageUrl(this._zoneScenes().find((s4) => s4.kind === "effect" && s4.key === base)) || null;
    }
    _currentBrightnessPct() {
      if (this._briCtl.value != null) return this._briCtl.value;
      const st = this._entityState();
      if (st?.state === "on" && typeof st.attributes?.brightness === "number") {
        return Math.max(1, Math.min(100, Math.round(st.attributes.brightness / 255 * 100)));
      }
      return null;
    }
    _liveRgb(entityState, shownOn) {
      if (this._hsCtl.value) return hsvToRgb(this._hsCtl.value.h, this._hsCtl.value.s / 100, 255);
      if (this._ctCtl.value != null) return shownColour(kelvinToRgb(this._ctCtl.value) || AMBER);
      if (!shownOn) return [...AMBER];
      const liveRgb = stateRgb(entityState);
      if (liveRgb) return shownColour(liveRgb);
      const own = lampScene(this.entityId);
      if (own) return barColourState(own, entityState, []).rgb;
      return [...AMBER];
    }
    open() {
      const st = this._entityState();
      this._caps = lampCapabilities(this.lamp, st, this.zone);
      const activeEffect = this._activeEffect();
      this._tab = initialPickerTab(this._caps, st, {
        activeEffect,
        hasScenes: this._zoneScenes().length > 0
      });
      if (activeEffect) {
        this._selectedEffectBase = activeEffect;
        this._fxDraft = this._draftFromPreset(activeEffect, this._basesByKey.get(activeEffect));
      }
      this.sheet = openSheet({ title: "", label: this._lampName(), body: this, footer: null, wide: false });
      this.sheet.addEventListener("close", () => this._cleanup(), { once: true });
      openPickers.add(this);
      if (this.hass) watchShared(this.hass, this);
      if (this._closed) return;
      this._sync();
      if (this._tab === "effects") void this._ensureLibrary();
    }
    _cancelPendingTimers() {
      this._briCtl.cancel();
      this._hsCtl.cancel();
      this._ctCtl.cancel();
      this._fxSpeedCtl.cancel();
      this._clearPendingEffect();
      this._wheelPointer = null;
      this._ctPointer = null;
      this._ctX = null;
    }
    _cleanup() {
      this._closed = true;
      openPickers.delete(this);
      unwatchShared(this);
      this._cancelPendingTimers();
      this._sceneTiles = [];
      this.sheet = null;
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      if (!this._closed) {
        this._cleanup();
      }
    }
    setHass(hass) {
      if (this._closed || !hass || this.hass === hass) return;
      this.hass = hass;
      for (const tile of this._sceneTiles) tile.hass = hass;
      this._sync();
    }
    refreshShared() {
      this._sharedChanged();
    }
    _sharedChanged() {
      if (this._closed) return;
      if (lastSetup) {
        const freshZone = findZone(lastSetup, { zone_id: this.zid });
        const freshLamp = freshZone && (freshZone.lamps || []).find((l4) => l4.entity_id === this.entityId);
        if (!freshZone || !freshLamp) {
          this.sheet?.close();
          return;
        }
        this.zone = freshZone;
        this.lamp = freshLamp;
      }
      for (const tile of this._sceneTiles) tile.refreshShared?.();
      this._sync();
    }
    async _ensureLibrary() {
      if (this._libraryLoaded || this._libraryLoading || !this.hass) return;
      this._libraryLoading = true;
      try {
        const res = await this.hass.callWS({ type: `${DOMAIN}/library`, zone_id: this.zid });
        if (this._closed) return;
        const { basesByKey, presetsByBase } = indexLibraryEffects(res?.scenes);
        this._basesByKey = basesByKey;
        this._presetsByBase = presetsByBase;
        preloadSceneImages(basesByKey.values());
        this._libraryLoaded = true;
        if (this._fxDraft && !this._fxDraft.fromLibrary) {
          const base = this._fxDraft.base;
          const preset = this._effectPresets(base)[0] || this._basesByKey.get(base);
          if (preset) {
            const prevSpeed = this._fxDraft.speed;
            const nextDraft = this._draftFromPreset(base, preset);
            if (this._fxSpeedCtl.dragging || this._fxSpeedTouched) nextDraft.speed = prevSpeed;
            this._fxDraft = nextDraft;
          }
        }
        this._sync();
      } catch {
      } finally {
        this._libraryLoading = false;
      }
    }
    _isOffline() {
      return isLightOffline(this.entityId, this._entityState());
    }
    async _pingLamp() {
      if (this._closed || !this.hass || this._pinging) return;
      this._pinging = true;
      this._sync();
      try {
        const res = await this.hass.callWS({ type: `${DOMAIN}/ping_lamp`, entity_id: this.entityId });
        if (this._closed) return;
        if (res?.reachable) {
          clearLocalUnresponsive(this.entityId);
        } else {
          markLightUnresponsive(this.hass, this.entityId, { report: false });
          toast(t3("picker_still_not_responding", this.hass, { name: this._lampName() }));
        }
      } catch (err) {
        if (!this._closed) toast(errorText(err));
      } finally {
        this._pinging = false;
        if (!this._closed) this._sync();
      }
    }
    async _exitEffectIfActive(force = false) {
      if (!force && !this._activeEffect()) return true;
      if (!this.hass) return false;
      const hass = this.hass;
      if (!this._clearingEffect) {
        this._clearingEffect = Promise.resolve(
          hass.callWS({
            type: `${DOMAIN}/set_lamp_effect`,
            zone_id: this.zid,
            entity_id: this.entityId,
            base: null
          })
        ).then(
          () => {
            if (shared.data?.lamp_effects) delete shared.data.lamp_effects[this.entityId];
            return true;
          },
          (err) => {
            toast(errorText(err));
            if (isDeliveryError(err)) markLightUnresponsive(hass, this.entityId, { report: false });
            return false;
          }
        ).finally(() => {
          this._clearingEffect = null;
        });
      }
      return this._clearingEffect;
    }
    async _sendLightCommand(data) {
      if (this._closed || !this.hass || this._isOffline()) return;
      this._fxSpeedCtl.cancel();
      const seq = ++this._cmdSeq;
      const hadPendingEffect = Boolean(this._pendingEffect?.base);
      this._clearPendingEffect();
      const ok = await this._exitEffectIfActive(hadPendingEffect);
      if (!ok || seq !== this._cmdSeq || this._closed || !this.hass) return;
      try {
        await this.hass.callService("light", "turn_on", data, { entity_id: this.entityId });
      } catch (err) {
        toast(errorText(err));
        if (isDeliveryError(err)) markLightUnresponsive(this.hass, this.entityId);
      }
    }
    _sendBrightness(pct) {
      if (this._closed || !this.hass || this._isOffline()) return;
      const hass = this.hass;
      const brightness = pctToBri(pct, Boolean(this.lamp?.signify));
      catchToast(hass.callService("light", "turn_on", { brightness }, { entity_id: this.entityId }), (err) => {
        if (isDeliveryError(err)) markLightUnresponsive(hass, this.entityId);
      });
    }
    _clearPendingEffect() {
      if (this._pendingEffect?.timer != null) clearTimeout(this._pendingEffect.timer);
      this._pendingEffect = null;
    }
    _effectiveEffect(serverEffect, unavailable = false) {
      const serverBase = serverEffect || null;
      if (unavailable) return null;
      if (this._pendingEffect) {
        if (serverBase === this._pendingEffect.base) {
          this._clearPendingEffect();
        } else {
          return this._pendingEffect.base;
        }
      }
      return serverBase;
    }
    _dispatchEffect(msg, base) {
      if (!this.hass) return;
      const hass = this.hass;
      const seq = ++this._cmdSeq;
      this._clearPendingEffect();
      this._pendingEffect = { base, seq, timer: null };
      const req = Promise.resolve(hass.callWS(msg)).then(() => {
        if (this._pendingEffect?.seq !== seq || this._closed) return;
        const timer = setTimeout(() => {
          if (this._pendingEffect?.seq !== seq) return;
          this._pendingEffect = null;
          if (!this._closed) this._sync();
        }, 1200);
        timer?.unref?.();
        this._pendingEffect.timer = timer;
      });
      catchToast(req, (err) => {
        const rolledBack = this._pendingEffect?.seq === seq;
        if (rolledBack) this._clearPendingEffect();
        if (isDeliveryError(err)) markLightUnresponsive(hass, this.entityId, { report: false });
        if (rolledBack && !this._closed) this._sync();
      });
    }
    _sendEffect(draft) {
      if (this._closed || !this.hass || !draft?.base || this._isOffline()) return;
      const bri = this._currentBrightnessPct();
      this._dispatchEffect(
        {
          type: `${DOMAIN}/set_lamp_effect`,
          zone_id: this.zid,
          entity_id: this.entityId,
          base: draft.base,
          speed: draft.speed,
          ...bri ? { brightness: bri } : {},
          ...effectColourPayload(draft)
        },
        draft.base
      );
    }
    _stopEffect() {
      if (this._closed || !this.hass || this._isOffline()) return;
      this._fxSpeedCtl.cancel();
      this._dispatchEffect(
        {
          type: `${DOMAIN}/set_lamp_effect`,
          zone_id: this.zid,
          entity_id: this.entityId,
          base: null
        },
        null
      );
      this._sync();
    }
    _effectPresets(base) {
      return filterEffectPresets(this._presetsByBase.get(base), base, Boolean(this._caps?.hasColor));
    }
    _draftFromPreset(base, preset) {
      const caps = this._caps || { hasColor: true, hasCt: true, ctMin: CT_MIN_KELVIN, ctMax: CT_MAX_KELVIN };
      const range = effectSpeedRange(this._basesByKey.get(base) || preset);
      const ct = colorTempFromScene(preset);
      const useWhite = Boolean(ct);
      const kelvin = ct ? Math.max(caps.ctMin, Math.min(caps.ctMax, Math.round(ct.kelvin))) : void 0;
      const rawXy = preset?.xy_colors?.[0];
      const xy = !useWhite && caps.hasColor && Array.isArray(rawXy) && rawXy.length === 2 ? [rawXy[0], rawXy[1]] : null;
      const fallbackRgbs = !useWhite && caps.hasColor && !xy && preset ? sceneRgbColors(preset) : [];
      const rgb = Array.isArray(fallbackRgbs[0]) && fallbackRgbs[0].length >= 3 ? [fallbackRgbs[0][0], fallbackRgbs[0][1], fallbackRgbs[0][2]] : null;
      const speed = (this._fxSpeedTouched || this._fxSpeedCtl.dragging) && typeof this._fxDraft?.speed === "number" && this._fxDraft.base === base ? this._fxDraft.speed : range.def;
      return { base, speed, white: useWhite, kelvin, xy, rgb, fromLibrary: Boolean(preset) };
    }
    _selectTab(id) {
      if (this._tab === id) return;
      this._tab = id;
      if (id === "effects") void this._ensureLibrary();
      this._sync();
    }
    _sync() {
      if (this._closed) return;
      this._syncRev += 1;
    }
    _onHeaderToggle = () => {
      const st = this._entityState();
      if (!this.hass || this._isOffline()) return;
      const hass = this.hass;
      ++this._cmdSeq;
      this._cancelPendingTimers();
      const nextSvc = st?.state === "on" ? "turn_off" : "turn_on";
      catchToast(hass.callService("light", nextSvc, {}, { entity_id: this.entityId }), (err) => {
        if (isDeliveryError(err)) markLightUnresponsive(hass, this.entityId);
      });
      this._sync();
    };
    _onSettingsClick = () => {
      const target = (this.host?.isConnected ? this.host : null) || document.querySelector("home-assistant");
      const entityId = this.entityId;
      this.sheet?.close();
      target?.dispatchEvent(
        new CustomEvent("hass-more-info", {
          bubbles: true,
          composed: true,
          detail: { entityId }
        })
      );
    };
    _onCloseClick = () => {
      this.sheet?.close();
    };
    _onBriInput = (ev) => {
      const slider = ev.currentTarget;
      const val = Math.max(1, Math.min(100, Math.round(Number(slider.value) || 1)));
      this._briCtl.input(val);
      this._sync();
    };
    _onBriChange = (ev) => {
      const slider = ev.currentTarget;
      const val = Math.max(1, Math.min(100, Math.round(Number(slider.value) || 1)));
      this._briCtl.commit(val);
      this._sync();
    };
    _currentHs(st = this._entityState()) {
      const hs = this._hsCtl.value;
      if (hs) return hs;
      const attrs = st?.attributes;
      const liveColor = attrs?.color_mode === "xy" ? stateRgb(st) : null;
      if (liveColor) {
        const [h3, s4] = rgbToHsv(liveColor);
        return { h: h3, s: s4 * 100 };
      }
      if (Array.isArray(attrs?.hs_color) && attrs.hs_color.length >= 2) {
        return { h: Number(attrs.hs_color[0]) || 0, s: Number(attrs.hs_color[1]) || 0 };
      }
      const fallback = stateRgb(st);
      if (fallback) {
        const [h3, s4] = rgbToHsv(fallback);
        return { h: h3, s: s4 * 100 };
      }
      return { h: 35, s: 60 };
    }
    _onTabKeyDown = (ev) => {
      if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight" && ev.key !== "Home" && ev.key !== "End") return;
      const tabBar = ev.currentTarget;
      const buttons = [...tabBar.querySelectorAll('[role="tab"]:not([hidden])')];
      const idx = buttons.indexOf(ev.target);
      if (idx < 0 || buttons.length < 2) return;
      ev.preventDefault();
      let nextIdx;
      if (ev.key === "Home") nextIdx = 0;
      else if (ev.key === "End") nextIdx = buttons.length - 1;
      else nextIdx = (idx + (ev.key === "ArrowRight" ? 1 : -1) + buttons.length) % buttons.length;
      const next = buttons[nextIdx];
      next.focus();
      next.click();
    };
    _pickWheel(wheel, ev, commit = false) {
      const rect = wheel.getBoundingClientRect();
      const r5 = rect.width / 2;
      if (!(r5 > 0)) return;
      const hs = wheelPointToHs(ev.clientX - (rect.left + r5), ev.clientY - (rect.top + r5), r5);
      if (commit) this._hsCtl.commit(hs);
      else this._hsCtl.input(hs, { drag: false });
      this._sync();
    }
    _onWheelPointerDown = (ev) => {
      if (ev.button !== 0 || this._isOffline()) return;
      ev.preventDefault();
      const wheel = ev.currentTarget;
      this._wheelPointer = ev.pointerId;
      try {
        wheel.setPointerCapture(ev.pointerId);
      } catch {
      }
      this._pickWheel(wheel, ev, false);
    };
    _onWheelPointerMove = (ev) => {
      if (this._wheelPointer !== ev.pointerId) return;
      this._pickWheel(ev.currentTarget, ev, false);
    };
    _onWheelPointerEnd = (ev) => {
      if (this._wheelPointer !== ev.pointerId) return;
      this._wheelPointer = null;
      if (ev.type === "pointerup") {
        this._pickWheel(ev.currentTarget, ev, true);
      } else {
        this._hsCtl.cancel();
        this._sync();
      }
    };
    _onWheelKeyDown = (ev) => {
      if (this._isOffline()) return;
      const hs = this._currentHs();
      const hueStep = ev.shiftKey ? 2 : 10;
      const wrapHue = (h3) => (h3 % 360 + 360) % 360;
      const clampSat = (s4) => Math.max(0, Math.min(100, s4));
      let nextHs;
      if (ev.key === "ArrowLeft") {
        nextHs = { h: wrapHue(hs.h - hueStep), s: hs.s };
      } else if (ev.key === "ArrowRight") {
        nextHs = { h: wrapHue(hs.h + hueStep), s: hs.s };
      } else if (ev.key === "ArrowUp") {
        nextHs = { h: hs.h, s: clampSat(hs.s + 10) };
      } else if (ev.key === "ArrowDown") {
        nextHs = { h: hs.h, s: clampSat(hs.s - 10) };
      } else if (ev.key === "Home") {
        nextHs = { h: hs.h, s: 0 };
      } else if (ev.key === "End") {
        nextHs = { h: hs.h, s: 100 };
      } else {
        return;
      }
      ev.preventDefault();
      this._hsCtl.commit(nextHs);
      this._sync();
    };
    _onSwatchClick = (sw) => {
      if (this._isOffline()) return;
      this._hsCtl.commit({ h: sw.hs[0], s: sw.hs[1] });
      this._sync();
    };
    _pickCt(disc, ev, commit = false) {
      const caps = this._caps;
      if (!caps) return;
      const rect = disc.getBoundingClientRect();
      const r5 = rect.width / 2;
      if (!(r5 > 0)) return;
      const { kelvin, xPct } = ctDiscPointToKelvin(
        ev.clientX - (rect.left + r5),
        ev.clientY - (rect.top + r5),
        r5,
        caps.ctMin,
        caps.ctMax
      );
      this._ctX = xPct;
      if (commit) this._ctCtl.commit(kelvin);
      else this._ctCtl.input(kelvin);
      this._sync();
    }
    _onDiscPointerDown = (ev) => {
      if (ev.button !== 0 || this._isOffline()) return;
      ev.preventDefault();
      const disc = ev.currentTarget;
      this._ctPointer = ev.pointerId;
      try {
        disc.setPointerCapture(ev.pointerId);
      } catch {
      }
      this._pickCt(disc, ev, false);
    };
    _onDiscPointerMove = (ev) => {
      if (this._ctPointer !== ev.pointerId) return;
      this._pickCt(ev.currentTarget, ev, false);
    };
    _onDiscPointerEnd = (ev) => {
      if (this._ctPointer !== ev.pointerId) return;
      this._ctPointer = null;
      if (ev.type === "pointerup") {
        this._pickCt(ev.currentTarget, ev, true);
      } else {
        this._ctCtl.cancel();
        this._sync();
      }
    };
    _onDiscKeyDown = (ev) => {
      if (this._isOffline() || !this._caps) return;
      const cur = this._ctCtl.value ?? this._entityState()?.attributes?.color_temp_kelvin ?? 2700;
      let nextFrac;
      if (ev.key === "ArrowUp" || ev.key === "ArrowLeft") {
        nextFrac = kelvinToCtSliderFraction(cur, this._caps.ctMin, this._caps.ctMax) - 0.02;
      } else if (ev.key === "ArrowDown" || ev.key === "ArrowRight") {
        nextFrac = kelvinToCtSliderFraction(cur, this._caps.ctMin, this._caps.ctMax) + 0.02;
      } else if (ev.key === "PageUp") {
        nextFrac = kelvinToCtSliderFraction(cur, this._caps.ctMin, this._caps.ctMax) - 0.1;
      } else if (ev.key === "PageDown") {
        nextFrac = kelvinToCtSliderFraction(cur, this._caps.ctMin, this._caps.ctMax) + 0.1;
      } else if (ev.key === "Home") {
        nextFrac = 0;
      } else if (ev.key === "End") {
        nextFrac = 1;
      } else {
        return;
      }
      ev.preventDefault();
      this._ctX = null;
      this._ctCtl.commit(ctSliderFractionToKelvin(nextFrac, this._caps.ctMin, this._caps.ctMax));
      this._sync();
    };
    _onCtChipClick = (kelvin) => {
      if (this._isOffline()) return;
      this._ctX = null;
      this._ctCtl.commit(kelvin);
      this._sync();
    };
    _onSelectEffect = (base) => {
      if (this._isOffline()) return;
      this._fxSpeedCtl.cancel();
      this._selectedEffectBase = base;
      this._fxSpeedTouched = false;
      const presets = this._effectPresets(base);
      this._fxDraft = this._draftFromPreset(base, presets[0] || this._basesByKey.get(base));
      this._sendEffect(this._fxDraft);
      this._sync();
    };
    _onEffectImgLoad = (imgUrl) => {
      if (!decodedSceneImages.has(imgUrl)) {
        decodedSceneImages.add(imgUrl);
        this._sync();
      }
    };
    _onEffectImgError = (imgUrl) => {
      if (!this._failedEffectImages.has(imgUrl)) {
        this._failedEffectImages.add(imgUrl);
        this._sync();
      }
    };
    _onSelectPreset = (preset) => {
      if (this._isOffline()) return;
      const chosenBase = this._fxDraft?.base || this._selectedEffectBase;
      if (!chosenBase) return;
      this._fxSpeedCtl.cancel();
      this._fxDraft = this._draftFromPreset(chosenBase, preset);
      this._sendEffect(this._fxDraft);
      this._sync();
    };
    _onEffectSpeedInput = (step) => {
      if (!this._fxDraft) return;
      const range = effectSpeedRange(this._basesByKey.get(this._fxDraft.base));
      this._fxSpeedTouched = true;
      this._fxDraft.speed = effectSpeedFromStep(step, range);
      this._fxSpeedCtl.input(this._fxDraft);
      this._sync();
    };
    _onEffectSpeedChange = (step) => {
      if (!this._fxDraft) return;
      const range = effectSpeedRange(this._basesByKey.get(this._fxDraft.base));
      this._fxSpeedTouched = true;
      this._fxDraft.speed = effectSpeedFromStep(step, range);
      this._fxSpeedCtl.commit(this._fxDraft, { hold: false });
      this._sync();
    };
    _onStopEffect = () => {
      this._stopEffect();
    };
    _syncSceneTiles(zoneScenes) {
      const layout = shared.data?.layouts?.[this.zid];
      const { order } = sceneOrder(
        zoneScenes.map((s4) => s4.key),
        layout
      );
      const byKey = new Map(zoneScenes.map((s4) => [s4.key, s4]));
      const ordered = order.map((k2) => byKey.get(k2)).filter((s4) => Boolean(s4));
      const singleRoom = !this.zone?.umbrella && (this.zone?.lamps?.length ?? 0) === 1;
      const target = singleRoom ? { kind: "room" } : { kind: "lamp", entity_id: this.entityId };
      const sig = JSON.stringify([target, ordered]);
      if (sig !== this._scenesSig) {
        this._scenesSig = sig;
        const existing = new Map(this._sceneTiles.map((t6) => [t6.scene?.key ?? t6._sceneKey, t6]));
        this._sceneTiles = ordered.map((scene) => {
          const config = {
            type: "custom:scenic-zha-scene-tile",
            zone_id: this.zid,
            scene,
            select_entity_id: this.zone?.select_entity_id || null,
            room_light: this.zone?.light_entity_id || null,
            ...singleRoom ? { member_entities: [this.entityId] } : {},
            dynamic_switch: this.zone?.dynamic_switch_entity_id || null,
            target
          };
          const tile = existing.get(scene.key) || document.createElement("scenic-zha-scene-tile");
          tile._sceneKey = scene.key;
          tile.setConfig(config);
          if (this.hass) tile.hass = this.hass;
          return tile;
        });
      }
      return this._sceneTiles;
    }
    willUpdate(_changed) {
      if (this._closed || !this.entityId) return;
      const st = this._entityState();
      const caps = this._caps = lampCapabilities(this.lamp, st, this.zone);
      const zoneScenes = this._zoneScenes();
      const availableTabs = [];
      if (caps.hasColor) availableTabs.push("color");
      if (caps.hasCt) availableTabs.push("temp");
      if (caps.hasEffects) availableTabs.push("effects");
      if (zoneScenes.length > 0) availableTabs.push("scenes");
      if (!this._tab || !availableTabs.includes(this._tab)) {
        this._tab = availableTabs[0] || null;
        if (this._tab === "effects") void this._ensureLibrary();
      }
      if (this._tab === "scenes") {
        this._syncSceneTiles(zoneScenes);
      }
    }
    updated(_changed) {
      if (this._tab === "effects") {
        const imgs = this.renderRoot.querySelectorAll("img.lp-fx-img:not(.ready)");
        let added = false;
        for (const img of imgs) {
          const src = img.getAttribute("src");
          if (src && img.complete && img.naturalWidth > 0) {
            decodedSceneImages.add(src);
            added = true;
          }
        }
        if (added) this._sync();
      }
    }
    render() {
      if (this._closed || !this.entityId) return A;
      const st = this._entityState();
      const caps = this._caps = this._caps || lampCapabilities(this.lamp, st, this.zone);
      const zoneScenes = this._zoneScenes();
      const stUnavailable = isStateUnavailable(st);
      const unresponsive = !stUnavailable && isLampUnresponsive(this.entityId, st);
      const unavailable = stUnavailable || unresponsive;
      const actualOn = st?.state === "on";
      const shownOn = !unavailable && (actualOn || this._briCtl.dragging || this._wheelPointer != null || this._ctPointer != null || this._ctCtl.dragging);
      const serverEffect = shownOn ? this._activeEffect() : null;
      const activeEffect = this._effectiveEffect(serverEffect, unavailable);
      const rgb = this._liveRgb(st, shownOn);
      const label = this._lampName();
      const headIcon = st?.attributes?.icon || (unavailable ? unresponsive ? "mdi:lightbulb-alert-outline" : "mdi:lightbulb-off-outline" : shownOn ? "mdi:lightbulb" : "mdi:lightbulb-outline");
      const livePct = this._currentBrightnessPct();
      let subtitle;
      if (unavailable) {
        subtitle = unresponsive ? t3("state_not_responding", this.hass) : t3("state_unavailable", this.hass);
      } else if (!shownOn) {
        subtitle = t3("state_off", this.hass);
      } else {
        const pctStr = caps.dimmable && livePct ? `${livePct}%` : null;
        let detail = null;
        if (activeEffect) {
          detail = this._effectBaseName(activeEffect);
        } else {
          const own = lampScene(this.entityId);
          const singleRoom = !this.zone?.umbrella && (this.zone?.lamps?.length ?? 0) === 1;
          const roomSc = singleRoom ? activeZoneScene(this.hass, this.zid, this.zone?.select_entity_id, this.zone?.scenes) : null;
          if (own?.name) detail = own.name;
          else if (roomSc?.name) detail = roomSc.name;
          else if (this._ctCtl.value != null) detail = `${this._ctCtl.value} K`;
          else if (st?.attributes?.color_mode === "color_temp" && typeof st.attributes?.color_temp_kelvin === "number") {
            detail = `${Math.round(st.attributes.color_temp_kelvin)} K`;
          }
        }
        subtitle = [pctStr, detail].filter(Boolean).join(" · ") || t3("state_on", this.hass);
      }
      const shownPct = shownOn ? livePct ?? 100 : 0;
      const availableTabs = [];
      if (caps.hasColor) availableTabs.push("color");
      if (caps.hasCt) availableTabs.push("temp");
      if (caps.hasEffects) availableTabs.push("effects");
      if (zoneScenes.length > 0) availableTabs.push("scenes");
      const activeTab = this._tab && availableTabs.includes(this._tab) ? this._tab : availableTabs[0] || null;
      const hs = this._currentHs(st);
      const wheelCoords = hsToWheelPct(hs.h, hs.s);
      const wheelThumbRgb = hsvToRgb(hs.h, hs.s / 100, 255);
      const rawK = this._ctCtl.value ?? st?.attributes?.color_temp_kelvin ?? 2700;
      const kelvin = Math.max(caps.ctMin, Math.min(caps.ctMax, Math.round(Number(rawK) || 2700)));
      const stops = [];
      for (let i7 = 0; i7 <= 8; i7++) {
        const sk = ctSliderFractionToKelvin(i7 / 8, caps.ctMin, caps.ctMax);
        stops.push(`rgb(${(kelvinToRgb(sk) || AMBER).join(", ")}) ${Math.round(i7 / 8 * 100)}%`);
      }
      const ctGrad = `linear-gradient(180deg, ${stops.join(", ")})`;
      const ctYPct = kelvinToCtSliderFraction(kelvin, caps.ctMin, caps.ctMax) * 100;
      const maxDx = Math.sqrt(Math.max(0, 2500 - (ctYPct - 50) ** 2));
      const ctXPct = Math.max(50 - maxDx, Math.min(50 + maxDx, this._ctX ?? 50));
      const ctThumbRgb = kelvinToRgb(kelvin) || AMBER;
      const ctChips = kelvinQuickChips(caps.ctMin, caps.ctMax, this.hass);
      const activeBase = this._effectiveEffect(serverEffect, unavailable);
      if (activeBase && !this._fxSpeedCtl.dragging && (!this._fxDraft || this._fxDraft.base !== activeBase)) {
        this._selectedEffectBase = activeBase;
        this._fxSpeedTouched = false;
        const presets = this._effectPresets(activeBase);
        this._fxDraft = this._draftFromPreset(activeBase, presets[0] || this._basesByKey.get(activeBase));
      }
      const rawChosen = activeBase || this._selectedEffectBase;
      const chosenBase = rawChosen && caps.effectKeys.includes(rawChosen) ? rawChosen : null;
      if (chosenBase && (!this._fxDraft || this._fxDraft.base !== chosenBase)) {
        const presets = this._effectPresets(chosenBase);
        this._fxDraft = this._draftFromPreset(chosenBase, presets[0] || this._basesByKey.get(chosenBase));
      }
      const fxPresets = chosenBase ? this._effectPresets(chosenBase) : [];
      const fxRange = chosenBase ? effectSpeedRange(this._basesByKey.get(chosenBase)) : { min: 0, max: 1, def: 0.5 };
      const fxSpdStep = this._fxDraft ? nearestEffectSpeedStep(this._fxDraft.speed, fxRange) : 1;
      const effectButtons = caps.effectKeys.map((base) => {
        const imgUrl = this._effectBaseImage(base);
        return {
          base,
          name: this._effectBaseName(base),
          icon: this._effectBaseIcon(base),
          imgUrl,
          imgFailed: Boolean(imgUrl && this._failedEffectImages.has(imgUrl)),
          imgReady: Boolean(imgUrl && decodedSceneImages.has(imgUrl)),
          active: activeBase === base
        };
      });
      const lpClasses = ["lp", shownOn ? "on" : "", unavailable ? "unavailable" : ""].filter(Boolean).join(" ");
      const lpStyles = {
        "--light-rgb": rgb.join(", "),
        "--bulb-ink": inkFor(rgb)
      };
      const settingsLabel = t3("picker_entity_settings", this.hass);
      const closeLabel = t3("common_close", this.hass);
      return b2`
      <div class=${lpClasses} style=${o5(lpStyles)}>
        <div class="lp-head">
          <button
            type="button"
            class="badge light lp-ic"
            ?disabled=${unavailable}
            aria-pressed=${String(shownOn)}
            aria-label=${t3("state_toggle_name", this.hass, { name: label })}
            @click=${this._onHeaderToggle}
          >
            <ha-icon icon=${headIcon}></ha-icon>
          </button>
          <div class="lp-titles">
            <div class="lp-name">${label}</div>
            <div class="lp-sub">${subtitle}</div>
          </div>
          <button
            type="button"
            class="lp-act"
            title=${settingsLabel}
            aria-label=${settingsLabel}
            @click=${this._onSettingsClick}
          >
            <ha-icon icon="mdi:cog"></ha-icon>
          </button>
          <button
            type="button"
            class="lp-act"
            title=${closeLabel}
            aria-label=${closeLabel}
            @click=${this._onCloseClick}
          >
            <ha-icon icon="mdi:close"></ha-icon>
          </button>
        </div>

        <div class="lp-offline" ?hidden=${!unavailable}>
          <ha-icon icon="mdi:alert-circle-outline"></ha-icon>
          <span class="lp-offline-msg">
            ${unresponsive ? t3("picker_not_responding_msg", this.hass) : t3("picker_offline_msg", this.hass)}
          </span>
          <button
            type="button"
            class="lp-retry"
            ?disabled=${this._pinging}
            @click=${() => void this._pingLamp()}
          >
            ${this._pinging ? t3("picker_checking", this.hass) : t3("picker_retry", this.hass)}
          </button>
        </div>

        <div class="lp-bar" ?hidden=${!caps.dimmable}>
          <input
            type="range"
            class="lp-bri"
            min="1"
            max="100"
            step="1"
            ?disabled=${unavailable}
            aria-label=${t3("state_brightness_of_name", this.hass, { name: label })}
            aria-valuetext=${unavailable ? "—" : shownOn ? `${shownPct}%` : t3("state_off", this.hass)}
            value=${this._briCtl.dragging ? A : String(shownPct || 1)}
            .value=${this._briCtl.dragging ? A : l3(String(shownPct || 1))}
            style=${`--pct: ${shownPct}%`}
            @input=${this._onBriInput}
            @change=${this._onBriChange}
          />
          <span class="lp-pct">${unavailable ? "—" : shownOn ? `${shownPct}%` : t3("state_off", this.hass)}</span>
        </div>

        <div
          class="lp-tabs"
          role="tablist"
          ?hidden=${availableTabs.length < 2}
          @keydown=${this._onTabKeyDown}
        >
          ${TAB_DEFS.map(([id, tabKey, icon]) => {
        const has = availableTabs.includes(id);
        const selected = id === activeTab;
        return b2`
              <button
                type="button"
                class="lp-tab"
                role="tab"
                id=${`lp-tab-${id}`}
                aria-controls=${`lp-panel-${id}`}
                tabindex=${selected ? 0 : -1}
                ?hidden=${!has}
                aria-selected=${String(selected)}
                @click=${() => this._selectTab(id)}
              >
                <ha-icon icon=${icon}></ha-icon>
                <span>${t3(tabKey, this.hass)}</span>
              </button>
            `;
      })}
        </div>

        ${renderColorPanel({
        hidden: activeTab !== "color",
        inert: unavailable,
        unavailable,
        hs,
        thumbLeftPct: wheelCoords.xPct,
        thumbTopPct: wheelCoords.yPct,
        thumbRgb: wheelThumbRgb,
        lang: this.hass,
        onWheelPointerDown: this._onWheelPointerDown,
        onWheelPointerMove: this._onWheelPointerMove,
        onWheelPointerUp: this._onWheelPointerEnd,
        onWheelPointerCancel: this._onWheelPointerEnd,
        onWheelKeyDown: this._onWheelKeyDown,
        onSwatchClick: this._onSwatchClick
      })}

        ${renderTempPanel({
        hidden: activeTab !== "temp",
        inert: unavailable,
        unavailable,
        ctMin: caps.ctMin,
        ctMax: caps.ctMax,
        kelvin,
        ctGrad,
        thumbLeftPct: ctXPct,
        thumbTopPct: ctYPct,
        thumbRgb: ctThumbRgb,
        shownOn,
        chips: ctChips,
        lang: this.hass,
        onDiscPointerDown: this._onDiscPointerDown,
        onDiscPointerMove: this._onDiscPointerMove,
        onDiscPointerUp: this._onDiscPointerEnd,
        onDiscPointerCancel: this._onDiscPointerEnd,
        onDiscKeyDown: this._onDiscKeyDown,
        onChipClick: this._onCtChipClick
      })}

        ${renderEffectsPanel({
        hidden: activeTab !== "effects",
        inert: unavailable,
        unavailable,
        effectButtons,
        chosenBase,
        activeBase,
        presets: fxPresets,
        draft: this._fxDraft,
        hasColor: Boolean(caps.hasColor),
        spdStep: fxSpdStep,
        lang: this.hass,
        onSelectEffect: this._onSelectEffect,
        onImgLoad: this._onEffectImgLoad,
        onImgError: this._onEffectImgError,
        onSelectPreset: this._onSelectPreset,
        onSpeedInput: this._onEffectSpeedInput,
        onSpeedChange: this._onEffectSpeedChange,
        onStopEffect: this._onStopEffect
      })}

        ${renderScenesPanel({
        hidden: activeTab !== "scenes",
        inert: unavailable,
        unavailable,
        tiles: this._sceneTiles,
        lang: this.hass
      })}
      </div>
    `;
    }
  };

  // frontend/src/routines-logic.ts
  function entityDomain(entityId) {
    if (typeof entityId !== "string") return "";
    const dot = entityId.indexOf(".");
    return dot > 0 ? entityId.slice(0, dot) : "";
  }
  var BLUEPRINT_ICONS = {
    wake_up: "mdi:weather-sunset-up",
    evening_lights: "mdi:weather-sunset",
    bedtime: "mdi:weather-night",
    nightlight: "mdi:weather-night",
    coming_home: "mdi:home-import-outline",
    leaving_home: "mdi:home-export-outline",
    away: "mdi:shield-home-outline"
  };
  var WEEKDAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
  var WEEKDAY_KEYS = {
    mon: "routine_day_mon",
    tue: "routine_day_tue",
    wed: "routine_day_wed",
    thu: "routine_day_thu",
    fri: "routine_day_fri",
    sat: "routine_day_sat",
    sun: "routine_day_sun"
  };
  var MONTH_KEYS = [
    "routine_month_jan",
    "routine_month_feb",
    "routine_month_mar",
    "routine_month_apr",
    "routine_month_may",
    "routine_month_jun",
    "routine_month_jul",
    "routine_month_aug",
    "routine_month_sep",
    "routine_month_oct",
    "routine_month_nov",
    "routine_month_dec"
  ];
  var _clockFmtCache = /* @__PURE__ */ new Map();
  function automationIcon(entityId, state, summary = null) {
    const custom = state?.attributes?.icon;
    if (typeof custom === "string" && custom.trim()) return custom.trim();
    if (summary?.kind && BLUEPRINT_ICONS[summary.kind]) return BLUEPRINT_ICONS[summary.kind];
    const haystack = `${entityId || ""} ${state?.attributes?.friendly_name || ""}`.toLowerCase();
    if (haystack.includes("wake")) return "mdi:weather-sunset-up";
    if (haystack.includes("evening") || haystack.includes("sunset")) return "mdi:weather-sunset";
    if (haystack.includes("night") || haystack.includes("bed")) return "mdi:weather-night";
    if (haystack.includes("coming") || haystack.includes("arriv")) return "mdi:home-import-outline";
    if (haystack.includes("leav")) return "mdi:home-export-outline";
    if (haystack.includes("away")) return "mdi:shield-home-outline";
    if (haystack.includes("dial")) return "mdi:knob";
    if (haystack.includes("dimmer") || haystack.includes("switch")) return "mdi:light-switch";
    return entityDomain(entityId) === "script" ? "mdi:script-text-outline" : "mdi:robot-outline";
  }
  function mergeAutomationOrder(current, subset, baseline = []) {
    const cleaned = [...new Set((Array.isArray(subset) ? subset : []).filter((id) => typeof id === "string" && Boolean(id)))];
    if (!cleaned.length) return [];
    const seeded = [
      .../* @__PURE__ */ new Set([
        ...Array.isArray(current) ? current : [],
        ...Array.isArray(baseline) ? baseline : [],
        ...cleaned
      ])
    ];
    const subsetSet = new Set(cleaned);
    let idx = 0;
    return seeded.map((id) => subsetSet.has(id) ? cleaned[idx++] : id);
  }
  function formatClockTime(hhmm, hass = null) {
    const m3 = typeof hhmm === "string" ? hhmm.match(/^(\d{2}):(\d{2})$/) : null;
    if (!m3) return "";
    const hour = Number(m3[1]);
    const minute = Number(m3[2]);
    if (hour > 23 || minute > 59) return "";
    const lang = hass?.locale?.language || void 0;
    const tf = hass?.locale?.time_format || "";
    const hour12 = tf === "12" ? true : tf === "24" ? false : void 0;
    const cacheKey = `${lang || ""}|${tf}`;
    try {
      let fmt = _clockFmtCache.get(cacheKey);
      if (!fmt) {
        const opts = {
          hour: hour12 === false ? "2-digit" : "numeric",
          minute: "2-digit",
          timeZone: "UTC"
        };
        if (hour12 !== void 0) opts.hour12 = hour12;
        fmt = new Intl.DateTimeFormat(lang, opts);
        _clockFmtCache.set(cacheKey, fmt);
      }
      return fmt.format(new Date(Date.UTC(2026, 0, 1, hour, minute, 0)));
    } catch {
      return `${m3[1]}:${m3[2]}`;
    }
  }
  function formatSolarOffset(event, offsetSec, lang = "en") {
    const base = event === "sunrise" ? t3("routine_sunrise", lang) : t3("routine_sunset", lang);
    const totalMin = Math.round((Number(offsetSec) || 0) / 60);
    if (!totalMin) return base;
    const sign = totalMin < 0 ? "−" : "+";
    const abs = Math.abs(totalMin);
    const h3 = Math.floor(abs / 60);
    const m3 = abs % 60;
    const dur = h3 && m3 ? t3("routine_dur_hm", lang, { h: h3, m: m3 }) : h3 ? t3("routine_dur_h", lang, { h: h3 }) : t3("routine_dur_m", lang, { m: m3 });
    return `${base} ${sign}${dur}`;
  }
  function formatWeekdays(days, lang = "en") {
    const labelFor = (d3) => t3(WEEKDAY_KEYS[d3], lang);
    const set = new Set((Array.isArray(days) ? days : []).filter((d3) => Boolean(WEEKDAY_KEYS[d3])));
    const idxs = WEEKDAY_ORDER.map((d3, i7) => set.has(d3) ? i7 : -1).filter((i7) => i7 >= 0);
    if (!idxs.length) return t3("routine_no_days", lang);
    if (idxs.length === 7) return t3("routine_every_day", lang);
    if (idxs.length === 5 && idxs.every((i7, n5) => i7 === n5)) return t3("routine_weekdays", lang);
    if (idxs.length === 2 && idxs[0] === 5 && idxs[1] === 6) return t3("routine_weekends", lang);
    if (idxs.length >= 3) {
      const missing = [];
      for (let i7 = 0; i7 < 7; i7++) if (!set.has(WEEKDAY_ORDER[i7])) missing.push(i7);
      let gapStart = -1;
      let contiguous = true;
      for (let k2 = 0; k2 < missing.length; k2++) {
        if ((missing[(k2 + 1) % missing.length] - missing[k2] + 7) % 7 !== 1) {
          if (gapStart !== -1) contiguous = false;
          gapStart = k2;
        }
      }
      if (missing.length === 1 || contiguous) {
        const lastGap = missing.length === 1 ? missing[0] : missing[gapStart];
        const start = (lastGap + 1) % 7;
        const end = (start + idxs.length - 1) % 7;
        return `${labelFor(WEEKDAY_ORDER[start])}–${labelFor(WEEKDAY_ORDER[end])}`;
      }
    }
    const parts = [];
    for (let i7 = 0; i7 < idxs.length; ) {
      let j2 = i7;
      while (j2 + 1 < idxs.length && idxs[j2 + 1] === idxs[j2] + 1) j2++;
      if (j2 - i7 >= 2) {
        parts.push(`${labelFor(WEEKDAY_ORDER[idxs[i7]])}–${labelFor(WEEKDAY_ORDER[idxs[j2]])}`);
      } else {
        for (let k2 = i7; k2 <= j2; k2++) parts.push(labelFor(WEEKDAY_ORDER[idxs[k2]]));
      }
      i7 = j2 + 1;
    }
    return parts.join(", ");
  }
  function summaryHelperIds(summary) {
    if (!summary || typeof summary !== "object") return [];
    const ids = [];
    if ("time" in summary && summary.time?.helper) ids.push(summary.time.helper);
    if ("offset_sec" in summary && typeof summary.offset_sec === "object" && summary.offset_sec?.helper) {
      ids.push(summary.offset_sec.helper);
    }
    if ("stop_time" in summary && summary.stop_time?.helper) ids.push(summary.stop_time.helper);
    if ("auto_off" in summary && summary.auto_off?.helper) ids.push(summary.auto_off.helper);
    if ("auto_off_minutes" in summary && summary.auto_off_minutes?.helper) {
      ids.push(summary.auto_off_minutes.helper);
    }
    if ("triggers" in summary && Array.isArray(summary.triggers)) {
      for (const trig of summary.triggers) {
        if (trig.kind === "time" && trig.helper) ids.push(trig.helper);
      }
    }
    return [...new Set(ids)];
  }
  function extractTimeHHMM(raw) {
    if (typeof raw !== "string") return "";
    const match = raw.match(/(?:^|[\sT])(\d{2}:\d{2})(?::\d{2})?/);
    return match ? match[1] : "";
  }
  function extractDateYYYYMMDD(raw) {
    if (typeof raw !== "string") return "";
    const match = raw.match(/^(\d{4}-\d{2}-\d{2})/);
    return match ? match[1] : "";
  }
  function todayYYYYMMDD() {
    const d3 = /* @__PURE__ */ new Date();
    return `${d3.getFullYear()}-${String(d3.getMonth() + 1).padStart(2, "0")}-${String(d3.getDate()).padStart(2, "0")}`;
  }
  function formatLastTriggered(raw, lang = "en") {
    const dt = new Date(raw || NaN);
    if (Number.isNaN(dt.getTime())) return t3("routine_never", lang);
    const diffMs = Date.now() - dt.getTime();
    if (diffMs >= 0 && diffMs < 6e4) return t3("routine_just_now", lang);
    if (diffMs >= 0 && diffMs < 36e5) return t3("routine_mins_ago", lang, { n: Math.floor(diffMs / 6e4) });
    const hh = String(dt.getHours()).padStart(2, "0");
    const mm = String(dt.getMinutes()).padStart(2, "0");
    if (diffMs >= 0 && diffMs < 864e5) return `${hh}:${mm}`;
    return `${t3(MONTH_KEYS[dt.getMonth()], lang)} ${dt.getDate()}`;
  }
  function parseNumState(st) {
    const raw = st?.state;
    const ok = raw != null && raw !== "" && raw !== "unknown" && raw !== "unavailable" && Number.isFinite(Number(raw));
    return ok ? Number(raw) : null;
  }
  function resolveSummaryTime(spec, states) {
    if (!spec) return "";
    if (spec.helper) {
      const live = extractTimeHHMM(states[spec.helper]?.state);
      if (live) return live;
    }
    return spec.value || "";
  }
  function resolveSummaryBool(spec, states) {
    if (spec?.helper) {
      const st = states[spec.helper]?.state;
      if (st === "on") return true;
      if (st === "off") return false;
    }
    return Boolean(spec?.value);
  }
  function resolveSummarySunsetOffset(spec, states) {
    if (spec?.helper) {
      const num = parseNumState(states[spec.helper]);
      if (num != null) return -Math.max(0, num) * 60;
    }
    return Number(spec?.value) || 0;
  }
  function formatRoutineSummary(item, {
    hass = null,
    zoneId = null,
    lang
  } = {}) {
    const s4 = item?.summary;
    if (!s4 || typeof s4 !== "object") return "";
    const resolvedLang = lang !== void 0 ? lang : hass;
    const states = hass?.states ?? {};
    const zid = zoneId == null ? null : String(zoneId);
    if (s4.kind === "wake_up") {
      const clock = formatClockTime(resolveSummaryTime(s4.time, states), hass);
      const days = formatWeekdays(s4.weekdays, resolvedLang);
      return clock ? `${clock} · ${days}` : days;
    }
    if (s4.kind === "bedtime") {
      const clock = formatClockTime(resolveSummaryTime(s4.time, states), hass);
      return [clock, formatWeekdays(s4.weekdays, resolvedLang)].filter(Boolean).join(" · ");
    }
    if (s4.kind === "nightlight") {
      const sceneLabel = s4.scene?.label ? zid != null && s4.scene.by_zone?.[zid] || s4.scene.label : t3("routine_nightlight", resolvedLang);
      const autoOff = resolveSummaryBool(s4.auto_off, states);
      if (!autoOff) return sceneLabel;
      const liveMins = s4.auto_off_minutes?.helper ? parseNumState(states[s4.auto_off_minutes.helper]) : null;
      const mins = Math.max(0, Math.round(liveMins != null ? liveMins : Number(s4.auto_off_minutes?.value) || 0));
      return mins > 0 ? t3("routine_nightlight_mins", resolvedLang, { label: sceneLabel, mins }) : sceneLabel;
    }
    if (s4.kind === "evening_lights") {
      const solar = formatSolarOffset("sunset", resolveSummarySunsetOffset(s4.offset_sec, states), resolvedLang);
      return t3("routine_solar_every_day", resolvedLang, { solar });
    }
    if (s4.kind === "coming_home") {
      const sun = formatSolarOffset("sunset", resolveSummarySunsetOffset(s4.offset_sec, states), resolvedLang).toLowerCase();
      return t3("routine_after_sun", resolvedLang, { sun });
    }
    if (s4.kind === "leaving_home") {
      return s4.target_label ? t3("routine_turn_off_target", resolvedLang, { target: s4.target_label }) : t3("routine_turn_off_lights", resolvedLang);
    }
    if (s4.kind === "away") {
      const start = formatSolarOffset("sunset", s4.offset_sec, resolvedLang);
      const stop = formatClockTime(resolveSummaryTime(s4.stop_time, states), hass);
      return stop ? `${start}–${stop}` : start;
    }
    if (s4.kind === "schedule") {
      const parts = (Array.isArray(s4.triggers) ? s4.triggers : []).map(
        (trig) => trig.kind === "sun" ? formatSolarOffset(trig.event, trig.offset_sec, resolvedLang) : formatClockTime(resolveSummaryTime(trig, states), hass)
      ).filter(Boolean);
      if (!parts.length) return "";
      const dayLabel = Array.isArray(s4.weekdays) ? formatWeekdays(s4.weekdays, resolvedLang) : s4.workday === "on" ? t3("routine_workdays", resolvedLang) : s4.workday === "off" ? t3("routine_days_off", resolvedLang) : t3("routine_every_day", resolvedLang);
      return `${parts.join(", ")} · ${dayLabel}`;
    }
    return "";
  }
  function controlWidgetKind(entityId, state) {
    if (!state) return "missing";
    const domain = entityDomain(entityId);
    if (domain === "input_datetime") {
      const hasDate = Boolean(state.attributes?.has_date);
      const hasTime = Boolean(state.attributes?.has_time);
      if (hasDate && hasTime) return "datetime_time";
      if (hasDate && !hasTime) return "date";
      return "time";
    }
    if (domain === "time") return "time";
    if (domain === "input_number") {
      const mode = state.attributes?.mode;
      if (mode === "box") return "box";
      if (mode === "slider") return "range";
      const min = Number(state.attributes?.min ?? 0);
      const max = Number(state.attributes?.max ?? 100);
      const step = Number(state.attributes?.step ?? 1);
      if (Number.isFinite(min) && Number.isFinite(max) && Number.isFinite(step) && step > 0) {
        return (max - min) / step <= 256 ? "range" : "box";
      }
      return "box";
    }
    if (domain === "input_select") return "select";
    if (domain === "input_boolean") return "toggle";
    return "missing";
  }
  function roomAutomationsFor(zoneId) {
    const zid = String(zoneId);
    const all = Array.isArray(shared.data?.room_automations) ? shared.data.room_automations : [];
    const matched = all.filter((a3) => (a3.zone_ids ?? []).map(String).includes(zid));
    return applyEntityOrder(matched, shared.data?.automation_order, (a3) => a3.entity_id);
  }
  var routinePending = /* @__PURE__ */ new Map();
  function routineOn(entityId, state) {
    if (!state || isStateUnavailable(state)) return false;
    const actual = state.state === "on";
    const pending = routinePending.get(entityId);
    if (!pending) return actual;
    if (pending.value !== actual) return pending.value;
    if (pending.timer !== null) clearTimeout(pending.timer);
    routinePending.delete(entityId);
    return actual;
  }
  function toggleRoutine(hass, entityId, next = null) {
    const state = hass?.states?.[entityId];
    if (!hass || isStateUnavailable(state)) return false;
    const on = routineOn(entityId, state);
    const want = typeof next === "boolean" ? next : !on;
    const entry = { value: want, timer: null };
    const settle = () => {
      if (routinePending.get(entityId) !== entry) return;
      if (entry.timer !== null) clearTimeout(entry.timer);
      routinePending.delete(entityId);
      notifySharedCards();
    };
    const prevTimer = routinePending.get(entityId)?.timer;
    if (prevTimer != null) clearTimeout(prevTimer);
    entry.timer = setTimeout(settle, PENDING_MS);
    routinePending.set(entityId, entry);
    notifySharedCards();
    catchToast(
      hass.callService("automation", want ? "turn_on" : "turn_off", {}, { entity_id: entityId }),
      settle
    );
    return true;
  }
  function runRoutine(hass, entityId) {
    if (!hass || !entityId) return;
    catchToast(hass.callService("script", "turn_on", {}, { entity_id: entityId }));
  }
  function makeRoutineControl({
    id,
    isScript,
    getHass,
    title,
    lang
  }) {
    if (isScript) {
      const resolvedTitle = title !== void 0 ? title : t3("common_run", lang !== void 0 ? lang : getHass());
      const btn = mk(
        "button",
        { type: "button", className: "run-btn", ...resolvedTitle !== void 0 ? { title: resolvedTitle } : {} },
        haIcon("mdi:play")
      );
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (!btn.disabled) runRoutine(getHass(), id);
      });
      return btn;
    }
    const sw = makeHaSwitch("ha-sw");
    sw.addEventListener("click", (ev) => ev.stopPropagation());
    sw.addEventListener("change", () => {
      const hass = getHass();
      if (sw.disabled || !toggleRoutine(hass, id, sw.checked)) {
        sw.checked = routineOn(id, hass?.states?.[id]);
      }
    });
    return sw;
  }

  // frontend/src/routines.ts
  var ScenicZhaRoutine = class extends ScenicZhaCard {
    static styles = [
      TACTILE_CSS,
      ICON_BADGE_CSS,
      RUN_BTN_CSS,
      HA_SW_CSS,
      i`
      :host { display: block; padding: 0 var(--scenic-zha-pad, 16px) 32px; }
      :host([sheet]) { padding: 4px 20px calc(24px + var(--safe-area-inset-bottom, 0px)); }
      [hidden] { display: none !important; }
      .top { display: flex; align-items: center; gap: 12px; height: 56px; }
      .ib { flex: none; width: 44px; height: 44px; border: 0; border-radius: 50%; background: none; cursor: pointer;
            display: grid; place-items: center; color: var(--primary-text-color); --mdc-icon-size: 24px;
            -webkit-tap-highlight-color: transparent; transition: background-color 150ms; }
      .ib:hover { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06); }
      .ib:active { background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.12); }
      .pen { margin-right: -10px; color: var(--secondary-text-color); }
      :host([sheet]) .pen { margin-right: -4px; }
      .close { margin-right: -10px; }
      .name { flex: 1; min-width: 0; font-size: 22px; font-weight: 500; line-height: 28px; letter-spacing: -0.01em; color: var(--primary-text-color);
              white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
      .summary { margin-top: 2px; font-size: 13px; color: var(--secondary-text-color);
                 white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
      .rows { margin-top: 16px; border-radius: var(--ha-card-border-radius, 12px); border: 1px solid var(--divider-color);
              background: var(--ha-card-background, var(--card-background-color, #fff)); }
      .row { display: flex; align-items: center; gap: 12px; min-height: 56px; padding: 0 16px; font-size: 14px;
             color: var(--primary-text-color); }
      .row + .row { border-top: 1px solid var(--divider-color); }
      .row.missing, .row.unavailable { opacity: 0.6; }
      .lb { flex: 0 1 45%; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
      .val { margin-left: auto; color: var(--secondary-text-color); }
      .ctrl-widget { flex: 1; min-width: 0; display: flex; align-items: center; justify-content: flex-end; gap: 8px; }
      .ctrl-time, .ctrl-date, .ctrl-number, .ctrl-select {
        font: inherit; font-size: 14px; color: var(--primary-text-color); min-height: 40px;
        background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.05);
        border: 1px solid var(--divider-color); border-radius: 10px; padding: 6px 12px; max-width: 100%; box-sizing: border-box;
      }
      /* A phone zooms the page into a field with smaller text: 16 px keeps it still. */
      @media (pointer: coarse) { .ctrl-time, .ctrl-date, .ctrl-number, .ctrl-select { font-size: 16px; } }
      .ctrl-time:focus, .ctrl-date:focus, .ctrl-number:focus, .ctrl-select:focus {
        outline: none; border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color);
      }
      .ctrl-number { width: 76px; text-align: right; font-variant-numeric: tabular-nums; }
      .ctrl-select { min-width: 110px; max-width: 180px; cursor: pointer; }
      .ctrl-select option { background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color); }
      .ctrl-range { flex: 1; min-width: 72px; height: 40px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
      input.ctrl-toggle { width: 20px; height: 20px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
      .ctrl-val, .ctrl-unit { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; font-variant-numeric: tabular-nums; flex: none; }
      .ctrl-missing { font-size: 12px; color: var(--secondary-text-color); font-style: italic; }
    `
    ];
    _nodes;
    _el;
    constructor() {
      super();
      this._nodes = /* @__PURE__ */ new Map();
      this._el = null;
    }
    get _routineConfig() {
      return this._config;
    }
    _validate(config) {
      if (!config?.entity_id || typeof config.entity_id !== "string") {
        throw new Error("entity_id is required");
      }
    }
    getCardSize() {
      return 3;
    }
    _onHass(hass, prev) {
      if (!prev && hass && this._config && this.isConnected) {
        watchShared(hass, this);
      }
    }
    connectedCallback() {
      super.connectedCallback();
      if (this._hass && this._config) watchShared(this._hass, this);
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      openRoutineSheets.delete(this);
      unwatchShared(this);
      for (const node of this._nodes.values()) this._cleanupControlNode(node);
    }
    _item() {
      const id = this._routineConfig?.entity_id;
      if (!id) return void 0;
      return (Array.isArray(shared.data?.room_automations) ? shared.data.room_automations : []).find(
        (a3) => a3.entity_id === id
      );
    }
    // Rows below the name: the helpers found in the automation or script.
    _rowIds() {
      return [...new Set(this._item()?.helpers ?? [])];
    }
    _watching() {
      const id = this._routineConfig?.entity_id;
      return [.../* @__PURE__ */ new Set([...id ? [id] : [], ...this._rowIds(), ...summaryHelperIds(this._item()?.summary)])];
    }
    _sharedChanged() {
      if (this._routineConfig?.sheet && shared.data && !this._item()) {
        this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
        return;
      }
      this._watchIds = null;
      this._seen = null;
      this.requestUpdate();
    }
    _onCloseClick = () => {
      this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
    };
    _onPenClick = () => {
      const id = this._routineConfig?.entity_id;
      const configId = this._item()?.config_id;
      if (!id || !configId) return;
      if (this._routineConfig?.sheet) {
        this.dispatchEvent(new CustomEvent("scenic-zha-close", { bubbles: true, composed: true }));
      }
      openHaEditor(entityDomain(id), configId);
    };
    render() {
      const inSheet = Boolean(this._routineConfig?.sheet);
      const editHaLabel = t3("routine_edit_ha", this._hass);
      return b2`
      <div class="top">
        <span class="badge auto-ic"><ha-icon></ha-icon></span>
        <div class="name"></div>
        <button
          type="button"
          class="ib pen"
          title=${editHaLabel}
          aria-label=${editHaLabel}
          @click=${this._onPenClick}
        >
          <ha-icon icon="mdi:pencil"></ha-icon>
        </button>
        ${inSheet ? b2`<button type="button" class="ib close" aria-label=${t3("common_close", this._hass)} @click=${this._onCloseClick}>
              <ha-icon icon="mdi:close"></ha-icon>
            </button>` : A}
      </div>
      <div class="summary" hidden></div>
      <div class="rows">
        <div class="row last"><span class="lb">${t3("routine_last_ran", this._hass)}</span><span class="val"></span></div>
      </div>
    `;
    }
    firstUpdated() {
      this._rebuildChrome();
    }
    updated(changed) {
      if (changed.has("_config")) {
        if (this._hass && this._config && this.isConnected) {
          watchShared(this._hass, this);
        }
        if (this._el) {
          this._rebuildChrome();
        }
      }
      this._update();
    }
    _rebuildChrome() {
      const cfg = this._routineConfig;
      if (!cfg) return;
      const id = cfg.entity_id;
      const isScript = entityDomain(id) === "script";
      const inSheet = Boolean(cfg.sheet);
      this.toggleAttribute("sheet", inSheet);
      for (const node of this._nodes.values()) this._cleanupControlNode(node);
      this._nodes.clear();
      this._el?.ctrl.remove();
      const root = this.renderRoot;
      const $2 = (sel) => root.querySelector(sel);
      const pen = $2(".pen");
      const badge = $2(".badge");
      const icon = $2(".badge ha-icon");
      const name = $2(".name");
      const summary = $2(".summary");
      const rows = $2(".rows");
      const last = $2(".last");
      if (!pen || !badge || !icon || !name || !rows || !last) return;
      const ctrl = makeRoutineControl({ id, isScript, getHass: () => this._hass, lang: this._hass });
      pen.before(ctrl);
      this._el = { badge, icon, name, summary, ctrl, pen, rows, last };
    }
    _update() {
      const cfg = this._routineConfig;
      if (!this._el || !cfg) return;
      const id = cfg.entity_id;
      const st = this._hass?.states?.[id];
      const item = this._item();
      const admin = Boolean(this._hass?.user?.is_admin);
      const unavailable = !st || st.state === "unavailable";
      const { badge, icon, name, summary, ctrl, pen, rows, last } = this._el;
      const label = st?.attributes?.friendly_name || id;
      const on = routineOn(id, st);
      icon.setAttribute("icon", automationIcon(id, st, item?.summary));
      name.textContent = label;
      const summaryText = formatRoutineSummary(item, { hass: this._hass, zoneId: cfg.zone_id, lang: this._hass });
      if (summary) {
        summary.textContent = summaryText;
        summary.hidden = !summaryText;
      }
      badge.classList.toggle("on", on);
      ctrl.disabled = unavailable;
      if (entityDomain(id) === "script") {
        ctrl.classList.toggle("on", on);
        ctrl.title = t3("common_run", this._hass);
        ctrl.setAttribute("aria-label", t3("routine_run_name", this._hass, { name: label }));
      } else {
        ctrl.checked = on;
        ctrl.setAttribute("aria-label", t3("routine_toggle_name", this._hass, { name: label }));
      }
      pen.hidden = !(admin && item?.config_id);
      const lastVal = last.querySelector(".val");
      if (lastVal) lastVal.textContent = formatLastTriggered(st?.attributes?.last_triggered, this._hass);
      const rowIds = this._rowIds();
      for (const [ctrlId, node] of this._nodes) {
        if (!rowIds.includes(ctrlId)) {
          this._cleanupControlNode(node);
          this._nodes.delete(ctrlId);
        }
      }
      for (const ctrlId of rowIds) {
        let node = this._nodes.get(ctrlId);
        if (!node) {
          node = this._createControlRow(ctrlId);
          this._nodes.set(ctrlId, node);
        }
        this._updateControlRow(node, ctrlId);
      }
      const want = [
        ...rowIds.map((ctrlId) => this._nodes.get(ctrlId).row),
        last
      ];
      if (rows.children.length !== want.length || want.some((el, i7) => rows.children[i7] !== el)) {
        rows.replaceChildren(...want);
      }
    }
    _createControlRow(ctrlId) {
      const label = mk("span", { className: "lb" });
      const widget = mk("div", { className: "ctrl-widget" });
      const row = mk("div", { className: "row" }, label, widget);
      return {
        ctrlId,
        row,
        label,
        widget,
        kind: null,
        input: null,
        readout: null,
        optionsKey: "",
        dragging: false,
        dragTimer: null,
        pendingVal: null,
        pendingTimer: null
      };
    }
    _isFocused(el) {
      const root = this.shadowRoot;
      return Boolean(el && (document.activeElement === el || root?.activeElement === el));
    }
    _clearControlPending(node) {
      if (!node) return;
      if (node.pendingTimer) {
        clearTimeout(node.pendingTimer);
        node.pendingTimer = null;
      }
      node.pendingVal = null;
    }
    _setControlPending(node, ctrlId, expectedVal) {
      if (!node) return;
      this._clearControlPending(node);
      node.pendingVal = expectedVal;
      node.pendingTimer = setTimeout(() => {
        node.pendingTimer = null;
        node.pendingVal = null;
        this._syncControlValue(node, ctrlId, { force: true });
      }, PENDING_MS);
    }
    _cleanupControlNode(node) {
      if (!node) return;
      if (node.dragTimer) {
        clearTimeout(node.dragTimer);
        node.dragTimer = null;
      }
      node.dragging = false;
      this._clearControlPending(node);
    }
    _buildControlWidget(node, ctrlId, kind) {
      this._cleanupControlNode(node);
      node.kind = kind;
      node.input = null;
      node.readout = null;
      node.optionsKey = "";
      node.widget.replaceChildren();
      const domain = entityDomain(ctrlId);
      const resync = () => this._syncControlValue(node, ctrlId, { force: true });
      const blurSync = () => this._syncControlValue(node, ctrlId, { ignoreFocus: true });
      const send = (val, callFn) => {
        this._setControlPending(node, ctrlId, val);
        Promise.resolve(callFn()).catch(resync);
      };
      if (kind === "missing") {
        node.widget.appendChild(mk("span", { className: "ctrl-missing", textContent: t3("routine_missing", this._hass) }));
        return;
      }
      if (kind === "time" || kind === "datetime_time") {
        const input = mk("input", { type: "time", className: "ctrl-time" });
        input.addEventListener("change", () => {
          const hass = this._hass;
          if (!hass) return;
          const val = String(input.value || "").trim();
          if (!/^\d{2}:\d{2}/.test(val)) return resync();
          const hhmm = val.slice(0, 5);
          const timeStr = `${hhmm}:00`;
          send(hhmm, () => {
            if (domain === "time") {
              return hass.callService("time", "set_value", { time: timeStr }, { entity_id: ctrlId });
            }
            if (kind === "datetime_time") {
              const datePrefix = extractDateYYYYMMDD(hass.states?.[ctrlId]?.state) || todayYYYYMMDD();
              return hass.callService(
                "input_datetime",
                "set_datetime",
                { datetime: `${datePrefix} ${timeStr}` },
                { entity_id: ctrlId }
              );
            }
            return hass.callService("input_datetime", "set_datetime", { time: timeStr }, { entity_id: ctrlId });
          });
        });
        input.addEventListener("blur", blurSync);
        node.input = input;
        node.widget.appendChild(input);
        return;
      }
      if (kind === "date") {
        const input = mk("input", { type: "date", className: "ctrl-date" });
        input.addEventListener("change", () => {
          const hass = this._hass;
          if (!hass) return;
          if (!input.value) return resync();
          send(
            input.value,
            () => hass.callService("input_datetime", "set_datetime", { date: input.value }, { entity_id: ctrlId })
          );
        });
        input.addEventListener("blur", blurSync);
        node.input = input;
        node.widget.appendChild(input);
        return;
      }
      if (kind === "toggle") {
        const input = makeHaSwitch("ctrl-toggle");
        input.addEventListener("change", () => {
          const hass = this._hass;
          if (!hass) return;
          send(
            input.checked,
            () => hass.callService(domain, input.checked ? "turn_on" : "turn_off", {}, { entity_id: ctrlId })
          );
        });
        node.input = input;
        node.widget.appendChild(input);
        return;
      }
      if (kind === "range") {
        const input = mk("input", { type: "range", className: "ctrl-range" });
        const valEl = mk("span", { className: "ctrl-val" });
        const clearDragTimer = () => {
          if (node.dragTimer) {
            clearTimeout(node.dragTimer);
            node.dragTimer = null;
          }
        };
        const endDragLater = () => {
          clearDragTimer();
          node.dragTimer = setTimeout(() => {
            node.dragTimer = null;
            node.dragging = false;
            blurSync();
          }, 0);
        };
        input.addEventListener("pointerdown", () => {
          clearDragTimer();
          node.dragging = true;
        });
        input.addEventListener("pointerup", endDragLater);
        input.addEventListener("pointercancel", endDragLater);
        input.addEventListener("input", () => {
          const unit = this._hass?.states?.[ctrlId]?.attributes?.unit_of_measurement || "";
          valEl.textContent = unit ? `${input.value} ${unit}` : String(input.value);
        });
        input.addEventListener("change", () => {
          clearDragTimer();
          node.dragging = false;
          const hass = this._hass;
          if (!hass) return;
          const num = Number(input.value);
          if (!Number.isFinite(num)) return resync();
          send(num, () => hass.callService(domain, "set_value", { value: num }, { entity_id: ctrlId }));
        });
        input.addEventListener("blur", () => {
          clearDragTimer();
          node.dragging = false;
          blurSync();
        });
        node.input = input;
        node.readout = valEl;
        node.widget.append(input, valEl);
        return;
      }
      if (kind === "box") {
        const input = mk("input", { type: "number", className: "ctrl-number" });
        const unitEl = mk("span", { className: "ctrl-unit" });
        input.addEventListener("change", () => {
          const hass = this._hass;
          if (!hass) return;
          const raw = String(input.value ?? "").trim();
          if (!raw) return resync();
          const num = Number(raw);
          const attrs = hass.states?.[ctrlId]?.attributes || {};
          const min = attrs.min != null ? Number(attrs.min) : null;
          const max = attrs.max != null ? Number(attrs.max) : null;
          if (!Number.isFinite(num) || min != null && Number.isFinite(min) && num < min || max != null && Number.isFinite(max) && num > max) {
            return resync();
          }
          send(num, () => hass.callService(domain, "set_value", { value: num }, { entity_id: ctrlId }));
        });
        input.addEventListener("blur", blurSync);
        node.input = input;
        node.readout = unitEl;
        node.widget.append(input, unitEl);
        return;
      }
      if (kind === "select") {
        const select = mk("select", { className: "ctrl-select" });
        select.addEventListener("change", () => {
          const hass = this._hass;
          if (!hass) return;
          send(select.value, () => hass.callService(domain, "select_option", { option: select.value }, { entity_id: ctrlId }));
        });
        select.addEventListener("blur", blurSync);
        node.input = select;
        node.widget.appendChild(select);
      }
    }
    _syncControlValue(node, ctrlId, { force = false, ignoreFocus = false } = {}) {
      const st = this._hass?.states?.[ctrlId] || null;
      const kind = node?.kind;
      if (!st || !node?.input || !kind || kind === "missing") return;
      const unavailable = st.state === "unavailable";
      const attrs = st.attributes || {};
      if (force || unavailable || st.state === "unknown") {
        this._clearControlPending(node);
      }
      if (kind === "time" || kind === "datetime_time" || kind === "date") {
        const inputEl = node.input;
        const realVal = kind === "date" ? extractDateYYYYMMDD(st.state) : extractTimeHHMM(st.state);
        if (!force && node.pendingVal !== null) {
          if (realVal === node.pendingVal) this._clearControlPending(node);
          else return;
        }
        if (force || ignoreFocus || !this._isFocused(inputEl)) {
          inputEl.value = realVal;
        }
      } else if (kind === "range" || kind === "box") {
        const inputEl = node.input;
        const unit = typeof attrs.unit_of_measurement === "string" ? attrs.unit_of_measurement : "";
        const num = parseNumState(st);
        const validNum = num !== null;
        if (kind === "range") {
          if (!force && node.pendingVal !== null) {
            if (validNum && num === node.pendingVal) {
              this._clearControlPending(node);
            } else {
              if (node.readout) {
                const shown = node.dragging ? String(inputEl.value) : String(node.pendingVal);
                node.readout.textContent = unit ? `${shown} ${unit}` : shown;
              }
              return;
            }
          }
          if (force || !node.dragging) {
            inputEl.value = validNum ? String(num) : "";
            if (node.readout) {
              node.readout.textContent = validNum ? unit ? `${num} ${unit}` : String(num) : "—";
            }
          } else if (node.readout) {
            node.readout.textContent = unit ? `${inputEl.value} ${unit}` : String(inputEl.value);
          }
        } else {
          if (node.readout) {
            node.readout.textContent = unit;
            node.readout.hidden = !unit;
          }
          if (!force && node.pendingVal !== null) {
            if (num === node.pendingVal) this._clearControlPending(node);
            else return;
          }
          if (force || ignoreFocus || !this._isFocused(inputEl)) {
            inputEl.value = validNum ? String(num) : "";
          }
        }
      } else if (kind === "toggle") {
        const toggleEl = node.input;
        const realVal = st.state === "on";
        if (!force && node.pendingVal !== null) {
          if (realVal === node.pendingVal) this._clearControlPending(node);
          else return;
        }
        toggleEl.checked = realVal;
      } else if (kind === "select") {
        const selectEl = node.input;
        const realVal = typeof st.state === "string" ? st.state : null;
        if (!force && node.pendingVal !== null) {
          if (realVal === node.pendingVal) this._clearControlPending(node);
          else return;
        }
        if (realVal !== null && (force || ignoreFocus || !this._isFocused(selectEl))) {
          selectEl.value = realVal;
        }
      }
    }
    _updateControlRow(node, ctrlId) {
      const st = this._hass?.states?.[ctrlId] || null;
      const missing = !st;
      const unavailable = !missing && st.state === "unavailable";
      const label = st?.attributes?.friendly_name || ctrlId;
      node.label.textContent = label;
      node.label.title = label;
      node.row.classList.toggle("missing", missing);
      node.row.classList.toggle("unavailable", unavailable);
      const kind = controlWidgetKind(ctrlId, st);
      if (node.kind !== kind) this._buildControlWidget(node, ctrlId, kind);
      if (kind === "missing") {
        const missingEl = node.widget.querySelector(".ctrl-missing");
        if (missingEl) missingEl.textContent = t3("routine_missing", this._hass);
      }
      if (!st || kind === "missing" || !node.input) return;
      node.input.disabled = unavailable;
      node.input.setAttribute("aria-label", label);
      const attrs = st.attributes || {};
      if (kind === "range" || kind === "box") {
        const inputEl = node.input;
        const min = attrs.min != null ? attrs.min : 0;
        const max = attrs.max != null ? attrs.max : 100;
        const step = attrs.step != null ? attrs.step : 1;
        inputEl.min = String(min);
        inputEl.max = String(max);
        inputEl.step = String(step);
      } else if (kind === "select") {
        const selectEl = node.input;
        const options = Array.isArray(attrs.options) ? attrs.options.map((o6) => String(o6)) : [];
        const optionsKey = JSON.stringify(options);
        if (node.optionsKey !== optionsKey) {
          node.optionsKey = optionsKey;
          selectEl.replaceChildren(...options.map((opt) => mk("option", { value: opt, textContent: opt })));
        }
      }
      this._syncControlValue(node, ctrlId);
    }
  };

  // frontend/src/scene-strip.ts
  var SceneStrip = class {
    holder;
    zoneId;
    roomName;
    selectEntityId;
    roomLight;
    memberEntities;
    dynamicSwitch;
    admin;
    tiles;
    editing;
    grid;
    sorter;
    _last;
    _width;
    _memo;
    _restored;
    constructor(holder, {
      zoneId,
      roomName = "",
      selectEntityId = null,
      roomLight = null,
      memberEntities = null,
      dynamicSwitch = null,
      admin = false
    }) {
      this.holder = holder;
      this.zoneId = String(zoneId);
      this.roomName = roomName;
      this.selectEntityId = selectEntityId;
      this.roomLight = roomLight;
      this.memberEntities = memberEntities;
      this.dynamicSwitch = dynamicSwitch;
      this.admin = admin;
      this.tiles = [];
      this.editing = false;
      this._last = null;
      this._width = void 0;
      this._memo = null;
      this._restored = false;
      this.grid = mk("div", { className: "strip" });
      freeScroll(this.grid, { skip: () => this.editing });
      this.grid.addEventListener("scroll", () => {
        this._memo?.map.set(this._memo.key, this.grid.scrollLeft);
      });
      this.sorter = sortable(
        this.grid,
        () => [...this.grid.children],
        () => this.editing,
        (order) => {
          if (this.holder._hass) setScenes(this.holder._hass, this.zoneId, { order });
        },
        {
          autoScroll: true,
          onDrop: () => {
            if (this._last) this.sync(...this._last);
          }
        }
      );
    }
    // Manage: each tile gets its edit/remove controls and drag grip.
    setEditing(on) {
      this.editing = on;
      this.grid.toggleAttribute("managing", on);
      this.sorter.sync();
      if (this._last) this.sync(...this._last);
    }
    destroy() {
      this.sorter.destroy();
    }
    _controls(scene) {
      const control = (cls, icon, label, fn) => {
        const el = mk("button", { type: "button", className: `eb ${cls}`, title: label }, haIcon(`mdi:${icon}`));
        el.setAttribute("aria-label", label);
        onActivate(el, fn);
        return el;
      };
      const saved = scene.kind === "saved";
      return [
        control("pen", "pencil-outline", `Change ${scene.name || scene.key}`, () => {
          const hass = this.holder._hass;
          if (!hass) return;
          void openSceneEditor(hass, { zone_id: this.zoneId, name: this.roomName }, {
            scene,
            onSheet: (sheet) => this.holder._trackSheet?.(sheet),
            isAlive: () => Boolean(this.holder.isConnected)
          });
        }),
        control("rm", "close", `${saved ? "Delete" : "Remove"} ${scene.name}`, async () => {
          const hass = this.holder._hass;
          if (!hass) return;
          const ask = saved ? `Delete ${scene.name}?` : `Remove ${scene.name} from ${this.roomName}?`;
          if (!await confirmAction(ask, saved ? "Delete" : "Remove")) return;
          catchToast(
            hass.callWS(
              saved ? { type: `${DOMAIN}/delete_captured_scene`, zone_id: this.zoneId, scene_key: scene.key } : {
                type: `${DOMAIN}/set_zone_scenes`,
                zone_id: this.zoneId,
                scenes: roomSceneKeys(this.zoneId).filter((key) => key !== scene.key)
              }
            )
          );
        }),
        makeGripHandle()
      ];
    }
    // How many tiles show.
    get count() {
      return this.grid.children.length;
    }
    sync(zoneScenes, layout) {
      if (!Array.isArray(zoneScenes)) return;
      this._last = [zoneScenes, layout];
      if (this.sorter.isDragging()) return;
      const incoming = new Set(zoneScenes.map((s4) => s4.key));
      for (const tile of this.tiles.filter((t6) => !incoming.has(t6.id))) this.holder._forget(tile.card);
      const known = new Map(this.tiles.map((t6) => [t6.id, t6]));
      this.tiles = zoneScenes.map((scene) => {
        const config = {
          type: "custom:scenic-zha-scene-tile",
          zone_id: this.zoneId,
          scene,
          select_entity_id: this.selectEntityId,
          room_light: this.roomLight,
          ...Array.isArray(this.memberEntities) && this.memberEntities.length ? { member_entities: this.memberEntities } : {},
          dynamic_switch: this.dynamicSwitch,
          target: { kind: "room" }
        };
        const tile = known.get(scene.key);
        const sceneJson = JSON.stringify(scene);
        if (!tile) {
          const card = this.holder._card(config);
          card.dataset.id = scene.key;
          return { id: scene.key, sceneJson, card, controls: null };
        }
        if (sceneJson !== tile.sceneJson) {
          tile.sceneJson = sceneJson;
          tile.card.setConfig(config);
          tile.controls = null;
        }
        return tile;
      });
      const { order } = sceneOrder(
        this.tiles.map((t6) => t6.id),
        layout
      );
      const cards = new Map(this.tiles.map((t6) => [t6.id, t6.card]));
      for (const tile of this.tiles) {
        const { card } = tile;
        const wasEditing = card.hasAttribute("editing");
        card.toggleAttribute("editing", this.editing);
        if (wasEditing !== this.editing) card.refreshShared?.();
        if (this.editing) {
          if (!tile.controls) tile.controls = this._controls(card.scene);
          const ctrls = tile.controls;
          if (card.children.length !== ctrls.length || ctrls.some((el, i7) => card.children[i7] !== el)) {
            card.replaceChildren(...ctrls);
          }
        } else if (card.children.length) {
          card.replaceChildren();
        }
      }
      const shown = order.map((id) => cards.get(id)).filter((el) => Boolean(el));
      if (shown.length !== this.count || shown.some((el, i7) => el !== this.grid.children[i7])) {
        this.grid.replaceChildren(...shown);
      }
      this.size();
    }
    // Tile size from the width the strip shows; rows capped at 2 (Hue-style).
    size(width = this._width) {
      if (!(width !== void 0 && width > 0)) return;
      this._width = width;
      const n5 = this.count;
      const rows = stripRows(n5);
      const { cw, rh } = stripSizes(width);
      this.grid.style.setProperty("--rows", String(rows));
      this.grid.style.setProperty("--cw", `${cw}px`);
      this.grid.style.setProperty("--rh", `${rh}px`);
      this.grid.classList.toggle("scrolls", Math.ceil(n5 / rows) > 3);
      if (this._memo && !this._restored) this._restore();
      this.grid._syncScrollNav?.();
    }
    // The first time a strip shows, the running scene is scrolled into view;
    // after that it keeps its place (in `map`, under `key`).
    restoreScroll(map, key) {
      this._memo = { map, key };
      this._restored = false;
      if (this._width) this._restore();
    }
    _restore() {
      const { grid } = this;
      if (!grid.isConnected || !this._memo) return;
      const { map, key } = this._memo;
      this._restored = true;
      if (map.has(key)) {
        grid.scrollLeft = map.get(key) ?? 0;
        return;
      }
      const run = [...grid.children].find((card) => card._marked?.());
      const first = grid.firstElementChild;
      if (run && first && run.offsetLeft + run.offsetWidth > grid.clientWidth) {
        grid.scrollLeft = run.offsetLeft - first.offsetLeft;
      }
      map.set(key, grid.scrollLeft);
      grid._syncScrollNav?.();
    }
  };

  // frontend/src/room.ts
  function watchRoomEntities(host, hass, getIds, ready) {
    const areas = hass?.areas ?? null;
    if (!hass || !ready) {
      host._roomsAreasRef = areas;
      return;
    }
    const areasChanged = areas !== host._roomsAreasRef;
    host._roomsAreasRef = areas;
    const ids = host._roomsWatchIds = host._roomsWatchIds || getIds();
    host._roomsStateTracker = host._roomsStateTracker || { _seen: null };
    if (areasChanged || statesChanged(host._roomsStateTracker, hass, ids)) checkRooms(hass);
  }
  function makeEditRow({
    id,
    icon,
    name,
    badgeClass = "badge",
    handleTitle,
    lang = "en",
    withHandle = true,
    focusable = true
  }) {
    const ic = haIcon(icon);
    ic.classList.add("room-ic");
    const row = mk(
      "div",
      { className: "tl edit" },
      mk("span", { className: badgeClass }, ic),
      mk("span", { className: "name", textContent: name })
    );
    row.dataset.id = String(id);
    if (focusable) row.tabIndex = 0;
    if (withHandle) row.append(makeGripHandle(handleTitle ?? t3("room_drag_to_reorder", lang), lang));
    return row;
  }
  var ScenicZhaRoom = class extends ScenicZhaCard {
    static styles = [
      TACTILE_CSS,
      ICON_BADGE_CSS,
      RUN_BTN_CSS,
      HA_SW_CSS,
      FOCUS_CSS,
      STRIP_CSS,
      TILE_CSS,
      i`
      :host { display: block; --pad: var(--scenic-zha-pad, 16px); }
      .body { padding: 0 var(--pad) 32px; }
      [hidden] { display: none !important; }
      .head { display: flex; align-items: center; gap: 6px; margin: 20px 0 6px; min-height: 28px; }
      .head h2 { flex: 1; margin: 0; font-size: 12px; font-weight: 600; line-height: 18px; letter-spacing: 0.08em;
                 text-transform: uppercase; color: var(--secondary-text-color); }
      .slot { display: inline-flex; align-items: center; gap: 8px; }
    `,
      HEAD_PEN_CSS,
      i`
      .scene-actions { display: flex; align-items: center; gap: 8px; margin-top: 2px; padding-left: 4px; }
      .sc-gal, .sc-add { border: 0; cursor: pointer; background: var(--tt-card); color: var(--primary-text-color);
                         box-shadow: var(--tt-rim), var(--tt-raise); -webkit-tap-highlight-color: transparent;
                         transition: translate 80ms, box-shadow 120ms, background-color 150ms; }
      .sc-gal:hover, .sc-add:hover { box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--primary-color) 45%, var(--divider-color)), var(--tt-raise); }
      .sc-gal:active, .sc-add:active { translate: 0 1px; box-shadow: var(--tt-rim), var(--tt-sink); }
      .sc-gal:focus { outline: none; }
      .sc-gal:focus-visible, .sc-add:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
      .sc-add:focus { outline: none; }
      .sc-gal { height: 36px; border-radius: 999px; padding: 0 14px 0 6px; display: inline-flex; align-items: center; gap: 8px;
                font: inherit; font-size: 13px; font-weight: 600; }
      .sc-gal .trio { display: inline-flex; align-items: center; }
      .sc-gal .disc { position: relative; width: 22px; height: 22px; border-radius: 50%; overflow: hidden; flex: none;
                      box-shadow: 0 0 0 1.5px var(--tt-card), 0 1px 3px rgba(0, 0, 0, 0.22); }
      .sc-gal .disc + .disc { margin-left: -6px; }
      .sc-add { position: relative; width: 36px; height: 36px; padding: 0; border-radius: 50%; display: grid; place-items: center;
                --mdc-icon-size: 20px; }
      .sc-add::before { content: ""; position: absolute; inset: -4px; border-radius: 50%; }
      /* A switch or remote: matches a scene card's centered medallion and 2-line label. */
      .sw { position: relative; box-sizing: border-box; height: 100%; border-radius: 16px; border: 0; cursor: pointer;
            padding: 12px 8px 10px; container-type: inline-size;
            display: flex; flex-direction: column; align-items: center; justify-content: flex-start; gap: 8px;
            text-align: center; background: var(--tt-card); box-shadow: var(--tt-rim), var(--tt-raise);
            color: var(--primary-text-color); font: inherit;
            user-select: none; -webkit-user-select: none; -webkit-tap-highlight-color: transparent;
            transition: translate 120ms, scale 120ms, box-shadow 160ms; }
      .sw:focus { outline: none; }
      .sw:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
      .sw:not([editing]):active { translate: 0 2px; scale: 0.985;
           box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.08), var(--tt-sink); }
      .sw .si { position: relative; width: 56px; height: 56px; border-radius: 50%; flex: none;
                display: grid; place-items: center; --mdc-icon-size: 26px;
                background: color-mix(in srgb, var(--primary-text-color) 7%, var(--tt-card));
                color: color-mix(in srgb, var(--primary-text-color) 82%, transparent);
                box-shadow: 0 3px 10px rgba(0, 0, 0, 0.16), inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 12%, transparent); }
      .sw .swn { width: 100%; font-size: 13px; font-weight: 500; line-height: 16px;
                 display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden;
                 overflow-wrap: break-word; color: var(--primary-text-color); }
      @container (max-width: 108px) {
        .sw .si { width: 50px; height: 50px; }
        .sw .swn { font-size: 12px; line-height: 15px; }
      }
      @media (prefers-reduced-motion: reduce) { .sw { transition: none !important; } }
      .sw[editing] { cursor: grab; gap: 6px; padding-top: 10px; box-shadow: var(--tt-rim), var(--tt-raise);
                     -webkit-touch-callout: none; }
      .sw[editing] .swn { display: block; white-space: nowrap; text-overflow: ellipsis; }
      .sw.dragging { cursor: grabbing; scale: 1.04; box-shadow: var(--tt-rim), 0 12px 28px -8px rgba(0, 0, 0, 0.45); }
      /* Full-width room automations rows; .handle is strictly scoped to .auto-list so .sw remote handles stay intact. */
      .auto-list { display: grid; grid-template-columns: 1fr; gap: 8px; }
      .auto-list .tl { display: flex; align-items: center; gap: 10px; min-height: 56px; padding: 8px 14px; }
      .auto-list .tl.on { background: color-mix(in srgb, var(--primary-color) 9%, var(--tt-card)); }
      .auto-list .tl.on .sub { color: color-mix(in srgb, var(--primary-color) 60%, var(--primary-text-color)); }
      .auto-list .tl:not(.on) .sub { opacity: 0.78; }
      .auto-list .tl.unavailable :is(.run-btn, .ha-sw) { pointer-events: none; }
      .auto-list .tl.edit { padding: 0 14px; }
    `,
      AUTO_EDIT_ROW_CSS
    ];
    _roomsAreasRef;
    _roomsWatchIds;
    _roomsStateTracker;
    _body;
    _ro;
    _width;
    _token;
    _zone;
    _display;
    _children;
    _strips;
    _rows;
    _scroll;
    _scenes;
    _acc;
    _autos;
    _penBtn;
    _sceneActions;
    _managing;
    _ownedSheets;
    constructor() {
      super();
      this._roomsAreasRef = null;
      this._roomsWatchIds = null;
      this._roomsStateTracker = null;
      this._body = null;
      this._ro = null;
      this._width = 0;
      this._token = null;
      this._zone = null;
      this._display = { name: "", icon: "mdi:lightbulb-group" };
      this._children = [];
      this._strips = [];
      this._rows = [];
      this._scroll = /* @__PURE__ */ new Map();
      this._scenes = null;
      this._acc = null;
      this._autos = null;
      this._penBtn = null;
      this._sceneActions = null;
      this._managing = false;
      this._ownedSheets = /* @__PURE__ */ new Set();
    }
    get _roomConfig() {
      return this._config;
    }
    _validate(config) {
      const cfg = config;
      if (cfg?.zone_id == null || cfg.zone_id === "") throw new Error("zone_id is required");
    }
    setConfig(config) {
      super.setConfig(config);
      if (this._body) {
        this._resetState();
        this._body.replaceChildren();
        if (this._hass) this._start();
      }
    }
    getCardSize() {
      return 8;
    }
    _onHass(hass, prev) {
      if (hass) setRoomsHass(hass);
      if (!prev && hass && this._config && this._body) this._start();
      for (const child of this._children) child.hass = hass;
      if (hass) {
        for (const picker of openPickers) picker.setHass(hass);
        for (const routine of openRoutineSheets) routine.hass = hass;
      }
      this._syncAutomations();
      this._maybeCheckRooms(hass);
      if (prev && hass && (hass.language !== prev.language || hass.locale?.language !== prev.locale?.language) && this._zone && this._body) {
        this._show();
      }
    }
    _maybeCheckRooms(hass) {
      watchRoomEntities(
        this,
        hass,
        () => {
          const z2 = this._zone;
          if (!z2) return [];
          return [
            ...new Set(
              [
                z2.light_entity_id,
                ...(z2.lamps ?? []).map((l4) => l4.entity_id),
                ...(z2.plugs ?? []).map((p4) => p4.entity_id)
              ].filter(Boolean)
            )
          ];
        },
        Boolean(this._zone)
      );
    }
    _resetRoomWatch() {
      this._roomsWatchIds = null;
      this._roomsStateTracker = { _seen: null };
      this._roomsAreasRef = this._hass?.areas ?? null;
    }
    _trackSheet(sheet) {
      if (!sheet) return null;
      if (!this.isConnected) {
        sheet.close?.();
        return null;
      }
      if (!this._ownedSheets) this._ownedSheets = /* @__PURE__ */ new Set();
      this._ownedSheets.add(sheet);
      sheet.addEventListener?.("close", () => this._ownedSheets?.delete(sheet), { once: true });
      return sheet;
    }
    _manageEsc = (ev) => {
      if (ev.key === "Escape" && this._managing && !openSheets.size) {
        this._setManaging(false);
        this._syncManageBtn();
      }
    };
    connectedCallback() {
      super.connectedCallback();
      if (this._body) this._ro?.observe(this._body);
      window.addEventListener("keydown", this._manageEsc);
      if (this._hass && this._config) watchShared(this._hass, this);
    }
    _destroyBuilt() {
      for (const strip of this._strips || []) strip.destroy?.();
      this._acc?.sorter?.destroy?.();
      this._autos?.sorter?.destroy?.();
    }
    _resetState() {
      this._destroyBuilt();
      this._children = [];
      this._strips = [];
      this._rows = [];
      this._zone = null;
      this._scenes = null;
      this._acc = null;
      this._autos = null;
      this._penBtn = null;
      this._sceneActions = null;
      this._managing = false;
      this._ownedSheets = /* @__PURE__ */ new Set();
      this._resetRoomWatch();
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      window.removeEventListener("keydown", this._manageEsc);
      unwatchShared(this);
      this._ro?.disconnect();
      this._destroyBuilt();
      const sheets = [...this._ownedSheets || []];
      this._ownedSheets?.clear();
      for (const sheet of sheets) sheet.close?.();
    }
    shouldUpdate() {
      return !this.hasUpdated;
    }
    render() {
      return b2`<div class="body"></div>`;
    }
    firstUpdated(_changed) {
      this._body = this.renderRoot.querySelector(".body");
      if (!this._body) return;
      this._body.addEventListener("scenic-zha-open-light", (ev) => {
        ev.stopPropagation();
        const detail = ev.detail;
        const lamps = Array.isArray(this._zone?.lamps) ? this._zone.lamps : [];
        const lamp = lamps.find((l4) => l4.entity_id === detail?.entity_id);
        if (lamp && this._hass) {
          this._trackSheet(openLightPicker(this._hass, this._zone, lamp, { host: this })?.sheet ?? null);
        }
      });
      this._ro?.disconnect();
      this._ro = new ResizeObserver(() => {
        if (!this._body) return;
        const pad = parseFloat(getComputedStyle(this._body).paddingLeft) || 0;
        this._width = this._body.clientWidth - pad;
        this._size();
      });
      if (this.isConnected) this._ro.observe(this._body);
      if (this._hass && this._config) this._start();
    }
    _start() {
      if (!this._hass) return;
      if (this.isConnected !== false) watchShared(this._hass, this);
      void this._load();
    }
    async _load() {
      if (!this._hass || !this._roomConfig) return;
      const token = this._token = {};
      const setup = lastSetup || await loadSetup(this._hass).catch(() => null);
      const zone = token === this._token && setup ? findZone(setup, this._roomConfig) : null;
      if (!zone || !setup) return;
      this._zone = zone;
      this._resetRoomWatch();
      this._display = zoneDisplay(zone, areaCounts(setup.zones));
      this._show();
    }
    _card(config) {
      const tag = String(config.type ?? "").replace(/^custom:/, "");
      const card = document.createElement(tag);
      card.setConfig(config);
      if (this._hass) card.hass = this._hass;
      this._children.push(card);
      return card;
    }
    _forget(card) {
      this._children = this._children.filter((c4) => c4 !== card);
    }
    _section(title, content) {
      const slot = mk("span", { className: "slot" });
      const head = mk("div", { className: "head" }, mk("h2", { textContent: title }), slot);
      if (content.classList?.contains("strip")) attachScrollButtons(content, slot, title, this._hass);
      return mk("section", {}, head, content);
    }
    _size() {
      if (!(this._width > 0)) return;
      const { cw, rh } = stripSizes(this._width);
      for (const strip of this._strips) strip.size(this._width);
      for (const row of this._rows) {
        row.style.setProperty("--cw", `${cw}px`);
        row.style.setProperty("--rh", `${rh}px`);
        row._syncScrollNav?.();
      }
    }
    _syncManageBtn() {
      if (!this._penBtn) return;
      syncEditPenButton(this._penBtn, this._managing, {
        editLabel: t3("room_manage", this._hass),
        doneLabel: t3("room_manage_done", this._hass),
        lang: this._hass
      });
    }
    _show() {
      const zone = this._zone;
      const cfg = this._roomConfig;
      if (!zone || !cfg || !this._body) return;
      const lamps = Array.isArray(zone.lamps) ? zone.lamps : [];
      const zid = String(zone.zone_id);
      this._destroyBuilt();
      this._children = [];
      this._strips = [];
      this._rows = [];
      this._acc = null;
      this._autos = null;
      this._penBtn = null;
      this._sceneActions = null;
      this._body.replaceChildren();
      const strip = new SceneStrip(this, {
        zoneId: zid,
        roomName: this._display.name,
        selectEntityId: zone.select_entity_id,
        roomLight: zone.light_entity_id,
        memberEntities: lamps.map((l4) => l4.entity_id).filter(Boolean),
        dynamicSwitch: zone.dynamic_switch_entity_id || null,
        admin: Boolean(this._hass?.user?.is_admin)
      });
      strip.restoreScroll(this._scroll, `R:${zid}`);
      this._strips.push(strip);
      this._scenes = this._section(t3("room_scenes", this._hass), strip.grid);
      if (strip.admin) {
        if (this._managing) strip.setEditing(true);
        const slot = this._scenes.querySelector(".slot");
        const penBtn = makeEditPenButton(this._managing, {
          editLabel: t3("room_manage", this._hass),
          doneLabel: t3("room_manage_done", this._hass),
          lang: this._hass
        });
        this._penBtn = penBtn;
        penBtn.addEventListener("click", () => {
          this._setManaging(!strip.editing);
          this._syncManageBtn();
        });
        slot?.append(penBtn);
        const trio = makeTrioDiscs("span");
        const onSheet = (sheet) => {
          this._trackSheet(sheet);
        };
        const isAlive = () => Boolean(this.isConnected);
        const galBtn = mk("button", { type: "button", className: "sc-gal" }, trio, mk("span", { textContent: t3("room_scene_gallery", this._hass) }));
        galBtn.addEventListener("click", () => {
          if (!this._hass) return;
          this._trackSheet(addSceneSheet(
            this._hass,
            { zone_id: zid, name: this._display.name },
            { view: "gallery", rootView: "gallery", onSheet, isAlive }
          ));
        });
        const addLabel = t3("room_create_or_add_scene", this._hass);
        const addBtn = mk("button", { type: "button", className: "sc-add", title: addLabel }, haIcon("mdi:plus"));
        addBtn.setAttribute("aria-label", addLabel);
        addBtn.addEventListener("click", () => {
          if (!this._hass) return;
          this._trackSheet(addSceneSheet(
            this._hass,
            { zone_id: zid, name: this._display.name },
            { view: "hub", rootView: "hub", onSheet, isAlive }
          ));
        });
        const actions = mk("div", { className: "scene-actions" }, galBtn, addBtn);
        actions.hidden = Boolean(cfg.embedded) && !this._managing;
        this._sceneActions = actions;
        this._scenes.append(actions);
      } else {
        this._managing = false;
      }
      this._body.append(
        this._card({ ...zoneHead(zone, this._display, lastSetup?.zones), ...cfg.back ? { back: true } : {} }),
        this._scenes
      );
      if (lamps.length > 0) {
        const row2 = this._row();
        for (const l4 of lamps) {
          row2.append(this._card({
            type: "custom:scenic-zha-light-tile",
            entity: l4.entity_id,
            ...l4.name ? { name: l4.name } : {},
            has_signify: Boolean(l4.signify),
            member_meta: { [l4.entity_id]: { signify: Boolean(l4.signify), dimmable: l4.kind !== "on_off" } }
          }));
        }
        this._body.append(this._section(t3("room_lights", this._hass), row2));
      }
      const row = this._row();
      const accSorter = sortable(
        row,
        () => [...row.children],
        () => Boolean(this._managing),
        (order) => {
          if (!this._hass) return;
          changeShared(this._hass, { type: "set_zone_accessory_order", zone_id: zid, order }, (data) => {
            data.zone_accessory_orders = { ...data.zone_accessory_orders || {}, [zid]: order };
          });
        },
        { autoScroll: true, onDrop: () => this._syncAccessories() }
      );
      this._acc = { section: this._section(t3("room_accessories", this._hass), row), row, key: null, cards: [], sorter: accSorter };
      if (this._managing) {
        row.toggleAttribute("managing", true);
        accSorter.sync();
      }
      this._body.append(this._acc.section);
      const autoList = mk("div", { className: "auto-list" });
      const autoSorter = sortable(
        autoList,
        () => [...autoList.children],
        () => Boolean(this._managing),
        (order) => {
          if (!this._hass) return;
          changeShared(this._hass, { type: "set_automation_order", order }, (data) => {
            const baseline = (data.room_automations ?? []).map((a3) => a3.entity_id);
            data.automation_order = mergeAutomationOrder(data.automation_order ?? [], order, baseline);
          });
        },
        { handle: ".handle", onDrop: () => this._syncAutomations(true) }
      );
      this._autos = {
        section: this._section(t3("room_automations", this._hass), autoList),
        list: autoList,
        sig: null,
        sorter: autoSorter,
        pendingKey: null,
        localeKey: null,
        tracker: { _seen: null }
      };
      if (this._managing) {
        autoList.toggleAttribute("managing", true);
        autoSorter.sync();
      }
      this._body.append(this._autos.section);
      this._sharedChanged();
      this._size();
    }
    _setManaging(on) {
      this._managing = Boolean(on);
      if (this._sceneActions) {
        this._sceneActions.hidden = Boolean(this._roomConfig?.embedded) && !this._managing;
      }
      this._strips[0]?.setEditing(this._managing);
      if (this._acc) {
        this._acc.row.toggleAttribute("managing", this._managing);
        this._acc.sorter.sync();
        this._syncAccessories();
      }
      if (this._autos) {
        this._autos.list.toggleAttribute("managing", this._managing);
        this._autos.sorter.sync();
        this._syncAutomations(true);
      }
    }
    // A one-row strip for lights and accessories.
    _row() {
      const row = mk("div", { className: "strip" });
      freeScroll(row, { skip: () => Boolean(this._managing) });
      this._rows.push(row);
      return row;
    }
    _sharedChanged() {
      const zone = this._zone;
      if (!zone || !this._body) return;
      const fresh = this._roomConfig ? findZone(lastSetup, this._roomConfig) : null;
      if (fresh && fresh !== zone && lastSetup) {
        this._zone = fresh;
        this._resetRoomWatch();
        this._display = zoneDisplay(fresh, areaCounts(lastSetup.zones));
        this._show();
        return;
      }
      const zid = String(zone.zone_id);
      const zoneScenes = shared.data?.zone_scenes?.[zid] ?? zone.scenes;
      const [strip] = this._strips;
      strip?.sync(zoneScenes, shared.data?.layouts?.[zid]);
      if (this._scenes && strip) this._scenes.hidden = !strip.count && !strip.admin;
      if (this._acc) this._syncAccessories();
      if (this._autos) this._syncAutomations(true);
      for (const child of this._children) child.refreshShared?.();
    }
    _syncAccessories() {
      const zone = this._zone;
      const acc = this._acc;
      if (!zone || !acc || acc.sorter?.isDragging()) return;
      const zid = String(zone.zone_id);
      const managing = Boolean(this._managing);
      const switches = (shared.data?.switches ?? []).filter((sw) => (sw.zone_ids ?? []).map(String).includes(zid));
      const plugs = mergeZonePlugs(zone.plugs, shared.data?.labelled_plugs?.[zid]);
      const combined = applyEntityOrder(
        [
          ...switches.map((sw) => ({ kind: "switch", id: sw.entity_id, sw })),
          ...plugs.map((plug) => ({ kind: "plug", id: plug.entity_id, plug }))
        ],
        shared.data?.zone_accessory_orders?.[zid],
        (item) => item.id
      );
      const key = JSON.stringify([managing, switches, plugs, combined.map((item) => item.id)]);
      if (key === acc.key) return;
      acc.key = key;
      for (const card of acc.cards) this._forget(card);
      acc.cards = [];
      const children = combined.map((item) => {
        if (item.kind === "switch") {
          const sw = item.sw;
          const tile = mk(
            "button",
            { type: "button", className: "sw" },
            mk("span", { className: "si" }, haIcon(sw.kind === "tap_dial" ? "mdi:knob" : "mdi:light-switch")),
            mk("span", { className: "swn", textContent: sw.name })
          );
          tile.dataset.id = sw.entity_id;
          tile.toggleAttribute("editing", managing);
          if (managing) tile.append(makeGripHandle(void 0, this._hass));
          tile.addEventListener("click", () => {
            if (!tile.hasAttribute("editing")) this._openSwitch(sw);
          });
          return tile;
        }
        const plug = item.plug;
        const card = this._card({
          type: "custom:scenic-zha-light-tile",
          entity: plug.entity_id,
          ...plug.name ? { name: plug.name } : {},
          plug: true
        });
        card.dataset.id = plug.entity_id;
        card.toggleAttribute("editing", managing);
        card.tabIndex = managing ? 0 : -1;
        card.replaceChildren(...managing ? [makeGripHandle(void 0, this._hass)] : []);
        acc.cards.push(card);
        return card;
      });
      keepFocus(this, managing, acc.row, () => {
        acc.row.replaceChildren(...children);
        return acc.row;
      });
      acc.section.hidden = !acc.row.children.length;
      acc.row._syncScrollNav?.();
    }
    // A read-only panel: the scenes, turn-off targets, and state sync settings for a switch.
    _openSwitch(sw) {
      const formatSyncDelay = (delay) => {
        const d3 = Number(delay);
        if (!(d3 > 0)) return t3("room_switch_immediately", this._hass);
        return t3("room_switch_seconds", this._hass, { n: Number.isInteger(d3) ? d3 : Number(d3.toFixed(1)) });
      };
      const headingStyle = "font-size: 14px; font-weight: 500; color: var(--secondary-text-color);";
      const listStyle = "list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 10px;";
      const swatchIconStyle = "width: 28px; height: 28px; border-radius: 8px; flex: none; display: flex; align-items: center; justify-content: center; background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08); outline: 1px solid var(--divider-color); outline-offset: -1px;";
      const subStyle = "font-size: 12px; color: var(--secondary-text-color);";
      const isSyncOnly = sw.kind === "bound_switch_sync";
      const detached = sw.kind === "detached_switch";
      const targetLights = detached && Array.isArray(sw.lights) && sw.lights.length ? sw.lights.join(", ") : "";
      const syncs = Array.isArray(sw.sync) ? sw.sync : [];
      const sections = [];
      const makeLabel = (label, sub = "") => sub ? mk(
        "div",
        { style: "display: flex; flex-direction: column; gap: 2px; min-width: 0;" },
        mk("span", { textContent: label }),
        mk("span", { textContent: sub, style: subStyle })
      ) : mk("span", { textContent: label });
      if (!isSyncOnly) {
        const heading = mk("div", {
          textContent: t3(sw.kind === "tap_dial" ? "room_switch_buttons" : detached ? "room_switch_toggles" : "room_switch_steps_through", this._hass),
          style: headingStyle
        });
        const listEl = mk("ol", { style: listStyle });
        const items = sw.scenes ?? [];
        if (detached && !items.length) {
          const swatch = mk("span", { style: swatchIconStyle });
          const ic = haIcon("mdi:lightbulb-outline");
          ic.style.cssText = "color: var(--secondary-text-color); --mdc-icon-size: 16px;";
          swatch.append(ic);
          listEl.append(mk(
            "li",
            { style: "display: flex; align-items: center; gap: 12px; font-size: 14px;" },
            swatch,
            makeLabel(t3("room_switch_last_state", this._hass), targetLights)
          ));
        }
        items.forEach((item, i7) => {
          const swatch = mk("span", {
            style: "width: 28px; height: 28px; border-radius: 8px; flex: none; overflow: hidden; outline: 1px solid var(--divider-color); outline-offset: -1px;"
          });
          let label = t3("room_switch_empty", this._hass);
          if (item && "kind" in item && item.kind === "off") {
            swatch.style.cssText += " display: flex; align-items: center; justify-content: center; background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08);";
            const ic = haIcon("mdi:power");
            ic.style.cssText = "color: var(--secondary-text-color); --mdc-icon-size: 16px;";
            swatch.append(ic);
            label = item.name;
          } else {
            const full = item && item.zone_id ? shared.data?.zone_scenes?.[item.zone_id]?.find((s4) => s4.key === item.key) : void 0;
            const wash = full ? sceneLook(sceneColours(full), { raw: full.kind === "effect" })["--wash"] : "none";
            swatch.style.background = `${wash}, var(--card-background-color)`;
            const swImgUrl = full ? sceneImageUrl(full) : null;
            if (swImgUrl) {
              const img = mk("img", {
                alt: "",
                loading: "lazy",
                decoding: "async",
                src: swImgUrl,
                style: "width: 100%; height: 100%; object-fit: cover; display: block;"
              });
              img.addEventListener("error", () => img.remove());
              swatch.append(img);
            }
            if (item && "off" in item && item.off) label = t3("room_switch_off_target", this._hass, { name: item.name, off: item.off });
            else label = item?.name || t3("room_switch_empty", this._hass);
          }
          listEl.append(mk(
            "li",
            { style: "display: flex; align-items: center; gap: 12px; font-size: 14px;" },
            ...detached ? [] : [mk("span", { textContent: String(i7 + 1), style: "width: 20px; color: var(--secondary-text-color);" })],
            swatch,
            makeLabel(label, detached ? targetLights : "")
          ));
        });
        sections.push(heading, listEl);
      }
      let sheet = null;
      if (syncs.length) {
        sections.push(mk("div", {
          textContent: t3("room_switch_state_sync", this._hass),
          style: `${sections.length ? "margin-top: 16px; " : ""}${headingStyle}`
        }));
        const syncList = mk("ol", { style: listStyle });
        for (const item of syncs) {
          const swatch = mk("span", { style: swatchIconStyle });
          const ic = haIcon("mdi:sync");
          ic.style.cssText = "color: var(--secondary-text-color); --mdc-icon-size: 16px;";
          swatch.append(ic);
          const delayNum = Number(item.delay);
          const delayText = delayNum > 0 ? t3("room_switch_polls_after", this._hass, { delay: formatSyncDelay(delayNum) }) : t3("room_switch_polls_immediately", this._hass);
          const sub = !isSyncOnly && item.name && item.name !== sw.name ? `${item.name} · ${delayText}` : delayText;
          const primary = Array.isArray(item.lights) && item.lights.length ? item.lights.join(", ") : t3("room_switch_bound_lights", this._hass);
          const textCol = mk(
            "div",
            { style: "flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px;" },
            mk("span", { textContent: primary }),
            mk("span", { textContent: sub, style: subStyle })
          );
          const rowChildren = [swatch, textCol];
          const itemConfigId = item.config_id;
          if (this._hass?.user?.is_admin && !isSyncOnly && itemConfigId) {
            const editSyncLabel = t3("room_switch_edit_sync", this._hass);
            const editBtn = mk(
              "button",
              {
                type: "button",
                title: editSyncLabel,
                ariaLabel: editSyncLabel,
                style: "background: none; border: 0; padding: 6px; cursor: pointer; color: var(--secondary-text-color); border-radius: 50%; flex: none; display: inline-flex; align-items: center; justify-content: center;",
                onclick: () => {
                  sheet?.close();
                  openHaEditor("automation", itemConfigId);
                }
              },
              haIcon("mdi:pencil-outline")
            );
            editBtn.setAttribute("aria-label", editSyncLabel);
            rowChildren.push(editBtn);
          }
          syncList.append(mk("li", { style: "display: flex; align-items: center; gap: 12px; font-size: 14px;" }, ...rowChildren));
        }
        sections.push(syncList);
      }
      const body = mk("div", { style: "padding: 8px 24px" }, ...sections);
      const swConfigId = sw.config_id;
      const footer = sheetFooter([
        this._hass?.user?.is_admin && swConfigId ? penButton(t3("routine_edit_ha", this._hass), () => {
          sheet?.close();
          openHaEditor("automation", swConfigId);
        }) : null,
        textButton(t3("common_close", this._hass), () => sheet?.close())
      ]);
      sheet = openSheet({ title: sw.name, body, footer });
      this._trackSheet(sheet);
    }
    _syncAutomations(force = false) {
      const box = this._autos;
      const zone = this._zone;
      if (!box || !zone || box.sorter?.isDragging()) return;
      const zid = String(zone.zone_id);
      const states = this._hass?.states ?? {};
      const items = roomAutomationsFor(zid);
      const ids = items.map((a3) => a3.entity_id);
      const watchIds = [.../* @__PURE__ */ new Set([...ids, ...items.flatMap((a3) => summaryHelperIds(a3.summary))])];
      const pendingKey = ids.map((id) => `${id}:${routinePending.get(id)?.value ?? ""}`).join(",");
      const localeKey = `${this._hass?.language || ""}|${this._hass?.locale?.language || ""}|${this._hass?.locale?.time_format || ""}`;
      const changed = !this._hass || statesChanged(box.tracker, this._hass, watchIds);
      if (!force && box.pendingKey === pendingKey && box.localeKey === localeKey && !changed) return;
      box.pendingKey = pendingKey;
      box.localeKey = localeKey;
      const managing = Boolean(this._managing);
      const list = items.map((item) => {
        const id = item.entity_id;
        const st = states[id];
        const off = !st || st.state === "unavailable";
        const on = routineOn(id, st);
        const script = entityDomain(id) === "script";
        const running = !off && !script && on && Number(st?.attributes?.current) > 0;
        const summaryText = formatRoutineSummary(item, { hass: this._hass, zoneId: zid, lang: this._hass });
        const subText = off ? t3("state_unavailable", this._hass) : script ? t3(on ? "routine_running" : "routine_script", this._hass) : summaryText ? running ? t3("routine_running_summary", this._hass, { summary: summaryText }) : summaryText : t3(running ? "routine_running" : on ? "state_on" : "state_off", this._hass);
        return {
          id,
          name: st?.attributes?.friendly_name || id,
          icon: automationIcon(id, st, item.summary),
          on,
          off,
          script,
          subText
        };
      });
      const sig = JSON.stringify(
        managing ? [true, list.map(({ id, name, icon }) => [id, name, icon])] : [false, list]
      );
      if (sig === box.sig) return;
      box.sig = sig;
      box.section.hidden = !list.length;
      const children = managing ? list.map((r5) => makeEditRow({ id: r5.id, icon: r5.icon, name: r5.name, badgeClass: "badge auto-ic", lang: this._hass })) : list.map((r5) => {
        const ic = haIcon(r5.icon);
        ic.classList.add("room-ic");
        const badge = mk("span", { className: "badge auto-ic" }, ic);
        const meta = mk(
          "span",
          { className: "meta" },
          mk("span", { className: "name", textContent: r5.name }),
          mk("span", { className: "sub", textContent: r5.subText })
        );
        const openBtn = mk("button", { type: "button", className: "open" }, badge, meta);
        openBtn.setAttribute("aria-label", t3("routine_open_name", this._hass, { name: r5.name }));
        openBtn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          this._openRoutine(r5.id);
        });
        const ctrl = makeRoutineControl({
          id: r5.id,
          isScript: r5.script,
          getHass: () => this._hass,
          ...r5.script ? { title: t3("routine_run_name", this._hass, { name: r5.name }) } : {},
          lang: this._hass
        });
        ctrl.setAttribute("aria-label", t3(r5.script ? "routine_run_name" : "routine_toggle_name", this._hass, { name: r5.name }));
        if (!r5.script) ctrl.checked = r5.on;
        ctrl.disabled = r5.off;
        const tile = mk("div", { className: `tl${r5.on ? " on" : ""}${r5.off ? " unavailable" : ""}` }, openBtn, ctrl);
        tile.dataset.id = r5.id;
        tile.addEventListener("click", (ev) => {
          if (ev.target?.closest(".ha-sw, .run-btn")) return;
          ev.stopPropagation();
          this._openRoutine(r5.id);
        });
        return tile;
      });
      keepFocus(this, managing, box.list, () => {
        box.list.replaceChildren(...children);
        return box.list;
      });
    }
    _openRoutine(entityId) {
      if (!this._zone) return;
      const routine = document.createElement("scenic-zha-routine");
      routine.setConfig({ type: "custom:scenic-zha-routine", entity_id: entityId, zone_id: String(this._zone.zone_id), sheet: true });
      if (this._hass) routine.hass = this._hass;
      const label = this._hass?.states?.[entityId]?.attributes?.friendly_name || entityId;
      const sheet = openSheet({ title: "", label, body: routine });
      this._trackSheet(sheet);
      routine.addEventListener("scenic-zha-close", () => sheet.close());
      openRoutineSheets.add(routine);
      sheet.addEventListener("close", () => openRoutineSheets.delete(routine));
    }
  };

  // frontend/src/app.ts
  var ScenicZhaApp = class extends ScenicZhaCard {
    static styles = [
      i`
      :host { display: block; }
      [hidden] { display: none !important; }
      .note { padding: 16px; color: var(--secondary-text-color); }
      .note-links { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 12px; }
      .note-links a { color: var(--primary-color); font-weight: 500; text-decoration: none; }
      .note-links a:hover { text-decoration: underline; }
      .app { display: flex; }
      .app.two { height: calc(100vh - var(--header-height, 56px)); height: calc(100dvh - var(--header-height, 56px) - var(--safe-area-inset-top, 0px)); }
      .left { box-sizing: border-box; flex: 1; min-width: 0; padding: 16px; }
      .two .left { flex: none; width: 400px; padding: 24px; overflow-y: auto; border-right: 1px solid var(--divider-color); }
      .right { flex: 1; min-width: 0; }
      .two .right { overflow-y: auto; }
      /* on a phone an open page fills the screen, so a swipe anywhere below it still goes back */
      .app:not(.two) .right { min-height: calc(100vh - var(--header-height, 56px)); min-height: calc(100dvh - var(--header-height, 56px) - var(--safe-area-inset-top, 0px)); }
      .col { --scenic-zha-pad: 16px; }
      .two .col { max-width: 648px; padding-top: 24px; --scenic-zha-pad: 24px; }
      .house { display: grid; gap: 8px; margin-bottom: 0; }
      .rooms { display: grid; grid-template-columns: 1fr; gap: 8px; }
    `,
      TACTILE_CSS,
      BADGE_BASE_CSS,
      FOCUS_CSS,
      EDIT_ROW_CSS,
      HEAD_PEN_CSS,
      i`
      .head { display: flex; align-items: center; gap: 6px; margin: 24px 0 10px; min-height: 28px; }
      .left > .head:first-child { margin-top: 0; }
      h2 { flex: 1; margin: 0; font-size: 12px; font-weight: 600; line-height: 18px; letter-spacing: 0.08em;
           text-transform: uppercase; color: var(--secondary-text-color); }
    `
    ];
    _retryTimer;
    _overviewSorter;
    _tries;
    _token;
    _setup;
    _built;
    _shown;
    _cur;
    _tiles;
    _order;
    _houses;
    _editing;
    _detail;
    _two;
    _ro;
    _roomsAreasRef;
    _roomsStateTracker;
    _roomsWatchIds;
    _overviewScroll;
    _scrollTarget;
    _swipe;
    _el;
    constructor() {
      super();
      this._retryTimer = null;
      this._overviewSorter = null;
      this._tries = 0;
      this._token = null;
      this._setup = null;
      this._built = null;
      this._shown = void 0;
      this._cur = null;
      this._tiles = [];
      this._order = [];
      this._houses = 0;
      this._editing = false;
      this._detail = null;
      this._two = void 0;
      this._ro = null;
      this._roomsAreasRef = null;
      this._roomsStateTracker = { _seen: null };
      this._roomsWatchIds = null;
      this._overviewScroll = null;
      this._scrollTarget = null;
      this._swipe = null;
      this._el = null;
    }
    _resetState() {
      if (this._retryTimer != null) clearTimeout(this._retryTimer);
      this._retryTimer = null;
      this._overviewSorter?.destroy();
      this._overviewSorter = null;
      this._tries = 0;
      this._token = null;
      this._setup = null;
      this._built = null;
      this._shown = void 0;
      this._cur = null;
      this._tiles = [];
      this._order = [];
      this._houses = 0;
      this._editing = false;
      this._detail = null;
      this._roomsAreasRef = null;
      this._roomsStateTracker = { _seen: null };
      this._roomsWatchIds = null;
      this._overviewScroll = null;
      this._scrollTarget = null;
      this._swipe = null;
    }
    setConfig(config) {
      super.setConfig(config);
      if (this._el) {
        this._resetState();
        if (this._hass) void this._load();
      }
    }
    shouldUpdate() {
      return !this.hasUpdated;
    }
    render() {
      return b2`<div class="note" hidden></div><div class="app" hidden><div class="left"></div><div class="right"><div class="col"></div></div></div>`;
    }
    firstUpdated(_changed) {
      const $2 = (sel) => this.renderRoot.querySelector(sel);
      const el = {
        note: $2(".note"),
        app: $2(".app"),
        left: $2(".left"),
        right: $2(".right"),
        col: $2(".col")
      };
      this._el = el;
      el.app.addEventListener("scenic-zha-open", (ev) => {
        ev.preventDefault();
        const detail = ev.detail;
        if (detail?.id != null) this._open(String(detail.id));
      });
      el.col.addEventListener("scenic-zha-back", (ev) => {
        ev.stopPropagation();
        this._back();
      });
      el.right.addEventListener("touchstart", this._swipeStart, { passive: true });
      el.right.addEventListener("touchend", this._swipeEnd, { passive: true });
      el.right.addEventListener("touchcancel", () => {
        this._swipe = null;
      }, { passive: true });
      if (this._hass && this._config) void this._load();
    }
    _onHass(hass, prev) {
      if (!prev && hass && this._config && this._el) void this._load();
      for (const child of [...this._tiles || [], this._detail]) {
        if (child) child.hass = hass;
      }
      if (hass) {
        for (const picker of openPickers) picker.setHass(hass);
        for (const routine of openRoutineSheets) routine.hass = hass;
      }
      this._maybeCheckRooms(hass);
      if (prev && hass && (hass.language !== prev.language || hass.locale?.language !== prev.locale?.language) && this._el) {
        if (this._setup) {
          if (!(this._setup.zones || []).length) this._build();
          this._renderOverview();
        } else if (!this._el.note.hidden) {
          const starting = hass.config?.state !== "RUNNING";
          this._note(
            t3(starting ? "app_starting" : "app_not_set_up", hass),
            starting ? [] : [[t3("app_open_integration", hass), "/config/integrations/integration/scenic_zha"]]
          );
        }
      }
    }
    _maybeCheckRooms(hass) {
      if (hass) setRoomsHass(hass);
      watchRoomEntities(
        this,
        hass,
        () => [...new Set((lastSetup?.zones ?? []).flatMap((z2) => [
          z2.light_entity_id,
          ...(z2.lamps ?? []).map((l4) => l4.entity_id),
          ...(z2.plugs ?? []).map((p4) => p4.entity_id)
        ]).filter(Boolean))],
        Boolean(lastSetup)
      );
    }
    _editEsc = (ev) => {
      if (ev.key === "Escape" && this._editing && !openSheets.size) {
        const hadFocus = Boolean(this._el?.left?.contains(this.shadowRoot?.activeElement ?? null));
        this._editing = false;
        this._renderOverview();
        if (hadFocus) this._el?.left.querySelector(".head .pen")?.focus();
      }
    };
    connectedCallback() {
      super.connectedCallback();
      this._ro?.disconnect();
      this._ro = new ResizeObserver(() => {
        const two = this.clientWidth >= 870;
        if (two === this._two) return;
        this._two = two;
        this._show();
      });
      this._ro.observe(this);
      window.addEventListener("popstate", this._pop);
      window.addEventListener("keydown", this._editEsc);
      if (!this._el || !this._hass || !this._config) return;
      if (this._setup) watchShared(this._hass, this);
      else if (!this._token) void this._load();
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      if (this._retryTimer != null) clearTimeout(this._retryTimer);
      this._retryTimer = null;
      this._token = null;
      this._overviewSorter?.destroy();
      this._overviewSorter = null;
      closeAllSheets();
      unwatchShared(this);
      this._ro?.disconnect();
      window.removeEventListener("popstate", this._pop);
      window.removeEventListener("keydown", this._editEsc);
    }
    _note(text = "", links = []) {
      if (!this._el) return;
      const nodes = [];
      if (text) nodes.push(mk("div", { textContent: text }));
      if (links.length) {
        nodes.push(mk("div", { className: "note-links" }, ...links.map(([label, path]) => {
          const a3 = mk("a", { href: path, textContent: label });
          a3.addEventListener("click", (ev) => {
            ev.preventDefault();
            navigateHa(path);
          });
          return a3;
        })));
      }
      this._el.note.replaceChildren(...nodes);
      this._el.note.hidden = !text;
      this._el.app.hidden = Boolean(text);
    }
    _load() {
      return retryLoad(this, (setup) => {
        if (!setup) return false;
        this._setup = setup;
        this._built = null;
        this._roomsWatchIds = null;
        this._roomsStateTracker = { _seen: null };
        if (this.isConnected !== false && this._hass) watchShared(this._hass, this);
        this._build();
        return true;
      }, () => {
        const starting = this._hass?.config?.state !== "RUNNING";
        this._note(
          t3(starting ? "app_starting" : "app_not_set_up", this._hass),
          starting ? [] : [[t3("app_open_integration", this._hass), "/config/integrations/integration/scenic_zha"]]
        );
      });
    }
    // Rooms are found automatically: when they change, checkRooms loads a fresh setup.
    _sharedChanged() {
      if (!this._setup) return;
      if (lastSetup && lastSetup !== this._setup) {
        this._setup = lastSetup;
        this._built = null;
        this._roomsWatchIds = null;
        this._roomsStateTracker = { _seen: null };
      } else if (!shared.data) return;
      this._build();
      for (const tile of this._tiles || []) tile.refreshShared?.();
    }
    _build() {
      if (!this._setup) return;
      const zones = this._setup.zones || [];
      this._note(
        zones.length ? "" : t3("app_no_rooms", this._hass),
        zones.length ? [] : [
          [t3("app_configure_zha_groups", this._hass), "/config/zha/groups"],
          [t3("app_open_integration", this._hass), "/config/integrations/integration/scenic_zha"]
        ]
      );
      const rooms = applyEntityOrder(defaultRoomOrder(zones), shared.data?.room_order, (z2) => String(z2.zone_id));
      const houses = zones.filter((z2) => z2.umbrella);
      const ordered = [...houses, ...rooms];
      if (this._cur && !ordered.some((z2) => String(z2.zone_id) === this._cur.id)) this._cur = null;
      const key = ordered.map((z2) => z2.zone_id).join();
      if (key === this._built) return;
      this._built = key;
      const counts = areaCounts(zones);
      this._tiles = ordered.map((zone) => {
        const tile = document.createElement("scenic-zha-room-tile");
        tile.toggleAttribute("house", Boolean(zone.umbrella));
        tile.setConfig(zoneHead(zone, zoneDisplay(zone, counts), zones));
        if (this._hass) tile.hass = this._hass;
        return tile;
      });
      this._order = ordered;
      this._renderOverview(houses.length);
      this._show();
    }
    _isAdmin() {
      return Boolean(this._hass?.user?.is_admin);
    }
    // Whole House first, then the Rooms heading (an admin gets inline Edit/Done) and the
    // rooms; every tile is one full-width row. Edit swaps in flat grip tiles so rooms
    // drag by their handle.
    _renderOverview(houseCount = this._houses) {
      if (!this._el) return;
      const leftEl = this._el.left;
      this._houses = houseCount;
      const admin = this._isAdmin();
      const editing = admin && this._editing;
      let tiles = this._tiles;
      if (editing) {
        tiles = this._tiles.map((tile, i7) => {
          const cfg = tile._config;
          return makeEditRow({
            id: this._order[i7].zone_id,
            icon: cfg?.icon || "mdi:lightbulb-group",
            name: cfg?.name || "",
            handleTitle: t3("room_drag_to_reorder", this._hass),
            lang: this._hass,
            withHandle: i7 >= houseCount,
            focusable: i7 >= houseCount
          });
        });
      }
      this._overviewSorter?.destroy();
      this._overviewSorter = null;
      const rooms = mk("div", { className: "rooms" }, ...tiles.slice(houseCount));
      if (editing) {
        this._overviewSorter = sortable(rooms, () => [...rooms.children], () => this._editing, (ids) => {
          if (!this._hass) return;
          const order = [...this._order.slice(0, houseCount).map((z2) => String(z2.zone_id)), ...ids];
          changeShared(this._hass, { type: "set_room_order", order }, (data) => {
            data.room_order = order;
          });
        }, { handle: ".handle" });
        this._overviewSorter.sync();
      }
      const head = mk("div", { className: "head" }, mk("h2", { textContent: t3("app_rooms", this._hass) }));
      if (admin) {
        const penBtn = makeEditPenButton(editing, {
          editLabel: t3("app_edit_order", this._hass),
          doneLabel: t3("app_done_editing_order", this._hass),
          lang: this._hass
        });
        penBtn.addEventListener("click", () => {
          const hadFocus = this.shadowRoot?.activeElement === penBtn;
          this._toggleEdit();
          if (hadFocus) leftEl.querySelector(".head .pen")?.focus();
        });
        head.append(penBtn);
      }
      keepFocus(this, editing, ".left > .rooms", () => {
        leftEl.replaceChildren(
          ...houseCount ? [mk("div", { className: "house" }, ...tiles.slice(0, houseCount))] : [],
          head,
          rooms
        );
        return rooms;
      });
    }
    _toggleEdit() {
      this._editing = !this._editing;
      this._renderOverview();
    }
    // What the right pane (or the phone's full screen) shows: the opened
    // page, or on desktop the first room until another is picked.
    _current() {
      const first = this._order?.[0];
      return this._cur || (this._two && first ? { kind: "room", id: String(first.zone_id) } : null);
    }
    // The open room's tile gets the outline, on desktop.
    _mark() {
      const cur = this._two && this._current();
      for (const tile of this._tiles) {
        const cfg = tile._config;
        tile.toggleAttribute("sel", Boolean(cur && cur.id === cfg?.zone_id));
      }
    }
    _show() {
      if (!this._setup || !this._el) return;
      const { app, left, right, col } = this._el;
      const cur = this._current();
      app.classList.toggle("two", Boolean(this._two));
      left.hidden = !this._two && Boolean(this._cur);
      right.hidden = !this._two && !this._cur;
      this._mark();
      const key = cur ? `room:${cur.id}:${Boolean(this._two)}` : null;
      if (key === this._shown) return;
      this._shown = key;
      this._detail = null;
      col.replaceChildren();
      right.scrollTop = 0;
      if (cur) {
        const page = document.createElement("scenic-zha-room");
        const roomCfg = {
          type: "custom:scenic-zha-room",
          zone_id: cur.id,
          back: !this._two
        };
        page.setConfig(roomCfg);
        if (this._hass) page.hass = this._hass;
        col.append(page);
        this._detail = page;
        if (!this._two) {
          const scroller = this._scrollTarget || scrollingAncestor(right);
          if (scroller) scroller.scrollTop = 0;
        }
      } else if (!this._two && this._overviewScroll != null) {
        const top = this._overviewScroll;
        const scroller = this._scrollTarget || scrollingAncestor(left);
        this._overviewScroll = null;
        const restore = () => {
          if (scroller) scroller.scrollTop = top;
        };
        restore();
        if (typeof requestAnimationFrame === "function") requestAnimationFrame(restore);
      }
    }
    // On a phone the room page gets its own history entry, so the system back gesture returns to the overview.
    _open(id) {
      if (!this._two && this._el) {
        const prevState = history.state && typeof history.state === "object" ? history.state : {};
        const nextState = {
          ...prevState,
          scenicZha: true,
          room: String(id)
        };
        if (!this._cur) {
          const scroller = scrollingAncestor(this._el.left);
          this._scrollTarget = scroller;
          this._overviewScroll = scroller ? scroller.scrollTop : window.scrollY || 0;
          history.pushState(nextState, "");
        } else {
          history.replaceState(nextState, "");
        }
      }
      this._cur = { kind: "room", id: String(id) };
      this._show();
    }
    _back() {
      const st = history.state;
      if (!this._two && st?.scenicZha) {
        history.back();
        return;
      }
      this._cur = null;
      this._show();
    }
    // A one-finger swipe to the right presses the page's visible back arrow. It
    // starts only on plain page or a strip scrolled to its start (light tiles
    // included: their brightness drag is up and down only), not on Manage
    // strips, sliders, drag handles, form fields or open sheets.
    _swipeStart = (ev) => {
      const skip = ".strip[managing], input, textarea, select, ha-textfield, ha-select, .handle";
      this._swipe = null;
      if (ev.touches.length !== 1 || this._editing || document.querySelector("scenic-zha-sheet")) return;
      const path = ev.composedPath();
      if (path.some((n5) => Boolean(n5?.matches?.(skip)))) return;
      const strip = path.find((n5) => Boolean(n5?.matches?.(".strip")));
      if (strip && strip.scrollLeft > 0) return;
      const t6 = ev.touches[0];
      this._swipe = { x: t6.clientX, y: t6.clientY, t: ev.timeStamp };
    };
    _swipeEnd = (ev) => {
      const s4 = this._swipe;
      this._swipe = null;
      const t6 = ev.changedTouches[0];
      if (!s4 || !t6 || ev.touches.length || !this._el) return;
      const dx = t6.clientX - s4.x;
      if (dx < 72 || Math.abs(t6.clientY - s4.y) > dx / 2 || ev.timeStamp - s4.t > 600) return;
      const find = (root) => {
        for (const node of root.querySelectorAll("*")) {
          const hit = node.matches(".back") && node.getClientRects().length ? node : node.shadowRoot ? find(node.shadowRoot) : null;
          if (hit) return hit;
        }
        return null;
      };
      find(this._el.col)?.click();
    };
    // Handle Room -> Overview back navigation and close open sheets.
    _pop = () => {
      closeAllSheets();
      const st = history.state;
      if (st?.scenicZha) {
        if (st.room != null && (!this._cur || this._cur.kind !== "room" || this._cur.id !== String(st.room))) {
          this._cur = { kind: "room", id: String(st.room) };
          this._show();
        }
        return;
      }
      if (!this._cur) return;
      this._cur = null;
      this._show();
    };
  };
  var ScenicZhaLightCard = class extends ScenicZhaCard {
    static styles = i`:host { display: block; }`;
    _retryTimer;
    _inner;
    _token;
    _tries;
    constructor() {
      super();
      this._retryTimer = null;
      this._inner = null;
      this._token = null;
      this._tries = 0;
    }
    _validate(config) {
      const cfg = config;
      if (!cfg?.zone_id && !cfg?.entity) {
        throw new Error(t3("app_card_choose_error", this._hass));
      }
    }
    setConfig(config) {
      this._validate(config);
      if (this._retryTimer != null) clearTimeout(this._retryTimer);
      this._retryTimer = null;
      this._config = config;
      this._inner = null;
      this._token = null;
      this._tries = 0;
      this._seen = null;
      this._watchIds = null;
      void this._build();
      this.requestUpdate();
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      if (this._retryTimer != null) clearTimeout(this._retryTimer);
      this._retryTimer = null;
      this._token = null;
    }
    _onHass(hass, _prev) {
      if (this._inner) this._inner.hass = hass;
      else if (!this._token) void this._build();
    }
    getCardSize() {
      return 6;
    }
    shouldUpdate() {
      return !this.hasUpdated;
    }
    render() {
      return b2`<slot></slot>`;
    }
    _build() {
      return retryLoad(this, (setup) => {
        const zone = setup && this._config ? findZone(setup, this._config) : null;
        if (!zone) return false;
        const inner = document.createElement("scenic-zha-room");
        const roomCfg = { type: "custom:scenic-zha-room", zone_id: String(zone.zone_id), embedded: true };
        inner.setConfig(roomCfg);
        inner.hass = this._hass;
        this._inner = inner;
        this.replaceChildren(inner);
        return true;
      }, (setup) => {
        this.replaceChildren(mk("ha-card", {
          style: "padding: 16px;",
          textContent: t3(setup ? "app_room_not_found" : "app_not_set_up", this._hass)
        }));
      });
    }
    static async getStubConfig(hass) {
      const setup = lastSetup || (hass ? await loadSetup(hass).catch(() => null) : null);
      if (setup?.zones?.length) {
        const zone = setup.zones.find((z2) => !z2.umbrella) || setup.zones[0];
        return { zone_id: String(zone.zone_id) };
      }
      const light = Object.keys(hass?.states || {}).find((id) => id.startsWith("light."));
      return { entity: light || "" };
    }
    static getConfigElement() {
      return document.createElement("scenic-zha-light-card-editor");
    }
  };
  var ScenicZhaLightCardEditor = class extends i4 {
    static properties = {
      _config: { state: true },
      _zones: { state: true }
    };
    _hass;
    _zonesLoaded;
    _loadingZones;
    _zoneRetryTimer;
    _zoneLoadTries;
    _refreshedOnce;
    _schemaKey;
    _cachedSchema;
    _dataKey;
    _cachedData;
    constructor() {
      super();
      this._config = null;
      this._zones = null;
      this._hass = null;
      this._zonesLoaded = false;
      this._loadingZones = false;
      this._zoneRetryTimer = null;
      this._zoneLoadTries = 0;
      this._refreshedOnce = false;
      this._schemaKey = null;
      this._cachedSchema = [];
      this._dataKey = null;
      this._cachedData = {};
    }
    setConfig(config) {
      this._config = config;
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      if (this._zoneRetryTimer != null) clearTimeout(this._zoneRetryTimer);
      this._zoneRetryTimer = null;
    }
    get hass() {
      return this._hass;
    }
    set hass(hass) {
      const prev = this._hass;
      this._hass = hass;
      if (hass && !this._zonesLoaded && !this._loadingZones && !this._zoneRetryTimer && this._zoneLoadTries < 3) {
        void this._loadZones();
      }
      this.requestUpdate("hass", prev);
    }
    async _loadZones() {
      if (!this._hass || this._loadingZones) return;
      this._loadingZones = true;
      const force = !this._refreshedOnce;
      this._refreshedOnce = true;
      try {
        const setup = await loadSetup(this._hass, force);
        this._zones = setup?.zones || [];
        this._zonesLoaded = true;
        this._zoneLoadTries = 0;
      } catch {
        this._zonesLoaded = false;
        this._zoneLoadTries = (this._zoneLoadTries || 0) + 1;
        if (this._zoneLoadTries < 3) {
          this._zoneRetryTimer = setTimeout(() => {
            this._zoneRetryTimer = null;
            if (this.isConnected && !this._zonesLoaded && !this._loadingZones) void this._loadZones();
          }, CARD_RETRY_S * 1e3);
        }
      } finally {
        this._loadingZones = false;
      }
    }
    _schema() {
      if (this._zones?.length) {
        const counts = areaCounts(this._zones);
        const options = this._zones.map((z2) => ({
          value: String(z2.zone_id),
          label: zoneDisplay(z2, counts).name
        }));
        return [{
          name: "zone_id",
          selector: { select: { mode: "dropdown", options } }
        }];
      }
      return [{
        name: "entity",
        selector: { entity: { filter: { domain: "light" } } }
      }];
    }
    _formData() {
      if (!this._config) return {};
      if (this._zones?.length) {
        const matched = findZone({ add_dashboard: false, zones: this._zones }, this._config);
        return { zone_id: matched ? String(matched.zone_id) : this._config.zone_id ?? "" };
      }
      return { entity: this._config.entity ?? "" };
    }
    _computeLabel = (field) => {
      const labels = {
        zone_id: t3("app_card_editor_room", this._hass),
        entity: t3("app_card_editor_light", this._hass)
      };
      return labels[field.name] || field.name;
    };
    _onValueChanged = (ev) => {
      if (!this._config) return;
      const detail = ev.detail;
      const value = detail?.value || {};
      const { zone_id: _zoneId, entity: _entity, ...rest } = this._config;
      const config = { ...rest, type: this._config.type };
      if (value.zone_id) config.zone_id = value.zone_id;
      else if (value.entity) config.entity = value.entity;
      this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
    };
    willUpdate(_changed) {
      if (!this._hass || !this._config) return;
      const schemaKey = this._zones?.length ? `zones:${this._zones.map((z2) => z2.zone_id).join(",")}` : "entity";
      if (this._schemaKey !== schemaKey) {
        this._schemaKey = schemaKey;
        this._cachedSchema = this._schema();
      }
      const data = this._formData();
      const dataKey = JSON.stringify(data);
      if (this._dataKey !== dataKey) {
        this._dataKey = dataKey;
        this._cachedData = data;
      }
    }
    render() {
      if (!this._hass || !this._config) return A;
      return b2`
      <ha-form
        .hass=${this._hass}
        .computeLabel=${this._computeLabel}
        .schema=${this._cachedSchema}
        .data=${this._cachedData}
        @value-changed=${this._onValueChanged}
      ></ha-form>
    `;
    }
  };

  // frontend/src/ha-integration.ts
  function createLightRecolour({
    colour,
    log = console,
    maxErrors = 3,
    maxMissStreak = 12
  }) {
    const haRule = (rgb) => {
      let [h3, s4, v2] = rgbToHsv(rgb);
      if (s4 < 0.1) v2 = 225;
      else if (s4 < 0.4) s4 = 0.4;
      return hsvToRgb(h3, s4, v2);
    };
    const fromHex = (text) => {
      const m3 = /^#([0-9a-f]{6})$/i.exec(text);
      return m3 ? [0, 2, 4].map((i7) => parseInt(m3[1].slice(i7, i7 + 2), 16)) : null;
    };
    const close = (a3, b3) => a3.every((n5, i7) => Math.abs(n5 - b3[i7]) <= 2);
    const validRgb = (v2) => Array.isArray(v2) && v2.length >= 3 && v2.slice(0, 3).every((n5) => typeof n5 === "number" && Number.isFinite(n5));
    const TARGETS = [
      {
        tag: "hui-tile-card",
        // icon, border, ripple and the brightness slider feature all use --tile-color
        props: ["--tile-color"],
        find: (el) => el.shadowRoot?.querySelector('ha-card[style*="--tile-color"]'),
        stateObj: (el) => el._config?.entity ? el.hass?.states?.[el._config.entity] : void 0,
        skip: (el) => Boolean(el._config?.color)
      },
      {
        tag: "ha-state-control-light-brightness",
        // the big slider in a light's dialog
        props: ["--control-slider-color", "--control-slider-background"],
        find: (el) => el.shadowRoot?.querySelector('ha-control-slider[style*="--control-slider-color"]'),
        stateObj: (el) => el.stateObj,
        skip: () => false
      }
    ];
    const info = { active: false, backedOff: false, reason: "", matched: 0, missed: 0, errors: 0 };
    let missStreak = 0;
    const installed = /* @__PURE__ */ new Map();
    const pending = /* @__PURE__ */ new Set();
    const original = /* @__PURE__ */ new WeakMap();
    const ours = /* @__PURE__ */ new WeakMap();
    const touched = /* @__PURE__ */ new Set();
    let pruneAt = 200;
    const tracked = /* @__PURE__ */ new WeakSet();
    const memo = /* @__PURE__ */ new Map();
    const newHex = (rgb) => {
      const key = rgb.slice(0, 3).join(",");
      const cached = memo.get(key);
      if (cached !== void 0) return cached;
      const out = colour(rgb.slice(0, 3));
      if (!validRgb(out)) throw new Error("colour() didn't return an rgb triple");
      if (memo.size > 500) memo.clear();
      const formatted = hex(out);
      memo.set(key, formatted);
      return formatted;
    };
    function backOff(reason) {
      if (info.backedOff) return;
      info.backedOff = true;
      info.reason = reason;
      log.warn?.(`Scenic-ZHA: light cards are back in Home Assistant's own colours (${reason}).`);
      restoreAll();
    }
    function apply(target, el) {
      if (!info.active || info.backedOff) return;
      try {
        if (target.skip(el)) return;
        const node = target.find(el);
        const stateObj = target.stateObj(el);
        const rgb = stateObj?.attributes?.rgb_color;
        if (!node || !validRgb(rgb)) return;
        const known = haRule(rgb.slice(0, 3));
        const sourceRgb = stateRgb(stateObj) || rgb;
        for (const prop of target.props) {
          const current = node.style.getPropertyValue(prop).trim();
          const mine = ours.get(node)?.[prop];
          if (current === mine) continue;
          const seen = fromHex(current);
          if (!seen) continue;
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
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        if (++info.errors >= maxErrors) backOff(`errors: ${msg}`);
      }
    }
    function restoreAll() {
      pruneAt = 200;
      for (const ref of touched) {
        const node = ref.deref();
        if (!node) continue;
        tracked.delete(node);
        try {
          const saved = original.get(node);
          for (const [prop, mine] of Object.entries(ours.get(node) ?? {})) {
            if (saved && prop in saved && node.style.getPropertyValue(prop).trim() === mine) {
              node.style.setProperty(prop, saved[prop]);
            }
          }
          original.delete(node);
          ours.delete(node);
        } catch {
        }
      }
      touched.clear();
    }
    function wrap(target, ctor) {
      const proto = ctor?.prototype;
      if (!proto || installed.has(target.tag)) return;
      if (typeof proto.updated !== "function" || typeof proto.requestUpdate !== "function") {
        log.warn?.(`Scenic-ZHA: ${target.tag} isn't what it used to be, so its colours are left alone.`);
        return;
      }
      const previous = Object.getOwnPropertyDescriptor(proto, "updated") ?? null;
      const inherited = proto.updated;
      const wrapper = function(...args) {
        try {
          return inherited.apply(this, args);
        } finally {
          apply(target, this);
        }
      };
      Object.defineProperty(proto, "updated", { value: wrapper, writable: true, configurable: true });
      installed.set(target.tag, { proto, wrapper, previous });
    }
    function unwrap(tag) {
      const rec = installed.get(tag);
      if (!rec || rec.proto.updated !== rec.wrapper) return;
      installed.delete(tag);
      if (rec.previous) Object.defineProperty(rec.proto, "updated", rec.previous);
      else delete rec.proto.updated;
    }
    function sweep() {
      const tags = new Set(TARGETS.map((t6) => t6.tag));
      const walk = (root, depth) => {
        if (depth > 40) return;
        for (const el of root.querySelectorAll("*")) {
          const recolourable = el;
          if (tags.has(el.localName) && typeof recolourable.requestUpdate === "function") recolourable.requestUpdate();
          if (el.shadowRoot) walk(el.shadowRoot, depth + 1);
        }
      };
      try {
        walk(document, 0);
      } catch {
      }
    }
    function enable() {
      if (!window.customElements || typeof WeakRef !== "function") return false;
      Object.assign(info, { active: true, backedOff: false, reason: "", errors: 0 });
      missStreak = 0;
      for (const target of TARGETS) {
        if (installed.has(target.tag) || pending.has(target.tag)) continue;
        const ctor = customElements.get(target.tag);
        if (ctor) wrap(target, ctor);
        else {
          pending.add(target.tag);
          void customElements.whenDefined(target.tag).then(() => {
            pending.delete(target.tag);
            if (!info.active || info.backedOff) return;
            wrap(target, customElements.get(target.tag));
            sweep();
          });
        }
      }
      sweep();
      return true;
    }
    function disable() {
      info.active = false;
      restoreAll();
      for (const tag of [...installed.keys()]) unwrap(tag);
      sweep();
    }
    return { enable, disable, status: () => ({ ...info }) };
  }
  var OVERVIEW_LIGHTS_RE = /^\/(?:light|(?:home|lovelace)\/lights?)(?:\/|$)/;
  function isOverviewLightsPath(pathname, targetPath) {
    if (typeof pathname !== "string" || typeof targetPath !== "string" || !targetPath.trim()) return false;
    const norm = (p5) => p5.replace(/\/+$/, "") || "/";
    const p4 = norm(pathname);
    const t6 = norm(targetPath.trim());
    if (t6 === "/" || p4 === "/" || p4 === t6 || p4.startsWith(`${t6}/`)) return false;
    return OVERVIEW_LIGHTS_RE.test(p4);
  }
  function createOverviewLightsRedirect({
    win: win2 = window,
    loc = globalThis.location,
    hist = globalThis.history,
    makeEvent = (type, detail) => new CustomEvent(type, { detail })
  } = {}) {
    let active = false;
    let redirecting = false;
    let target = null;
    const check = () => {
      if (!active || redirecting || !target || !loc || !isOverviewLightsPath(loc.pathname, target)) {
        return false;
      }
      redirecting = true;
      try {
        hist.replaceState(null, "", `${target}${loc.search || ""}`);
        win2.dispatchEvent(makeEvent("location-changed", { replace: true }));
        return true;
      } finally {
        redirecting = false;
      }
    };
    const enable = (targetPath) => {
      const clean = typeof targetPath === "string" ? targetPath.trim().replace(/\/+$/, "") : "";
      if (!clean || !clean.startsWith("/") || /^\/[\/\\]/.test(clean)) {
        disable();
        return false;
      }
      target = clean;
      if (!active) {
        active = true;
        win2.addEventListener("location-changed", check);
        win2.addEventListener("popstate", check);
      }
      return check();
    };
    const disable = () => {
      target = null;
      if (!active) return;
      active = false;
      win2.removeEventListener("location-changed", check);
      win2.removeEventListener("popstate", check);
    };
    return { enable, disable, check, status: () => ({ active, target }) };
  }
  var uiState = { dashboardPath: null, redirectEnabled: false, applyRedirect: null };
  async function followUiOptions() {
    const hass = await pageHass();
    if (!hass) return;
    const recolour = createLightRecolour({ colour: shownColour });
    const redirect = createOverviewLightsRedirect();
    const win2 = window;
    win2.__scenicZhaRecolour = recolour;
    win2.__scenicZhaOverviewRedirect = redirect;
    let recolourOn = false;
    const setRecolour = (want) => {
      if (want === recolourOn) return;
      recolourOn = want;
      if (want) recolour.enable();
      else recolour.disable();
    };
    const applyRedirect = () => {
      if (uiState.redirectEnabled && uiState.dashboardPath) redirect.enable(uiState.dashboardPath);
      else redirect.disable();
    };
    uiState.applyRedirect = applyRedirect;
    let stopWake = null;
    const clearWake = () => {
      stopWake?.();
      stopWake = null;
    };
    const subscribe = (tries = 0) => {
      clearWake();
      const haEl = document.querySelector("home-assistant");
      const conn = haEl?.hass?.connection || hass.connection;
      if (!conn) return;
      conn.subscribeMessage((msg) => {
        setRecolour(Boolean(msg.recolour_light_cards));
        uiState.redirectEnabled = Boolean(msg.redirect_overview_lights);
        uiState.dashboardPath = msg.dashboard_path || null;
        applyRedirect();
      }, { type: `${DOMAIN}/ui_options` }).catch(() => {
        if (tries < SHARED_TRIES) {
          setTimeout(() => subscribe(tries + 1), SHARED_RETRY_S * 1e3);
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
  async function pageHass() {
    for (let i7 = 0; i7 < 120; i7++) {
      const haEl = document.querySelector("home-assistant");
      const hass = haEl?.hass;
      if (hass?.connection && hass.user) return hass;
      await new Promise((r5) => setTimeout(r5, 1e3));
    }
    return null;
  }
  async function addDashboard() {
    const hass = await pageHass();
    if (!hass?.user?.is_admin) return;
    let setup = null;
    for (let i7 = 0; i7 < 20 && !setup; i7++) {
      setup = await loadSetup(hass, false, { preload: false }).catch(() => null);
      if (!setup) await new Promise((r5) => setTimeout(r5, 15e3));
    }
    if (!setup?.add_dashboard) return;
    const { claimed } = await hass.callWS({ type: `${DOMAIN}/claim_dashboard` }).catch(() => ({ claimed: false }));
    if (!claimed) return;
    try {
      const dashboards = await hass.callWS({ type: "lovelace/dashboards/list" });
      for (const d3 of dashboards) {
        const config = await hass.callWS({
          type: "lovelace/config",
          url_path: d3.url_path
        }).catch(() => null);
        if (config?.strategy?.type === STRATEGY) return;
      }
      const taken = dashboards.some((d3) => d3.url_path === "lights") || hass.panels?.lights;
      const urlPath = taken ? "scenic-zha-lights" : "lights";
      await hass.callWS({
        type: "lovelace/dashboards/create",
        url_path: urlPath,
        allow_single_word: true,
        mode: "storage",
        title: "Lights",
        icon: "mdi:lamps",
        show_in_sidebar: true,
        require_admin: false
      });
      await hass.callWS({ type: "lovelace/config/save", url_path: urlPath, config: { strategy: { type: STRATEGY } } });
      uiState.dashboardPath = `/${urlPath}`;
      uiState.applyRedirect?.();
    } catch {
      hass.callWS({ type: `${DOMAIN}/claim_dashboard`, release: true }).catch(() => {
      });
    }
  }
  function startHaIntegration() {
    const win2 = window;
    if (!win2.scenicZhaUiOptionsFollowing) {
      win2.scenicZhaUiOptionsFollowing = true;
      void followUiOptions();
    }
    if (!win2.scenicZhaAddingDashboard) {
      win2.scenicZhaAddingDashboard = true;
      void addDashboard();
    }
  }

  // frontend/src/light-bar.ts
  var ScenicZhaLightBarBase = class extends ScenicZhaCard {
    static properties = {
      _dragging: { state: true }
    };
    _pending;
    _dragged;
    _propBase;
    _viewState;
    constructor() {
      super();
      this._dragging = null;
      this._pending = null;
      this._dragged = null;
      this._propBase = null;
      this._viewState = null;
    }
    get _barConfig() {
      return this._config || { entity: "" };
    }
    _validate(config) {
      const cfg = config;
      if (!cfg?.entity || typeof cfg.entity !== "string") {
        throw new Error("entity must be a light entity_id");
      }
    }
    setConfig(config) {
      this._settle();
      this._clearDragged();
      this._propBase = null;
      super.setConfig(config);
    }
    getCardSize() {
      return 2;
    }
    get _members() {
      const cfg = this._barConfig;
      return Array.isArray(cfg.member_entities) && cfg.member_entities.length ? cfg.member_entities : null;
    }
    _lightIds() {
      return [.../* @__PURE__ */ new Set([this._barConfig.entity, ...this._members || []])];
    }
    _watching() {
      const cfg = this._barConfig;
      return [
        ...new Set([cfg.entity, ...this._members || [], cfg.select_entity_id].filter((id) => Boolean(id)))
      ];
    }
    connectedCallback() {
      super.connectedCallback();
      lightBars.add(this);
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      queueMicrotask(() => {
        if (!this.isConnected) {
          lightBars.delete(this);
          this._settle();
          this._clearDragged();
          this._dragging = null;
          this._propBase = null;
        }
      });
    }
    refreshShared() {
      this.requestUpdate();
    }
    _update() {
      this.requestUpdate();
    }
    // The scene whose colours the light shows: the room's running scene or the lamp's Own Scene.
    _activeScene() {
      const cfg = this._barConfig;
      if (!cfg.zone_id && !cfg.select_entity_id) {
        return pickedTiles.get(cfg.entity)?.scene || lampScene(cfg.entity);
      }
      return activeZoneScene(this._hass, cfg.zone_id ?? null, cfg.select_entity_id ?? null, cfg.scenes ?? null);
    }
    _memberSignify(id) {
      return memberSignify(this._barConfig, id);
    }
    _memberDimmable(id, state) {
      return memberDimmable(this._barConfig, id, state);
    }
    _memberMinBri(id, baseBri) {
      return memberMinBri(this._barConfig, id, baseBri);
    }
    _onDimmableMembers() {
      if (!this._members || !this._hass) return [];
      const out = [];
      for (const id of this._members) {
        const state = this._hass.states[id];
        if (!isLightOffline(id, state) && state?.state === "on" && this._memberDimmable(id, state) && typeof state.attributes?.brightness === "number") {
          out.push({ id, state, bri: state.attributes.brightness });
        }
      }
      return out;
    }
    _selectState() {
      const selId = this._barConfig.select_entity_id;
      return selId ? this._hass?.states[selId]?.state ?? null : null;
    }
    _clearDragged() {
      if (this._dragged?.timer != null) clearTimeout(this._dragged.timer);
      this._dragged = null;
    }
    _startDragHold(pct, watch, targets) {
      this._settle();
      this._clearDragged();
      const seen = new Map(watch.map((id) => [id, this._hass?.states[id]]));
      this._dragged = {
        pct,
        watch,
        targets,
        seen,
        narrowed: false,
        timer: setTimeout(() => {
          this._dragged = null;
          this.requestUpdate();
        }, PENDING_MS)
      };
    }
    _callLight(service, data, target) {
      if (!this._hass) return;
      const hass = this._hass;
      const dragged = this._dragged;
      const propBase = this._propBase;
      catchToast(hass.callService("light", service, data, target), (err) => {
        let changed = false;
        if (dragged && this._dragged === dragged) {
          this._clearDragged();
          changed = true;
        }
        if (propBase && this._propBase === propBase) {
          this._propBase = null;
          changed = true;
        }
        const singleId = typeof target?.entity_id === "string" ? target.entity_id : null;
        if (singleId && (!this._members || singleId !== this._barConfig.entity) && isDeliveryError(err)) {
          markLightUnresponsive(hass, singleId);
        } else if (changed) {
          this.requestUpdate();
        }
      });
    }
    _applyBrightness(pct) {
      if (!this._hass) return;
      const plan = groupBrightnessTargets(this._barConfig, this._hass.states, pct, {
        pending: Boolean(this._pending),
        propBase: this._propBase
      });
      if (plan.kind === "noop") {
        if (plan.propBase !== void 0) {
          this._propBase = plan.propBase;
          if (plan.propBase) this._clearDragged();
        }
        return;
      }
      this._propBase = plan.propBase;
      if (plan.kind === "single") {
        this._startDragHold(plan.clampedPct, plan.watch, plan.watchTargets);
        this._callLight("turn_on", { brightness: plan.brightness }, { entity_id: plan.entityId });
        return;
      }
      this._startDragHold(plan.clampedPct, plan.ids, plan.targets);
      for (const group of plan.groups) {
        this._callLight(
          "turn_on",
          { brightness: group.brightness },
          { entity_id: group.entityIds.length === 1 ? group.entityIds[0] : group.entityIds }
        );
      }
    }
    _snapshot() {
      return computeLightSnapshot(this._barConfig.entity, this._members, this._hass?.states);
    }
    _toggle() {
      if (!this._hass) return;
      const hass = this._hass;
      const cfg = this._barConfig;
      const { unavailable, actualOn } = this._snapshot();
      if (unavailable) return;
      const nextOn = !(this._pending?.on ?? actualOn);
      this._settle();
      this._clearDragged();
      this._propBase = null;
      const seen = new Map(this._lightIds().map((id) => [id, hass.states[id]]));
      const pending = {
        on: nextOn,
        seen,
        timer: setTimeout(() => {
          this._settle();
          this.requestUpdate();
        }, PENDING_MS)
      };
      this._pending = pending;
      catchToast(
        hass.callService(cfg.entity.split(".")[0], nextOn ? "turn_on" : "turn_off", {}, { entity_id: cfg.entity }),
        (err) => {
          if (this._pending === pending) this._settle();
          if (!this._members && isDeliveryError(err)) {
            markLightUnresponsive(hass, cfg.entity);
          } else {
            this.requestUpdate();
          }
        }
      );
      const plugs = Array.isArray(cfg.plug_entities) ? cfg.plug_entities.filter(Boolean) : [];
      if (plugs.length) {
        catchToast(
          hass.callService(
            "switch",
            nextOn ? "turn_on" : "turn_off",
            {},
            { entity_id: plugs.length === 1 ? plugs[0] : plugs }
          )
        );
      }
      this.requestUpdate();
    }
    _settle() {
      if (this._pending?.timer != null) clearTimeout(this._pending.timer);
      this._pending = null;
    }
    _syncPropBase() {
      const prop = this._propBase;
      if (!prop) return;
      const onDim = this._onDimmableMembers();
      const sameSet = onDim.length === prop.baseline.size && onDim.every(({ id }) => prop.baseline.has(id));
      if (prop.selectState !== this._selectState() || !sameSet) {
        this._propBase = null;
        return;
      }
      const expired = Date.now() - prop.at > PENDING_MS;
      for (const { id, bri } of onDim) {
        const sent = prop.sent.get(id);
        if (sent !== void 0 && Math.abs(bri - sent) <= PROP_TOLERANCE) {
          prop.reported.add(id);
          continue;
        }
        const prior = prop.prior.get(id) || [];
        if (prop.reported.has(id) || expired || !prior.some((v2) => Math.abs(bri - v2) <= PROP_TOLERANCE)) {
          this._propBase = null;
          return;
        }
      }
    }
    _name() {
      const cfg = this._barConfig;
      return cfg.name || this._hass?.states[cfg.entity]?.attributes?.friendly_name || cfg.entity;
    }
    _icon(snap) {
      const cfg = this._barConfig;
      if (cfg.icon) return cfg.icon;
      if (snap.useGroupCounts) return snap.unavailable ? "mdi:lightbulb-group-off-outline" : "mdi:lightbulb-group";
      if (snap.entityState?.attributes?.icon) return snap.entityState.attributes.icon;
      if (cfg.plug) return "mdi:power-socket-eu";
      if (snap.unavailable) return snap.unresponsive ? "mdi:lightbulb-alert-outline" : "mdi:lightbulb-off-outline";
      return snap.actualOn ? "mdi:lightbulb" : "mdi:lightbulb-outline";
    }
    _reconcileAndBuildState() {
      const cfg = this._barConfig;
      const snap = this._snapshot();
      const { entityState, availableMembers, onMembers, unavailable, actualOn } = snap;
      const lightIds = this._lightIds();
      if (unavailable) {
        this._settle();
        this._clearDragged();
        this._dragging = null;
        this._propBase = null;
      } else {
        this._syncPropBase();
      }
      let brightnessVals = onMembers.map((s4) => s4.attributes?.brightness).filter((b3) => typeof b3 === "number");
      if (!brightnessVals.length && actualOn && entityState?.state === "on" && typeof entityState.attributes?.brightness === "number") {
        brightnessVals = [entityState.attributes.brightness];
      }
      const pct = brightnessVals.length ? Math.max(1, Math.round(brightnessVals.reduce((a3, b3) => a3 + b3, 0) / brightnessVals.length / 255 * 100)) : 0;
      if (this._hass) {
        const allAvailableOn = availableMembers.length ? availableMembers.every((s4) => s4.state === "on") : actualOn;
        const reported = this._pending && lightIds.some((id) => this._hass?.states[id] !== this._pending?.seen.get(id));
        const pendingSettled = this._pending && (this._pending.on ? allAvailableOn : !actualOn);
        if (reported && pendingSettled) {
          this._settle();
        } else if (reported && this._pending && !this._pending.narrowed) {
          this._pending.narrowed = true;
          if (this._pending.timer != null) clearTimeout(this._pending.timer);
          this._pending.timer = setTimeout(() => {
            this._settle();
            this.requestUpdate();
          }, DRAG_STRAGGLER_MS);
        }
        if (this._dragged) {
          const { watch, seen, targets } = this._dragged;
          const settledCount = watch.filter((id) => {
            const cur = this._hass?.states[id];
            if (!cur || cur === seen.get(id)) return false;
            const want = targets.get(id);
            if (typeof want !== "number") return true;
            return cur.state === "on" && typeof cur.attributes?.brightness === "number" && Math.abs(cur.attributes.brightness - want) <= PROP_TOLERANCE;
          }).length;
          if (settledCount >= watch.length) {
            this._clearDragged();
          } else if (settledCount > 0 && !this._dragged.narrowed) {
            this._dragged.narrowed = true;
            if (this._dragged.timer != null) clearTimeout(this._dragged.timer);
            this._dragged.timer = setTimeout(() => {
              this._dragged = null;
              this.requestUpdate();
            }, DRAG_STRAGGLER_MS);
          }
        }
      }
      const pending = this._pending;
      const dragged = unavailable || pending ? null : this._dragging ?? this._dragged?.pct ?? null;
      const shownOn = unavailable ? false : pending ? pending.on : actualOn || dragged != null;
      const scene = cfg.plug || unavailable ? null : this._activeScene();
      const { rgb: rawRgb, gradient: rawGradient } = cfg.plug ? { rgb: AMBER, gradient: [] } : barColourState(scene, actualOn ? entityState : null, onMembers);
      const rgb = cleanRgb(rawRgb) || [...AMBER];
      const gradient = Array.isArray(rawGradient) ? rawGradient.map(cleanRgb).filter((c4) => c4 !== null) : [];
      const dimmable = (this._members || [cfg.entity]).some(
        (id) => this._memberDimmable(id, this._hass?.states[id])
      );
      const name = this._name();
      const icon = this._icon(snap);
      let tint = null;
      if (shownOn) {
        const colours = scene ? sceneColours(scene) : null;
        const look = colours?.length ? sceneLook(colours, { raw: scene?.kind === "effect" }) : sceneLook([rgb], { raw: true });
        tint = look["--tint"] ?? null;
      }
      const sliderFill = shownOn && gradient.length >= 2 ? `linear-gradient(90deg, ${gradient.map((c4) => `rgb(${c4})`).join(", ")})` : null;
      return {
        ...snap,
        pending,
        dragged,
        pct,
        shownOn,
        scene,
        rgb,
        gradient,
        onCount: onMembers.length,
        availCount: availableMembers.length,
        dimmable,
        name,
        icon,
        tint,
        sliderFill
      };
    }
    willUpdate(_changed) {
      if (this._config) {
        this._viewState = this._reconcileAndBuildState();
      } else {
        this._viewState = null;
      }
    }
    _onSliderInput(ev) {
      const input = ev.currentTarget;
      this._dragging = Number(input.value);
    }
    _onSliderChange(ev) {
      if (!this._hass) return;
      const input = ev.currentTarget;
      this._applyBrightness(Number(input.value));
      this._dragging = null;
    }
  };
  var ScenicZhaLightBar = class extends ScenicZhaLightBarBase {
    static styles = [
      TACTILE_CSS,
      ICON_BADGE_CSS,
      SLIDER_CSS,
      i`
      :host {
        display: block;
        --light-rgb: ${r(AMBER.join(", "))};
        --bar-h: 34px;
        --bar-r: 4px;
      }
      .hd {
        user-select: none;
        -webkit-user-select: none;
        -webkit-touch-callout: none;
        -webkit-tap-highlight-color: transparent;
        border-radius: 16px;
        padding: 10px 14px 12px;
        margin-top: 8px;
        background: var(--tt-card);
        box-shadow: var(--tt-rim), var(--tt-raise);
        transition: background 220ms;
      }
      .hd.plain {
        padding: 10px 14px;
      }
      .hd.on {
        background: var(
            --tint,
            linear-gradient(115deg, color-mix(in srgb, rgb(var(--light-rgb)) 24%, transparent), transparent 85%)
          ),
          var(--tt-card);
      }
      .hd.unavailable {
        opacity: 0.5;
      }
      .top {
        display: flex;
        align-items: center;
        gap: 10px;
        min-height: 44px;
      }
      .back {
        position: relative;
        flex: none;
        width: 36px;
        height: 36px;
        margin: 0 2px 0 0;
        border: 0;
        border-radius: 50%;
        cursor: pointer;
        background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08);
        display: grid;
        place-items: center;
        color: var(--primary-text-color);
        --mdc-icon-size: 20px;
        -webkit-tap-highlight-color: transparent;
        transition: background-color 150ms;
      }
      .back::before {
        content: "";
        position: absolute;
        inset: -4px;
        border-radius: 50%;
      }
      .back:hover {
        background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.14);
      }
      .back:active {
        background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.2);
      }
      .room-ic {
        flex: none;
        --mdc-icon-size: 22px;
        width: 22px;
        height: 22px;
        display: flex;
        align-items: center;
        justify-content: center;
      }
      .head-meta {
        flex: 1;
        min-width: 0;
        display: flex;
        flex-direction: column;
        gap: 1px;
      }
      .name {
        min-width: 0;
        font-size: 20px;
        font-weight: 600;
        line-height: 26px;
        letter-spacing: -0.01em;
        color: var(--primary-text-color);
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }
      .sub {
        min-width: 0;
        font-size: 12px;
        line-height: 15px;
        color: var(--secondary-text-color);
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }
      .hd:not(.on) input[type="range"] {
        --fill: 150, 150, 150;
        --thumb: transparent;
        --thumb-shadow: none;
      }
      input[type="range"] {
        display: block;
        width: 100%;
        margin-top: 6px;
      }
    `,
      THIN_SLIDER_CSS,
      i`
      [hidden] {
        display: none !important;
      }
    `
    ];
    _onBackClick() {
      this.dispatchEvent(new CustomEvent("scenic-zha-back", { bubbles: true, composed: true }));
    }
    _onToggleClick(ev) {
      ev.stopPropagation();
      const s4 = this._viewState;
      if (!s4?.unavailable) this._toggle();
    }
    render() {
      if (!this._config) return A;
      const cfg = this._barConfig;
      const s4 = this._viewState ?? this._reconcileAndBuildState();
      const {
        unavailable,
        unresponsive,
        useGroupCounts,
        offlineCount,
        actualOn,
        pending,
        dragged,
        pct,
        shownOn,
        rgb,
        dimmable,
        name,
        icon,
        tint,
        sliderFill
      } = s4;
      const note = unavailable ? unresponsive ? t3("state_not_responding", this._hass) : t3("state_unavailable", this._hass) : useGroupCounts && offlineCount > 0 ? t3(offlineCount === 1 ? "state_light_offline" : "state_lights_offline", this._hass, { n: offlineCount }) : "";
      const sliderPct = this._dragging != null && !unavailable ? this._dragging : unavailable ? 0 : dragged ?? (pending?.on === false ? 0 : actualOn ? pct : 0);
      const sliderVal = this._dragging != null && !unavailable ? null : sliderPct || 1;
      const cardClasses = [
        "hd",
        shownOn ? "on" : "",
        unavailable ? "unavailable" : "",
        this._dragging != null ? "adj" : "",
        !dimmable ? "plain" : ""
      ].filter(Boolean).join(" ");
      const cardStyles = {
        "--light-rgb": rgb.join(", "),
        "--bulb-ink": inkFor(rgb),
        "--slider-fill": sliderFill,
        "--tint": tint
      };
      return b2`
      <div class=${cardClasses} style=${o5(cardStyles)}>
        <div class="top">
          ${cfg.back ? b2`<button type="button" class="back" aria-label=${t3("common_back", this._hass)} @click=${this._onBackClick}><ha-icon icon="mdi:arrow-left"></ha-icon></button>` : A}
          <button
            type="button"
            class="badge light"
            ?disabled=${unavailable}
            aria-pressed=${String(shownOn)}
            aria-label=${t3("state_toggle_name", this._hass, { name })}
            @click=${this._onToggleClick}
          >
            <ha-icon class="room-ic" icon=${icon}></ha-icon>
          </button>
          <div class="head-meta">
            <div class="name">${name}</div>
            <div class="sub" ?hidden=${!note}>${note}</div>
          </div>
        </div>
        <input
          type="range"
          min="1"
          max="100"
          step="1"
          ?hidden=${!dimmable}
          ?disabled=${unavailable}
          aria-label=${t3("state_brightness_of_name", this._hass, { name })}
          aria-valuetext=${unavailable ? t3("state_unavailable", this._hass) : shownOn ? `${sliderPct}%` : t3("state_off", this._hass)}
          value=${sliderVal != null ? String(sliderVal) : A}
          .value=${sliderVal != null ? l3(String(sliderVal)) : A}
          style=${`--pct: ${sliderPct}%`}
          @input=${this._onSliderInput}
          @change=${this._onSliderChange}
        />
      </div>
    `;
    }
  };

  // frontend/src/light-tile.ts
  var ScenicZhaLightTile = class extends ScenicZhaLightBarBase {
    static styles = [
      TACTILE_CSS,
      ICON_BADGE_CSS,
      FOCUS_CSS,
      i`
      :host {
        display: block;
        height: 100%;
        --light-rgb: ${r(AMBER.join(", "))};
      }
      /* Matches scene and remote cards: centered circular light bubble toggle above
         single-line name & state, with unbroken full-card brightness fill. */
      .lt {
        position: relative;
        box-sizing: border-box;
        height: 100%;
        min-width: 0;
        padding: 12px 8px 10px;
        overflow: hidden;
        isolation: isolate;
        container-type: inline-size;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: flex-start;
        gap: 8px;
        text-align: center;
        cursor: pointer;
        border-radius: 16px;
        background: var(--tt-card);
        box-shadow: var(--tt-rim), var(--tt-raise);
        user-select: none;
        -webkit-user-select: none;
        -webkit-touch-callout: none;
        -webkit-tap-highlight-color: transparent;
        touch-action: pan-x pan-y;
        transition: translate 80ms, box-shadow 120ms;
      }
      .lt.plug {
        touch-action: auto;
      }
      .lt:active:not(.adj):not(.unavailable):not(:has(button.light:active)) {
        translate: 0 1px;
        box-shadow: var(--tt-rim), var(--tt-sink);
      }
      .lt.unavailable {
        opacity: 0.5;
        filter: grayscale(1);
        cursor: default;
        box-shadow: var(--tt-rim);
      }
      .lv {
        position: absolute;
        left: 0;
        right: 0;
        top: 0;
        bottom: 0;
        z-index: -1;
        transform-origin: bottom;
        transform: scaleY(0);
        transition: transform 350ms;
        background: linear-gradient(
          0deg,
          color-mix(in srgb, rgb(var(--light-rgb)) 56%, transparent),
          color-mix(in srgb, rgb(var(--light-rgb)) 24%, transparent)
        );
      }
      .lt.dim .lv {
        background:
          linear-gradient(color-mix(in srgb, rgb(var(--light-rgb)) 92%, #fff) 0 2px, transparent 2px),
          linear-gradient(
            0deg,
            color-mix(in srgb, rgb(var(--light-rgb)) 56%, transparent),
            color-mix(in srgb, rgb(var(--light-rgb)) 24%, transparent)
          );
      }
      .lt.on .lv {
        transform: scaleY(var(--lvl-f, 1));
      }
      .lt.on {
        box-shadow:
          var(--tt-rim),
          var(--tt-raise),
          0 8px 18px -10px rgb(var(--light-rgb));
      }
      .lt.on:active:not(.adj):not(.unavailable):not(:has(button.light:active)) {
        box-shadow: var(--tt-rim), var(--tt-sink);
      }
      .lt.adj .lv {
        transition: none;
        background: linear-gradient(
          rgb(var(--light-rgb)) 0 3px,
          color-mix(in srgb, rgb(var(--light-rgb)) 40%, transparent) 3px
        );
      }
      .bulb {
        --badge: 56px;
        --badge-ic: 26px;
      }
      .lamp-ic {
        display: flex;
        align-items: center;
        justify-content: center;
        width: 26px;
        height: 26px;
        color: inherit;
      }
      .meta {
        width: 100%;
        min-width: 0;
        border: 0;
        background: none;
        padding: 0;
        margin: 0;
        font: inherit;
        color: inherit;
        cursor: inherit;
        border-radius: 8px;
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 2px;
        text-align: center;
      }
      button.meta:focus {
        outline: none;
      }
      button.meta:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .name {
        display: block;
        width: 100%;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
        font-size: 13px;
        font-weight: 500;
        line-height: 16px;
        color: var(--primary-text-color);
      }
      .state {
        font-size: 11.5px;
        line-height: 14px;
        color: var(--secondary-text-color);
        font-variant-numeric: tabular-nums;
      }
      .lt.on .state {
        color: color-mix(in srgb, rgb(var(--light-rgb)) 30%, var(--primary-text-color));
      }
      @container (max-width: 108px) {
        .bulb {
          --badge: 50px;
        }
        .name {
          font-size: 12px;
          line-height: 15px;
        }
        .state {
          font-size: 10.5px;
        }
      }
      @media (prefers-reduced-motion: reduce) {
        .lt,
        .lv {
          transition: none !important;
        }
      }
      :host([editing]) .lt {
        cursor: grab;
        box-shadow: var(--tt-rim);
        -webkit-touch-callout: none;
        padding-bottom: 30px;
      }
      :host([editing]) .lt:active {
        translate: none;
        box-shadow: var(--tt-rim);
      }
      :host([editing]) .state,
      :host([editing]) .sr-dim {
        display: none;
      }
      .sr-dim {
        position: absolute;
        width: 1px;
        height: 1px;
        margin: 0;
        padding: 0;
        border: 0;
        overflow: hidden;
        clip-path: inset(50%);
        opacity: 0;
        accent-color: rgb(var(--light-rgb));
      }
      .sr-dim:focus {
        outline: none;
      }
      .sr-dim:focus-visible {
        left: 8px;
        right: 8px;
        bottom: 4px;
        width: auto;
        height: 14px;
        clip-path: none;
        opacity: 1;
        z-index: 2;
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
        border-radius: 7px;
      }
      :host(.dragging) .lt {
        cursor: grabbing;
        scale: 1.04;
        box-shadow:
          var(--tt-rim),
          0 12px 28px -8px rgba(0, 0, 0, 0.45);
      }
    `
    ];
    _drag;
    _pct;
    _wiredCard;
    constructor() {
      super();
      this._drag = null;
      this._pct = 0;
      this._wiredCard = null;
    }
    _activeScene() {
      return lampScene(this._barConfig.entity);
    }
    setConfig(config) {
      this._clearDragTimer();
      if (this._drag?.parent) this._drag.parent._lock = false;
      this._drag = null;
      super.setConfig(config);
    }
    _clearDragTimer() {
      if (this._drag?.timer != null) clearTimeout(this._drag.timer);
      if (this._drag) this._drag.timer = null;
    }
    disconnectedCallback() {
      this._clearDragTimer();
      if (this._drag?.parent) this._drag.parent._lock = false;
      this._drag = null;
      super.disconnectedCallback();
    }
    // Up or down sets the brightness, with the fill following. Touch waits for
    // PICK_UP_MS before locking so vertical/horizontal scroll wins on a swipe;
    // mouse locks after 8 px of vertical movement.
    _wireDrag(card) {
      const lockDrag = (d3) => {
        d3.timer = null;
        d3.locked = true;
        try {
          card.setPointerCapture(d3.id);
        } catch {
        }
        d3.parent = this.parentElement;
        if (d3.parent) d3.parent._lock = true;
      };
      card.addEventListener("pointerdown", (ev) => {
        if (this._barConfig.plug) return;
        const id = this._barConfig.entity;
        const target = ev.target;
        if (this._drag || this.hasAttribute("editing") || ev.button !== 0 || target?.closest(".light, .sr-dim") || card.classList.contains("unavailable") || !this._memberDimmable(id, this._hass?.states[id])) {
          return;
        }
        const d3 = {
          id: ev.pointerId,
          touch: ev.pointerType === "touch",
          x: ev.clientX,
          y: ev.clientY,
          h: card.getBoundingClientRect().height,
          start: this._pct || 0,
          locked: false,
          timer: null
        };
        if (d3.touch) {
          d3.timer = setTimeout(() => {
            if (this._drag === d3) lockDrag(d3);
          }, PICK_UP_MS);
        }
        this._drag = d3;
      });
      card.addEventListener(
        "touchmove",
        (ev) => {
          if (this._drag?.locked) ev.preventDefault();
        },
        { passive: false }
      );
      card.addEventListener("contextmenu", (ev) => {
        if (this._drag?.locked) ev.preventDefault();
      });
      card.addEventListener("pointermove", (ev) => {
        const d3 = this._drag;
        if (!d3 || ev.pointerId !== d3.id) return;
        const dx = ev.clientX - d3.x;
        const dy = ev.clientY - d3.y;
        if (!d3.locked) {
          if (Math.hypot(dx, dy) < 8) return;
          if (d3.touch) {
            if (d3.timer != null) clearTimeout(d3.timer);
            this._drag = null;
            return;
          }
          if (Math.abs(dx) >= Math.abs(dy)) {
            this._drag = null;
            return;
          }
          lockDrag(d3);
        }
        this._dragging = Math.max(1, Math.min(100, Math.round(d3.start - dy / d3.h * 100)));
      });
      const end = (ev) => {
        const d3 = this._drag;
        if (!d3 || ev.pointerId !== d3.id) return;
        if (d3.timer != null) clearTimeout(d3.timer);
        this._drag = null;
        if (!d3.locked) return;
        if (d3.parent) d3.parent._lock = false;
        const pct = this._dragging;
        this._dragging = null;
        if (pct == null) return;
        const stop = (e5) => e5.stopImmediatePropagation();
        card.addEventListener("click", stop, { capture: true, once: true });
        setTimeout(() => card.removeEventListener("click", stop, true), 0);
        if (ev.type === "pointerup" && this._hass) this._applyBrightness(pct);
      };
      card.addEventListener("pointerup", end);
      card.addEventListener("pointercancel", end);
    }
    _onLightClick(ev) {
      ev.stopPropagation();
      const s4 = this._viewState;
      if (this.hasAttribute("editing") || s4?.unavailable) return;
      this._toggle();
    }
    _openTile() {
      if (this.hasAttribute("editing")) return;
      const cfg = this._barConfig;
      if (cfg.plug) {
        this.dispatchEvent(
          new CustomEvent("hass-more-info", {
            bubbles: true,
            composed: true,
            detail: { entityId: cfg.entity }
          })
        );
        return;
      }
      this.dispatchEvent(
        new CustomEvent("scenic-zha-open-light", {
          bubbles: true,
          composed: true,
          detail: { entity_id: cfg.entity }
        })
      );
    }
    _onMetaClick(ev) {
      ev.stopPropagation();
      this._openTile();
    }
    _onCardClick(ev) {
      const target = ev.target;
      if (target?.closest(".light, .sr-dim")) return;
      ev.stopPropagation();
      this._openTile();
    }
    _onSrDimKeyDown(ev) {
      if (ev.key === "ArrowUp" || ev.key === "ArrowRight" || ev.key === "ArrowDown" || ev.key === "ArrowLeft" || ev.key === "PageUp" || ev.key === "PageDown" || ev.key === "Home" || ev.key === "End") {
        ev.stopPropagation();
      }
    }
    updated(changed) {
      super.updated(changed);
      const card = this.renderRoot.querySelector(".lt");
      if (card && card !== this._wiredCard) {
        this._wiredCard = card;
        this._wireDrag(card);
      }
    }
    render() {
      if (!this._config) return A;
      const cfg = this._barConfig;
      const s4 = this._viewState ?? this._reconcileAndBuildState();
      const { entityState, unavailable, unresponsive, actualOn, pending, dragged, pct, shownOn, rgb, name, icon } = s4;
      const plug = Boolean(cfg.plug);
      const dimmable = !plug && this._memberDimmable(cfg.entity, entityState);
      const level = dimmable ? dragged ?? pct : 0;
      this._pct = actualOn ? pct : 0;
      const sliderPct = this._dragging != null && !unavailable ? this._dragging : unavailable ? 0 : dragged ?? (pending?.on === false ? 0 : actualOn ? pct : 0);
      const sliderVal = this._dragging != null && !unavailable ? null : sliderPct || 1;
      const stateText = unavailable ? unresponsive ? t3("state_not_responding", this._hass) : t3("state_unavailable", this._hass) : !shownOn ? t3("state_off", this._hass) : level ? `${level}%` : t3("state_on", this._hass);
      const cardClasses = [
        "lt",
        plug ? "plug" : "",
        dimmable ? "dim" : "",
        shownOn ? "on" : "",
        unavailable ? "unavailable" : "",
        this._dragging != null ? "adj" : ""
      ].filter(Boolean).join(" ");
      const cardStyles = {
        "--light-rgb": rgb.join(", "),
        "--bulb-ink": inkFor(rgb),
        "--lvl-f": String((level ? Math.max(4, level) : 100) / 100)
      };
      return b2`
      <div class=${cardClasses} style=${o5(cardStyles)} @click=${this._onCardClick}>
        <span class="lv"></span>
        <button
          type="button"
          class="badge bulb light"
          ?disabled=${unavailable}
          aria-pressed=${String(shownOn)}
          aria-label=${t3("state_toggle_name", this._hass, { name })}
          @click=${this._onLightClick}
        >
          <ha-icon class="lamp-ic" icon=${icon}></ha-icon>
        </button>
        <button
          type="button"
          class="meta"
          aria-label=${t3("state_open_name", this._hass, { name })}
          @click=${this._onMetaClick}
        >
          <span class="name">${name}</span>
          <span class="state">${stateText}</span>
        </button>
        ${dimmable && !unavailable ? b2`
              <input
                type="range"
                class="sr-dim"
                min="1"
                max="100"
                step="1"
                value=${sliderVal != null ? String(sliderVal) : A}
                .value=${sliderVal != null ? l3(String(sliderVal)) : A}
                aria-label=${t3("state_brightness_of_name", this._hass, { name })}
                aria-valuetext=${shownOn ? `${sliderPct}%` : t3("state_off", this._hass)}
                @input=${this._onSliderInput}
                @change=${this._onSliderChange}
                @keydown=${this._onSrDimKeyDown}
                @click=${(e5) => e5.stopPropagation()}
                @pointerdown=${(e5) => e5.stopPropagation()}
              />
            ` : A}
        <slot></slot>
      </div>
    `;
    }
  };

  // frontend/src/room-tile.ts
  var ScenicZhaRoomTile = class extends ScenicZhaLightBarBase {
    static styles = [
      TACTILE_CSS,
      ICON_BADGE_CSS,
      SLIDER_CSS,
      TILE_CSS,
      i`
      :host {
        display: block;
        --light-rgb: ${r(AMBER.join(", "))};
        --bar-h: 22px;
        --bar-r: 4px;
        --thumb-sz: 18px;
        --thumb-mt: -5px;
        --thumb-shadow-def: 0 1px 4px rgba(0, 0, 0, 0.35);
      }
      .tl {
        display: flex;
        flex-direction: column;
        align-items: stretch;
        gap: 0;
        padding: 10px 14px 8px;
      }
      .tl.plain {
        padding: 10px 14px;
      }
      .tl.on {
        background: var(--tint), var(--tt-card);
      }
      :host([house]) .name {
        font-size: 16px;
      }
      :host([sel]) .tl.on {
        --tt-ring: inset 0 0 0 1.5px color-mix(in srgb, rgb(var(--light-rgb)) 52%, var(--primary-text-color));
      }
      :host([sel]) .tl:not(.on) {
        --tt-ring: inset 0 0 0 1.5px color-mix(in srgb, var(--primary-text-color) 38%, var(--divider-color));
        background: color-mix(in srgb, var(--primary-text-color) 5%, var(--tt-card));
      }
      .top {
        display: flex;
        align-items: center;
        gap: 10px;
        min-height: 40px;
      }
      .tl.on .sub {
        color: color-mix(in srgb, rgb(var(--light-rgb)) 30%, var(--primary-text-color));
      }
      .tl:not(.on) input[type="range"] {
        --fill: 150, 150, 150;
        --thumb: transparent;
        --thumb-shadow: none;
      }
      input[type="range"] {
        flex: none;
        display: block;
        width: 100%;
        --bar-h: 22px;
        margin-top: 6px;
      }
    `,
      THIN_SLIDER_CSS,
      i`
      [hidden] {
        display: none !important;
      }
    `
    ];
    _onLightClick(ev) {
      ev.stopPropagation();
      const s4 = this._viewState;
      if (!s4?.unavailable) this._toggle();
    }
    _openRoom() {
      this.dispatchEvent(
        new CustomEvent("scenic-zha-open", {
          bubbles: true,
          composed: true,
          detail: { kind: "room", id: this._barConfig.zone_id }
        })
      );
    }
    _onOpenClick(ev) {
      ev.stopPropagation();
      this._openRoom();
    }
    _onCardClick(ev) {
      const target = ev.target;
      if (target?.closest(".light") || target?.closest("input")) return;
      ev.stopPropagation();
      this._openRoom();
    }
    _onSliderClick(ev) {
      ev.stopPropagation();
    }
    render() {
      if (!this._config) return A;
      const cfg = this._barConfig;
      const s4 = this._viewState ?? this._reconcileAndBuildState();
      const {
        unavailable,
        actualOn,
        pending,
        dragged,
        pct,
        shownOn,
        rgb,
        dimmable,
        name,
        icon,
        tint,
        sliderFill
      } = s4;
      const sliderPct = this._dragging != null && !unavailable ? this._dragging : unavailable ? 0 : dragged ?? (pending?.on === false ? 0 : actualOn ? pct : 0);
      const sliderVal = this._dragging != null && !unavailable ? null : sliderPct || 1;
      const subText = roomTileSubtitle(s4, { house: Boolean(cfg.umbrella), lang: this._hass });
      const cardClasses = [
        "tl",
        shownOn ? "on" : "",
        unavailable ? "unavailable" : "",
        this._dragging != null ? "adj" : "",
        !dimmable ? "plain" : ""
      ].filter(Boolean).join(" ");
      const cardStyles = {
        "--light-rgb": rgb.join(", "),
        "--bulb-ink": inkFor(rgb),
        "--slider-fill": sliderFill,
        "--tint": tint
      };
      return b2`
      <div class=${cardClasses} style=${o5(cardStyles)} @click=${this._onCardClick}>
        <div class="top">
          <button
            type="button"
            class="badge light"
            ?disabled=${unavailable}
            aria-pressed=${String(shownOn)}
            aria-label=${t3("state_toggle_name", this._hass, { name })}
            @click=${this._onLightClick}
          >
            <ha-icon class="room-ic" icon=${icon}></ha-icon>
          </button>
          <button
            type="button"
            class="open"
            aria-label=${t3("state_open_name", this._hass, { name })}
            @click=${this._onOpenClick}
          >
            <span class="meta">
              <span class="name">${name}</span>
              <span class="sub">${subText}</span>
            </span>
          </button>
        </div>
        <input
          type="range"
          min="1"
          max="100"
          step="1"
          ?hidden=${!dimmable}
          ?disabled=${unavailable}
          aria-label=${t3("state_brightness_of_name", this._hass, { name })}
          aria-valuetext=${unavailable ? t3("state_unavailable", this._hass) : shownOn ? `${sliderPct}%` : t3("state_off", this._hass)}
          value=${sliderVal != null ? String(sliderVal) : A}
          .value=${sliderVal != null ? l3(String(sliderVal)) : A}
          style=${`--pct: ${sliderPct}%`}
          @click=${this._onSliderClick}
          @input=${this._onSliderInput}
          @change=${this._onSliderChange}
        />
      </div>
    `;
    }
  };

  // frontend/src/scene-tile.ts
  var ScenicZhaSceneTile = class extends ScenicZhaCard {
    static styles = [
      TACTILE_CSS,
      i`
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
    `
    ];
    static properties = {
      _scene: { state: true },
      _pickedActive: { state: true },
      _imgFailed: { state: true },
      _imgReady: { state: true },
      _pendingPaused: { state: true }
    };
    _imgUrl;
    _picked;
    _pickedToken;
    _pickedKey;
    _sceneKey;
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
    get _tileConfig() {
      return this._config;
    }
    _validate(config) {
      const cfg = config;
      if (!cfg?.scene || typeof cfg.scene.key !== "string" || !cfg.scene.key) {
        throw new Error("scene with key is required");
      }
      const nextScene = {
        ...cfg.scene,
        name: cfg.scene.name || cfg.scene.key
      };
      const nextUrl = sceneImageUrl(nextScene);
      if (nextUrl !== this._imgUrl) {
        this._imgUrl = nextUrl;
        this._imgFailed = false;
        this._imgReady = Boolean(nextUrl && decodedSceneImages.has(nextUrl));
      }
      this._scene = nextScene;
    }
    getCardSize() {
      return 2;
    }
    get scene() {
      return this._scene;
    }
    // The lamp this tile starts the scene on (ScenicZhaLightPicker), or null for the room.
    get _lamp() {
      return this._tileConfig?.target?.kind === "lamp" ? this._tileConfig.target.entity_id : null;
    }
    connectedCallback() {
      super.connectedCallback();
      sceneTiles.add(this);
    }
    disconnectedCallback() {
      super.disconnectedCallback();
      queueMicrotask(() => {
        if (!this.isConnected) {
          sceneTiles.delete(this);
          this._settle();
        }
      });
    }
    refreshShared() {
      this._pendingPaused = null;
      this.requestUpdate();
    }
    _update() {
      this.requestUpdate();
    }
    _onHass(_hass, _prev) {
      this._pendingPaused = null;
    }
    _watching() {
      const cfg = this._tileConfig;
      if (!cfg) return [];
      return [
        ...new Set(
          [
            cfg.select_entity_id,
            cfg.room_light,
            cfg.dynamic_switch,
            this._lamp,
            ...Array.isArray(cfg.member_entities) ? cfg.member_entities : []
          ].filter((id) => Boolean(id))
        )
      ];
    }
    _unavailable() {
      const cfg = this._tileConfig;
      if (!cfg || !this._hass) return false;
      const lamp = this._lamp;
      if (lamp) return isLightOffline(lamp, this._hass.states[lamp]);
      const members = Array.isArray(cfg.member_entities) && cfg.member_entities.length ? cfg.member_entities : null;
      if (members && members.every((id) => isLightOffline(id, this._hass?.states[id]))) return true;
      const light = cfg.room_light;
      if (!light) return false;
      return members ? isStateUnavailable(this._hass.states[light]) : isLightOffline(light, this._hass.states[light]);
    }
    // Running: the room's select shows this scene and the room is on, or the lamp's own scene is this one and it is on.
    _marked() {
      const cfg = this._tileConfig;
      const scene = this._scene;
      if (!cfg || !scene || !this._hass || this._unavailable()) return false;
      const lamp = this._lamp;
      if (lamp) {
        return shared.data?.lamp_scenes?.[lamp]?.key === scene.key && this._hass.states[lamp]?.state === "on";
      }
      const id = cfg.select_entity_id;
      const st = id ? this._hass.states[id] : void 0;
      const light = cfg.room_light;
      return Boolean(
        st && !isStateUnavailable(st) && st.state === scene.name && (!light || this._hass.states[light]?.state === "on")
      );
    }
    // Pause or play: the zone's dynamic switch for a room, the lamp's own scene in ScenicZhaLightPicker.
    // Returns whether the scene is paused now, or null when there is nothing to pause.
    _paused() {
      const cfg = this._tileConfig;
      const scene = this._scene;
      if (!cfg || !scene) return null;
      const dynamic = isDynamicScene(scene);
      if (!dynamic || !this._hass) return null;
      if (this._lamp) {
        const own = shared.data?.lamp_scenes?.[this._lamp];
        return own?.can_pause ? Boolean(own.paused) : null;
      }
      const st = cfg.dynamic_switch ? this._hass.states[cfg.dynamic_switch]?.state : void 0;
      return st === "on" || st === "off" ? st === "off" : null;
    }
    _onPauseClick(ev) {
      ev.stopPropagation();
      this._pause();
    }
    _pause() {
      const cfg = this._tileConfig;
      if (!cfg || !this._hass || this._unavailable()) return;
      const paused = this._paused();
      if (paused === null) return;
      this._pendingPaused = !paused;
      const lamp = this._lamp;
      const done = lamp ? this._hass.callWS({
        type: `${DOMAIN}/set_playing`,
        zone_id: String(cfg.zone_id ?? ""),
        entity_id: lamp,
        playing: paused
      }) : cfg.dynamic_switch ? this._hass.callService("switch", paused ? "turn_on" : "turn_off", {}, { entity_id: cfg.dynamic_switch }) : null;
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
    _onMainClick(ev) {
      ev.stopPropagation();
      this._press();
    }
    _onCardClick(ev) {
      const target = ev.target;
      if (target?.closest(".pp")) return;
      ev.stopPropagation();
      this._press();
    }
    _press() {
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
      const token = this._pickedToken = {};
      this._pickedActive = true;
      this._picked = setTimeout(() => {
        this._settle();
        this.requestUpdate();
      }, PENDING_MS);
      const call = lamp ? this._hass.callWS({
        type: `${DOMAIN}/start_lamp_scene`,
        zone_id: String(cfg.zone_id ?? ""),
        entity_id: lamp,
        scene_key: scene.key
      }) : scene.scene_entity_id ? this._hass.callService("scene", "turn_on", {}, { entity_id: scene.scene_entity_id }) : cfg.select_entity_id ? this._hass.callService("select", "select_option", { option: scene.name }, { entity_id: cfg.select_entity_id }) : null;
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
    _settle(notify = true) {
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
    _onImgLoad() {
      if (!this._imgUrl) return;
      decodedSceneImages.add(this._imgUrl);
      this._imgReady = true;
    }
    _onImgError() {
      if (!this._imgUrl) return;
      this._imgFailed = true;
    }
    willUpdate(_changed) {
      if (!this._scene || !this._hass) return;
      const unavailable = this._unavailable();
      if (unavailable) this._settle();
      const actual = this._marked();
      if (actual) this._settle();
    }
    updated(_changed) {
      if (this._imgUrl && !this._imgFailed && !this._imgReady) {
        const img = this.renderRoot.querySelector(".photo");
        if (img?.complete && img.naturalWidth > 0) {
          decodedSceneImages.add(this._imgUrl);
          this._imgReady = true;
        }
      }
    }
    render() {
      const cfg = this._tileConfig;
      const scene = this._scene;
      if (!cfg || !scene) return A;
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
        const st = id ? this._hass?.states[id] : void 0;
        const slotAttr = typeof st?.attributes?.smart_scene_slot === "string" ? st.attributes.smart_scene_slot : "";
        step = scene.slot_label || (actual ? slotAttr : "") || "";
      }
      const rawPaused = !hasHass || unavailable ? null : this._paused();
      const paused = rawPaused === null ? null : this._pendingPaused ?? rawPaused;
      const ppLabel = paused === null ? "" : paused ? t3("scene_play", this._hass) : t3("scene_pause", this._hass);
      const ppIcon = paused ? "mdi:play" : "mdi:pause";
      const showImg = Boolean(this._imgUrl && !this._imgFailed);
      const imgReady = showImg && (this._imgReady || (this._imgUrl ? decodedSceneImages.has(this._imgUrl) : false));
      const iconName = showImg ? null : sceneIcon(scene);
      const editing = this.hasAttribute("editing");
      const title = unavailable ? t3("scene_title_unavailable", this._hass, { name: scene.name }) : marked ? t3("scene_title_current", this._hass, { name: scene.name }) : scene.name;
      const cardClasses = [
        "t",
        marked ? "run" : "",
        unavailable ? "unavailable" : "",
        showImg ? "img" : "",
        step ? "step" : "",
        paused !== null ? "dyn" : ""
      ].filter(Boolean).join(" ");
      return b2`
      <div class=${cardClasses} style=${o5(look)} @click=${this._onCardClick}>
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
              src=${showImg && this._imgUrl ? this._imgUrl : A}
              @load=${this._onImgLoad}
              @error=${this._onImgError}
            />
            <ha-icon class="icon" icon=${iconName ?? A}></ha-icon>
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
          aria-label=${ppLabel || A}
          title=${ppLabel || A}
          @click=${this._onPauseClick}
        >
          <ha-icon icon=${ppIcon}></ha-icon>
        </button>
        <slot></slot>
      </div>
    `;
    }
  };

  // frontend/src/index.ts
  var win = window;
  win.__scenicZhaStrategy = ScenicZhaStrategy;
  var elements = [
    ["ll-strategy-dashboard-scenic-zha", ScenicZhaStrategy],
    ["scenic-zha-light-card", ScenicZhaLightCard],
    ["scenic-zha-light-card-editor", ScenicZhaLightCardEditor],
    ["scenic-zha-light-bar", ScenicZhaLightBar],
    ["scenic-zha-light-tile", ScenicZhaLightTile],
    ["scenic-zha-room", ScenicZhaRoom],
    ["scenic-zha-scene-tile", ScenicZhaSceneTile],
    ["scenic-zha-app", ScenicZhaApp],
    ["scenic-zha-room-tile", ScenicZhaRoomTile],
    ["scenic-zha-routine", ScenicZhaRoutine],
    ["scenic-zha-sheet", ScenicZhaSheet],
    ["scenic-zha-light-picker", ScenicZhaLightPicker],
    ["scenic-zha-scene-editor", ScenicZhaSceneEditor],
    ["scenic-zha-add-scene", ScenicZhaAddScene]
  ];
  for (const [tag, cls] of elements) {
    if (!customElements.get(tag)) customElements.define(tag, cls);
  }
  win.customCards = win.customCards || [];
  if (!win.customCards.some((c4) => c4.type === "scenic-zha-light-card")) {
    win.customCards.push({
      type: "scenic-zha-light-card",
      name: "Scenic-ZHA Light",
      description: "One room: on/off, brightness and scenes.",
      preview: true
    });
  }
  startHaIntegration();
})();
