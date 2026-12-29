// Luna as a face: glowing line strokes on a plain screen, the '80s sci-fi
// computer that talks. Driven by the same event stream as the 3D and
// Live2D portraits: her mood sets the resting face, her feelings, gestures
// and *asides* play expressions over it, and her voice moves the mouth.
//
// The model file is a small JSON in its own folder (models/terminal_luna/
// terminal_luna.face.json), all of it optional:
//   "ink"         the line colour                       "#9fe8ff"
//   "background"  the screen, when portrait.background is ""   "#0b1622"
//   "blush"       the lewd blush, hearts                 "#ff3355"
//   "glow"        0 none .. 1 strong                     0.45
//   "glow_color"  the glow, if not the ink's own colour (a pale ink with a
//                 strong glow reads as a neon tube)
//   "line"        stroke width                           7
//   "moods"       per mood, a mouth or eyes to rest on: {"sulky": {"mouth": "pout"}}
//
//   ?bg=transparent  ?frame=face  ?debug=1  ?demo=1   (same as the other portraits)

import { createLook } from './look.js';
import { createActs } from './acts.js';

const params = new URLSearchParams(location.search);
const note = document.getElementById('note');
const say = (text, keep) => { note.textContent = text; note.classList.toggle('hidden', !keep && !text); };

if (params.get('bg') === 'transparent') document.body.classList.add('transparent');
if (params.get('debug')) document.body.classList.add('debug');

const cfg = await fetch('config.json' + location.search).then(r => r.json()).catch(() => ({}));
const spec = await fetch(cfg.model).then(r => r.json()).catch(() => ({}));
const clamp01 = v => Math.max(0, Math.min(1, Number.isFinite(v) ? v : 0.45));
const LOOK = Object.assign({ ink: '#9fe8ff', background: '#0b1622', blush: '#ff3355', glow: 0.45, line: 7 }, spec);
let framing = params.get('frame') || cfg.frame || 'bust';
const LINE = +LOOK.line > 0 ? +LOOK.line : 7, GLOW = clamp01(+LOOK.glow);

// Her own screen colour stands in for "her usual gradient"; a colour or a
// picture you picked in /settings still wins.
const userBackground = window.lunaBackground;
if (userBackground) {
  window.lunaBackground = (value, preview = false) =>
    userBackground(String(value || '').trim() || LOOK.background, preview);
  window.lunaBackground(cfg.background);
}

// ---------------------------------------------------------------------------
// The page
// ---------------------------------------------------------------------------
const NS = 'http://www.w3.org/2000/svg';
const svg = document.createElementNS(NS, 'svg');
svg.setAttribute('viewBox', '0 0 400 300');
svg.id = 'face';
document.body.prepend(svg);          // under the note and the debug panel
const css = document.createElement('style');
const rgba = (hex, a) => {
  const h = String(hex).replace('#', ''), n = h.length === 3 ? h.split('').map(c => c + c).join('') : h.padEnd(6, '0');
  return `rgba(${parseInt(n.slice(0, 2), 16)},${parseInt(n.slice(2, 4), 16)},${parseInt(n.slice(4, 6), 16)},${a})`;
};
const glow = (c, g) => g > 0 ? `drop-shadow(0 0 ${(1.5 + 2.5 * g).toFixed(1)}px ${rgba(c, 0.5 + 0.3 * g)})
                                drop-shadow(0 0 ${(3 + 8 * g).toFixed(1)}px ${rgba(c, 0.15 + 0.35 * g)})` : 'none';
css.textContent = `
  #face { position: fixed; inset: 0; width: 100vw; height: 100vh; display: block; }
  #face .l { fill: none; stroke: ${LOOK.ink}; stroke-width: ${LINE}; stroke-linecap: round; stroke-linejoin: round; }
  #face .t { stroke-width: ${LINE * 0.6}; }
  #face .f { fill: ${LOOK.ink}; stroke: none; }
  #face .in { fill: ${rgba(LOOK.ink, 0.12)}; }
  #face .ink { filter: ${glow(LOOK.glow_color || LOOK.ink, GLOW)}; }
  #face .red .l { stroke: ${LOOK.blush}; }
  #face .red .f { fill: ${LOOK.blush}; }
  #face .red { filter: ${glow(LOOK.blush, GLOW)}; }
  #face .cheek { fill: ${rgba(LOOK.blush, 0.28)}; stroke: none; filter: blur(5px); }`;
document.head.appendChild(css);

