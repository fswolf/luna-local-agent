// The portrait page's code for things in her hands, as it is, without a browser: the parts of
// portrait.js cut out, on the real gestures and props.js's table. Only the renderer, the timers
// and gesture playback stand in. Run by test_page_props.py:
//   node page_props.mjs <viewer dir> <json: [[step, ...], ...]>  ->  one log per case
// A step: an event of the page's own ({t: 'prop', ...}), or {wait: seconds}, {you: 'hug me'},
// {does: 'hug', says: 'hugs you'}, {rave: true}, {stage: 'Speaking'}, {lewd: true}, {idles: [...]} (what she drifts into). A log: after each step, what's in her hands or on
// her, and the gestures that played.
import fs from 'fs';
import { pathToFileURL } from 'url';

const V = process.argv[2], cases = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const GESTURES = {};
for (const f of fs.readdirSync(V + '/../gestures')) if (f.endsWith('.js') && !f.startsWith('_'))
  GESTURES[f.slice(0, -3)] = (await import(pathToFileURL(`${V}/../gestures/${f}`))).default;
const { PROPS } = await import(pathToFileURL(V + '/props.js'));
const src = fs.readFileSync(V + '/portrait.js', 'utf8');
function cut(from, to) {
  const i = src.indexOf(from), j = src.indexOf(to, i);
  if (i < 0 || j < 0) throw new Error(`portrait.js moved: ${JSON.stringify(from)} .. ${JSON.stringify(to)}`);
  return src.slice(i, j);
}
const code = [cut('function lengthOf(g)', '// Is the view'), cut('const ARMS =', '// You say hi, bye'), cut('// You say hi, bye', 'let waveBack'),
              cut('function heldPose(', '// A sticky note: written'), cut("// What's in her hands (the book, her mug) goes down", '// On screen: things in her hands'),
              cut('const music = {', '// The head nod on the beat'), cut('function warmthBand()', '// What can answer now'),
              cut('let noteToken = 0;', 'function connect()'),
              'function handle(ev) { switch (ev.t) {', cut("    case 'gesture':", "    case 'gesture_mode':"), cut("    case 'prop':", "    case 'doze':"), '} }',
              // the rave set, brought out the way her own dancing does it (musicDance)
              "function rave() { music.on = music.rave = music.raved = true; propEvent({ name: 'pacifier', on: true }); propEvent({ name: 'glowstick_pink', on: true }); }"].join('\n');

Math.random = () => 0;          // no coin tosses (a wave is sometimes the left hand's)
let now = 0, queue = [], ids = 0;
const later = (fn, ms = 0) => { queue.push({ id: ++ids, at: now + (+ms || 0), fn }); return ids; };
const results = [];
for (const steps of cases) {
  now = 0; queue = [];
  const live = {}, played = [], clock = { get elapsedTime() { return now / 1000; } };
  let playing = [], n = 0, hold = null;
  const props = {
    PROPS, names: () => Object.keys(PROPS), held: p => !!live[p] && !PROPS[p].wear && !PROPS[p].bone,
    show(p) { live[p] = true; if (PROPS[p].pair) live[PROPS[p].pair] = true; }, hide(p) { delete live[p]; }, set() {}, noteText() {}, setBeat() {},
  };
  const length = g => (Array.isArray(g.chain) ? g.chain.reduce((t, x) => t + (+GESTURES[x]?.dur || 0), 0) : +g.dur || 0);
  const moves = {
    playing: () => playing.slice(), busy: () => playing.length > 0, hasClip: () => false, wag() {}, stop() { playing = []; }, hold(p) { hold = p; }, holding: () => !!hold, names: Object.keys(GESTURES), clipsWhere: () => [],
    play(name) { if (!GESTURES[name]) return false; played.push(name); const t = ++n; playing = [name]; later(() => { if (t === n) playing = []; }, length(GESTURES[name]) * 1000); return true; },
  };
  const mind = { stage: 'idle', tame: false, lewdOk: false, lewd: false, hold: '', idle: [], warmth: 0.2, row: '' };
  const env = {
    GESTURES, props, moves, clock, mind, idle: { next: 0, talkNext: 0, last: '' }, IDLE: [], framing: 'bust', fan: null, doze: { on: false }, outfits: null, undressing: { token: 0 }, undressPlaying: () => false, isOn: () => false,
    view: {}, orbit: { yaw: 0 }, turnTo() {}, facingAway: () => false, rand: a => a, playSound() {}, stopSound() {}, emote() {}, emoteLast: 0, fingers: () => ({}),
    said: { text: '', done: new Set() }, waveBack: false, gmode: { mode: 'keywords' }, setTimeout: later, clearTimeout() {},
  };
  const api = new Function(...Object.keys(env), code + '\nreturn { handle, fromYou, withHands, idleMoves, rave };')(...Object.values(env));
  async function run(seconds) {                       // time passing, the page looking round every quarter second
    const end = now + seconds * 1000;
    while (now < end) {
      const next = Math.min(end, now + 250);
      for (;;) {
        queue.sort((a, b) => a.at - b.at || a.id - b.id);
        if (!queue.length || queue[0].at > next) break;
        const t = queue.shift(); now = Math.max(now, t.at); t.fn();
      }
      now = next;
      api.idleMoves(now / 1000, false);
    }
  }
  const log = [];
  for (const s of steps) {
    played.length = 0;
    if (s.stage) mind.stage = s.stage;
    else if (s.idles) env.IDLE.splice(0, 9, ...s.idles);
    else if ('lewd' in s) mind.lewd = mind.lewdOk = s.lewd;
    else if (s.rave) api.rave();
    else if (s.you) api.fromYou(s.you);
    else if (s.does) api.withHands(s.does, s.says || '');
    else if (s.t) api.handle(s);
    await run(s.wait ?? 0.25);
    log.push({ has: Object.keys(live).sort(), played: played.slice() });
  }
  results.push(log);
}
console.log(JSON.stringify(results));
