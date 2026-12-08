#!/usr/bin/env node
// The web check: does this site load and run? A project's background work
// uses it when its check is "web" (mind/workspace.py check_command).
//
//   node web.js [folder]          exit 0: fine; exit 1: each problem printed
//
// For every .html page in the folder:
//   - every local file it links to (src, href) exists
//   - every #link points at an id on the page
//   - its scripts, local and inline, run in order in a stand-in browser
//     (a document with the page's ids, a canvas that draws nothing, timers
//     and animation frames on a fast clock), then a few seconds of frames
//     run with keys pressed and the canvas clicked
//   - any error on the way (a name that isn't defined, a missing element,
//     a function that doesn't exist) is a problem, with its file and line
//   - every on...="name(...)" in the page names a function that exists
//
// It can't see what's drawn. It catches what crashes, which is what a page
// that shows nothing or a game that freezes usually comes down to.
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(process.argv[2] || ".");
const SECONDS = 4;                       // of game time per page
const problems = [];
const notes = [];

function rel(p) { return path.relative(ROOT, p) || "."; }

// --- a stand-in browser ---------------------------------------------------------
function makeContext(html, page, made) {
  // the page's ids, and the ones its scripts make (they exist once the script has run)
  const ids = new Set([...html.matchAll(/\bid\s*=\s*["']([^"']+)["']/g)].map(m => m[1]).concat([...(made || [])]));
  const canvases = {};
  for (const m of html.matchAll(/<canvas\b([^>]*)>/gi)) {
    const id = (m[1].match(/\bid\s*=\s*["']([^"']+)["']/) || [])[1];
    const w = +((m[1].match(/\bwidth\s*=\s*["']?(\d+)/) || [])[1] || 300);
    const h = +((m[1].match(/\bheight\s*=\s*["']?(\d+)/) || [])[1] || 150);
    if (id) canvases[id] = [w, h];
  }
  let now = 0;
  const timers = [];                     // {at, fn, every, id}
  let frames = [], nextId = 1;
  const listeners = new Map();           // target -> {type: [fn]}

  function on(target) {
    return {
      addEventListener(type, fn) {
        if (typeof fn !== "function" && !(fn && fn.handleEvent)) return;
        const t = listeners.get(target) || {}; (t[type] = t[type] || []).push(fn); listeners.set(target, t);
      },
      removeEventListener(type, fn) {
        const t = listeners.get(target); if (t && t[type]) t[type] = t[type].filter(f => f !== fn);
      },
      dispatchEvent(ev) { fire(target, ev.type, ev); return true; },
    };
  }
  function ctx2d(canvas) {
    const noop = () => {};
    const grad = {addColorStop: noop};
    const base = {
      canvas, fillStyle: "#000", strokeStyle: "#000", lineWidth: 1, font: "10px sans-serif", globalAlpha: 1,
      textAlign: "start", textBaseline: "alphabetic", shadowBlur: 0, shadowColor: "", globalCompositeOperation: "source-over",
      lineCap: "butt", lineJoin: "miter", filter: "none", imageSmoothingEnabled: true,
      measureText: t => ({width: String(t).length * 6, actualBoundingBoxAscent: 8, actualBoundingBoxDescent: 2}),
      createLinearGradient: () => grad, createRadialGradient: () => grad, createConicGradient: () => grad,
      createPattern: () => ({}), getImageData: (x, y, w, h) => ({width: w, height: h, data: new Uint8ClampedArray(Math.max(0, w * h * 4) || 4)}),
      createImageData: (w, h) => ({width: w, height: h, data: new Uint8ClampedArray(Math.max(0, w * h * 4) || 4)}),
      getTransform: () => ({a: 1, b: 0, c: 0, d: 1, e: 0, f: 0}), isPointInPath: () => false, getLineDash: () => [],
    };
    // every drawing call (fillRect, arc, save, drawImage...) does nothing
    return new Proxy(base, {get: (o, k) => (k in o ? o[k] : (typeof k === "string" ? noop : undefined))});
  }
  function element(tag, id) {
    const el = Object.assign(on(null), {
      tagName: String(tag).toUpperCase(), nodeName: String(tag).toUpperCase(), id: id || "", className: "",
      style: new Proxy({}, {get: (o, k) => (k in o ? o[k] : (k === "setProperty" ? (a, b) => { o[a] = b; } : ""))}),
      dataset: {}, children: [], childNodes: [], attributes: [], innerHTML: "", innerText: "", textContent: "", value: "",
      checked: false, disabled: false, hidden: false, src: "", href: "", offsetWidth: 800, offsetHeight: 600,
      clientWidth: 800, clientHeight: 600, scrollTop: 0, scrollLeft: 0, offsetLeft: 0, offsetTop: 0,
      classList: (() => { const s = new Set(); return {add: (...c) => c.forEach(x => s.add(x)), remove: (...c) => c.forEach(x => s.delete(x)),
        toggle: (c, f) => ((f ?? !s.has(c)) ? (s.add(c), true) : (s.delete(c), false)), contains: c => s.has(c), replace: (a, b) => { s.delete(a); s.add(b); }}; })(),
      appendChild(c) { this.children.push(c); c.parentNode = this; return c; }, append(...c) { c.forEach(x => typeof x === "object" && this.appendChild(x)); },
      prepend() {}, removeChild(c) { this.children = this.children.filter(x => x !== c); return c; }, remove() {}, insertBefore(c) { return this.appendChild(c); },
      replaceChildren() { this.children = []; }, cloneNode() { return element(tag); }, contains: () => false,
      setAttribute(k, v) { this[k] = v; }, getAttribute(k) { return this[k] ?? null; }, removeAttribute(k) { delete this[k]; }, hasAttribute: k => false,
      querySelector: () => element("div"), querySelectorAll: () => [], getElementsByTagName: () => [], getElementsByClassName: () => [],
      closest: () => null, matches: () => false, focus() {}, blur() {}, click() { fire(this, "click", event("click")); },
      scrollIntoView() {}, scrollTo() {}, animate: () => ({finished: Promise.resolve(), cancel() {}}),
      getBoundingClientRect: () => ({x: 0, y: 0, left: 0, top: 0, right: 800, bottom: 600, width: 800, height: 600}),
      requestFullscreen: () => Promise.resolve(), play: () => Promise.resolve(), pause() {}, load() {},
    });
    Object.assign(el, on(el));
    let parent = null;      // an element on the page sits inside something: a plain div unless it was appended
    Object.defineProperty(el, "parentNode", {get: () => parent || (id ? (parent = element("div")) : null), set: v => { parent = v; }});
    Object.defineProperty(el, "parentElement", {get: () => el.parentNode});
    Object.defineProperty(el, "offsetParent", {get: () => el.parentNode});
    if (String(tag).toLowerCase() === "canvas") {
      const [w, h] = canvases[id] || [300, 150];
      el.width = w; el.height = h;
      let c2;
      el.getContext = kind => (/2d/.test(kind) ? (c2 = c2 || ctx2d(el)) : null);
      el.toDataURL = () => "data:image/png;base64,";
    }
    return el;
  }
  const byId = {};
  const body = element("body"), head = element("head"), docEl = element("html");
  const document = Object.assign(on(null), {
    body, head, documentElement: docEl, readyState: "loading", title: "", cookie: "", hidden: false, visibilityState: "visible",
    getElementById(id) {
      if (!ids.has(id)) return null;                              // as a real browser: missing is null
      return byId[id] || (byId[id] = element(canvases[id] ? "canvas" : "div", id));
    },
    createElement: tag => element(tag), createElementNS: (ns, tag) => element(tag), createTextNode: t => ({textContent: t}),
    createDocumentFragment: () => element("fragment"),
    querySelector(sel) { const m = /^#([\w-]+)$/.exec(sel); return m ? this.getElementById(m[1]) : element("div"); },
    querySelectorAll: () => [], getElementsByTagName: t => (/canvas/i.test(t) ? Object.keys(canvases).map(i => document.getElementById(i)) : []),
    getElementsByClassName: () => [], hasFocus: () => true, exitFullscreen: () => Promise.resolve(),
  });
  Object.assign(document, on(document));
  function event(type, extra) {
    return Object.assign({type, preventDefault() {}, stopPropagation() {}, stopImmediatePropagation() {}, target: body,
      currentTarget: body, timeStamp: now, bubbles: true}, extra || {});
  }
  const storage = () => { const s = {}; return {getItem: k => (k in s ? s[k] : null), setItem: (k, v) => { s[k] = String(v); },
    removeItem: k => { delete s[k]; }, clear: () => { for (const k in s) delete s[k]; }, key: i => Object.keys(s)[i] ?? null,
    get length() { return Object.keys(s).length; }}; };
  class Img { constructor() { Object.assign(this, on(this)); this.complete = true; this.width = 32; this.height = 32; this.naturalWidth = 32; this.naturalHeight = 32; }
    set src(v) { this._src = v; later(0, () => { this.onload && this.onload(event("load")); fire(this, "load", event("load")); }); } get src() { return this._src; } decode() { return Promise.resolve(); } }
  class Snd { constructor(src) { Object.assign(this, on(this)); this.src = src; this.volume = 1; this.currentTime = 0; this.paused = true; this.loop = false; }
    play() { this.paused = false; return Promise.resolve(); } pause() { this.paused = true; } load() {} cloneNode() { return new Snd(this.src); } }
  const audioNode = () => new Proxy({connect: () => audioNode(), disconnect() {}, start() {}, stop() {},
    gain: {value: 1, setValueAtTime() {}, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {}},
    frequency: {value: 440, setValueAtTime() {}, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {}}},
    {get: (o, k) => (k in o ? o[k] : () => {})});
  class AudioCtx { constructor() { this.currentTime = 0; this.state = "running"; this.destination = audioNode(); this.sampleRate = 44100; }
    resume() { return Promise.resolve(); } suspend() { return Promise.resolve(); } close() { return Promise.resolve(); } }
  for (const k of ["createOscillator", "createGain", "createBufferSource", "createBiquadFilter", "createDynamicsCompressor",
                   "createAnalyser", "createStereoPanner", "createDelay", "createConvolver"]) AudioCtx.prototype[k] = () => audioNode();
  AudioCtx.prototype.createBuffer = () => ({getChannelData: () => new Float32Array(1)});
  AudioCtx.prototype.decodeAudioData = () => Promise.resolve({});

  function later(ms, fn, every, args) { const id = nextId++; timers.push({at: now + Math.max(0, +ms || 0), fn, every: every ? Math.max(1, +ms || 1) : 0, id, args: args || []}); return id; }
  const win = {
    document, console: {log() {}, info() {}, debug() {}, warn() {}, table() {}, group() {}, groupEnd() {}, time() {}, timeEnd() {},
      error: (...a) => errors.push({where: page, what: "console.error: " + a.map(String).join(" ").slice(0, 200)})},
    innerWidth: 1280, innerHeight: 800, outerWidth: 1280, outerHeight: 800, devicePixelRatio: 1, scrollX: 0, scrollY: 0,
    screen: {width: 1920, height: 1080}, navigator: {userAgent: "web-check", language: "en", languages: ["en"], maxTouchPoints: 0,
      getGamepads: () => [], vibrate() {}, clipboard: {writeText: () => Promise.resolve()}},
    location: {href: "file://" + page, pathname: "/" + rel(page), search: "", hash: "", host: "", origin: "null", reload() {}, assign() {}},
    history: {pushState() {}, replaceState() {}, back() {}},
    localStorage: storage(), sessionStorage: storage(),
    setTimeout: (fn, ms, ...a) => later(ms, fn, false, a), setInterval: (fn, ms, ...a) => later(ms, fn, true, a),
    clearTimeout: id => { const i = timers.findIndex(t => t.id === id); if (i >= 0) timers.splice(i, 1); }, queueMicrotask: f => Promise.resolve().then(f),
    requestAnimationFrame: fn => { const id = nextId++; frames.push({fn, id}); return id; },
    cancelAnimationFrame: id => { frames = frames.filter(f => f.id !== id); },
    performance: {now: () => now, mark() {}, measure() {}}, Image: Img, Audio: Snd, AudioContext: AudioCtx, webkitAudioContext: AudioCtx,
    fetch: () => Promise.resolve({ok: true, status: 200, json: () => Promise.resolve({}), text: () => Promise.resolve(""), blob: () => Promise.resolve({})}),
    alert() {}, confirm: () => true, prompt: () => "", open: () => null, close() {}, focus() {}, blur() {}, scrollTo() {}, scroll() {}, print() {},
    matchMedia: q => ({matches: false, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}}),
    getComputedStyle: () => new Proxy({}, {get: (o, k) => (k === "getPropertyValue" ? () => "" : "")}),
    Event: function (type, init) { return event(type, init); }, CustomEvent: function (type, init) { return event(type, init); },
    KeyboardEvent: function (type, init) { return event(type, init); }, MouseEvent: function (type, init) { return event(type, init); },
    ResizeObserver: class { observe() {} unobserve() {} disconnect() {} }, IntersectionObserver: class { observe() {} unobserve() {} disconnect() {} },
    MutationObserver: class { observe() {} disconnect() {} takeRecords() { return []; } },
    HTMLElement: class {}, HTMLCanvasElement: class {}, Node: class {}, DOMParser: class { parseFromString() { return document; } },
    URL, URLSearchParams, TextEncoder, TextDecoder, Blob: class {}, FileReader: class {}, structuredClone: v => JSON.parse(JSON.stringify(v)),
  };
  Object.assign(win, on(win));
  win.window = win.self = win.globalThis = win.top = win.parent = win;
  const errors = [];
  function fire(target, type, ev) {
    const t = listeners.get(target);
    const handler = target && typeof target["on" + type] === "function" ? [target["on" + type]] : [];
    for (const fn of [...handler, ...((t && t[type]) || [])]) guard(() => (fn.handleEvent ? fn.handleEvent(ev) : fn.call(target, ev)), `the ${type} handler`);
  }
  function guard(fn, during) {
    try { fn(); } catch (e) { errors.push({where: page, what: describe(e), during}); }
  }
  function tick(ms) {
    const until = now + ms;
    for (let guardN = 0; guardN < 100000; guardN++) {
      timers.sort((a, b) => a.at - b.at);
      const t = timers[0];
      if (!t || t.at > until) break;
      now = t.at;
      if (t.every) t.at += t.every; else timers.shift();
      guard(() => (typeof t.fn === "function" ? t.fn(...t.args) : vm.runInContext(String(t.fn), context)), "a timer");
    }
    now = until;
    const run = frames; frames = [];
    for (const f of run) guard(() => f.fn(now), "an animation frame");
  }
  // a browser makes every id a global too: <span id="level"> is window.level
  for (const id of ids)
    if (/^[A-Za-z_$][\w$]*$/.test(id) && !(id in win))
      Object.defineProperty(win, id, {get: () => document.getElementById(id), set: v => Object.defineProperty(win, id, {value: v, writable: true, configurable: true}), configurable: true});
  const context = vm.createContext(win);
  return {context, win, document, errors, fire, event, tick, body, ids, guard, keysTo: () => [win, document, body, ...Object.values(byId)]};
}

function describe(e) {
  if (!e || typeof e !== "object" || !e.stack) return String(e);      // (an error from the page's realm isn't instanceof ours)
  // the first line of the stack in one of the page's own scripts
  const at = String(e.stack).split("\n").find(l => /\(?([^()\s]+\.(?:js|html)):(\d+):(\d+)\)?/.test(l) && !l.includes("web.js"));
  const where = at ? at.match(/([^()\s/]+(?:\/[^()\s/]+)*\.(?:js|html)):(\d+)/) : null;
  return `${e.name || "Error"}: ${e.message}` + (where ? ` (${where[1]} line ${where[2]})` : "");
}

// --- one page -----------------------------------------------------------------------
function checkPage(file) {
  const page = rel(file);
  const html = fs.readFileSync(file, "utf8");
  const ids = new Set([...html.matchAll(/\bid\s*=\s*["']([^"']+)["']/g)].map(m => m[1]));
  for (const m of html.matchAll(/\b(src|href)\s*=\s*["']([^"']*)["']/g)) {
    const link = m[2];
    if (link.startsWith("#")) {
      if (link.length > 1 && !ids.has(link.slice(1))) problems.push(`${page}: links to ${link}, but no element has id="${link.slice(1)}"`);
      continue;
    }
    if (!link || /^[a-z][a-z0-9+.-]*:|^\/\//i.test(link)) continue;
    const target = path.resolve(path.dirname(file), link.split("#")[0].split("?")[0]);
    if (!fs.existsSync(target)) problems.push(`${page}: ${m[1]}="${link}" - that file doesn't exist`);
  }

  // the scripts, in page order
  const scripts = [];
  for (const m of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)) {
    const src = (m[1].match(/\bsrc\s*=\s*["']([^"']+)["']/) || [])[1];
    const type = (m[1].match(/\btype\s*=\s*["']([^"']+)["']/) || [])[1] || "";
    if (type && !/javascript|module/i.test(type)) continue;
    if (src) {
      if (/^[a-z]+:|^\/\//i.test(src)) { notes.push(`${page}: ${src} is from the internet, not run here`); continue; }
      const p = path.resolve(path.dirname(file), src.split("?")[0]);
      if (fs.existsSync(p)) scripts.push({name: rel(p), code: fs.readFileSync(p, "utf8"), module: /module/i.test(type)});
    } else if (m[2].trim()) {
      // its own lines padded to where it sits in the page, so an error's line is the page's line
      const before = html.slice(0, m.index + m[0].indexOf(">") + 1).split("\n").length;
      scripts.push({name: page, code: "\n".repeat(Math.max(0, before - 1)) + m[2], module: /module/i.test(type)});
    }
  }
  // getElementById("x") with no id="x" on the page: null, and a crash when it's used
  // (looked for in the code too, so a path the run below doesn't reach is still caught)
  const made = new Set();
  // ids the scripts make themselves: el.id = "x", or id="x" in HTML they write
  for (const s of scripts) for (const m of s.code.matchAll(/\bid\s*=\s*\\?["'`]([\w-]+)\\?["'`]/g)) made.add(m[1]);
  for (const s of scripts)
    for (const m of new Set([...s.code.matchAll(/getElementById\(\s*["'`]([^"'`$]+)["'`]\s*\)/g)].map(m => m[1])))
      if (!ids.has(m) && !made.has(m))
        problems.push(`${page}: ${s.name.split(" (")[0]} uses getElementById('${m}'), but ${page} has no element with id="${m}"`);
  if (!scripts.length) return;
  const b = makeContext(html, page, made);
  for (const s of scripts) {
    if (s.module || /^\s*(import|export)\s/m.test(s.code)) { notes.push(`${s.name}: a module, not run here`); continue; }
    try {
      new vm.Script(s.code, {filename: s.name}).runInContext(b.context, {timeout: 5000});
    } catch (e) {
      b.errors.push({where: page, what: describe(e), during: `loading ${s.name}`});
    }
  }
  b.document.readyState = "complete";
  b.fire(b.document, "DOMContentLoaded", b.event("DOMContentLoaded"));
  b.fire(b.win, "load", b.event("load"));
  // on...="something(...)" in the page: the function has to exist
  for (const m of html.matchAll(/\bon(\w+)\s*=\s*["']\s*([A-Za-z_$][\w$]*)\s*\(/g)) {
    const kind = (() => { try { return vm.runInContext(`typeof ${m[2]}`, b.context); } catch (e) { return "undefined"; } })();
    if (kind !== "function") b.errors.push({where: page, what: `on${m[1]}="${m[2]}(...)" calls ${m[2]}, which isn't a function`});
  }
  // play: a few seconds of frames, with keys held and let go, and clicks
  const KEYS = [["ArrowRight", 39], ["Space", 32, " "], ["ArrowUp", 38], ["ArrowLeft", 37], ["KeyD", 68, "d"], ["KeyW", 87, "w"],
                ["KeyA", 65, "a"], ["Enter", 13], ["ArrowDown", 40]];
  const steps = Math.round(SECONDS * 60);
  for (let i = 0; i < steps; i++) {
    if (i % 20 === 5) {
      const [code, keyCode, key] = KEYS[(i / 20 | 0) % KEYS.length];
      const ev = b.event("keydown", {code, key: key || code, keyCode, which: keyCode, repeat: false});
      for (const t of [b.body, b.document, b.win]) b.fire(t, "keydown", ev);
    }
    if (i % 20 === 15) {
      const [code, keyCode, key] = KEYS[(i / 20 | 0) % KEYS.length];
      const ev = b.event("keyup", {code, key: key || code, keyCode, which: keyCode});
      for (const t of [b.body, b.document, b.win]) b.fire(t, "keyup", ev);
    }
    if (i % 60 === 30) {
      const ev = b.event("click", {clientX: 400, clientY: 300, offsetX: 400, offsetY: 300, button: 0});
      for (const t of b.keysTo()) { b.fire(t, "mousedown", ev); b.fire(t, "click", ev); b.fire(t, "mouseup", ev); }
    }
    b.tick(1000 / 60);
  }
  // the same error every frame is one problem, said once
  const seen = new Map();
  for (const e of b.errors) {
    const k = e.what;
    if (!seen.has(k)) seen.set(k, {e, n: 0});
    seen.get(k).n++;
  }
  for (const {e, n} of seen.values())
    problems.push(`${page}: ${e.what}${e.during ? ` - while ${e.during}` : ""}${n > 1 ? ` (${n} times)` : ""}`);
  notes.push(`${page}: loaded ${scripts.length} script${scripts.length === 1 ? "" : "s"}, ran ${SECONDS}s of frames with keys and clicks`);
}

process.on("unhandledRejection", e => problems.push("a promise failed: " + describe(e)));
const pages = fs.readdirSync(ROOT).filter(f => f.endsWith(".html")).sort();
if (!pages.length) problems.push("no .html pages in the folder");
for (const f of pages) {
  try { checkPage(path.join(ROOT, f)); } catch (e) { problems.push(`${f}: the check itself couldn't read it: ${e.message}`); }
}
// also catch syntax errors in .js files no page loads
for (const f of walk(ROOT)) {
  try { new vm.Script(fs.readFileSync(f, "utf8"), {filename: rel(f)}); }
  catch (e) { if (e instanceof SyntaxError && !/import|export/.test(e.message)) problems.push(`${rel(f)}: ${describe(e)}`); }
}
function walk(dir) {
  let out = [];
  for (const n of fs.readdirSync(dir, {withFileTypes: true})) {
    if (n.name.startsWith(".") || n.name === "node_modules") continue;
    const p = path.join(dir, n.name);
    if (n.isDirectory()) out = out.concat(walk(p)); else if (n.name.endsWith(".js")) out.push(p);
  }
  return out;
}
setTimeout(() => {           // let a failed promise be reported first
  const uniq = [...new Set(problems)];
  for (const n of notes) console.log("note:", n);
  for (const p of uniq) console.log("PROBLEM:", p);
  console.log(`${pages.length} page${pages.length === 1 ? "" : "s"} checked, ${uniq.length} problem${uniq.length === 1 ? "" : "s"}`);
  process.exit(uniq.length ? 1 : 0);
}, 50);