// ---------------------------------------------------------------------------
// Expressions. A face is numbers that ease toward a target, plus a few
// shapes picked outright (eyes, mouth). Gestures are timed frames over the
// mood: [ms, what changes], and fx to pop up as they start.
//
//   eye / eyeL / eyeR  dot, arc (^), line, heart, wide, x (> <), spiral,
//                      cross (looking at its nose), cry, down (shut, content)
//   mouth              talk (the default, follows her voice), cat (:3),
//                      pout, kiss, wavy, bite, tongue, D, o, yawn, pant, flat
// ---------------------------------------------------------------------------
const GESTURES = {
  wink:      { ms: 900, at: [[0, { eyeL: 'arc', mouth: 'cat', curve: 14 }]] },
  heart:     { ms: 1800, fx: [['heart', 3]], at: [[0, { eye: 'heart', curve: 18, mw: 54, blush: 0.6 }]] },
  surprised: { ms: 1300, fx: [['excl', 1]], at: [[0, { eye: 'wide', open: 0.2, brow: 1, browY: 12, mouth: 'o', bob: -6 }]] },
  laugh:     { ms: 1300, at: [[0, { eye: 'arc', mouth: 'D', open: 0.8, bob: -6 }], [170, { eye: 'arc', mouth: 'D', open: 0.45, bob: 0 }],
                                  [340, { eye: 'arc', mouth: 'D', open: 0.85, bob: -6 }], [510, { eye: 'arc', mouth: 'D', open: 0.4, bob: 0 }],
                                  [680, { eye: 'arc', mouth: 'D', open: 0.8, bob: -5 }], [900, { eye: 'arc', curve: 20, mw: 60 }]] },
  giggle:    { ms: 1000, at: [[0, { eye: 'arc', mouth: 'cat', bob: -3 }], [160, { eye: 'arc', mouth: 'cat', bob: 0 }],
                                  [320, { eye: 'arc', mouth: 'cat', bob: -3 }], [480, { eye: 'arc', mouth: 'cat', bob: 0 }]] },
  happy:     { ms: 1400, fx: [['sparkle', 2]], at: [[0, { eye: 'arc', curve: 22, mw: 62 }]] },
  thinking:  { ms: 2400, at: [[0, { lookX: 0.8, lookY: 0.7, brow: 1, browY: 5, browTilt: 1, mouth: 'flat', mw: 22, dots: 1 }]] },
  curious:   { ms: 1800, fx: [['question', 1]], at: [[0, { eye: 'wide', brow: 1, browY: 6, browTilt: 1, mouth: 'o', tilt: 8 }]] },
  confused:  { ms: 2000, fx: [['question', 1]], at: [[0, { eye: 'spiral', brow: 1, browAng: 8, mouth: 'wavy' }]] },
  nod:       { ms: 700, at: [[0, { bob: 10 }], [180, { bob: -3 }], [360, { bob: 9 }], [540, { bob: 0 }]] },
  no:        { ms: 750, at: [[0, { shake: -14 }], [170, { shake: 14 }], [340, { shake: -12 }], [510, { shake: 8 }], [640, { shake: 0 }]] },
  pout:      { ms: 2200, at: [[0, { eye: 'line', mouth: 'pout', brow: 1, browAng: -12, blush: 0.5, tilt: -6 }]] },
  huff:      { ms: 2000, fx: [['anger', 1], ['steam', 2]], at: [[0, { eye: 'x', mouth: 'pout', brow: 1, browAng: -16, shake: 0 }]] },
  shy:       { ms: 2400, fx: [['sweat', 1]], at: [[0, { lookX: -0.6, lookY: -0.6, mouth: 'wavy', mw: 26, blush: 1, brow: 1, browAng: 10, bob: 4 }]] },
  flustered: { ms: 2200, fx: [['steam', 3]], at: [[0, { eye: 'x', mouth: 'wavy', blush: 1, brow: 1, browAng: 10, shake: -2 }],
                                                  [150, { eye: 'x', mouth: 'wavy', blush: 1, brow: 1, browAng: 10, shake: 2 }],
                                                  [300, { eye: 'x', mouth: 'wavy', blush: 1, brow: 1, browAng: 10, shake: 0 }]] },
  kiss:      { ms: 1600, fx: [['heart', 1]], at: [[0, { eyeL: 'arc', eyeR: 'arc', mouth: 'kiss', blush: 0.5, tilt: 6 }]] },
  cry:       { ms: 3500, at: [[0, { eye: 'cry', mouth: 'wavy', curve: -14, brow: 1, browAng: 16, tears: 1 }]] },
  disgust:   { ms: 2200, at: [[0, { eye: 'line', brow: 1, browAng: -14, curve: -10, mouth: 'wavy', mw: 30, tilt: -8, shake: -6 }],
                                  [400, { eye: 'line', brow: 1, browAng: -14, curve: -10, mouth: 'wavy', mw: 30, tilt: -8, shake: 0 }]] },
  angry:     { ms: 2000, fx: [['anger', 1]], at: [[0, { brow: 1, browAng: -18, curve: -12, mouth: 'flat' }]] },
  shrug:     { ms: 1500, at: [[0, { eyeL: 'line', eyeR: 'dot', brow: 1, browY: 8, browTilt: 1, mouth: 'wavy', mw: 34, tilt: -5 }]] },
  ah:        { ms: 1600, at: [[0, { mouth: 'yawn', open: 0.9, brow: 1, browY: 5 }]] },
  yawn:      { ms: 2400, at: [[0, { eye: 'line', mouth: 'yawn', open: 1, brow: 1, browAng: 8, bob: -4 }], [1700, { eye: 'line', lids: 0.6 }]] },
  sleepy:    { ms: 2500, at: [[0, { lids: 0.75, mouth: 'flat', mw: 24, tilt: 8, bob: 6 }]] },
  boop:      { ms: 1300, fx: [['excl', 1]], at: [[0, { eye: 'cross', mouth: 'o', blush: 0.4 }], [700, { eye: 'line', mouth: 'cat' }]] },
  blep:      { ms: 1600, at: [[0, { eyeL: 'arc', mouth: 'tongue' }]] },
  smug:      { ms: 2000, at: [[0, { lids: 0.55, mouth: 'cat', brow: 1, browTilt: 1, browY: 3, tilt: 6 }]] },
  hug:       { ms: 2000, fx: [['heart', 1]], at: [[0, { eye: 'arc', curve: 18, blush: 0.4, tilt: 5 }]] },
  // lewd: the red blush, and never while she's tame (live on a stream with lewd off)
  pant:      { ms: 3000, lewd: true, fx: [['sweat', 1]], at: [[0, { lids: 0.55, mouth: 'pant', red: 1, blush: 1, brow: 1, browAng: 10 }]] },
  bite:      { ms: 2400, lewd: true, at: [[0, { lids: 0.6, mouth: 'bite', red: 1, blush: 0.9, brow: 1, browAng: 8 }]] },
  moan:      { ms: 2400, lewd: true, at: [[0, { eye: 'down', mouth: 'o', open: 0.5, red: 1, blush: 1, brow: 1, browAng: 14, bob: 3 }]] },
  climax:    { ms: 3800, lewd: true, fx: [['heart', 4], ['sweat', 1]],
               at: [[0, { eye: 'x', mouth: 'yawn', open: 1, red: 1, blush: 1, brow: 1, browAng: 18, bob: -5 }],
                    [220, { eye: 'x', mouth: 'yawn', open: 0.8, red: 1, blush: 1, brow: 1, browAng: 18, bob: 2, shake: 2 }],
                    [440, { eye: 'x', mouth: 'yawn', open: 1, red: 1, blush: 1, brow: 1, browAng: 18, bob: -5, shake: -2 }],
                    [900, { eye: 'heart', mouth: 'pant', red: 1, blush: 1, brow: 1, browAng: 14, bob: 0 }]] },
};

// The 3D portrait's gesture names, as faces. Anything else is ignored.
const FROM_BODY = {
  wink: 'wink', blow_kiss: 'kiss', beckon_kiss: 'kiss', giggle: 'giggle', bounce: 'laugh', jump: 'happy',
  dance: 'happy', peace_dance: 'happy', glowstick_dance: 'happy', wave: 'happy', face_me: 'happy', hug: 'hug',
  bashful: 'shy', shy: 'shy', tuck_hair: 'shy', sulk: 'pout', pat_hmph: 'pout', huff: 'huff', shrug: 'shrug',
  cry: 'cry', surprise: 'surprised', wake_startle: 'surprised', say_ah: 'ah', open_wide: 'ah', stretch: 'yawn',
  sleepy_lean: 'sleepy', boop: 'boop', nose_tease: 'blep', look_hand: 'curious',
  pat_nuzzle: 'hug', pat_lean: 'hug', neck_tilt: 'shy', plush_squeeze: 'hug', sultry_beckon: 'smug',
  pant: 'pant', squirm: 'bite', cup_breasts: 'bite', hands_on_chest: 'bite', touch_self: 'moan',
  masturbate: 'moan', climax: 'climax', spank_flinch: 'surprised',
  recoil: 'disgust', pull_away: 'disgust', cold_shoulder: 'pout', lean_kiss: 'kiss',
};
// A feeling read off the exchange (moods.json "feelings"), as a face.
const FROM_FEELING = { laughing: 'laugh', embarrassed: 'flustered', playful: 'wink', curious: 'curious',
                       confused: 'confused', surprised: 'surprised', touched: 'heart', annoyed: 'angry' };
