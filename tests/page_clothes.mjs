// The portrait page's clothes code, as it is, without a browser: outfits.js and the
// clothes functions cut out of portrait.js, on a real model's parts. Only the renderer,
// the timers, props and gesture playback stand in. Run by test_page_clothes.py:
//   node page_clothes.mjs <viewer dir> <json: {parts, outfits, cases}>  ->  one result per case
// A case: { events: [event, ...], tame }: the page's own events, 30 s apart.
// A result: [{ look, reports: [[seconds, body]], played: [gesture] }], one per event.
import fs from 'fs';
import { pathToFileURL } from 'url';

const V = process.argv[2], input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
let now = 0, queue = [], ids = 0;
const later = (fn, ms = 0) => { queue.push({ id: ++ids, at: now + (+ms || 0), fn }); return ids; };
const cancel = id => { queue = queue.filter(t => t.id !== id); };
async function run(ms) {
  const end = now + ms;
  for (;;) {
    await null; await null;
    queue.sort((a, b) => a.at - b.at || a.id - b.id);
    if (!queue.length || queue[0].at > end) break;
    const t = queue.shift(); now = t.at; t.fn();
  }
  now = end;
}
const GESTURES = {};
for (const f of fs.readdirSync(V + '/../gestures')) if (f.endsWith('.js') && !f.startsWith('_'))
  GESTURES[f.slice(0, -3)] = (await import(pathToFileURL(`${V}/../gestures/${f}`))).default;
const { createOutfits } = await import(pathToFileURL(V + '/outfits.js'));
const src = fs.readFileSync(V + '/portrait.js', 'utf8');
function cut(from, to) {
  const i = src.indexOf(from), j = src.indexOf(to, i);
  if (i < 0 || j < 0) throw new Error(`portrait.js moved: ${JSON.stringify(from)} .. ${JSON.stringify(to)}`);
  return src.slice(i, j);
}
const code = [cut('let tellOutfit = null;', '// You asked her to turn:'), cut('function lewdBlocked(', '// Why the last gesture'),
              cut('function gesture(name, publicOnly', '\n// You say hi, bye'), 'function handle(ev) { switch (ev.t) {',
              cut("    case 'turn':", "    case 'gesture':"), '} }'].join('\n');
class V3 { constructor() { this.x = this.y = this.z = 0; } fromBufferAttribute() { return this; } applyMatrix4() { return this; } }
const THREE = { Vector3: V3, TextureLoader: class { loadAsync(u) { return new Promise(r => later(() => r({ u, dispose() {} }), 150)); } } };

async function page(tame) {
  const meshes = input.parts.map(([name, tris]) => ({ isMesh: true, visible: true, material: { name, map: { flipY: false } }, updateWorldMatrix() {},
    geometry: { index: { count: tris * 3, array: null }, attributes: { position: { count: 0 } } } }));
  globalThis.fetch = async () => ({ ok: true, json: async () => structuredClone(input.outfits) });
  const outfits = await createOutfits({ THREE, vrm: { scene: { traverse: f => meshes.forEach(f) }, humanoid: null }, url: 'models/x/x.vrm' });
  const reports = [], played_ = [], lengthOf = g => +g?.dur || 2;
  let playing = [], played = 0;
  const moves = { playing: () => playing.slice(), hasClip: () => false, wag() {}, stop() { played++; playing = []; },
    play(n) { if (!GESTURES[n]) return false; played_.push(n); const t = ++played; playing = [n]; later(() => { if (t === played) playing = []; }, lengthOf(GESTURES[n]) * 1000); return true; } };
  const env = {
    mind: { tame, row: 'calm', hold: '', lewd: false, lewdOk: false }, said: { text: '', done: new Set(), private: true }, acts: { reset() {} }, waveBack: false, OPENED: 0, twitch() {}, turnFromYou: () => false, fromYou() {}, actOut() {},
    gmode: { mode: 'keywords', clothes: 'model' }, cfg: { model: 'models/x/x.vrm', outfit: null }, doze: { on: false }, GESTURES, moves, lengthOf, outfits,
    props: { names: () => [], held: () => false, PROPS: {} }, propEvent() {}, idle: {}, clock: { elapsedTime: 0 }, 
    turnTo() {}, facingAway: () => false, busyHands: () => false, movesArms: () => true, refuse: () => false, rand: a => a, playSound() {}, stopSound() {},
    emote() {}, emoteLast: 0, setTimeout: later, clearTimeout: cancel, localStorage: { getItem: () => null, setItem() {} }, performance: { now: () => now },
    fetch: async (u, o) => { reports.push([now, JSON.parse(o.body)]); return {}; },
  };
  const api = new Function(...Object.keys(env), code + '\nreturn { handle, wireOutfits };')(...Object.values(env));
  api.wireOutfits(outfits);
  return { ...api, outfits, reports, played: played_ };
}
const look = o => ({ outfit: o.outfit, set: o.wearing, colours: o.colours, off: o.pieces().filter(p => !p.on).map(p => p.label).sort() });

const results = [];
for (const c of input.cases) {
  now = 0; queue = [];
  const p = await page(!!c.tame), steps = [];
  await run(1000);
  steps.push({ look: look(p.outfits), reports: p.reports.map(([, r]) => [0, r]), played: [] });
  for (const ev of c.events) {
    const start = now;
    p.reports.length = p.played.length = 0;
    p.handle(ev);
    await run(30000);
    steps.push({ look: look(p.outfits), reports: p.reports.map(([t, r]) => [(t - start) / 1000, r]), played: p.played.slice() });
  }
  results.push(steps);
}
console.log(JSON.stringify(results));
