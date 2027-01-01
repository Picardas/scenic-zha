// GENERATED FILE — do not edit directly.
// Edit modules under frontend/src/ and run `npm run build:frontend`.
"use strict";(()=>{/**
 * @license
 * Copyright 2019 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var An=globalThis,Mn=An.ShadowRoot&&(An.ShadyCSS===void 0||An.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,Ui=Symbol(),Us=new WeakMap,Zt=class{constructor(e,t,n){if(this._$cssResult$=!0,n!==Ui)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=e,this.t=t}get styleSheet(){let e=this.o,t=this.t;if(Mn&&e===void 0){let n=t!==void 0&&t.length===1;n&&(e=Us.get(t)),e===void 0&&((this.o=e=new CSSStyleSheet).replaceSync(this.cssText),n&&Us.set(t,e))}return e}toString(){return this.cssText}},we=i=>new Zt(typeof i=="string"?i:i+"",void 0,Ui),L=(i,...e)=>{let t=i.length===1?i[0]:e.reduce((n,s,r)=>n+(o=>{if(o._$cssResult$===!0)return o.cssText;if(typeof o=="number")return o;throw Error("Value passed to 'css' function must be a 'css' function result: "+o+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(s)+i[r+1],i[0]);return new Zt(t,i,Ui)},Ws=(i,e)=>{if(Mn)i.adoptedStyleSheets=e.map(t=>t instanceof CSSStyleSheet?t:t.styleSheet);else for(let t of e){let n=document.createElement("style"),s=An.litNonce;s!==void 0&&n.setAttribute("nonce",s),n.textContent=t.cssText,i.appendChild(n)}},Wi=Mn?i=>i:i=>i instanceof CSSStyleSheet?(e=>{let t="";for(let n of e.cssRules)t+=n.cssText;return we(t)})(i):i;/**
 * @license
 * Copyright 2017 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var{is:Ho,defineProperty:Bo,getOwnPropertyDescriptor:zo,getOwnPropertyNames:Do,getOwnPropertySymbols:No,getPrototypeOf:Io}=Object,Ln=globalThis,Vs=Ln.trustedTypes,Oo=Vs?Vs.emptyScript:"",Ko=Ln.reactiveElementPolyfillSupport,Yt=(i,e)=>i,Vi={toAttribute(i,e){switch(e){case Boolean:i=i?Oo:null;break;case Object:case Array:i=i==null?i:JSON.stringify(i)}return i},fromAttribute(i,e){let t=i;switch(e){case Boolean:t=i!==null;break;case Number:t=i===null?null:Number(i);break;case Object:case Array:try{t=JSON.parse(i)}catch{t=null}}return t}},Gs=(i,e)=>!Ho(i,e),js={attribute:!0,type:String,converter:Vi,reflect:!1,useDefault:!1,hasChanged:Gs};Symbol.metadata??=Symbol("metadata"),Ln.litPropertyMetadata??=new WeakMap;var Pe=class extends HTMLElement{static addInitializer(e){this._$Ei(),(this.l??=[]).push(e)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(e,t=js){if(t.state&&(t.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(e)&&((t=Object.create(t)).wrapped=!0),this.elementProperties.set(e,t),!t.noAccessor){let n=Symbol(),s=this.getPropertyDescriptor(e,n,t);s!==void 0&&Bo(this.prototype,e,s)}}static getPropertyDescriptor(e,t,n){let{get:s,set:r}=zo(this.prototype,e)??{get(){return this[t]},set(o){this[t]=o}};return{get:s,set(o){let l=s?.call(this);r?.call(this,o),this.requestUpdate(e,l,n)},configurable:!0,enumerable:!0}}static getPropertyOptions(e){return this.elementProperties.get(e)??js}static _$Ei(){if(this.hasOwnProperty(Yt("elementProperties")))return;let e=Io(this);e.finalize(),e.l!==void 0&&(this.l=[...e.l]),this.elementProperties=new Map(e.elementProperties)}static finalize(){if(this.hasOwnProperty(Yt("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(Yt("properties"))){let t=this.properties,n=[...Do(t),...No(t)];for(let s of n)this.createProperty(s,t[s])}let e=this[Symbol.metadata];if(e!==null){let t=litPropertyMetadata.get(e);if(t!==void 0)for(let[n,s]of t)this.elementProperties.set(n,s)}this._$Eh=new Map;for(let[t,n]of this.elementProperties){let s=this._$Eu(t,n);s!==void 0&&this._$Eh.set(s,t)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(e){let t=[];if(Array.isArray(e)){let n=new Set(e.flat(1/0).reverse());for(let s of n)t.unshift(Wi(s))}else e!==void 0&&t.push(Wi(e));return t}static _$Eu(e,t){let n=t.attribute;return n===!1?void 0:typeof n=="string"?n:typeof e=="string"?e.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(e=>this.enableUpdating=e),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(e=>e(this))}addController(e){(this._$EO??=new Set).add(e),this.renderRoot!==void 0&&this.isConnected&&e.hostConnected?.()}removeController(e){this._$EO?.delete(e)}_$E_(){let e=new Map,t=this.constructor.elementProperties;for(let n of t.keys())this.hasOwnProperty(n)&&(e.set(n,this[n]),delete this[n]);e.size>0&&(this._$Ep=e)}createRenderRoot(){let e=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return Ws(e,this.constructor.elementStyles),e}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(e=>e.hostConnected?.())}enableUpdating(e){}disconnectedCallback(){this._$EO?.forEach(e=>e.hostDisconnected?.())}attributeChangedCallback(e,t,n){this._$AK(e,n)}_$ET(e,t){let n=this.constructor.elementProperties.get(e),s=this.constructor._$Eu(e,n);if(s!==void 0&&n.reflect===!0){let r=(n.converter?.toAttribute!==void 0?n.converter:Vi).toAttribute(t,n.type);this._$Em=e,r==null?this.removeAttribute(s):this.setAttribute(s,r),this._$Em=null}}_$AK(e,t){let n=this.constructor,s=n._$Eh.get(e);if(s!==void 0&&this._$Em!==s){let r=n.getPropertyOptions(s),o=typeof r.converter=="function"?{fromAttribute:r.converter}:r.converter?.fromAttribute!==void 0?r.converter:Vi;this._$Em=s;let l=o.fromAttribute(t,r.type);this[s]=l??this._$Ej?.get(s)??l,this._$Em=null}}requestUpdate(e,t,n,s=!1,r){if(e!==void 0){let o=this.constructor;if(s===!1&&(r=this[e]),n??=o.getPropertyOptions(e),!((n.hasChanged??Gs)(r,t)||n.useDefault&&n.reflect&&r===this._$Ej?.get(e)&&!this.hasAttribute(o._$Eu(e,n))))return;this.C(e,t,n)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(e,t,{useDefault:n,reflect:s,wrapped:r},o){n&&!(this._$Ej??=new Map).has(e)&&(this._$Ej.set(e,o??t??this[e]),r!==!0||o!==void 0)||(this._$AL.has(e)||(this.hasUpdated||n||(t=void 0),this._$AL.set(e,t)),s===!0&&this._$Em!==e&&(this._$Eq??=new Set).add(e))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(t){Promise.reject(t)}let e=this.scheduleUpdate();return e!=null&&await e,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[s,r]of this._$Ep)this[s]=r;this._$Ep=void 0}let n=this.constructor.elementProperties;if(n.size>0)for(let[s,r]of n){let{wrapped:o}=r,l=this[s];o!==!0||this._$AL.has(s)||l===void 0||this.C(s,void 0,r,l)}}let e=!1,t=this._$AL;try{e=this.shouldUpdate(t),e?(this.willUpdate(t),this._$EO?.forEach(n=>n.hostUpdate?.()),this.update(t)):this._$EM()}catch(n){throw e=!1,this._$EM(),n}e&&this._$AE(t)}willUpdate(e){}_$AE(e){this._$EO?.forEach(t=>t.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(e)),this.updated(e)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(e){return!0}update(e){this._$Eq&&=this._$Eq.forEach(t=>this._$ET(t,this[t])),this._$EM()}updated(e){}firstUpdated(e){}};Pe.elementStyles=[],Pe.shadowRootOptions={mode:"open"},Pe[Yt("elementProperties")]=new Map,Pe[Yt("finalized")]=new Map,Ko?.({ReactiveElement:Pe}),(Ln.reactiveElementVersions??=[]).push("2.1.2");/**
 * @license
 * Copyright 2017 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var Gi=globalThis,qs=i=>i,Pn=Gi.trustedTypes,Zs=Pn?Pn.createPolicy("lit-html",{createHTML:i=>i}):void 0,qi="$lit$",He=`lit$${Math.random().toFixed(9).slice(2)}$`,Zi="?"+He,Fo=`<${Zi}>`,it=document,Jt=()=>it.createComment(""),Qt=i=>i===null||typeof i!="object"&&typeof i!="function",Yi=Array.isArray,tr=i=>Yi(i)||typeof i?.[Symbol.iterator]=="function",ji=`[ 	
\f\r]`,Xt=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,Ys=/-->/g,Xs=/>/g,tt=RegExp(`>|${ji}(?:([^\\s"'>=/]+)(${ji}*=${ji}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Js=/'/g,Qs=/"/g,nr=/^(?:script|style|textarea|title)$/i,Xi=i=>(e,...t)=>({_$litType$:i,strings:e,values:t}),y=Xi(1),Za=Xi(2),Ya=Xi(3),X=Symbol.for("lit-noChange"),x=Symbol.for("lit-nothing"),er=new WeakMap,nt=it.createTreeWalker(it,129);function ir(i,e){if(!Yi(i)||!i.hasOwnProperty("raw"))throw Error("invalid template strings array");return Zs!==void 0?Zs.createHTML(e):e}var sr=(i,e)=>{let t=i.length-1,n=[],s,r=e===2?"<svg>":e===3?"<math>":"",o=Xt;for(let l=0;l<t;l++){let a=i[l],c,d,h=-1,p=0;for(;p<a.length&&(o.lastIndex=p,d=o.exec(a),d!==null);)p=o.lastIndex,o===Xt?d[1]==="!--"?o=Ys:d[1]!==void 0?o=Xs:d[2]!==void 0?(nr.test(d[2])&&(s=RegExp("</"+d[2],"g")),o=tt):d[3]!==void 0&&(o=tt):o===tt?d[0]===">"?(o=s??Xt,h=-1):d[1]===void 0?h=-2:(h=o.lastIndex-d[2].length,c=d[1],o=d[3]===void 0?tt:d[3]==='"'?Qs:Js):o===Qs||o===Js?o=tt:o===Ys||o===Xs?o=Xt:(o=tt,s=void 0);let m=o===tt&&i[l+1].startsWith("/>")?" ":"";r+=o===Xt?a+Fo:h>=0?(n.push(c),a.slice(0,h)+qi+a.slice(h)+He+m):a+He+(h===-2?l:m)}return[ir(i,r+(i[t]||"<?>")+(e===2?"</svg>":e===3?"</math>":"")),n]},en=class i{constructor({strings:e,_$litType$:t},n){let s;this.parts=[];let r=0,o=0,l=e.length-1,a=this.parts,[c,d]=sr(e,t);if(this.el=i.createElement(c,n),nt.currentNode=this.el.content,t===2||t===3){let h=this.el.content.firstChild;h.replaceWith(...h.childNodes)}for(;(s=nt.nextNode())!==null&&a.length<l;){if(s.nodeType===1){if(s.hasAttributes())for(let h of s.getAttributeNames())if(h.endsWith(qi)){let p=d[o++],m=s.getAttribute(h).split(He),f=/([.?@])?(.*)/.exec(p);a.push({type:1,index:r,name:f[2],strings:m,ctor:f[1]==="."?Bn:f[1]==="?"?zn:f[1]==="@"?Dn:rt}),s.removeAttribute(h)}else h.startsWith(He)&&(a.push({type:6,index:r}),s.removeAttribute(h));if(nr.test(s.tagName)){let h=s.textContent.split(He),p=h.length-1;if(p>0){s.textContent=Pn?Pn.emptyScript:"";for(let m=0;m<p;m++)s.append(h[m],Jt()),nt.nextNode(),a.push({type:2,index:++r});s.append(h[p],Jt())}}}else if(s.nodeType===8)if(s.data===Zi)a.push({type:2,index:r});else{let h=-1;for(;(h=s.data.indexOf(He,h+1))!==-1;)a.push({type:7,index:r}),h+=He.length-1}r++}}static createElement(e,t){let n=it.createElement("template");return n.innerHTML=e,n}};function st(i,e,t=i,n){if(e===X)return e;let s=n!==void 0?t._$Co?.[n]:t._$Cl,r=Qt(e)?void 0:e._$litDirective$;return s?.constructor!==r&&(s?._$AO?.(!1),r===void 0?s=void 0:(s=new r(i),s._$AT(i,t,n)),n!==void 0?(t._$Co??=[])[n]=s:t._$Cl=s),s!==void 0&&(e=st(i,s._$AS(i,e.values),s,n)),e}var Hn=class{constructor(e,t){this._$AV=[],this._$AN=void 0,this._$AD=e,this._$AM=t}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(e){let{el:{content:t},parts:n}=this._$AD,s=(e?.creationScope??it).importNode(t,!0);nt.currentNode=s;let r=nt.nextNode(),o=0,l=0,a=n[0];for(;a!==void 0;){if(o===a.index){let c;a.type===2?c=new vt(r,r.nextSibling,this,e):a.type===1?c=new a.ctor(r,a.name,a.strings,this,e):a.type===6&&(c=new Nn(r,this,e)),this._$AV.push(c),a=n[++l]}o!==a?.index&&(r=nt.nextNode(),o++)}return nt.currentNode=it,s}p(e){let t=0;for(let n of this._$AV)n!==void 0&&(n.strings!==void 0?(n._$AI(e,n,t),t+=n.strings.length-2):n._$AI(e[t])),t++}},vt=class i{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(e,t,n,s){this.type=2,this._$AH=x,this._$AN=void 0,this._$AA=e,this._$AB=t,this._$AM=n,this.options=s,this._$Cv=s?.isConnected??!0}get parentNode(){let e=this._$AA.parentNode,t=this._$AM;return t!==void 0&&e?.nodeType===11&&(e=t.parentNode),e}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(e,t=this){e=st(this,e,t),Qt(e)?e===x||e==null||e===""?(this._$AH!==x&&this._$AR(),this._$AH=x):e!==this._$AH&&e!==X&&this._(e):e._$litType$!==void 0?this.$(e):e.nodeType!==void 0?this.T(e):tr(e)?this.k(e):this._(e)}O(e){return this._$AA.parentNode.insertBefore(e,this._$AB)}T(e){this._$AH!==e&&(this._$AR(),this._$AH=this.O(e))}_(e){this._$AH!==x&&Qt(this._$AH)?this._$AA.nextSibling.data=e:this.T(it.createTextNode(e)),this._$AH=e}$(e){let{values:t,_$litType$:n}=e,s=typeof n=="number"?this._$AC(e):(n.el===void 0&&(n.el=en.createElement(ir(n.h,n.h[0]),this.options)),n);if(this._$AH?._$AD===s)this._$AH.p(t);else{let r=new Hn(s,this),o=r.u(this.options);r.p(t),this.T(o),this._$AH=r}}_$AC(e){let t=er.get(e.strings);return t===void 0&&er.set(e.strings,t=new en(e)),t}k(e){Yi(this._$AH)||(this._$AH=[],this._$AR());let t=this._$AH,n,s=0;for(let r of e)s===t.length?t.push(n=new i(this.O(Jt()),this.O(Jt()),this,this.options)):n=t[s],n._$AI(r),s++;s<t.length&&(this._$AR(n&&n._$AB.nextSibling,s),t.length=s)}_$AR(e=this._$AA.nextSibling,t){for(this._$AP?.(!1,!0,t);e!==this._$AB;){let n=qs(e).nextSibling;qs(e).remove(),e=n}}setConnected(e){this._$AM===void 0&&(this._$Cv=e,this._$AP?.(e))}},rt=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(e,t,n,s,r){this.type=1,this._$AH=x,this._$AN=void 0,this.element=e,this.name=t,this._$AM=s,this.options=r,n.length>2||n[0]!==""||n[1]!==""?(this._$AH=Array(n.length-1).fill(new String),this.strings=n):this._$AH=x}_$AI(e,t=this,n,s){let r=this.strings,o=!1;if(r===void 0)e=st(this,e,t,0),o=!Qt(e)||e!==this._$AH&&e!==X,o&&(this._$AH=e);else{let l=e,a,c;for(e=r[0],a=0;a<r.length-1;a++)c=st(this,l[n+a],t,a),c===X&&(c=this._$AH[a]),o||=!Qt(c)||c!==this._$AH[a],c===x?e=x:e!==x&&(e+=(c??"")+r[a+1]),this._$AH[a]=c}o&&!s&&this.j(e)}j(e){e===x?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,e??"")}},Bn=class extends rt{constructor(){super(...arguments),this.type=3}j(e){this.element[this.name]=e===x?void 0:e}},zn=class extends rt{constructor(){super(...arguments),this.type=4}j(e){this.element.toggleAttribute(this.name,!!e&&e!==x)}},Dn=class extends rt{constructor(e,t,n,s,r){super(e,t,n,s,r),this.type=5}_$AI(e,t=this){if((e=st(this,e,t,0)??x)===X)return;let n=this._$AH,s=e===x&&n!==x||e.capture!==n.capture||e.once!==n.once||e.passive!==n.passive,r=e!==x&&(n===x||s);s&&this.element.removeEventListener(this.name,this,n),r&&this.element.addEventListener(this.name,this,e),this._$AH=e}handleEvent(e){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,e):this._$AH.handleEvent(e)}},Nn=class{constructor(e,t,n){this.element=e,this.type=6,this._$AN=void 0,this._$AM=t,this.options=n}get _$AU(){return this._$AM._$AU}_$AI(e){st(this,e)}},rr={M:qi,P:He,A:Zi,C:1,L:sr,R:Hn,D:tr,V:st,I:vt,H:rt,N:zn,U:Dn,B:Bn,F:Nn},Uo=Gi.litHtmlPolyfillSupport;Uo?.(en,vt),(Gi.litHtmlVersions??=[]).push("3.3.3");var or=(i,e,t)=>{let n=t?.renderBefore??e,s=n._$litPart$;if(s===void 0){let r=t?.renderBefore??null;n._$litPart$=s=new vt(e.insertBefore(Jt(),r),r,void 0,t??{})}return s._$AI(i),s};/**
 * @license
 * Copyright 2017 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var Ji=globalThis,G=class extends Pe{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let e=super.createRenderRoot();return this.renderOptions.renderBefore??=e.firstChild,e}update(e){let t=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(e),this._$Do=or(t,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return X}};G._$litElement$=!0,G.finalized=!0,Ji.litElementHydrateSupport?.({LitElement:G});var Wo=Ji.litElementPolyfillSupport;Wo?.({LitElement:G});(Ji.litElementVersions??=[]).push("4.2.2");/**
 * @license
 * Copyright 2022 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var V=[255,193,7],St=370,se=2e3,re=6500,We=1e3,ot=2e4,Vo=25e3,jo=1667,tn=[[1e3,.6528,.3445],[1100,.6383,.3567],[1200,.625,.3675],[1300,.6119,.3772],[1400,.5987,.3858],[1500,.5857,.3931],[1600,.5732,.3993],[1667,.564638,.402887]];function ie(i){if(!Array.isArray(i)||i.length<3)return null;let e=[0,1,2].map(t=>Number(i[t]));return e.every(Number.isFinite)?e.map(t=>Math.max(0,Math.min(255,Math.round(t)))):null}function le(i){let[e,t,n]=i,s=Math.max(e,t,n),r=s-Math.min(e,t,n),o=r&&(s===e?(t-n)/r:s===t?2+(n-e)/r:4+(e-t)/r);return[60*(o<0?o+6:o),s&&r/s,s]}function he(i,e,t){let n=(i%360+360)%360,s=r=>{let o=(r+n/60)%6;return Math.round(t-t*e*Math.max(Math.min(o,4-o,1),0))};return[s(5),s(3),s(1)]}function Ee(i){let e=ie(i);if(!e)return V;let[t,n,s]=le(e);if(n<.1){let l=Math.max(0,Math.min(1,(e[0]-e[2])/255/.12));return l<.35?he(205,.2+.2*(.35-l)/.35,242):he(46,.18+.3*l,245)}let r=n,o=s;return r<.4?r=.4+(r-.1)*.35:(r=Math.min(1,Math.pow(r,1.35)+.04),o=Math.round(o*(.95+.05*(1-r)))),he((t+360)%360,r,o)}function ts(i,e){let t=Ee(i),[n,s,r]=le(t);return he(n+e,s>.08?Math.max(s,.25):s,r)}function Go(i,e){let[t,n,s]=le(i);return he(t+e,n,s)}function dr(i,e){let[t,n]=le(i),[s,r]=le(e),o=Math.min(Math.abs(t-s),360-Math.abs(t-s));return n>=.15&&r>=.15&&o>=24||Math.abs(n-r)>=.35}function qo(i,e){return Math.max(Math.abs(i[0]-e[0]),Math.abs(i[1]-e[1]),Math.abs(i[2]-e[2]))>18}function Qi(i,e=4,t=dr){let n=[];for(let s of i||[]){let r=ie(s);if(!r)continue;let o=Ee(r);if(n.every(l=>t(o,l))&&(n.push(o),n.length>=e))break}return n}function xt(i){let e=Number.isFinite(i)&&i>0?i:St;return q(1e6/e)}function ar(i){if(Array.isArray(i?.xy_colors)&&i.xy_colors.length){let t=i.xy_colors.map(n=>nn(n)).filter(n=>n!==null);if(t.length)return t}let e=i?.color_temperature;if(e&&typeof e=="object"){let t=Number(e.kelvin);if(Number.isFinite(t)&&t>0)return[q(t)]}return[xt(St)]}function ke(i){if(!i)return[xt(St)];if(i.kind==="smart")return i.slot_swatch?ar(i.slot_swatch):[xt(St)];if(i.kind==="saved"){let e=Array.isArray(i.lamps)?i.lamps:[];return e.length?e.map(t=>{if(t.xy!=null){let n=nn(t.xy);if(n)return n}return t.mireds!=null?xt(t.mireds):xt(St)}):[xt(St)]}return ar(i)}function sn(i){return i?i.kind==="smart"?i.slot_swatch?.brightness?.length?[...i.slot_swatch.brightness]:[100]:i.kind==="saved"?i.lamps?.length?i.lamps.map(e=>e.brightness):[1]:i.brightness?.length?[...i.brightness]:[100]:[100]}function In(i){return i.kind==="palette"&&(i.xy_colors?.length??0)>=2}function Zo(i,e,t,n=!1,s=!1){if(i==="prism"&&!s)return Number(e)===2?[[255,148,204],[255,210,134],[132,232,204],[142,148,255]]:[[116,86,255],[255,78,176],[255,192,74],[52,220,214]];let r=n?Go:ts;return i==="opal"?[r(t,-36),t,r(t,48)]:[r(t,-18),t,r(t,24)]}function ns(i){let e=ke(i).map(ie).filter(n=>n!==null);if(e.length)return e[0];let t=ze(i);return t?q(t.kelvin):V}function Yo(i,e){if("color_temperature"in e&&e.color_temperature)return!0;let[,t]=le(i);return t<.15}var lr=[.2116,.0759];function Xo(i){if(i?.customized)return!0;let e=i.kind==="effect"?i:null;if(Number(e?.preset||1)===1){if(e?.color_temperature)return!0;let t=e?.xy_colors?.[0];if(Array.isArray(t)&&t.length===2)return Math.abs(t[0]-lr[0])>.002||Math.abs(t[1]-lr[1])>.002}return!1}function ur(i){let e=ns(i),t=Yo(e,i),n=t?e:Ee(e),s=i.kind==="effect"?i:null,r=s?.base||i?.key||"",o=Number(s?.preset)||1,l=i?.source==="custom"||r==="prism"&&Xo(i);return{chip:n,white:t,stops:Zo(r,o,n,t,l)}}function Jo(i,e){return e.length?[...e]:i?.state==="on"?[i]:[]}function On(i,e,t){if(i?.kind==="effect"){let{chip:o,stops:l}=ur(i);return{rgb:o,gradient:l}}if(i?.kind==="smart"||i?.kind==="palette"){let o=i.kind==="smart"?i.slot_key:null,l=typeof o=="string"&&o.startsWith("captured:"),c=ke(i).map(ie).filter(h=>h!==null),d=Qi(c,4,l?dr:qo);if(d.length>=2)return{rgb:d[0],gradient:d};if(!l&&c.length>=2&&d.length)return{rgb:d[0],gradient:[]}}else if(i?.kind==="saved"){let o=Qi(ke(i));if(o.length>=2)return{rgb:o[0],gradient:o}}let n=Jo(e,t),s=Qo(n),r=n.length>=2?Qi(n.map(Ve)):[];return{rgb:s,gradient:r}}var hr=i=>[0,1,2].map(e=>i.reduce((t,n)=>t+n[e],0)/i.length),kt=i=>`#${i.map(e=>Math.max(0,Math.min(255,Math.round(e))).toString(16).padStart(2,"0")).join("")}`,Kn=i=>[parseInt(i.slice(1,3),16),parseInt(i.slice(3,5),16),parseInt(i.slice(5,7),16)];function Qo(i){let e=i.map(Ve).filter(t=>Array.isArray(t));return Ee(e.length?hr(e):null)}var ea=i=>i.reduce((e,t,n)=>e+[.2126,.7152,.0722][n]*(t/255)**2.2,0),Be=i=>ea(i)<.18?"#fff":"rgba(0, 0, 0, 0.87)";function cr(i,e,t=100){let n=i.length-1;return i.map((s,r)=>`rgba(${s}, ${e(r/n).toFixed(2)}) ${Math.round(r/n*t)}%`).join(", ")}var ta=1.5,es=i=>{let e=i/255;return e>.04045?((e+.055)/1.055)**2.4:e/12.92},wt=i=>Math.round(255*Math.max(0,Math.min(1,i<=.0031308?12.92*i:1.055*i**(1/2.4)-.055)));function na([i,e,t]){let n=es(i),s=es(e),r=es(t),o=Math.cbrt(.4122214708*n+.5363325363*s+.0514459929*r),l=Math.cbrt(.2119034982*n+.6806995451*s+.1073969566*r),a=Math.cbrt(.0883024619*n+.2817188376*s+.6299787005*r);return[.2104542553*o+.793617785*l-.0040720468*a,1.9779984951*o-2.428592205*l+.4505937099*a,.0259040371*o+.7827717662*l-.808675766*a]}function ia([i,e,t]){let n=(i+.3963377774*e+.2158037573*t)**3,s=(i-.1055613458*e-.0638541728*t)**3,r=(i-.0894841775*e-1.291485548*t)**3;return[wt(4.0767416621*n-3.3077115913*s+.2309699292*r),wt(-1.2684380046*n+2.6097574011*s-.3413193965*r),wt(-.0041960863*n-.7034186147*s+1.707614701*r)]}function sa(i,e){let t=i.map(na),n=[0,1,2].map(o=>t.reduce((l,a)=>l+a[o],0)/t.length),s=t.length>1?ta:1,r=typeof e=="number"&&Number.isFinite(e)?.9+.1*Math.min(100,Math.max(0,e))/80:1;return t.map(([o,l,a])=>ia([o*r,n[1]+(l-n[1])*s,n[2]+(a-n[2])*s]))}var Et=i=>{if(!i)return null;let e=sn(i).filter(Number.isFinite);return e.length?e.reduce((t,n)=>t+n,0)/e.length:null};function Ce(i,{raw:e=!1,bri:t=null}={}){let n=Array.isArray(i)?i.map(ie).filter(l=>l!==null):[],s=e?n.length?n:[V]:i?.length?i.map(l=>Ee(ie(l))):[V],r=e?s:sa(s,t);s.splice(0,s.length,...r),s.length===1&&s.push(s[0]);let o=s.slice(Math.floor(s.length/2));return{"--tint":`linear-gradient(115deg, ${cr(s,l=>.32-.28*l,85)})`,"--wash":`linear-gradient(180deg, rgba(255, 255, 255, 0.28), rgba(255, 255, 255, 0) 45%, rgba(0, 0, 0, 0.1)), linear-gradient(135deg, ${cr(s,l=>.94-.08*l,100)})`,"--c0":`rgb(${s.reduce((l,a)=>le(a)[1]>le(l)[1]?a:l)})`,"--swatch":`radial-gradient(circle at 35% 30%, rgba(255, 255, 255, 0.55), transparent 60%),
      conic-gradient(from 200deg, ${[...s,s[0]].map(l=>`rgb(${l})`).join(", ")})`,"--ink":Be(hr(o))}}function Te(i){return i.kind==="effect"?ur(i).stops:ke(i)}function ra(i){let e=Number(i),t=Math.min(Vo,Math.max(We,Number.isFinite(e)&&e>0?e:2700));if(t<jo){for(let o=0;o<tn.length-1;o++){let[l,a,c]=tn[o],[d,h,p]=tn[o+1];if(t>=l&&t<=d){let m=(t-l)/(d-l);return[a+(h-a)*m,c+(p-c)*m]}}return[tn[0][1],tn[0][2]]}let n=1e3/t,s=t<=4e3?-.2661239*n**3-.2343589*n**2+.8776956*n+.17991:-3.0258469*n**3+2.1070379*n**2+.2226347*n+.24039,r;return t<=2222?r=-1.1063814*s**3-1.3481102*s**2+2.18555832*s-.20219683:t<=4e3?r=-.9549476*s**3-1.37418593*s**2+2.09137015*s-.16748867:r=3.081758*s**3-5.8733867*s**2+3.75112997*s-.37001483,[s,r]}function nn(i){if(!Array.isArray(i)||i.length<2)return null;let e=Number(i[0]),t=Number(i[1]);if(!Number.isFinite(e)||!Number.isFinite(t))return null;let n=Math.max(t,1e-11),s=e/n,r=1,o=(1-e-t)/n,l=Math.max(0,3.2404542*s-1.5371385*r-.4985314*o),a=Math.max(0,-.969266*s+1.8760108*r+.041556*o),c=Math.max(0,.0556434*s-.2040259*r+1.0572252*o),d=Math.max(l,a,c);return d<=0?[0,0,0]:[wt(l/d),wt(a/d),wt(c/d)]}function q(i){return nn(ra(i))??[...V]}function Ve(i){let e=i?.attributes;if(!e)return null;let t=Number(e.color_temp_kelvin),n=Number.isFinite(t)&&t>0;if(e.color_mode==="color_temp"&&n)return q(t);if(e.color_mode==="xy"){let s=nn(e.xy_color);if(s)return s}return ie(e.rgb_color)||(n?q(t):null)||nn(e.xy_color)}function ze(i){let e=i&&"color_temperature"in i?i.color_temperature:void 0;if(!e||typeof e!="object")return null;let t=Number(e.kelvin);if(!Number.isFinite(t)||t<=0)return null;let n=i&&"brightness"in i?i.brightness:void 0,s=Array.isArray(n)&&Number.isFinite(Number(n[0]))?Number(n[0]):70,r=Number.isFinite(Number(e.brightness))?Number(e.brightness):s;return{kelvin:Math.min(ot,Math.max(We,Math.round(t))),brightness:Math.min(100,Math.max(1,Math.round(r)))}}var Fn=i=>i?{kelvin:i.kelvin,brightness:i.brightness}:null;var P="scenic_zha",is="custom:scenic-zha";var oa={natural_light:"mdi:sun-clock",golden_hours:"mdi:weather-sunset",natures_colours:"mdi:leaf"},aa={dimmed:"mdi:brightness-4",relax:"mdi:sofa",read:"mdi:book-open-variant",bright:"mdi:brightness-7",nightlight:"mdi:weather-night",concentrate:"mdi:lightbulb-on",energize:"mdi:lightning-bolt",rest:"mdi:candle",cool_bright:"mdi:white-balance-sunny",daylight_bright:"mdi:weather-sunny"},pe={candle:"mdi:candle",fire:"mdi:fire",glisten:"mdi:shimmer",sparkle:"mdi:creation",underwater:"mdi:waves",cosmos:"mdi:star-four-points",sunbeam:"mdi:weather-sunny",enchant:"mdi:auto-fix",prism:"mdi:diamond-stone",opal:"mdi:blur"},Un={smart:"mdi:sun-clock",standard:"mdi:lightbulb-outline",saved:"mdi:bookmark-outline",effect:"mdi:shimmer",palette:"mdi:palette"};function Ct(i){let{kind:e,key:t,base:n}=i;return e==="smart"?oa[t]??Un.smart:e==="standard"?aa[t]??Un.standard:e==="effect"?pe[n||t]??Un.effect:Un[e]??"mdi:palette"}function w(i,e={},...t){let n=Object.assign(document.createElement(i),e);return n.append(...t),n}function F(i){let e=document.createElement("ha-icon");return e.setAttribute("icon",i),e}function ct(i){let e=(l,a)=>typeof l=="number"&&Number.isFinite(l)?Math.min(1,Math.max(0,l)):a,t=e(i?.min_speed,0),n=e(i?.max_speed,1),s=n>t?n:1,r=n>t?t:0,o=Math.min(s,Math.max(r,e(i?.default_speed,.5)));return{min:r,max:s,def:o}}var oe=12;function on(i,e){let t=typeof i=="number"&&Number.isFinite(i)?i:e.def,n=Math.min(e.max,Math.max(e.min,t)),s=e.max-e.min;if(s<=0)return 1;let r=(n-e.min)/s*(oe-1);return Math.max(1,Math.min(oe,Math.ceil(r-.5)+1))}function an(i,e){let t=Number(i),n=on(e.def,e),s=Math.max(1,Math.min(oe,Math.round(Number.isFinite(t)?t:n)));if(s===n)return e.def;let r=e.min+(s-1)/(oe-1)*(e.max-e.min);return Math.round(r*1e4)/1e4}var la=["natural_light","cool_bright","read","concentrate","energize","relax","rest","nightlight"];function ca(i){let e=la.filter(n=>i.includes(n)),t=i.filter(n=>!e.includes(n));return{order:[...e,...t]}}function Wn(i,e){let t=e||ca(i),n=Array.isArray(t.order)?t.order:[],s=i.filter(o=>!n.includes(o));return{order:[...n.filter(o=>i.includes(o)),...s]}}function fr(i){return i<=3?1:2}function Vn(i){let e=Math.max(96,Math.min(132,(i-30)/3.35));return{cw:e,rh:Math.round(Math.max(116,Math.min(138,e*1.14)))}}var at=[.3730158,.4365079,.4841269,.5,.5396825,.563492,.6031746,.6269841,.7301587,.7539682,.8174603,.8809523],dt=at[7];function gr(i){let e=typeof i=="number"&&Number.isFinite(i)?i:dt,t=0,n=Math.abs(at[0]-e);for(let s=1;s<at.length;s++){let r=Math.abs(at[s]-e);r<n&&(n=r,t=s)}return t+1}function _r(i){let e=Number(i),t=Math.max(1,Math.min(12,Math.round(Number.isFinite(e)?e:8)));return at[t-1]}function br(i){if(!i)return[{rgb:[255,170,90],brightness:70}];let e=ke(i).map((r,o)=>({rgb:ie(r),i:o})).filter(r=>r.rgb!==null),t=sn(i),n="xy_colors"in i&&Array.isArray(i.xy_colors)?i.xy_colors:[],s=e.slice(0,9).map(({rgb:r,i:o})=>{let l={rgb:r,brightness:Math.min(100,Math.max(1,Math.round(Number(t[o])||70)))},a=n[o];if(Array.isArray(a)&&a.length===2){let[c,d]=a;typeof c=="number"&&typeof d=="number"&&Number.isFinite(c)&&Number.isFinite(d)&&(l.xy=[c,d])}return l});return s.length===0&&(s=[{rgb:[255,170,90],brightness:70}]),s}var jn=60;function ss(){return[{kind:"time",scene_key:"energize",hour:7,minute:0},{kind:"sunset",scene_key:"relax",offset_minutes:0}]}function $t(i){let e=i?.kind==="sunrise"||i?.kind==="sunset"?i.kind:"time",t=typeof i?.scene_key=="string"&&i.scene_key.trim()?i.scene_key.trim():"relax";if(e==="time"){let r=i&&"hour"in i?i.hour:void 0,o=i&&"minute"in i?i.minute:void 0,l=Math.max(0,Math.min(23,Math.trunc(Number(r)||0))),a=Math.max(0,Math.min(59,Math.trunc(Number(o)||0)));return{kind:"time",scene_key:t,hour:l,minute:a}}let n=i&&"offset_minutes"in i?i.offset_minutes:void 0,s=Math.max(-720,Math.min(720,Math.trunc(Number(n)||0)));return{kind:e,scene_key:t,offset_minutes:s}}function rn(i){return i.kind==="time"?i.hour*60+i.minute:(i.kind==="sunrise"?360:1080)+(i.offset_minutes||0)}function je(i){return i.sort((e,t)=>rn(e)-rn(t))}function yr(i){return i?.kind==="smart"&&Array.isArray(i.slots)&&i.slots.length>=2?je(i.slots.slice(0,24).map($t)):ss()}function ln(i,e){let t=Math.max(0,Math.min(23,Math.trunc(Number(i)||0))),n=Math.max(0,Math.min(59,Math.trunc(Number(e)||0)));return`${String(t).padStart(2,"0")}:${String(n).padStart(2,"0")}`}function rs(i){let e=/^(\d{1,2}):(\d{2})$/.exec(String(i||"").trim());if(!e)return null;let t=Number(e[1]),n=Number(e[2]);return!Number.isInteger(t)||!Number.isInteger(n)||t<0||t>23||n<0||n>59?null:{hour:t,minute:n}}function os(i){return i?.kind==="time"&&typeof i.hour=="number"&&Number.isInteger(i.hour)&&i.hour>=0&&i.hour<=23&&typeof i.minute=="number"&&Number.isInteger(i.minute)&&i.minute>=0&&i.minute<=59}function as(i){let e=(i||[]).filter(s=>os(s)).map(s=>s.hour*60+s.minute).sort((s,r)=>s-r);if(e.length<2)return null;let t=1/0;for(let s=1;s<e.length;s++){let r=e[s]-e[s-1];r<t&&(t=r)}let n=1440-e[e.length-1]+e[0];return n<t&&(t=n),t*60}var ls=()=>({rgb:[255,178,94],brightness:75}),vr=()=>[{rgb:[255,106,61],brightness:90},{rgb:[255,181,71],brightness:80},{rgb:[122,75,224],brightness:75}],Gn=i=>({rgb:[...i.rgb],brightness:i.brightness,...i.xy?{xy:[...i.xy]}:{}}),da=[["dynamic","Dynamic"],["effect","Effects"],["static","Static"],["smart","24hr"]],ua=Object.fromEntries(da),ha=i=>ua[i]??"Dynamic";function Tt(i){return i?.kind==="palette"&&i?.source==="custom"}function cs(i){return!!(i&&Tt(i)&&!In(i))}function lt(i){return i?.kind==="smart"?"smart":i?.kind==="effect"?"effect":i?.kind==="standard"||cs(i)?"static":"dynamic"}function ds(i){return!!(i&&(i.kind==="standard"||i.source==="builtin"))}function pa(i){let e="categories"in i?i.categories:void 0;return Array.isArray(e)?e.filter(t=>typeof t=="string"&&!!t.trim()).map(t=>t.trim()):[]}function ma(i,e=[]){if(i?.kind!=="effect"||i?.source==="custom"||!Array.isArray(e))return"";let t=i.base||i.key;return e.find(s=>Array.isArray(s?.effects)&&s.effects.includes(t))?.name||""}function us(i,e){let t=e instanceof Set?e:new Set(e||[]),n=Array.isArray(i)?i:[],s=new Map;for(let l of n)if(l?.kind==="effect"&&l.source!=="custom"){let a=l.base||l.key,c=s.get(a);c?c.push(l):s.set(a,[l])}let r=new Set,o=[];for(let l of n)if(!(!l||l.kind==="saved"))if(l.kind==="effect"&&l.source!=="custom"){let a=l.base||l.key;if(r.has(a)||(r.add(a),t.has(a)))continue;let c=[...s.get(a)||[l]].sort((h,p)=>(Number(h.preset)||1)-(Number(p.preset)||1)),d=c.find(h=>(Number(h.preset)||1)===1)||c[0];o.push({...d,presets:c})}else{if(t.has(l.key))continue;o.push(l)}return o}function hs(i,e,t=[],n=[]){let s=Array.isArray(e)?e:[];if(i==="dynamic"){let r=s.filter(a=>lt(a)==="dynamic"),o=(Array.isArray(t)?t:[]).filter(a=>r.some(c=>"categories"in c&&Array.isArray(c.categories)&&c.categories.includes(a))),l=r.some(a=>Tt(a));return[["all","All"],...o.map(a=>[a,a]),...l?[["__custom__","Custom"]]:[]]}if(i==="effect"){let r=s.filter(a=>lt(a)==="effect"),o=(Array.isArray(n)?n:[]).filter(a=>Array.isArray(a?.effects)&&r.some(c=>c.source!=="custom"&&a.effects.includes(c.base||c.key))),l=r.some(a=>a.source==="custom");return[["all","All"],...o.map(a=>[a.key,a.name]),...l?[["__custom__","Custom"]]:[]]}return[]}function xr(i,e,t){return!t||t==="all"?!0:e==="dynamic"?t==="__custom__"?Tt(i):!!(i&&"categories"in i&&i.categories?.includes(t)):!0}function fa(i,e){if(!i)return!1;let t=String(i).toLowerCase();return t.startsWith(e)||t.split(/[\s\-·]+/).some(n=>n.startsWith(e))}function Sr(i,e,t=[]){if(!i)return!1;if(!e)return!0;let n=String(e).toLowerCase(),s=pa(i),r=ma(i,t),o=i.kind==="effect"?i:null,l=Array.isArray(o?.presets)?o.presets.map(h=>h?.chip_name):[];if([i.name,i.key,...s,r,i.kind==="smart"?i.slot_label:void 0,o?.chip_name,o?.base,...l].some(h=>h&&String(h).toLowerCase().includes(n)))return!0;let c=lt(i),d=[ha(c)];return i.kind==="smart"?(d.push("smart","24hr","24hr scene","24-hour","24 hour"),i.source==="custom"&&d.push("custom","custom 24hr","custom smart")):i.kind==="standard"?d.push("standard","white"):i.kind==="effect"?(d.push("effect","effects","hue effect"),i.source==="custom"&&d.push("custom","custom effect")):Tt(i)?cs(i)?d.push("custom","static","custom static"):d.push("custom","custom dynamic","custom palette"):d.push("dynamic scene"),d.some(h=>fa(h,n))}function wr(i){return i<=4?1:2}var pr=["energize","read","rest","relax","concentrate","nightlight","cool_bright","bright","dimmed","daylight_bright"];function mr(i){let e=t=>{let n=pr.indexOf(t.key);return n<0?pr.length:n};return[...i].sort((t,n)=>e(t)-e(n))}function kr(i,e=[],{chip:t="all"}={}){let n=(Array.isArray(i)?i:[]).filter(a=>a&&a.kind!=="effect"&&a.kind!=="saved"),s=Array.isArray(e)?e:[],r=[],o=(a,c,d,h)=>{d.length&&r.push({key:a,title:c,scenes:d,carousel:h})};if(t==="smart")return o("smart","All-Day Scenes",n.filter(a=>a.kind==="smart"&&a.source!=="custom"),!1),o("custom_smart","Custom 24hr",n.filter(a=>a.kind==="smart"&&a.source==="custom"),!1),r;if(t==="static")return o("defaults","Defaults",mr(n.filter(a=>a.kind==="standard")),!1),o("custom_static","Custom static",n.filter(a=>cs(a)),!1),r;if(t==="dynamic"){let a=n.filter(c=>lt(c)==="dynamic");for(let c of s)o(c,c,a.filter(d=>"categories"in d&&Array.isArray(d.categories)&&d.categories.includes(c)),!0);return o("custom_dynamic","Custom",a.filter(c=>Tt(c)),!0),r}o("all_day","All-Day Scenes",n.filter(a=>a.kind==="smart"),!0),o("defaults","Defaults",mr(n.filter(a=>a.kind==="standard")),!0);let l=n.filter(a=>lt(a)==="dynamic");for(let a of s)a!=="All-Day Scenes"&&o(a,a,l.filter(c=>"categories"in c&&Array.isArray(c.categories)&&c.categories.includes(a)),!0);return o("custom","Custom",n.filter(a=>Tt(a)),!0),r}function Er(i,e=[]){let t=(Array.isArray(i)?i:[]).filter(a=>a?.kind==="effect"),n=Array.isArray(e)?e:[],s=new Set,r=[];for(let a of n){let c=t.filter(d=>d.source!=="custom"&&Array.isArray(a?.effects)&&a.effects.includes(d.base||d.key));for(let d of c)s.add(d.key);c.length&&r.push({key:a.key,title:a.name,scenes:c})}let o=t.filter(a=>a.source!=="custom"&&!s.has(a.key));o.length&&r.push({key:"__other__",title:"Effects",scenes:o});let l=t.filter(a=>a.source==="custom");return l.length&&r.push({key:"__custom__",title:"Custom",scenes:l}),r}function qn(i){let e=new Map,t=new Map,n=new Set;for(let s of i||[]){if(s?.kind!=="effect"||s.source==="custom")continue;let r=s.base||s.key,o=Number(s.preset)||1,l=`${r}:${o}`;if(!n.has(l)){n.add(l);let a=t.get(r);a?a.push(s):t.set(r,[s])}}for(let[s,r]of t)r.sort((o,l)=>(Number(o.preset)||1)-(Number(l.preset)||1)),e.set(s,r[0]);return{basesByKey:e,presetsByBase:t}}function Zn(i,e,t){let n=Array.isArray(i)?[...i]:[];return t?n:n.filter(s=>!!ze(s)||e==="candle"&&(Number(s.preset)||1)===1)}function Yn(i,e,{hasColor:t=!0,base:n=null}={}){if(!e)return!1;let s=ze(i);if(e.white)return!!(s&&e.kelvin!==void 0&&Math.abs(Math.round(s.kelvin)-e.kelvin)<=10);if(!e.xy&&!e.rgb){let o=n??e.base;return!s&&!t&&o==="candle"&&(Number(i.preset)||1)===1}let r=i?.xy_colors?.[0];return e.xy&&Array.isArray(r)&&r.length===2?Math.abs(r[0]-e.xy[0])<.002&&Math.abs(r[1]-e.xy[1])<.002:!1}function Xn(i){return i.white&&i.kelvin!==void 0?{kelvin:i.kelvin}:i.xy?{xy:[...i.xy]}:i.rgb?{rgb:[...i.rgb]}:{}}var Jn=["linear-gradient(135deg, #c9b6f0, #7a6bc4)","linear-gradient(135deg, #f3c4b2, #a86c6d)","linear-gradient(135deg, #f5e29f, #4c9da8)"];function Cr(i="span"){let e=w(i,{className:"trio"});for(let t of Jn){let n=w("span",{className:"disc"});n.style.background=t,e.append(n)}return e}function Tr(i,e){if(!i||i.kind!=="smart"||!Array.isArray(i.slots)||i.slots.length<2||!e)return[];let t=l=>(e instanceof Map?e.get(l):e[l])||null,n=l=>{let c=((l.kind==="time"?l.hour+l.minute/60:(l.kind==="sunrise"?6:18.5)+(l.offset_minutes||0)/60)%24+24)%24;return c<5?c+24:c},s=i.slots.map((l,a)=>({slot:$t(l),idx:a})).sort((l,a)=>n(l.slot)-n(a.slot)||l.idx-a.idx).map(l=>l.slot),r=s.length<=4?s:[0,1,2,3].map(l=>s[Math.round(l*(s.length-1)/3)]),o=[];for(let l of r){let a=t(l.scene_key);if(!a)continue;let c=Te(a),d=Array.isArray(c)?c.map(ie).filter(h=>h!==null):[];d.length&&o.push({colours:d,bri:Et(a)})}return o.length>=2?o:[]}function ga(i){return(typeof i=="string"?i:i?.language||i?.locale?.language||"").trim().toLowerCase().split(/[-_]/)[0]==="nl"?"nl":"en"}var _a={common_cancel:"Cancel",common_save:"Save",common_delete:"Delete",common_remove:"Remove",common_reset:"Reset",common_discard:"Discard",common_close:"Close",common_back:"Back",common_search:"Search",common_edit:"Edit",common_done:"Done",common_add:"Add",common_run:"Run",common_default:"Default",common_custom:"Custom",common_all:"All",state_off:"Off",state_on:"On",state_unavailable:"Unavailable",state_not_responding:"Not responding",state_offline:"Offline",state_all_off:"All off",state_all_lights_off:"All lights off",state_n_of_total_on:"{n} of {total} on",state_n_offline:"{n} offline",state_light_offline:"{n} light offline",state_lights_offline:"{n} lights offline",state_toggle_name:"Toggle {name}",state_open_name:"Open {name}",state_brightness_of_name:"Brightness of {name}",app_rooms:"Rooms",app_edit_order:"Edit order",app_done_editing_order:"Done editing order",app_starting:"Scenic-ZHA is starting…",app_not_set_up:"Scenic-ZHA isn't set up.",app_open_integration:"Open Scenic-ZHA integration",app_no_rooms:"No rooms yet. Create a ZHA group or configure Scenic-ZHA to add rooms.",app_configure_zha_groups:"Configure ZHA groups",app_room_not_found:"Scenic-ZHA room not found.",app_card_editor_room:"Room",app_card_editor_light:"Light",app_card_choose_error:"Choose a Scenic-ZHA room or light entity",room_scenes:"Scenes",room_lights:"Lights",room_accessories:"Accessories",room_automations:"Automations",room_manage:"Manage room",room_manage_done:"Done managing room",room_drag_to_reorder:"Drag to reorder",room_scene_gallery:"Scene gallery",room_create_or_add_scene:"Create or add scene",room_switch_buttons:"Buttons",room_switch_toggles:"Toggles",room_switch_steps_through:"Steps through",room_switch_last_state:"Last state",room_switch_empty:"Empty",room_switch_off_target:"{name} · Off {off}",room_switch_state_sync:"State sync",room_switch_immediately:"Immediately",room_switch_seconds:"{n} s",room_switch_polls_after:"Polls after {delay}",room_switch_polls_immediately:"Polls immediately",room_switch_bound_lights:"Bound lights",room_switch_edit_sync:"Edit state sync in Home Assistant",scene_play:"Play",scene_pause:"Pause",scene_title_unavailable:"{name} (unavailable)",scene_title_current:"{name} (current)",scene_change_name:"Change {name}",scene_delete_name:"Delete {name}",scene_remove_name:"Remove {name}",scene_delete_confirm:"Delete {name}?",scene_remove_from_room_confirm:"Remove {name} from {room}?",picker_tab_color:"Colour",picker_tab_temp:"Temp",picker_tab_effects:"Effects",picker_tab_scenes:"Scenes",picker_colour_wheel:"Colour wheel",picker_colour_temp:"Colour temperature",picker_hue_sat_valuetext:"Hue {hue}°, saturation {sat}%",picker_speed:"Speed",picker_effect_speed:"Effect speed",picker_stop_effect:"Stop effect",picker_own_scenes:"Own Scenes",picker_entity_settings:"Entity settings",picker_not_responding_msg:"Light isn't responding to commands",picker_offline_msg:"Light is offline or unavailable",picker_still_not_responding:"{name} is still not responding",picker_checking:"Checking…",picker_retry:"Retry",effect_candle:"Candle",effect_fire:"Fireplace",effect_glisten:"Glisten",effect_sparkle:"Sparkle",effect_underwater:"Underwater",effect_cosmos:"Cosmos",effect_sunbeam:"Sunbeam",effect_enchant:"Enchant",effect_prism:"Prism",effect_opal:"Opal",kelvin_1000:"Ember",kelvin_1500:"Candle",kelvin_2000:"Warm",kelvin_2700:"Soft",kelvin_3500:"Neutral",kelvin_4500:"Bright",kelvin_6500:"Daylight",kelvin_12000:"Sky",kelvin_20000:"Ice",swatch_red:"Red",swatch_coral:"Coral",swatch_amber:"Amber",swatch_mint:"Mint",swatch_cyan:"Cyan",swatch_azure:"Azure",swatch_violet:"Violet",swatch_magenta:"Magenta",add_scene_title:"Add a scene",add_scene_subtitle:"Pick or create a scene for {room}.",add_scene_gallery:"Scene gallery",add_scene_effects:"Effects",add_scene_effects_sub:"Animations built into Hue bulbs.",add_scene_search_placeholder:"Search scenes, categories…",add_scene_chip_all:"All",add_scene_chip_24hr:"24hr",add_scene_chip_static:"Static",add_scene_chip_dynamic:"Dynamic",add_scene_badge_24h:"24H",add_scene_new_dynamic:"New dynamic",add_scene_new_static:"New static",add_scene_new_effect:"New effect",add_scene_new_24hr:"New 24hr",add_scene_save_current:"Save current lights",add_scene_no_matching_scenes:"No matching scenes",add_scene_no_matching_effects:"No matching effects",add_scene_all_effects_in_room:"All available effects are already in this room",lib_all_day_scenes:"All-Day Scenes",lib_custom_24hr:"Custom 24hr",lib_defaults:"Defaults",lib_custom_static:"Custom static",editor_new_dynamic:"New dynamic",editor_new_static:"New static",editor_new_smart:"New 24hr",editor_new_effect:"New effect",editor_new_saved:"Save current lights",editor_add_name:"Add {name}",editor_change_name:"Change {name}",editor_applies_to:"Applies to",editor_this_room:"This room",editor_all_rooms:"All rooms",editor_reset_to_builtin:"Reset to built-in",editor_name:"Name",editor_builtin_name_hint:"Built-in scenes keep their standard name across all rooms",editor_lights:"Lights",editor_white:"White",editor_white_temp:"White temperature",editor_brightness:"Brightness",editor_brightness_of_colour:"Brightness of colour {n}",editor_colour:"Colour",editor_colours:"Colours",editor_colour_n:"Colour {n}",editor_remove_selected_stop:"Remove selected stop",editor_remove_selected_colour_stop:"Remove selected colour stop",editor_add_colour_stop:"Add colour stop",editor_speed:"Speed",editor_effect:"Effect",editor_presets:"Presets",editor_transition:"Transition",editor_transition_duration:"Transition duration",editor_instant:"Instant",editor_sec:"{n} s",editor_min:"{n} min",editor_min_unit:"min",editor_times:"Times",editor_clock:"Clock",editor_sunrise:"Sunrise",editor_sunset:"Sunset",editor_time:"Time",editor_offset_minutes:"Offset in minutes",editor_remove_time:"Remove time",editor_add_time:"Add time",editor_update_current_lights:"Update to current lights",editor_discard_confirm:"Discard unsaved changes?",editor_delete_confirm:"Delete {name}?",editor_delete_all_rooms_confirm:"Delete {name} from all rooms?",editor_reset_all_rooms_confirm:"Reset {name} to the built-in default for all rooms?",editor_reset_to_global_confirm:"Reset {name} in this room to the All rooms setting?",editor_reset_room_confirm:"Reset {name} in this room to the built-in default?",routine_never:"Never",routine_just_now:"Just now",routine_mins_ago:"{n}m ago",routine_last_ran:"Last ran",routine_missing:"Missing",routine_running:"Running",routine_running_summary:"Running · {summary}",routine_script:"Script",routine_sunrise:"Sunrise",routine_sunset:"Sunset",routine_dur_hm:"{h}h {m}m",routine_dur_h:"{h}h",routine_dur_m:"{m}m",routine_every_day:"Every day",routine_weekdays:"Weekdays",routine_weekends:"Weekends",routine_no_days:"No days",routine_workdays:"Workdays",routine_days_off:"Days off",routine_nightlight:"Nightlight",routine_turn_off_target:"Turn off {target}",routine_turn_off_lights:"Turn off lights",routine_after_sun:"After {sun}",routine_solar_every_day:"{solar} · Every day",routine_nightlight_mins:"{label} · {mins} min",routine_day_mon:"Mon",routine_day_tue:"Tue",routine_day_wed:"Wed",routine_day_thu:"Thu",routine_day_fri:"Fri",routine_day_sat:"Sat",routine_day_sun:"Sun",routine_month_jan:"Jan",routine_month_feb:"Feb",routine_month_mar:"Mar",routine_month_apr:"Apr",routine_month_may:"May",routine_month_jun:"Jun",routine_month_jul:"Jul",routine_month_aug:"Aug",routine_month_sep:"Sep",routine_month_oct:"Oct",routine_month_nov:"Nov",routine_month_dec:"Dec",routine_run_name:"Run {name}",routine_toggle_name:"Toggle {name}",routine_open_name:"Open {name}",routine_edit_ha:"Edit in Home Assistant",ui_scroll_left:"Scroll left",ui_scroll_right:"Scroll right",ui_scroll_label_left:"Scroll {label} left",ui_scroll_label_right:"Scroll {label} right",ui_hold_drag_move:"Hold and drag to move",err_could_not_save:"Couldn't save that: {error}",err_name_taken:"A scene with that name already exists",err_too_many:"Scene limit reached. Delete one first.",err_scene_in_use:"This scene is in use",err_unknown_scene:"One of those scenes is no longer available",err_unauthorized:"You can't edit these scenes",err_not_found:"Room or scene not found",err_not_loaded:"Scenic-ZHA isn't loaded right now"},ba={common_cancel:"Annuleren",common_save:"Opslaan",common_delete:"Verwijderen",common_remove:"Verwijderen",common_reset:"Herstellen",common_discard:"Verwerpen",common_close:"Sluiten",common_back:"Terug",common_search:"Zoeken",common_edit:"Bewerken",common_done:"Klaar",common_add:"Toevoegen",common_run:"Uitvoeren",common_default:"Standaard",common_custom:"Aangepast",common_all:"Alle",state_off:"Uit",state_on:"Aan",state_unavailable:"Niet beschikbaar",state_not_responding:"Reageert niet",state_offline:"Offline",state_all_off:"Alles uit",state_all_lights_off:"Alle lampen uit",state_n_of_total_on:"{n} van {total} aan",state_n_offline:"{n} offline",state_light_offline:"{n} lamp offline",state_lights_offline:"{n} lampen offline",state_toggle_name:"{name} schakelen",state_open_name:"{name} openen",state_brightness_of_name:"Helderheid van {name}",app_rooms:"Kamers",app_edit_order:"Volgorde bewerken",app_done_editing_order:"Klaar met volgorde bewerken",app_starting:"Scenic-ZHA wordt gestart…",app_not_set_up:"Scenic-ZHA is niet ingesteld.",app_open_integration:"Scenic-ZHA-integratie openen",app_no_rooms:"Nog geen kamers. Maak een ZHA-groep aan of configureer Scenic-ZHA om kamers toe te voegen.",app_configure_zha_groups:"ZHA-groepen configureren",app_room_not_found:"Scenic-ZHA-kamer niet gevonden.",app_card_editor_room:"Kamer",app_card_editor_light:"Lamp",app_card_choose_error:"Kies een Scenic-ZHA-kamer of -lampentiteit",room_scenes:"Scènes",room_lights:"Lampen",room_accessories:"Accessoires",room_automations:"Automatiseringen",room_manage:"Kamer beheren",room_manage_done:"Kamer beheren gereed",room_drag_to_reorder:"Slepen om te herschikken",room_scene_gallery:"Scènegalerij",room_create_or_add_scene:"Scène maken of toevoegen",room_switch_buttons:"Knoppen",room_switch_toggles:"Schakelaars",room_switch_steps_through:"Doorloopt",room_switch_last_state:"Laatste status",room_switch_empty:"Leeg",room_switch_off_target:"{name} · Uit {off}",room_switch_state_sync:"Statussynchronisatie",room_switch_immediately:"Direct",room_switch_seconds:"{n} s",room_switch_polls_after:"Pollt na {delay}",room_switch_polls_immediately:"Pollt direct",room_switch_bound_lights:"Gekoppelde lampen",room_switch_edit_sync:"Statussynchronisatie bewerken in Home Assistant",scene_play:"Afspelen",scene_pause:"Pauzeren",scene_title_unavailable:"{name} (niet beschikbaar)",scene_title_current:"{name} (huidig)",scene_change_name:"{name} aanpassen",scene_delete_name:"{name} verwijderen",scene_remove_name:"{name} verwijderen",scene_delete_confirm:"{name} verwijderen?",scene_remove_from_room_confirm:"{name} verwijderen uit {room}?",picker_tab_color:"Kleur",picker_tab_temp:"Temp",picker_tab_effects:"Effecten",picker_tab_scenes:"Scènes",picker_colour_wheel:"Kleurwiel",picker_colour_temp:"Kleurtemperatuur",picker_hue_sat_valuetext:"Tint {hue}°, verzadiging {sat}%",picker_speed:"Snelheid",picker_effect_speed:"Effectsnelheid",picker_stop_effect:"Stop effect",picker_own_scenes:"Eigen scènes",picker_entity_settings:"Entiteitsinstellingen",picker_not_responding_msg:"Lamp reageert niet op opdrachten",picker_offline_msg:"Lamp is offline of niet beschikbaar",picker_still_not_responding:"{name} reageert nog steeds niet",picker_checking:"Controleren…",picker_retry:"Opnieuw proberen",effect_candle:"Kaars",effect_fire:"Haardvuur",effect_glisten:"Glinstering",effect_sparkle:"Sprankeling",effect_underwater:"Onderwater",effect_cosmos:"Kosmos",effect_sunbeam:"Zonnestraal",effect_enchant:"Betovering",effect_prism:"Prisma",effect_opal:"Opaal",kelvin_1000:"Gloed",kelvin_1500:"Kaars",kelvin_2000:"Warm",kelvin_2700:"Zacht",kelvin_3500:"Neutraal",kelvin_4500:"Helder",kelvin_6500:"Daglicht",kelvin_12000:"Hemel",kelvin_20000:"IJs",swatch_red:"Rood",swatch_coral:"Koraal",swatch_amber:"Amber",swatch_mint:"Mint",swatch_cyan:"Cyaan",swatch_azure:"Azuur",swatch_violet:"Violet",swatch_magenta:"Magenta",add_scene_title:"Scène toevoegen",add_scene_subtitle:"Kies of maak een scène voor {room}.",add_scene_gallery:"Scènegalerij",add_scene_effects:"Effecten",add_scene_effects_sub:"Animaties ingebouwd in Hue-lampen.",add_scene_search_placeholder:"Zoek scènes, categorieën…",add_scene_chip_all:"Alle",add_scene_chip_24hr:"24-uurs",add_scene_chip_static:"Statisch",add_scene_chip_dynamic:"Dynamisch",add_scene_badge_24h:"24U",add_scene_new_dynamic:"Nieuwe dynamische",add_scene_new_static:"Nieuwe statische",add_scene_new_effect:"Nieuw effect",add_scene_new_24hr:"Nieuwe 24-uurs",add_scene_save_current:"Huidige lampen opslaan",add_scene_no_matching_scenes:"Geen overeenkomende scènes",add_scene_no_matching_effects:"Geen overeenkomende effecten",add_scene_all_effects_in_room:"Alle beschikbare effecten staan al in deze kamer",lib_all_day_scenes:"Hele-dag-scènes",lib_custom_24hr:"Aangepaste 24-uurs",lib_defaults:"Standaard",lib_custom_static:"Aangepaste statische",editor_new_dynamic:"Nieuwe dynamische",editor_new_static:"Nieuwe statische",editor_new_smart:"Nieuwe 24-uurs",editor_new_effect:"Nieuw effect",editor_new_saved:"Huidige lampen opslaan",editor_add_name:"{name} toevoegen",editor_change_name:"{name} aanpassen",editor_applies_to:"Geldt voor",editor_this_room:"Deze kamer",editor_all_rooms:"Alle kamers",editor_reset_to_builtin:"Herstellen naar standaard",editor_name:"Naam",editor_builtin_name_hint:"Ingebouwde scènes behouden hun standaardnaam in alle kamers",editor_lights:"Lampen",editor_white:"Wit",editor_white_temp:"Wittemperatuur",editor_brightness:"Helderheid",editor_brightness_of_colour:"Helderheid van kleur {n}",editor_colour:"Kleur",editor_colours:"Kleuren",editor_colour_n:"Kleur {n}",editor_remove_selected_stop:"Geselecteerde kleur verwijderen",editor_remove_selected_colour_stop:"Geselecteerde kleurstop verwijderen",editor_add_colour_stop:"Kleurstop toevoegen",editor_speed:"Snelheid",editor_effect:"Effect",editor_presets:"Voorinstellingen",editor_transition:"Overgang",editor_transition_duration:"Overgangsduur",editor_instant:"Direct",editor_sec:"{n} s",editor_min:"{n} min",editor_min_unit:"min",editor_times:"Tijden",editor_clock:"Klok",editor_sunrise:"Zonsopgang",editor_sunset:"Zonsondergang",editor_time:"Tijd",editor_offset_minutes:"Afwijking in minuten",editor_remove_time:"Tijd verwijderen",editor_add_time:"Tijd toevoegen",editor_update_current_lights:"Bijwerken naar huidige lampen",editor_discard_confirm:"Niet-opgeslagen wijzigingen verwerpen?",editor_delete_confirm:"{name} verwijderen?",editor_delete_all_rooms_confirm:"{name} uit alle kamers verwijderen?",editor_reset_all_rooms_confirm:"{name} herstellen naar de standaardwaarde voor alle kamers?",editor_reset_to_global_confirm:"{name} in deze kamer herstellen naar de instelling voor alle kamers?",editor_reset_room_confirm:"{name} in deze kamer herstellen naar de standaardwaarde?",routine_never:"Nooit",routine_just_now:"Zojuist",routine_mins_ago:"{n}m geleden",routine_last_ran:"Laatst uitgevoerd",routine_missing:"Ontbreekt",routine_running:"Actief",routine_running_summary:"Actief · {summary}",routine_script:"Script",routine_sunrise:"Zonsopgang",routine_sunset:"Zonsondergang",routine_dur_hm:"{h}u {m}m",routine_dur_h:"{h}u",routine_dur_m:"{m}m",routine_every_day:"Elke dag",routine_weekdays:"Werkdagen",routine_weekends:"Weekenden",routine_no_days:"Geen dagen",routine_workdays:"Werkdagen",routine_days_off:"Vrije dagen",routine_nightlight:"Nachtlamp",routine_turn_off_target:"{target} uitschakelen",routine_turn_off_lights:"Lampen uitschakelen",routine_after_sun:"Na {sun}",routine_solar_every_day:"{solar} · Elke dag",routine_nightlight_mins:"{label} · {mins} min",routine_day_mon:"Ma",routine_day_tue:"Di",routine_day_wed:"Wo",routine_day_thu:"Do",routine_day_fri:"Vr",routine_day_sat:"Za",routine_day_sun:"Zo",routine_month_jan:"jan",routine_month_feb:"feb",routine_month_mar:"mrt",routine_month_apr:"apr",routine_month_may:"mei",routine_month_jun:"jun",routine_month_jul:"jul",routine_month_aug:"aug",routine_month_sep:"sep",routine_month_oct:"okt",routine_month_nov:"nov",routine_month_dec:"dec",routine_run_name:"{name} uitvoeren",routine_toggle_name:"{name} schakelen",routine_open_name:"{name} openen",routine_edit_ha:"Bewerken in Home Assistant",ui_scroll_left:"Naar links scrollen",ui_scroll_right:"Naar rechts scrollen",ui_scroll_label_left:"{label} naar links scrollen",ui_scroll_label_right:"{label} naar rechts scrollen",ui_hold_drag_move:"Vasthouden en slepen om te verplaatsen",err_could_not_save:"Kon dat niet opslaan: {error}",err_name_taken:"Er bestaat al een scène met die naam",err_too_many:"Scènelimiet bereikt. Verwijder er eerst een.",err_scene_in_use:"Deze scène is in gebruik",err_unknown_scene:"Een van die scènes is niet meer beschikbaar",err_unauthorized:"Je kunt deze scènes niet bewerken",err_not_found:"Kamer of scène niet gevonden",err_not_loaded:"Scenic-ZHA is momenteel niet geladen"},$r={en:_a,nl:ba};function u(i,e,t){let n=ga(e),s=$r[n][i]??$r.en[i];return t?s.replace(/\{(\w+)\}/g,(r,o)=>Object.prototype.hasOwnProperty.call(t,o)?String(t[o]):r):s}function $e(i){let e=i?.image;return typeof e=="string"&&e.startsWith("/")&&!/^\/[\/\\]/.test(e)&&!/[\x00-\x1f\x7f\\]/.test(e)?e:null}var ya=200,Ge=new Map,J=new Set;function Rt(i){if(!(typeof Image!="function"||!i))for(let e of i){let t=$e(e);if(!t||Ge.has(t))continue;if(Ge.size>=ya){let r=Ge.keys().next().value;r!==void 0&&(Ge.delete(r),J.delete(r))}let n=new Image;n.decoding="async",Ge.set(t,n);let s=()=>{Ge.get(t)===n&&J.add(t)};n.addEventListener?.("load",s,{once:!0}),n.addEventListener?.("error",()=>{Ge.get(t)===n&&Ge.delete(t)},{once:!0}),n.src=t,n.complete&&n.naturalWidth>0&&J.add(t),n.decode?.()?.then(s,()=>{})}}/**
 * @license
 * Copyright 2017 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var ce={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},ye=i=>(...e)=>({_$litDirective$:i,values:e}),me=class{constructor(e){}get _$AU(){return this._$AM._$AU}_$AT(e,t,n){this._$Ct=e,this._$AM=t,this._$Ci=n}_$AS(e,t){return this.update(e,t)}update(e,t){return this.render(...t)}};/**
 * @license
 * Copyright 2020 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var{I:va}=rr,Rr=i=>i;var Qn=i=>i.strings===void 0,Ar=()=>document.createComment(""),At=(i,e,t)=>{let n=i._$AA.parentNode,s=e===void 0?i._$AB:e._$AA;if(t===void 0){let r=n.insertBefore(Ar(),s),o=n.insertBefore(Ar(),s);t=new va(r,o,i,i.options)}else{let r=t._$AB.nextSibling,o=t._$AM,l=o!==i;if(l){let a;t._$AQ?.(i),t._$AM=i,t._$AP!==void 0&&(a=i._$AU)!==o._$AU&&t._$AP(a)}if(r!==s||l){let a=t._$AA;for(;a!==r;){let c=Rr(a).nextSibling;Rr(n).insertBefore(a,s),a=c}}}return t},qe=(i,e,t=i)=>(i._$AI(e,t),i),xa={},Mt=(i,e=xa)=>i._$AH=e,Mr=i=>i._$AH,ei=i=>{i._$AR(),i._$AA.remove()};/**
 * @license
 * Copyright 2020 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var U=ye(class extends me{constructor(i){if(super(i),i.type!==ce.PROPERTY&&i.type!==ce.ATTRIBUTE&&i.type!==ce.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!Qn(i))throw Error("`live` bindings can only contain a single expression")}render(i){return i}update(i,[e]){if(e===X||e===x)return e;let t=i.element,n=i.name;if(i.type===ce.PROPERTY){if(e===t[n])return X}else if(i.type===ce.BOOLEAN_ATTRIBUTE){if(!!e===t.hasAttribute(n))return X}else if(i.type===ce.ATTRIBUTE&&t.getAttribute(n)===e+"")return X;return Mt(i),e}});/**
 * @license
 * Copyright 2017 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var Lr=(i,e,t)=>{let n=new Map;for(let s=e;s<=t;s++)n.set(i[s],s);return n},De=ye(class extends me{constructor(i){if(super(i),i.type!==ce.CHILD)throw Error("repeat() can only be used in text expressions")}dt(i,e,t){let n;t===void 0?t=e:e!==void 0&&(n=e);let s=[],r=[],o=0;for(let l of i)s[o]=n?n(l,o):o,r[o]=t(l,o),o++;return{values:r,keys:s}}render(i,e,t){return this.dt(i,e,t).values}update(i,[e,t,n]){let s=Mr(i),{values:r,keys:o}=this.dt(e,t,n);if(!Array.isArray(s))return this.ut=o,r;let l=this.ut??=[],a=[],c,d,h=0,p=s.length-1,m=0,f=r.length-1;for(;h<=p&&m<=f;)if(s[h]===null)h++;else if(s[p]===null)p--;else if(l[h]===o[m])a[m]=qe(s[h],r[m]),h++,m++;else if(l[p]===o[f])a[f]=qe(s[p],r[f]),p--,f--;else if(l[h]===o[f])a[f]=qe(s[h],r[f]),At(i,a[f+1],s[h]),h++,f--;else if(l[p]===o[m])a[m]=qe(s[p],r[m]),At(i,s[h],s[p]),p--,m++;else if(c===void 0&&(c=Lr(o,m,f),d=Lr(l,h,p)),c.has(l[h]))if(c.has(l[p])){let _=d.get(o[m]),b=_!==void 0?s[_]:null;if(b===null){let g=At(i,s[h]);qe(g,r[m]),a[m]=g}else a[m]=qe(b,r[m]),At(i,s[h],b),s[_]=null;m++}else ei(s[p]),p--;else ei(s[h]),h++;for(;m<=f;){let _=At(i,a[f+1]);qe(_,r[m]),a[m++]=_}for(;h<=p;){let _=s[h++];_!==null&&ei(_)}return this.ut=o,Mt(i,a),X}});/**
 * @license
 * Copyright 2018 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var Pr="important",Sa=" !"+Pr,j=ye(class extends me{constructor(i){if(super(i),i.type!==ce.ATTRIBUTE||i.name!=="style"||i.strings?.length>2)throw Error("The `styleMap` directive must be used in the `style` attribute and must be the only part in the attribute.")}render(i){return Object.keys(i).reduce((e,t)=>{let n=i[t];return n==null?e:e+`${t=t.includes("-")?t:t.replace(/(?:^(webkit|moz|ms|o)|)(?=[A-Z])/g,"-$&").toLowerCase()}:${n};`},"")}update(i,[e]){let{style:t}=i.element;if(this.ft===void 0)return this.ft=new Set(Object.keys(e)),this.render(e);for(let n of this.ft)e[n]==null&&(this.ft.delete(n),n.includes("-")?t.removeProperty(n):t[n]=null);for(let n in e){let s=e[n];if(s!=null){this.ft.add(n);let r=typeof s=="string"&&s.endsWith(Sa);n.includes("-")||r?t.setProperty(n,r?s.slice(0,-11):s,r?Pr:""):t[n]=s}}return X}});var ut=new Set,cn=new Set,fe=new Map,Ne=new Map,S={data:null,cards:new Set,listeners:new Set,connection:null,onReady:null,unsub:null,generation:0,retry:null,onWake:null},Ze=new Set,Re=new Set,Ie=new Set;var wa=new Set(["unauthorized","invalid","invalid_format","not_found","not_loaded","scene_in_use","unknown_scene","name_taken","too_many","service_validation_error"]);function Q(i){return!i||i.state==="unavailable"||i.state==="unknown"}function dn(i,e){if(!i)return!1;if(Q(e))return fe.has(i)&&fe.get(i)!==e&&fe.delete(i),!1;if(fe.has(i)){if(fe.get(i)===e)return!0;fe.delete(i)}let t=S.data?.unresponsive_lamps;return Array.isArray(t)&&t.includes(i)}function Ae(i,e){return Q(e)||dn(i,e)}var Hr=/failed to (?:deliver|send|issue cluster command)|device did not respond|no[_\s-]?ack|no[_\s-]?route|delivery[_\s-]?fail|request failed after|not responding|unreachable|timed?\s*out|could not (?:start the scene|set light\.|send)|kon niet worden gestart|device has left/i;function ge(i){if(!i)return!1;if(typeof i=="string")return!!(i&&Hr.test(i));let e=i,t=typeof e.code=="string"?e.code:"";if(t&&wa.has(t))return!1;if(e.translation_key==="send_failed"||t==="timeout")return!0;let n=typeof e.message=="string"?e.message:"";return!!(n&&Hr.test(n))}function Br(i,e){if(!fe.size)return;let t=new Set(Array.isArray(i?.unresponsive_lamps)?i.unresponsive_lamps:[]),n=new Set(Array.isArray(e?.unresponsive_lamps)?e.unresponsive_lamps:[]);for(let s of[...fe.keys()])(n.has(s)||t.has(s)&&!n.has(s))&&fe.delete(s)}function zr(){for(let i of ut)i.refreshShared();for(let i of cn)i.refreshShared();for(let i of Ie)i._sync()}function de(i,e,{report:t=!0}={}){if(!e)return;let n=i?.states?.[e];if(Q(n)||!n)return;let s=S.data?.unresponsive_lamps;Array.isArray(s)&&s.includes(e)||fe.set(e,n),zr(),t&&e.startsWith("light.")&&typeof i?.callWS=="function"&&Promise.resolve(i.callWS({type:`${P}/report_lamp_unresponsive`,entity_id:e})).catch(()=>{})}function Dr(i){i&&fe.delete(i)&&zr()}var un=null,I=null,Nr=0,ti=!1,ps=!1;function Oe(i,e=!1,{preload:t=!0}={}){if(i&&(ni=i),t&&(ps=!0),e||!un){let n=++Nr;ti=!1;let s=S.data?.config_revision??null,r=i.callWS({type:`${P}/config`}).then(o=>{if(n!==Nr)return I||o;let l=!!I;return I=o,ps&&(ti=!0,Rt((o?.zones||[]).flatMap(a=>a.scenes||[]))),Lt=Or(i,o),s!=null&&Me==null&&(Me=s),l&&pt(),o}).catch(o=>{throw un===r&&(un=null),o});un=r}else ps&&I&&!ti&&(ti=!0,Rt((I?.zones||[]).flatMap(n=>n.scenes||[])));return un}var Lt=null,hn=null,ni=null,Me=null,Or=(i,e)=>JSON.stringify((e?.zones??[]).map(t=>[i?.states?.[t.light_entity_id]?.attributes?.friendly_name??null,(t.area_id?i?.areas?.[t.area_id]?.name:null)??null,...(t.lamps??[]).map(n=>i?.states?.[n.entity_id]?.attributes?.friendly_name??null),...(t.plugs??[]).map(n=>i?.states?.[n.entity_id]?.attributes?.friendly_name??null)]));function _s(i=ni){ni=i;let e=I;if(!i||!e)return;let t=S.data&&Object.keys(S.data.zone_scenes||{}).sort().join(),n=!!(t&&t!==e.zones.map(d=>String(d.zone_id)).sort().join()&&t!==hn),s=S.data?.config_revision??null;s!=null&&Me==null&&(Me=s);let r=s!=null&&Me!=null&&s!==Me,o=Or(i,e);if(!n&&!r&&o===Lt)return;let l=hn,a=Me,c=Lt;n&&t&&(hn=t),r&&(Me=s),Lt=o,Oe(i,!0).catch(()=>{n&&hn===t&&(hn=l),r&&Me===s&&(Me=a),Lt===o&&(Lt=c)})}function Pt(i){let e=new Map;for(let t of i||[])!t.umbrella&&t.area_id&&e.set(t.area_id,(e.get(t.area_id)||0)+1);return e}function ht(i,e){return!i.umbrella&&i.area_id&&e.get(i.area_id)===1&&i.area_name?{name:i.area_name,icon:i.area_icon||i.icon||"mdi:lightbulb-group"}:{name:i.name,icon:i.icon||(i.umbrella?"mdi:home":"mdi:lightbulb-group")}}function Kr(i,e){let t=new Set,n=[];for(let s of[...i??[],...e??[]])!s?.entity_id||t.has(s.entity_id)||(t.add(s.entity_id),n.push(s));return n}function si(i,e,t=I?.zones){let n=Array.isArray(i.lamps)?i.lamps:[],s=n.map(l=>l.entity_id).filter(Boolean),r=s.length>1||i.is_group&&s.length===1&&s[0]!==i.light_entity_id,o=[];if(!i.is_group)o=[...new Set((i.plugs||[]).map(l=>l.entity_id).filter(Boolean))];else if(i.umbrella&&t?.length){let l=new Set(s),a=new Set;for(let c of t)if(!(c.is_group||!c.plugs?.length||!(c.light_entity_id&&l.has(c.light_entity_id)||Array.isArray(c.lamps)&&c.lamps.some(h=>h.entity_id&&l.has(h.entity_id)))))for(let h of c.plugs)h?.entity_id&&!a.has(h.entity_id)&&(a.add(h.entity_id),o.push(h.entity_id))}return{type:"custom:scenic-zha-light-bar",entity:i.light_entity_id,...r?{member_entities:s,member_meta:Object.fromEntries(n.filter(l=>l.entity_id).map(l=>[l.entity_id,{signify:!!l.signify,dimmable:l.kind!=="on_off"}]))}:{},...o.length?{plug_entities:o}:{},name:e.name,icon:e.icon,zone_id:String(i.zone_id),select_entity_id:i.select_entity_id||null,scenes:i.scenes||[],has_signify:!!i.has_signify,umbrella:!!i.umbrella}}function ve(i,e){let t=i?.zones||[];if(e.zone_id!=null&&e.zone_id!==""){let n=String(e.zone_id);return t.find(s=>String(s.zone_id)===n)||null}return e.entity&&t.find(n=>n.light_entity_id===e.entity)||null}function Fr(i){let e=Pt(i);return(i||[]).filter(t=>!t.umbrella).sort((t,n)=>{let s=t.floor_level??1/0,r=n.floor_level??1/0;return s!==r?s-r:ht(t,e).name.localeCompare(ht(n,e).name)})}var pn=class extends HTMLElement{static registryDependencies=[];static async generate(){return{views:[{title:"Lights",path:"lights",icon:"mdi:lamps",panel:!0,cards:[{type:"custom:scenic-zha-app"}]}]}}};async function ri(i,e,t){if(!i._hass||!i._config)return;let n=i._token={},s=await Oe(i._hass,i._tries>0).catch(()=>null);n===i._token&&(e(s)||(t(s),++i._tries<36&&(i._retryTimer=setTimeout(()=>{n===i._token&&(i._token=null,ri(i,e,t))},5*1e3))))}function bs(i){let e=i!=null?String(i):"";for(let t of ut)(!e||String(t._config?.zone_id??"")===e||String(t._config?.entity??"")===e)&&t.refreshShared()}function Ye(i,e,t,n=null){let s=e!=null&&e!==""?String(e):"",r=s&&S.data?.zone_scenes?.[s]||s&&ve(I,{zone_id:s})?.scenes||n||[],o=String(e??t??""),l=o?Ne.get(o):null;if(l)return r.find(c=>c.key===l.scene?.key)||l.scene||null;if(!t)return null;let a=i?.states?.[t]||null;return Q(a)||!a?null:r.find(c=>c.name===a.state||c.key===a.state)||null}function mt(i){let e=S.data?.lamp_scenes?.[i];return e&&S.data?.zone_scenes?.[e.zone_id]?.find(t=>t.key===e.key)||null}function ys(i){let e=!1,t=()=>{e||(e=!0,typeof window<"u"&&window.removeEventListener?.("online",n),typeof document<"u"&&document.removeEventListener?.("visibilitychange",n))},n=s=>{s?.type==="visibilitychange"&&typeof document<"u"&&document.visibilityState!=="visible"||(t(),i())};return typeof window<"u"&&window.addEventListener?.("online",n),typeof document<"u"&&document.addEventListener?.("visibilitychange",n),t}function Ur(){S.onWake?.(),S.onWake=null}function pt(){for(let i of[...S.cards])i._sharedChanged()}function Wr(){S.retry!=null&&clearTimeout(S.retry),Ur(),S.generation+=1,S.onReady&&S.connection?.removeEventListener?.("ready",S.onReady),S.unsub&&Promise.resolve().then(S.unsub).catch(()=>{}),Object.assign(S,{connection:null,onReady:null,unsub:null})}function Ea(i){let e=i?.connection;!e||S.connection===e||(Wr(),S.connection=e,S.onReady=()=>{S.unsub=null,ii(e)},ii(e),e.addEventListener?.("ready",S.onReady))}function _e(i,e){S.cards.add(e),S.data&&e._sharedChanged(),Ea(i)}function Xe(i){S.cards.delete(i),Promise.resolve().then(()=>{S.cards.size||!S.connection||(Wr(),S.data=null)})}function ii(i,e=0){S.retry!=null&&clearTimeout(S.retry),Ur();let t=++S.generation,n=()=>t===S.generation;i.subscribeMessage(s=>{if(!n())return;let r=S.data;S.data=s,Br(r,s),Rt(Object.values(s?.zone_scenes||{}).flat()),pt(),_s();for(let o of[...S.listeners])o(s)},{type:`${P}/subscribe`},{resubscribe:!1}).then(s=>{n()?S.unsub=s:Promise.resolve().then(s).catch(()=>{})},()=>{if(n()){if(e<36){S.retry=setTimeout(()=>ii(i,e+1),5*1e3);return}S.onWake=ys(()=>{S.onWake=null,n()&&S.cards.size&&S.connection===i&&ii(i,0)})}})}function Ht(i,{type:e,...t},n){let s=S.data,r=s&&structuredClone(s);r&&(n(r),S.data=r,pt()),i.callWS({type:`${P}/${e}`,...t}).catch(o=>{r&&S.data===r&&(S.data=s,pt()),Z(u("err_could_not_save",i,{error:ee(o,i)}))})}function Vr(i,e,t=1500){let n=String(i),s=o=>{let l=o?.zone_scenes?.[n];return Array.isArray(l)&&l.find(a=>a.key===e&&a.scene_entity_id)||null},r=s(S.data);return r?Promise.resolve(r):S.connection?new Promise(o=>{let l=!1,a=null,c=h=>{let p=s(h);p&&d(p)},d=h=>{l||(l=!0,a!=null&&clearTimeout(a),S.listeners.delete(c),o(h))};S.listeners.add(c),a=setTimeout(()=>d(null),t)}):Promise.resolve(null)}var Ir={name_taken:"err_name_taken",too_many:"err_too_many",scene_in_use:"err_scene_in_use",unknown_scene:"err_unknown_scene",unauthorized:"err_unauthorized",not_found:"err_not_found",not_loaded:"err_not_loaded"},ee=(i,e="en")=>{let t=i,n=t?.code&&Object.prototype.hasOwnProperty.call(Ir,t.code)?Ir[t.code]:void 0;return t?.message||(n?u(n,e):void 0)||t?.code||String(i)};function Z(i){document.querySelector("home-assistant")?.dispatchEvent(new CustomEvent("hass-notification",{detail:{message:i},bubbles:!0,composed:!0}))}function te(i,e){return Promise.resolve(i).catch(t=>{e?.(t),Z(ee(t))})}function jr(i,e,t){Ht(i,{type:"set_scenes",zone_id:e,scenes:t},n=>{n.layouts=n.layouts||{},n.layouts[e]=t})}var oi=i=>(S.data?.zone_scenes?.[i]??[]).filter(e=>e.kind!=="saved").map(e=>e.key);function ai(i){ni=i}function xe(i,{skip:e}={}){let t=null,n=()=>{window.removeEventListener("pointermove",r),window.removeEventListener("pointerup",o),window.removeEventListener("pointercancel",o)},s=()=>{t=null,i._glide!=null&&cancelAnimationFrame(i._glide),n()};i.addEventListener("pointerdown",l=>{i._glide!=null&&cancelAnimationFrame(i._glide),!(t||l.pointerType!=="mouse"||l.button!==0||e?.(l))&&(t={x:l.clientX,left:i.scrollLeft,moved:!1,v:0,lx:l.clientX,lt:l.timeStamp},window.addEventListener("pointermove",r),window.addEventListener("pointerup",o),window.addEventListener("pointercancel",o))});let r=l=>{if(!t||i.isConnected===!1){s();return}let a=l.clientX-t.x;if(!t.moved&&Math.abs(a)>5&&(t.moved=!0),!t.moved||i._lock)return;i.scrollLeft=t.left-a;let c=l.timeStamp-t.lt;c>0&&(t.v=.7*(-(l.clientX-t.lx)/c)+.3*t.v,t.lx=l.clientX,t.lt=l.timeStamp)},o=l=>{if(!t)return;let{moved:a,v:c,lt:d}=t;if(t=null,n(),!a||i.isConnected===!1)return;let h=p=>p.stopPropagation();if(i.addEventListener("click",h,{capture:!0,once:!0}),setTimeout(()=>i.removeEventListener("click",h,!0),0),l.type==="pointerup"&&l.timeStamp-d<80){let p=performance.now(),m=c,f=_=>{if(i.isConnected===!1)return;let b=Math.min(32,_-p),g=i.scrollLeft;p=_,i.scrollLeft+=m*b,m*=.994**b,Math.abs(m)>.02&&i.scrollLeft!==g&&(i._glide=requestAnimationFrame(f))};i._glide=requestAnimationFrame(f)}}}function li(i="ha-sw"){return customElements.get("ha-switch")?w("ha-switch",{className:i}):w("input",{type:"checkbox",className:i})}function Gr(i,e){i.addEventListener("click",t=>{t.stopPropagation(),e()}),i.addEventListener("keydown",t=>{t.target===i&&(t.key==="Enter"||t.key===" ")&&(t.preventDefault(),t.stopPropagation(),e())})}function mn(i,e,t){let n=i._seen;if(!n||n.length!==t.length)return i._seen=t.map(r=>e.states[r]),!0;let s=!1;for(let r=0;r<t.length;r++){let o=e.states[t[r]];o!==n[r]&&(n[r]=o,s=!0)}return s}function qr(i,e,t){if(!(i>0))return!1;let n=Number(t)>0?Number(t):400,s=Math.min(120,Math.max(48,Math.round(n*.28)));return i>=s||i>=24&&e>.5}var Ca=(i,e,t)=>{let n=i.getBoundingClientRect();return e>=n.left&&e<n.right&&t>=n.top&&t<n.bottom};function ft(i,e,t,n,{handle:s=null,autoScroll:r=!1,onDrop:o=null}={}){let l=null,a=()=>{if(!l)return;let{el:g,timer:v,raf:E}=l;l=null,v!=null&&clearTimeout(v),E!=null&&cancelAnimationFrame(E),g.classList.remove("dragging"),g.style.transform=""},c=()=>{if(!l)return;let{el:g,grab:v,x:E,y:C}=l;g.style.transform="";let $=g.getBoundingClientRect();g.style.transform=`translate(${E-v.x-$.left}px, ${C-v.y-$.top}px)`},d=()=>{if(!l)return;let g=l,v=e(),E=v.find(C=>C!==g.el&&Ca(C,g.x,g.y));E&&E[v.indexOf(E)>v.indexOf(g.el)?"after":"before"](g.el),c()},h=()=>{if(!l?.dragging||i.isConnected===!1){a();return}let g=i.getBoundingClientRect(),v=l.x>g.right-56?1:l.x<g.left+56?-1:0;v&&(i.scrollLeft+=v*9,d()),l&&(l.raf=requestAnimationFrame(h))},p=()=>e().map(g=>g.dataset.id??""),m=()=>{if(!l||i.isConnected===!1){a();return}l.timer!=null&&clearTimeout(l.timer),l.timer=null,l.dragging=!0,l.el.classList.add("dragging");try{i.setPointerCapture(l.pointer)}catch{}c(),r&&(l.raf=requestAnimationFrame(h))},f=g=>{if(!l||g.pointerId!==l.pointer)return;let{el:v,timer:E,dragging:C,raf:$,startIds:A}=l;l=null,E!=null&&clearTimeout(E),$!=null&&cancelAnimationFrame($),v.classList.remove("dragging"),v.style.transform="";let z=p();C&&z.some((T,O)=>T!==A[O])&&n(z),C&&o?.()};i.addEventListener("pointerdown",g=>{if(l)return;let v=g.target,E=t()&&g.button===0&&v?e().find(T=>T.contains(v)):void 0,C=v?.closest("button")??null,$=s&&v?v.closest(s):null;if(!E||C&&C!==E&&!$)return;let A=g.pointerType==="touch";if(s&&A&&!$)return;let z=E.getBoundingClientRect();l={el:E,pointer:g.pointerId,x:g.clientX,y:g.clientY,from:[g.clientX,g.clientY],grab:{x:g.clientX-z.left,y:g.clientY-z.top},dragging:!1,startIds:p(),timer:A&&!s?setTimeout(m,250):null,raf:null}}),i.addEventListener("pointermove",g=>{if(!(!l||g.pointerId!==l.pointer)){if(l.x=g.clientX,l.y=g.clientY,!l.dragging){if(Math.hypot(l.x-l.from[0],l.y-l.from[1])<6)return;if(l.timer){f(g);return}m()}d()}}),i.addEventListener("pointerup",f),i.addEventListener("pointercancel",f),i.addEventListener("contextmenu",g=>{t()&&g.preventDefault()}),i.addEventListener("keydown",g=>{let E={ArrowLeft:-1,ArrowUp:-1,ArrowRight:1,ArrowDown:1}[g.key],C=e(),$=g.target,A=$?C.indexOf($):-1;if(!t()||!E||A<0||!$)return;g.preventDefault();let z=C[A+E];z&&(z[E>0?"after":"before"]($),n(p()),$.focus())});let _=g=>{l?.dragging&&g.preventDefault()},b=!1;return{isDragging(){return!!l?.dragging},sync(){t()!==b&&(b=t(),b?i.addEventListener("touchmove",_,{passive:!1}):i.removeEventListener("touchmove",_))},destroy(){a(),b&&(b=!1,i.removeEventListener("touchmove",_))}}}function ci(i,e,t,n="en"){let s=w("div",{className:"snav",hidden:!0}),r=(m,f,_,b)=>{let g=w("button",{type:"button",className:"sbtn",title:u(_,n)},F(`mdi:${m}`));return g.setAttribute("aria-label",u(b,n,{label:t})),g.addEventListener("click",()=>c(f)),g},o=()=>{let m=Math.max(0,i.scrollWidth-i.clientWidth),f=m>2;s.hidden=!f,d.disabled=!f||i.scrollLeft<=1,h.disabled=!f||i.scrollLeft>=m-1},l=null,a=()=>{o(),!(typeof requestAnimationFrame!="function"||l!==null)&&(l=requestAnimationFrame(()=>{l=null,o()}))},c=m=>{typeof cancelAnimationFrame=="function"&&i._glide!=null&&cancelAnimationFrame(i._glide);let f=Math.max(0,i.scrollWidth-i.clientWidth),_=Math.max(120,Math.round(i.clientWidth*.8)),b=Math.max(0,Math.min(f,i.scrollLeft+m*_)),g=window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;typeof i.scrollTo=="function"?i.scrollTo({left:b,behavior:g?"auto":"smooth"}):i.scrollLeft=b,o()},d=r("chevron-left",-1,"ui_scroll_left","ui_scroll_label_left"),h=r("chevron-right",1,"ui_scroll_right","ui_scroll_label_right");return s.append(d,h),e.append(s),(typeof matchMedia!="function"||matchMedia("(hover: hover) and (pointer: fine)").matches)&&i.addEventListener("scroll",o,{passive:!0}),i._syncScrollNav=a,a(),{nav:s,prev:d,next:h,sync:a}}function Bt(i,e,t=n=>n.entity_id){if(!Array.isArray(i)||!Array.isArray(e)||!e.length)return i?[...i]:[];let n=new Map(e.map((s,r)=>[String(s),r]));return[...i].sort((s,r)=>(n.get(String(t(s)))??e.length)-(n.get(String(t(r)))??e.length))}function Zr(i,e="en"){let t=w("span",{className:"handle",title:i??u("ui_hold_drag_move",e)});return t.setAttribute("aria-hidden","true"),t.innerHTML='<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="9" cy="6" r="1.7"/><circle cx="15" cy="6" r="1.7"/><circle cx="9" cy="12" r="1.7"/><circle cx="15" cy="12" r="1.7"/><circle cx="9" cy="18" r="1.7"/><circle cx="15" cy="18" r="1.7"/></svg>',t}function fn(i,e){xs(`/config/${i==="script"?"script":"automation"}/edit/${encodeURIComponent(String(e))}`)}function di(i){let e=i;for(;e;){if(e.scrollHeight>e.clientHeight+1){let n=typeof getComputedStyle=="function"?getComputedStyle(e).overflowY:"";if(n==="auto"||n==="scroll"||n==="overlay")return e}let t=e.getRootNode?.();e=e.parentElement||(t instanceof ShadowRoot?t.host:null)}return document.scrollingElement||document.documentElement||null}function xs(i){history.pushState(null,"",i),window.dispatchEvent(new CustomEvent("location-changed"))}function Yr(i=document){let e=i?.activeElement??null;for(;e&&e.shadowRoot?.activeElement;)e=e.shadowRoot.activeElement;return e??null}function Ss(){for(let i of[...Re])i.close()}var Ta='input, textarea, select, [role="slider"], ha-slider, ha-switch, .lp-wheel, .lp-ct-disc, .handle',ui=class extends G{static styles=L`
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
  `;_dialog;_grab;_title;_body;_foot;_opener;_beforeClose;_closingGuard;_dismissedByUser;_dragDismiss;_animating;_dragTimer;_onTransEnd;_cancelHandleDrag;_bodyDrag;_suppressBackdropClick;_suppressClickTimer;constructor(){super(),this._dialog=null,this._grab=null,this._title=null,this._body=null,this._foot=null,this._opener=null,this._beforeClose=null,this._closingGuard=!1,this._dismissedByUser=!1,this._dragDismiss=!0,this._animating=!1,this._dragTimer=null,this._onTransEnd=null,this._cancelHandleDrag=null,this._bodyDrag=null,this._suppressBackdropClick=!1,this._suppressClickTimer=null}shouldUpdate(){return!this.hasUpdated}render(){return y`<dialog aria-modal="true" aria-labelledby="title" tabindex="-1"><div class="grab" aria-hidden="true"><span class="grab-pill"></span></div><h2 id="title"></h2><div class="body"></div><div class="foot"></div></dialog>`}firstUpdated(){let e=this.renderRoot;this._dialog=e.querySelector("dialog"),this._grab=e.querySelector(".grab"),this._title=e.querySelector("h2"),this._body=e.querySelector(".body"),this._foot=e.querySelector(".foot");let t=this._dialog,n=this._grab,s=this._title,r=this._body;if(!t||!n||!s||!r)return;t.addEventListener("click",a=>{if(this._suppressBackdropClick){this._suppressBackdropClick=!1;return}a.target===t&&this._attemptDismiss("backdrop")}),t.addEventListener("cancel",a=>{this._beforeClose&&(a.preventDefault(),this._attemptDismiss("escape"))}),t.addEventListener("close",()=>{this._cleanupDrag(),Re.delete(this),this._restoreFocus(),this.dispatchEvent(new CustomEvent("close")),this.remove()});let o=a=>{if(!this._isBottomSheetDragEnabled()||a.isPrimary===!1||a.pointerType==="mouse"&&a.button!==0||this._cancelHandleDrag)return;let c={id:a.pointerId,target:a.currentTarget,y:a.clientY,ly:a.clientY,lt:a.timeStamp,vy:0,moved:!1},d=p=>{if(p.pointerId!==c.id)return;if(!c.moved){if(p.clientY-c.y<=4)return;c.moved=!0,c.y=Math.min(p.clientY,c.y+4);try{c.target?.setPointerCapture?.(p.pointerId)}catch{}}let m=p.timeStamp-c.lt;m>0&&(c.vy=.7*((p.clientY-c.ly)/m)+.3*c.vy,c.ly=p.clientY,c.lt=p.timeStamp),this._applyDrag(Math.max(0,p.clientY-c.y))},h=p=>{if(p.pointerId!==c.id||(this._cancelHandleDrag?.(),!c.moved))return;this._suppressNextBackdropClick();let m=Math.max(0,p.clientY-c.y),f=p.timeStamp-c.lt>100?0:c.vy;this._finishDrag(m,f,p.type==="pointercancel")};window.addEventListener("pointermove",d),window.addEventListener("pointerup",h),window.addEventListener("pointercancel",h),this._cancelHandleDrag=()=>{if(window.removeEventListener("pointermove",d),window.removeEventListener("pointerup",h),window.removeEventListener("pointercancel",h),this._cancelHandleDrag=null,c.moved)try{c.target?.releasePointerCapture?.(c.id)}catch{}}};n.addEventListener("pointerdown",o),s.addEventListener("pointerdown",o),r.addEventListener("touchstart",a=>{if(this._bodyDrag=null,!this._isBottomSheetDragEnabled()||a.touches.length!==1||r.scrollTop>0)return;let c=a.composedPath?.()??(a.target?[a.target]:[]);if(c.some(h=>!!h?.matches?.(Ta)))return;for(let h of c){if(h===r)break;let p=h?.scrollTop;if(typeof p=="number"&&p>0)return}let d=a.touches[0];this._bodyDrag={id:d.identifier,x:d.clientX,y:d.clientY,ly:d.clientY,lt:a.timeStamp,vy:0,state:"pending"}},{passive:!0}),r.addEventListener("touchmove",a=>{let c=this._bodyDrag;if(!c||c.state==="ignored")return;if(a.touches.length!==1){c.state==="dragging"?(this._finishDrag(0,0,!0),this._bodyDrag=null):c.state="ignored";return}let d=[...a.touches].find(f=>f.identifier===c.id)||a.touches[0],h=d.clientX-c.x,p=d.clientY-c.y;if(c.state==="pending"){if(r.scrollTop>0){c.state="ignored";return}if(Math.hypot(h,p)<8)return;if(p>0&&p>Math.abs(h)*1.2)c.state="dragging",c.y=Math.min(d.clientY,c.y+8);else{c.state="ignored";return}}a.preventDefault();let m=a.timeStamp-c.lt;m>0&&(c.vy=.7*((d.clientY-c.ly)/m)+.3*c.vy,c.ly=d.clientY,c.lt=a.timeStamp),this._applyDrag(Math.max(0,d.clientY-c.y))},{passive:!1});let l=a=>{let c=this._bodyDrag;if(!c||(this._bodyDrag=null,c.state!=="dragging"))return;let d=[...a.changedTouches||[]].find(m=>m.identifier===c.id)||{clientY:c.ly},h=Math.max(0,d.clientY-c.y),p=a.timeStamp-c.lt>100?0:c.vy;h>0&&this._suppressNextBackdropClick(),this._finishDrag(h,p,a.type==="touchcancel")};r.addEventListener("touchend",l,{passive:!0}),r.addEventListener("touchcancel",l,{passive:!0})}disconnectedCallback(){super.disconnectedCallback(),Re.delete(this),this._opener=null,this._cleanupDrag()}async _attemptDismiss(e){if(!this._beforeClose){this._dismissedByUser=!0,this.close();return}if(!this._closingGuard){this._closingGuard=!0;try{await this._beforeClose(e)!==!1&&(this._dismissedByUser=!0,this.close())}catch(t){Z(ee(t))}finally{this._closingGuard=!1}}}_suppressNextBackdropClick(){this._suppressClickTimer!=null&&clearTimeout(this._suppressClickTimer),this._suppressBackdropClick=!0,this._suppressClickTimer=setTimeout(()=>{this._suppressBackdropClick=!1,this._suppressClickTimer=null},0)}_isBottomSheetDragEnabled(){return!!(this._dragDismiss&&this._dialog?.open&&!this._closingGuard&&!this._animating&&window.matchMedia?.("(max-width: 600px)")?.matches)}_clearTransition(){this._dragTimer!=null&&(clearTimeout(this._dragTimer),this._dragTimer=null),this._onTransEnd&&this._dialog&&(this._dialog.removeEventListener?.("transitionend",this._onTransEnd),this._onTransEnd=null),this._animating=!1}_resetDragStyle(){this._clearTransition(),this._dialog&&(this._dialog.classList.remove("dragging","settling","dismissing"),this._dialog.style.transform="",this._dialog.style.removeProperty?.("--sheet-backdrop-alpha"))}_applyDrag(e){if(!this._dialog)return;let t=Math.max(0,e);this._clearTransition(),this._dialog.classList.remove("settling","dismissing"),this._dialog.classList.add("dragging"),this._dialog.style.transform=`translateY(${t}px)`;let n=this._dialog.getBoundingClientRect?.().height||400,s=Math.max(0,.42*(1-t/n));this._dialog.style.setProperty?.("--sheet-backdrop-alpha",s.toFixed(3))}_runTransition(e,t,n,s,r){if(!this._dialog)return;this._animating=!0,this._dialog.classList.add(e),this._dialog.style.transform=t,n===null?this._dialog.style.removeProperty?.("--sheet-backdrop-alpha"):this._dialog.style.setProperty?.("--sheet-backdrop-alpha",String(n));let o=!1,l=()=>{o||(o=!0,this._clearTransition(),r())};this._onTransEnd=a=>{a.target===this._dialog&&a.propertyName==="transform"&&l()},this._dialog.addEventListener("transitionend",this._onTransEnd),this._dragTimer=setTimeout(l,s)}_finishDrag(e,t,n){if(!this._dialog)return;this._dialog.classList.remove("dragging");let s=this._dialog.getBoundingClientRect?.().height||400,r=!n&&qr(e,t,s),o=!!window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;if(r)if(this._beforeClose)this._resetDragStyle(),this._attemptDismiss("drag");else{if(o){this._resetDragStyle(),this._attemptDismiss("drag");return}this._runTransition("dismissing","translateY(100%)","0",220,()=>{this._resetDragStyle(),this._attemptDismiss("drag")})}else{if(e<=0||o){this._resetDragStyle();return}this._runTransition("settling","translateY(0)",null,240,()=>this._resetDragStyle())}}_cleanupDrag(){this._cancelHandleDrag?.(),this._bodyDrag=null,this._suppressClickTimer!=null&&(clearTimeout(this._suppressClickTimer),this._suppressClickTimer=null),this._suppressBackdropClick=!1,this._resetDragStyle()}setWide(e){this._dialog?.classList.toggle("wide",!!e)}_findFirstFocusable(e){let t=e.querySelectorAll('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])');for(let n of t)if(!n.closest("[hidden]"))return n;return null}_restoreFocus(){let e=this._opener;this._opener=null,e?.isConnected&&typeof e.focus=="function"&&e.focus()}open({title:e="",label:t="",body:n=null,footer:s=null,wide:r=!1,beforeClose:o=null,dragDismiss:l=!0}={}){this.hasUpdated||this.performUpdate();let a=this._dialog;if(!a)return;this._opener=Yr(),this._beforeClose=o,this._dragDismiss=!!l,a.classList.toggle("draggable",this._dragDismiss),this.setWide(r),this._title&&(this._title.textContent=e),!e&&t?(a.removeAttribute("aria-labelledby"),a.setAttribute("aria-label",t)):(a.removeAttribute("aria-label"),a.setAttribute("aria-labelledby","title")),n&&this._body?.append(n),s&&this._foot?.append(s),Re.add(this),a.showModal();let c=Yr();if(!c||!a.contains(c)){let d=this._findFirstFocusable(a);d?d.focus():(a.hasAttribute("tabindex")||a.setAttribute("tabindex","-1"),a.focus())}}close(){Re.delete(this),this._dialog?.open?(this._dialog.close(),this._restoreFocus()):(this._cleanupDrag(),this._restoreFocus(),this.remove())}};function Le({title:i="",label:e="",body:t=null,footer:n=null,wide:s=!1,beforeClose:r=null,dragDismiss:o=!0}={}){let l=document.createElement("scenic-zha-sheet");return document.body.appendChild(l),l.open({title:i,label:e,body:t,footer:n,wide:s,beforeClose:r,dragDismiss:o}),l}var Ke=(i,e,t="var(--primary-color)")=>w("button",{type:"button",textContent:i,onclick:e,style:`border: 0; background: none; font: inherit; font-weight: 500; font-size: 14px; padding: 8px 12px; border-radius: 18px;
          cursor: pointer; color: ${t};`});function gn(i){let e=document.createDocumentFragment();return e.append(...i.filter(t=>!!t)),e}function Xr(i,e){let t=Ke("",e);return t.style.cssText+="margin-right: auto; display: grid; place-items: center;",t.title=i,t.setAttribute("aria-label",i),t.append(F("mdi:pencil")),t}function hi(i,e,{pressed:t=null,data:n=null}={}){let s=w("button",{type:"button",className:"chip",textContent:i,onclick:e});return n&&Object.assign(s.dataset,n),t!=null&&s.setAttribute("aria-pressed",String(!!t)),s}function ws(i,e,{carousel:t=!1,lang:n="en"}={}){let s=w("div",{className:"sec-head"},w("h3",{textContent:i})),r=w("section",{className:"sec"},s);if(t){let o=w("span");s.append(o);let l=w("div",{className:"gstrip"},...e);l.style.setProperty("--grows",String(wr(e.length)));let a=w("div",{className:"gstrip-scroll"},l);return xe(a),ci(a,o,i,n),r.append(a),{wrap:r,strip:a}}return r.append(w("div",{className:"grid-2"},...e)),{wrap:r,strip:null}}function gt(i,e,t){return new Promise(n=>{let s=w("p",{textContent:i,style:"margin: 0; padding: 22px 24px 6px; font-size: 16px;"}),r=null,o=[[u("common_cancel",t?.lang),!1],[e,!0]],l=gn(o.map(([a,c])=>Ke(a,()=>{n(c),r?.close()},c?"var(--error-color, #db4437)":void 0)));r=Le({title:"",label:i,body:s,footer:l,dragDismiss:!1}),r.addEventListener("close",()=>n(!1))})}var ae=L`
  :host { --tt-card: var(--ha-card-background, var(--card-background-color, #fff));
          --tt-rim: inset 0 0 0 1px var(--divider-color);
          --tt-raise: 0 1px 1px rgba(0, 0, 0, 0.06), 0 3px 6px -2px rgba(0, 0, 0, 0.1), 0 10px 20px -8px rgba(0, 0, 0, 0.24), inset 0 1px 0 rgba(255, 255, 255, 0.1);
          --tt-sink: inset 0 2px 5px rgba(0, 0, 0, 0.28), inset 0 0 0 1px rgba(0, 0, 0, 0.04);
          --tt-groove: inset 0 1px 2px rgba(0, 0, 0, 0.14); }`,ks=L`
  .badge { position: relative; width: var(--badge, 40px); height: var(--badge, 40px); border-radius: 50%; flex: none;
           display: grid; place-items: center; --mdc-icon-size: var(--badge-ic, 22px);
           border: 0; padding: 0; margin: 0; font: inherit;
           background: color-mix(in srgb, var(--primary-text-color) 7%, var(--tt-card));
           color: var(--secondary-text-color);
           box-shadow: 0 2px 8px rgba(0, 0, 0, 0.14), inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 12%, transparent);
           -webkit-tap-highlight-color: transparent;
           transition: translate 80ms, scale 80ms, box-shadow 140ms, background 180ms, color 180ms; }
  @media (prefers-reduced-motion: reduce) { .badge { transition: none !important; } }`,be=L`
  ${ks}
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
  }`,pi=L`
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
  @media (prefers-reduced-motion: reduce) { .run-btn { transition: none !important; } }`,mi=L`
  ha-switch.ha-sw { flex: none; cursor: pointer; }
  ha-switch.ha-sw[disabled] { cursor: default; }
  input.ha-sw { flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--primary-color); cursor: pointer; }
  input.ha-sw:disabled { cursor: default; }`,zt=L`
  [tabindex]:focus { outline: none; }
  [tabindex]:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }`,fi=L`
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
  .head .pen.done:active { background: color-mix(in srgb, var(--primary-color) 28%, transparent); }`,Es=L`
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
  @media (prefers-reduced-motion: reduce) { .sbtn { transition: none; } }`,Dt=L`
  .chip { flex: none; min-height: var(--chip-h, 34px); padding: var(--chip-pad, 5px 14px); border-radius: var(--chip-r, 17px);
          font: inherit; font-size: 13px; font-weight: var(--chip-w, 500); color: var(--primary-text-color);
          background: none; border: 1px solid var(--divider-color); cursor: pointer; }
  .chip[aria-pressed="true"] { color: var(--primary-color); border-color: var(--primary-color);
                               background: var(--chip-on-bg, color-mix(in srgb, var(--primary-color) 10%, transparent)); }`,gi=L`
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
  .rng input[type="range"]:disabled { cursor: default; }`,Nt=L`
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
  input[type="range"]:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }`,_i=L`
  input[type="range"]::-webkit-slider-runnable-track { height: 8px; border-radius: 4px; }
  input[type="range"]::-moz-range-track { height: 8px; border-radius: 4px; }
  input[type="range"]::-moz-range-progress { height: 8px; border-radius: 4px; }
  input[type="range"]::-webkit-slider-thumb { width: var(--thumb-sz, 22px); height: var(--thumb-sz, 22px); margin-top: var(--thumb-mt, -7px); border-radius: 50%;
    background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, var(--thumb-shadow-def, 0 1px 5px rgba(0, 0, 0, 0.35))); }
  input[type="range"]::-moz-range-thumb { width: var(--thumb-sz, 22px); height: var(--thumb-sz, 22px); border: none; border-radius: 50%;
    background: var(--thumb, #fff); box-shadow: var(--thumb-shadow, var(--thumb-shadow-def, 0 1px 5px rgba(0, 0, 0, 0.35))); }`,_n=L`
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
         color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }`,Cs=L`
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
  ${Es}`,Jr=L`
  .tl.edit { box-sizing: border-box; min-width: 0; border-radius: 16px; background: var(--tt-card);
             box-shadow: var(--tt-ring, var(--tt-rim)), var(--tt-raise);
             display: flex; align-items: center; gap: 10px; height: 56px; min-height: 56px; padding: 0 14px;
             cursor: default; user-select: none; -webkit-user-select: none; -webkit-tap-highlight-color: transparent; }
  .tl.edit .room-ic { flex: none; --mdc-icon-size: 22px; width: 22px; height: 22px;
                      display: flex; align-items: center; justify-content: center; }
  .tl.edit .name { flex: 1; min-width: 0; font-size: 15px; font-weight: 600; line-height: 19px;
                   color: var(--primary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }`,$a=L`
  .tl.dragging { position: relative; z-index: 2; cursor: grabbing; translate: 0 -2px;
                 box-shadow: var(--tt-rim), 0 10px 24px -6px rgba(0, 0, 0, 0.35); }
  .handle { margin: 0 -10px 0 auto; flex: none; width: 44px; height: 44px; display: grid; place-items: center; border: 0;
            border-radius: 50%; background: none; color: var(--secondary-text-color); --mdc-icon-size: 22px;
            cursor: grab; touch-action: none; -webkit-tap-highlight-color: transparent; }
  .handle svg { display: block; width: 20px; height: 20px; }
  .tl.dragging .handle { cursor: grabbing; }`,Ts=L`
  ${Jr}
  ${$a}`,Qr=L`
  ${Jr}
  .auto-list .tl.dragging { position: relative; z-index: 2; cursor: grabbing; translate: 0 -2px;
                            box-shadow: var(--tt-rim), 0 10px 24px -6px rgba(0, 0, 0, 0.35); }
  .auto-list .handle { position: static; z-index: auto; left: auto; bottom: auto; opacity: 1;
                       margin: 0 -10px 0 auto; flex: none; width: 44px; height: 44px; display: grid; place-items: center; border: 0;
                       border-radius: 50%; background: none; color: var(--secondary-text-color); --mdc-icon-size: 22px;
                       cursor: grab; touch-action: none; -webkit-tap-highlight-color: transparent; }
  .auto-list .handle svg { display: block; width: 20px; height: 20px; }
  .auto-list .tl.dragging .handle { cursor: grabbing; }`;var It=null,Ra={dynamic:"editor_new_dynamic",static:"editor_new_static",smart:"editor_new_smart",effect:"editor_new_effect",saved:"editor_new_saved"},Ot=class extends G{static properties={scope:{state:!0},busy:{state:!0},_rev:{state:!0}};static styles=[Dt,gi,L`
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
      .txt-btn { border: 0; background: none; font: inherit; font-weight: 500; font-size: 14px; padding: 8px 12px;
                 border-radius: 18px; cursor: pointer; color: var(--primary-color); }
      input:disabled { opacity: 0.6; cursor: default; }
      .presets .chip:disabled { opacity: 0.72; cursor: default; }
    `];hass;zid;scene;back;own;mode;isBuiltinEdit;defaultName;_zoneName;_hasAnyOverride;hasLights;zoneLamps;excludedLights;selectEntityId;hasColor;ctMin;ctMax;hasCt;lib;_initialLib;_initialSig;onSheet;isAlive;previewed;previewPromise;tried;timer;buttons;saveBtn;resetBtn;sheet;_prepared;selectedStop;_savedOrDeleted;_cancelledViaBtn;kind;f;ct;fx;bases;presetsByBase;options;sheetTitle;saveLabel;_slotRows;_nextSlotId;_slotVisualOrder;constructor(){super(),this.scope="zone",this.busy=!1,this._rev=0,this.zid="",this.scene=null,this.back=null,this.own=!1,this.mode="new",this.isBuiltinEdit=!1,this.defaultName="",this._zoneName="",this._hasAnyOverride=!1,this.hasLights=!1,this.zoneLamps=[],this.excludedLights=new Set,this.selectEntityId=null,this.hasColor=!0,this.ctMin=se,this.ctMax=re,this.hasCt=!1,this.lib=[],this._initialLib=[],this._initialSig=null,this.onSheet=null,this.isAlive=null,this.previewed=!1,this.previewPromise=null,this.tried=null,this.timer=null,this.buttons=[],this.saveBtn=null,this.resetBtn=null,this.sheet=null,this._prepared=!1,this.selectedStop=0,this._savedOrDeleted=!1,this._cancelledViaBtn=!1,this.kind="dynamic",this.f={name:"",colours:[],speed:dt,slots:[],transition:jn,base:"candle",bri:100},this.ct=null,this.fx={white:!1,kelvin:2700,rgb:[255,170,90],xy:null},this.bases=null,this.presetsByBase=null,this.options=[],this.sheetTitle="",this.saveLabel="Save",this._slotRows=[],this._nextSlotId=1,this._slotVisualOrder=!1}_touch(){this._rev+=1}_smartMaxTransition(){let e=as(this.f.slots);return e==null?1800:Math.min(1800,Math.max(0,e-1))}_clampSmartTransition(){let e=this._smartMaxTransition();this.f.transition=Math.max(0,Math.min(e,Math.round(Number(this.f.transition)||0)))}_initSlotRows(e){je(e),this._slotVisualOrder=!1,this._slotRows=e.map(t=>({id:this._nextSlotId++,slot:t,timeText:t.kind==="time"?ln(t.hour,t.minute):"",offsetText:t.kind==="time"?"":String(t.offset_minutes)}))}_syncSlotRowsOrder(){je(this.f.slots),this._slotRows.sort((e,t)=>this.f.slots.indexOf(e.slot)-this.f.slots.indexOf(t.slot)),this._slotVisualOrder=!1}configure(e,t,n=null,s=null,r=null,o={}){let l=String(t.zone_id),a=ve(I,{zone_id:l}),c=!!(n&&(n.source==="custom"||n.kind==="saved")),d=o.mode||(n?"edit":"new"),h=!!(ds(n)&&(d==="add"||d==="edit")),p=n?.default_name||n?.name||n?.key||"",m=n?.name||n?.key||"",f=h&&!n?.customized&&n?.global_customized?"global":"zone",_=!!(h&&(n?.customized||n?.global_customized)),b=o.library,g=Array.isArray(b)?b:Array.isArray(b?.scenes)?b.scenes:[],v=Array.isArray(a?.lamps)?a.lamps:[],E=new Set(v.map(T=>T.entity_id)),C=Array.isArray(n?.excluded_lights)?n.excluded_lights.filter(T=>E.has(T)):[];this.hass=e,this.zid=l,this.scene=n,this.back=r,this.own=c,this.mode=d,this.isBuiltinEdit=h,this.defaultName=p,this._zoneName=m,this.scope=f,this._hasAnyOverride=_,this.hasLights=!!(v.length||a?.light_entity_id),this.zoneLamps=v,this.excludedLights=new Set(C.length<v.length?C:[]),this.selectEntityId=a?.select_entity_id||null,this.hasColor=a?!!a.has_color:!0,this.ctMin=a?.ct_min_kelvin??se,this.ctMax=a?.ct_max_kelvin??re,this.hasCt=a?.ct_min_kelvin!=null&&a?.ct_max_kelvin!=null,this.lib=g,this._initialLib=g,this._initialSig=null,this.onSheet=o.onSheet||null,this.isAlive=o.isAlive||null,this.busy=!1,this.previewed=!1,this.previewPromise=null,this.tried=null,this.timer=null,this.selectedStop=0,this._savedOrDeleted=!1,this._cancelledViaBtn=!1,this._slotRows=[],this._slotVisualOrder=!1;let $=n?br(n):[],A=n?n.kind==="effect"?"effect":n.kind==="saved"||n.kind==="smart"?n.kind:n.kind==="standard"||$.length<=1?"static":"dynamic":s??"dynamic";this.kind=A;let z=n?.name||n?.key||"";if(this.f={name:z,colours:[],speed:dt,slots:[],transition:jn,base:"candle",bri:100},this.sheetTitle=d==="new"?u(Ra[A],e):d==="add"?u("editor_add_name",e,{name:z}):u("editor_change_name",e,{name:z}),this.saveLabel=d==="add"?u("common_add",e):u("common_save",e),this.kind==="static"||this.kind==="dynamic"){this.f.colours=n?$.slice(0,this.kind==="static"?1:9):this.kind==="static"?[ls()]:vr();let T=n&&"speed"in n?n.speed:void 0;if(this.f.speed=typeof T=="number"?Math.min(1,Math.max(0,T)):dt,this.ct=ze(n),!n&&this.kind==="static"&&!this.hasColor&&this.hasCt){let O=Math.min(this.ctMax,Math.max(this.ctMin,2700));this.ct={kelvin:O,brightness:75},this.f.colours[0]={rgb:q(O)??[255,178,94],brightness:75}}this.selectedStop=Math.max(0,Math.min(this.f.colours.length-1,this.selectedStop))}if(this.kind==="smart"){this.f.slots=n?yr(n):ss(),this._initSlotRows(this.f.slots);let T=n&&"transition"in n?n.transition:void 0;this.f.transition=typeof T=="number"?Math.max(0,Math.min(1800,Math.round(T))):jn,this._clampSmartTransition()}this.kind==="effect"&&g.length&&this._initEffect(),this._initialSig=this._stateSignature(),this._touch()}bindFooter({buttons:e,saveBtn:t,resetBtn:n=null}){this.buttons=e,this.saveBtn=t,this.resetBtn=n,this.sync()}async prepare(){if(this._prepared)return!1;this._prepared=!0;let e=It={},{kind:t}=this;if((t==="smart"||t==="effect")&&!this._initialLib.length)try{let n=await this.hass.callWS({type:`${P}/library`,zone_id:this.zid});if(It!==e)return!1;this.lib=n?.scenes??[]}catch(n){return It===e&&(It=null,Z(ee(n,this.hass))),!1}if(It!==e||(It=null,this.isAlive&&!this.isAlive()))return!1;if(t==="smart"){let n=new Map;for(let s of[...this.lib,...S.data?.zone_scenes?.[this.zid]??[]])(s.kind==="standard"||s.kind==="palette")&&!n.has(s.key)&&n.set(s.key,s);this.options=[...n.values()].map(s=>[s.key,s.name||s.key])}return t==="effect"&&this._initEffect(),this._initialSig=this._stateSignature(),this._touch(),!0}disconnectedCallback(){super.disconnectedCallback(),this.timer!==null&&(clearTimeout(this.timer),this.timer=null)}updated(e){this.sync()}_excludedLightsPayload(){return this.zoneLamps.length<=1||this.isBuiltinEdit&&this.scope==="global"?{}:{excluded_lights:[...this.excludedLights].sort()}}_stateSignature(){let{kind:e,f:t}=this,n=[...this.excludedLights].sort();return JSON.stringify(e==="static"||e==="dynamic"?{name:t.name.trim(),colours:t.colours,speed:t.speed,ct:this.ct,excluded:n}:e==="effect"?{name:t.name.trim(),base:t.base,bri:t.bri,speed:t.speed,fx:this.fx,excluded:n}:e==="smart"?{name:t.name.trim(),slots:t.slots,transition:t.transition,excluded:n}:{name:t.name.trim(),excluded:n})}_isDirty(){return this._initialSig!=null&&this._stateSignature()!==this._initialSig}_initEffect(){let{f:e,scene:t}=this,n=t?.kind==="effect"&&Array.isArray(t.presets)?t.presets:[],s=[...this.lib,...n],{basesByKey:r,presetsByBase:o}=qn(s);this.bases=r,this.presetsByBase=o;let l=t?.kind==="effect"?t.base:void 0;e.base=l||([...r.keys()][0]??"candle"),e.bri=100,this._applyEffectSource(t??r.get(e.base)??null);let a=t?.kind==="effect"&&typeof t.speed=="number"?t.speed:void 0;e.speed=typeof a=="number"?Math.min(1,Math.max(0,a)):this.range().def}_applyEffectSource(e,t=[255,170,90]){let{f:n}=this,s=ze(e??null),r=e?ke(e)[0]:void 0,o=e&&"xy_colors"in e?e.xy_colors?.[0]:void 0,l=e?Number(sn(e)[0]):Number.NaN,a=!this.hasColor&&this.hasCt&&!s&&n.base==="candle",c=!a&&(!!s||!this.hasColor&&this.hasCt),d=n.base==="candle"?2e3:2700,h=s?Math.min(this.ctMax,Math.max(this.ctMin,Math.round(s.kelvin))):Math.min(this.ctMax,Math.max(this.ctMin,d)),p=a?null:Array.isArray(r)&&r.length>=3?[Math.max(0,Math.min(255,Math.round(Number(r[0])||0))),Math.max(0,Math.min(255,Math.round(Number(r[1])||0))),Math.max(0,Math.min(255,Math.round(Number(r[2])||0)))]:c?q(h)??[...t]:[...t],m=this.bases?.get(n.base)?.xy_colors?.[0],f=Array.isArray(o)&&o.length===2?[o[0],o[1]]:Array.isArray(m)&&m.length===2?[m[0],m[1]]:null;this.fx={white:c,kelvin:h,rgb:c&&s?q(h)??p:p,xy:a?f:!c&&Array.isArray(o)&&o.length===2?[o[0],o[1]]:null},Number.isFinite(l)&&l>=1&&(n.bri=Math.min(100,Math.round(l)))}_isPresetActive(e){return Yn(e,this.fx,{hasColor:this.hasColor,base:this.f.base})}range(){let e=this.scene?.kind==="effect"?this.scene:null;return ct(this.bases?.get(this.f.base)??e)}colourPayload(){return Xn(this.fx)}previewMessage(){let{kind:e,f:t,zid:n}=this;return e==="static"||e==="dynamic"?{type:`${P}/preview_palette`,zone_id:n,colors:t.colours.map(Gn),color_temperature:Fn(this.ct),...this._excludedLightsPayload()}:e==="effect"?{type:`${P}/preview_effect`,zone_id:n,base:t.base,brightness:t.bri,speed:t.speed,...this.colourPayload(),...this._excludedLightsPayload()}:null}queuePreview(){let e=this.hasLights?this.previewMessage():null;if(!e)return;let t=JSON.stringify(e);t!==this.tried&&(this.timer!==null&&clearTimeout(this.timer),this.timer=setTimeout(()=>{this.timer=null,this.tried=t,this.previewed=!0;let n=Promise.resolve(this.hass.callWS(e)).catch(s=>Z(ee(s,this.hass))).finally(()=>{this.previewPromise===n&&(this.previewPromise=null)});this.previewPromise=n},300))}async endPreview(e){this.timer!==null&&(clearTimeout(this.timer),this.timer=null);let t=this.previewPromise;this.previewPromise=null,t&&await t,this.previewed&&(this.previewed=!1,await Promise.resolve(this.hass.callWS({type:`${P}/end_preview`,zone_id:this.zid,restore:e})).catch(n=>Z(ee(n,this.hass))))}sync(){for(let e of this.buttons)e.disabled=this.busy;if(this.saveBtn&&(this.saveBtn.disabled=this.busy||this.scope!=="global"&&!this.f.name.trim()),this.resetBtn){let e=this.scope==="global"?!!this.scene?.global_customized:!!this.scene?.customized;this.resetBtn.hidden=!e,this.resetBtn.textContent=u(this.scope==="global"?"editor_reset_to_builtin":"common_reset",this.hass)}}_renderRangeSlider({min:e,max:t,step:n,value:s,ariaLabel:r,disabled:o=!1,ticks:l=0,onInput:a}){let c=t-e,d=c>0?Math.max(0,Math.min(1,(Number(s)-e)/c)):0,h=l>=2?Math.round(d*(l-1)):-1;return y`
      <span
        class=${l>=2?"rng stepped":"rng"}
        style=${j({"--frac":String(d)})}
        data-empty=${String(c<=0||d<=0)}
        data-full=${String(c>0&&d>=1)}
        data-disabled=${String(!!o)}
      >
        <span class="rng-track" aria-hidden="true">
          <span class="rng-fill"></span>
          ${l>=2?y`<span class="rng-ticks">
                ${Array.from({length:l},(p,m)=>y`
                    <span
                      class="rng-tick"
                      style=${j({left:`${m/(l-1)*100}%`})}
                      data-step=${String(m+1)}
                      data-passed=${String(m<h)}
                      data-current=${String(m===h)}
                    ></span>
                  `)}
              </span>`:x}
        </span>
        <input
          type="range"
          min=${String(e)}
          max=${String(t)}
          step=${String(n)}
          .value=${U(String(s))}
          aria-label=${r}
          ?disabled=${o}
          @input=${p=>{a(Number(p.target.value))}}
        />
      </span>
    `}_renderWhiteRow(e,t){let n=Math.min(this.ctMax,Math.max(this.ctMin,Math.round(e??2700)));return y`
      <label class="r">
        <span>${u("editor_white",this.hass)}</span>
        ${this._renderRangeSlider({min:this.ctMin,max:this.ctMax,step:100,value:n,ariaLabel:u("editor_white_temp",this.hass),onInput:s=>{t(s),this._touch(),this.queuePreview()}})}
        <span class="val-lbl">${n} K</span>
      </label>
    `}_renderSelect(e,t,n,s=""){return y`
      <select
        class=${s||x}
        .value=${U(t)}
        @change=${r=>n(r.target.value)}
      >
        ${e.map(([r,o])=>y`<option value=${r} ?selected=${r===t}>${o}</option>`)}
      </select>
    `}_renderScopeRow(){if(!this.isBuiltinEdit)return x;let e=[["zone",u("editor_this_room",this.hass)],["global",u("editor_all_rooms",this.hass)]],t=u("editor_applies_to",this.hass);return y`
      <div class="r">
        <span>${t}</span>
        <div class="seg" role="radiogroup" aria-label=${t}>
          ${e.map(([n,s])=>y`
              <button
                type="button"
                class="seg-btn"
                role="radio"
                aria-checked=${String(this.scope===n)}
                @click=${()=>{this.scope!==n&&(n==="global"?(this._zoneName=this.f.name,this.f.name=this.defaultName):this.f.name=this._zoneName,this.scope=n,this.queuePreview())}}
              >
                ${s}
              </button>
            `)}
        </div>
      </div>
    `}_renderLightsRow(e){if(this.zoneLamps.length<=1||e)return x;let t=this.zoneLamps.filter(n=>!this.excludedLights.has(n.entity_id)).length;return y`
      <div class="r">
        <span>${u("editor_lights",this.hass)}</span>
        <div class="presets">
          ${this.zoneLamps.map(n=>{let s=!this.excludedLights.has(n.entity_id),r=s&&t<=1;return y`
              <button
                type="button"
                class="chip"
                aria-pressed=${String(s)}
                ?disabled=${r}
                @click=${()=>{if(s){if(t<=1)return;this.excludedLights.add(n.entity_id)}else this.excludedLights.delete(n.entity_id);this._touch(),this.queuePreview()}}
              >
                ${n.name||n.entity_id}
              </button>
            `})}
        </div>
      </div>
    `}_renderPaletteRows(){let{f:e,kind:t}=this,n=t==="dynamic"||this.hasColor,s=Math.max(0,Math.min(e.colours.length-1,this.selectedStop)),r=e.colours[s],o=at.length,l=gr(e.speed);return y`
      ${n?t==="dynamic"?y`
              <div class="r">
                <span>${u(e.colours.length>1?"editor_colours":"editor_colour",this.hass)}</span>
                <div class="stops">
                  ${e.colours.map((a,c)=>{let d=u("editor_colour_n",this.hass,{n:c+1});return y`
                      <span
                        class="stop-wrap"
                        data-active=${String(c===s)}
                        @click=${()=>{this.selectedStop!==c&&(this.selectedStop=c,this._touch())}}
                      >
                        <input
                          type="color"
                          .value=${U(kt(a.rgb))}
                          aria-label=${d}
                          @focus=${()=>{this.selectedStop!==c&&(this.selectedStop=c,this._touch())}}
                          @input=${h=>{a.rgb=Kn(h.target.value),delete a.xy,this.ct=null,this.selectedStop!==c&&(this.selectedStop=c),this._touch(),this.queuePreview()}}
                        />
                      </span>
                    `})}
                  <button
                    type="button"
                    class="stop-btn"
                    title=${u("editor_remove_selected_stop",this.hass)}
                    aria-label=${u("editor_remove_selected_colour_stop",this.hass)}
                    ?disabled=${e.colours.length<=1}
                    @click=${()=>{e.colours.length<=1||(e.colours.splice(s,1),this.selectedStop=Math.max(0,Math.min(e.colours.length-1,s)),this.ct=null,this._touch(),this.queuePreview())}}
                  >
                    −
                  </button>
                  <button
                    type="button"
                    class="stop-btn"
                    title=${u("editor_add_colour_stop",this.hass)}
                    aria-label=${u("editor_add_colour_stop",this.hass)}
                    ?disabled=${e.colours.length>=9}
                    @click=${()=>{if(e.colours.length>=9)return;let a=e.colours[s]||ls();e.colours.push({rgb:ts(a.rgb,36),brightness:a.brightness}),this.selectedStop=e.colours.length-1,this.ct=null,this._touch(),this.queuePreview()}}
                  >
                    +
                  </button>
                </div>
              </div>
            `:y`
              <label class="r">
                <span>${u("editor_colour",this.hass)}</span>
                ${e.colours.map((a,c)=>y`
                  <input
                    type="color"
                    .value=${U(kt(a.rgb))}
                    aria-label=${u("editor_colour_n",this.hass,{n:c+1})}
                    @input=${d=>{a.rgb=Kn(d.target.value),delete a.xy,this.ct=null,this._touch(),this.queuePreview()}}
                  />
                `)}
              </label>
            `:x}
      ${t==="static"?y`
            <label class="r">
              <span>${u("editor_brightness",this.hass)}</span>
              ${this._renderRangeSlider({min:1,max:100,step:1,value:e.colours[0].brightness,ariaLabel:u("editor_brightness",this.hass),onInput:a=>{e.colours[0].brightness=a,this.ct&&(this.ct={kelvin:this.ct.kelvin,brightness:a}),this._touch(),this.queuePreview()}})}
              <span class="val-lbl">${e.colours[0].brightness}%</span>
            </label>
            ${this.hasCt?this._renderWhiteRow(this.ct?.kelvin,a=>{this.ct={kelvin:a,brightness:e.colours[0].brightness},e.colours[0].rgb=q(a)??e.colours[0].rgb,delete e.colours[0].xy}):x}
          `:y`
            <label class="r">
              ${e.colours.length>1?y`<span class="r-lbl">
                    <span>${u("editor_brightness",this.hass)}</span>
                    <span class="r-sub">${u("editor_colour_n",this.hass,{n:s+1})}</span>
                  </span>`:y`<span>${u("editor_brightness",this.hass)}</span>`}
              ${this._renderRangeSlider({min:1,max:100,step:1,value:r.brightness,ariaLabel:u("editor_brightness_of_colour",this.hass,{n:s+1}),onInput:a=>{let c=e.colours[Math.max(0,Math.min(e.colours.length-1,this.selectedStop))];c.brightness=a,this._touch(),this.queuePreview()}})}
              <span class="val-lbl">${r.brightness}%</span>
            </label>
            <label class="r">
              <span>${u("editor_speed",this.hass)}</span>
              ${this._renderRangeSlider({min:1,max:o,step:1,value:l,ariaLabel:u("editor_speed",this.hass),ticks:o,onInput:a=>{e.speed=_r(a),this._touch()}})}
              <span class="val-lbl">${l} / ${o}</span>
            </label>
          `}
    `}_renderEffectRows(){let{f:e,fx:t}=this,n=this.bases?[...this.bases].map(([c,d])=>[c,d.name||c]):[],s=Zn(this.presetsByBase?.get(e.base),e.base,this.hasColor),r=(t.white?q(t.kelvin):t.rgb)??[255,170,90],o=u("editor_colour",this.hass),l=this.range(),a=on(e.speed,l);return y`
      ${!this.scene||this.scene.source==="custom"?y`
            <label class="r">
              <span>${u("editor_effect",this.hass)}</span>
              ${this._renderSelect(n,e.base,c=>{e.base=c,e.speed=this.range().def,this.scene||(e.bri=100,this._applyEffectSource(this.bases?.get(e.base))),this._touch(),this.queuePreview()},"grow")}
            </label>
          `:x}
      ${s.length?y`
            <div class="r">
              <span>${u("editor_presets",this.hass)}</span>
              <div class="presets">
                ${s.map(c=>y`
                    <button
                      type="button"
                      class="chip"
                      aria-pressed=${String(this._isPresetActive(c))}
                      @click=${()=>{this._applyEffectSource(c,this.fx.rgb??void 0),this._touch(),this.queuePreview()}}
                    >
                      ${c.chip_name||c.name||u("common_default",this.hass)}
                    </button>
                  `)}
              </div>
            </div>
          `:x}
      ${this.hasColor?y`
            <label class="r">
              <span>${o}</span>
              <input
                type="color"
                .value=${U(kt(r))}
                aria-label=${o}
                @input=${c=>{Object.assign(t,{white:!1,xy:null,rgb:Kn(c.target.value)}),this._touch(),this.queuePreview()}}
              />
            </label>
          `:x}
      ${this.hasCt?this._renderWhiteRow(t.kelvin,c=>{Object.assign(t,{white:!0,kelvin:c,xy:null,rgb:q(c)??t.rgb})}):x}
      <label class="r">
        <span>${u("editor_brightness",this.hass)}</span>
        ${this._renderRangeSlider({min:1,max:100,step:1,value:e.bri,ariaLabel:u("editor_brightness",this.hass),onInput:c=>{e.bri=c,this._touch(),this.queuePreview()}})}
        <span class="val-lbl">${e.bri}%</span>
      </label>
      <label class="r">
        <span>${u("editor_speed",this.hass)}</span>
        ${this._renderRangeSlider({min:1,max:oe,step:1,value:a,ariaLabel:u("editor_speed",this.hass),ticks:oe,onInput:c=>{e.speed=an(c,l),this._touch(),this.queuePreview()}})}
        <span class="val-lbl">${a} / ${oe}</span>
      </label>
    `}_renderSavedRows(){if(!this.scene)return x;let e=this.scene;return y`
      <div>
        <button
          type="button"
          class="txt-btn"
          @click=${()=>{this.send({type:`${P}/save_captured_scene`,zone_id:this.zid,scene_key:e.key,name:this.f.name.trim()||e.name,replace:!0,...this._excludedLightsPayload()})}}
        >
          ${u("editor_update_current_lights",this.hass)}
        </button>
      </div>
    `}_formatTransition(e){if(e<=0)return u("editor_instant",this.hass);if(e<60)return u("editor_sec",this.hass,{n:e});let t=e/60;return u("editor_min",this.hass,{n:Number.isInteger(t)?t:t.toFixed(1)})}_renderSmartRows(){let e=this._smartMaxTransition(),t=Math.max(0,Math.min(e,Math.round(Number(this.f.transition)||0))),n=new Map;this._slotVisualOrder&&[...this._slotRows].sort((c,d)=>rn(c.slot)-rn(d.slot)).forEach((c,d)=>n.set(c.id,d));let s=u("editor_time",this.hass),r=u("editor_offset_minutes",this.hass),o=u("editor_remove_time",this.hass),l=[["time",u("editor_clock",this.hass)],["sunrise",u("editor_sunrise",this.hass)],["sunset",u("editor_sunset",this.hass)]];return y`
      <label class="r">
        <span>${u("editor_transition",this.hass)}</span>
        ${this._renderRangeSlider({min:0,max:e,step:e>=60?5:1,value:t,ariaLabel:u("editor_transition_duration",this.hass),disabled:e===0,onInput:a=>{this.f.transition=Math.max(0,Math.min(e,Math.round(a||0))),this._touch()}})}
        <span class="val-lbl">${this._formatTransition(t)}</span>
      </label>
      <div class="r"><span>${u("editor_times",this.hass)}</span></div>
      <div class="slots">
        ${De(this._slotRows,a=>a.id,a=>{let{slot:c}=a,d=this.options.some(([f])=>f===c.scene_key)?this.options:[...this.options,[c.scene_key,c.scene_key]],h=f=>{if(c.kind!=="time")return;let _=f.target.value;a.timeText=_;let b=rs(_);b&&(b.hour!==c.hour||b.minute!==c.minute)&&(c.hour=b.hour,c.minute=b.minute,this._clampSmartTransition(),this._slotVisualOrder=!0,je(this.f.slots)),this._touch()},p=f=>{if(c.kind==="time")return;let _=String(f.target.value??"").trim(),b=_===""?0:Number(_),g=Number.isFinite(b)?Math.max(-720,Math.min(720,Math.trunc(b))):c.offset_minutes;a.offsetText=String(g),g!==c.offset_minutes&&(c.offset_minutes=g,this._slotVisualOrder=!0,je(this.f.slots)),this._touch()},m=this._slotVisualOrder?{order:String(n.get(a.id)??0)}:{};return y`
              <div
                class="slot"
                style=${j(m)}
                @focusout=${f=>{let _=f.relatedTarget,b=f.currentTarget;!_||b.contains?.(_)||this._slotVisualOrder&&(this._syncSlotRowsOrder(),this._touch())}}
              >
                ${this._renderSelect(l,c.kind,f=>{let _=this.f.slots.indexOf(c);if(_<0)return;let b={...c.kind==="time"?{hour:c.hour,minute:c.minute}:{offset_minutes:c.offset_minutes},hour:c.kind==="time"?c.hour:12,scene_key:c.scene_key,kind:f},g=$t(b);this.f.slots[_]=g,a.slot=g,a.timeText=g.kind==="time"?ln(g.hour,g.minute):"",a.offsetText=g.kind==="time"?"":String(g.offset_minutes),this._clampSmartTransition(),this._syncSlotRowsOrder(),this._touch()})}
                ${c.kind==="time"?y`
                      <input
                        type="time"
                        .value=${U(a.timeText)}
                        aria-label=${s}
                        @input=${h}
                        @change=${h}
                        @blur=${()=>{rs(a.timeText)||(a.timeText=ln(c.hour,c.minute),this._touch())}}
                      />
                    `:y`
                      <input
                        type="number"
                        step="5"
                        min="-720"
                        max="720"
                        .value=${U(a.offsetText)}
                        aria-label=${r}
                        @input=${f=>{let _=String(f.target.value??"");a.offsetText=_;let b=_.trim();if(b!==""){let g=Number(b);if(Number.isFinite(g)){let v=Math.max(-720,Math.min(720,Math.trunc(g)));v!==c.offset_minutes&&(c.offset_minutes=v,this._slotVisualOrder=!0,je(this.f.slots))}}this._touch()}}
                        @change=${p}
                        @blur=${p}
                      />
                      <span>${u("editor_min_unit",this.hass)}</span>
                    `}
                ${this._renderSelect(d,c.scene_key,f=>{c.scene_key=f,this._touch()},"sc")}
                ${this._slotRows.length>2?y`
                      <button
                        type="button"
                        title=${o}
                        aria-label=${o}
                        @click=${()=>{let f=this.f.slots.indexOf(c);f>=0&&this.f.slots.splice(f,1),this._slotRows=this._slotRows.filter(_=>_.id!==a.id),this._clampSmartTransition(),this._syncSlotRowsOrder(),this._touch()}}
                      >
                        <ha-icon icon="mdi:close"></ha-icon>
                      </button>
                    `:x}
              </div>
            `})}
      </div>
      ${this._slotRows.length<24?y`
            <div>
              <button
                type="button"
                class="txt-btn"
                @click=${()=>{let a=new Set(this.f.slots.filter(h=>os(h)).map(h=>h.hour)),c=12;for(;a.has(c)&&a.size<24;)c=(c+1)%24;let d={kind:"time",scene_key:this.options[0]?.[0]??"relax",hour:c,minute:0};this.f.slots.push(d),this._slotRows.push({id:this._nextSlotId++,slot:d,timeText:ln(c,0),offsetText:""}),this._clampSmartTransition(),this._syncSlotRowsOrder(),this._touch()}}
              >
                ${u("editor_add_time",this.hass)}
              </button>
            </div>
          `:x}
    `}render(){if(!this.hass)return x;let e=this.isBuiltinEdit&&this.scope==="global",{kind:t,f:n}=this;return y`
      <div class="f">
        ${this._renderScopeRow()}
        <label class="r">
          <span>${u("editor_name",this.hass)}</span>
          <input
            class="grow"
            .value=${U(e?this.defaultName:n.name)}
            maxlength="50"
            autocomplete="off"
            ?disabled=${e}
            title=${e?u("editor_builtin_name_hint",this.hass):""}
            @input=${s=>{n.name=s.target.value,this.saveBtn&&(this.saveBtn.disabled=this.busy||this.scope!=="global"&&!n.name.trim())}}
          />
        </label>
        ${this._renderLightsRow(e)}
        ${t==="static"||t==="dynamic"?this._renderPaletteRows():x}
        ${t==="effect"?this._renderEffectRows():x}
        ${t==="saved"?this._renderSavedRows():x}
        ${t==="smart"?this._renderSmartRows():x}
      </div>
    `}_preparedSlots(){let{f:e}=this,t=je(e.slots.map($t)),n=as(t);return{slots:t,transition:n==null?e.transition:Math.min(e.transition,Math.max(0,n-1))}}save(){let{f:e,kind:t,scene:n,zid:s,mode:r}=this,o=e.name.trim(),l={zone_id:s,name:o};if(n&&ds(n)&&(r==="add"||r==="edit")){let p={type:`${P}/save_zone_scene`,zone_id:s,scene_key:n.key,scope:this.scope,...this.scope==="global"?{}:{name:o},...this._excludedLightsPayload()};if(t==="static"||t==="dynamic"){p.colors=e.colours.map(Gn),p.color_temperature=Fn(this.ct),p.speed=t==="static"?dt:e.speed,this.send(p,!0);return}if(t==="effect"){let m=Ye(this.hass,s,this.selectEntityId)?.key===n.key,f=r==="edit"&&this.hasLights&&m&&!this.previewed;Object.assign(p,{speed:e.speed,brightness:e.bri,...this.colourPayload(),...r==="edit"?{apply:f}:{}}),this.send(p,!f);return}if(t==="smart"){Object.assign(p,this._preparedSlots()),this.send(p,!1);return}}let a=r==="add"&&n?.source==="custom";if(a&&n&&this._stateSignature()===this._initialSig){let p=[...new Set([...oi(s),n.key])];this.send({type:`${P}/set_zone_scenes`,zone_id:s,scenes:p},t!=="smart",n.key);return}let c=a?{add_to_zone:!0}:{},d=this._excludedLightsPayload();if(t==="static"||t==="dynamic"){this.send({type:`${P}/save_palette`,...l,colors:e.colours.map(Gn),color_temperature:Fn(this.ct),speed:t==="static"?dt:e.speed,...this.own&&n?{palette_id:n.key}:{},...c,...d},!0);return}if(t==="smart"){let{slots:p,transition:m}=this._preparedSlots();this.send({type:`${P}/save_smart_scene`,...l,slots:p,transition:m,...this.own&&n?{scene_key:n.key}:{},...c,...d});return}if(t==="saved"){this.send({type:`${P}/save_captured_scene`,...l,...n?{scene_key:n.key}:{},...d});return}let h=r==="edit"&&!this.previewed&&Ye(this.hass,s,this.selectEntityId)?.key===n?.key;this.send({type:`${P}/save_custom_effect`,...l,...n?{effect_key:n.key}:{},base:e.base,brightness:e.bri,speed:e.speed,...this.colourPayload(),...c,...d},!h)}async resetOverride(){let e=this.scene;if(!e)return;let t=this.scope==="global",n=t?this.defaultName:e.name||e.key,s=t?u("editor_reset_all_rooms_confirm",this.hass,{name:n}):e.global_customized?u("editor_reset_to_global_confirm",this.hass,{name:n}):u("editor_reset_room_confirm",this.hass,{name:n});if(!await gt(s,u("common_reset",this.hass),{lang:this.hass}))return;let r=Ye(this.hass,this.zid,this.selectEntityId)?.key===e.key,o={type:`${P}/save_zone_scene`,zone_id:this.zid,scene_key:e.key,scope:this.scope,reset:!0,...this.kind==="effect"?{apply:this.hasLights&&r&&!this.previewed}:{}};this.send(o,r&&this.kind!=="smart"&&!(this.kind==="effect"&&!this.previewed))}async removeScene(){let e=this.scene;if(!e)return;let t=e.name||e.key,n=u(e.kind==="saved"?"editor_delete_confirm":"editor_delete_all_rooms_confirm",this.hass,{name:t});await gt(n,u("common_delete",this.hass),{lang:this.hass})&&(e.kind==="saved"?this.send({type:`${P}/delete_captured_scene`,zone_id:this.zid,scene_key:e.key}):e.kind==="smart"?this.send({type:`${P}/delete_smart_scene`,zone_id:this.zid,scene_key:e.key}):e.kind==="effect"?this.send({type:`${P}/delete_custom_effect`,zone_id:this.zid,effect_key:e.key}):this.send({type:`${P}/delete_palette`,zone_id:this.zid,palette_id:e.key}))}async send(e,t=!1,n=null){if(!this.busy){this.busy=!0,this.timer!==null&&(clearTimeout(this.timer),this.timer=null),this.sync();try{let s=await this.hass.callWS(e);if(t&&this.hasLights){this.previewed&&await this.endPreview(!1);let r=n??s?.scene_key??s?.palette_id??s?.effect_key??this.scene?.key;r&&await this.start(r)}this._savedOrDeleted=!0,this.sheet?.close()}catch(s){Z(ee(s,this.hass)),this.busy=!1,this.sync()}}}async start(e){let t=(await Vr(this.zid,e,1500))?.scene_entity_id;try{t?await this.hass.callService("scene","turn_on",{},{entity_id:t}):this.selectEntityId&&await this.hass.callService(P,"activate_scene",{scene:e},{entity_id:this.selectEntityId})}catch(n){Z(ee(n,this.hass))}}};typeof customElements<"u"&&!customElements.get("scenic-zha-scene-editor")&&customElements.define("scenic-zha-scene-editor",Ot);async function bn(i,e,{scene:t=null,kind:n=null,back:s=null,mode:r=null,library:o=null,onSheet:l=null,isAlive:a=null}={}){typeof customElements<"u"&&!customElements.get("scenic-zha-scene-editor")&&customElements.define("scenic-zha-scene-editor",Ot);let c=document.createElement("scenic-zha-scene-editor");if(c.configure(i,e,t,n,s,{mode:r,library:o,onSheet:l,isAlive:a}),!await c.prepare())return null;let d=c.mode!=="new"&&c.own?Ke(u("common_delete",i),()=>{c.removeScene()},"var(--error-color, #db4437)"):null;d&&(d.style.marginRight="auto");let h=c._hasAnyOverride?Ke("",()=>{c.resetOverride()},"var(--error-color, #db4437)"):null;h&&(h.style.marginRight="auto");let p=Ke(u("common_cancel",i),async()=>{c.busy||c._isDirty()&&!await gt(u("editor_discard_confirm",i),u("common_discard",i),{lang:i})||(c._cancelledViaBtn=!0,c.sheet?.close(),c.back?.())}),m=Ke(c.saveLabel,()=>{c.save()}),f=[d,h,p,m].filter(v=>!!v),_=gn(f);c.bindFooter({buttons:f,saveBtn:m,resetBtn:h});let b=async()=>c.busy?!1:c._isDirty()?gt(u("editor_discard_confirm",i),u("common_discard",i),{lang:i}):!0,g=Le({title:c.sheetTitle,body:c,footer:_,wide:!0,beforeClose:b});return c.sheet=g,l?.(g),g.addEventListener("close",()=>{c.endPreview(!0),!c._savedOrDeleted&&!c._cancelledViaBtn&&g._dismissedByUser&&c.back?.()}),c.queuePreview(),g}var Kt=class extends G{static properties={view:{state:!0},chip:{state:!0},subChip:{state:!0},effectChip:{state:!0},searchOpen:{state:!0}};static styles=[Dt,Es,L`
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
    `];hass;room;zid;initial;rootView;query;onSheet;isAlive;libRes;scenes;paletteCategories;effectCategories;sheet;closed;lastHubKey;galleryCarousels;searchTimer;initialScrollTop;_cardCache;_galRo;_els;constructor(){super(),this.view="hub",this.chip="all",this.subChip="all",this.effectChip="all",this.searchOpen=!1,this.room={zone_id:"",name:""},this.zid="",this.initial=new Set,this.rootView="hub",this.query="",this.onSheet=null,this.isAlive=null,this.libRes=null,this.scenes=null,this.paletteCategories=[],this.effectCategories=[],this.sheet=null,this.closed=!1,this.lastHubKey="gallery",this.galleryCarousels=[],this.searchTimer=null,this.initialScrollTop=0,this._cardCache=new Map,this._galRo=null,this._els=null}configure(e,t,n={}){this.hass=e,this.room=t,this.zid=String(t.zone_id),this.initial=new Set((S.data?.zone_scenes?.[this.zid]??[]).map(s=>s.key)),this.view=n.view??"hub",this.chip=n.chip??"all",this.subChip=n.subChip??"all",this.effectChip=n.effectChip??"all",this.query=n.query??"",this.searchOpen=!!n.searchOpen||!!String(this.query).trim(),this.onSheet=n.onSheet??null,this.isAlive=n.isAlive??null,this.rootView=n.rootView||this.view,this.libRes=n.libRes??null,this.scenes=Array.isArray(this.libRes?.scenes)?this.libRes.scenes:null,this.paletteCategories=Array.isArray(this.libRes?.palette_categories)?this.libRes.palette_categories:[],this.effectCategories=Array.isArray(this.libRes?.effect_categories)?this.libRes.effect_categories:[],this.initialScrollTop=Number(n.scrollTop)||0}viewTitle(){return this.view==="gallery"?u("add_scene_gallery",this.hass):this.view==="effects"?u("add_scene_effects",this.hass):u("add_scene_title",this.hass)}onLibraryLoaded(e){this.closed||(this.libRes=e,this.scenes=Array.isArray(e?.scenes)?e.scenes:[],this._cardCache.clear(),this.paletteCategories=Array.isArray(e?.palette_categories)?e.palette_categories:[],this.effectCategories=Array.isArray(e?.effect_categories)?e.effect_categories:[],this._els&&(this.view==="gallery"?this.renderGallery():this.view==="effects"&&this.renderEffects()))}markClosed(){this.closed=!0,this.searchTimer!==null&&(clearTimeout(this.searchTimer),this.searchTimer=null),this._galRo?.disconnect()}disconnectedCallback(){super.disconnectedCallback(),this.searchTimer!==null&&(clearTimeout(this.searchTimer),this.searchTimer=null),this._galRo?.disconnect()}render(){return y`
      <div class="sheet-wrap">
        <div class="topbar">
          <button
            type="button"
            class="ic-btn back-btn"
            aria-label=${u("common_back",this.hass)}
            ?hidden=${this.view===this.rootView}
            @click=${this._onBackClick}
          >
            <ha-icon icon="mdi:arrow-left"></ha-icon>
          </button>
          <span class="spacer"></span>
          <button
            type="button"
            class="ic-btn search-btn"
            aria-label=${u("common_search",this.hass)}
            ?hidden=${this.view!=="gallery"}
            @click=${this._onSearchToggle}
          >
            <ha-icon icon="mdi:magnify"></ha-icon>
          </button>
          <button type="button" class="ic-btn close-btn" aria-label=${u("common_close",this.hass)} @click=${this._onCloseClick}>
            <ha-icon icon="mdi:close"></ha-icon>
          </button>
        </div>
        <div class="view-hub" ?hidden=${this.view!=="hub"}>
          <div class="hero">
            <h2 class="hero-title">${u("add_scene_title",this.hass)}</h2>
            <p class="hero-sub"></p>
          </div>
          <div class="hub-grid"></div>
        </div>
        <div class="view-gallery" ?hidden=${this.view!=="gallery"}>
          <div class="hero"><h2 class="hero-title">${u("add_scene_gallery",this.hass)}</h2></div>
          <div class="q">
            <input
              type="search"
              placeholder=${u("add_scene_search_placeholder",this.hass)}
              aria-label=${u("common_search",this.hass)}
              autocomplete="off"
              @input=${this._onSearchInput}
            />
          </div>
          <div class="chips gal-chips"></div>
          <div class="chips subchips gal-subchips" hidden></div>
          <div class="gal gal-content"></div>
        </div>
        <div class="view-effects" ?hidden=${this.view!=="effects"}>
          <div class="hero">
            <h2 class="hero-title">${u("add_scene_effects",this.hass)}</h2>
            <p class="hero-sub">${u("add_scene_effects_sub",this.hass)}</p>
          </div>
          <div class="chips fx-chips" hidden></div>
          <div class="gal fx-content"></div>
        </div>
      </div>
    `}firstUpdated(){let e=n=>this.renderRoot.querySelector(n),t={backBtn:e(".back-btn"),searchBtn:e(".search-btn"),closeBtn:e(".close-btn"),hubView:e(".view-hub"),hubSub:e(".view-hub .hero-sub"),hubGrid:e(".hub-grid"),galView:e(".view-gallery"),qWrap:e(".q"),input:e(".q input"),galChips:e(".gal-chips"),galSubChips:e(".gal-subchips"),galContent:e(".gal-content"),fxView:e(".view-effects"),fxChips:e(".fx-chips"),fxContent:e(".fx-content")};this._els=t,t.hubSub.textContent=u("add_scene_subtitle",this.hass,{room:this.room.name}),t.input.value=this.query,xe(t.galChips),xe(t.galSubChips),xe(t.fxChips);for(let[n,s]of[["all",u("add_scene_chip_all",this.hass)],["smart",u("add_scene_chip_24hr",this.hass)],["static",u("add_scene_chip_static",this.hass)],["dynamic",u("add_scene_chip_dynamic",this.hass)]])t.galChips.append(hi(s,()=>{this.chip=n,this.subChip="all",this.renderGallery()},{data:{chip:n}}));this._galRo=typeof ResizeObserver=="function"?new ResizeObserver(()=>this.galleryCarousels.forEach(n=>n._syncScrollNav?.())):null,this._galRo?.observe(t.galContent),this.setView(this.view),this.initialScrollTop>0&&this.parentElement&&(this.parentElement.scrollTop=this.initialScrollTop,typeof requestAnimationFrame=="function"&&requestAnimationFrame(()=>{!this.closed&&this.parentElement&&(this.parentElement.scrollTop=this.initialScrollTop)}))}_onBackClick=()=>{this.setView("hub",{moveFocus:!0})};_onCloseClick=()=>{this.sheet?.close()};_onSearchToggle=()=>{if(!this._els)return;let{qWrap:e,input:t,searchBtn:n}=this._els;if(e.hidden)this.searchOpen=!0,t.value.trim()?this.renderGallery():(e.hidden=!1,n.setAttribute("aria-pressed","true")),t.focus();else{let s=!!t.value.trim();this.searchOpen=!1,t.value="",this.searchTimer!==null&&(clearTimeout(this.searchTimer),this.searchTimer=null),s?this.renderGallery():(e.hidden=!0,n.setAttribute("aria-pressed","false"))}};_onSearchInput=()=>{this.searchTimer!==null&&clearTimeout(this.searchTimer),this.searchTimer=setTimeout(()=>{this.searchTimer=null,this.renderGallery()},120)};_buildSceneByKey(){let e=new Map;for(let t of[...this.scenes||[],...S.data?.zone_scenes?.[this.zid]||[]])t?.key&&e.set(t.key,t);return e}_openNewEditor(e,t){let n={rootView:this.rootView,...t,onSheet:this.onSheet,isAlive:this.isAlive};this.sheet?.close(),bn(this.hass,this.room,{kind:e,mode:"new",library:this.libRes,onSheet:this.onSheet,isAlive:this.isAlive,back:()=>yn(this.hass,this.room,n)})}_makeHubCard(e,t,n){let s=w("button",{type:"button",className:"hub-card"},t,w("span",{textContent:e}));return s.addEventListener("click",n),s}renderHub(){if(!this._els)return;let e=Cr("div"),t=w("span",{className:"fx-badge"},F("mdi:shimmer")),n=this._makeHubCard(u("add_scene_gallery",this.hass),e,()=>this.setView("gallery",{moveFocus:!0}));n.dataset.hub="gallery";let s=this._makeHubCard(u("add_scene_effects",this.hass),t,()=>this.setView("effects",{moveFocus:!0}));s.dataset.hub="effects",this._els.hubGrid.replaceChildren(n,s,this._makeHubCard(u("add_scene_new_dynamic",this.hass),F("mdi:animation-outline"),()=>this._openNewEditor("dynamic",{view:"hub",rootView:this.rootView,libRes:this.libRes})),this._makeHubCard(u("add_scene_new_static",this.hass),F("mdi:pencil"),()=>this._openNewEditor("static",{view:"hub",rootView:this.rootView,libRes:this.libRes})),this._makeHubCard(u("add_scene_new_effect",this.hass),F("mdi:auto-fix"),()=>this._openNewEditor("effect",{view:"hub",rootView:this.rootView,libRes:this.libRes})),this._makeHubCard(u("add_scene_new_24hr",this.hass),F("mdi:sun-clock"),()=>this._openNewEditor("smart",{view:"hub",rootView:this.rootView,libRes:this.libRes})),this._makeHubCard(u("add_scene_save_current",this.hass),F("mdi:camera-outline"),()=>this._openNewEditor("saved",{view:"hub",rootView:this.rootView,libRes:this.libRes})))}_currentBackState(){return{view:this.view,rootView:this.rootView,chip:this.chip,subChip:this.subChip,effectChip:this.effectChip,query:this._els?.input.value??this.query,searchOpen:this.searchOpen,libRes:this.libRes,scrollTop:this.parentElement?.scrollTop||0}}_makeSceneCard(e,{showPresets:t=!1,sceneByKey:n=null}={}){let s=w("button",{type:"button",className:"row"});s.dataset.key=e.key;let r=$e(e),o=Ct(e);if(r){s.innerHTML='<span class="card-scrim"></span><span class="lbl"></span>';let a={className:"sw-img",alt:""};J.has(r)||(a.loading="lazy",a.decoding="async");let c=w("img",a);s.classList.add("has-photo"),c.addEventListener("load",()=>J.add(r),{once:!0}),c.addEventListener("error",()=>{if(c.remove(),s.classList.remove("has-photo"),!s.querySelector(".card-med")){let d=F(o);d.className="card-ic",s.insertBefore(w("span",{className:"card-med"},d),s.querySelector(".lbl"))}},{once:!0}),c.src=r,s.prepend(c)}else if(s.innerHTML='<span class="card-scrim"></span><span class="card-med"><ha-icon class="card-ic"></ha-icon></span><span class="lbl"></span>',s.querySelector(".card-ic")?.setAttribute("icon",o),e.kind==="smart"&&n){let a=Tr(e,n);if(a.length>=2){s.classList.add("has-strips");let c=w("span",{className:"smart-strips"},...a.map(d=>{let h=w("span");return h.style.background=`${Ce(d.colours,{bri:d.bri})["--wash"]}, var(--ha-card-background, var(--card-background-color, #fff))`,h}));s.prepend(c)}}e.kind==="smart"&&s.append(w("span",{className:"badge-24h",textContent:u("add_scene_badge_24h",this.hass)})),t&&e.kind==="effect"&&Array.isArray(e.presets)&&e.presets.length>1&&s.append(w("span",{className:"fx-dots"},...e.presets.slice(0,4).map(a=>{let c=w("span",{className:"fx-dot"});return c.style.background=`rgb(${ns(a).join(", ")})`,c})));let l=s.querySelector(".lbl");l&&(l.textContent=e.name||e.key);for(let[a,c]of Object.entries(Ce(Te(e),{raw:e.kind==="effect",bri:Et(e)})))s.style.setProperty(a,c);return s.addEventListener("click",()=>{let a={...this._currentBackState(),onSheet:this.onSheet,isAlive:this.isAlive};this.sheet?.close(),bn(this.hass,this.room,{scene:e,mode:"add",library:this.libRes,onSheet:this.onSheet,isAlive:this.isAlive,back:()=>yn(this.hass,this.room,a)})}),s}_getSceneCard(e,t={},n=null){let s=`${e.key}:${t.showPresets?1:0}`,r=s;if(n){let l=0;for(;n.has(r);)r=`${s}#${++l}`;n.add(r)}let o=this._cardCache.get(r);return o||(o=this._makeSceneCard(e,t),this._cardCache.set(r,o)),o}_subChipLabel(e,t){return e==="all"?u("common_all",this.hass):e==="__custom__"?u("common_custom",this.hass):t}_sectionTitle(e,t){return e==="smart"||e==="all_day"?u("lib_all_day_scenes",this.hass):e==="custom_smart"?u("lib_custom_24hr",this.hass):e==="defaults"?u("lib_defaults",this.hass):e==="custom_static"?u("lib_custom_static",this.hass):e==="custom_dynamic"||e==="custom"||e==="__custom__"?u("common_custom",this.hass):e==="__other__"?u("add_scene_effects",this.hass):t}renderGallery(){if(!this._els)return;let{input:e,qWrap:t,searchBtn:n,galSubChips:s,galChips:r,galContent:o}=this._els,l=e.value.trim().toLowerCase();t.hidden=!(this.searchOpen||l),n.setAttribute("aria-pressed",String(!t.hidden));let a=this.scenes?us(this.scenes,this.initial).filter(_=>_.kind!=="effect"):[],c=this.scenes?this._buildSceneByKey():null,d=hs(this.chip,a,this.paletteCategories);this.subChip!=="all"&&!d.some(([_])=>_===this.subChip)&&(this.subChip="all"),s.hidden=this.chip!=="dynamic"||d.length<=1,s.replaceChildren(...d.map(([_,b])=>hi(this._subChipLabel(_,b),()=>{this.subChip=_,this.renderGallery()},{pressed:_===this.subChip,data:{subchip:_}}))),r.querySelectorAll(".chip").forEach(_=>{_.setAttribute("aria-pressed",String(_.dataset.chip===this.chip))});let h=new Set;if(!!l||this.chip==="dynamic"&&this.subChip!=="all"){this.galleryCarousels=[];let _=a.filter(b=>(this.chip==="all"||lt(b)===this.chip)&&xr(b,this.chip,this.subChip)&&Sr(b,l));if(!this.scenes){o.replaceChildren();return}if(!_.length){o.replaceChildren(w("div",{className:"empty",textContent:u("add_scene_no_matching_scenes",this.hass)}));return}o.replaceChildren(w("div",{className:"grid-2"},..._.map(b=>this._getSceneCard(b,{sceneByKey:c},h))));return}let m=kr(a,this.paletteCategories,{chip:this.chip});if(!this.scenes){this.galleryCarousels=[],o.replaceChildren();return}if(!m.length){this.galleryCarousels=[],o.replaceChildren(w("div",{className:"empty",textContent:u("add_scene_no_matching_scenes",this.hass)}));return}let f=[];o.replaceChildren(...m.map(_=>{let b=_.scenes.map(E=>this._getSceneCard(E,{sceneByKey:c},h)),{wrap:g,strip:v}=ws(this._sectionTitle(_.key,_.title),b,{carousel:_.carousel,lang:this.hass});return v&&f.push(v),g})),this.galleryCarousels=f,f.length&&typeof requestAnimationFrame=="function"&&requestAnimationFrame(()=>f.forEach(_=>_._syncScrollNav?.()))}renderEffects(){if(!this._els)return;let{fxChips:e,fxContent:t}=this._els,n=this.scenes?us(this.scenes,this.initial).filter(d=>d.kind==="effect"):[],s=hs("effect",n,this.paletteCategories,this.effectCategories);this.effectChip!=="all"&&!s.some(([d])=>d===this.effectChip)&&(this.effectChip="all"),e.hidden=s.length<=1,e.replaceChildren(...s.map(([d,h])=>hi(this._subChipLabel(d,h),()=>{this.effectChip=d,this.renderEffects()},{pressed:d===this.effectChip,data:{fxchip:d}})));let r=Er(n,this.effectCategories),o=this.effectChip==="all"?r:r.filter(d=>d.key===this.effectChip),l=new Set,a=[];if(this.scenes&&!o.length)a.push(w("div",{className:"empty",textContent:u(n.length?"add_scene_no_matching_effects":"add_scene_all_effects_in_room",this.hass)}));else for(let d of o){let h=d.scenes.map(p=>this._getSceneCard(p,{showPresets:!0},l));a.push(ws(this._sectionTitle(d.key,d.title),h,{lang:this.hass}).wrap)}let c=this._makeHubCard(u("add_scene_new_effect",this.hass),F("mdi:auto-fix"),()=>this._openNewEditor("effect",{view:"effects",rootView:this.rootView,effectChip:this.effectChip,libRes:this.libRes,scrollTop:this.parentElement?.scrollTop||0}));c.classList.add("wide-btn"),a.push(w("div",{className:"fx-new"},c)),t.replaceChildren(...a)}setView(e,{moveFocus:t=!1}={}){if(this.view=e,(e==="gallery"||e==="effects")&&(this.lastHubKey=e),this.sheet?.setWide?.(e!=="hub"),this.sheet?._dialog?.setAttribute("aria-label",this.viewTitle()),!this._els)return;let{backBtn:n,searchBtn:s,hubView:r,galView:o,fxView:l,hubGrid:a,closeBtn:c}=this._els;n.hidden=e===this.rootView,s.hidden=e!=="gallery",r.hidden=e!=="hub",o.hidden=e!=="gallery",l.hidden=e!=="effects",this.parentElement&&(this.parentElement.scrollTop=0),e==="hub"?this.renderHub():e==="gallery"?this.renderGallery():this.renderEffects(),t&&(e==="hub"?(a.querySelector(`[data-hub="${this.lastHubKey}"]`)||c).focus():(n.hidden?c:n).focus())}};typeof customElements<"u"&&!customElements.get("scenic-zha-add-scene")&&customElements.define("scenic-zha-add-scene",Kt);function yn(i,e,t={}){typeof customElements<"u"&&!customElements.get("scenic-zha-add-scene")&&customElements.define("scenic-zha-add-scene",Kt);let n=document.createElement("scenic-zha-add-scene");n.configure(i,e,t);let s=Le({title:"",label:n.viewTitle(),body:n,footer:null,wide:n.view!=="hub"});return n.sheet=s,s.addEventListener("close",()=>n.markClosed()),n.libRes||i.callWS({type:`${P}/library`,zone_id:n.zid}).then(r=>n.onLibraryLoaded(r),r=>{n.closed||Z(ee(r,i))}),t.onSheet?.(s),s}/**
 * @license
 * Copyright 2021 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var _t=ye(class extends me{constructor(){super(...arguments),this.key=x}render(i,e){return this.key=i,e}update(i,[e,t]){return e!==this.key&&(Mt(i),this.key=e),t}});/**
 * @license
 * Copyright 2017 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var vn=(i,e)=>{let t=i._$AN;if(t===void 0)return!1;for(let n of t)n._$AO?.(e,!1),vn(n,e);return!0},bi=i=>{let e,t;do{if((e=i._$AM)===void 0)break;t=e._$AN,t.delete(i),i=e}while(t?.size===0)},eo=i=>{for(let e;e=i._$AM;i=e){let t=e._$AN;if(t===void 0)e._$AN=t=new Set;else if(t.has(i))break;t.add(i),La(e)}};function Aa(i){this._$AN!==void 0?(bi(this),this._$AM=i,eo(this)):this._$AM=i}function Ma(i,e=!1,t=0){let n=this._$AH,s=this._$AN;if(s!==void 0&&s.size!==0)if(e)if(Array.isArray(n))for(let r=t;r<n.length;r++)vn(n[r],!1),bi(n[r]);else n!=null&&(vn(n,!1),bi(n));else vn(this,i)}var La=i=>{i.type==ce.CHILD&&(i._$AP??=Ma,i._$AQ??=Aa)},yi=class extends me{constructor(){super(...arguments),this._$AN=void 0}_$AT(e,t,n){super._$AT(e,t,n),eo(this),this.isConnected=e._$AU}_$AO(e,t=!0){e!==this.isConnected&&(this.isConnected=e,e?this.reconnected?.():this.disconnected?.()),t&&(vn(this,e),bi(this))}setValue(e){if(Qn(this._$Ct))this._$Ct._$AI(e,this);else{let t=[...this._$Ct._$AH];t[this._$Ci]=e,this._$Ct._$AI(t,this,0)}}disconnected(){}reconnected(){}};/**
 * @license
 * Copyright 2020 Google LLC
 * SPDX-License-Identifier: BSD-3-Clause
 */var $s=new WeakMap,ne=ye(class extends yi{render(i){return x}update(i,[e]){let t=e!==this.G;return t&&this.rt(void 0),(t||this.lt!==this.ct)&&(this.G=e,this.ht=i.options?.host,this.rt(this.ct=i.element)),x}rt(i){if(this.G!==void 0)if(this.isConnected||(i=void 0),typeof this.G=="function"){let e=this.ht??globalThis,t=$s.get(e);t===void 0&&(t=new WeakMap,$s.set(e,t)),t.get(this.G)!==void 0&&this.G.call(this.ht,void 0),t.set(this.G,i),i!==void 0&&this.G.call(this.ht,i)}else this.G.value=i}get lt(){return typeof this.G=="function"?$s.get(this.ht??globalThis)?.get(this.G):this.G?.value}disconnected(){this.lt===this.ct&&this.rt(void 0)}reconnected(){this.rt(this.ct)}});var ue=class extends G{static properties={_config:{state:!0}};_hass;_seen;_watchIds;constructor(){super(),this._config=null,this._hass=null,this._seen=null,this._watchIds=null}setConfig(e){this._validate(e),this._config=e,this._seen=null,this._watchIds=null,this.requestUpdate()}get hass(){return this._hass}set hass(e){let t=this._hass;if(this._hass=e,this._onHass(e,t),!this._config||!e)return;let n=this._watchIds=this._watchIds??this._watching();(mn(this,e,n)||e.language!==t?.language||e.locale?.language!==t?.locale?.language)&&this.requestUpdate("hass",t)}_validate(e){}_watching(){return[]}_onHass(e,t){}getGridOptions(){return{columns:"full",rows:"auto"}}getCardSize(){return 1}refreshShared(){this.requestUpdate()}};var Ut=4,Rs=800;function Ft(i,e){let t=Math.max(1,Math.min(100,Math.round(i)));return t<=1&&e?2:Math.max(e?2:3,Math.min(255,Math.round(t*255/100)))}function no(i,e){let t=new Map;if(!i.length)return t;let n=Math.max(1,Math.min(100,Math.round(e)));if(n<=1){for(let p of i)t.set(p.id,p.minBri);return t}if(n>=100){for(let p of i)t.set(p.id,255);return t}let s=i.map(({id:p,baseBri:m,minBri:f})=>({id:p,minBri:f,base:Math.max(f,Math.min(255,Number.isFinite(m)?m:f)),pinned:null})),r=s.reduce((p,m)=>p+m.minBri,0),o=s.length*255,l=s.reduce((p,m)=>p+m.base,0),a=Math.max(r,Math.min(o,s.length*n*255/100)),c=a>=l,d=a,h=l;for(let p=0;p<=s.length;p++){let m=0,f=0,_=[];for(let g of s)g.pinned!=null?m+=g.pinned:(f+=g.base,_.push(g));if(d=a-m,h=f,!_.length||f<=0)break;let b=!1;for(let g of _){let v=d*g.base/h;c&&v>=255?(g.pinned=255,b=!0):!c&&v<=g.minBri&&(g.pinned=g.minBri,b=!0)}if(!b)break}for(let p of s){let m=p.pinned!=null?p.pinned:h>0?d*p.base/h:p.minBri;t.set(p.id,Math.max(p.minBri,Math.min(255,Math.round(m))))}return t}function As(i,{house:e=!1,lang:t="en"}={}){if(i?.unavailable)return i.unresponsive?u("state_not_responding",t):u("state_unavailable",t);let n=i?.offlineCount??0,s=i?.useGroupCounts&&n>0?u("state_n_offline",t,{n}):null;if(!i?.shownOn)return[e&&i?.useGroupCounts?u("state_all_lights_off",t):u("state_off",t),s].filter(Boolean).join(" · ");let r=i.dragged!=null?i.dragged:i.pct,o=i.onCount??0,l=i.availCount??0;return[[e&&i.useGroupCounts&&!i.scene?o>0&&l>0?u("state_n_of_total_on",t,{n:o,total:l}):u("state_on",t):i.scene?.name||null,r?`${r}%`:null].filter(Boolean).join(" · ")||u("state_on",t),s].filter(Boolean).join(" · ")}function xi(i,e){let t=i.member_meta;return t&&Object.prototype.hasOwnProperty.call(t,e)?!!t[e]?.signify:!!i.has_signify}function vi(i,e,t){let n=i.member_meta;if(n&&Object.prototype.hasOwnProperty.call(n,e)&&!n[e]?.dimmable)return!1;if(t?.state==="on")return typeof t.attributes?.brightness=="number";let s=t?.attributes?.supported_color_modes;return!(Array.isArray(s)&&s.length&&s.every(r=>r==="onoff"))}function Ms(i,e,t){return xi(i,e)?2:Math.min(3,Math.max(1,Math.round(Number.isFinite(t)?t:3)))}function io(i,e,t,n=dn){let s=t?.[i],r=e?e.map(b=>{let g=t?.[b],v=Q(g),E=!v&&n(b,g);return{id:b,state:g,unavailable:v,unresponsive:E,offline:v||E}}):[],o=r.map(b=>b.state).filter(b=>!!b),l=e!==null&&o.length>0,a=l?r.filter(b=>!b.offline).map(b=>b.state).filter(b=>!!b):[],c=l?r.filter(b=>b.offline):[],d=Q(s),h=!d&&!l&&n(i,s),p=l?a.filter(b=>b.state==="on"):!d&&!h&&s?.state==="on"&&s?[s]:[],m=l?a.length===0||d:d||h,f=l?m&&!d&&c.length>0&&c.every(b=>b.unresponsive):h,_=!m&&(l?p.length>0:s?.state==="on");return{entityState:s,memberStates:o,availableMembers:a,useGroupCounts:l,onMembers:p,unavailable:m,unresponsive:f,offlineCount:l?c.length:m?1:0,totalCount:l?r.length:1,actualOn:_}}function Pa(i,e,t,n){if(!i||i.selectState!==t||i.baseline.size!==e.length||!e.every(({id:r})=>i.baseline.has(r)))return!1;let s=n-i.at<=5e3;for(let{id:r,bri:o}of e){let l=i.sent.get(r);if(l!==void 0&&Math.abs(o-l)<=Ut)continue;let a=i.prior.get(r)||[];if(!(!i.reported.has(r)&&s&&a.some(c=>Math.abs(o-c)<=Ut)))return!1}return!0}function to(i,e){let t=new Map;for(let n of i){let s=e.get(n);if(s===void 0)continue;let r=t.get(s);r||(r=[],t.set(s,r)),r.push(n)}return[...t.entries()].map(([n,s])=>({brightness:n,entityIds:s}))}function so(i,e,t,n={}){let s=Math.max(1,Math.min(100,Math.round(t))),r=Array.isArray(i.member_entities)&&i.member_entities.length?i.member_entities:null,o=n.isOffline??Ae,l=n.now??Date.now();if(!r){if(o(i.entity,e?.[i.entity]))return{kind:"noop"};let m=Ft(s,!!i.has_signify);return{kind:"single",clampedPct:s,entityId:i.entity,brightness:m,watch:[i.entity],watchTargets:new Map([[i.entity,m]]),propBase:null}}let a=r.filter(m=>!o(m,e?.[m]));if(!a.length)return{kind:"noop"};let c=[];for(let m of r){let f=e?.[m];!o(m,f)&&f?.state==="on"&&vi(i,m,f)&&typeof f.attributes?.brightness=="number"&&c.push({id:m,bri:f.attributes.brightness})}let d=i.select_entity_id?e?.[i.select_entity_id]?.state??null:null;if(!n.pending&&c.length>0){let f=Pa(n.propBase,c,d,l)?n.propBase??null:null,_=f?f.baseline:new Map(c.map(({id:H,bri:D})=>[H,D])),b=f?f.minBris:new Map(c.map(({id:H,bri:D})=>[H,Ms(i,H,D)])),g=c.map(({id:H})=>({id:H,baseBri:_.get(H)??b.get(H)??3,minBri:b.get(H)??3})),v=no(g,s),E=(H,D)=>{let k=v.get(H);return D!==k?!1:f?f.reported.has(H)||f.sent.get(H)===k:!0},C=new Map(c.map(({id:H,bri:D})=>{let k=f?.sent.get(H),R=f?[...f.prior.get(H)||[],...k!==void 0?[k]:[],D]:[D];return[H,[...new Set(R)]]})),$=new Set(c.filter(({id:H,bri:D})=>E(H,D)).map(({id:H})=>H)),A={baseline:_,minBris:b,sent:v,prior:C,reported:$,selectState:d,at:l},z=c.filter(({id:H,bri:D})=>!E(H,D));if(!z.length)return{kind:"noop",propBase:A};let T=new Set(v.values());if(c.length===a.length&&T.size===1){let H=[...T][0];return{kind:"single",clampedPct:s,entityId:i.entity,brightness:H,watch:[i.entity],watchTargets:new Map([[i.entity,H]]),propBase:A}}let O=z.map(({id:H})=>H);return{kind:"grouped",clampedPct:s,ids:O,targets:v,groups:to(O,v),propBase:A}}let h=a.filter(m=>vi(i,m,e?.[m]));if(h.length===a.length||!h.length){let m=Ft(s,!!i.has_signify),f=h.length?new Map([[i.entity,m]]):new Map;return{kind:"single",clampedPct:s,entityId:i.entity,brightness:m,watch:[i.entity],watchTargets:f,propBase:null}}let p=new Map(h.map(m=>[m,Ft(s,xi(i,m))]));return{kind:"grouped",clampedPct:s,ids:h,targets:p,groups:to(h,p),propBase:null}}var lo=["candle","sparkle","glisten"],co=["candle","fire","glisten","sparkle","underwater","cosmos","sunbeam","enchant","prism","opal"],Si={candle:{name:"Candle",icon:pe.candle},fire:{name:"Fireplace",icon:pe.fire},glisten:{name:"Glisten",icon:pe.glisten},sparkle:{name:"Sparkle",icon:pe.sparkle},underwater:{name:"Underwater",icon:pe.underwater},cosmos:{name:"Cosmos",icon:pe.cosmos},sunbeam:{name:"Sunbeam",icon:pe.sunbeam},enchant:{name:"Enchant",icon:pe.enchant},prism:{name:"Prism",icon:pe.prism},opal:{name:"Opal",icon:pe.opal}},Ha=["hs","xy","rgb","rgbw","rgbww"],uo=[[1e3,"Ember"],[1500,"Candle"],[2e3,"Warm"],[2700,"Soft"],[3500,"Neutral"],[4500,"Bright"],[6500,"Daylight"],[12e3,"Sky"],[2e4,"Ice"]],ho=[{name:"Red",hs:[0,96]},{name:"Coral",hs:[16,85]},{name:"Amber",hs:[38,92]},{name:"Mint",hs:[152,72]},{name:"Cyan",hs:[188,86]},{name:"Azure",hs:[220,88]},{name:"Violet",hs:[272,82]},{name:"Magenta",hs:[318,84]}],ro={candle:"effect_candle",fire:"effect_fire",glisten:"effect_glisten",sparkle:"effect_sparkle",underwater:"effect_underwater",cosmos:"effect_cosmos",sunbeam:"effect_sunbeam",enchant:"effect_enchant",prism:"effect_prism",opal:"effect_opal"},oo={1e3:"kelvin_1000",1500:"kelvin_1500",2e3:"kelvin_2000",2700:"kelvin_2700",3500:"kelvin_3500",4500:"kelvin_4500",6500:"kelvin_6500",12e3:"kelvin_12000",2e4:"kelvin_20000"},ao={Red:"swatch_red",Coral:"swatch_coral",Amber:"swatch_amber",Mint:"swatch_mint",Cyan:"swatch_cyan",Azure:"swatch_azure",Violet:"swatch_violet",Magenta:"swatch_magenta"};function Ls(i,e="en"){let t=Object.prototype.hasOwnProperty.call(ro,i)?ro[i]:void 0;return t?u(t,e):Si[i]?.name||i}function Ps(i,e="en"){let t=Object.prototype.hasOwnProperty.call(oo,i)?oo[i]:void 0;return t?u(t,e):uo.find(([n])=>n===i)?.[1]??`${i} K`}function po(i,e="en"){let t=typeof i=="string"?i:i.name,n=Object.prototype.hasOwnProperty.call(ao,t)?ao[t]:void 0;return n?u(n,e):t}function mo(i,e,t){let n=Number(i)||0,s=Number(e)||0,r=Number(t)||0,o=Math.hypot(n,s),l=r>0?Math.min(1,o/r)*100:0;return{h:o>0?(Math.atan2(s,n)*180/Math.PI+360)%360:0,s:l}}function fo(i,e){let t=((Number(i)||0)%360+360)%360*(Math.PI/180),n=Math.max(0,Math.min(1,(Number(e)||0)/100));return{xPct:50+n*50*Math.cos(t),yPct:50+n*50*Math.sin(t)}}function wi(i,e=se,t=re){let n=Math.max(We,Math.min(ot,Number(e)||se)),s=Math.max(We,Math.min(ot,Number(t)||re));if(s<=n)return Math.round(n);let r=Math.max(0,Math.min(1,Number(i)||0)),o=1e6/n,l=1e6/s,a=o+r*(l-o);return Math.max(Math.round(n),Math.min(Math.round(s),Math.round(1e6/a)))}function Wt(i,e=se,t=re){let n=Math.max(We,Math.min(ot,Number(e)||se)),s=Math.max(We,Math.min(ot,Number(t)||re));if(s<=n)return 0;let r=Math.max(n,Math.min(s,Number(i)||n)),o=1e6/n,l=1e6/s,a=1e6/r;return Math.max(0,Math.min(1,(o-a)/(o-l)))}function go(i,e,t,n=se,s=re){let r=Number(i)||0,o=Number(e)||0,l=Number(t)||0,a=Math.hypot(r,o),c=l>0&&a>l?l/a:1,d=r*c,h=o*c,p=l>0?Math.max(0,Math.min(1,(h+l)/(2*l))):0;return{kelvin:wi(p,n,s),xPct:l>0?50+d/l*50:50,yPct:l>0?50+h/l*50:50}}function ki(i,e,t){let n=e?.attributes,s=Array.isArray(n?.supported_color_modes)?n.supported_color_modes:[],r=i?.kind!=="on_off"&&!(s.length>0&&s.every(f=>f==="onoff")),o=i?.kind==="dynamic"||i?.kind==="color",l,a;s.length?(l=s.some(f=>Ha.includes(f)),a=s.includes("color_temp")):(l=o,a=i?.kind==="color_temp"||o&&t?.ct_min_kelvin!=null&&t?.ct_max_kelvin!=null);let c=f=>{let _=Number(f);return Number.isFinite(_)&&_>0?Math.max(We,Math.min(ot,Math.round(_))):null},d=c(n?.min_color_temp_kelvin)??c(t?.ct_min_kelvin)??se,h=c(n?.max_color_temp_kelvin)??c(t?.ct_max_kelvin)??re;d>h&&([d,h]=[h,d]);let p=!!i?.hue_effects&&(l||a),m=p?l?[...co]:[...lo]:[];return{dimmable:r,hasColor:l,hasCt:a,ctMin:d,ctMax:h,hasEffects:p,effectKeys:m}}function _o(i,e,{activeEffect:t=null,hasScenes:n=!1}={}){return t&&e?.state==="on"&&i?.hasEffects?"effects":e?.attributes?.color_mode==="color_temp"&&i?.hasCt?"temp":i?.hasColor?"color":i?.hasCt?"temp":i?.hasEffects?"effects":n?"scenes":null}function bo(i=se,e=re,t="en"){let n=Number(i)||se,s=Number(e)||re;return uo.filter(([r])=>r>=n&&r<=s).map(([r])=>({kelvin:r,label:Ps(r,t)}))}function xn(i,{onExpire:e=null,holdMs:t=1200,throttleMs:n=150}={}){let s=null,r=null,o={dragging:!1,value:null,input(l,{drag:a=!0}={}){a&&(o.dragging=!0),o.value=l,r!==null&&(clearTimeout(r),r=null),s===null&&(s=setTimeout(()=>{s=null,o.value!=null&&i(o.value)},n))},commit(l,{hold:a=t>0}={}){s!==null&&(clearTimeout(s),s=null),o.dragging=!1,o.value=l,i(l),r!==null&&(clearTimeout(r),r=null),r=a?setTimeout(()=>{r=null,o.value=null,e?.()},t):null,a||(o.value=null)},cancelThrottle(){s!==null&&(clearTimeout(s),s=null)},cancel(){s!==null&&(clearTimeout(s),s=null),r!==null&&(clearTimeout(r),r=null),o.dragging=!1,o.value=null}};return o}function yo(i){let e=i.lang??"en",t=Math.round(i.hs.h),n=Math.round(i.hs.s);return y`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-color"
      aria-labelledby="lp-tab-color"
      tabindex="0"
      ?hidden=${i.hidden}
      ?inert=${i.inert}
    >
      <div class="lp-wheel-wrap">
        <div
          class="lp-wheel"
          tabindex=${i.unavailable?-1:0}
          role="slider"
          aria-label=${u("picker_colour_wheel",e)}
          aria-valuemin="0"
          aria-valuemax="360"
          aria-valuenow=${String(t)}
          aria-valuetext=${u("picker_hue_sat_valuetext",e,{hue:t,sat:n})}
          aria-disabled=${i.unavailable?"true":"false"}
          @pointerdown=${i.onWheelPointerDown}
          @pointermove=${i.onWheelPointerMove}
          @pointerup=${i.onWheelPointerUp}
          @pointercancel=${i.onWheelPointerCancel}
          @keydown=${i.onWheelKeyDown}
        >
          <span
            class="lp-thumb"
            style=${j({left:`${i.thumbLeftPct}%`,top:`${i.thumbTopPct}%`,background:`rgb(${i.thumbRgb.join(", ")})`})}
          ></span>
        </div>
        <div class="lp-swatches">
          ${ho.map(s=>{let r=he(s.hs[0],s.hs[1]/100,255),o=po(s,e);return y`
              <button
                type="button"
                class="lp-sw"
                title=${o}
                aria-label=${o}
                ?disabled=${i.unavailable}
                style=${`background: rgb(${r.join(", ")})`}
                @click=${()=>i.onSwatchClick(s)}
              ></button>
            `})}
        </div>
      </div>
    </div>
  `}function vo(i){let e=i.lang??"en";return y`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-temp"
      aria-labelledby="lp-tab-temp"
      tabindex="0"
      ?hidden=${i.hidden}
      ?inert=${i.inert}
    >
      <div class="lp-temp-wrap">
        <div
          class="lp-ct-disc"
          tabindex=${i.unavailable?-1:0}
          role="slider"
          aria-label=${u("picker_colour_temp",e)}
          aria-valuemin=${String(i.ctMin)}
          aria-valuemax=${String(i.ctMax)}
          aria-valuenow=${String(i.kelvin)}
          aria-valuetext=${`${i.kelvin} K`}
          aria-disabled=${String(i.unavailable)}
          style=${j({"--ct-grad":i.ctGrad})}
          @pointerdown=${i.onDiscPointerDown}
          @pointermove=${i.onDiscPointerMove}
          @pointerup=${i.onDiscPointerUp}
          @pointercancel=${i.onDiscPointerCancel}
          @keydown=${i.onDiscKeyDown}
        >
          <span
            class="lp-thumb"
            style=${j({left:`${i.thumbLeftPct}%`,top:`${i.thumbTopPct}%`,background:`rgb(${i.thumbRgb.join(", ")})`})}
          ></span>
        </div>
        <div class="lp-k-val">${i.kelvin} K</div>
        <div class="lp-k-chips">
          ${i.chips.map(t=>{let n=q(t.kelvin)||[255,220,180],s=i.shownOn&&Math.abs(t.kelvin-i.kelvin)<=60,r=i.lang!==void 0?Ps(t.kelvin,e):t.label;return y`
              <button
                type="button"
                class="lp-k-chip"
                data-kelvin=${String(t.kelvin)}
                ?disabled=${i.unavailable}
                aria-pressed=${String(s)}
                @click=${()=>i.onChipClick(t.kelvin)}
              >
                <span class="lp-k-dot" style=${`background: rgb(${n.join(", ")})`}></span>
                <span>${r}</span>
                <span class="lp-k-num">${t.kelvin} K</span>
              </button>
            `})}
        </div>
      </div>
    </div>
  `}function xo(i){let e=i.lang??"en",t=!!i.chosenBase,n=oe-1,s=n>0?Math.max(0,Math.min(1,(i.spdStep-1)/n)):0,r=Math.round(s*n);return y`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-effects"
      aria-labelledby="lp-tab-effects"
      tabindex="0"
      ?hidden=${i.hidden}
      ?inert=${i.inert}
    >
      <div class="lp-fx-grid">
        ${i.effectButtons.map(o=>{let l=!!(o.imgUrl&&!o.imgFailed);return y`
            <button
              type="button"
              class=${l?"lp-fx-btn has-img":"lp-fx-btn"}
              data-base=${o.base}
              ?disabled=${i.unavailable}
              aria-pressed=${String(o.active)}
              @click=${()=>i.onSelectEffect(o.base)}
            >
              ${l&&o.imgUrl?y`
                    <span class="lp-fx-thumb">
                      <img
                        class=${o.imgReady?"lp-fx-img ready":"lp-fx-img"}
                        alt=""
                        width="26"
                        height="26"
                        src=${o.imgUrl}
                        loading=${o.imgReady?x:"lazy"}
                        decoding=${o.imgReady?x:"async"}
                        @load=${a=>i.onImgLoad(o.imgUrl,a)}
                        @error=${()=>i.onImgError(o.imgUrl)}
                      />
                    </span>
                  `:x}
              <ha-icon icon=${o.icon} ?hidden=${l}></ha-icon>
              <span>${o.name}</span>
            </button>
          `})}
      </div>
      <div class="lp-fx-ctl" ?hidden=${!t}>
        ${t&&i.presets.length?y`
              <div class="lp-fx-presets">
                ${i.presets.map(o=>{let l=Yn(o,i.draft,{hasColor:i.hasColor,base:i.draft?.base});return y`
                    <button
                      type="button"
                      class="chip"
                      ?disabled=${i.unavailable}
                      aria-pressed=${String(!!l)}
                      @click=${()=>i.onSelectPreset(o)}
                    >
                      ${o.chip_name||o.name||u("common_default",e)}
                    </button>
                  `})}
              </div>
            `:x}
        ${t?y`
              <label class="lp-fx-row">
                <span class="lp-fx-lbl">${u("picker_speed",e)}</span>
                <span
                  class="rng stepped"
                  style=${`--frac: ${s}`}
                  data-empty=${String(n<=0||s<=0)}
                  data-full=${String(n>0&&s>=1)}
                  data-disabled=${String(!!i.unavailable)}
                >
                  <span class="rng-track" aria-hidden="true">
                    <span class="rng-fill"></span>
                    <span class="rng-ticks">
                      ${Array.from({length:oe},(o,l)=>y`
                        <span
                          class="rng-tick"
                          style=${`left: ${l/n*100}%`}
                          data-step=${String(l+1)}
                          data-passed=${String(l<r)}
                          data-current=${String(l===r)}
                        ></span>
                      `)}
                    </span>
                  </span>
                  <input
                    type="range"
                    min="1"
                    max=${String(oe)}
                    step="1"
                    value=${String(i.spdStep)}
                    .value=${U(String(i.spdStep))}
                    aria-label=${u("picker_effect_speed",e)}
                    aria-valuetext=${`${i.spdStep} / ${oe}`}
                    ?disabled=${i.unavailable}
                    @input=${o=>{let l=Number(o.currentTarget.value);i.onSpeedInput(l)}}
                    @change=${o=>{let l=Number(o.currentTarget.value);i.onSpeedChange(l)}}
                  />
                </span>
                <span class="lp-pct">${i.spdStep} / ${oe}</span>
              </label>
            `:x}
        ${t&&i.activeBase?y`
              <button
                type="button"
                class="lp-fx-stop"
                ?disabled=${i.unavailable}
                @click=${i.onStopEffect}
              >
                ${u("picker_stop_effect",e)}
              </button>
            `:x}
      </div>
    </div>
  `}function So(i){let e=i.lang??"en";return y`
    <div
      class="lp-panel"
      role="tabpanel"
      id="lp-panel-scenes"
      aria-labelledby="lp-tab-scenes"
      tabindex="0"
      ?hidden=${i.hidden}
      ?inert=${i.inert}
    >
      <div class="lp-scenes" aria-label=${u("picker_own_scenes",e)} aria-disabled=${String(i.unavailable)}>
        ${i.tiles}
      </div>
    </div>
  `}var Ba=[["color","picker_tab_color","mdi:palette"],["temp","picker_tab_temp","mdi:white-balance-sunny"],["effects","picker_tab_effects","mdi:shimmer"],["scenes","picker_tab_scenes","mdi:palette-swatch-outline"]];function wo(i,e,t,{host:n=null}={}){let s=typeof customElements<"u"&&customElements.get("scenic-zha-light-picker")?document.createElement("scenic-zha-light-picker"):new Sn;return s.configure(i,e??null,t??null,{host:n}),s.open(),s}var Sn=class extends G{static styles=[be,Nt,Dt,gi,L`
      :host {
        display: block;
      }
      .lp {
        --tt-card: var(--ha-card-background, var(--card-background-color, #fff));
        --tt-groove: inset 0 1px 2px rgba(0, 0, 0, 0.14);
        --light-rgb: ${we(V.join(", "))};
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
    `];static properties={hass:{attribute:!1},zone:{attribute:!1},lamp:{attribute:!1},host:{attribute:!1},_tab:{state:!0},_pinging:{state:!0},_libraryLoaded:{state:!0},_syncRev:{state:!0}};zid;entityId;sheet;_closed;_wheelPointer;_ctPointer;_ctX;_briCtl;_hsCtl;_ctCtl;_fxSpeedCtl;_cmdSeq;_clearingEffect;_libraryLoading;_presetsByBase;_basesByKey;_selectedEffectBase;_pendingEffect;_fxDraft;_fxSpeedTouched;_sceneTiles;_scenesSig;_caps;_failedEffectImages;constructor(e,t,n,{host:s=null}={}){super(),this.hass=null,this.zone=null,this.lamp=null,this.host=null,this._tab=null,this._pinging=!1,this._libraryLoaded=!1,this._syncRev=0,this.zid="",this.entityId="",this.sheet=null,this._closed=!1,this._wheelPointer=null,this._ctPointer=null,this._ctX=null;let r=()=>this._sync();this._briCtl=xn(o=>this._sendBrightness(o),{onExpire:r}),this._hsCtl=xn(o=>this._sendLightCommand({hs_color:[Math.round(o.h*10)/10,Math.round(o.s*10)/10]}),{onExpire:r}),this._ctCtl=xn(o=>this._sendLightCommand({color_temp_kelvin:o}),{onExpire:()=>{this._ctX=null,this._sync()}}),this._fxSpeedCtl=xn(o=>this._sendEffect(o),{holdMs:0}),this._cmdSeq=0,this._clearingEffect=null,this._libraryLoading=!1,this._presetsByBase=new Map,this._basesByKey=new Map,this._selectedEffectBase=null,this._pendingEffect=null,this._fxDraft=null,this._fxSpeedTouched=!1,this._sceneTiles=[],this._scenesSig=null,this._caps=null,this._failedEffectImages=new Set,(e!==void 0||t!==void 0||n!==void 0)&&this.configure(e??null,t??null,n??null,{host:s})}configure(e,t,n,{host:s=null}={}){this.hass=e,this.zone=t,this.zid=String(t?.zone_id??""),this.lamp=n,this.entityId=n?.entity_id||"",this.host=s}_entityState(){return this.hass?.states?.[this.entityId]||null}_lampName(){return this.lamp?.name||this._entityState()?.attributes?.friendly_name||this.entityId}_zoneScenes(){let e=S.data?.zone_scenes?.[this.zid]??this.zone?.scenes;return Array.isArray(e)?e:[]}_activeEffect(){let e=S.data?.lamp_effects?.[this.entityId];return typeof e=="string"&&e?e:null}_effectBaseName(e){return e in Si?Ls(e,this.hass):this._basesByKey.get(e)?.name||Ls(e,this.hass)}_effectBaseIcon(e){let t=this._basesByKey.get(e);return(t?Ct(t):null)||Si[e]?.icon||"mdi:shimmer"}_effectBaseImage(e){return $e(this._basesByKey.get(e))||$e(this._zoneScenes().find(t=>t.kind==="effect"&&t.key===e))||null}_currentBrightnessPct(){if(this._briCtl.value!=null)return this._briCtl.value;let e=this._entityState();return e?.state==="on"&&typeof e.attributes?.brightness=="number"?Math.max(1,Math.min(100,Math.round(e.attributes.brightness/255*100))):null}_liveRgb(e,t){if(this._hsCtl.value)return he(this._hsCtl.value.h,this._hsCtl.value.s/100,255);if(this._ctCtl.value!=null)return Ee(q(this._ctCtl.value)||V);if(!t)return[...V];let n=Ve(e);if(n)return Ee(n);let s=mt(this.entityId);return s?On(s,e,[]).rgb:[...V]}open(){let e=this._entityState();this._caps=ki(this.lamp,e,this.zone);let t=this._activeEffect();this._tab=_o(this._caps,e,{activeEffect:t,hasScenes:this._zoneScenes().length>0}),t&&(this._selectedEffectBase=t,this._fxDraft=this._draftFromPreset(t,this._basesByKey.get(t))),this.sheet=Le({title:"",label:this._lampName(),body:this,footer:null,wide:!1}),this.sheet.addEventListener("close",()=>this._cleanup(),{once:!0}),Ie.add(this),this.hass&&_e(this.hass,this),!this._closed&&(this._sync(),this._tab==="effects"&&this._ensureLibrary())}_cancelPendingTimers(){this._briCtl.cancel(),this._hsCtl.cancel(),this._ctCtl.cancel(),this._fxSpeedCtl.cancel(),this._clearPendingEffect(),this._wheelPointer=null,this._ctPointer=null,this._ctX=null}_cleanup(){this._closed=!0,Ie.delete(this),Xe(this),this._cancelPendingTimers(),this._sceneTiles=[],this.sheet=null}disconnectedCallback(){super.disconnectedCallback(),this._closed||this._cleanup()}setHass(e){if(!(this._closed||!e||this.hass===e)){this.hass=e;for(let t of this._sceneTiles)t.hass=e;this._sync()}}refreshShared(){this._sharedChanged()}_sharedChanged(){if(!this._closed){if(I){let e=ve(I,{zone_id:this.zid}),t=e&&(e.lamps||[]).find(n=>n.entity_id===this.entityId);if(!e||!t){this.sheet?.close();return}this.zone=e,this.lamp=t}for(let e of this._sceneTiles)e.refreshShared?.();this._sync()}}async _ensureLibrary(){if(!(this._libraryLoaded||this._libraryLoading||!this.hass)){this._libraryLoading=!0;try{let e=await this.hass.callWS({type:`${P}/library`,zone_id:this.zid});if(this._closed)return;let{basesByKey:t,presetsByBase:n}=qn(e?.scenes);if(this._basesByKey=t,this._presetsByBase=n,Rt(t.values()),this._libraryLoaded=!0,this._fxDraft&&!this._fxDraft.fromLibrary){let s=this._fxDraft.base,r=this._effectPresets(s)[0]||this._basesByKey.get(s);if(r){let o=this._fxDraft.speed,l=this._draftFromPreset(s,r);(this._fxSpeedCtl.dragging||this._fxSpeedTouched)&&(l.speed=o),this._fxDraft=l}}this._sync()}catch{}finally{this._libraryLoading=!1}}}_isOffline(){return Ae(this.entityId,this._entityState())}async _pingLamp(){if(!(this._closed||!this.hass||this._pinging)){this._pinging=!0,this._sync();try{let e=await this.hass.callWS({type:`${P}/ping_lamp`,entity_id:this.entityId});if(this._closed)return;e?.reachable?Dr(this.entityId):(de(this.hass,this.entityId,{report:!1}),Z(u("picker_still_not_responding",this.hass,{name:this._lampName()})))}catch(e){this._closed||Z(ee(e))}finally{this._pinging=!1,this._closed||this._sync()}}}async _exitEffectIfActive(e=!1){if(!e&&!this._activeEffect())return!0;if(!this.hass)return!1;let t=this.hass;return this._clearingEffect||(this._clearingEffect=Promise.resolve(t.callWS({type:`${P}/set_lamp_effect`,zone_id:this.zid,entity_id:this.entityId,base:null})).then(()=>(S.data?.lamp_effects&&delete S.data.lamp_effects[this.entityId],!0),n=>(Z(ee(n)),ge(n)&&de(t,this.entityId,{report:!1}),!1)).finally(()=>{this._clearingEffect=null})),this._clearingEffect}async _sendLightCommand(e){if(this._closed||!this.hass||this._isOffline())return;this._fxSpeedCtl.cancel();let t=++this._cmdSeq,n=!!this._pendingEffect?.base;if(this._clearPendingEffect(),!(!await this._exitEffectIfActive(n)||t!==this._cmdSeq||this._closed||!this.hass))try{await this.hass.callService("light","turn_on",e,{entity_id:this.entityId})}catch(r){Z(ee(r)),ge(r)&&de(this.hass,this.entityId)}}_sendBrightness(e){if(this._closed||!this.hass||this._isOffline())return;let t=this.hass,n=Ft(e,!!this.lamp?.signify);te(t.callService("light","turn_on",{brightness:n},{entity_id:this.entityId}),s=>{ge(s)&&de(t,this.entityId)})}_clearPendingEffect(){this._pendingEffect?.timer!=null&&clearTimeout(this._pendingEffect.timer),this._pendingEffect=null}_effectiveEffect(e,t=!1){let n=e||null;if(t)return null;if(this._pendingEffect)if(n===this._pendingEffect.base)this._clearPendingEffect();else return this._pendingEffect.base;return n}_dispatchEffect(e,t){if(!this.hass)return;let n=this.hass,s=++this._cmdSeq;this._clearPendingEffect(),this._pendingEffect={base:t,seq:s,timer:null};let r=Promise.resolve(n.callWS(e)).then(()=>{if(this._pendingEffect?.seq!==s||this._closed)return;let o=setTimeout(()=>{this._pendingEffect?.seq===s&&(this._pendingEffect=null,this._closed||this._sync())},1200);o?.unref?.(),this._pendingEffect.timer=o});te(r,o=>{let l=this._pendingEffect?.seq===s;l&&this._clearPendingEffect(),ge(o)&&de(n,this.entityId,{report:!1}),l&&!this._closed&&this._sync()})}_sendEffect(e){if(this._closed||!this.hass||!e?.base||this._isOffline())return;let t=this._currentBrightnessPct();this._dispatchEffect({type:`${P}/set_lamp_effect`,zone_id:this.zid,entity_id:this.entityId,base:e.base,speed:e.speed,...t?{brightness:t}:{},...Xn(e)},e.base)}_stopEffect(){this._closed||!this.hass||this._isOffline()||(this._fxSpeedCtl.cancel(),this._dispatchEffect({type:`${P}/set_lamp_effect`,zone_id:this.zid,entity_id:this.entityId,base:null},null),this._sync())}_effectPresets(e){return Zn(this._presetsByBase.get(e),e,!!this._caps?.hasColor)}_draftFromPreset(e,t){let n=this._caps||{hasColor:!0,hasCt:!0,ctMin:se,ctMax:re},s=ct(this._basesByKey.get(e)||t),r=ze(t),o=!!r,l=r?Math.max(n.ctMin,Math.min(n.ctMax,Math.round(r.kelvin))):void 0,a=t?.xy_colors?.[0],c=!o&&n.hasColor&&Array.isArray(a)&&a.length===2?[a[0],a[1]]:null,d=!o&&n.hasColor&&!c&&t?ke(t):[],h=Array.isArray(d[0])&&d[0].length>=3?[d[0][0],d[0][1],d[0][2]]:null,p=(this._fxSpeedTouched||this._fxSpeedCtl.dragging)&&typeof this._fxDraft?.speed=="number"&&this._fxDraft.base===e?this._fxDraft.speed:s.def;return{base:e,speed:p,white:o,kelvin:l,xy:c,rgb:h,fromLibrary:!!t}}_selectTab(e){this._tab!==e&&(this._tab=e,e==="effects"&&this._ensureLibrary(),this._sync())}_sync(){this._closed||(this._syncRev+=1)}_onHeaderToggle=()=>{let e=this._entityState();if(!this.hass||this._isOffline())return;let t=this.hass;++this._cmdSeq,this._cancelPendingTimers();let n=e?.state==="on"?"turn_off":"turn_on";te(t.callService("light",n,{},{entity_id:this.entityId}),s=>{ge(s)&&de(t,this.entityId)}),this._sync()};_onSettingsClick=()=>{let e=(this.host?.isConnected?this.host:null)||document.querySelector("home-assistant"),t=this.entityId;this.sheet?.close(),e?.dispatchEvent(new CustomEvent("hass-more-info",{bubbles:!0,composed:!0,detail:{entityId:t}}))};_onCloseClick=()=>{this.sheet?.close()};_onBriInput=e=>{let t=e.currentTarget,n=Math.max(1,Math.min(100,Math.round(Number(t.value)||1)));this._briCtl.input(n),this._sync()};_onBriChange=e=>{let t=e.currentTarget,n=Math.max(1,Math.min(100,Math.round(Number(t.value)||1)));this._briCtl.commit(n),this._sync()};_currentHs(e=this._entityState()){let t=this._hsCtl.value;if(t)return t;let n=e?.attributes,s=n?.color_mode==="xy"?Ve(e):null;if(s){let[o,l]=le(s);return{h:o,s:l*100}}if(Array.isArray(n?.hs_color)&&n.hs_color.length>=2)return{h:Number(n.hs_color[0])||0,s:Number(n.hs_color[1])||0};let r=Ve(e);if(r){let[o,l]=le(r);return{h:o,s:l*100}}return{h:35,s:60}}_onTabKeyDown=e=>{if(e.key!=="ArrowLeft"&&e.key!=="ArrowRight"&&e.key!=="Home"&&e.key!=="End")return;let n=[...e.currentTarget.querySelectorAll('[role="tab"]:not([hidden])')],s=n.indexOf(e.target);if(s<0||n.length<2)return;e.preventDefault();let r;e.key==="Home"?r=0:e.key==="End"?r=n.length-1:r=(s+(e.key==="ArrowRight"?1:-1)+n.length)%n.length;let o=n[r];o.focus(),o.click()};_pickWheel(e,t,n=!1){let s=e.getBoundingClientRect(),r=s.width/2;if(!(r>0))return;let o=mo(t.clientX-(s.left+r),t.clientY-(s.top+r),r);n?this._hsCtl.commit(o):this._hsCtl.input(o,{drag:!1}),this._sync()}_onWheelPointerDown=e=>{if(e.button!==0||this._isOffline())return;e.preventDefault();let t=e.currentTarget;this._wheelPointer=e.pointerId;try{t.setPointerCapture(e.pointerId)}catch{}this._pickWheel(t,e,!1)};_onWheelPointerMove=e=>{this._wheelPointer===e.pointerId&&this._pickWheel(e.currentTarget,e,!1)};_onWheelPointerEnd=e=>{this._wheelPointer===e.pointerId&&(this._wheelPointer=null,e.type==="pointerup"?this._pickWheel(e.currentTarget,e,!0):(this._hsCtl.cancel(),this._sync()))};_onWheelKeyDown=e=>{if(this._isOffline())return;let t=this._currentHs(),n=e.shiftKey?2:10,s=l=>(l%360+360)%360,r=l=>Math.max(0,Math.min(100,l)),o;if(e.key==="ArrowLeft")o={h:s(t.h-n),s:t.s};else if(e.key==="ArrowRight")o={h:s(t.h+n),s:t.s};else if(e.key==="ArrowUp")o={h:t.h,s:r(t.s+10)};else if(e.key==="ArrowDown")o={h:t.h,s:r(t.s-10)};else if(e.key==="Home")o={h:t.h,s:0};else if(e.key==="End")o={h:t.h,s:100};else return;e.preventDefault(),this._hsCtl.commit(o),this._sync()};_onSwatchClick=e=>{this._isOffline()||(this._hsCtl.commit({h:e.hs[0],s:e.hs[1]}),this._sync())};_pickCt(e,t,n=!1){let s=this._caps;if(!s)return;let r=e.getBoundingClientRect(),o=r.width/2;if(!(o>0))return;let{kelvin:l,xPct:a}=go(t.clientX-(r.left+o),t.clientY-(r.top+o),o,s.ctMin,s.ctMax);this._ctX=a,n?this._ctCtl.commit(l):this._ctCtl.input(l),this._sync()}_onDiscPointerDown=e=>{if(e.button!==0||this._isOffline())return;e.preventDefault();let t=e.currentTarget;this._ctPointer=e.pointerId;try{t.setPointerCapture(e.pointerId)}catch{}this._pickCt(t,e,!1)};_onDiscPointerMove=e=>{this._ctPointer===e.pointerId&&this._pickCt(e.currentTarget,e,!1)};_onDiscPointerEnd=e=>{this._ctPointer===e.pointerId&&(this._ctPointer=null,e.type==="pointerup"?this._pickCt(e.currentTarget,e,!0):(this._ctCtl.cancel(),this._sync()))};_onDiscKeyDown=e=>{if(this._isOffline()||!this._caps)return;let t=this._ctCtl.value??this._entityState()?.attributes?.color_temp_kelvin??2700,n;if(e.key==="ArrowUp"||e.key==="ArrowLeft")n=Wt(t,this._caps.ctMin,this._caps.ctMax)-.02;else if(e.key==="ArrowDown"||e.key==="ArrowRight")n=Wt(t,this._caps.ctMin,this._caps.ctMax)+.02;else if(e.key==="PageUp")n=Wt(t,this._caps.ctMin,this._caps.ctMax)-.1;else if(e.key==="PageDown")n=Wt(t,this._caps.ctMin,this._caps.ctMax)+.1;else if(e.key==="Home")n=0;else if(e.key==="End")n=1;else return;e.preventDefault(),this._ctX=null,this._ctCtl.commit(wi(n,this._caps.ctMin,this._caps.ctMax)),this._sync()};_onCtChipClick=e=>{this._isOffline()||(this._ctX=null,this._ctCtl.commit(e),this._sync())};_onSelectEffect=e=>{if(this._isOffline())return;this._fxSpeedCtl.cancel(),this._selectedEffectBase=e,this._fxSpeedTouched=!1;let t=this._effectPresets(e);this._fxDraft=this._draftFromPreset(e,t[0]||this._basesByKey.get(e)),this._sendEffect(this._fxDraft),this._sync()};_onEffectImgLoad=e=>{J.has(e)||(J.add(e),this._sync())};_onEffectImgError=e=>{this._failedEffectImages.has(e)||(this._failedEffectImages.add(e),this._sync())};_onSelectPreset=e=>{if(this._isOffline())return;let t=this._fxDraft?.base||this._selectedEffectBase;t&&(this._fxSpeedCtl.cancel(),this._fxDraft=this._draftFromPreset(t,e),this._sendEffect(this._fxDraft),this._sync())};_onEffectSpeedInput=e=>{if(!this._fxDraft)return;let t=ct(this._basesByKey.get(this._fxDraft.base));this._fxSpeedTouched=!0,this._fxDraft.speed=an(e,t),this._fxSpeedCtl.input(this._fxDraft),this._sync()};_onEffectSpeedChange=e=>{if(!this._fxDraft)return;let t=ct(this._basesByKey.get(this._fxDraft.base));this._fxSpeedTouched=!0,this._fxDraft.speed=an(e,t),this._fxSpeedCtl.commit(this._fxDraft,{hold:!1}),this._sync()};_onStopEffect=()=>{this._stopEffect()};_syncSceneTiles(e){let t=S.data?.layouts?.[this.zid],{order:n}=Wn(e.map(c=>c.key),t),s=new Map(e.map(c=>[c.key,c])),r=n.map(c=>s.get(c)).filter(c=>!!c),o=!this.zone?.umbrella&&(this.zone?.lamps?.length??0)===1,l=o?{kind:"room"}:{kind:"lamp",entity_id:this.entityId},a=JSON.stringify([l,r]);if(a!==this._scenesSig){this._scenesSig=a;let c=new Map(this._sceneTiles.map(d=>[d.scene?.key??d._sceneKey,d]));this._sceneTiles=r.map(d=>{let h={type:"custom:scenic-zha-scene-tile",zone_id:this.zid,scene:d,select_entity_id:this.zone?.select_entity_id||null,room_light:this.zone?.light_entity_id||null,...o?{member_entities:[this.entityId]}:{},dynamic_switch:this.zone?.dynamic_switch_entity_id||null,target:l},p=c.get(d.key)||document.createElement("scenic-zha-scene-tile");return p._sceneKey=d.key,p.setConfig(h),this.hass&&(p.hass=this.hass),p})}return this._sceneTiles}willUpdate(e){if(this._closed||!this.entityId)return;let t=this._entityState(),n=this._caps=ki(this.lamp,t,this.zone),s=this._zoneScenes(),r=[];n.hasColor&&r.push("color"),n.hasCt&&r.push("temp"),n.hasEffects&&r.push("effects"),s.length>0&&r.push("scenes"),(!this._tab||!r.includes(this._tab))&&(this._tab=r[0]||null,this._tab==="effects"&&this._ensureLibrary()),this._tab==="scenes"&&this._syncSceneTiles(s)}updated(e){if(this._tab==="effects"){let t=this.renderRoot.querySelectorAll("img.lp-fx-img:not(.ready)"),n=!1;for(let s of t){let r=s.getAttribute("src");r&&s.complete&&s.naturalWidth>0&&(J.add(r),n=!0)}n&&this._sync()}}render(){if(this._closed||!this.entityId)return x;let e=this._entityState(),t=this._caps=this._caps||ki(this.lamp,e,this.zone),n=this._zoneScenes(),s=Q(e),r=!s&&dn(this.entityId,e),o=s||r,l=e?.state==="on",a=!o&&(l||this._briCtl.dragging||this._wheelPointer!=null||this._ctPointer!=null||this._ctCtl.dragging),c=a?this._activeEffect():null,d=this._effectiveEffect(c,o),h=this._liveRgb(e,a),p=this._lampName(),m=e?.attributes?.icon||(o?r?"mdi:lightbulb-alert-outline":"mdi:lightbulb-off-outline":a?"mdi:lightbulb":"mdi:lightbulb-outline"),f=this._currentBrightnessPct(),_;if(o)_=r?u("state_not_responding",this.hass):u("state_unavailable",this.hass);else if(!a)_=u("state_off",this.hass);else{let K=t.dimmable&&f?`${f}%`:null,Y=null;if(d)Y=this._effectBaseName(d);else{let Rn=mt(this.entityId),qt=!this.zone?.umbrella&&(this.zone?.lamps?.length??0)===1?Ye(this.hass,this.zid,this.zone?.select_entity_id,this.zone?.scenes):null;Rn?.name?Y=Rn.name:qt?.name?Y=qt.name:this._ctCtl.value!=null?Y=`${this._ctCtl.value} K`:e?.attributes?.color_mode==="color_temp"&&typeof e.attributes?.color_temp_kelvin=="number"&&(Y=`${Math.round(e.attributes.color_temp_kelvin)} K`)}_=[K,Y].filter(Boolean).join(" · ")||u("state_on",this.hass)}let b=a?f??100:0,g=[];t.hasColor&&g.push("color"),t.hasCt&&g.push("temp"),t.hasEffects&&g.push("effects"),n.length>0&&g.push("scenes");let v=this._tab&&g.includes(this._tab)?this._tab:g[0]||null,E=this._currentHs(e),C=fo(E.h,E.s),$=he(E.h,E.s/100,255),A=this._ctCtl.value??e?.attributes?.color_temp_kelvin??2700,z=Math.max(t.ctMin,Math.min(t.ctMax,Math.round(Number(A)||2700))),T=[];for(let K=0;K<=8;K++){let Y=wi(K/8,t.ctMin,t.ctMax);T.push(`rgb(${(q(Y)||V).join(", ")}) ${Math.round(K/8*100)}%`)}let O=`linear-gradient(180deg, ${T.join(", ")})`,H=Wt(z,t.ctMin,t.ctMax)*100,D=Math.sqrt(Math.max(0,2500-(H-50)**2)),k=Math.max(50-D,Math.min(50+D,this._ctX??50)),R=q(z)||V,M=bo(t.ctMin,t.ctMax,this.hass),B=this._effectiveEffect(c,o);if(B&&!this._fxSpeedCtl.dragging&&(!this._fxDraft||this._fxDraft.base!==B)){this._selectedEffectBase=B,this._fxSpeedTouched=!1;let K=this._effectPresets(B);this._fxDraft=this._draftFromPreset(B,K[0]||this._basesByKey.get(B))}let N=B||this._selectedEffectBase,W=N&&t.effectKeys.includes(N)?N:null;if(W&&(!this._fxDraft||this._fxDraft.base!==W)){let K=this._effectPresets(W);this._fxDraft=this._draftFromPreset(W,K[0]||this._basesByKey.get(W))}let Vt=W?this._effectPresets(W):[],et=W?ct(this._basesByKey.get(W)):{min:0,max:1,def:.5},jt=this._fxDraft?on(this._fxDraft.speed,et):1,Fi=t.effectKeys.map(K=>{let Y=this._effectBaseImage(K);return{base:K,name:this._effectBaseName(K),icon:this._effectBaseIcon(K),imgUrl:Y,imgFailed:!!(Y&&this._failedEffectImages.has(Y)),imgReady:!!(Y&&J.has(Y)),active:B===K}}),Tn=["lp",a?"on":"",o?"unavailable":""].filter(Boolean).join(" "),$n={"--light-rgb":h.join(", "),"--bulb-ink":Be(h)},Gt=u("picker_entity_settings",this.hass),Ks=u("common_close",this.hass);return y`
      <div class=${Tn} style=${j($n)}>
        <div class="lp-head">
          <button
            type="button"
            class="badge light lp-ic"
            ?disabled=${o}
            aria-pressed=${String(a)}
            aria-label=${u("state_toggle_name",this.hass,{name:p})}
            @click=${this._onHeaderToggle}
          >
            <ha-icon icon=${m}></ha-icon>
          </button>
          <div class="lp-titles">
            <div class="lp-name">${p}</div>
            <div class="lp-sub">${_}</div>
          </div>
          <button
            type="button"
            class="lp-act"
            title=${Gt}
            aria-label=${Gt}
            @click=${this._onSettingsClick}
          >
            <ha-icon icon="mdi:cog"></ha-icon>
          </button>
          <button
            type="button"
            class="lp-act"
            title=${Ks}
            aria-label=${Ks}
            @click=${this._onCloseClick}
          >
            <ha-icon icon="mdi:close"></ha-icon>
          </button>
        </div>

        <div class="lp-offline" ?hidden=${!o}>
          <ha-icon icon="mdi:alert-circle-outline"></ha-icon>
          <span class="lp-offline-msg">
            ${r?u("picker_not_responding_msg",this.hass):u("picker_offline_msg",this.hass)}
          </span>
          <button
            type="button"
            class="lp-retry"
            ?disabled=${this._pinging}
            @click=${()=>{this._pingLamp()}}
          >
            ${this._pinging?u("picker_checking",this.hass):u("picker_retry",this.hass)}
          </button>
        </div>

        <div class="lp-bar" ?hidden=${!t.dimmable}>
          <input
            type="range"
            class="lp-bri"
            min="1"
            max="100"
            step="1"
            ?disabled=${o}
            aria-label=${u("state_brightness_of_name",this.hass,{name:p})}
            aria-valuetext=${o?"—":a?`${b}%`:u("state_off",this.hass)}
            value=${this._briCtl.dragging?x:String(b||1)}
            .value=${this._briCtl.dragging?x:U(String(b||1))}
            style=${`--pct: ${b}%`}
            @input=${this._onBriInput}
            @change=${this._onBriChange}
          />
          <span class="lp-pct">${o?"—":a?`${b}%`:u("state_off",this.hass)}</span>
        </div>

        <div
          class="lp-tabs"
          role="tablist"
          ?hidden=${g.length<2}
          @keydown=${this._onTabKeyDown}
        >
          ${Ba.map(([K,Y,Rn])=>{let Fs=g.includes(K),qt=K===v;return y`
              <button
                type="button"
                class="lp-tab"
                role="tab"
                id=${`lp-tab-${K}`}
                aria-controls=${`lp-panel-${K}`}
                tabindex=${qt?0:-1}
                ?hidden=${!Fs}
                aria-selected=${String(qt)}
                @click=${()=>this._selectTab(K)}
              >
                <ha-icon icon=${Rn}></ha-icon>
                <span>${u(Y,this.hass)}</span>
              </button>
            `})}
        </div>

        ${yo({hidden:v!=="color",inert:o,unavailable:o,hs:E,thumbLeftPct:C.xPct,thumbTopPct:C.yPct,thumbRgb:$,lang:this.hass,onWheelPointerDown:this._onWheelPointerDown,onWheelPointerMove:this._onWheelPointerMove,onWheelPointerUp:this._onWheelPointerEnd,onWheelPointerCancel:this._onWheelPointerEnd,onWheelKeyDown:this._onWheelKeyDown,onSwatchClick:this._onSwatchClick})}

        ${vo({hidden:v!=="temp",inert:o,unavailable:o,ctMin:t.ctMin,ctMax:t.ctMax,kelvin:z,ctGrad:O,thumbLeftPct:k,thumbTopPct:H,thumbRgb:R,shownOn:a,chips:M,lang:this.hass,onDiscPointerDown:this._onDiscPointerDown,onDiscPointerMove:this._onDiscPointerMove,onDiscPointerUp:this._onDiscPointerEnd,onDiscPointerCancel:this._onDiscPointerEnd,onDiscKeyDown:this._onDiscKeyDown,onChipClick:this._onCtChipClick})}

        ${xo({hidden:v!=="effects",inert:o,unavailable:o,effectButtons:Fi,chosenBase:W,activeBase:B,presets:Vt,draft:this._fxDraft,hasColor:!!t.hasColor,spdStep:jt,lang:this.hass,onSelectEffect:this._onSelectEffect,onImgLoad:this._onEffectImgLoad,onImgError:this._onEffectImgError,onSelectPreset:this._onSelectPreset,onSpeedInput:this._onEffectSpeedInput,onSpeedChange:this._onEffectSpeedChange,onStopEffect:this._onStopEffect})}

        ${So({hidden:v!=="scenes",inert:o,unavailable:o,tiles:this._sceneTiles,lang:this.hass})}
      </div>
    `}};function Ue(i){if(typeof i!="string")return"";let e=i.indexOf(".");return e>0?i.slice(0,e):""}var ko={wake_up:"mdi:weather-sunset-up",evening_lights:"mdi:weather-sunset",bedtime:"mdi:weather-night",nightlight:"mdi:weather-night",coming_home:"mdi:home-import-outline",leaving_home:"mdi:home-export-outline",away:"mdi:shield-home-outline"},bt=["mon","tue","wed","thu","fri","sat","sun"],Eo={mon:"routine_day_mon",tue:"routine_day_tue",wed:"routine_day_wed",thu:"routine_day_thu",fri:"routine_day_fri",sat:"routine_day_sat",sun:"routine_day_sun"},za=["routine_month_jan","routine_month_feb","routine_month_mar","routine_month_apr","routine_month_may","routine_month_jun","routine_month_jul","routine_month_aug","routine_month_sep","routine_month_oct","routine_month_nov","routine_month_dec"],Co=new Map;function Ti(i,e,t=null){let n=e?.attributes?.icon;if(typeof n=="string"&&n.trim())return n.trim();if(t?.kind&&ko[t.kind])return ko[t.kind];let s=`${i||""} ${e?.attributes?.friendly_name||""}`.toLowerCase();return s.includes("wake")?"mdi:weather-sunset-up":s.includes("evening")||s.includes("sunset")?"mdi:weather-sunset":s.includes("night")||s.includes("bed")?"mdi:weather-night":s.includes("coming")||s.includes("arriv")?"mdi:home-import-outline":s.includes("leav")?"mdi:home-export-outline":s.includes("away")?"mdi:shield-home-outline":s.includes("dial")?"mdi:knob":s.includes("dimmer")||s.includes("switch")?"mdi:light-switch":Ue(i)==="script"?"mdi:script-text-outline":"mdi:robot-outline"}function Hs(i,e,t=[]){let n=[...new Set((Array.isArray(e)?e:[]).filter(l=>typeof l=="string"&&!!l))];if(!n.length)return[];let s=[...new Set([...Array.isArray(i)?i:[],...Array.isArray(t)?t:[],...n])],r=new Set(n),o=0;return s.map(l=>r.has(l)?n[o++]:l)}function wn(i,e=null){let t=typeof i=="string"?i.match(/^(\d{2}):(\d{2})$/):null;if(!t)return"";let n=Number(t[1]),s=Number(t[2]);if(n>23||s>59)return"";let r=e?.locale?.language||void 0,o=e?.locale?.time_format||"",l=o==="12"?!0:o==="24"?!1:void 0,a=`${r||""}|${o}`;try{let c=Co.get(a);if(!c){let d={hour:l===!1?"2-digit":"numeric",minute:"2-digit",timeZone:"UTC"};l!==void 0&&(d.hour12=l),c=new Intl.DateTimeFormat(r,d),Co.set(a,c)}return c.format(new Date(Date.UTC(2026,0,1,n,s,0)))}catch{return`${t[1]}:${t[2]}`}}function kn(i,e,t="en"){let n=i==="sunrise"?u("routine_sunrise",t):u("routine_sunset",t),s=Math.round((Number(e)||0)/60);if(!s)return n;let r=s<0?"−":"+",o=Math.abs(s),l=Math.floor(o/60),a=o%60,c=l&&a?u("routine_dur_hm",t,{h:l,m:a}):l?u("routine_dur_h",t,{h:l}):u("routine_dur_m",t,{m:a});return`${n} ${r}${c}`}function Ci(i,e="en"){let t=o=>u(Eo[o],e),n=new Set((Array.isArray(i)?i:[]).filter(o=>!!Eo[o])),s=bt.map((o,l)=>n.has(o)?l:-1).filter(o=>o>=0);if(!s.length)return u("routine_no_days",e);if(s.length===7)return u("routine_every_day",e);if(s.length===5&&s.every((o,l)=>o===l))return u("routine_weekdays",e);if(s.length===2&&s[0]===5&&s[1]===6)return u("routine_weekends",e);if(s.length>=3){let o=[];for(let c=0;c<7;c++)n.has(bt[c])||o.push(c);let l=-1,a=!0;for(let c=0;c<o.length;c++)(o[(c+1)%o.length]-o[c]+7)%7!==1&&(l!==-1&&(a=!1),l=c);if(o.length===1||a){let d=((o.length===1?o[0]:o[l])+1)%7,h=(d+s.length-1)%7;return`${t(bt[d])}–${t(bt[h])}`}}let r=[];for(let o=0;o<s.length;){let l=o;for(;l+1<s.length&&s[l+1]===s[l]+1;)l++;if(l-o>=2)r.push(`${t(bt[s[o]])}–${t(bt[s[l]])}`);else for(let a=o;a<=l;a++)r.push(t(bt[s[a]]));o=l+1}return r.join(", ")}function $i(i){if(!i||typeof i!="object")return[];let e=[];if("time"in i&&i.time?.helper&&e.push(i.time.helper),"offset_sec"in i&&typeof i.offset_sec=="object"&&i.offset_sec?.helper&&e.push(i.offset_sec.helper),"stop_time"in i&&i.stop_time?.helper&&e.push(i.stop_time.helper),"auto_off"in i&&i.auto_off?.helper&&e.push(i.auto_off.helper),"auto_off_minutes"in i&&i.auto_off_minutes?.helper&&e.push(i.auto_off_minutes.helper),"triggers"in i&&Array.isArray(i.triggers))for(let t of i.triggers)t.kind==="time"&&t.helper&&e.push(t.helper);return[...new Set(e)]}function Bs(i){if(typeof i!="string")return"";let e=i.match(/(?:^|[\sT])(\d{2}:\d{2})(?::\d{2})?/);return e?e[1]:""}function zs(i){if(typeof i!="string")return"";let e=i.match(/^(\d{4}-\d{2}-\d{2})/);return e?e[1]:""}function $o(){let i=new Date;return`${i.getFullYear()}-${String(i.getMonth()+1).padStart(2,"0")}-${String(i.getDate()).padStart(2,"0")}`}function Ro(i,e="en"){let t=new Date(i||NaN);if(Number.isNaN(t.getTime()))return u("routine_never",e);let n=Date.now()-t.getTime();if(n>=0&&n<6e4)return u("routine_just_now",e);if(n>=0&&n<36e5)return u("routine_mins_ago",e,{n:Math.floor(n/6e4)});let s=String(t.getHours()).padStart(2,"0"),r=String(t.getMinutes()).padStart(2,"0");return n>=0&&n<864e5?`${s}:${r}`:`${u(za[t.getMonth()],e)} ${t.getDate()}`}function Ri(i){let e=i?.state;return e!=null&&e!==""&&e!=="unknown"&&e!=="unavailable"&&Number.isFinite(Number(e))?Number(e):null}function Ei(i,e){if(!i)return"";if(i.helper){let t=Bs(e[i.helper]?.state);if(t)return t}return i.value||""}function Da(i,e){if(i?.helper){let t=e[i.helper]?.state;if(t==="on")return!0;if(t==="off")return!1}return!!i?.value}function To(i,e){if(i?.helper){let t=Ri(e[i.helper]);if(t!=null)return-Math.max(0,t)*60}return Number(i?.value)||0}function Ai(i,{hass:e=null,zoneId:t=null,lang:n}={}){let s=i?.summary;if(!s||typeof s!="object")return"";let r=n!==void 0?n:e,o=e?.states??{},l=t==null?null:String(t);if(s.kind==="wake_up"){let a=wn(Ei(s.time,o),e),c=Ci(s.weekdays,r);return a?`${a} · ${c}`:c}if(s.kind==="bedtime")return[wn(Ei(s.time,o),e),Ci(s.weekdays,r)].filter(Boolean).join(" · ");if(s.kind==="nightlight"){let a=s.scene?.label?l!=null&&s.scene.by_zone?.[l]||s.scene.label:u("routine_nightlight",r);if(!Da(s.auto_off,o))return a;let d=s.auto_off_minutes?.helper?Ri(o[s.auto_off_minutes.helper]):null,h=Math.max(0,Math.round(d??(Number(s.auto_off_minutes?.value)||0)));return h>0?u("routine_nightlight_mins",r,{label:a,mins:h}):a}if(s.kind==="evening_lights"){let a=kn("sunset",To(s.offset_sec,o),r);return u("routine_solar_every_day",r,{solar:a})}if(s.kind==="coming_home"){let a=kn("sunset",To(s.offset_sec,o),r).toLowerCase();return u("routine_after_sun",r,{sun:a})}if(s.kind==="leaving_home")return s.target_label?u("routine_turn_off_target",r,{target:s.target_label}):u("routine_turn_off_lights",r);if(s.kind==="away"){let a=kn("sunset",s.offset_sec,r),c=wn(Ei(s.stop_time,o),e);return c?`${a}–${c}`:a}if(s.kind==="schedule"){let a=(Array.isArray(s.triggers)?s.triggers:[]).map(d=>d.kind==="sun"?kn(d.event,d.offset_sec,r):wn(Ei(d,o),e)).filter(Boolean);if(!a.length)return"";let c=Array.isArray(s.weekdays)?Ci(s.weekdays,r):s.workday==="on"?u("routine_workdays",r):s.workday==="off"?u("routine_days_off",r):u("routine_every_day",r);return`${a.join(", ")} · ${c}`}return""}function Ao(i,e){if(!e)return"missing";let t=Ue(i);if(t==="input_datetime"){let n=!!e.attributes?.has_date,s=!!e.attributes?.has_time;return n&&s?"datetime_time":n&&!s?"date":"time"}if(t==="time")return"time";if(t==="input_number"){let n=e.attributes?.mode;if(n==="box")return"box";if(n==="slider")return"range";let s=Number(e.attributes?.min??0),r=Number(e.attributes?.max??100),o=Number(e.attributes?.step??1);return Number.isFinite(s)&&Number.isFinite(r)&&Number.isFinite(o)&&o>0&&(r-s)/o<=256?"range":"box"}return t==="input_select"?"select":t==="input_boolean"?"toggle":"missing"}function Mi(i){let e=String(i),n=(Array.isArray(S.data?.room_automations)?S.data.room_automations:[]).filter(s=>(s.zone_ids??[]).map(String).includes(e));return Bt(n,S.data?.automation_order,s=>s.entity_id)}var Fe=new Map;function Je(i,e){if(!e||Q(e))return!1;let t=e.state==="on",n=Fe.get(i);return n?n.value!==t?n.value:(n.timer!==null&&clearTimeout(n.timer),Fe.delete(i),t):t}function En(i,e,t=null){let n=i?.states?.[e];if(!i||Q(n))return!1;let s=Je(e,n),r=typeof t=="boolean"?t:!s,o={value:r,timer:null},l=()=>{Fe.get(e)===o&&(o.timer!==null&&clearTimeout(o.timer),Fe.delete(e),pt())},a=Fe.get(e)?.timer;return a!=null&&clearTimeout(a),o.timer=setTimeout(l,5e3),Fe.set(e,o),pt(),te(i.callService("automation",r?"turn_on":"turn_off",{},{entity_id:e}),l),!0}function Ds(i,e){!i||!e||te(i.callService("script","turn_on",{},{entity_id:e}))}function Mo({id:i,isScript:e,getHass:t,title:n,lang:s}){if(e){let o=n!==void 0?n:u("common_run",s!==void 0?s:t()),l=w("button",{type:"button",className:"run-btn",...o!==void 0?{title:o}:{}},F("mdi:play"));return l.addEventListener("click",a=>{a.stopPropagation(),l.disabled||Ds(t(),i)}),l}let r=li("ha-sw");return r.addEventListener("click",o=>o.stopPropagation()),r.addEventListener("change",()=>{let o=t();(r.disabled||!En(o,i,r.checked))&&(r.checked=Je(i,o?.states?.[i]))}),r}var Li=class extends ue{static styles=[ae,be,pi,mi,L`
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
    `];_nodes;_el;constructor(){super(),this._nodes=new Map,this._el=null}get _routineConfig(){return this._config}_validate(e){if(!e?.entity_id||typeof e.entity_id!="string")throw new Error("entity_id is required")}getCardSize(){return 3}_onHass(e,t){!t&&e&&this._config&&this.isConnected&&_e(e,this)}connectedCallback(){super.connectedCallback(),this._hass&&this._config&&_e(this._hass,this)}disconnectedCallback(){super.disconnectedCallback(),Ze.delete(this),Xe(this);for(let e of this._nodes.values())this._cleanupControlNode(e)}_item(){let e=this._routineConfig?.entity_id;if(e)return(Array.isArray(S.data?.room_automations)?S.data.room_automations:[]).find(t=>t.entity_id===e)}_rowIds(){return[...new Set(this._item()?.helpers??[])]}_watching(){let e=this._routineConfig?.entity_id;return[...new Set([...e?[e]:[],...this._rowIds(),...$i(this._item()?.summary)])]}_sharedChanged(){if(this._routineConfig?.sheet&&S.data&&!this._item()){this.dispatchEvent(new CustomEvent("scenic-zha-close",{bubbles:!0,composed:!0}));return}this._watchIds=null,this._seen=null,this.requestUpdate()}_onCloseClick=()=>{this.dispatchEvent(new CustomEvent("scenic-zha-close",{bubbles:!0,composed:!0}))};_onPenClick=()=>{let e=this._routineConfig?.entity_id,t=this._item()?.config_id;!e||!t||(this._routineConfig?.sheet&&this.dispatchEvent(new CustomEvent("scenic-zha-close",{bubbles:!0,composed:!0})),fn(Ue(e),t))};render(){let e=!!this._routineConfig?.sheet,t=u("routine_edit_ha",this._hass);return y`
      <div class="top">
        <span class="badge auto-ic"><ha-icon></ha-icon></span>
        <div class="name"></div>
        <button
          type="button"
          class="ib pen"
          title=${t}
          aria-label=${t}
          @click=${this._onPenClick}
        >
          <ha-icon icon="mdi:pencil"></ha-icon>
        </button>
        ${e?y`<button type="button" class="ib close" aria-label=${u("common_close",this._hass)} @click=${this._onCloseClick}>
              <ha-icon icon="mdi:close"></ha-icon>
            </button>`:x}
      </div>
      <div class="summary" hidden></div>
      <div class="rows">
        <div class="row last"><span class="lb">${u("routine_last_ran",this._hass)}</span><span class="val"></span></div>
      </div>
    `}firstUpdated(){this._rebuildChrome()}updated(e){e.has("_config")&&(this._hass&&this._config&&this.isConnected&&_e(this._hass,this),this._el&&this._rebuildChrome()),this._update()}_rebuildChrome(){let e=this._routineConfig;if(!e)return;let t=e.entity_id,n=Ue(t)==="script",s=!!e.sheet;this.toggleAttribute("sheet",s);for(let _ of this._nodes.values())this._cleanupControlNode(_);this._nodes.clear(),this._el?.ctrl.remove();let r=this.renderRoot,o=_=>r.querySelector(_),l=o(".pen"),a=o(".badge"),c=o(".badge ha-icon"),d=o(".name"),h=o(".summary"),p=o(".rows"),m=o(".last");if(!l||!a||!c||!d||!p||!m)return;let f=Mo({id:t,isScript:n,getHass:()=>this._hass,lang:this._hass});l.before(f),this._el={badge:a,icon:c,name:d,summary:h,ctrl:f,pen:l,rows:p,last:m}}_update(){let e=this._routineConfig;if(!this._el||!e)return;let t=e.entity_id,n=this._hass?.states?.[t],s=this._item(),r=!!this._hass?.user?.is_admin,o=!n||n.state==="unavailable",{badge:l,icon:a,name:c,summary:d,ctrl:h,pen:p,rows:m,last:f}=this._el,_=n?.attributes?.friendly_name||t,b=Je(t,n);a.setAttribute("icon",Ti(t,n,s?.summary)),c.textContent=_;let g=Ai(s,{hass:this._hass,zoneId:e.zone_id,lang:this._hass});d&&(d.textContent=g,d.hidden=!g),l.classList.toggle("on",b),h.disabled=o,Ue(t)==="script"?(h.classList.toggle("on",b),h.title=u("common_run",this._hass),h.setAttribute("aria-label",u("routine_run_name",this._hass,{name:_}))):(h.checked=b,h.setAttribute("aria-label",u("routine_toggle_name",this._hass,{name:_}))),p.hidden=!(r&&s?.config_id);let v=f.querySelector(".val");v&&(v.textContent=Ro(n?.attributes?.last_triggered,this._hass));let E=this._rowIds();for(let[$,A]of this._nodes)E.includes($)||(this._cleanupControlNode(A),this._nodes.delete($));for(let $ of E){let A=this._nodes.get($);A||(A=this._createControlRow($),this._nodes.set($,A)),this._updateControlRow(A,$)}let C=[...E.map($=>this._nodes.get($).row),f];(m.children.length!==C.length||C.some(($,A)=>m.children[A]!==$))&&m.replaceChildren(...C)}_createControlRow(e){let t=w("span",{className:"lb"}),n=w("div",{className:"ctrl-widget"}),s=w("div",{className:"row"},t,n);return{ctrlId:e,row:s,label:t,widget:n,kind:null,input:null,readout:null,optionsKey:"",dragging:!1,dragTimer:null,pendingVal:null,pendingTimer:null}}_isFocused(e){let t=this.shadowRoot;return!!(e&&(document.activeElement===e||t?.activeElement===e))}_clearControlPending(e){e&&(e.pendingTimer&&(clearTimeout(e.pendingTimer),e.pendingTimer=null),e.pendingVal=null)}_setControlPending(e,t,n){e&&(this._clearControlPending(e),e.pendingVal=n,e.pendingTimer=setTimeout(()=>{e.pendingTimer=null,e.pendingVal=null,this._syncControlValue(e,t,{force:!0})},5e3))}_cleanupControlNode(e){e&&(e.dragTimer&&(clearTimeout(e.dragTimer),e.dragTimer=null),e.dragging=!1,this._clearControlPending(e))}_buildControlWidget(e,t,n){this._cleanupControlNode(e),e.kind=n,e.input=null,e.readout=null,e.optionsKey="",e.widget.replaceChildren();let s=Ue(t),r=()=>this._syncControlValue(e,t,{force:!0}),o=()=>this._syncControlValue(e,t,{ignoreFocus:!0}),l=(a,c)=>{this._setControlPending(e,t,a),Promise.resolve(c()).catch(r)};if(n==="missing"){e.widget.appendChild(w("span",{className:"ctrl-missing",textContent:u("routine_missing",this._hass)}));return}if(n==="time"||n==="datetime_time"){let a=w("input",{type:"time",className:"ctrl-time"});a.addEventListener("change",()=>{let c=this._hass;if(!c)return;let d=String(a.value||"").trim();if(!/^\d{2}:\d{2}/.test(d))return r();let h=d.slice(0,5),p=`${h}:00`;l(h,()=>{if(s==="time")return c.callService("time","set_value",{time:p},{entity_id:t});if(n==="datetime_time"){let m=zs(c.states?.[t]?.state)||$o();return c.callService("input_datetime","set_datetime",{datetime:`${m} ${p}`},{entity_id:t})}return c.callService("input_datetime","set_datetime",{time:p},{entity_id:t})})}),a.addEventListener("blur",o),e.input=a,e.widget.appendChild(a);return}if(n==="date"){let a=w("input",{type:"date",className:"ctrl-date"});a.addEventListener("change",()=>{let c=this._hass;if(c){if(!a.value)return r();l(a.value,()=>c.callService("input_datetime","set_datetime",{date:a.value},{entity_id:t}))}}),a.addEventListener("blur",o),e.input=a,e.widget.appendChild(a);return}if(n==="toggle"){let a=li("ctrl-toggle");a.addEventListener("change",()=>{let c=this._hass;c&&l(a.checked,()=>c.callService(s,a.checked?"turn_on":"turn_off",{},{entity_id:t}))}),e.input=a,e.widget.appendChild(a);return}if(n==="range"){let a=w("input",{type:"range",className:"ctrl-range"}),c=w("span",{className:"ctrl-val"}),d=()=>{e.dragTimer&&(clearTimeout(e.dragTimer),e.dragTimer=null)},h=()=>{d(),e.dragTimer=setTimeout(()=>{e.dragTimer=null,e.dragging=!1,o()},0)};a.addEventListener("pointerdown",()=>{d(),e.dragging=!0}),a.addEventListener("pointerup",h),a.addEventListener("pointercancel",h),a.addEventListener("input",()=>{let p=this._hass?.states?.[t]?.attributes?.unit_of_measurement||"";c.textContent=p?`${a.value} ${p}`:String(a.value)}),a.addEventListener("change",()=>{d(),e.dragging=!1;let p=this._hass;if(!p)return;let m=Number(a.value);if(!Number.isFinite(m))return r();l(m,()=>p.callService(s,"set_value",{value:m},{entity_id:t}))}),a.addEventListener("blur",()=>{d(),e.dragging=!1,o()}),e.input=a,e.readout=c,e.widget.append(a,c);return}if(n==="box"){let a=w("input",{type:"number",className:"ctrl-number"}),c=w("span",{className:"ctrl-unit"});a.addEventListener("change",()=>{let d=this._hass;if(!d)return;let h=String(a.value??"").trim();if(!h)return r();let p=Number(h),m=d.states?.[t]?.attributes||{},f=m.min!=null?Number(m.min):null,_=m.max!=null?Number(m.max):null;if(!Number.isFinite(p)||f!=null&&Number.isFinite(f)&&p<f||_!=null&&Number.isFinite(_)&&p>_)return r();l(p,()=>d.callService(s,"set_value",{value:p},{entity_id:t}))}),a.addEventListener("blur",o),e.input=a,e.readout=c,e.widget.append(a,c);return}if(n==="select"){let a=w("select",{className:"ctrl-select"});a.addEventListener("change",()=>{let c=this._hass;c&&l(a.value,()=>c.callService(s,"select_option",{option:a.value},{entity_id:t}))}),a.addEventListener("blur",o),e.input=a,e.widget.appendChild(a)}}_syncControlValue(e,t,{force:n=!1,ignoreFocus:s=!1}={}){let r=this._hass?.states?.[t]||null,o=e?.kind;if(!r||!e?.input||!o||o==="missing")return;let l=r.state==="unavailable",a=r.attributes||{};if((n||l||r.state==="unknown")&&this._clearControlPending(e),o==="time"||o==="datetime_time"||o==="date"){let c=e.input,d=o==="date"?zs(r.state):Bs(r.state);if(!n&&e.pendingVal!==null)if(d===e.pendingVal)this._clearControlPending(e);else return;(n||s||!this._isFocused(c))&&(c.value=d)}else if(o==="range"||o==="box"){let c=e.input,d=typeof a.unit_of_measurement=="string"?a.unit_of_measurement:"",h=Ri(r),p=h!==null;if(o==="range"){if(!n&&e.pendingVal!==null)if(p&&h===e.pendingVal)this._clearControlPending(e);else{if(e.readout){let m=e.dragging?String(c.value):String(e.pendingVal);e.readout.textContent=d?`${m} ${d}`:m}return}n||!e.dragging?(c.value=p?String(h):"",e.readout&&(e.readout.textContent=p?d?`${h} ${d}`:String(h):"—")):e.readout&&(e.readout.textContent=d?`${c.value} ${d}`:String(c.value))}else{if(e.readout&&(e.readout.textContent=d,e.readout.hidden=!d),!n&&e.pendingVal!==null)if(h===e.pendingVal)this._clearControlPending(e);else return;(n||s||!this._isFocused(c))&&(c.value=p?String(h):"")}}else if(o==="toggle"){let c=e.input,d=r.state==="on";if(!n&&e.pendingVal!==null)if(d===e.pendingVal)this._clearControlPending(e);else return;c.checked=d}else if(o==="select"){let c=e.input,d=typeof r.state=="string"?r.state:null;if(!n&&e.pendingVal!==null)if(d===e.pendingVal)this._clearControlPending(e);else return;d!==null&&(n||s||!this._isFocused(c))&&(c.value=d)}}_updateControlRow(e,t){let n=this._hass?.states?.[t]||null,s=!n,r=!s&&n.state==="unavailable",o=n?.attributes?.friendly_name||t;e.label.textContent=o,e.label.title=o,e.row.classList.toggle("missing",s),e.row.classList.toggle("unavailable",r);let l=Ao(t,n);if(e.kind!==l&&this._buildControlWidget(e,t,l),l==="missing"){let c=e.widget.querySelector(".ctrl-missing");c&&(c.textContent=u("routine_missing",this._hass))}if(!n||l==="missing"||!e.input)return;e.input.disabled=r,e.input.setAttribute("aria-label",o);let a=n.attributes||{};if(l==="range"||l==="box"){let c=e.input,d=a.min!=null?a.min:0,h=a.max!=null?a.max:100,p=a.step!=null?a.step:1;c.min=String(d),c.max=String(h),c.step=String(p)}else if(l==="select"){let c=e.input,d=Array.isArray(a.options)?a.options.map(p=>String(p)):[],h=JSON.stringify(d);e.optionsKey!==h&&(e.optionsKey=h,c.replaceChildren(...d.map(p=>w("option",{value:p,textContent:p}))))}this._syncControlValue(e,t)}};var Pi=class{holder;zoneId;roomName;selectEntityId;roomLight;memberEntities;dynamicSwitch;admin;tiles;editing;grid;sorter;_last;_width;_memo;_restored;constructor(e,{zoneId:t,roomName:n="",selectEntityId:s=null,roomLight:r=null,memberEntities:o=null,dynamicSwitch:l=null,admin:a=!1}){this.holder=e,this.zoneId=String(t),this.roomName=n,this.selectEntityId=s,this.roomLight=r,this.memberEntities=o,this.dynamicSwitch=l,this.admin=a,this.tiles=[],this.editing=!1,this._last=null,this._width=void 0,this._memo=null,this._restored=!1,this.grid=w("div",{className:"strip"}),xe(this.grid,{skip:()=>this.editing}),this.grid.addEventListener("scroll",()=>{this._memo?.map.set(this._memo.key,this.grid.scrollLeft)}),this.sorter=ft(this.grid,()=>[...this.grid.children],()=>this.editing,c=>{this.holder._hass&&jr(this.holder._hass,this.zoneId,{order:c})},{autoScroll:!0,onDrop:()=>{this._last&&this.sync(...this._last)}})}setEditing(e){this.editing=e,this.grid.toggleAttribute("managing",e),this.sorter.sync(),this._last&&this.sync(...this._last)}destroy(){this.sorter.destroy()}_controls(e){let t=(s,r,o,l)=>{let a=w("button",{type:"button",className:`eb ${s}`,title:o},F(`mdi:${r}`));return a.setAttribute("aria-label",o),Gr(a,l),a},n=e.kind==="saved";return[t("pen","pencil-outline",`Change ${e.name||e.key}`,()=>{let s=this.holder._hass;s&&bn(s,{zone_id:this.zoneId,name:this.roomName},{scene:e,onSheet:r=>this.holder._trackSheet?.(r),isAlive:()=>!!this.holder.isConnected})}),t("rm","close",`${n?"Delete":"Remove"} ${e.name}`,async()=>{let s=this.holder._hass;if(!s)return;let r=n?`Delete ${e.name}?`:`Remove ${e.name} from ${this.roomName}?`;await gt(r,n?"Delete":"Remove")&&te(s.callWS(n?{type:`${P}/delete_captured_scene`,zone_id:this.zoneId,scene_key:e.key}:{type:`${P}/set_zone_scenes`,zone_id:this.zoneId,scenes:oi(this.zoneId).filter(o=>o!==e.key)}))}),Zr()]}get count(){return this.grid.children.length}sync(e,t){if(!Array.isArray(e)||(this._last=[e,t],this.sorter.isDragging()))return;let n=new Set(e.map(a=>a.key));for(let a of this.tiles.filter(c=>!n.has(c.id)))this.holder._forget(a.card);let s=new Map(this.tiles.map(a=>[a.id,a]));this.tiles=e.map(a=>{let c={type:"custom:scenic-zha-scene-tile",zone_id:this.zoneId,scene:a,select_entity_id:this.selectEntityId,room_light:this.roomLight,...Array.isArray(this.memberEntities)&&this.memberEntities.length?{member_entities:this.memberEntities}:{},dynamic_switch:this.dynamicSwitch,target:{kind:"room"}},d=s.get(a.key),h=JSON.stringify(a);if(!d){let p=this.holder._card(c);return p.dataset.id=a.key,{id:a.key,sceneJson:h,card:p,controls:null}}return h!==d.sceneJson&&(d.sceneJson=h,d.card.setConfig(c),d.controls=null),d});let{order:r}=Wn(this.tiles.map(a=>a.id),t),o=new Map(this.tiles.map(a=>[a.id,a.card]));for(let a of this.tiles){let{card:c}=a,d=c.hasAttribute("editing");if(c.toggleAttribute("editing",this.editing),d!==this.editing&&c.refreshShared?.(),this.editing){a.controls||(a.controls=this._controls(c.scene));let h=a.controls;(c.children.length!==h.length||h.some((p,m)=>c.children[m]!==p))&&c.replaceChildren(...h)}else c.children.length&&c.replaceChildren()}let l=r.map(a=>o.get(a)).filter(a=>!!a);(l.length!==this.count||l.some((a,c)=>a!==this.grid.children[c]))&&this.grid.replaceChildren(...l),this.size()}size(e=this._width){if(!(e!==void 0&&e>0))return;this._width=e;let t=this.count,n=fr(t),{cw:s,rh:r}=Vn(e);this.grid.style.setProperty("--rows",String(n)),this.grid.style.setProperty("--cw",`${s}px`),this.grid.style.setProperty("--rh",`${r}px`),this.grid.classList.toggle("scrolls",Math.ceil(t/n)>3),this._memo&&!this._restored&&this._restore(),this.grid._syncScrollNav?.()}restoreScroll(e,t){this._memo={map:e,key:t},this._restored=!1,this._width&&this._restore()}_restore(){let{grid:e}=this;if(!e.isConnected||!this._memo)return;let{map:t,key:n}=this._memo;if(this._restored=!0,t.has(n)){e.scrollLeft=t.get(n)??0;return}let s=[...e.children].find(o=>o._marked?.()),r=e.firstElementChild;s&&r&&s.offsetLeft+s.offsetWidth>e.clientWidth&&(e.scrollLeft=s.offsetLeft-r.offsetLeft),t.set(n,e.scrollLeft),e._syncScrollNav?.()}};function Is(i,e,t,n){let s=e?.areas??null;if(!e||!n){i._roomsAreasRef=s;return}let r=s!==i._roomsAreasRef;i._roomsAreasRef=s;let o=i._roomsWatchIds=i._roomsWatchIds||t();i._roomsStateTracker=i._roomsStateTracker||{_seen:null},(r||mn(i._roomsStateTracker,e,o))&&_s(e)}function Ns(i,e="en"){return y`<span
    class="handle"
    title=${i??u("ui_hold_drag_move",e)}
    aria-hidden="true"
  ><svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="9" cy="6" r="1.7"/><circle cx="15" cy="6" r="1.7"/><circle cx="9" cy="12" r="1.7"/><circle cx="15" cy="12" r="1.7"/><circle cx="9" cy="18" r="1.7"/><circle cx="15" cy="18" r="1.7"/></svg></span>`}function Os({id:i,icon:e,name:t,badgeClass:n="badge",handleTitle:s,lang:r="en",withHandle:o=!0,focusable:l=!0}){return y`<div
    class="tl edit"
    data-id=${String(i)}
    tabindex=${l?"0":x}
  >
    <span class=${n}><ha-icon class="room-ic" icon=${e}></ha-icon></span>
    <span class="name">${t}</span>
    ${o?Ns(s??u("room_drag_to_reorder",r),r):x}
  </div>`}var Hi=class extends ue{static properties={_zone:{state:!0},_managing:{state:!0},_sharedRev:{state:!0},_autoRev:{state:!0},_accSortGen:{state:!0},_autoSortGen:{state:!0}};static styles=[ae,be,pi,mi,zt,Cs,_n,L`
      :host { display: block; --pad: var(--scenic-zha-pad, 16px); }
      .body { padding: 0 var(--pad) 32px; }
      [hidden] { display: none !important; }
      .head { display: flex; align-items: center; gap: 6px; margin: 20px 0 6px; min-height: 28px; }
      .head h2 { flex: 1; margin: 0; font-size: 12px; font-weight: 600; line-height: 18px; letter-spacing: 0.08em;
                 text-transform: uppercase; color: var(--secondary-text-color); }
      .slot { display: inline-flex; align-items: center; gap: 8px; }
      .snav-slot { display: contents; }
    `,fi,L`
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
    `,Qr];_roomsAreasRef;_roomsWatchIds;_roomsStateTracker;_body;_ro;_width;_token;_display;_strip;_stripCards;_scroll;_ownedSheets;_headCfg;_headCfgBack;_lampCfgs;_plugCfgs;_appliedCfg;_freeScrollAttached;_scrollNavMeta;_scenesNavSlot;_lightsNavSlot;_lightsRow;_accNavSlot;_accRow;_accListEl;_accSorter;_accScrollRestore;_pendingFocusAccId;_autoListEl;_autoSorter;_pendingFocusAutoId;_autoTracker;_autoPendingKey;_autoLocaleKey;_autoSig;constructor(){super(),this._zone=null,this._managing=!1,this._sharedRev=0,this._autoRev=0,this._accSortGen=0,this._autoSortGen=0,this._roomsAreasRef=null,this._roomsWatchIds=null,this._roomsStateTracker=null,this._body=null,this._ro=null,this._width=0,this._token=null,this._display={name:"",icon:"mdi:lightbulb-group"},this._strip=null,this._stripCards=[],this._scroll=new Map,this._ownedSheets=new Set,this._headCfg=null,this._headCfgBack=!1,this._lampCfgs=new Map,this._plugCfgs=new Map,this._appliedCfg=new WeakMap,this._freeScrollAttached=new WeakSet,this._scrollNavMeta=new WeakMap,this._scenesNavSlot=null,this._lightsNavSlot=null,this._lightsRow=null,this._accNavSlot=null,this._accRow=null,this._accListEl=null,this._accSorter=null,this._accScrollRestore=null,this._pendingFocusAccId=null,this._autoListEl=null,this._autoSorter=null,this._pendingFocusAutoId=null,this._autoTracker={_seen:null},this._autoPendingKey=null,this._autoLocaleKey=null,this._autoSig=null}get _roomConfig(){return this._config}_validate(e){let t=e;if(t?.zone_id==null||t.zone_id==="")throw new Error("zone_id is required")}setConfig(e){super.setConfig(e),this._body&&(this._resetState(),this._hass&&this._start())}getCardSize(){return 8}_forwardHass(e){for(let t of this._stripCards)t.hass=e;for(let t of this.renderRoot?.querySelectorAll("scenic-zha-light-bar, scenic-zha-light-tile")??[])t.hass=e}_onHass(e,t){if(e&&ai(e),!t&&e&&this._config&&this._body&&this._start(),this._forwardHass(e),e){for(let s of Ie)s.setHass(e);for(let s of Ze)s.hass=e}let n=!!(t&&e&&(e.language!==t.language||e.locale?.language!==t.locale?.language||e.locale?.time_format!==t.locale?.time_format));this._checkAutomationsChanged(e,n),this._maybeCheckRooms(e),n&&this._zone&&(this._sharedRev+=1)}_maybeCheckRooms(e){Is(this,e,()=>{let t=this._zone;return t?[...new Set([t.light_entity_id,...(t.lamps??[]).map(n=>n.entity_id),...(t.plugs??[]).map(n=>n.entity_id)].filter(Boolean))]:[]},!!this._zone)}_resetRoomWatch(){this._roomsWatchIds=null,this._roomsStateTracker={_seen:null},this._roomsAreasRef=this._hass?.areas??null}_trackSheet(e){return e?this.isConnected?(this._ownedSheets||(this._ownedSheets=new Set),this._ownedSheets.add(e),e.addEventListener?.("close",()=>this._ownedSheets?.delete(e),{once:!0}),e):(e.close?.(),null):null}_manageEsc=e=>{e.key==="Escape"&&this._managing&&!Re.size&&(this._managing=!1)};connectedCallback(){super.connectedCallback(),this._body&&this._ro?.observe(this._body),window.addEventListener("keydown",this._manageEsc),this._hass&&this._config&&_e(this._hass,this)}_destroyBuilt(){this._strip?.destroy(),this._accSorter?.destroy(),this._accSorter=null,this._accListEl=null,this._autoSorter?.destroy(),this._autoSorter=null,this._autoListEl=null}_resetState(){this._destroyBuilt(),this._strip=null,this._stripCards=[],this._zone=null,this._managing=!1,this._headCfg=null,this._headCfgBack=!1,this._lampCfgs.clear(),this._plugCfgs.clear(),this._appliedCfg=new WeakMap,this._autoTracker={_seen:null},this._autoPendingKey=null,this._autoLocaleKey=null,this._autoSig=null,this._pendingFocusAccId=null,this._pendingFocusAutoId=null,this._accScrollRestore=null,this._ownedSheets=new Set,this._resetRoomWatch()}disconnectedCallback(){super.disconnectedCallback(),window.removeEventListener("keydown",this._manageEsc),Xe(this),this._ro?.disconnect(),this._destroyBuilt();let e=[...this._ownedSheets||[]];this._ownedSheets?.clear();for(let t of e)t.close?.()}firstUpdated(e){this._body=this.renderRoot.querySelector(".body"),this._body&&(this._body.addEventListener("scenic-zha-open-light",t=>{t.stopPropagation();let n=t.detail,r=(Array.isArray(this._zone?.lamps)?this._zone.lamps:[]).find(o=>o.entity_id===n?.entity_id);r&&this._hass&&this._trackSheet(wo(this._hass,this._zone,r,{host:this})?.sheet??null)}),this._ro?.disconnect(),this._ro=new ResizeObserver(()=>{if(!this._body)return;let t=parseFloat(getComputedStyle(this._body).paddingLeft)||0;this._width=this._body.clientWidth-t,this._size()}),this.isConnected&&this._ro.observe(this._body),this._hass&&this._config&&this._start())}_applyZone(e,t){this._strip?.destroy(),this._stripCards=[],this._zone=e,this._resetRoomWatch(),this._display=ht(e,Pt(t));let n=!!this._roomConfig?.back;this._headCfgBack=n,this._headCfg={...si(e,this._display,t),...n?{back:!0}:{}},this._lampCfgs.clear();for(let l of Array.isArray(e.lamps)?e.lamps:[])this._lampCfgs.set(l.entity_id,{type:"custom:scenic-zha-light-tile",entity:l.entity_id,...l.name?{name:l.name}:{},has_signify:!!l.signify,member_meta:{[l.entity_id]:{signify:!!l.signify,dimmable:l.kind!=="on_off"}}});this._plugCfgs.clear(),this._appliedCfg=new WeakMap;let s=Array.isArray(e.lamps)?e.lamps:[],r=String(e.zone_id),o=new Pi(this,{zoneId:r,roomName:this._display.name,selectEntityId:e.select_entity_id,roomLight:e.light_entity_id,memberEntities:s.map(l=>l.entity_id).filter(Boolean),dynamicSwitch:e.dynamic_switch_entity_id||null,admin:!!this._hass?.user?.is_admin});o.restoreScroll(this._scroll,`R:${r}`),this._strip=o,this._autoTracker={_seen:null},this._autoPendingKey=null,this._autoLocaleKey=null,this._autoSig=null,this._sharedRev+=1}_start(){this._hass&&(this.isConnected!==!1&&_e(this._hass,this),this._load())}async _load(){if(!this._hass||!this._roomConfig)return;let e=this._token={},t=I||await Oe(this._hass).catch(()=>null),n=e===this._token&&t?ve(t,this._roomConfig):null;!n||!t||this._applyZone(n,t.zones)}_card(e){let t=String(e.type??"").replace(/^custom:/,""),n=document.createElement(t);return n.setConfig(e),this._hass&&(n.hass=this._hass),this._stripCards.push(n),n}_forget(e){this._stripCards=this._stripCards.filter(t=>t!==e)}_size(){if(!(this._width>0))return;let{cw:e,rh:t}=Vn(this._width);this._strip?.size(this._width);for(let n of[this._lightsRow,this._accRow])n&&(n.style.setProperty("--cw",`${e}px`),n.style.setProperty("--rh",`${t}px`),n._syncScrollNav?.())}_sharedChanged(){let e=this._zone;if(!e)return;let t=this._roomConfig?ve(I,this._roomConfig):null;if(t&&t!==e&&I){this._applyZone(t,I.zones);return}if(this._checkAutomationsChanged(this._hass,!0),!this._accSorter?.isDragging())this._sharedRev+=1;else if(this._strip){let n=String(e.zone_id),s=S.data?.zone_scenes?.[n]??e.scenes;this._strip.sync(s,S.data?.layouts?.[n])}for(let n of this._stripCards)n.refreshShared?.();for(let n of this.renderRoot?.querySelectorAll("scenic-zha-light-bar, scenic-zha-light-tile")??[])n.refreshShared?.()}_computeAccessories(e){let t=String(e.zone_id),n=(S.data?.switches??[]).filter(r=>(r.zone_ids??[]).map(String).includes(t)),s=Kr(e.plugs,S.data?.labelled_plugs?.[t]);return Bt([...n.map(r=>({kind:"switch",id:r.entity_id,sw:r})),...s.map(r=>({kind:"plug",id:r.entity_id,plug:r}))],S.data?.zone_accessory_orders?.[t],r=>r.id)}_getPlugCfg(e){let t=JSON.stringify([e.entity_id,e.name||""]),n=this._plugCfgs.get(e.entity_id);if(n&&n.sig===t)return n.cfg;let s={type:"custom:scenic-zha-light-tile",entity:e.entity_id,...e.name?{name:e.name}:{},plug:!0};return this._plugCfgs.set(e.entity_id,{sig:t,cfg:s}),s}_computeAutomations(e){let t=String(e.zone_id),n=this._hass?.states??{},s=Mi(t),r=!!(this._managing&&this._hass?.user?.is_admin),o=s.map(a=>{let c=a.entity_id,d=n[c],h=!d||d.state==="unavailable",p=Je(c,d),m=Ue(c)==="script",f=!h&&!m&&p&&Number(d?.attributes?.current)>0,_=Ai(a,{hass:this._hass,zoneId:t,lang:this._hass}),b=h?u("state_unavailable",this._hass):m?u(p?"routine_running":"routine_script",this._hass):_?f?u("routine_running_summary",this._hass,{summary:_}):_:u(f?"routine_running":p?"state_on":"state_off",this._hass);return{id:c,name:d?.attributes?.friendly_name||c,icon:Ti(c,d,a.summary),on:p,off:h,script:m,subText:b}}),l=JSON.stringify(r?[!0,o.map(({id:a,name:c,icon:d})=>[a,c,d])]:[!1,o]);return{list:o,sig:l}}_checkAutomationsChanged(e,t=!1){let n=this._zone;if(!n||this._autoSorter?.isDragging())return;let s=String(n.zone_id),r=Mi(s),o=r.map(p=>p.entity_id),l=[...new Set([...o,...r.flatMap(p=>$i(p.summary))])],a=o.map(p=>`${p}:${Fe.get(p)?.value??""}`).join(","),c=`${e?.language||""}|${e?.locale?.language||""}|${e?.locale?.time_format||""}`,d=!e||mn(this._autoTracker,e,l);if(!t&&this._autoPendingKey===a&&this._autoLocaleKey===c&&!d)return;this._autoPendingKey=a,this._autoLocaleKey=c;let{sig:h}=this._computeAutomations(n);h!==this._autoSig&&(this._autoSig=h,this._autoRev+=1)}willUpdate(e){e.has("_accSortGen")&&this._accRow&&(this._accScrollRestore=this._accRow.scrollLeft);let t=this._zone;if(!t)return;let n=!!this._roomConfig?.back;if(this._headCfg&&this._headCfgBack!==n){this._headCfgBack=n;let r={...this._headCfg};n?r.back=!0:delete r.back,this._headCfg=r}let s=this._strip;if(s){let r=!!this._hass?.user?.is_admin;s.admin=r,!r&&this._managing&&(this._managing=!1),s.editing!==this._managing&&s.setEditing(this._managing);let o=String(t.zone_id),l=S.data?.zone_scenes?.[o]??t.scenes;s.sync(l,S.data?.layouts?.[o])}this._autoSig=this._computeAutomations(t).sig}updated(e){if(this._accSorter?.sync(),this._autoSorter?.sync(),this._accScrollRestore!==null&&this._accRow&&(this._accRow.scrollLeft=this._accScrollRestore,this._accScrollRestore=null),this._pendingFocusAccId&&this._accRow){let t=this._pendingFocusAccId;this._pendingFocusAccId=null,[...this._accRow.children].find(s=>s.dataset?.id===t)?.focus()}if(this._pendingFocusAutoId&&this._autoListEl){let t=this._pendingFocusAutoId;this._pendingFocusAutoId=null,[...this._autoListEl.children].find(s=>s.dataset?.id===t)?.focus()}this._zone&&(this._syncScrollNav(this._scenesNavSlot,this._strip?.grid??null,u("room_scenes",this._hass)),this._syncScrollNav(this._lightsNavSlot,this._lightsRow,u("room_lights",this._hass)),this._syncScrollNav(this._accNavSlot,this._accRow,u("room_accessories",this._hass)),this._size())}_syncScrollNav(e,t,n){if(!e||!t)return;let s=`${this._hass?.language||""}|${this._hass?.locale?.language||""}`,r=this._scrollNavMeta.get(e);if(r&&r.target===t&&r.lang===s&&r.label===n){t._syncScrollNav?.();return}e.replaceChildren(),ci(t,e,n,this._hass),this._scrollNavMeta.set(e,{target:t,lang:s,label:n})}_applyCardConfig(e,t){if(!e||!t)return;let n=e;this._appliedCfg.get(n)!==t&&(this._appliedCfg.set(n,t),n.setConfig(t),this._hass&&(n.hass=this._hass))}_bindHeadBar=e=>{this._applyCardConfig(e,this._headCfg)};_bindScenesNavSlot=e=>{this._scenesNavSlot=e??null};_bindLightsNavSlot=e=>{this._lightsNavSlot=e??null};_bindLightsRow=e=>{let t=e??null;this._lightsRow=t,t&&!this._freeScrollAttached.has(t)&&(this._freeScrollAttached.add(t),xe(t,{skip:()=>!!this._managing}))};_bindAccNavSlot=e=>{this._accNavSlot=e??null};_bindAccList=e=>{let t=e??null;this._accRow=t,t&&!this._freeScrollAttached.has(t)&&(this._freeScrollAttached.add(t),xe(t,{skip:()=>!!this._managing})),t!==this._accListEl&&(this._accSorter?.destroy(),this._accSorter=null,this._accListEl=t,t&&(this._accSorter=ft(t,()=>[...t.children],()=>!!this._managing,n=>{let s=this.shadowRoot?.activeElement,r=this._managing&&s&&t.contains(s)?s.closest?.("[data-id]")?.dataset.id??null:null;r&&(this._pendingFocusAccId=r);let o=this._zone?String(this._zone.zone_id):null;this._hass&&o&&Ht(this._hass,{type:"set_zone_accessory_order",zone_id:o,order:n},l=>{l.zone_accessory_orders={...l.zone_accessory_orders||{},[o]:n}}),this._accSortGen+=1},{autoScroll:!0,onDrop:()=>{this._accSortGen+=1}}),this._accSorter.sync()))};_bindAutoList=e=>{let t=e??null;t!==this._autoListEl&&(this._autoSorter?.destroy(),this._autoSorter=null,this._autoListEl=t,t&&(this._autoSorter=ft(t,()=>[...t.children],()=>!!this._managing,n=>{let s=this.shadowRoot?.activeElement,r=this._managing&&s&&t.contains(s)?s.closest?.("[data-id]")?.dataset.id??null:null;r&&(this._pendingFocusAutoId=r),this._hass&&Ht(this._hass,{type:"set_automation_order",order:n},o=>{let l=(o.room_automations??[]).map(a=>a.entity_id);o.automation_order=Hs(o.automation_order??[],n,l)}),this._autoSortGen+=1},{handle:".handle",onDrop:()=>{this._autoSortGen+=1}}),this._autoSorter.sync()))};_onPenClick=()=>{this._managing=!this._managing};_openGallery=()=>{if(!this._hass||!this._zone)return;let e=String(this._zone.zone_id);this._trackSheet(yn(this._hass,{zone_id:e,name:this._display.name},{view:"gallery",rootView:"gallery",onSheet:t=>{this._trackSheet(t)},isAlive:()=>!!this.isConnected}))};_openAddScene=()=>{if(!this._hass||!this._zone)return;let e=String(this._zone.zone_id);this._trackSheet(yn(this._hass,{zone_id:e,name:this._display.name},{view:"hub",rootView:"hub",onSheet:t=>{this._trackSheet(t)},isAlive:()=>!!this.isConnected}))};_renderAutomationRow(e,t,n){if(t)return Os({id:e.id,icon:e.icon,name:e.name,badgeClass:"badge auto-ic",lang:this._hass});let s=u("routine_open_name",this._hass,{name:e.name});return y`<div
      class=${`tl${e.on?" on":""}${e.off?" unavailable":""}`}
      data-id=${e.id}
      @click=${r=>{r.target?.closest(".ha-sw, .run-btn")||(r.stopPropagation(),this._openRoutine(e.id))}}
    >
      <button
        type="button"
        class="open"
        aria-label=${s}
        @click=${r=>{r.stopPropagation(),this._openRoutine(e.id)}}
      >
        <span class="badge auto-ic"><ha-icon class="room-ic" icon=${e.icon}></ha-icon></span>
        <span class="meta">
          <span class="name">${e.name}</span>
          <span class="sub">${e.subText}</span>
        </span>
      </button>
      ${e.script?y`<button
            type="button"
            class="run-btn"
            title=${u("routine_run_name",this._hass,{name:e.name})}
            aria-label=${u("routine_run_name",this._hass,{name:e.name})}
            ?disabled=${e.off}
            @click=${r=>{r.stopPropagation(),e.off||Ds(this._hass,e.id)}}
          >
            <ha-icon icon="mdi:play"></ha-icon>
          </button>`:n?y`<ha-switch
              class="ha-sw"
              aria-label=${u("routine_toggle_name",this._hass,{name:e.name})}
              .checked=${U(e.on)}
              .disabled=${e.off}
              ?disabled=${e.off}
              @click=${r=>r.stopPropagation()}
              @change=${r=>{let o=r.currentTarget;(o.disabled||!En(this._hass,e.id,o.checked))&&(o.checked=Je(e.id,this._hass?.states?.[e.id]))}}
            ></ha-switch>`:y`<input
              type="checkbox"
              class="ha-sw"
              aria-label=${u("routine_toggle_name",this._hass,{name:e.name})}
              .checked=${U(e.on)}
              ?disabled=${e.off}
              @click=${r=>r.stopPropagation()}
              @change=${r=>{let o=r.currentTarget;(o.disabled||!En(this._hass,e.id,o.checked))&&(o.checked=Je(e.id,this._hass?.states?.[e.id]))}}
            />`}
    </div>`}render(){let e=this._zone,t=this._roomConfig;return y`<div class="body">${e&&t?this._renderBody(e,t):x}</div>`}_renderBody(e,t){let n=!!this._hass?.user?.is_admin,s=n&&this._managing,r=this._strip,o=Array.isArray(e.lamps)?e.lamps:[],l=this._computeAccessories(e),{list:a}=this._computeAutomations(e),c=!!(typeof customElements<"u"&&customElements.get("ha-switch")),d=u(s?"room_manage_done":"room_manage",this._hass),h=u("room_create_or_add_scene",this._hass),p=!r||!r.count&&!r.admin;return y`
        <scenic-zha-light-bar ${ne(this._bindHeadBar)}></scenic-zha-light-bar>
        <section ?hidden=${p}>
          <div class="head">
            <h2>${u("room_scenes",this._hass)}</h2>
            <span class="slot">
              <span class="snav-slot" ${ne(this._bindScenesNavSlot)}></span>
              ${n?y`<button
                    type="button"
                    class=${s?"pen done":"pen"}
                    title=${d}
                    aria-label=${d}
                    @click=${this._onPenClick}
                  >
                    ${s?d:y`<ha-icon icon="mdi:pencil"></ha-icon>`}
                  </button>`:x}
            </span>
          </div>
          ${r?r.grid:x}
          ${n?y`<div class="scene-actions" ?hidden=${!!t.embedded&&!s}>
                <button type="button" class="sc-gal" @click=${this._openGallery}>
                  <span class="trio">
                    ${Jn.map(m=>y`<span class="disc" style=${j({background:m})}></span>`)}
                  </span>
                  <span>${u("room_scene_gallery",this._hass)}</span>
                </button>
                <button
                  type="button"
                  class="sc-add"
                  title=${h}
                  aria-label=${h}
                  @click=${this._openAddScene}
                >
                  <ha-icon icon="mdi:plus"></ha-icon>
                </button>
              </div>`:x}
        </section>
        ${o.length>0?y`<section>
              <div class="head">
                <h2>${u("room_lights",this._hass)}</h2>
                <span class="slot">
                  <span class="snav-slot" ${ne(this._bindLightsNavSlot)}></span>
                </span>
              </div>
              <div class="strip" ${ne(this._bindLightsRow)}>
                ${De(o,m=>m.entity_id,m=>{let f=this._lampCfgs.get(m.entity_id)??null;return y`<scenic-zha-light-tile
                      ${ne(_=>this._applyCardConfig(_,f))}
                    ></scenic-zha-light-tile>`})}
              </div>
            </section>`:x}
        <section ?hidden=${!l.length}>
          <div class="head">
            <h2>${u("room_accessories",this._hass)}</h2>
            <span class="slot">
              <span class="snav-slot" ${ne(this._bindAccNavSlot)}></span>
            </span>
          </div>
          <div class="strip" ?managing=${s} ${ne(this._bindAccList)}>
            ${_t(this._accSortGen,De(l,m=>m.id,m=>{if(m.kind==="switch"){let b=m.sw;return y`<button
                      type="button"
                      class="sw"
                      data-id=${b.entity_id}
                      ?editing=${s}
                      @click=${()=>{this._managing||this._openSwitch(b)}}
                    >
                      <span class="si"><ha-icon icon=${b.kind==="tap_dial"?"mdi:knob":"mdi:light-switch"}></ha-icon></span>
                      <span class="swn">${b.name}</span>
                      ${s?Ns(void 0,this._hass):x}
                    </button>`}let f=m.plug,_=this._getPlugCfg(f);return y`<scenic-zha-light-tile
                    data-id=${f.entity_id}
                    ?editing=${s}
                    tabindex=${s?"0":"-1"}
                    ${ne(b=>this._applyCardConfig(b,_))}
                  >${s?Ns(void 0,this._hass):x}</scenic-zha-light-tile>`}))}
          </div>
        </section>
        <section ?hidden=${!a.length}>
          <div class="head">
            <h2>${u("room_automations",this._hass)}</h2>
            <span class="slot"></span>
          </div>
          <div class="auto-list" ?managing=${s} ${ne(this._bindAutoList)}>
            ${_t(this._autoSortGen,De(a,m=>m.id,m=>this._renderAutomationRow(m,s,c)))}
          </div>
        </section>
    `}_openSwitch(e){let t=g=>{let v=Number(g);return v>0?u("room_switch_seconds",this._hass,{n:Number.isInteger(v)?v:Number(v.toFixed(1))}):u("room_switch_immediately",this._hass)},n="font-size: 14px; font-weight: 500; color: var(--secondary-text-color);",s="list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 10px;",r="width: 28px; height: 28px; border-radius: 8px; flex: none; display: flex; align-items: center; justify-content: center; background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08); outline: 1px solid var(--divider-color); outline-offset: -1px;",o="font-size: 12px; color: var(--secondary-text-color);",l=e.kind==="bound_switch_sync",a=e.kind==="detached_switch",c=a&&Array.isArray(e.lights)&&e.lights.length?e.lights.join(", "):"",d=Array.isArray(e.sync)?e.sync:[],h=[],p=(g,v="")=>v?w("div",{style:"display: flex; flex-direction: column; gap: 2px; min-width: 0;"},w("span",{textContent:g}),w("span",{textContent:v,style:o})):w("span",{textContent:g});if(!l){let g=w("div",{textContent:u(e.kind==="tap_dial"?"room_switch_buttons":a?"room_switch_toggles":"room_switch_steps_through",this._hass),style:n}),v=w("ol",{style:s}),E=e.scenes??[];if(a&&!E.length){let C=w("span",{style:r}),$=F("mdi:lightbulb-outline");$.style.cssText="color: var(--secondary-text-color); --mdc-icon-size: 16px;",C.append($),v.append(w("li",{style:"display: flex; align-items: center; gap: 12px; font-size: 14px;"},C,p(u("room_switch_last_state",this._hass),c)))}E.forEach((C,$)=>{let A=w("span",{style:"width: 28px; height: 28px; border-radius: 8px; flex: none; overflow: hidden; outline: 1px solid var(--divider-color); outline-offset: -1px;"}),z=u("room_switch_empty",this._hass);if(C&&"kind"in C&&C.kind==="off"){A.style.cssText+=" display: flex; align-items: center; justify-content: center; background: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.08);";let T=F("mdi:power");T.style.cssText="color: var(--secondary-text-color); --mdc-icon-size: 16px;",A.append(T),z=C.name}else{let T=C&&C.zone_id?S.data?.zone_scenes?.[C.zone_id]?.find(D=>D.key===C.key):void 0,O=T?Ce(Te(T),{raw:T.kind==="effect"})["--wash"]:"none";A.style.background=`${O}, var(--card-background-color)`;let H=T?$e(T):null;if(H){let D=w("img",{alt:"",loading:"lazy",decoding:"async",src:H,style:"width: 100%; height: 100%; object-fit: cover; display: block;"});D.addEventListener("error",()=>D.remove()),A.append(D)}C&&"off"in C&&C.off?z=u("room_switch_off_target",this._hass,{name:C.name,off:C.off}):z=C?.name||u("room_switch_empty",this._hass)}v.append(w("li",{style:"display: flex; align-items: center; gap: 12px; font-size: 14px;"},...a?[]:[w("span",{textContent:String($+1),style:"width: 20px; color: var(--secondary-text-color);"})],A,p(z,a?c:"")))}),h.push(g,v)}let m=null;if(d.length){h.push(w("div",{textContent:u("room_switch_state_sync",this._hass),style:`${h.length?"margin-top: 16px; ":""}${n}`}));let g=w("ol",{style:s});for(let v of d){let E=w("span",{style:r}),C=F("mdi:sync");C.style.cssText="color: var(--secondary-text-color); --mdc-icon-size: 16px;",E.append(C);let $=Number(v.delay),A=$>0?u("room_switch_polls_after",this._hass,{delay:t($)}):u("room_switch_polls_immediately",this._hass),z=!l&&v.name&&v.name!==e.name?`${v.name} · ${A}`:A,T=Array.isArray(v.lights)&&v.lights.length?v.lights.join(", "):u("room_switch_bound_lights",this._hass),O=w("div",{style:"flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px;"},w("span",{textContent:T}),w("span",{textContent:z,style:o})),H=[E,O],D=v.config_id;if(this._hass?.user?.is_admin&&!l&&D){let k=u("room_switch_edit_sync",this._hass),R=w("button",{type:"button",title:k,ariaLabel:k,style:"background: none; border: 0; padding: 6px; cursor: pointer; color: var(--secondary-text-color); border-radius: 50%; flex: none; display: inline-flex; align-items: center; justify-content: center;",onclick:()=>{m?.close(),fn("automation",D)}},F("mdi:pencil-outline"));R.setAttribute("aria-label",k),H.push(R)}g.append(w("li",{style:"display: flex; align-items: center; gap: 12px; font-size: 14px;"},...H))}h.push(g)}let f=w("div",{style:"padding: 8px 24px"},...h),_=e.config_id,b=gn([this._hass?.user?.is_admin&&_?Xr(u("routine_edit_ha",this._hass),()=>{m?.close(),fn("automation",_)}):null,Ke(u("common_close",this._hass),()=>m?.close())]);m=Le({title:e.name,body:f,footer:b}),this._trackSheet(m)}_openRoutine(e){if(!this._zone)return;let t=document.createElement("scenic-zha-routine");t.setConfig({type:"custom:scenic-zha-routine",entity_id:e,zone_id:String(this._zone.zone_id),sheet:!0}),this._hass&&(t.hass=this._hass);let n=this._hass?.states?.[e]?.attributes?.friendly_name||e,s=Le({title:"",label:n,body:t});this._trackSheet(s),t.addEventListener("scenic-zha-close",()=>s.close()),Ze.add(t),s.addEventListener("close",()=>Ze.delete(t))}};var Bi=class extends ue{static properties={_setup:{state:!0},_order:{state:!0},_houses:{state:!0},_editing:{state:!0},_cur:{state:!0},_two:{state:!0},_noteKind:{state:!0},_sortGen:{state:!0}};static styles=[L`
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
    `,ae,ks,zt,Ts,fi,L`
      .head { display: flex; align-items: center; gap: 6px; margin: 24px 0 10px; min-height: 28px; }
      .left > .head:first-child { margin-top: 0; }
      h2 { flex: 1; margin: 0; font-size: 12px; font-weight: 600; line-height: 18px; letter-spacing: 0.08em;
           text-transform: uppercase; color: var(--secondary-text-color); }
    `];_retryTimer;_overviewSorter;_tries;_token;_built;_shown;_ro;_roomsAreasRef;_roomsStateTracker;_roomsWatchIds;_overviewScroll;_scrollTarget;_swipe;_left;_right;_roomsListEl;_roomTileCfgs;_detailCfgKey;_detailCfg;_appliedCfg;_pendingFocusPen;_pendingFocusRoomId;constructor(){super(),this._setup=null,this._order=[],this._houses=0,this._editing=!1,this._cur=null,this._two=void 0,this._noteKind=null,this._sortGen=0,this._retryTimer=null,this._overviewSorter=null,this._tries=0,this._token=null,this._built=null,this._shown=void 0,this._ro=null,this._roomsAreasRef=null,this._roomsStateTracker={_seen:null},this._roomsWatchIds=null,this._overviewScroll=null,this._scrollTarget=null,this._swipe=null,this._left=null,this._right=null,this._roomsListEl=null,this._roomTileCfgs=new Map,this._detailCfgKey=null,this._detailCfg=null,this._appliedCfg=new WeakMap,this._pendingFocusPen=!1,this._pendingFocusRoomId=null}_resetState(){this._retryTimer!=null&&clearTimeout(this._retryTimer),this._retryTimer=null,this._overviewSorter?.destroy(),this._overviewSorter=null,this._roomsListEl=null,this._tries=0,this._token=null,this._setup=null,this._built=null,this._shown=void 0,this._cur=null,this._order=[],this._houses=0,this._editing=!1,this._noteKind=null,this._roomTileCfgs.clear(),this._detailCfgKey=null,this._detailCfg=null,this._appliedCfg=new WeakMap,this._pendingFocusPen=!1,this._pendingFocusRoomId=null,this._roomsAreasRef=null,this._roomsStateTracker={_seen:null},this._roomsWatchIds=null,this._overviewScroll=null,this._scrollTarget=null,this._swipe=null}setConfig(e){super.setConfig(e),this.hasUpdated&&(this._resetState(),this._hass&&this._load())}firstUpdated(e){let t=this.renderRoot.querySelector(".app"),n=this.renderRoot.querySelector(".col");this._left=this.renderRoot.querySelector(".left"),this._right=this.renderRoot.querySelector(".right"),t?.addEventListener("scenic-zha-open",s=>{s.preventDefault();let r=s.detail;r?.id!=null&&this._open(String(r.id))}),n?.addEventListener("scenic-zha-back",s=>{s.stopPropagation(),this._back()}),this._right?.addEventListener("touchstart",this._swipeStart,{passive:!0}),this._right?.addEventListener("touchend",this._swipeEnd,{passive:!0}),this._right?.addEventListener("touchcancel",()=>{this._swipe=null},{passive:!0}),this._hass&&this._config&&this._load()}updated(e){if(this._overviewSorter?.sync(),this._pendingFocusPen&&(this._pendingFocusPen=!1,this._left?.querySelector(".head .pen")?.focus()),this._pendingFocusRoomId&&this._roomsListEl){let t=this._pendingFocusRoomId;this._pendingFocusRoomId=null,[...this._roomsListEl.children].find(s=>s.dataset?.id===t)?.focus()}if(this._setup){let t=this._current(),n=t?`room:${t.id}:${!!this._two}`:null;if(n!==this._shown){if(this._shown=n,this._right&&(this._right.scrollTop=0),t){if(!this._two){let s=this._scrollTarget||di(this._right);s&&(s.scrollTop=0)}}else if(!this._two&&this._overviewScroll!=null){let s=this._overviewScroll,r=this._scrollTarget||di(this._left);this._overviewScroll=null;let o=()=>{r&&(r.scrollTop=s)};o(),typeof requestAnimationFrame=="function"&&requestAnimationFrame(o)}}}}_onHass(e,t){!t&&e&&this._config&&this.hasUpdated&&this._load();for(let s of this.renderRoot?.querySelectorAll("scenic-zha-room-tile")??[])s.hass=e;let n=this.renderRoot?.querySelector("scenic-zha-room");if(n&&(n.hass=e),e){for(let s of Ie)s.setHass(e);for(let s of Ze)s.hass=e}this._maybeCheckRooms(e),t&&e&&(e.language!==t.language||e.locale?.language!==t.locale?.language)&&this.requestUpdate()}_maybeCheckRooms(e){e&&ai(e),Is(this,e,()=>[...new Set((I?.zones??[]).flatMap(t=>[t.light_entity_id,...(t.lamps??[]).map(n=>n.entity_id),...(t.plugs??[]).map(n=>n.entity_id)]).filter(Boolean))],!!I)}_editEsc=e=>{if(e.key==="Escape"&&this._editing&&!Re.size){let t=!!this._left?.contains(this.shadowRoot?.activeElement??null);this._editing=!1,t&&(this._pendingFocusPen=!0)}};connectedCallback(){super.connectedCallback(),this._ro?.disconnect(),this._ro=new ResizeObserver(()=>{let e=this.clientWidth>=870;e!==this._two&&(this._two=e)}),this._ro.observe(this),window.addEventListener("popstate",this._pop),window.addEventListener("keydown",this._editEsc),!(!this.hasUpdated||!this._hass||!this._config)&&(this._setup?_e(this._hass,this):this._token||this._load())}disconnectedCallback(){super.disconnectedCallback(),this._retryTimer!=null&&clearTimeout(this._retryTimer),this._retryTimer=null,this._token=null,this._overviewSorter?.destroy(),this._overviewSorter=null,this._roomsListEl=null,Ss(),Xe(this),this._ro?.disconnect(),window.removeEventListener("popstate",this._pop),window.removeEventListener("keydown",this._editEsc)}_load(){return ri(this,e=>e?(this._setup=e,this._built=null,this._roomsWatchIds=null,this._roomsStateTracker={_seen:null},this.isConnected!==!1&&this._hass&&_e(this._hass,this),this._build(),!0):!1,()=>{this._noteKind=this._hass?.config?.state!=="RUNNING"?"starting":"not_set_up"})}_sharedChanged(){if(this._setup&&!this._overviewSorter?.isDragging()){if(I&&I!==this._setup)this._setup=I,this._built=null,this._roomsWatchIds=null,this._roomsStateTracker={_seen:null};else if(!S.data)return;this._build();for(let e of this.renderRoot?.querySelectorAll("scenic-zha-room-tile")??[])e.refreshShared?.()}}_build(){if(!this._setup)return;let e=this._setup.zones||[];this._noteKind=e.length?null:"no_rooms";let t=Bt(Fr(e),S.data?.room_order,l=>String(l.zone_id)),n=e.filter(l=>l.umbrella),s=[...n,...t];this._cur&&!s.some(l=>String(l.zone_id)===this._cur.id)&&(this._cur=null);let r=s.map(l=>l.zone_id).join();if(r===this._built)return;this._built=r;let o=Pt(e);this._roomTileCfgs.clear();for(let l of s){let a=String(l.zone_id);this._roomTileCfgs.set(a,si(l,ht(l,o),e))}this._appliedCfg=new WeakMap,this._order=s,this._houses=n.length}_isAdmin(){return!!this._hass?.user?.is_admin}_applyCardConfig(e,t){if(!e||!t)return;let n=e;this._appliedCfg.get(n)!==t&&(this._appliedCfg.set(n,t),n.setConfig(t),this._hass&&(n.hass=this._hass))}_getDetailCfg(e){let t=`${e.id}:${!!this._two}`;if(this._detailCfgKey===t&&this._detailCfg)return this._detailCfg;let n={type:"custom:scenic-zha-room",zone_id:e.id,back:!this._two};return this._detailCfgKey=t,this._detailCfg=n,n}_bindRoomsList=e=>{let t=e??null;t!==this._roomsListEl&&(this._overviewSorter?.destroy(),this._overviewSorter=null,this._roomsListEl=t,t&&(this._overviewSorter=ft(t,()=>[...t.children],()=>!!(this._isAdmin()&&this._editing),n=>{let s=this.shadowRoot?.activeElement,r=this._editing&&s&&t.contains(s)?s.closest?.("[data-id]")?.dataset.id??null:null;if(r&&(this._pendingFocusRoomId=r),this._hass){let o=[...this._order.slice(0,this._houses).map(l=>String(l.zone_id)),...n];Ht(this._hass,{type:"set_room_order",order:o},l=>{l.room_order=o})}this._sortGen+=1},{handle:".handle",onDrop:()=>{this._sortGen+=1}}),this._overviewSorter.sync()))};_onPenClick=e=>{let t=this.shadowRoot?.activeElement===e.currentTarget;this._editing=!this._editing,t&&(this._pendingFocusPen=!0)};_current(){let e=this._order?.[0];return this._cur||(this._two&&e?{kind:"room",id:String(e.zone_id)}:null)}_open(e){if(!this._two){let n={...history.state&&typeof history.state=="object"?history.state:{},scenicZha:!0,room:String(e)};if(this._cur)history.replaceState(n,"");else{let s=di(this._left);this._scrollTarget=s,this._overviewScroll=s?s.scrollTop:window.scrollY||0,history.pushState(n,"")}}this._cur={kind:"room",id:String(e)}}_back(){let e=history.state;if(!this._two&&e?.scenicZha){history.back();return}this._cur=null}_swipeStart=e=>{let t=".strip[managing], input, textarea, select, ha-textfield, ha-select, .handle";if(this._swipe=null,e.touches.length!==1||this._editing||document.querySelector("scenic-zha-sheet"))return;let n=e.composedPath();if(n.some(o=>!!o?.matches?.(t)))return;let s=n.find(o=>!!o?.matches?.(".strip"));if(s&&s.scrollLeft>0)return;let r=e.touches[0];this._swipe={x:r.clientX,y:r.clientY,t:e.timeStamp}};_swipeEnd=e=>{let t=this._swipe;this._swipe=null;let n=e.changedTouches[0],s=this.renderRoot?.querySelector(".col");if(!t||!n||e.touches.length||!s)return;let r=n.clientX-t.x;if(r<72||Math.abs(n.clientY-t.y)>r/2||e.timeStamp-t.t>600)return;let o=l=>{for(let a of l.querySelectorAll("*")){let c=a.matches(".back")&&a.getClientRects().length?a:a.shadowRoot?o(a.shadowRoot):null;if(c)return c}return null};o(s)?.click()};_pop=()=>{Ss();let e=history.state;if(e?.scenicZha){e.room!=null&&(!this._cur||this._cur.kind!=="room"||this._cur.id!==String(e.room))&&(this._cur={kind:"room",id:String(e.room)});return}this._cur&&(this._cur=null)};_renderNote(){let e=this._noteKind;if(!e)return y`<div class="note" hidden></div>`;let t=e==="starting"?u("app_starting",this._hass):e==="not_set_up"?u("app_not_set_up",this._hass):u("app_no_rooms",this._hass),n=e==="starting"?[]:e==="not_set_up"?[[u("app_open_integration",this._hass),"/config/integrations/integration/scenic_zha"]]:[[u("app_configure_zha_groups",this._hass),"/config/zha/groups"],[u("app_open_integration",this._hass),"/config/integrations/integration/scenic_zha"]];return y`
      <div class="note">
        <div>${t}</div>
        ${n.length?y`<div class="note-links">
              ${n.map(([s,r])=>y`<a
                  href=${r}
                  @click=${o=>{o.preventDefault(),xs(r)}}
                >${s}</a>`)}
            </div>`:x}
      </div>
    `}_renderOverviewTile(e,t,n,s){let r=String(e.zone_id),o=this._roomTileCfgs.get(r)??null;if(t){let l=o;return Os({id:e.zone_id,icon:l?.icon||"mdi:lightbulb-group",name:l?.name||"",handleTitle:u("room_drag_to_reorder",this._hass),lang:this._hass,withHandle:n,focusable:n})}return y`<scenic-zha-room-tile
      ?house=${!!e.umbrella}
      ?sel=${!!(s&&s===r)}
      ${ne(l=>this._applyCardConfig(l,o))}
    ></scenic-zha-room-tile>`}render(){let e=this._noteKind,t=this._setup,n=this._isAdmin(),s=n&&this._editing,r=t?this._current():null,o=this._two&&r?r.id:null,l=this._order.slice(0,this._houses),a=this._order.slice(this._houses),c=u(s?"app_done_editing_order":"app_edit_order",this._hass);return y`
      ${this._renderNote()}
      <div class=${this._two?"app two":"app"} ?hidden=${!!e}>
        <div class="left" ?hidden=${!this._two&&!!this._cur}>
          ${t?y`
                ${l.length?y`<div class="house">
                      ${De(l,d=>String(d.zone_id),d=>this._renderOverviewTile(d,s,!1,o))}
                    </div>`:x}
                <div class="head">
                  <h2>${u("app_rooms",this._hass)}</h2>
                  ${n?y`<button
                        type="button"
                        class=${s?"pen done":"pen"}
                        title=${c}
                        aria-label=${c}
                        @click=${this._onPenClick}
                      >
                        ${s?c:y`<ha-icon icon="mdi:pencil"></ha-icon>`}
                      </button>`:x}
                </div>
                <div class="rooms" ${ne(this._bindRoomsList)}>
                  ${_t(this._sortGen,De(a,d=>String(d.zone_id),d=>this._renderOverviewTile(d,s,!0,o)))}
                </div>
              `:x}
        </div>
        <div class="right" ?hidden=${!this._two&&!this._cur}>
          <div class="col">
            ${r?_t(`${r.id}:${!!this._two}`,y`<scenic-zha-room
                    ${ne(d=>this._applyCardConfig(d,this._getDetailCfg(r)))}
                  ></scenic-zha-room>`):x}
          </div>
        </div>
      </div>
    `}},zi=class extends ue{static properties={_zoneId:{state:!0},_errorKey:{state:!0}};static styles=L`:host { display: block; }`;_retryTimer;_token;_tries;_roomCfgZoneId;_roomCfg;_appliedCfg;constructor(){super(),this._zoneId=null,this._errorKey=null,this._retryTimer=null,this._token=null,this._tries=0,this._roomCfgZoneId=null,this._roomCfg=null,this._appliedCfg=new WeakMap}_validate(e){let t=e;if(!t?.zone_id&&!t?.entity)throw new Error(u("app_card_choose_error",this._hass))}setConfig(e){this._validate(e),this._retryTimer!=null&&clearTimeout(this._retryTimer),this._retryTimer=null,this._config=e,this._zoneId=null,this._errorKey=null,this._roomCfgZoneId=null,this._roomCfg=null,this._appliedCfg=new WeakMap,this._token=null,this._tries=0,this._seen=null,this._watchIds=null,this._build(),this.requestUpdate()}disconnectedCallback(){super.disconnectedCallback(),this._retryTimer!=null&&clearTimeout(this._retryTimer),this._retryTimer=null,this._token=null}_onHass(e,t){let n=this.renderRoot?.querySelector("scenic-zha-room");n?n.hass=e:!this._token&&!this._zoneId&&this._build()}getCardSize(){return 6}_getRoomCfg(e){if(this._roomCfgZoneId===e&&this._roomCfg)return this._roomCfg;let t={type:"custom:scenic-zha-room",zone_id:e,embedded:!0};return this._roomCfgZoneId=e,this._roomCfg=t,t}_applyRoomConfig=e=>{if(!e||!this._zoneId)return;let t=e,n=this._getRoomCfg(this._zoneId);this._appliedCfg.get(t)!==n&&(this._appliedCfg.set(t,n),t.setConfig(n),this._hass&&(t.hass=this._hass))};render(){return this._zoneId?y`${_t(this._zoneId,y`<scenic-zha-room ${ne(this._applyRoomConfig)}></scenic-zha-room>`)}`:this._errorKey?y`<ha-card style="padding: 16px;">${u(this._errorKey,this._hass)}</ha-card>`:x}_build(){return ri(this,e=>{let t=e&&this._config?ve(e,this._config):null;return t?(this._errorKey=null,this._zoneId=String(t.zone_id),!0):!1},e=>{this._zoneId=null,this._errorKey=e?"app_room_not_found":"app_not_set_up"})}static async getStubConfig(e){let t=I||(e?await Oe(e).catch(()=>null):null);if(t?.zones?.length){let s=t.zones.find(r=>!r.umbrella)||t.zones[0];return{zone_id:String(s.zone_id)}}return{entity:Object.keys(e?.states||{}).find(s=>s.startsWith("light."))||""}}static getConfigElement(){return document.createElement("scenic-zha-light-card-editor")}},Di=class extends G{static properties={_config:{state:!0},_zones:{state:!0}};_hass;_zonesLoaded;_loadingZones;_zoneRetryTimer;_zoneLoadTries;_refreshedOnce;_schemaKey;_cachedSchema;_dataKey;_cachedData;constructor(){super(),this._config=null,this._zones=null,this._hass=null,this._zonesLoaded=!1,this._loadingZones=!1,this._zoneRetryTimer=null,this._zoneLoadTries=0,this._refreshedOnce=!1,this._schemaKey=null,this._cachedSchema=[],this._dataKey=null,this._cachedData={}}setConfig(e){this._config=e}disconnectedCallback(){super.disconnectedCallback(),this._zoneRetryTimer!=null&&clearTimeout(this._zoneRetryTimer),this._zoneRetryTimer=null}get hass(){return this._hass}set hass(e){let t=this._hass;this._hass=e,e&&!this._zonesLoaded&&!this._loadingZones&&!this._zoneRetryTimer&&this._zoneLoadTries<3&&this._loadZones(),this.requestUpdate("hass",t)}async _loadZones(){if(!this._hass||this._loadingZones)return;this._loadingZones=!0;let e=!this._refreshedOnce;this._refreshedOnce=!0;try{let t=await Oe(this._hass,e);this._zones=t?.zones||[],this._zonesLoaded=!0,this._zoneLoadTries=0}catch{this._zonesLoaded=!1,this._zoneLoadTries=(this._zoneLoadTries||0)+1,this._zoneLoadTries<3&&(this._zoneRetryTimer=setTimeout(()=>{this._zoneRetryTimer=null,this.isConnected&&!this._zonesLoaded&&!this._loadingZones&&this._loadZones()},5*1e3))}finally{this._loadingZones=!1}}_schema(){if(this._zones?.length){let e=Pt(this._zones);return[{name:"zone_id",selector:{select:{mode:"dropdown",options:this._zones.map(n=>({value:String(n.zone_id),label:ht(n,e).name}))}}}]}return[{name:"entity",selector:{entity:{filter:{domain:"light"}}}}]}_formData(){if(!this._config)return{};if(this._zones?.length){let e=ve({add_dashboard:!1,zones:this._zones},this._config);return{zone_id:e?String(e.zone_id):this._config.zone_id??""}}return{entity:this._config.entity??""}}_computeLabel=e=>({zone_id:u("app_card_editor_room",this._hass),entity:u("app_card_editor_light",this._hass)})[e.name]||e.name;_onValueChanged=e=>{if(!this._config)return;let n=e.detail?.value||{},{zone_id:s,entity:r,...o}=this._config,l={...o,type:this._config.type};n.zone_id?l.zone_id=n.zone_id:n.entity&&(l.entity=n.entity),this.dispatchEvent(new CustomEvent("config-changed",{detail:{config:l},bubbles:!0,composed:!0}))};willUpdate(e){if(!this._hass||!this._config)return;let t=this._zones?.length?`zones:${this._zones.map(r=>r.zone_id).join(",")}`:"entity";this._schemaKey!==t&&(this._schemaKey=t,this._cachedSchema=this._schema());let n=this._formData(),s=JSON.stringify(n);this._dataKey!==s&&(this._dataKey=s,this._cachedData=n)}render(){return!this._hass||!this._config?x:y`
      <ha-form
        .hass=${this._hass}
        .computeLabel=${this._computeLabel}
        .schema=${this._cachedSchema}
        .data=${this._cachedData}
        @value-changed=${this._onValueChanged}
      ></ha-form>
    `}};function Na({colour:i,log:e=console,maxErrors:t=3,maxMissStreak:n=12}){let s=k=>{let[R,M,B]=le(k);return M<.1?B=225:M<.4&&(M=.4),he(R,M,B)},r=k=>{let R=/^#([0-9a-f]{6})$/i.exec(k);return R?[0,2,4].map(M=>parseInt(R[1].slice(M,M+2),16)):null},o=(k,R)=>k.every((M,B)=>Math.abs(M-R[B])<=2),l=k=>Array.isArray(k)&&k.length>=3&&k.slice(0,3).every(R=>typeof R=="number"&&Number.isFinite(R)),a=[{tag:"hui-tile-card",props:["--tile-color"],find:k=>k.shadowRoot?.querySelector('ha-card[style*="--tile-color"]'),stateObj:k=>k._config?.entity?k.hass?.states?.[k._config.entity]:void 0,skip:k=>!!k._config?.color},{tag:"ha-state-control-light-brightness",props:["--control-slider-color","--control-slider-background"],find:k=>k.shadowRoot?.querySelector('ha-control-slider[style*="--control-slider-color"]'),stateObj:k=>k.stateObj,skip:()=>!1}],c={active:!1,backedOff:!1,reason:"",matched:0,missed:0,errors:0},d=0,h=new Map,p=new Set,m=new WeakMap,f=new WeakMap,_=new Set,b=200,g=new WeakSet,v=new Map,E=k=>{let R=k.slice(0,3).join(","),M=v.get(R);if(M!==void 0)return M;let B=i(k.slice(0,3));if(!l(B))throw new Error("colour() didn't return an rgb triple");v.size>500&&v.clear();let N=kt(B);return v.set(R,N),N};function C(k){c.backedOff||(c.backedOff=!0,c.reason=k,e.warn?.(`Scenic-ZHA: light cards are back in Home Assistant's own colours (${k}).`),A())}function $(k,R){if(!(!c.active||c.backedOff))try{if(k.skip(R))return;let M=k.find(R),B=k.stateObj(R),N=B?.attributes?.rgb_color;if(!M||!l(N))return;let W=s(N.slice(0,3)),Vt=Ve(B)||N;for(let et of k.props){let jt=M.style.getPropertyValue(et).trim(),Fi=f.get(M)?.[et];if(jt===Fi)continue;let Tn=r(jt);if(!Tn)continue;if(!o(Tn,W)){if(c.missed+=1,++d>=n)return C("Home Assistant's light colours changed");continue}c.matched+=1,d=0;let $n=E(Vt);if(m.set(M,{...m.get(M),[et]:jt}),f.set(M,{...f.get(M),[et]:$n}),!g.has(M)){if(g.add(M),_.size>=b){for(let Gt of _)Gt.deref()||_.delete(Gt);b=Math.max(200,_.size*2)}_.add(new WeakRef(M))}M.style.setProperty(et,$n)}}catch(M){let B=M instanceof Error?M.message:String(M);++c.errors>=t&&C(`errors: ${B}`)}}function A(){b=200;for(let k of _){let R=k.deref();if(R){g.delete(R);try{let M=m.get(R);for(let[B,N]of Object.entries(f.get(R)??{}))M&&B in M&&R.style.getPropertyValue(B).trim()===N&&R.style.setProperty(B,M[B]);m.delete(R),f.delete(R)}catch{}}}_.clear()}function z(k,R){let M=R?.prototype;if(!M||h.has(k.tag))return;if(typeof M.updated!="function"||typeof M.requestUpdate!="function"){e.warn?.(`Scenic-ZHA: ${k.tag} isn't what it used to be, so its colours are left alone.`);return}let B=Object.getOwnPropertyDescriptor(M,"updated")??null,N=M.updated,W=function(...Vt){try{return N.apply(this,Vt)}finally{$(k,this)}};Object.defineProperty(M,"updated",{value:W,writable:!0,configurable:!0}),h.set(k.tag,{proto:M,wrapper:W,previous:B})}function T(k){let R=h.get(k);!R||R.proto.updated!==R.wrapper||(h.delete(k),R.previous?Object.defineProperty(R.proto,"updated",R.previous):delete R.proto.updated)}function O(){let k=new Set(a.map(M=>M.tag)),R=(M,B)=>{if(!(B>40))for(let N of M.querySelectorAll("*")){let W=N;k.has(N.localName)&&typeof W.requestUpdate=="function"&&W.requestUpdate(),N.shadowRoot&&R(N.shadowRoot,B+1)}};try{R(document,0)}catch{}}function H(){if(!window.customElements||typeof WeakRef!="function")return!1;Object.assign(c,{active:!0,backedOff:!1,reason:"",errors:0}),d=0;for(let k of a){if(h.has(k.tag)||p.has(k.tag))continue;let R=customElements.get(k.tag);R?z(k,R):(p.add(k.tag),customElements.whenDefined(k.tag).then(()=>{p.delete(k.tag),!(!c.active||c.backedOff)&&(z(k,customElements.get(k.tag)),O())}))}return O(),!0}function D(){c.active=!1,A();for(let k of[...h.keys()])T(k);O()}return{enable:H,disable:D,status:()=>({...c})}}var Ia=/^\/(?:light|(?:home|lovelace)\/lights?)(?:\/|$)/;function Oa(i,e){if(typeof i!="string"||typeof e!="string"||!e.trim())return!1;let t=r=>r.replace(/\/+$/,"")||"/",n=t(i),s=t(e.trim());return s==="/"||n==="/"||n===s||n.startsWith(`${s}/`)?!1:Ia.test(n)}function Ka({win:i=window,loc:e=globalThis.location,hist:t=globalThis.history,makeEvent:n=(s,r)=>new CustomEvent(s,{detail:r})}={}){let s=!1,r=!1,o=null,l=()=>{if(!s||r||!o||!e||!Oa(e.pathname,o))return!1;r=!0;try{return t.replaceState(null,"",`${o}${e.search||""}`),i.dispatchEvent(n("location-changed",{replace:!0})),!0}finally{r=!1}},a=d=>{let h=typeof d=="string"?d.trim().replace(/\/+$/,""):"";return!h||!h.startsWith("/")||/^\/[\/\\]/.test(h)?(c(),!1):(o=h,s||(s=!0,i.addEventListener("location-changed",l),i.addEventListener("popstate",l)),l())},c=()=>{o=null,s&&(s=!1,i.removeEventListener("location-changed",l),i.removeEventListener("popstate",l))};return{enable:a,disable:c,check:l,status:()=>({active:s,target:o})}}var Qe={dashboardPath:null,redirectEnabled:!1,applyRedirect:null};async function Fa(){let i=await Lo();if(!i)return;let e=Na({colour:Ee}),t=Ka(),n=window;n.__scenicZhaRecolour=e,n.__scenicZhaOverviewRedirect=t;let s=!1,r=d=>{d!==s&&(s=d,d?e.enable():e.disable())},o=()=>{Qe.redirectEnabled&&Qe.dashboardPath?t.enable(Qe.dashboardPath):t.disable()};Qe.applyRedirect=o;let l=null,a=()=>{l?.(),l=null},c=(d=0)=>{a();let p=document.querySelector("home-assistant")?.hass?.connection||i.connection;p&&p.subscribeMessage(m=>{r(!!m.recolour_light_cards),Qe.redirectEnabled=!!m.redirect_overview_lights,Qe.dashboardPath=m.dashboard_path||null,o()},{type:`${P}/ui_options`}).catch(()=>{if(d<36){setTimeout(()=>c(d+1),5*1e3);return}l=ys(()=>{l=null,c(0)})})};c()}async function Lo(){for(let i=0;i<120;i++){let t=document.querySelector("home-assistant")?.hass;if(t?.connection&&t.user)return t;await new Promise(n=>setTimeout(n,1e3))}return null}async function Ua(){let i=await Lo();if(!i?.user?.is_admin)return;let e=null;for(let n=0;n<20&&!e;n++)e=await Oe(i,!1,{preload:!1}).catch(()=>null),e||await new Promise(s=>setTimeout(s,15e3));if(!e?.add_dashboard)return;let{claimed:t}=await i.callWS({type:`${P}/claim_dashboard`}).catch(()=>({claimed:!1}));if(t)try{let n=await i.callWS({type:"lovelace/dashboards/list"});for(let o of n)if((await i.callWS({type:"lovelace/config",url_path:o.url_path}).catch(()=>null))?.strategy?.type===is)return;let r=n.some(o=>o.url_path==="lights")||i.panels?.lights?"scenic-zha-lights":"lights";await i.callWS({type:"lovelace/dashboards/create",url_path:r,allow_single_word:!0,mode:"storage",title:"Lights",icon:"mdi:lamps",show_in_sidebar:!0,require_admin:!1}),await i.callWS({type:"lovelace/config/save",url_path:r,config:{strategy:{type:is}}}),Qe.dashboardPath=`/${r}`,Qe.applyRedirect?.()}catch{i.callWS({type:`${P}/claim_dashboard`,release:!0}).catch(()=>{})}}function Po(){let i=window;i.scenicZhaUiOptionsFollowing||(i.scenicZhaUiOptionsFollowing=!0,Fa()),i.scenicZhaAddingDashboard||(i.scenicZhaAddingDashboard=!0,Ua())}var yt=class extends ue{static properties={_dragging:{state:!0}};_pending;_dragged;_propBase;_viewState;constructor(){super(),this._dragging=null,this._pending=null,this._dragged=null,this._propBase=null,this._viewState=null}get _barConfig(){return this._config||{entity:""}}_validate(e){let t=e;if(!t?.entity||typeof t.entity!="string")throw new Error("entity must be a light entity_id")}setConfig(e){this._settle(),this._clearDragged(),this._propBase=null,super.setConfig(e)}getCardSize(){return 2}get _members(){let e=this._barConfig;return Array.isArray(e.member_entities)&&e.member_entities.length?e.member_entities:null}_lightIds(){return[...new Set([this._barConfig.entity,...this._members||[]])]}_watching(){let e=this._barConfig;return[...new Set([e.entity,...this._members||[],e.select_entity_id].filter(t=>!!t))]}connectedCallback(){super.connectedCallback(),ut.add(this)}disconnectedCallback(){super.disconnectedCallback(),queueMicrotask(()=>{this.isConnected||(ut.delete(this),this._settle(),this._clearDragged(),this._dragging=null,this._propBase=null)})}refreshShared(){this.requestUpdate()}_update(){this.requestUpdate()}_activeScene(){let e=this._barConfig;return!e.zone_id&&!e.select_entity_id?Ne.get(e.entity)?.scene||mt(e.entity):Ye(this._hass,e.zone_id??null,e.select_entity_id??null,e.scenes??null)}_memberSignify(e){return xi(this._barConfig,e)}_memberDimmable(e,t){return vi(this._barConfig,e,t)}_memberMinBri(e,t){return Ms(this._barConfig,e,t)}_onDimmableMembers(){if(!this._members||!this._hass)return[];let e=[];for(let t of this._members){let n=this._hass.states[t];!Ae(t,n)&&n?.state==="on"&&this._memberDimmable(t,n)&&typeof n.attributes?.brightness=="number"&&e.push({id:t,state:n,bri:n.attributes.brightness})}return e}_selectState(){let e=this._barConfig.select_entity_id;return e?this._hass?.states[e]?.state??null:null}_clearDragged(){this._dragged?.timer!=null&&clearTimeout(this._dragged.timer),this._dragged=null}_startDragHold(e,t,n){this._settle(),this._clearDragged();let s=new Map(t.map(r=>[r,this._hass?.states[r]]));this._dragged={pct:e,watch:t,targets:n,seen:s,narrowed:!1,timer:setTimeout(()=>{this._dragged=null,this.requestUpdate()},5e3)}}_callLight(e,t,n){if(!this._hass)return;let s=this._hass,r=this._dragged,o=this._propBase;te(s.callService("light",e,t,n),l=>{let a=!1;r&&this._dragged===r&&(this._clearDragged(),a=!0),o&&this._propBase===o&&(this._propBase=null,a=!0);let c=typeof n?.entity_id=="string"?n.entity_id:null;c&&(!this._members||c!==this._barConfig.entity)&&ge(l)?de(s,c):a&&this.requestUpdate()})}_applyBrightness(e){if(!this._hass)return;let t=so(this._barConfig,this._hass.states,e,{pending:!!this._pending,propBase:this._propBase});if(t.kind==="noop"){t.propBase!==void 0&&(this._propBase=t.propBase,t.propBase&&this._clearDragged());return}if(this._propBase=t.propBase,t.kind==="single"){this._startDragHold(t.clampedPct,t.watch,t.watchTargets),this._callLight("turn_on",{brightness:t.brightness},{entity_id:t.entityId});return}this._startDragHold(t.clampedPct,t.ids,t.targets);for(let n of t.groups)this._callLight("turn_on",{brightness:n.brightness},{entity_id:n.entityIds.length===1?n.entityIds[0]:n.entityIds})}_snapshot(){return io(this._barConfig.entity,this._members,this._hass?.states)}_toggle(){if(!this._hass)return;let e=this._hass,t=this._barConfig,{unavailable:n,actualOn:s}=this._snapshot();if(n)return;let r=!(this._pending?.on??s);this._settle(),this._clearDragged(),this._propBase=null;let o=new Map(this._lightIds().map(c=>[c,e.states[c]])),l={on:r,seen:o,timer:setTimeout(()=>{this._settle(),this.requestUpdate()},5e3)};this._pending=l,te(e.callService(t.entity.split(".")[0],r?"turn_on":"turn_off",{},{entity_id:t.entity}),c=>{this._pending===l&&this._settle(),!this._members&&ge(c)?de(e,t.entity):this.requestUpdate()});let a=Array.isArray(t.plug_entities)?t.plug_entities.filter(Boolean):[];a.length&&te(e.callService("switch",r?"turn_on":"turn_off",{},{entity_id:a.length===1?a[0]:a})),this.requestUpdate()}_settle(){this._pending?.timer!=null&&clearTimeout(this._pending.timer),this._pending=null}_syncPropBase(){let e=this._propBase;if(!e)return;let t=this._onDimmableMembers(),n=t.length===e.baseline.size&&t.every(({id:r})=>e.baseline.has(r));if(e.selectState!==this._selectState()||!n){this._propBase=null;return}let s=Date.now()-e.at>5e3;for(let{id:r,bri:o}of t){let l=e.sent.get(r);if(l!==void 0&&Math.abs(o-l)<=Ut){e.reported.add(r);continue}let a=e.prior.get(r)||[];if(e.reported.has(r)||s||!a.some(c=>Math.abs(o-c)<=Ut)){this._propBase=null;return}}}_name(){let e=this._barConfig;return e.name||this._hass?.states[e.entity]?.attributes?.friendly_name||e.entity}_icon(e){let t=this._barConfig;return t.icon?t.icon:e.useGroupCounts?e.unavailable?"mdi:lightbulb-group-off-outline":"mdi:lightbulb-group":e.entityState?.attributes?.icon?e.entityState.attributes.icon:t.plug?"mdi:power-socket-eu":e.unavailable?e.unresponsive?"mdi:lightbulb-alert-outline":"mdi:lightbulb-off-outline":e.actualOn?"mdi:lightbulb":"mdi:lightbulb-outline"}_reconcileAndBuildState(){let e=this._barConfig,t=this._snapshot(),{entityState:n,availableMembers:s,onMembers:r,unavailable:o,actualOn:l}=t,a=this._lightIds();o?(this._settle(),this._clearDragged(),this._dragging=null,this._propBase=null):this._syncPropBase();let c=r.map(T=>T.attributes?.brightness).filter(T=>typeof T=="number");!c.length&&l&&n?.state==="on"&&typeof n.attributes?.brightness=="number"&&(c=[n.attributes.brightness]);let d=c.length?Math.max(1,Math.round(c.reduce((T,O)=>T+O,0)/c.length/255*100)):0;if(this._hass){let T=s.length?s.every(D=>D.state==="on"):l,O=this._pending&&a.some(D=>this._hass?.states[D]!==this._pending?.seen.get(D)),H=this._pending&&(this._pending.on?T:!l);if(O&&H?this._settle():O&&this._pending&&!this._pending.narrowed&&(this._pending.narrowed=!0,this._pending.timer!=null&&clearTimeout(this._pending.timer),this._pending.timer=setTimeout(()=>{this._settle(),this.requestUpdate()},Rs)),this._dragged){let{watch:D,seen:k,targets:R}=this._dragged,M=D.filter(B=>{let N=this._hass?.states[B];if(!N||N===k.get(B))return!1;let W=R.get(B);return typeof W!="number"?!0:N.state==="on"&&typeof N.attributes?.brightness=="number"&&Math.abs(N.attributes.brightness-W)<=Ut}).length;M>=D.length?this._clearDragged():M>0&&!this._dragged.narrowed&&(this._dragged.narrowed=!0,this._dragged.timer!=null&&clearTimeout(this._dragged.timer),this._dragged.timer=setTimeout(()=>{this._dragged=null,this.requestUpdate()},Rs))}}let h=this._pending,p=o||h?null:this._dragging??this._dragged?.pct??null,m=o?!1:h?h.on:l||p!=null,f=e.plug||o?null:this._activeScene(),{rgb:_,gradient:b}=e.plug?{rgb:V,gradient:[]}:On(f,l?n:null,r),g=ie(_)||[...V],v=Array.isArray(b)?b.map(ie).filter(T=>T!==null):[],E=(this._members||[e.entity]).some(T=>this._memberDimmable(T,this._hass?.states[T])),C=this._name(),$=this._icon(t),A=null;if(m){let T=f?Te(f):null;A=(T?.length?Ce(T,{raw:f?.kind==="effect"}):Ce([g],{raw:!0}))["--tint"]??null}let z=m&&v.length>=2?`linear-gradient(90deg, ${v.map(T=>`rgb(${T})`).join(", ")})`:null;return{...t,pending:h,dragged:p,pct:d,shownOn:m,scene:f,rgb:g,gradient:v,onCount:r.length,availCount:s.length,dimmable:E,name:C,icon:$,tint:A,sliderFill:z}}willUpdate(e){this._config?this._viewState=this._reconcileAndBuildState():this._viewState=null}_onSliderInput(e){let t=e.currentTarget;this._dragging=Number(t.value)}_onSliderChange(e){if(!this._hass)return;let t=e.currentTarget;this._applyBrightness(Number(t.value)),this._dragging=null}},Ni=class extends yt{static styles=[ae,be,Nt,L`
      :host {
        display: block;
        --light-rgb: ${we(V.join(", "))};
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
    `,_i,L`
      [hidden] {
        display: none !important;
      }
    `];_onBackClick(){this.dispatchEvent(new CustomEvent("scenic-zha-back",{bubbles:!0,composed:!0}))}_onToggleClick(e){e.stopPropagation(),this._viewState?.unavailable||this._toggle()}render(){if(!this._config)return x;let e=this._barConfig,t=this._viewState??this._reconcileAndBuildState(),{unavailable:n,unresponsive:s,useGroupCounts:r,offlineCount:o,actualOn:l,pending:a,dragged:c,pct:d,shownOn:h,rgb:p,dimmable:m,name:f,icon:_,tint:b,sliderFill:g}=t,v=n?s?u("state_not_responding",this._hass):u("state_unavailable",this._hass):r&&o>0?u(o===1?"state_light_offline":"state_lights_offline",this._hass,{n:o}):"",E=this._dragging!=null&&!n?this._dragging:n?0:c??(a?.on===!1?0:l?d:0),C=this._dragging!=null&&!n?null:E||1,$=["hd",h?"on":"",n?"unavailable":"",this._dragging!=null?"adj":"",m?"":"plain"].filter(Boolean).join(" "),A={"--light-rgb":p.join(", "),"--bulb-ink":Be(p),"--slider-fill":g,"--tint":b};return y`
      <div class=${$} style=${j(A)}>
        <div class="top">
          ${e.back?y`<button type="button" class="back" aria-label=${u("common_back",this._hass)} @click=${this._onBackClick}><ha-icon icon="mdi:arrow-left"></ha-icon></button>`:x}
          <button
            type="button"
            class="badge light"
            ?disabled=${n}
            aria-pressed=${String(h)}
            aria-label=${u("state_toggle_name",this._hass,{name:f})}
            @click=${this._onToggleClick}
          >
            <ha-icon class="room-ic" icon=${_}></ha-icon>
          </button>
          <div class="head-meta">
            <div class="name">${f}</div>
            <div class="sub" ?hidden=${!v}>${v}</div>
          </div>
        </div>
        <input
          type="range"
          min="1"
          max="100"
          step="1"
          ?hidden=${!m}
          ?disabled=${n}
          aria-label=${u("state_brightness_of_name",this._hass,{name:f})}
          aria-valuetext=${n?u("state_unavailable",this._hass):h?`${E}%`:u("state_off",this._hass)}
          value=${C!=null?String(C):x}
          .value=${C!=null?U(String(C)):x}
          style=${`--pct: ${E}%`}
          @input=${this._onSliderInput}
          @change=${this._onSliderChange}
        />
      </div>
    `}};var Ii=class extends yt{static styles=[ae,be,zt,L`
      :host {
        display: block;
        height: 100%;
        --light-rgb: ${we(V.join(", "))};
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
    `];_drag;_pct;_wiredCard;constructor(){super(),this._drag=null,this._pct=0,this._wiredCard=null}_activeScene(){return mt(this._barConfig.entity)}setConfig(e){this._clearDragTimer(),this._drag?.parent&&(this._drag.parent._lock=!1),this._drag=null,super.setConfig(e)}_clearDragTimer(){this._drag?.timer!=null&&clearTimeout(this._drag.timer),this._drag&&(this._drag.timer=null)}disconnectedCallback(){this._clearDragTimer(),this._drag?.parent&&(this._drag.parent._lock=!1),this._drag=null,super.disconnectedCallback()}_wireDrag(e){let t=s=>{s.timer=null,s.locked=!0;try{e.setPointerCapture(s.id)}catch{}s.parent=this.parentElement,s.parent&&(s.parent._lock=!0)};e.addEventListener("pointerdown",s=>{if(this._barConfig.plug)return;let r=this._barConfig.entity,o=s.target;if(this._drag||this.hasAttribute("editing")||s.button!==0||o?.closest(".light, .sr-dim")||e.classList.contains("unavailable")||!this._memberDimmable(r,this._hass?.states[r]))return;let l={id:s.pointerId,touch:s.pointerType==="touch",x:s.clientX,y:s.clientY,h:e.getBoundingClientRect().height,start:this._pct||0,locked:!1,timer:null};l.touch&&(l.timer=setTimeout(()=>{this._drag===l&&t(l)},250)),this._drag=l}),e.addEventListener("touchmove",s=>{this._drag?.locked&&s.preventDefault()},{passive:!1}),e.addEventListener("contextmenu",s=>{this._drag?.locked&&s.preventDefault()}),e.addEventListener("pointermove",s=>{let r=this._drag;if(!r||s.pointerId!==r.id)return;let o=s.clientX-r.x,l=s.clientY-r.y;if(!r.locked){if(Math.hypot(o,l)<8)return;if(r.touch){r.timer!=null&&clearTimeout(r.timer),this._drag=null;return}if(Math.abs(o)>=Math.abs(l)){this._drag=null;return}t(r)}this._dragging=Math.max(1,Math.min(100,Math.round(r.start-l/r.h*100)))});let n=s=>{let r=this._drag;if(!r||s.pointerId!==r.id||(r.timer!=null&&clearTimeout(r.timer),this._drag=null,!r.locked))return;r.parent&&(r.parent._lock=!1);let o=this._dragging;if(this._dragging=null,o==null)return;let l=a=>a.stopImmediatePropagation();e.addEventListener("click",l,{capture:!0,once:!0}),setTimeout(()=>e.removeEventListener("click",l,!0),0),s.type==="pointerup"&&this._hass&&this._applyBrightness(o)};e.addEventListener("pointerup",n),e.addEventListener("pointercancel",n)}_onLightClick(e){e.stopPropagation();let t=this._viewState;this.hasAttribute("editing")||t?.unavailable||this._toggle()}_openTile(){if(this.hasAttribute("editing"))return;let e=this._barConfig;if(e.plug){this.dispatchEvent(new CustomEvent("hass-more-info",{bubbles:!0,composed:!0,detail:{entityId:e.entity}}));return}this.dispatchEvent(new CustomEvent("scenic-zha-open-light",{bubbles:!0,composed:!0,detail:{entity_id:e.entity}}))}_onMetaClick(e){e.stopPropagation(),this._openTile()}_onCardClick(e){e.target?.closest(".light, .sr-dim")||(e.stopPropagation(),this._openTile())}_onSrDimKeyDown(e){(e.key==="ArrowUp"||e.key==="ArrowRight"||e.key==="ArrowDown"||e.key==="ArrowLeft"||e.key==="PageUp"||e.key==="PageDown"||e.key==="Home"||e.key==="End")&&e.stopPropagation()}updated(e){super.updated(e);let t=this.renderRoot.querySelector(".lt");t&&t!==this._wiredCard&&(this._wiredCard=t,this._wireDrag(t))}render(){if(!this._config)return x;let e=this._barConfig,t=this._viewState??this._reconcileAndBuildState(),{entityState:n,unavailable:s,unresponsive:r,actualOn:o,pending:l,dragged:a,pct:c,shownOn:d,rgb:h,name:p,icon:m}=t,f=!!e.plug,_=!f&&this._memberDimmable(e.entity,n),b=_?a??c:0;this._pct=o?c:0;let g=this._dragging!=null&&!s?this._dragging:s?0:a??(l?.on===!1?0:o?c:0),v=this._dragging!=null&&!s?null:g||1,E=s?r?u("state_not_responding",this._hass):u("state_unavailable",this._hass):d?b?`${b}%`:u("state_on",this._hass):u("state_off",this._hass),C=["lt",f?"plug":"",_?"dim":"",d?"on":"",s?"unavailable":"",this._dragging!=null?"adj":""].filter(Boolean).join(" "),$={"--light-rgb":h.join(", "),"--bulb-ink":Be(h),"--lvl-f":String((b?Math.max(4,b):100)/100)};return y`
      <div class=${C} style=${j($)} @click=${this._onCardClick}>
        <span class="lv"></span>
        <button
          type="button"
          class="badge bulb light"
          ?disabled=${s}
          aria-pressed=${String(d)}
          aria-label=${u("state_toggle_name",this._hass,{name:p})}
          @click=${this._onLightClick}
        >
          <ha-icon class="lamp-ic" icon=${m}></ha-icon>
        </button>
        <button
          type="button"
          class="meta"
          aria-label=${u("state_open_name",this._hass,{name:p})}
          @click=${this._onMetaClick}
        >
          <span class="name">${p}</span>
          <span class="state">${E}</span>
        </button>
        ${_&&!s?y`
              <input
                type="range"
                class="sr-dim"
                min="1"
                max="100"
                step="1"
                value=${v!=null?String(v):x}
                .value=${v!=null?U(String(v)):x}
                aria-label=${u("state_brightness_of_name",this._hass,{name:p})}
                aria-valuetext=${d?`${g}%`:u("state_off",this._hass)}
                @input=${this._onSliderInput}
                @change=${this._onSliderChange}
                @keydown=${this._onSrDimKeyDown}
                @click=${A=>A.stopPropagation()}
                @pointerdown=${A=>A.stopPropagation()}
              />
            `:x}
        <slot></slot>
      </div>
    `}};var Oi=class extends yt{static styles=[ae,be,Nt,_n,L`
      :host {
        display: block;
        --light-rgb: ${we(V.join(", "))};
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
    `,_i,L`
      [hidden] {
        display: none !important;
      }
    `];_onLightClick(e){e.stopPropagation(),this._viewState?.unavailable||this._toggle()}_openRoom(){this.dispatchEvent(new CustomEvent("scenic-zha-open",{bubbles:!0,composed:!0,detail:{kind:"room",id:this._barConfig.zone_id}}))}_onOpenClick(e){e.stopPropagation(),this._openRoom()}_onCardClick(e){let t=e.target;t?.closest(".light")||t?.closest("input")||(e.stopPropagation(),this._openRoom())}_onSliderClick(e){e.stopPropagation()}render(){if(!this._config)return x;let e=this._barConfig,t=this._viewState??this._reconcileAndBuildState(),{unavailable:n,actualOn:s,pending:r,dragged:o,pct:l,shownOn:a,rgb:c,dimmable:d,name:h,icon:p,tint:m,sliderFill:f}=t,_=this._dragging!=null&&!n?this._dragging:n?0:o??(r?.on===!1?0:s?l:0),b=this._dragging!=null&&!n?null:_||1,g=As(t,{house:!!e.umbrella,lang:this._hass}),v=["tl",a?"on":"",n?"unavailable":"",this._dragging!=null?"adj":"",d?"":"plain"].filter(Boolean).join(" "),E={"--light-rgb":c.join(", "),"--bulb-ink":Be(c),"--slider-fill":f,"--tint":m};return y`
      <div class=${v} style=${j(E)} @click=${this._onCardClick}>
        <div class="top">
          <button
            type="button"
            class="badge light"
            ?disabled=${n}
            aria-pressed=${String(a)}
            aria-label=${u("state_toggle_name",this._hass,{name:h})}
            @click=${this._onLightClick}
          >
            <ha-icon class="room-ic" icon=${p}></ha-icon>
          </button>
          <button
            type="button"
            class="open"
            aria-label=${u("state_open_name",this._hass,{name:h})}
            @click=${this._onOpenClick}
          >
            <span class="meta">
              <span class="name">${h}</span>
              <span class="sub">${g}</span>
            </span>
          </button>
        </div>
        <input
          type="range"
          min="1"
          max="100"
          step="1"
          ?hidden=${!d}
          ?disabled=${n}
          aria-label=${u("state_brightness_of_name",this._hass,{name:h})}
          aria-valuetext=${n?u("state_unavailable",this._hass):a?`${_}%`:u("state_off",this._hass)}
          value=${b!=null?String(b):x}
          .value=${b!=null?U(String(b)):x}
          style=${`--pct: ${_}%`}
          @click=${this._onSliderClick}
          @input=${this._onSliderInput}
          @change=${this._onSliderChange}
        />
      </div>
    `}};var Ki=class extends ue{static styles=[ae,L`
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
    `];static properties={_scene:{state:!0},_pickedActive:{state:!0},_imgFailed:{state:!0},_imgReady:{state:!0},_pendingPaused:{state:!0}};_imgUrl;_picked;_pickedToken;_pickedKey;_sceneKey;constructor(){super(),this._scene=null,this._pickedActive=!1,this._imgFailed=!1,this._imgReady=!1,this._pendingPaused=null,this._imgUrl=null,this._picked=null,this._pickedToken=null,this._pickedKey=null,this._sceneKey=null}get _tileConfig(){return this._config}_validate(e){let t=e;if(!t?.scene||typeof t.scene.key!="string"||!t.scene.key)throw new Error("scene with key is required");let n={...t.scene,name:t.scene.name||t.scene.key},s=$e(n);s!==this._imgUrl&&(this._imgUrl=s,this._imgFailed=!1,this._imgReady=!!(s&&J.has(s))),this._scene=n}getCardSize(){return 2}get scene(){return this._scene}get _lamp(){return this._tileConfig?.target?.kind==="lamp"?this._tileConfig.target.entity_id:null}connectedCallback(){super.connectedCallback(),cn.add(this)}disconnectedCallback(){super.disconnectedCallback(),queueMicrotask(()=>{this.isConnected||(cn.delete(this),this._settle())})}refreshShared(){this._pendingPaused=null,this.requestUpdate()}_update(){this.requestUpdate()}_onHass(e,t){this._pendingPaused=null}_watching(){let e=this._tileConfig;return e?[...new Set([e.select_entity_id,e.room_light,e.dynamic_switch,this._lamp,...Array.isArray(e.member_entities)?e.member_entities:[]].filter(t=>!!t))]:[]}_unavailable(){let e=this._tileConfig;if(!e||!this._hass)return!1;let t=this._lamp;if(t)return Ae(t,this._hass.states[t]);let n=Array.isArray(e.member_entities)&&e.member_entities.length?e.member_entities:null;if(n&&n.every(r=>Ae(r,this._hass?.states[r])))return!0;let s=e.room_light;return s?n?Q(this._hass.states[s]):Ae(s,this._hass.states[s]):!1}_marked(){let e=this._tileConfig,t=this._scene;if(!e||!t||!this._hass||this._unavailable())return!1;let n=this._lamp;if(n)return S.data?.lamp_scenes?.[n]?.key===t.key&&this._hass.states[n]?.state==="on";let s=e.select_entity_id,r=s?this._hass.states[s]:void 0,o=e.room_light;return!!(r&&!Q(r)&&r.state===t.name&&(!o||this._hass.states[o]?.state==="on"))}_paused(){let e=this._tileConfig,t=this._scene;if(!e||!t||!In(t)||!this._hass)return null;if(this._lamp){let r=S.data?.lamp_scenes?.[this._lamp];return r?.can_pause?!!r.paused:null}let s=e.dynamic_switch?this._hass.states[e.dynamic_switch]?.state:void 0;return s==="on"||s==="off"?s==="off":null}_onPauseClick(e){e.stopPropagation(),this._pause()}_pause(){let e=this._tileConfig;if(!e||!this._hass||this._unavailable())return;let t=this._paused();if(t===null)return;this._pendingPaused=!t;let n=this._lamp,s=n?this._hass.callWS({type:`${P}/set_playing`,zone_id:String(e.zone_id??""),entity_id:n,playing:t}):e.dynamic_switch?this._hass.callService("switch",t?"turn_on":"turn_off",{},{entity_id:e.dynamic_switch}):null;s&&te(s,r=>{this._pendingPaused=null,n&&ge(r)&&this._hass?de(this._hass,n,{report:!1}):this.requestUpdate()})}_onMainClick(e){e.stopPropagation(),this._press()}_onCardClick(e){e.target?.closest(".pp")||(e.stopPropagation(),this._press())}_press(){let e=this._tileConfig,t=this._scene;if(!e||!t||!this._hass||this.hasAttribute("editing")||this._unavailable())return;let n=this._lamp,s=Array.isArray(e.member_entities)?e.member_entities:null,r=n||(s?.length===1?s[0]:null),o=n||String(e.zone_id??e.select_entity_id??""),l=Ne.get(o);l&&l!==this&&(l._settle(!1),l._update()),this._pickedKey=o,Ne.set(o,this),this._picked!=null&&clearTimeout(this._picked);let a=this._pickedToken={};this._pickedActive=!0,this._picked=setTimeout(()=>{this._settle(),this.requestUpdate()},5e3);let c=n?this._hass.callWS({type:`${P}/start_lamp_scene`,zone_id:String(e.zone_id??""),entity_id:n,scene_key:t.key}):t.scene_entity_id?this._hass.callService("scene","turn_on",{},{entity_id:t.scene_entity_id}):e.select_entity_id?this._hass.callService(P,"activate_scene",{scene:t.key},{entity_id:e.select_entity_id}):null;c&&te(c,d=>{this._pickedToken===a&&this._settle(),r&&ge(d)&&this._hass?de(this._hass,r,{report:!1}):this.requestUpdate()}),this.requestUpdate(),bs(o)}_settle(e=!0){this._picked!=null&&clearTimeout(this._picked),this._picked=null,this._pickedToken=null,this._pickedActive=!1;let t=this._pickedKey;t&&Ne.get(t)===this&&(Ne.delete(t),e&&bs(t))}_onImgLoad(){this._imgUrl&&(J.add(this._imgUrl),this._imgReady=!0)}_onImgError(){this._imgUrl&&(this._imgFailed=!0)}willUpdate(e){if(!this._scene||!this._hass)return;this._unavailable()&&this._settle(),this._marked()&&this._settle()}updated(e){if(this._imgUrl&&!this._imgFailed&&!this._imgReady){let t=this.renderRoot.querySelector(".photo");t?.complete&&t.naturalWidth>0&&(J.add(this._imgUrl),this._imgReady=!0)}}render(){let e=this._tileConfig,t=this._scene;if(!e||!t)return x;let n=Te(t),s=t.kind==="effect",r=Et(t),o=Ce(n,{raw:s,bri:r}),l=!!this._hass,a=l?this._unavailable():!1,c=l?this._marked():!1,d=l&&!a&&(c||this._pickedActive),h="";if(l&&t.kind==="smart"){let A=e.select_entity_id,z=A?this._hass?.states[A]:void 0,T=typeof z?.attributes?.smart_scene_slot=="string"?z.attributes.smart_scene_slot:"";h=t.slot_label||(c?T:"")||""}let p=!l||a?null:this._paused(),m=p===null?null:this._pendingPaused??p,f=m===null?"":m?u("scene_play",this._hass):u("scene_pause",this._hass),_=m?"mdi:play":"mdi:pause",b=!!(this._imgUrl&&!this._imgFailed),g=b&&(this._imgReady||(this._imgUrl?J.has(this._imgUrl):!1)),v=b?null:Ct(t),E=this.hasAttribute("editing"),C=a?u("scene_title_unavailable",this._hass,{name:t.name}):d?u("scene_title_current",this._hass,{name:t.name}):t.name,$=["t",d?"run":"",a?"unavailable":"",b?"img":"",h?"step":"",m!==null?"dyn":""].filter(Boolean).join(" ");return y`
      <div class=${$} style=${j(o)} @click=${this._onCardClick}>
        <button
          type="button"
          class="t-main"
          ?disabled=${a&&!E}
          aria-pressed=${String(d)}
          title=${C}
          @click=${this._onMainClick}
        >
          <div class="med">
            <img
              class=${g?"photo ready":"photo"}
              alt=""
              width="56"
              height="56"
              ?hidden=${!b}
              src=${b&&this._imgUrl?this._imgUrl:x}
              @load=${this._onImgLoad}
              @error=${this._onImgError}
            />
            <ha-icon class="icon" icon=${v??x}></ha-icon>
          </div>
          <div class="meta">
            <span class="name">${t.name}</span>
            <span class="now">${h}</span>
          </div>
        </button>
        <button
          type="button"
          class="pp"
          ?disabled=${a}
          aria-label=${f||x}
          title=${f||x}
          @click=${this._onPauseClick}
        >
          <ha-icon icon=${_}></ha-icon>
        </button>
        <slot></slot>
      </div>
    `}};var Cn=window;Cn.__scenicZhaStrategy=pn;var Wa=[["ll-strategy-dashboard-scenic-zha",pn],["scenic-zha-light-card",zi],["scenic-zha-light-card-editor",Di],["scenic-zha-light-bar",Ni],["scenic-zha-light-tile",Ii],["scenic-zha-room",Hi],["scenic-zha-scene-tile",Ki],["scenic-zha-app",Bi],["scenic-zha-room-tile",Oi],["scenic-zha-routine",Li],["scenic-zha-sheet",ui],["scenic-zha-light-picker",Sn],["scenic-zha-scene-editor",Ot],["scenic-zha-add-scene",Kt]];for(let[i,e]of Wa)customElements.get(i)||customElements.define(i,e);Cn.customCards=Cn.customCards||[];Cn.customCards.some(i=>i.type==="scenic-zha-light-card")||Cn.customCards.push({type:"scenic-zha-light-card",name:"Scenic-ZHA Light",description:"One room: on/off, brightness and scenes.",preview:!0});Po();})();