// What she writes: *giggles*, *pouts*, a 😳. Keywords mode, like the 3D portrait.
// Lewd first, so a soft gasp is a moan; a lewd one while she's tame falls
// through to the next that fits.
// OWN: the avatar's own, by its pronoun (agent.json "pronouns"; she/her when it doesn't say).
const OWN = `(?:${cfg.pronouns?.[2] || 'her'}|my)`;
const KEYWORDS = [
  [new RegExp(`\\bbites? ${OWN} lip`), 'bite'], [/\bpanting\b|\bpants (softly|heavily|hard)|breathless/, 'pant'],
  [/\b(moan|whimper|gasps? softly)/, 'moan'],
  [/\bwink/, 'wink'], [/\b(giggl|titter|snicker)/, 'giggle'], [/\b(laugh|cackl)|😂|🤣/, 'laugh'],
  [/\bblush|😳/, 'flustered'], [/\bpout|\bhmph|😤/, 'pout'], [/\b(huff|glare|scowl)/, 'huff'],
  [/\b(gasp|startl)|😱|😮/, 'surprised'], [/\bshrug|🤷/, 'shrug'], [/\b(cr(y|ies|ying)\b|sobs?\b|sobbing|sniffl|tears? (up|well|stream|roll)|teary)|😭|😢/, 'cry'],
  [/\byawn|🥱/, 'yawn'], [/\b(kiss|smooch|mwah)|😘/, 'kiss'], [/\b(tongue|blep)|😛|😜/, 'blep'],
  [/\bsmirk|😏/, 'smug'], [/\b(hugs?\b|cuddl|snuggl)|🤗/, 'hug'], [/\bnod/, 'nod'], [new RegExp(`shakes? ${OWN} head`), 'no'],
  [new RegExp(`\\b(tilts? ${OWN} head|ponder|hmm+\\b)|🤔`), 'thinking'], [/\b(shy|bashful|fidget)/, 'shy'],
  [/❤|💕|😍|🥰/, 'heart'], [/\b(beam(s|ing)?|grin(s|ning)?)\b|😄|😁/, 'happy'],
];

// A mood's own resting shapes, and arousal's on top of them (face.json
// "moods" adds to or replaces these, by mood name or arousal word).
const MOOD_SHAPES = Object.assign({
  sulky: { mouth: 'pout' }, hurt: { mouth: 'wavy' }, annoyed: { mouth: 'flat' }, mad: { mouth: 'flat' },
  furious: { mouth: 'flat' }, flirty: { mouth: 'cat' }, cuddly: { mouth: 'cat' },
  'slightly aroused': { mouth: 'cat' }, aroused: { mouth: 'bite' }, 'very aroused': { mouth: 'pant' },
  'put off': { mouth: 'flat' }, 'very put off': { mouth: 'flat' },
}, spec.moods || {});

// ---------------------------------------------------------------------------
// What she's doing
// ---------------------------------------------------------------------------
const mind = { stage: 'idle', energy: 0, warmth: 0, label: '', row: '', face: null, tame: false, emote: '',
               arousalBand: '', lewd: false, lewdOk: false, voice: [], moodSeen: false };
const gmode = { mode: cfg.gestures || 'keywords', chat: cfg.chat_gestures !== false };
const feel = { face: {}, start: -1e9, seconds: 6 };
const doze = { on: false, v: 0, zNext: 0 };
const music = { on: false, bpm: 0, beatAt: 0 };
const play = { name: '', start: 0 };
const said = { done: new Set() };
const acts = createActs();
const fx = [];
const look = createLook();
const rand = (a, b) => a + Math.random() * (b - a);
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, +v || 0));
const damp = (cur, target, rate, dt) => cur + (target - cur) * (1 - Math.exp(-rate * dt));
// a lewd expression (pant, bite, moan): while lewd (or with moods off), or asked
// for by name - never on a stream with lewd off. The same rule as the 3D portrait.
const lewdOk = (asked = false) => !mind.tame && (asked || mind.lewdOk);

function stageOf(status) {
  const s = (status || '').toLowerCase();
  if (/listen|record/.test(s)) return 'listening';
  if (/transcrib|think|rethink|reminder|reflect/.test(s)) return 'thinking';
  if (/speak|chat/.test(s)) return 'speaking';
  if (/waking/.test(s)) return 'waking';
  return 'idle';
}

function express(name, asked = false) {
  const g = GESTURES[name] ? name : FROM_BODY[name];
  if (!g || (GESTURES[g].lewd && !lewdOk(asked))) return false;
  play.name = g; play.start = performance.now();
  for (const [kind, n] of GESTURES[g].fx || []) pop(kind, n);
  return true;
}

function pop(kind, n = 1) {
  const now = performance.now(), first = Math.random() < 0.5 ? -1 : 1;     // a burst alternates sides
  for (let i = 0; i < n; i++) fx.push({ kind, start: now + i * 260, side: i % 2 ? -first : first, x: rand(-1, 1) });
  if (fx.length > 24) fx.splice(0, fx.length - 24);
}

function emote(name) {
  const kind = { hearts: 'heart', anger: 'anger', sweat: 'sweat', question: 'question', zzz: 'zzz' }[name];
  if (kind) pop(kind, kind === 'heart' ? 3 : 1);
}

function actOut(piece) {
  // only what's inside *asides* and emoji: "I'm laughing at the bug" isn't a laugh
  const bits = acts.feed(piece).map(a => a.toLowerCase());
  bits.push(...(piece.match(/\p{Extended_Pictographic}/gu) || []));
  for (const bit of bits) {
    for (const [re, name] of KEYWORDS) {
      if (!re.test(bit) || said.done.has(bit + name)) continue;
      said.done.add(bit + name);
      if (express(name)) return;
    }
  }
}

function handle(ev) {
  switch (ev.t) {
    case 'background':  // /settings: what's behind her
      window.lunaBackground?.(ev.value);
      break;
    case 'stage': {
      const next = stageOf(ev.status);
      if (next === 'listening' && mind.stage === 'speaking') express('surprised');   // talked over
      else if (next === 'listening' && mind.stage !== 'listening') kick(nod, 0.5);
      if (next === 'waking' && mind.stage !== 'waking') express('surprised');
      mind.stage = next;
      look.setStage(next);
      break;
    }
    case 'gaze': look.setTarget(ev); break;
    case 'turn': acts.reset(); said.done.clear(); break;
    case 'tok':         // her reply as it streams: *giggles*, 😳 ...
      if (ev.p === 'a' && ev.s && !ev.draft && gmode.mode !== 'off') actOut(ev.s);     // draft: a second look nobody sees
      break;
    case 'said':        // the second look's answer, taken over the first
      if (ev.s && gmode.mode !== 'off') { acts.reset(); actOut(ev.s); }
      break;
    case 'gesture':     // a [tag], the meaning check, /portrait wave ...
      if ((ev.src === 'tag' || ev.src === 'meaning' || ev.src === 'aside') && gmode.mode === 'off') break;
      express(ev.name, !ev.src);            // no src: you asked for it (/portrait wave)
      break;
    case 'gesture_mode': gmode.mode = ev.mode; gmode.chat = ev.chat !== false; break;
    case 'chat':        // stream chat: !wave, !kiss, lol ...
      if (gmode.chat) fromChat(ev);
      break;
    case 'mood': {
      const w = +ev.warmth || 0;
      if (mind.moodSeen && (w > 0.85 && mind.warmth <= 0.85 || w - mind.warmth > 0.3)) express('heart');   // that landed
      const band = String(ev.arousal_band || '');
      if (mind.moodSeen && band.includes('put off') && !mind.arousalBand.includes('put off')) express('disgust');   // the mood just died
      mind.moodSeen = true;
      Object.assign(mind, { energy: +ev.energy || 0, warmth: w, label: String(ev.label || ''), row: String(ev.row || ''),
                            tame: !!ev.tame, face: ev.face && typeof ev.face === 'object' ? ev.face : null,
                            arousalBand: String(ev.arousal_band || '') });
      // an older Luna sent the lewd row as row: 'lewd'
      mind.lewd = !mind.tame && (typeof ev.lewd === 'boolean' ? ev.lewd : mind.row === 'lewd');
      mind.lewdOk = !mind.tame && (typeof ev.lewd_ok === 'boolean' ? ev.lewd_ok : mind.lewd);
      const em = typeof ev.emote === 'string' ? ev.emote : '';
      if (em !== mind.emote) emoteNext = performance.now() + rand(10, 40) * 1000;
      mind.emote = em;
      break;
    }
    case 'feeling':     // a quick one read off the exchange: laughing, embarrassed ...
      feel.face = ev.face || {}; feel.start = performance.now(); feel.seconds = +ev.seconds || 6;
      if (!express(FROM_FEELING[ev.name] || '') && ev.gesture) express(ev.gesture);
      if (ev.emote) emote(ev.emote);
      break;
    case 'emote': emote(ev.name); break;
    case 'doze':
      doze.on = !!ev.on;
      if (!doze.on && doze.v > 0.3) express('surprised');
      break;
    case 'music':
      Object.assign(music, { on: !!ev.on && ev.kind !== 'speech', bpm: +ev.bpm || 0, beatAt: +ev.beat_at || 0 });
      break;
    case 'tool': look.glance(0.6); break;
    case 'flags': {
      const flags = ev.flags || [];
      if (flags.some(f => /^(tool failed|no answer|cut off)/.test(f))) express('confused');
      else if (flags.length) tiltTo = 6;
      break;
    }
    case 'voice':
      if (ev.stop) { mind.voice.length = 0; break; }
      mind.voice.push({ env: ev.env || [], zcr: ev.zcr || [], fps: ev.fps || 30, start: performance.now() });
      if (mind.voice.length > 3) mind.voice.shift();
      break;
    case 'done': tiltTo = 0; break;
    case 'frame':       // the tools pane (a ?frame= page keeps its own)
      if (!params.get('frame') && ['bust', 'face', 'full'].includes(ev.frame)) framing = ev.frame;
      break;
    case 'reload':      // /portrait use switched the model
      if (ev.model && new URL(location.href).searchParams.has('model')) {
        const u = new URL(location.href); u.searchParams.set('model', ev.model); location.replace(u.toString());
      } else location.reload();
      break;
    // a face has no clothes, lights, props, hologram or sounds:
    // outfit, lights, match_light, prop, note, holo and sounds pass it by
  }
}

const chatCool = { cmd: 0, auto: 0 };
const CHAT_CMDS = { wave: 'happy', hi: 'happy', hello: 'happy', hug: 'hug', kiss: 'kiss', blowkiss: 'kiss',
                    bashful: 'shy', blush: 'flustered', wink: 'wink', boop: 'boop', laugh: 'laugh', shrug: 'shrug',
                    dance: 'happy', jump: 'happy', bounce: 'laugh' };
function fromChat(ev) {
  const t = String(ev.text || '').toLowerCase().trim(), now = performance.now();
  const cmd = t.match(/^!(\w+)/);
  if (cmd) {
    if (Object.hasOwn(CHAT_CMDS, cmd[1]) && now > chatCool.cmd) { chatCool.cmd = now + 5000; chatCool.auto = now + 8000; express(CHAT_CMDS[cmd[1]]); }
    return;
  }
  if (now < chatCool.auto) return;
  let pick = null;
  if (/\b(lol|lmao|rofl|kekw|haha+)\b|😂|🤣/.test(t) && Math.random() < 0.3) pick = 'laugh';
  else if (/\bhugs?\b.{0,20}\bluna\b|🤗/.test(t)) pick = 'hug';
  if (pick) { chatCool.auto = now + 12000; express(pick); }
}

function connect() {
  // relative: /portrait/events on the PC, a relay station's own stream on a tablet
  const es = new EventSource('events');
  es.onmessage = m => { try { handle(JSON.parse(m.data)); } catch (_) {} };
  es.onopen = () => say('');
  es.onerror = () => { if (!params.get('demo')) say('waiting for Luna…', true); };
}

// ---------------------------------------------------------------------------
// Life: blinks, breathing, nods, her voice
// ---------------------------------------------------------------------------
const blink = { next: performance.now() + 2000, t: -1, double: false };
function blinkShut(now) {
  if (blink.t < 0 && now >= blink.next) { blink.t = now; blink.double = Math.random() < 0.18; }
  if (blink.t < 0) return 0;
  const e = now - blink.t;
  if (e > 170) { blink.t = -1; blink.next = now + (blink.double ? 90 : rand(2200, 6500)); blink.double = false; return 0; }
  return e < 75 ? e / 75 : 1 - (e - 75) / 95;
}

const spring = (k, c) => ({ v: 0, vel: 0, k, c });
const nod = spring(120, 13);
function kick(sp, amount) { sp.vel += amount * 60; }
function stepSpring(sp, dt) { sp.vel += (-sp.k * sp.v - sp.c * sp.vel) * dt; sp.v += sp.vel * dt; }

// voice: the loudness envelope opens the mouth; how hissy it is (zcr)
// shapes it: ee and s wide and flat, a loud low one round, the rest ah.
// Each new syllable picks its shape, so it doesn't just flap.
const mouth = { level: 0, round: 0, wide: 0, roundTo: 0, wideTo: 0, syl: 0 };
function voiceNow(nowMs) {
  while (mind.voice.length) {
    const v = mind.voice[0];
    const i = Math.floor((nowMs - v.start) / 1000 * v.fps);
    if (i < v.env.length) return { level: v.env[i] || 0, zcr: v.zcr[i] ?? 0.1 };
    mind.voice.shift();
    if (mind.voice[0]) mind.voice[0].start = Math.max(mind.voice[0].start, nowMs);
  }
  return null;
}

let tiltTo = 0, emoteNext = 0, listenNext = 0;
const cur = { open: 0, mw: 46, curve: 0, browOn: 0, browAng: 0, browY: 0, browTilt: 0, lids: 0, eyeScale: 1,
              blush: 0, red: 0, lookX: 0, lookY: 0, bob: 0, shake: 0, tilt: 0, tears: 0, dots: 0 };
let last = performance.now();

// The face it rests on: the mood's (agent/moods.json "face", the same
// numbers the 3D portrait uses), a feeling on top for a few seconds.
function resting(nowMs) {
  const fw = clamp(1 - (nowMs - feel.start) / 1000 / feel.seconds);
  const f = mind.face;
  const w = mind.warmth, e = mind.energy;
  const base = f || { happy: clamp(w * 0.45 + e * 0.15, 0, 0.55), relaxed: clamp(w * 0.3 - e * 0.2, 0, 0.4),
                      sad: clamp(-e * 0.5 - w * 0.15, 0, 0.7), angry: clamp(-w * 0.6 - 0.1, 0, 0.7) };
  const k = name => Math.max(+base[name] || 0, (+feel.face[name] || 0) * fw);
  return { happy: k('happy'), relaxed: k('relaxed'), sad: k('sad'), angry: k('angry'), surprised: k('surprised'),
           blush: k('blush'), lids: k('lids') };
}

function target(nowMs, L) {
  const m = resting(nowMs);
  const hour = new Date().getHours();
  const sleepy = (hour >= 23 || hour < 6) && mind.stage === 'idle';
  const lewd = mind.lewd && lewdOk();
  const t = {
    curve: 24 * m.happy - 18 * m.sad - 9 * m.angry + 4 * m.relaxed,
    mw: 44 + 18 * m.happy - 8 * m.sad - 14 * m.surprised,
    open: 0.4 * m.surprised,
    eyeScale: 1 + 0.3 * m.surprised - 0.1 * m.relaxed,
    lids: Math.max(m.lids, m.relaxed * 0.3, sleepy ? 0.4 : 0),
    browOn: clamp(1.4 * (m.sad + m.angry + m.surprised) + (L.thinking ? 0.8 : 0)),
    browAng: 16 * m.sad - 18 * m.angry,
    browY: 10 * m.surprised + 3 * m.sad + L.brow * 8,
    browTilt: L.thinking ? 1 : 0,
    blush: m.blush, red: lewd ? 1 : 0,
    lookX: L.x, lookY: L.y, bob: 0, shake: 0, tilt: tiltTo + L.tilt * 6, tears: 0, dots: L.thinking ? 1 : 0,
    eye: m.happy > 0.62 ? 'arc' : 'dot', mouth: 'talk',
  };
  // the mood's shape, then arousal's over it (very aroused: panting)
  Object.assign(t, MOOD_SHAPES[mind.label] || {}, MOOD_SHAPES[mind.arousalBand] || {});
  if (!lewd && ['pant', 'bite'].includes(t.mouth)) t.mouth = 'talk';
  if (play.name) {
    const g = GESTURES[play.name], el = nowMs - play.start;
    if (el > g.ms) play.name = '';
    else {
      let f = g.at[0][1];
      for (const [at, v] of g.at) if (el >= at) f = v;
      Object.assign(t, f);
      if (f.brow) t.browOn = 1;
      if ('lookX' in f || 'lookY' in f) Object.assign(t, { lookX: f.lookX ?? 0, lookY: f.lookY ?? 0 });
    }
  }
  if (doze.v > 0.5) Object.assign(t, { eye: 'down', eyeL: undefined, eyeR: undefined, mouth: 'o', open: 0.15,
                                       browOn: 0, lookY: -0.4, tilt: 3, dots: 0 });
  return t;
}

// ---------------------------------------------------------------------------
// Drawing: 400 x 300, the face around (200, 140)
// ---------------------------------------------------------------------------
const f1 = n => (+n).toFixed(1);
const line = (x1, y1, x2, y2, cls = 'l') => `<path class="${cls}" d="M${f1(x1)} ${f1(y1)} L${f1(x2)} ${f1(y2)}"/>`;
const path = (d, cls = 'l') => `<path class="${cls}" d="${d}"/>`;
const heartPath = (x, y, s) => `M${f1(x)} ${f1(y + s * 1.2)} C${f1(x - s * 2)} ${f1(y - s * .1)} ${f1(x - s * .9)} ${f1(y - s * 1.7)} ${f1(x)} ${f1(y - s * .45)}
  C${f1(x + s * .9)} ${f1(y - s * 1.7)} ${f1(x + s * 2)} ${f1(y - s * .1)} ${f1(x)} ${f1(y + s * 1.2)}`;

function eye(x, y, kind, side, c, shut) {
  const r = 9 * c.eyeScale;
  if (kind === 'dot' || kind === 'wide') {
    const lid = Math.max(shut, c.lids * 0.8);
    if (lid > 0.82) return line(x - r * 1.4, y, x + r * 1.4, y);
    if (c.lids > 0.45 && kind === 'dot') {      // half-lidded: a lid line, the eye's lower half under it
      const top = y - r * (1 - c.lids) * 0.9;
      return line(x - r * 1.6, top, x + r * 1.6, top) +
             path(`M${f1(x - r * 1.15)} ${f1(top)} Q${f1(x)} ${f1(top + r * 2.8 * (1 - shut))} ${f1(x + r * 1.15)} ${f1(top)}`);
    }
    const rr = kind === 'wide' ? r * 1.3 : r, ry = Math.max(1.5, rr * (1 - lid));
    let s = `<ellipse class="l" cx="${f1(x)}" cy="${f1(y)}" rx="${f1(rr)}" ry="${f1(ry)}"/>`;
    if (kind === 'wide' && ry > 6) s += `<circle class="f" cx="${f1(x)}" cy="${f1(y)}" r="3.5"/>`;
    return s;
  }
  if (shut > 0.6 && kind !== 'x' && kind !== 'cry') return line(x - r * 1.4, y, x + r * 1.4, y);
  switch (kind) {
    case 'arc': return path(`M${f1(x - r * 1.5)} ${f1(y + 4)} Q${f1(x)} ${f1(y - r * 1.8)} ${f1(x + r * 1.5)} ${f1(y + 4)}`);
    case 'down': return path(`M${f1(x - r * 1.4)} ${f1(y - 2)} Q${f1(x)} ${f1(y + r * 1.2)} ${f1(x + r * 1.4)} ${f1(y - 2)}`);
    case 'line': return line(x - r * 1.4, y, x + r * 1.4, y);
    case 'heart': return `<g class="red">${path(heartPath(x, y, r * 1.1))}</g>`;
    case 'x': {        // > on the left, < on the right: squeezed shut
      const d = side < 0 ? 1 : -1;
      return path(`M${f1(x - d * r * 1.2)} ${f1(y - r)} L${f1(x + d * r * 1.1)} ${f1(y)} L${f1(x - d * r * 1.2)} ${f1(y + r)}`);
    }
    case 'spiral': {
      let d = `M${f1(x)} ${f1(y)}`;
      for (let a = 0; a < 14; a += 0.5) d += ` L${f1(x + Math.cos(a + performance.now() / 300) * a * 0.95)} ${f1(y + Math.sin(a + performance.now() / 300) * a * 0.95)}`;
      return path(d, 'l t');
    }
    case 'cross':      // booped: both pupils on her nose
      return `<ellipse class="l" cx="${f1(x)}" cy="${f1(y)}" rx="${f1(r * 1.25)}" ry="${f1(r * 1.25)}"/>` +
             `<circle class="f" cx="${f1(x - side * r * 0.55)}" cy="${f1(y + 2)}" r="4"/>`;
    case 'cry': return path(`M${f1(x - r * 1.4)} ${f1(y + 3)} Q${f1(x)} ${f1(y - r * 1.3)} ${f1(x + r * 1.4)} ${f1(y + 3)}`);
  }
  return '';
}

function mouthShape(x, y, c, kind, talking) {
  const w = c.mw / 2, cv = c.curve;
  if (talking || kind === 'talk' || kind === 'D' || kind === 'yawn' || kind === 'o') {
    let open = c.open, round = 0, wide = 0;
    if (talking) { open = Math.max(open, mouth.level); round = mouth.round; wide = mouth.wide; }
    if (kind === 'o') round = Math.max(round, 1), open = Math.max(open, 0.35);
    if (kind === 'yawn') round = Math.max(round, 0.6), open = Math.max(open, 0.8);
    const h = open * 30 * (1 - wide * 0.45);
    const ww = w * (1 - round * 0.55) * (1 + wide * 0.25);
    const lift = cv * 0.35 * (1 - round);
    if (h < 2.5 && kind !== 'D') return path(`M${f1(x - ww)} ${f1(y - lift)} Q${f1(x)} ${f1(y + cv)} ${f1(x + ww)} ${f1(y - lift)}`);
    const top = kind === 'D' ? y - lift : y - lift - h * (0.2 + round * 0.35);
    const bot = y + Math.max(cv, 0) * 0.7 + h * (kind === 'D' ? 1.2 : 1);
    const k = 0.55 + round * 0.35;          // how round the sides are
    const d = `M${f1(x - ww)} ${f1(y - lift)} C${f1(x - ww * k)} ${f1(top)} ${f1(x + ww * k)} ${f1(top)} ${f1(x + ww)} ${f1(y - lift)}
               C${f1(x + ww * k)} ${f1(bot)} ${f1(x - ww * k)} ${f1(bot)} ${f1(x - ww)} ${f1(y - lift)} Z`;
    let s = path(d, 'l in');
    const c0 = y - lift, low = c0 + 0.75 * (bot - c0), high = c0 + 0.75 * (top - c0);   // where the curves really reach
    if (low - high > 16 && wide < 0.5 && (kind === 'D' || talking))       // tongue
      s += path(`M${f1(x - ww * 0.4)} ${f1(low - 3)} Q${f1(x)} ${f1(low - (low - high) * 0.55)} ${f1(x + ww * 0.4)} ${f1(low - 3)}`, 'l t');
    else if (wide > 0.5 && low - high > 8) s += line(x - ww * 0.5, high + 5, x + ww * 0.5, high + 5, 'l t');   // teeth
    return s;
  }
  switch (kind) {
    case 'cat':    // :3
      return path(`M${f1(x - 22)} ${f1(y - 4)} Q${f1(x - 11)} ${f1(y + 10)} ${f1(x)} ${f1(y - 1)} Q${f1(x + 11)} ${f1(y + 10)} ${f1(x + 22)} ${f1(y - 4)}`);
    case 'pout':
      return path(`M${f1(x - 17)} ${f1(y + 6)} Q${f1(x)} ${f1(y - 9)} ${f1(x + 17)} ${f1(y + 6)}`) +
             path(`M${f1(x - 7)} ${f1(y + 11)} Q${f1(x)} ${f1(y + 15)} ${f1(x + 7)} ${f1(y + 11)}`, 'l t');
    case 'kiss':   // a little 3
      return path(`M${f1(x - 4)} ${f1(y - 12)} Q${f1(x + 10)} ${f1(y - 10)} ${f1(x + 1)} ${f1(y - 1)} Q${f1(x + 10)} ${f1(y + 8)} ${f1(x - 4)} ${f1(y + 10)}`);
    case 'wavy': {
      let d = `M${f1(x - w)} ${f1(y)}`;
      for (let i = 1; i <= 8; i++) d += ` L${f1(x - w + i * w / 4)} ${f1(y + (i % 2 ? -4 : 4) - cv * 0.2)}`;
      return path(d, 'l t');
    }
    case 'bite':   // biting her lip: a smile, a tooth pressed into the lower lip
      return path(`M${f1(x - w * 0.8)} ${f1(y - 3)} Q${f1(x)} ${f1(y + 10)} ${f1(x + w * 0.8)} ${f1(y - 3)}`) +
             path(`M${f1(x - 7)} ${f1(y + 1)} L${f1(x - 4)} ${f1(y + 8)} L${f1(x)} ${f1(y + 2)}`, 'l t');
    case 'tongue':
      return path(`M${f1(x - w)} ${f1(y - 4)} Q${f1(x)} ${f1(y + 12)} ${f1(x + w)} ${f1(y - 4)}`) +
             path(`M${f1(x - 4)} ${f1(y + 4)} Q${f1(x + 6)} ${f1(y + 24)} ${f1(x + 14)} ${f1(y + 3)}`, 'l in');
    case 'pant': {  // open, catching her breath
      const p = 0.45 + 0.25 * Math.sin(performance.now() / 260);
      return mouthShape(x, y, Object.assign({}, c, { open: p, mw: 30 }), 'D', false);
    }
    case 'flat': return line(x - w * 0.7, y + cv * 0.2, x + w * 0.7, y - cv * 0.1);
  }
  return path(`M${f1(x - w)} ${f1(y - cv * 0.35)} Q${f1(x)} ${f1(y + cv)} ${f1(x + w)} ${f1(y - cv * 0.35)}`);
}

// the little things that pop up around her: hearts, sweat, steam, zzz ...
const FX = {
  heart:    { ms: 2600, red: true, draw: (e, k, X, Y) => path(heartPath(X + 120 * e.side + e.x * 25, Y - 20 - k * 80, 8 + 3 * Math.sin(k * 9))) },
  sweat:    { ms: 2000, draw: (e, k, X, Y) => { const x = X + 112, y = Y - 70 + k * 22;
              return path(`M${f1(x)} ${f1(y - 12)} Q${f1(x + 10)} ${f1(y + 2)} ${f1(x)} ${f1(y + 8)} Q${f1(x - 10)} ${f1(y + 2)} ${f1(x)} ${f1(y - 12)}`, 'l t'); } },
  anger:    { ms: 2200, draw: (e, k, X, Y) => { const x = X + 105, y = Y - 85, s = 9 * (1 + 0.15 * Math.sin(k * 30));
              return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) =>
                path(`M${f1(x + a * s * 0.4)} ${f1(y + b * s * 1.3)} Q${f1(x + a * s * 0.4)} ${f1(y + b * s * 0.4)} ${f1(x + a * s * 1.3)} ${f1(y + b * s * 0.4)}`, 'l t')).join(''); } },
  question: { ms: 2400, draw: (e, k, X, Y) => { const x = X + 120, y = Y - 80 - 6 * Math.sin(k * 8);
              return path(`M${f1(x - 8)} ${f1(y - 8)} Q${f1(x - 6)} ${f1(y - 20)} ${f1(x + 3)} ${f1(y - 19)} Q${f1(x + 12)} ${f1(y - 16)} ${f1(x + 8)} ${f1(y - 7)} Q${f1(x)} ${f1(y - 2)} ${f1(x)} ${f1(y + 4)}`, 'l t') +
                     `<circle class="f" cx="${f1(x)}" cy="${f1(y + 13)}" r="3"/>`; } },
  excl:     { ms: 900, draw: (e, k, X, Y) => line(X + 118, Y - 100 - k * 6, X + 118, Y - 78 - k * 6, 'l t') +
                     `<circle class="f" cx="${f1(X + 118)}" cy="${f1(Y - 66 - k * 6)}" r="3"/>` },
  steam:    { ms: 1400, draw: (e, k, X, Y) => { const x = X + e.side * (45 + e.x * 20), y = Y - 85 - k * 30;
              return path(`M${f1(x)} ${f1(y + 10)} Q${f1(x - 8)} ${f1(y)} ${f1(x)} ${f1(y - 6)} Q${f1(x + 8)} ${f1(y - 12)} ${f1(x)} ${f1(y - 20)}`, 'l t'); } },
  sparkle:  { ms: 1200, draw: (e, k, X, Y) => { const x = X + e.side * 120 + e.x * 12, y = Y - 55 + e.x * 30, s = 11 * Math.sin(Math.PI * k);
              return path(`M${f1(x)} ${f1(y - s)} Q${f1(x)} ${f1(y)} ${f1(x + s)} ${f1(y)} Q${f1(x)} ${f1(y)} ${f1(x)} ${f1(y + s)}
                           Q${f1(x)} ${f1(y)} ${f1(x - s)} ${f1(y)} Q${f1(x)} ${f1(y)} ${f1(x)} ${f1(y - s)}`, 'l t'); } },
  zzz:      { ms: 3600, draw: (e, k, X, Y) => { const s = 6 + 6 * k, x = X + 105 + k * 40, y = Y - 70 - k * 50;
              return path(`M${f1(x - s)} ${f1(y - s)} L${f1(x + s)} ${f1(y - s)} L${f1(x - s)} ${f1(y + s)} L${f1(x + s)} ${f1(y + s)}`, 'l t'); } },
  note:     { ms: 2600, draw: (e, k, X, Y) => { const x = X + e.side * 130 + Math.sin(k * 7) * 6, y = Y - 20 - k * 70;
              return `<ellipse class="f" cx="${f1(x)}" cy="${f1(y)}" rx="5" ry="4"/>` +
                     path(`M${f1(x + 4.5)} ${f1(y)} L${f1(x + 4.5)} ${f1(y - 20)} Q${f1(x + 9)} ${f1(y - 16)} ${f1(x + 12)} ${f1(y - 10)}`, 'l t'); } },
};

const FRAMES = { bust: 1, face: 1.25, full: 0.8 };

function draw() {
  const nowMs = performance.now(), now = nowMs / 1000;
  const dt = Math.min((nowMs - last) / 1000, 0.05);
  last = nowMs;
  const L = look.update(now);
  const t = target(nowMs, L);

  // voice -> mouth
  const v = voiceNow(nowMs);
  const level = v ? clamp(v.level * 1.3) : 0;
  if (v && level > 0.15 && nowMs > mouth.syl) {      // about a syllable's length: a new shape
    const r = Math.random(), hiss = v.zcr > 0.18;
    mouth.roundTo = !hiss && r < 0.3 ? 1 : 0;
    mouth.wideTo = hiss || r > 0.75 ? 1 : 0;
    mouth.syl = nowMs + rand(110, 220);
  }
  mouth.level = damp(mouth.level, level, level > mouth.level ? 32 : 14, dt);
  mouth.round = damp(mouth.round, v ? mouth.roundTo : 0, 14, dt);
  mouth.wide = damp(mouth.wide, v ? mouth.wideTo : 0, 14, dt);
  const talking = mouth.level > 0.06;

  // ease the numbers
  for (const k of Object.keys(cur)) {
    const goal = t[k] ?? 0;
    cur[k] = damp(cur[k], goal, k === 'bob' || k === 'shake' ? 22 : k === 'lookX' || k === 'lookY' ? 12 : 8, dt);
  }
  doze.v = damp(doze.v, doze.on ? 1 : 0, doze.on ? 0.6 : 5, dt);
  if (doze.on && nowMs > doze.zNext) { pop('zzz'); doze.zNext = nowMs + rand(2500, 4000); }

  // listening: a small nod now and then; a mood's emote, rarely
  if (mind.stage === 'listening' && nowMs > listenNext) { if (listenNext) kick(nod, rand(0.2, 0.4)); listenNext = nowMs + rand(2500, 5000); }
  else if (mind.stage !== 'listening') listenNext = 0;
  if (mind.emote && emoteNext && nowMs > emoteNext) { emote(mind.emote); emoteNext = nowMs + rand(25, 60) * 1000; }
  if (music.on && Math.random() < dt / 3) pop('note');
  stepSpring(nod, dt);

  // where the face sits: breathing, nods, music, a tilt
  let beat = 0;
  if (music.on && music.bpm) beat = Math.abs(Math.sin(Math.PI * (Date.now() / 1000 - music.beatAt) * music.bpm / 60)) * 5;
  const breath = Math.sin(now * 1.15) * 2;
  const X = 200 + cur.lookX * 10 + cur.shake, Y = 140 + breath + cur.bob + nod.v * 6 - beat - cur.lookY * 6 + doze.v * 8;
  const scale = FRAMES[framing] || 1;
  const ex = 62, ey = Y - 8;
  const px = cur.lookX * 7, py = -cur.lookY * 5;          // the eyes look about inside the face
  const shut = mind.stage === 'waking' ? 0 : blinkShut(nowMs);

  let ink = '', red = '';
  // brows
  if (cur.browOn > 0.04) {
    const a = cur.browAng, by = ey - 34 - cur.browY, tl = cur.browTilt * 5;
    ink += `<g style="opacity:${f1(cur.browOn)}">` +
           line(X - ex - 20, by + a * 0.35 + tl, X - ex + 18, by - a * 0.35 + tl) +     // inner end on the right
           line(X + ex - 18, by - a * 0.35 - tl, X + ex + 20, by + a * 0.35 - tl) + '</g>';
  }
  // eyes
  for (const side of [-1, 1]) {
    const kind = (side < 0 ? t.eyeL : t.eyeR) || t.eye;
    const s = eye(X + side * ex + px, ey + py, kind, side, cur, shut);
    if (kind === 'heart') red += s.replace(/^<g class="red">|<\/g>$/g, ''); else ink += s;
  }
  // tears
  if (cur.tears > 0.1) for (const side of [-1, 1]) {
    const x = X + side * ex + px + side * 6, y0 = ey + 8, len = 50 * cur.tears;
    ink += path(`M${f1(x)} ${f1(y0)} Q${f1(x + side * 4)} ${f1(y0 + len / 2)} ${f1(x)} ${f1(y0 + len)}`, 'l t');
  }
  // blush: her ink's hatching; in a lewd mood (and gestures), red, with a warm glow behind it
  if (cur.blush > 0.04) {
    const hatch = () => [-1, 1].map(side => [0, 10, 20].map(d =>
      line(X + side * (ex + 4) + d - 10, Y + 26, X + side * (ex + 4) + d - 16, Y + 37, 'l t')).join('')).join('');
    if (cur.red < 0.98) ink += `<g style="opacity:${f1(cur.blush * (1 - cur.red))}">${hatch()}</g>`;
    if (cur.red > 0.02) {
      red += `<g style="opacity:${f1(cur.blush * cur.red)}">` + [-1, 1].map(side =>
        `<ellipse class="cheek" cx="${f1(X + side * (ex + 2))}" cy="${f1(Y + 31)}" rx="26" ry="11"/>`).join('') + hatch() + '</g>';
    }
  }
  // mouth
  ink += mouthShape(X + px * 0.4, Y + 58, cur, t.mouth || 'talk', talking && !['kiss', 'tongue', 'bite', 'pout'].includes(t.mouth));
  // thinking dots
  if (cur.dots > 0.3) {
    const n = Math.floor(nowMs / 350) % 4;
    for (let i = 0; i < n; i++) ink += `<circle class="f" cx="${f1(X + 112 + i * 17)}" cy="${f1(Y - 62 - i * 10)}" r="4.5"/>`;
  }
  // pop-ups
  for (let i = fx.length - 1; i >= 0; i--) {
    const e = fx[i], d = FX[e.kind];
    if (!d) { fx.splice(i, 1); continue; }
    const k = (nowMs - e.start) / d.ms;
    if (k < 0) continue;
    if (k >= 1) { fx.splice(i, 1); continue; }
    const s = `<g style="opacity:${f1(Math.min(1, (1 - k) * 3))}">${d.draw(e, k, X, Y)}</g>`;
    if (d.red) red += s; else ink += s;
  }

  const tilt = cur.tilt + doze.v * 3;
  svg.innerHTML = `<g transform="translate(200 150) scale(${scale}) translate(-200 -150) rotate(${f1(tilt)} 200 160)">` +
                  `<g class="ink">${ink}</g><g class="red">${red}</g></g>`;
  requestAnimationFrame(draw);
}
requestAnimationFrame(draw);
say('');

// ---------------------------------------------------------------------------
function fakeVoice(seconds = 2.4) {
  const fps = 30, env = [], zcr = [];
  for (let i = 0; i < seconds * fps; i++) {
    env.push(+(Math.abs(Math.sin(i / fps * Math.PI * 4.2)) * rand(0.45, 0.9)).toFixed(2));
    zcr.push(+rand(0.03, 0.28).toFixed(2));
  }
  handle({ t: 'voice', env, zcr, fps });
}

if (params.get('debug')) {
  const box = document.getElementById('dbuttons');
  const add = (label, fn) => { const b = document.createElement('button'); b.textContent = label; b.onclick = fn; box.appendChild(b); };
  add('talk', () => { handle({ t: 'stage', status: 'Speaking...' }); fakeVoice(3); });
  add('listen', () => handle({ t: 'stage', status: 'Listening...' }));
  add('think', () => handle({ t: 'stage', status: 'Thinking...' }));
  add('idle', () => handle({ t: 'stage', status: 'Idle' }));
  add('doze', () => handle({ t: 'doze', on: !doze.on }));
  add('music', () => handle({ t: 'music', on: !music.on, bpm: 120, beat_at: Date.now() / 1000 }));
  for (const name of Object.keys(GESTURES)) add(name, () => express(name, true));
  // every mood, as the portrait gets it
  const pick = document.createElement('select');
  pick.add(new Option('mood…', ''));
  for (const m of cfg.moods || []) pick.add(new Option(`${m.name} (${m.group})`, m.name));
  pick.onchange = () => {
    const m = (cfg.moods || []).find(x => x.name === pick.value);
    if (m) handle({ t: 'mood', label: m.name, row: m.row, energy: m.energy, warmth: m.warmth, face: m.face, emote: m.emote });
  };
  document.getElementById('dtune').appendChild(pick);
  document.getElementById('dexpr').textContent = Object.keys(GESTURES).join(', ');
  document.getElementById('dbones').textContent = `${cfg.model}\na line face: no bones`;
  setInterval(() => { document.getElementById('dstate').textContent =
    `${mind.stage} · ${mind.label || 'no mood word'}` + (play.name ? `\nplaying ${play.name}` : ''); }, 300);
}
window.portrait = { handle, express, fakeVoice, mind, look, GESTURES, setFrame: f => { framing = f; } };

if (params.get('demo')) {
  (async () => {
    const step = (ms, ev) => new Promise(r => setTimeout(() => { if (ev) handle(ev); r(); }, ms));
    for (;;) {
      await step(2500, { t: 'stage', status: 'Listening...' });
      await step(2200, { t: 'turn' });
      await step(300, { t: 'stage', status: 'Thinking...' });
      await step(2600, { t: 'stage', status: 'Speaking...' }); fakeVoice(3.0);
      await step(3200, { t: 'mood', energy: 0.5, warmth: 0.9, face: { happy: 0.45 } });
      await step(400, { t: 'stage', status: 'Idle' });
      await step(1500, { t: 'gesture', name: 'wink' });
      await step(5000, { t: 'mood', energy: 0, warmth: 0.2 });
    }
  })();
} else {
  connect();
}
