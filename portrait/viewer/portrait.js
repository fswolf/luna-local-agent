// Luna's portrait: a VRM model that follows what she's doing.
//
// Everything it reacts to comes from the live monitor's event stream
// (/events, the same one /monitor reads): the stage she's at, her mood,
// tool calls, and - while she talks - the loudness envelope of each
// sentence as it starts playing, which is what moves her mouth. Nothing
// here talks back to the assistant.
//
//   ?bg=transparent   for an OBS browser source
//   ?frame=face       closer crop (default: bust); ?frame=full, all of her.
//                     Without it, config.json portrait.frame, switched live from the tools pane
//   ?debug=1          bone list and test buttons
//   ?demo=1           acts out a fake conversation, no assistant needed
//   ?holo=1 / ?holo=0 the hologram look on or off (overrides config.json)
//   ?fan=1            for an HDMI hologram fan: black, all of her, centred, nothing else
//   ?nocast           never cast to a WiFi hologram fan from this page (fan.js)
//   ?lights=1 / ?lights=0  her light strips on or off (overrides config.json)
//   ?scene=3d / ?scene=2d  in the 3D room or not (room.js; overrides config.json portrait.scene)

import { THREE, GLTFLoader, VRMLoaderPlugin, VRMUtils,
         VRMAnimationLoaderPlugin, createVRMAnimationClip } from './vendor/luna-three.js';
import { createLook } from './look.js';
import { createHologram3D } from './hologram3d.js';
import { createEmotes } from './emotes.js';
import { createTouch } from './touch.js';
import { createFan } from './fan.js';
import { createProps } from './props.js';
import { createOutfits } from './outfits.js';
import { createLights } from './lights.js';
import { createAmbient } from './ambient.js';
import { createRoom } from './room.js';
import { turnAsked } from './turns.js';
import { createActs } from './acts.js';
import { createGestures, GESTURES, IDLE, NAMES as GESTURE_NAMES, FAILED as GESTURE_FAILED, KEYWORDS as GESTURE_KEYWORDS, LEGACY_TAGS } from './gestures.js';
import { bindFaceLayers, blush, drool, tears, updateBlush, updateBrows, updateTears } from './face_layers.js';
import { bindDebugPanel, debugPanel } from './debug_panel.js';
import { fingers } from './gestures/_pose.js';

bindDebugPanel({
  get blink() { return blink; },
  get camera() { return camera; },
  get cfg() { return cfg; },
  get clock() { return clock; },
  get ears() { return ears; },
  get emote() { return emote; },
  get emoteLast() { return emoteLast; }, set emoteLast(v) { emoteLast = v; },
  get fakeVoice() { return fakeVoice; },
  get fan() { return fan; },
  get fx() { return fx; },
  get gesture() { return gesture; },
  get refused() { return refused; },
  get handle() { return handle; },
  get has() { return has; },
  get holo() { return holo; },
  get idlePool() { return idlePool; },
  get ambient() { return ambient; },
  get lights() { return lights; },
  get lightsCfg() { return lightsCfg; },
  get mind() { return mind; },
  get moodBand() { return moodBand; },
  get mouthShut() { return mouthShut; },
  get moves() { return moves; },
  get orbit() { return orbit; },
  get params() { return params; },
  get props() { return props; },
  get outfits() { return outfits; },
  get renderer() { return renderer; },
  get setHolo() { return setHolo; },
  get setLights() { return setLights; },
  get spankSlider() { return spankSlider; },
  get studio() { return studio; }, set studio(v) { studio = v; },
  get throbAt() { return throbAt; }, set throbAt(v) { throbAt = v; },
  get twitch() { return twitch; },
  get vrm() { return vrm; },
});


bindFaceLayers({
  get camera() { return camera; },
  get cfg() { return cfg; },
  get damp() { return damp; },
  get fx() { return fx; },
  get has() { return has; },
  get mind() { return mind; },
  get moodNow() { return moodNow; },
  get vrm() { return vrm; },
});


const params = new URLSearchParams(location.search);
const note = document.getElementById('note');
const say = (text, keep) => {
  note.textContent = text;
  note.classList.toggle('hidden', !keep && !text);
};

if (params.get('bg') === 'transparent') document.body.classList.add('transparent');
if (params.get('debug')) document.body.classList.add('debug');

const cfg = await fetch('config.json' + location.search).then(r => r.json()).catch(() => ({}));
// ?fan=1: the page an HDMI hologram fan shows. Black is invisible on a fan.
const fanView = params.get('fan') === '1';
if (fanView) document.body.classList.add('fan');
let framing = params.get('frame') || (fanView ? cfg.fan?.framing || 'full' : cfg.frame) || 'bust';   // bust, face or full
let framingSet = framing;   // the frame setting, kept while the 3D room has her at full body

// ---------------------------------------------------------------------------
// Scene
// ---------------------------------------------------------------------------
// stencil: clothes mark where they're drawn so the bum blush stays off them (buildBumBlush)
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true, stencil: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setSize(innerWidth, innerHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.shadowMap.enabled = true;                  // only the 3D room has a light that casts one (room.js)
renderer.shadowMap.type = THREE.PCFShadowMap;      // soft edges from the light's shadow.radius (room.js)
renderer.setClearColor(0x000000, fanView ? 1 : 0);
document.body.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(22, innerWidth / innerHeight, 0.05, 20);

const hemi = new THREE.HemisphereLight(0xf3e6ff, 0x2a1838, 1.35);
scene.add(hemi);
const key = new THREE.DirectionalLight(0xfff4f8, 1.6);
key.position.set(-0.6, 1.2, 1.4);
scene.add(key);
const rim = new THREE.DirectionalLight(0xd070ff, 1.4);  // the wallpaper's magenta back-light
rim.position.set(0.8, 0.6, -1.2);
scene.add(rim);
// her lights take on the colours of the picture behind her (ambient.js); ?matchlight=0 for her own
const ambient = createAmbient({ THREE, hemi, key, rim,
  amount: params.has('matchlight') ? +params.get('matchlight') : (cfg.match_light ?? 0.6) });
const emotes = createEmotes(THREE, scene);   // hearts, sweat drop... beside her head
// The 3D room (room.js, portrait.scene "3d"): she stands in portrait/room/room.glb and the
// background setting rests. See-through (OBS) and the fan page get her alone.
const room = cfg.room && !fanView && params.get('bg') !== 'transparent'
  ? createRoom({ THREE, GLTFLoader, info: cfg.room, stage: scene, shadow: cfg.room_shadow }) : null;
const ROOM_PITCH = 0.13;   // radians: the room's usual view looks down on her a little (about 7.5 degrees)
async function setScene(value) {
  const on = room ? await room.want(value === '3d') : false;
  document.body.classList.toggle('room3d', on);     // the page's background steps aside (index.html, ambient.js)
  if (room && !params.get('debug')) { orbit.yaw = 0; orbit.pitch = on ? ROOM_PITCH : 0; orbit.zoom = 1; roomLook.easing = false; }   // the room's usual view, or its look around ends
  const want = on ? 'full' : framingSet;             // the room is made to be seen whole
  if (want !== framing) { framing = want; frame(); }
}
setScene(params.get('scene') || cfg.scene);

// The hologram look: config.json "hologram": {"enabled": true}, or ?holo=1.
// The URL sets how it starts; /holo and the tools pane switch it live.
const holoCfg = cfg.hologram || {};
const holoOn = params.has('holo') ? params.get('holo') !== '0' : !!holoCfg.enabled && !fanView;   // a fan is the hologram
let holo = holoOn ? createHologram3D(THREE, renderer, holoCfg) : null;
// Light strips (lights.js): config.json portrait.lights, switched live by
// /lights, the tools pane and /settings. Built the first time they're on,
// so a model that never uses them pays nothing.
let lights = null, lightsTried = false;
function lightsCfg(s) {
  const out = { ...(s || {}) };
  if (params.has('lights')) out.enabled = params.get('lights') !== '0';
  return out;
}
function setLights(s) {
  cfg.lights = s;
  if (lights) { lights.set(lightsCfg(s)); return; }
  if (!lightsCfg(s).enabled || lightsTried || !vrm) return;
  lightsTried = true;
  createLights(THREE, vrm, cfg.model, lightsCfg(s))
    .then(l => { lights = l; if (!l) console.info('no light strips for this model (portrait/lights.py makes them)'); })
    .catch(e => console.warn('light strips:', e));
}

function setHolo(on) {
  if (on) { if (holo) holo.on(); else { holo = createHologram3D(THREE, renderer, holoCfg); holo.set('rim', base.rim); } }
  else holo?.off();
}

addEventListener('resize', () => {
  renderer.setSize(innerWidth, innerHeight);
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
  frame();
});

// ---------------------------------------------------------------------------
// Model
// ---------------------------------------------------------------------------
let vrm = null;

// portrait.jiggle: the bust's spring bones (VRoid's J_Sec_*_Bust), from the
// model's own settings (0: VRoid's are stiff, they barely move) to loose (1).
// Only the springs already in the model; one without them is left alone.
let bustOwn = null;
function setJiggle(amount) {
  const a = Math.max(0, Math.min(1, Number(amount) || 0));
  if (!vrm?.springBoneManager) return;
  if (!bustOwn || bustOwn.vrm !== vrm) {      // a new model: its own springs
    bustOwn = [];
    bustOwn.vrm = vrm;
    for (const j of vrm.springBoneManager.joints || [])
      if (/bust/i.test(j.bone?.name || '')) bustOwn.push({ j, own: { ...j.settings, gravityDir: j.settings.gravityDir.clone() } });
  }
  const mix = (from, to) => from + (to - from) * a;
  for (const { j, own } of bustOwn) {
    j.settings.stiffness = mix(own.stiffness, 0.12);      // softer: it lags and swings
    j.settings.dragForce = mix(own.dragForce, 0.22);      // ...and settles, not wobbling on
    j.settings.gravityPower = mix(own.gravityPower, 0.12);
    j.settings.gravityDir.copy(own.gravityDir.lengthSq() ? own.gravityDir : { x: 0, y: -1, z: 0 });
  }
}
let moves = null;            // gestures.js: wave, hug, jump, idle things
let fan = null;              // fan.js: casting to a WiFi hologram fan
let fx = 1;                  // -1 on a VRM 0.x model: it faces the other way in its own space
const ears = [];             // {node, rest, angle, vel, side}
const has = new Set();       // expression names this model has

async function load(url) {
  const loader = new GLTFLoader();
  loader.register(parser => new VRMLoaderPlugin(parser));
  const gltf = await loader.loadAsync(url, ev => {
    if (ev.total) say(`loading ${Math.round(100 * ev.loaded / ev.total)}%`, true);
  });
  const model = gltf.userData.vrm;

  if (!model) throw new Error(`${url} isn't a VRM`);

  VRMUtils.removeUnnecessaryVertices(gltf.scene);
  VRMUtils.combineSkeletons?.(gltf.scene);

  if (model.meta?.metaVersion === '0') VRMUtils.rotateVRM0(model);

  model.scene.traverse(o => {
    o.frustumCulled = false;
    if (o.isMesh) { o.castShadow = true; o.receiveShadow = false; }   // her shadow on the room's floor (room.js); none on herself
    // Painted with vertex colours (some generated and hand-made models are):
    // MToon ignores them unless asked to use them.
    if (o.isMesh && o.geometry?.attributes?.color) {
      for (const m of [].concat(o.material)) { m.vertexColors = true; m.needsUpdate = true; }
    }
  });
  scene.add(model.scene);

  for (const e of model.expressionManager?.expressions || []) has.add(e.expressionName);

  // Ears: nodes called Ear_L / ear.R / ..., or whatever config.json names.
  const wanted = new Set((cfg.ear_bones || []).map(s => s.toLowerCase()));
  model.scene.traverse(o => {
    const n = (o.name || '').toLowerCase();
    const named = wanted.size ? wanted.has(n)
      : (/(^|[^a-z])ear([^a-z]|$)|ear_?[lr]\b|ears?$/.test(n) && !/(hear|year|pearl|gear|earring)/.test(n)
         || /catear_?1(_\d+)?$/.test(n)) && !o.isMesh;   // VRoid: J_Opt_L_CatEar1_01, the root of each ear
    if (named && !ears.some(e => e.node === o)) {
      const world = new THREE.Vector3();
      o.getWorldPosition(world);
      ears.push({ node: o, rest: o.quaternion.clone(), x: 0, vx: 0, z: 0, vz: 0,
                  side: world.x >= 0 ? 1 : -1 });
    }
  });

  return model;
}

function frame() {
  if (!vrm) return;
  const head = vrm.humanoid.getNormalizedBoneNode('head');
  const p = new THREE.Vector3();
  head.getWorldPosition(p);
  const face = framing === 'face', full = framing === 'full';
  const height = full ? p.y + 0.45 : face ? 0.30 : 0.46;   // metres that should fit top to bottom
  const width = full ? 1.0 : face ? 0.24 : 0.40;           // ...and side to side
  const tan = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
  const dist = Math.max((height / 2) / tan, (width / 2) / (tan * camera.aspect));
  const lookY = full ? (p.y + 0.3) / 2 : p.y + (face ? 0.065 : 0.02);
  camera.position.set(0, lookY + 0.01, p.z + dist);
  camera.lookAt(0, lookY, p.z);
  base.follow = full ? 0 : 0.7;   // close crops follow her up when she jumps
  base.dist = dist;
  base.lookY = lookY;
  base.headZ = p.z;
  base.headY ||= p.y;   // her standing height, measured once (the fan's framing keeps to it)
  // the hologram's rim is drawn in pixels: thinner when she's smaller on screen, so full
  // body doesn't swallow her fingers and toes (1 at the bust, softened by the square root)
  const bust = Math.max(0.23 / tan, 0.20 / (tan * camera.aspect));
  base.rim = Math.min(1.3, Math.max(0.4, Math.sqrt(bust / dist)));
  holo?.set('rim', base.rim);
}

const base = { lookY: 1.45, headZ: 0, follow: 0.7, dist: 2, headY: 0, rim: 1 };

// The viewer (?debug=1): left-drag to turn around her, wheel to zoom, double-click
// to put the camera back. Off on the live portrait, so a stray click in OBS
// or on the desktop never moves her.
const orbit = { yaw: 0, pitch: 0, zoom: 1 };
// No browser right-click menu over her (it has nothing for a portrait); text boxes keep theirs.
document.addEventListener('contextmenu', e => { if (!e.target.closest?.('input, textarea, [contenteditable]')) e.preventDefault(); });
if (params.get('debug')) {
  const el = renderer.domElement;
  let drag = null;
  el.style.cursor = 'grab';
  // Left button only turns her.
  el.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    drag = { x: e.clientX, y: e.clientY }; el.setPointerCapture(e.pointerId); el.style.cursor = 'grabbing';
    view.target = null; view.back = 0;     // you've taken over: no easing, no drifting back
  });
  el.addEventListener('pointermove', e => {
    if (!drag) return;
    orbit.yaw -= (e.clientX - drag.x) * 0.008;
    orbit.pitch = Math.max(-1.2, Math.min(1.2, orbit.pitch + (e.clientY - drag.y) * 0.006));
    drag = { x: e.clientX, y: e.clientY };
  });
  const stop = () => { drag = null; el.style.cursor = 'grab'; };
  el.addEventListener('pointerup', stop);
  el.addEventListener('pointercancel', stop);
  el.addEventListener('wheel', e => { e.preventDefault(); orbit.zoom = Math.max(0.25, Math.min(4, orbit.zoom * Math.exp(e.deltaY * 0.001))); }, { passive: false });
  el.addEventListener('dblclick', () => { orbit.yaw = 0; orbit.pitch = 0; orbit.zoom = 1; view.target = null; view.back = 0; });
}

// Looking around the 3D room (portrait.scene 3d, not the debug page, which has its own):
// drag to turn a little either way and up or down, the wheel or a pinch to come closer,
// a double-click or double-tap for the usual view. Mouse and finger alike (pointer
// events), so the Android app's portrait does it too. A quick click or tap on her is
// still a touch (that's under 6 px of movement, see the touch handler); a drag never is.
// Left alone for a minute, the view eases back to the front on its own.
const ROOM_LOOK = { yaw: 0.85, up: 0.35, down: -0.1, near: 0.35, idle: 60 };   // radians, zoom, seconds
const roomLook = { pts: new Map(), drag: false, pinch: 0, zoom0: 1, last: 0, tap: 0, easing: false };
const inRoom = () => document.body.classList.contains('room3d') && !params.get('debug');
if (!params.get('debug')) {
  const el = renderer.domElement;
  const touched = () => { roomLook.last = performance.now(); roomLook.easing = false; view.target = null; view.back = 0; };
  const spread = () => { const [a, b] = [...roomLook.pts.values()]; return Math.hypot(a.x - b.x, a.y - b.y) || 1; };
  el.addEventListener('pointerdown', e => {
    if (!inRoom() || (e.pointerType === 'mouse' && e.button !== 0)) return;
    roomLook.pts.set(e.pointerId, { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY });
    if (roomLook.pts.size === 2) { roomLook.pinch = spread(); roomLook.zoom0 = orbit.zoom; roomLook.drag = false; }
  });
  el.addEventListener('pointermove', e => {
    const p = roomLook.pts.get(e.pointerId);
    if (!p || !inRoom()) return;
    if (roomLook.pts.size === 2) {           // pinch: closer or back out, never further than the usual view
      p.x = e.clientX; p.y = e.clientY;
      orbit.zoom = Math.max(ROOM_LOOK.near, Math.min(1, roomLook.zoom0 * roomLook.pinch / spread()));
      touched();
      return;
    }
    if (!roomLook.drag && Math.hypot(e.clientX - p.x0, e.clientY - p.y0) <= 6) return;   // still a tap
    if (!roomLook.drag) { roomLook.drag = true; try { el.setPointerCapture(e.pointerId); } catch (_) {} }
    orbit.yaw = Math.max(-ROOM_LOOK.yaw, Math.min(ROOM_LOOK.yaw, orbit.yaw - (e.clientX - p.x) * 0.005));
    orbit.pitch = Math.max(ROOM_LOOK.down, Math.min(ROOM_LOOK.up, orbit.pitch + (e.clientY - p.y) * 0.004));
    p.x = e.clientX; p.y = e.clientY;
    touched();
  });
  const up = e => {
    const p = roomLook.pts.get(e.pointerId);
    roomLook.pts.delete(e.pointerId);
    if (!roomLook.pts.size) roomLook.drag = false;
    // a finger's double tap (a mouse gets dblclick below): the usual view
    if (p && e.type === 'pointerup' && e.pointerType !== 'mouse' && Math.hypot(e.clientX - p.x0, e.clientY - p.y0) <= 6) {
      if (performance.now() - roomLook.tap < 320) { roomLook.tap = 0; roomFront(); } else roomLook.tap = performance.now();
    }
  };
  el.addEventListener('pointerup', up);
  el.addEventListener('pointercancel', up);
  el.addEventListener('wheel', e => {
    if (!inRoom()) return;
    e.preventDefault();
    orbit.zoom = Math.max(ROOM_LOOK.near, Math.min(1, orbit.zoom * Math.exp(e.deltaY * 0.001)));
    touched();
  }, { passive: false });
  el.addEventListener('dblclick', () => { if (inRoom()) roomFront(); });
}
// back to the usual view: eased, from wherever you'd looked
function roomFront() { roomLook.easing = true; view.target = 0; view.back = 0; }
// each frame in the room: ease back after a minute alone, and pitch and zoom with the turn
function roomLookUpdate(dt) {
  if (!inRoom()) return;
  if (!roomLook.easing && !roomLook.pts.size && roomLook.last && performance.now() - roomLook.last > ROOM_LOOK.idle * 1000
      && (orbit.yaw || orbit.pitch !== ROOM_PITCH || orbit.zoom !== 1)) { roomLook.last = 0; roomFront(); }
  if (!roomLook.easing) return;
  orbit.pitch = damp(orbit.pitch, ROOM_PITCH, 3.5, dt);
  orbit.zoom = damp(orbit.zoom, 1, 3.5, dt);
  if (Math.abs(orbit.pitch - ROOM_PITCH) < 0.002 && Math.abs(orbit.zoom - 1) < 0.002 && view.target == null) {
    orbit.pitch = ROOM_PITCH; orbit.zoom = 1; roomLook.easing = false;
  }
}

// ---------------------------------------------------------------------------
// What she's doing - from the event stream
// ---------------------------------------------------------------------------
const mind = {
  stage: 'idle',              // idle listening thinking speaking waking
  label: '',                  // the mood's name (loving, mad...)
  row: '',                    // 'grudge' while she holds one (below the grid)
  arousal: 0, arousalBand: '', // arousal's own track (-1 put off .. +1 aroused) and its band's word
  lewd: false,                // arousal is in a band marked lewd (and no tame stream): hearts, pink lights
  lewdOk: false,              // lewd moves may play (lewd, or moods switched off; never tame)
  tags: [],                   // what gestures and touches match on, most specific first (mood.tags())
  seen: false,                // a mood has come in since loading (enterMove)
  energy: 0, warmth: 0,       // mood dials, about -1..1
  face: null,                 // the mood's face from agent/moods.json (null: work it out from the dials)
  idle: [],                   // gestures this mood drifts into
  hold: '',                   // a pose held for as long as the mood says (walked away: 'sulk')
  emote: '',                  // an emote this mood shows now and then (loving: 'hearts')
  voice: [],                  // queued {env, zcr, fps, start}
  lastEvent: 0,
};

function stageOf(status) {
  const s = (status || '').toLowerCase();
  if (/listen|record/.test(s)) return 'listening';
  if (/transcrib|think|rethink|reminder|reflect/.test(s)) return 'thinking';
  if (/speak|chat/.test(s)) return 'speaking';
  if (/waking/.test(s)) return 'waking';
  return 'idle';
}

function handle(ev) {
  mind.lastEvent = performance.now();
  switch (ev.t) {
    case 'background':  // /settings: what's behind her, picked by you
      window.lunaBackground?.(ev.value);
      break;
    case 'scene':       // /settings: in the 3D room or in front of the background (a ?scene= page keeps its own)
      if (!params.get('scene')) setScene(ev.value);
      break;
    case 'sounds':      // /portrait sounds, /settings: gesture sounds on/off and their volume
      cfg.sounds = ev.on !== false;
      if (typeof ev.volume === 'number') cfg.sound_volume = ev.volume;
      if (!cfg.sounds) stopSound(0.3);
      else if (sound.el) sound.el.volume = Math.max(0, Math.min(1, cfg.sound_volume ?? 0.8));
      break;
    case 'match_light': // /settings: how much her lights take on the room's colours
      if (!params.has('matchlight')) ambient.set(ev.value);
      break;
    case 'room_shadow': // /settings: her shadow on the 3D room's floor, on or off and how dark
      room?.shadow({ on: ev.on, darkness: ev.darkness });
      break;
    case 'stage': {
      const next = stageOf(ev.status);
      if (next === 'listening' && mind.stage !== 'listening') twitch(0, 1.0);  // ears up: he's talking
      if (next === 'listening' && mind.stage === 'speaking') holo?.glitch(0.5);   // talked over
      if (next === 'waking' && mind.stage !== 'waking') gesture('wave');
      // thinking it over: now and then a finger to her chin, if her hands are free and nothing's playing
      if (next === 'thinking' && mind.stage !== 'thinking' && GESTURES.finger_fidget && Math.random() < 0.3
          && moves && !moves.busy() && !handsFull() && !doze.on) gesture('finger_fidget');
      if (next !== mind.stage) idle.next = clock.elapsedTime + rand(14, 30);
      mind.stage = next;
      look.setStage(next);
      holo?.bright(next === 'speaking' ? 1.12 : next === 'thinking' ? 0.9 : 1);
      break;
    }
    case 'jiggle':      // /settings: portrait.jiggle
      setJiggle(ev.amount);
      break;
    case 'lights':      // /lights, the tools pane, /settings
      setLights(ev.lights || {});
      break;
    case 'frame':       // the tools pane: bust or full, while the page is open (a ?frame= page keeps its own)
      if (!params.get('frame') && !fanView && ['bust', 'face', 'full'].includes(ev.frame)) {
        framingSet = ev.frame;
        if (!document.body.classList.contains('room3d')) { framing = ev.frame; frame(); }   // the room stays full body
      }
      break;
    case 'holo': {      // /holo or the tools pane, while the page is open
      setHolo(!!ev.on && !fanView);   // a fan is the hologram already
      break;
    }
    case 'gaze':
      look.setTarget(ev);
      break;
    case 'turn':
      twitch(0, 0.6);
      said.text = ''; acts.reset(); said.done.clear(); said.tagged = false; said.turned = false; waveBack = false;
      // undressing is for you alone: not stream chat, not a guest at the keyboard
      said.private = /^(voice|typed|discord)?$/.test(ev.source || '') && !ev.guest;
      // only you (voice, typed, Discord): chat has its own rules, and a
      // game's step prompt is full of "huge trolls" and "hello sailor".
      // Not the last turn replayed to a page that just opened (or reloaded):
      // "take off your top" from ten minutes ago isn't a request now.
      if (/^(voice|typed|discord)?$/.test(ev.source || '') && !(ev.at && ev.at < OPENED - 1)) {
        said.turned = turnFromYou(ev.text || '');      // you asked her to turn: even with gestures off
        if (gmode.mode !== 'off') fromYou(ev.text || '');
      }
      break;
    case 'tok':         // her reply as it streams: act out *hugs*, *waves*... (the fallback)
      if (ev.p === 'a' && ev.s && !ev.draft && gmode.mode !== 'off') actOut(ev.s);     // draft: a second look nobody sees
      break;
    case 'said':        // the second look's answer, taken over the first
      if (ev.s && gmode.mode !== 'off') { acts.reset(); actOut(ev.s); }
      break;
    case 'outfit':      // /outfit in her terminal, or a clothes [tag] she wrote (src: tag)
      if (ev.look) { changeLook(ev); break; }        // everything she has on: change_outfit, or her free time's pick
      if (ev.outfit) { changeOutfit(String(ev.outfit), !!ev.show); break; }   // a whole outfit: the nightgown, her clothes
      if (ev.set) {   // /outfit set mint: the same pieces in other pictures; her free time's pick puts them on too
        const on = Array.isArray(ev.on) ? ev.on.map(String) : [];
        if (ev.show) { changeSet(String(ev.set), on); break; }   // her free time's pick: she changes, on screen
        if (changing.set && changing.set === String(ev.set)) break;   // sent again while she's changing into it
        changing.set = '';
        outfits?.wearSet?.(String(ev.set));
        if (on.length) clothes({ on }, 'command');
        break;
      }
      if (ev.src === 'tag') { if (gmode.clothes !== 'off') clothes(ev, 'her'); }
      else clothes(ev, 'command');
      break;
    case 'gesture':     // a [tag] she wrote, a move she described, the meaning check, or /portrait wave
      if (ev.src === 'tag' || ev.src === 'meaning' || ev.src === 'aside') {
        if (gmode.mode === 'off') break;
        if (ev.src === 'meaning' && said.done.size) break;   // keywords already caught it
        if (ev.src === 'aside' && said.done.has(ev.name)) break;   // *waves*: the keyword fallback got there first
        if (said.turned && GESTURES[ev.name]?.view != null) break;   // you turned her already: "*turns around*" in her reply mustn't turn her back
        said.done.add(ev.name);
        if (ev.src === 'tag') said.tagged = true;
      }
      // no src: you asked for it (/portrait wave). A routine's own (a sip, a page) never puts down what's in her hands
      if (!ev.src || ev.src === 'tag' || ev.src === 'meaning' || ev.src === 'aside') withHands(ev.name, '', !ev.src);
      else if (!GESTURES[ev.name]?.prop || props?.held(GESTURES[ev.name].prop)) gesture(ev.name);   // (no sip while the mug is down)
      break;
    case 'gesture_mode':   // switched in the settings pane or /portrait gestures
      gmode.mode = ev.mode; gmode.chat = ev.chat !== false;
      if (ev.clothes) gmode.clothes = ev.clothes;
      break;
    case 'chat':        // stream chat and Discord: !hug, hi, lol...
      if (gmode.chat) fromChat(ev);
      break;
    case 'mood': {
      const w = +ev.warmth || 0;
      if (w > 0.85 && mind.warmth <= 0.85 || w - mind.warmth > 0.3) blush.fluster = 1;   // that landed
      mind.energy = +ev.energy || 0;
      mind.energyStep = Number.isInteger(ev.energy_step) ? ev.energy_step : null;   // 0 tired .. 2 wired (mood/show.py)
      mind.warmth = w;
      mind.label = typeof ev.label === 'string' ? ev.label : '';
      mind.row = typeof ev.row === 'string' ? ev.row : '';
      mind.tame = !!ev.tame;      // live on a stream with lewd off: no lewd moves
      mind.arousal = +ev.arousal || 0;
      mind.arousalBand = typeof ev.arousal_band === 'string' ? ev.arousal_band : '';
      // an older Luna sent the lewd row as row: 'lewd'
      mind.lewd = !mind.tame && (typeof ev.lewd === 'boolean' ? ev.lewd : mind.row === 'lewd');
      mind.lewdOk = !mind.tame && (typeof ev.lewd_ok === 'boolean' ? ev.lewd_ok : mind.lewd);
      if (mind.row === 'lewd') mind.row = '';
      const tagsBefore = mind.tags;
      mind.tags = Array.isArray(ev.tags) ? ev.tags.map(t => String(t).toLowerCase()) : [];
      if (mind.seen) enterMove(tagsBefore, mind.tags);
      mind.seen = true;            // the first mood after loading isn't a change
      if (mind.tame && outfits?.has) {   // and nothing comes off while it's on, and nothing sheer stays on
        if (undressPlaying()) stopUndressing(); else undressing.token++;
        if (!outfits.outfitTame(outfits.outfit)) outfits.wearOutfit(outfits.defaultOutfit);
        outfits.wear('dressed');
      }
      mind.face = ev.face && typeof ev.face === 'object' ? ev.face : null;
      mind.idle = Array.isArray(ev.idle) ? ev.idle : [];
      // A held pose (walked away: "sulk"). Let go of it when the mood
      // stops asking - she turns back.
      const hold = typeof ev.hold === 'string' ? ev.hold : '';
      if (mind.hold && hold !== mind.hold && moves?.playing().includes(mind.hold)) moves.stop();
      mind.hold = hold;
      // a mood that shows an emote now and then (loving, flirty: hearts)
      const em = typeof ev.emote === 'string' ? ev.emote : '';
      if (em !== mind.emote) emoteNext = clock.elapsedTime + rand(10, 40);
      mind.emote = em;
      break;
    }
    case 'prop':       // something from her nightstand (life/nightstand.py), taken or put back; the rave set
      given[ev.name] = !!ev.on;
      if (ev.on) keepTill = clock.elapsedTime + KEEP;
      propEvent(ev);
      break;
    case 'note':       // a reminder (life/stickynotes.py): she writes it on a sticky note, or holds it up
      noteEvent(ev);
      break;
    case 'music':      // what's playing, from her ears (life/music.py): dance, bob, rave
      musicEvent(ev);
      break;
    case 'doze':       // late and quiet: she's dozed off (life/dozing.py), or you woke her
      doze.on = !!ev.on;
      if (doze.on) { doze.nodNext = clock.elapsedTime + rand(12, 25); doze.zNext = clock.elapsedTime + rand(3, 6); }
      break;
    case 'emote':      // a compliment landed (moods.json "compliment")
      emote(ev.name);
      break;
    case 'feeling':    // a quick one from reading the exchange: laughing, embarrassed...
      feel.face = ev.face || {};
      feel.start = clock.elapsedTime;
      feel.seconds = +ev.seconds || 6;
      if (ev.gesture && moves && !moves.busy()) gesture(ev.gesture);
      if (ev.emote) emote(ev.emote);
      break;
    case 'tool':
      twitch(Math.random() < 0.5 ? 1 : -1, 0.8);
      look.glance(0.6);
      break;
    case 'flags': {
      const flags = ev.flags || [];
      if (flags.length) tilt.target = 0.12;   // a "hm" tilt when the review didn't like it
      if (flags.some(f => /^(tool failed|no answer|cut off)/.test(f))) { holo?.glitch(1); lights?.failed(); gesture('shrug'); }
      break;
    }
    case 'voice':
      if (ev.stop) { mind.voice.length = 0; break; }
      mind.voice.push({ env: ev.env || [], zcr: ev.zcr || [], fps: ev.fps || 30, start: performance.now() });
      if (mind.voice.length > 3) mind.voice.shift();
      break;
    case 'reload':      // /portrait use switched the model, or a card was put on
      // a page opened on ?model=... follows to the card's model rather than reopening the old one
      if (ev.model && new URL(location.href).searchParams.has('model')) {
        const u = new URL(location.href); u.searchParams.set('model', ev.model); location.replace(u.toString());
      } else location.reload();
      break;
    case 'done':
      tilt.target = 0;
      break;
  }
}

// ---------------------------------------------------------------------------
// Emotes: one burst at a time, 30 s apart at least, and rare enough in a
// mood that they still mean something
// ---------------------------------------------------------------------------
let emoteNext = 0, emoteLast = -99;
// Dozing (the 'doze' event): v eases to 1 as she drifts off (slowly) and back
// to 0 when you wake her (quickly). Asleep: eyes shut, head down and to one
// side, slow deep breaths, a nod now and then, and a zzz every few seconds.
const doze = { on: false, v: 0, nod: 0, nodT: -1, nodNext: 0, zNext: 0 };
function dozeUpdate(now, dt) {
  doze.v = damp(doze.v, doze.on ? 1 : 0, doze.on ? 0.35 : 5, dt);
  if (doze.v < 0.001) { doze.v = 0; doze.nod = 0; doze.nodT = -1; return; }
  // a nod: the head sinks further over a couple of seconds, then bobs back up
  if (doze.on && doze.v > 0.9 && doze.nodT < 0 && now >= doze.nodNext) doze.nodT = 0;
  if (doze.nodT >= 0) {
    const t = doze.nodT += dt;
    doze.nod = t < 2.4 ? 0.13 * (t / 2.4) ** 2 : t < 2.7 ? 0.13 - 0.2 * (t - 2.4) / 0.3 : -0.07 * Math.max(0, 1 - (t - 2.7) / 1.2);
    if (t > 3.9) { doze.nodT = -1; doze.nod = 0; doze.nodNext = now + rand(20, 45); }
  }
  if (doze.on && doze.v > 0.85 && now >= doze.zNext && !emotes.busy()) {
    emotes.show('zzz');
    doze.zNext = now + rand(4.5, 7.5);
  }
}
function emote(name) {
  if (!name || emotes.busy() || clock.elapsedTime - emoteLast < 30) return;
  emoteLast = clock.elapsedTime;
  emotes.show(name);
}
function moodEmote(now) {
  if (!mind.emote || now < emoteNext || mind.stage === 'listening') return;
  emoteNext = now + rand(180, 360);
  emote(mind.emote);
}

// ---------------------------------------------------------------------------
// Gestures: what sets them off
// ---------------------------------------------------------------------------
// Turning: a gesture file with view: (degrees) swings the camera round her
// instead of moving her - Luna's "turn around". Eased; back to the front on
// its own after VIEW_HOLD seconds.
const VIEW_HOLD = 120;
const view = { target: null, back: 0 };
function turnTo(deg) {
  const tau = Math.PI * 2;
  orbit.yaw = ((orbit.yaw % tau) + tau + Math.PI) % tau - Math.PI;      // into -π..π, so she turns the short way
  let t = deg * Math.PI / 180;
  if (t - orbit.yaw > Math.PI) t -= tau;
  if (orbit.yaw - t > Math.PI) t += tau;
  view.target = t;
  view.back = deg ? clock.elapsedTime + VIEW_HOLD : 0;
}

// Sounds: portrait/sounds/ (yours, not in git). A gesture file can name one:
//   sound: 'touch-self'                 the file touch-self.mp3 (or .ogg/.wav), or a
//                                       folder of that name - a random clip from it
//   sound: { name, from, len }          from: seconds in, or 'random'; len: how long
//                                       (default: the gesture's length)
// It fades out at the end, or when another gesture starts. No file, no
// sound, nothing else changes; portrait.sounds: false turns them all off.
let SOUNDS = {};
fetch('sounds/index.json').then(r => (r.ok ? r.json() : {})).then(j => { SOUNDS = j || {}; }).catch(() => {});
const sound = { el: null, timer: 0, blobs: {} };
// Loaded whole, once: the portrait's little server can't send part of a
// file, and without that the browser can't jump into the middle of a clip.
function clipUrl(file) {
  return sound.blobs[file] ??= fetch(file).then(r => (r.ok ? r.blob() : null)).then(b => (b ? URL.createObjectURL(b) : null)).catch(() => null);
}
function stopSound(fade = 0.5) {
  sound.ticket = (sound.ticket || 0) + 1;          // a clip still loading won't start
  const el = sound.el;
  if (!el) return;
  sound.el = null;
  clearTimeout(sound.timer);
  const v0 = el.volume, t0 = performance.now();
  const step = setInterval(() => {                 // a timer, not a frame: OBS may not be drawing
    const k = 1 - (performance.now() - t0) / (fade * 1000);
    if (k <= 0) { clearInterval(step); el.pause(); } else el.volume = v0 * k;
  }, 30);
}
function playSound(spec, dur) {
  if (cfg.sounds === false || !spec) return;
  const s = typeof spec === 'string' ? { name: spec } : spec;
  const files = SOUNDS[String(s.name || '').toLowerCase()];
  if (!files || !files.length) return;
  stopSound(0.2);
  const ticket = sound.ticket = (sound.ticket || 0) + 1;
  clipUrl(files[Math.floor(Math.random() * files.length)]).then(url => {
    if (!url || ticket !== sound.ticket) return;     // gone, or another gesture took over meanwhile
    const el = new Audio(url);
    el.volume = Math.max(0, Math.min(1, cfg.sound_volume ?? 0.8));
    const len = +s.len || dur || 0;
    el.addEventListener('loadedmetadata', () => {
      const room = Math.max(0, (el.duration || 0) - len);
      el.currentTime = s.from === 'random' ? Math.random() * room : Math.min(+s.from || 0, room);
      el.play().catch(() => {});      // a browser that wants a click first: just no sound
    }, { once: true });
    sound.el = el;
    if (len) sound.timer = setTimeout(() => { if (sound.el === el) stopSound(0.9); }, Math.max(0.1, len - 0.9) * 1000);
  });
}
// How long a gesture (or a whole chain) runs, for its sound
function lengthOf(g) {
  return Array.isArray(g.chain) ? g.chain.reduce((t, n) => t + (+GESTURES[n]?.dur || 0), 0) : +g.dur || 0;
}

// Is the view (or where it's heading) round the back of her?
function facingAway() { return Math.cos(view.target ?? orbit.yaw) < -0.5; }

// Her hands are full (her mug, her book): only that prop's own moves
// (coffee_*, book_* - named like its pick-up gesture) and gestures that
// leave her arms alone play. A wave or a hug would swing the prop about.
const ARMS = /(UpperArm|LowerArm|Hand|Shoulder|Thumb|Index|Middle|Ring|Little)/;
function movesArms(name, depth = 0) {
  const g = GESTURES[name.replace(/_left$/, '')];
  if (!g) return moves?.hasClip(name) ?? false;            // a .vrma clip: assume it does
  if (Array.isArray(g.chain)) return depth < 4 && g.chain.some(n => movesArms(n, depth + 1));
  return (g.keys || []).some(([, p]) => Object.keys(p).some(k => ARMS.test(k)));
}
function busyHands(name) {
  const held = props?.names().find(n => props.held(n));
  if (!held || props.PROPS[held]?.free) return false;    // glow sticks: dance away
  const own = (props.PROPS[held]?.pickup || held + '_pickup').split('_')[0] + '_';
  return !name.startsWith(own) && movesArms(name);
}

// A move from the conversation (her reply, you asking for one) while she has something in
// her hands. She keeps what she took from her nightstand as long as she likes, so it can't
// cost her every wave and hug: it goes down for the move, and she takes it up again once
// things are quiet (takeBack). One about the thing itself ("*hugs Mochi*") is its own move.
// text: the action's words, when there are any. False if it can't play, true if it does, or
// the seconds until it will.
function withHands(name, text = '', asked = false) {
  if (lewdBlocked(name, asked)) return gesture(name, false, 1, asked);
  if (!(handsDown > clock.elapsedTime)) {
    if (!busyHands(name)) return gesture(name, false, 1, asked);
    const p = props.PROPS[props.names().find(n => props.held(n))];
    if (p.move && (text ? p.said?.test(text) : p.hugged && /hug|cuddle/.test(name))) return gesture(p.move);
    if (!putDownFirst()) return gesture(name, false, 1, asked);
  } else if (!movesArms(name)) return gesture(name, false, 1, asked);
  // two in one reply ("*waves* ... *jumps*") while it's on its way down: the newer one, as with nothing in her hands
  const wait = handsDown - clock.elapsedTime, mine = ++waitingMove;
  setTimeout(() => mine === waitingMove && gesture(name, false, 1, asked), wait * 1000);
  return wait;
}
// A gesture marked lewd plays only while arousal is in a lewd band (or with
// moods off), unless you asked for it by name - and never while a stream with
// lewd off is live.
function lewdBlocked(name, asked = false) {
  return !!GESTURES[name.replace(/_left$/, '')]?.lewd && (mind.tame || (!asked && !mind.lewdOk));
}
// Why the last gesture didn't play, for the control panel: a refusal there
// used to be silent, so a move that can't play looked broken.
let refused = { name: '', why: '', at: -99 };
function refuse(name, why) { refused = { name, why, at: clock.elapsedTime }; return false; }
function gesture(name, publicOnly = false, speed = 1, asked = false) {
  if (!moves) return refuse(name, 'the model isn\'t loaded yet');
  if (GESTURES[name] && GESTURES[name].view != null) {
    const deg = +GESTURES[name].view || 0;
    turnTo(deg === 180 && facingAway() ? 0 : deg);      // "turn around" while turned round: back to you
    return true;
  }
  if (moves.playing().some(n => n.replace('_left', '') === name)) return refuse(name, 'it\'s already playing');
  if (busyHands(name)) return refuse(name, `hands full: holding the ${props?.names().find(n => props.held(n)) || 'prop'}, and this moves the arms`);
  if (lewdBlocked(name, asked)) return refuse(name, mind.tame ? 'it\'s lewd, and a stream with lewd off is live' : 'it\'s lewd and the mood isn\'t aroused');
  // one that takes clothes off (tie_off...): only on a model with them still on, never in tame mode
  const takes = [].concat(...[].concat(GESTURES[name]?.clothes || []).map(e => [].concat(e.off || [])));
  if (takes.length && !name.startsWith('__') && (mind.tame || !outfits?.has || !takes.some(isOn)))
    return refuse(name, mind.tame ? 'it takes clothes off, and a stream with lewd off is live' : 'it takes off clothes that aren\'t on');   // (the studio's own preview always plays)
  // halfway out of her top: a giggle or a wave from her reply waits, it would pull her arms away
  if (!takes.length && undressPlaying() && movesArms(name)) return refuse(name, 'halfway out of the clothes');
  if (name === 'wave' && !moves.hasClip('wave')) name = Math.random() < 0.7 ? 'wave' : 'wave_left';
  if (moves.play(name, publicOnly, speed)) {
    idle.next = clock.elapsedTime + rand(20, 40);
    const g = GESTURES[name.replace(/_left$/, '')];
    if (putAside()) handsBack = Math.max(handsBack, clock.elapsedTime + (g ? lengthOf(g) : 3) + AGAIN);
    if (g && g.sound) playSound(g.sound, lengthOf(g)); else stopSound();
    // a gesture can show emotes (emote: 'sweat', { name, at: seconds in }, or a
    // list of those, one after another) and swish her tail while it plays (wag: 0-1)
    if (g && g.emote) {
      for (const one of [].concat(g.emote)) {
        const e = typeof one === 'string' ? { name: one } : one;
        setTimeout(() => { if (moves.playing().includes(name)) { emoteLast = -99; emote(e.name); } }, (+e.at || 0) * 1000);
      }
    }
    // clothes coming off (or on) at a moment in it: { at: seconds, off: ['top'] }
    if (g && Array.isArray(g.clothes) && outfits?.has) {
      const token = undressing.token;
      for (const e of g.clothes) setTimeout(() => {
        // cut short, or dressed again since: nothing happens
        if (!outfits || token !== undressing.token || !moves.playing().includes(name)) return;
        for (const p of [].concat(e.off || [])) if (!mind.tame) outfits.set(String(p), false);
        for (const p of [].concat(e.on || [])) outfits.set(String(p), true);
      }, (+e.at || 0) * 1000);
    }
    if (g && (g.wag || g.tail_up)) {
      if (g.tail_up) moves.wag(+g.tail_up, 0); else moves.wag(+g.wag);
      setTimeout(() => { if (!moves.playing().includes(name)) moves.wag(0); }, lengthOf(g) * 1000 + 300);
    }
    if (/wave|hug|jump|bounce/.test(name)) { moves.wag(name === 'hug' ? 0.5 : 1); setTimeout(() => moves.wag(0), 3500); }
    if (name === 'look_back') { moves.wag(0.6); setTimeout(() => moves.wag(0), 6000); }   // a slow swish while she's bent over
    return true;
  }
  return refuse(name, 'there\'s nothing in it to play (no keys and no clip)');
}

// You say hi, bye, or ask for a hug.
function fromYou(text) {
  const t = text.toLowerCase();
  if (/\b(hugs?|hugging|cuddles?)\b|🤗/.test(t)) setTimeout(() => withHands('hug', t), 1200);
  else if (/^\W*(hi|hey|hello|hiya|heya|yo|morning|good (morning|evening|afternoon)|bye|goodbye|good ?night|see (you|ya)|night night)\b/.test(t)
           || /👋/.test(t)) waveBack = true;
}
let waveBack = false;

// What she has on is kept per model in this browser, so a reload doesn't
// dress her again, and told to Luna (life/clothes.py) after every change,
// and again whenever the page reconnects: Luna restarted with this page open
// starts knowing nothing about her clothes (no "Wearing:" line, no getting
// dressed in her free time) until it's told.
let tellOutfit = null;
function wireOutfits(o) {
  const key = 'luna.outfit.' + (cfg.model || '');
  const keep = () => {
    try { localStorage.setItem(key, JSON.stringify(o.pieces().filter(p => !p.on).map(p => p.id))); } catch (e) {}
  };
  const tell = () => {
    const off = o.pieces().filter(p => !p.on);
    fetch('outfit', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: cfg.model, wearing: o.has ? o.state() : 'none', off: off.map(p => p.label),
                             pieces: o.pieces().map(p => p.label), under: o.pieces().filter(p => p.under).map(p => p.label), set: o.wearing, sets: o.sets(),
                             outfit: o.outfit, outfits: o.outfits(), not_tame: o.outfits().filter(n => !o.outfitTame(n)),
                             outfit_pieces: o.outfitPieces(), colours: o.colours }) }).catch(() => {});
  };
  // the underwear set she's in (outfits.json "sets"): kept like the pieces, per model
  const setKey = 'luna.outfitset.' + (cfg.model || '');
  // the harness's record (agent/outfit.json) wins: every page, PC or station, shows the same state.
  // This browser's copy only for a harness that has no record for this model yet.
  const saved = cfg.outfit;
  let was = '';
  try { was = saved ? saved.set : localStorage.getItem(setKey) || ''; } catch (e) {}
  // the set's pictures load first; reported before then, the record would say the old set
  const own = saved?.colours || {};
  const loading = was && (was !== o.wearing || Object.keys(own).length) ? o.wearSet(was, own) : null;
  o.onSet(name => { try { localStorage.setItem(setKey, name); } catch (e) {} tell(); });
  // the whole outfit she's in (the nightgown): kept the same way, and put on before the pieces
  // are, since which pieces there are depends on it
  const outfitKey = 'luna.outfitname.' + (cfg.model || '');
  o.onOutfit(name => { try { localStorage.setItem(outfitKey, name); } catch (e) {} });
  let wasOutfit = '';
  try { wasOutfit = saved ? saved.outfit || '' : localStorage.getItem(outfitKey) || ''; } catch (e) {}
  if (o.has && wasOutfit && wasOutfit !== o.outfit && (!mind.tame || o.outfitTame(wasOutfit))) o.wearOutfit(wasOutfit);
  if (o.has && !mind.tame) {
    if (saved) for (const p of o.pieces()) o.set(p.id, !saved.off.includes(p.label.toLowerCase()));
    else try { for (const id of JSON.parse(localStorage.getItem(key) || '[]')) o.set(id, false); } catch (e) {}
  }
  let timer = 0;
  o.onChange(() => { keep(); clearTimeout(timer); timer = setTimeout(tell, 300); });   // kept at once, told a moment later
  tellOutfit = tell;
  if (loading) loading.then(ok => { if (!ok) tell(); }); else tell();   // a set that loads reports through onSet
}

// Her clothes (outfits.js, on a human model whose clothes come off): from
//   /outfit, or a [top_off] tag she wrote (clothes.py, tags mode). What she
//   chooses with change_outfit is a whole look (changeLook), and so is what
//   plain words change (portrait.clothes "both", life/clothes_words.py): both
//   are worked out on the server, and this page only shows them.
//   Putting things on always works; taking them off never in tame mode, and
//   not from a tag in front of stream chat or a guest.
function clothes(a, who) {
  if (!a || !outfits?.has) return false;
  const off = a.wear === 'underwear' || a.wear === 'bare' || (Array.isArray(a.off) && a.off.length);
  if (off) {
    if (mind.tame || (who !== 'command' && !said.private)) return false;
  }
  if (a.wear === 'dressed' || [].concat(a.on || []).length) stopUndressing();   // stops what's still coming off
  if (a.wear === 'dressed') return outfits.wear('dressed');
  for (const p of [].concat(a.on || [])) outfits.set(String(p), true);
  // off: each piece with its gesture where there is one (tie_off, top_off...)
  // down to her underwear: what's on but the underwear; bare: everything that's on
  const pieces = a.wear === 'underwear' ? outfits.pieces().filter(p => p.on && !p.under).map(p => p.label)
    : a.wear === 'bare' ? outfits.pieces().filter(p => p.on).map(p => p.label) : [].concat(a.off || []).map(String);
  if (pieces.length) undress(pieces);
  return true;
}

// Taking pieces off one after another, each with the gesture that takes it
// off (a gesture file's clothes: [{ at, off: [...] }]). Holding something (the
// book, her mug) she puts it down first; a piece without a gesture, or one
// she still can't play, just goes. A new
// "get dressed" stops the rest.
const ORDER = ['tie', 'ribbon', 'top', 'bottoms', 'shoes', 'socks', 'bra', 'panties'];
const undressing = { token: 0 };
const kind = label => String(label).replace(/ \d+$/, '');          // "top 2" -> "top"
const isOn = piece => outfits.pieces().some(p => p.on && (p.label === piece || kind(p.label) === piece));
const undressPlaying = () => (moves?.playing() || []).some(n => Array.isArray(GESTURES[n]?.clothes));
// her arms come down too, rather than finishing a pull that no longer takes anything off
function stopUndressing() { undressing.token++; if (undressPlaying()) moves.stop(); }
function undressGesture(piece) {
  for (const [n, g] of Object.entries(GESTURES))
    // not the set-change copies (change_panties_off...): those turn her back, and sort first
    if (!n.endsWith('_left') && !n.startsWith('change_') && Array.isArray(g.clothes)
        && g.clothes.some(e => [].concat(e.off || []).includes(piece))) return n;
  return '';
}
function undress(pieces) {
  // a piece ORDER doesn't know is an outer layer (a nightgown, a dress) and comes off first, or underwear (boxers): last
  const under = new Set(outfits.pieces().filter(p => p.under).map(p => kind(p.label)));
  const place = p => { const at = ORDER.indexOf(p); return at < 0 && under.has(p) ? ORDER.length : at; };
  const list = [...new Set(pieces.map(kind))].sort((x, y) => place(x) - place(y));
  const token = ++undressing.token, waited = new Set();
  const next = () => {
    if (token !== undressing.token || !outfits || mind.tame) return;   // dressed again, or tame mode came on
    const piece = list.shift();
    if (!piece) return;
    if (!isOn(piece)) return next();                                 // gone already (the tie goes with the top)
    const name = undressGesture(piece);
    // her hands are full (the book, her mug): put it down first, then take it off properly
    const held = name && !waited.has(piece) && busyHands(name) && props.names().find(n => props.held(n) && !props.PROPS[n].free);
    if (held) {
      waited.add(piece);                                             // once: if it's still in her hands after, the piece just goes
      list.unshift(piece);
      setTimeout(next, putDownFirst() * 1000);
      return;
    }
    if (name && gesture(name)) {
      // its own moment takes the piece; this is for when it was cut short
      setTimeout(() => { if (token !== undressing.token || mind.tame) return; if (isOn(piece)) outfits.set(piece, false); next(); },
                 lengthOf(GESTURES[name]) * 1000);
    } else { outfits.set(piece, false); next(); }
  };
  next();
}
// A whole outfit (outfits.json "outfits": the nightgown, or back into her
// clothes): change_outfit, or her free time. show: she changes on screen,
// turned away (change_set), where she can; otherwise it just changes. Never
// into one that isn't for tame mode while it's on.
const outfitChange = { token: 0 };
// What's in her hands (the book, her mug) goes down before she changes:
// seconds until it's down, 0 with nothing to put down. changeSet, changeOutfit, changeLook,
// withHands, noteEvent. What's still hers to have (given) comes back later: takeBack.
function putDownFirst() {
  const held = props?.names().find(n => props.held(n) && !props.PROPS[n].free);
  if (!held) return 0;
  const down = GESTURES[props.PROPS[held].putdown || held + '_putdown'];
  propEvent({ name: held, on: false });
  const wait = (down ? lengthOf(down) : 0) + 0.3;
  handsDown = clock.elapsedTime + wait;
  handsBack = handsDown + AGAIN;
  return wait;
}
// What the PC says she has (life/nightstand.py, the rave set): the page puts a thing down
// for a move or a change of clothes, but whether she has it is hers to say.
const given = {};
const AGAIN = 12;                 // seconds of quiet after a move before she takes it up again
const KEEP = 60;                  // seconds she has a thing she's just been given or taken, whatever's playing
let handsBack = 0, keepTill = 0;
let handsDown = 0, waitingMove = 0;     // when what's on its way down is down, and the newest move waiting for it
// Something that wants her arms for a good while: what's in them goes down, and stays down until
// it's over. She can have Mochi for days, and would never dance to your music otherwise. Her
// book stays up: people read with music on.
function armsWanted(name) {
  return !!mind.lewd || (!props?.PROPS[name]?.eyes && music.energetic && !music.danceOff && musicMood());
}
function putAside() {             // in her hands by rights, and down for now
  return Object.keys(given).find(n => given[n] && propWanted[n] === false && props?.PROPS[n]
    && !props.PROPS[n].wear && !props.PROPS[n].bone && !props.PROPS[n].free);
}
function takeBack(now) {          // called from idleMoves
  if (now < handsBack || !moves || moves.busy() || mind.stage !== 'idle' || mind.hold) return false;
  const name = putAside();
  if (!name || armsWanted(name) || props.names().some(n => props.held(n))) return false;
  propEvent({ name, on: true });
  return true;
}
// On screen: things in her hands down first, then she turns away (change_set)
// and put() runs at its swap; put() at once if it can't play. The token: a
// newer change since makes this one stop where it is.
function changeShown(mine, put) {
  setTimeout(() => {
    if (mine !== outfitChange.token) return;
    if (!gesture('change_set')) return put();
    setTimeout(put, (+GESTURES.change_set.swap_at || 2) * 1000);
  }, putDownFirst() * 1000);
}
function changeOutfit(name, show) {
  if (!outfits?.has || !outfits.outfits().includes(name)) return;
  if (mind.tame && !outfits.outfitTame(name)) return;
  stopUndressing();
  const mine = ++outfitChange.token;
  const put = () => { if (mine === outfitChange.token && !(mind.tame && !outfits.outfitTame(name))) outfits.wearOutfit(name); };
  if (!show || outfits.outfit === name || doze.on || !GESTURES.change_set) return put();
  changeShown(mine, put);
}

// Everything she has on, as she chose it (life/clothes.py wear_look: change_outfit,
// her free time): the outfit, the underwear set, the pieces in another set's
// colours, and what's off. The ways to show it: only taking things off, each
// piece with its own gesture (undress); a whole set, the bra and panties that
// show changed one by one (changeSet); anything else one change at its swap,
// turned away (change_set). Where it wouldn't show, it just changes. Nothing
// sheer and nothing coming off on a stream with lewd off.
function changeLook(ev) {
  if (!outfits?.has) return;
  const name = outfits.outfits().includes(String(ev.outfit || '')) ? String(ev.outfit) : outfits.outfit;
  const off = Array.isArray(ev.off) ? ev.off.map(String) : [];
  const set = ev.set && outfits.sets().includes(String(ev.set)) ? String(ev.set) : outfits.wearing;
  const colours = ev.colours && typeof ev.colours === 'object' ? ev.colours : {};
  const isOff = p => off.includes(p.label) || off.includes(kind(p.label));
  const allowed = () => !mind.tame || (outfits.outfitTame(name) && !off.length);
  if (!allowed()) return;
  const same = outfits.outfit === name, now = outfits.pieces();
  const gone = same ? now.filter(p => p.on && isOff(p)) : [], back = same ? now.filter(p => !p.on && !isOff(p)) : [];
  const worn = outfits.colours, recoloured = [...new Set([...Object.keys(worn), ...Object.keys(colours)])].filter(l => worn[l] !== colours[l]);
  const newSet = set !== outfits.wearing;
  stopUndressing();
  // a set change still under way (changeSet) stops here, set and all: cut in by undressing,
  // it would still put its own set on at its next step, maybe after this look's
  changing.set = '';
  changing.token++;
  const mine = ++outfitChange.token;
  const put = () => {
    if (mine !== outfitChange.token || !allowed()) return;
    if (newSet || recoloured.length) outfits.wearSet(set, colours);
    outfits.wearOutfit(name, { off, exact: true });
  };
  if (!ev.show || doze.on) return put();
  if (same && !newSet && !recoloured.length && !back.length) return gone.length ? undress(gone.map(p => p.label)) : undefined;
  if (same && newSet && !Object.keys(colours).length && !gone.length && back.every(p => p.under)) return changeSet(set, back.map(p => p.label));
  const shows = !same || gone.length || back.length || newSet && outfits.setShows()
    || now.some(p => p.shown && recoloured.includes(kind(p.label)));
  if (!shows || !GESTURES.change_set) return put();
  changeShown(mine, put);
}

// Her free time picked another underwear set (life/clothes.py wear_set, show):
// where you'd see it, she puts down what's in her hands, turns her back, takes
// off the bra and panties that show (change_bra_off, change_panties_off), the
// new set's pictures go on while they're off, and she puts them on again
// (change_panties_on, change_bra_on: the same moves backwards) and turns back.
// Only socks showing, or a stream with lewd off: the short change_set instead.
// Where you wouldn't see it (dressed over it, asleep, already wearing it) it
// just swaps.
const changing = { set: '', token: 0 };
function changeSet(name, on) {
  if (changing.set === name) return;                  // already changing into it
  const put = () => { changing.set = ''; outfits?.wearSet?.(name); if (on.length) clothes({ on }, 'command'); };
  const seen = on.length || outfits?.wearing !== name;
  if (!outfits?.has || !seen || !outfits.setShows?.() || doze.on || !(GESTURES.change_set || GESTURES.change_bra_off)) return put();
  changing.set = name;
  const mine = ++changing.token, dressing = undressing.token;
  // the pieces she takes off and puts back on: underwear that shows, and what her pick puts on
  const shown = new Set(outfits.pieces().filter(p => p.shown && p.under).map(p => kind(p.label)));
  const offs = ['bra', 'panties'].filter(p => shown.has(p) && GESTURES[`change_${p}_off`]);
  const ons = ['panties', 'bra'].filter(p => (shown.has(p) || on.includes(p)) && GESTURES[`change_${p}_on`]);
  const steps = mind.tame || !ons.length ? [] : [...offs.map(p => `change_${p}_off`), 'swap', ...ons.map(p => `change_${p}_on`)];
  const wait = putDownFirst();                         // the book, her mug: down first
  // Still this change: nothing else picked since, and no "get dressed" or
  // undressing that cut in (undressing.token). Cut in, the new set still goes
  // on, just without the rest of the show.
  const still = () => {
    if (changing.token !== mine) return false;
    if (undressing.token === dressing) return true;
    changing.set = ''; outfits?.wearSet?.(name);
    return false;
  };
  const next = () => {
    if (!still()) return;
    const step = steps.shift();
    if (!step) return put();
    if (step === 'swap') { outfits.wearSet(name); return next(); }
    const g = GESTURES[step];
    if (!moves.play(step)) return next();
    for (const e of g.clothes || []) setTimeout(() => {
      if (!still()) return;
      for (const p of [].concat(e.off || [])) outfits.set(String(p), false);
      for (const p of [].concat(e.on || [])) outfits.set(String(p), true);
    }, e.at * 1000);
    // the next one fades in as this one fades out, so she stays turned away
    setTimeout(next, Math.max(0.5, g.dur - (g.fade?.[1] ?? 0.4)) * 1000);
  };
  setTimeout(() => {
    if (!still()) return;
    if (steps.length) { idle.next = clock.elapsedTime + 40; return next(); }
    if (!gesture('change_set')) return put();
    setTimeout(() => { if (still()) put(); }, (+GESTURES.change_set.swap_at || 2) * 1000);
  }, wait * 1000);
}

// You asked her to turn: "turn around", "show me your ass", "turn left",
// "turn 90", "face me" (turns.js). True if it was a turn.
function turnFromYou(text) {
  const a = turnAsked(text);
  if (!a) return false;
  if (a.around) gesture('turn_around');                // round, or back to you if she's turned
  else if (a.to != null) turnTo(a.to);
  else {
    const now = (view.target ?? orbit.yaw) * 180 / Math.PI;
    let deg = (((now + a.by) % 360) + 540) % 360 - 180; // into -180..180
    if (Math.abs(deg) < 1) deg = 0;                     // all the way round: facing you, no drift timer
    turnTo(deg);
  }
  return true;
}

// Chat, answered or not. Viewers can ask with !wave, !hug, !jump,
// !bounce, !dance, !jog (or !run), !shrug, !stretch, !turn (round and back),
// !side, !front, !kiss, !bashful; plain chat works too: a hug
// for her, someone new saying hi, bye, laughing, hype. Rate-limited so
// a busy chat doesn't keep her flailing.
const chatSeen = new Set();
const chatCool = { cmd: 0, auto: 0 };
const CHAT_CMDS = { wave: 'wave', hug: 'hug', jump: 'jump', bounce: 'bounce',
                    shrug: 'shrug', stretch: 'stretch', hi: 'wave', hello: 'wave', hop: 'bounce', dance: 'dance',
                    jog: 'jog', run: 'jog', side: 'turn_side', front: 'face_me',
                    kiss: 'blow_kiss', blowkiss: 'blow_kiss', bashful: 'bashful', blush: 'bashful',
                    turn: 'turn_around' };      // !turn: round, and again to come back (see gesture())
function fromChat(ev) {
  const t = String(ev.text || '').toLowerCase().trim(), who = String(ev.who || '').toLowerCase();
  const now = clock.elapsedTime, first = who && !chatSeen.has(who);
  if (who) chatSeen.add(who);
  const cmd = t.match(/^!(\w+)/);
  if (cmd) {
    const c = Object.hasOwn(CHAT_CMDS, cmd[1]) && CHAT_CMDS[cmd[1]];
    if (c && now > chatCool.cmd) { chatCool.cmd = now + 5; chatCool.auto = now + 8; gesture(c, true); }
    return;
  }
  if (now < chatCool.auto) return;
  let pick = null;
  if (/\*[^*]{0,30}\bhug|\bhugs?\b.{0,20}\bluna\b|\bluna\b.{0,20}\bhugs?\b|\bgroup hug\b|🤗|\(hug\)|<3 hug/.test(t)) pick = 'hug';
  else if (/^\W*(hi|hey|hello|hiya|heya|howdy|yo|o\/|o7|👋|good (morning|evening|afternoon))\b/.test(t) && first) pick = 'wave';
  else if (/^\W*(bye|goodbye|good ?night|gn|cya|see (you|ya)|later|night night)\b|👋/.test(t)) pick = 'wave';
  else if (/\b(pog|poggers|pogchamp|hype|lets go+|let'?s go+)\b|🎉|🔥/.test(t) && Math.random() < 0.4) pick = 'jump';
  else if (/\b(lol|lmao|lmfao|rofl|kekw|haha+)\b|😂|🤣/.test(t) && Math.random() < 0.3) pick = 'bounce';
  if (pick) { chatCool.auto = now + 12; gesture(pick, true); }
}

// She acts out what she writes: *hugs*, *waves*, *jumps*, 🤗, 👋 ...
const said = { text: '', done: new Set(), tagged: false, turned: false, private: true };
const acts = createActs();
const OPENED = Date.now() / 1000;      // when this page opened: older events are a replay of how things stood
// How her replies set gestures off (gestures.py): tags, meaning, keywords, off;
// and how the conversation changes her clothes (clothes.py): model, both, tags, off.
const gmode = { mode: cfg.gestures || 'keywords', chat: cfg.chat_gestures !== false, clothes: cfg.clothes || 'model' };
// Built from each gesture file's "keywords" (and clips.json's): a word
// inside an action she writes (*beckons you closer*) or an emoji anywhere.
// A keyword matches as the start of a word, so "hug" also catches hugs,
// hugging. Built once the gestures and clips have loaded.
let ACTS = [];
let lewdUntil = 0, lewdPlaying = '';   // a lewd gesture from her words is playing until then (actOut)
function buildActs() {
  // Keywords are written as "her legs", "rubs herself". They match the avatar's own pronoun
  // (agent.json "pronouns", she/her when it doesn't say), and the first person, as in a
  // roleplay: "his legs", "my legs", "rub myself". A keyword already written as his matches too.
  const [, them, their] = cfg.pronouns?.length === 3 ? cfg.pronouns : ['she', 'her', 'her'];
  const self = `(?:(?:${them}|${their})sel(?:f|ves)|myself)`, own = `(?:${their}|my)`;
  const anyone = `(?:her|${their})`;
  const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+')
    .replace(new RegExp(`\\b(?:her|${them}|${their})self\\b`, 'g'), self).replace(new RegExp(`(?<![:|(])\\b${anyone}\\b(?!sel)`, 'g'), own)
    .replace(/^([a-z]+)s(?=\\s)/, (m, w) => `(?:${w}s|${w}${w.endsWith('e') ? '|' + w.slice(0, -1) : ''})`);   // "touches" or "touch", "strokes" or "stroke"
  const lists = Object.entries(GESTURE_KEYWORDS).concat((cfg.clips || []).filter(c => c.keywords).map(c => [c.name, c.keywords]));
  ACTS = [];
  for (const [name, kws] of lists) {
    const words = kws.filter(k => /\w/.test(k)), marks = kws.filter(k => !/\w/.test(k));
    ACTS.push({ name,
      // (a word followed by "of" is a noun: "a wave of pleasure", "a sob of relief")
      words: words.length ? new RegExp(`\\b(?:${words.map(esc).join('|')})(?!\\w*\\s+of\\b)`, 'giu') : null,
      marks: marks.length ? new RegExp(marks.map(esc).join('|'), 'gu') : null });
  }
}
// The gesture for one action (which: 'words'), or for the emoji in a piece of the
// reply ('marks'): the longest keyword in it. "*touches herself until she comes*"
// is masturbate, not touch_self. A held-back one leaves room for the next.
function actFor(text, which) {
  let best = null;
  for (const a of ACTS) {
    if (!a[which] || said.done.has(a.name) || lewdBlocked(a.name)) continue;
    const len = Math.max(0, ...[...text.matchAll(a[which])].map(m => m[0].length));
    if (len > (best?.len || 0)) best = { name: a.name, len };
  }
  return best?.name;
}
function actOut(piece) {
  if (said.tagged) return;          // she picked one herself: that wins
  said.text = (said.text + piece).slice(-400);
  // one gesture an action, and one at a time
  for (const [text, which] of [...acts.feed(piece).map(a => [a, 'words']), [piece, 'marks']]) {
    const name = actFor(text, which);
    if (!name) continue;
    said.done.add(name);
    // a lewd one plays out: a "gasp" or "a hug" later in the same scene doesn't cut
    // masturbate short. Only a peak (climax, peak: true) can take over from it, and
    // nothing takes over from a peak.
    const g = GESTURES[name], lewd = !!g?.lewd;
    if (performance.now() < lewdUntil && !(g?.peak && !GESTURES[lewdPlaying]?.peak)) return;
    const plays = !(said.turned && g?.view != null) && withHands(name, text);
    if (plays && lewd) {
      lewdUntil = performance.now() + (lengthOf(g) + (plays === true ? 0 : plays)) * 1000;
      lewdPlaying = name;
    }
    return;
  }
  // said hi back without acting it out: wave anyway
  if (waveBack && /\b(hi|hey|hello|hiya|heya|morning|evening|bye|night|see you)\b/i.test(said.text)) {
    waveBack = false;
    if (!said.done.size) { said.done.add('wave'); withHands('wave'); }
  }
}

// On her own: every so often while idle, something small. While she
// talks, now and then a hand comes up.
const idle = { next: 25, last: '', talkNext: 0 };
// A prop in her hand (props.js): the pick-up gesture plays (its PROPS entry's
// pickup, else <name>_pickup, so a prop placed in the studio needs no code),
// the prop appears
// part way through it (the gesture's prop_at), and the pose she ends in is
// held (its hold) until she puts it down again, so between sips her arm
// stays round the mug.
// hold: true keeps the pose of its last key (the '+' torso bones are left
// to her breathing; '+neck' and '+head' stay, so she keeps looking into her
// book); an object is a pose of its own
function heldPose(g) {
  if (g.hold && typeof g.hold === 'object') return g.hold;
  if (g.hold !== true || !g.keys?.length) return null;
  const last = g.keys[g.keys.length - 1][1];
  return Object.fromEntries(Object.entries(last).filter(([b]) => !b.startsWith('+') || b === '+neck' || b === '+head'));
}
// A sticky note: written when you ask for a reminder (mode 'write'), held up
// beside her face when it comes due ('show'), the reminder's words on it. What's
// in her hands (her coffee, book or plushie) goes down for it. Not while she's
// asleep, or has the glow sticks.
// ---------------------------------------------------------------------------
// Music (life/music.py): energetic music and she dances to it, matched to its
// tempo, with breaks where she just bobs her head on the beat; a calm song,
// only the bob. Rave styles sometimes bring out the rave set, which goes again
// when the music stops. Only while she's idle, awake, not cross or lewd, and
// her hands are free (the glow sticks don't count): Mochi or her mug goes down for
// a dance (armsWanted), and she nods along with either in her hands.
// ---------------------------------------------------------------------------
const music = { on: false, bpm: 0, beatAt: 0, energetic: false, rave: false, next: 0, run: 0, raved: false, raveTried: false };
const DANCES = ['dance', 'peace_dance'];        // open hands and peace signs: without the glow sticks
const CALM = ['music_sway'];                     // a calm song: a sway now and then, between the head bobs
const RAVE_DANCES = ['glowstick_dance'];         // fists round them: with
function handsFull() {                              // her coffee, book or plushie (the glow sticks don't count)
  return !!props?.names().some(n => props.held(n) && !props.PROPS[n].free);
}
function eyesFull() {                               // reading: her eyes are on it
  return !!props?.names().some(n => props.held(n) && props.PROPS[n].eyes);
}
function musicMood() {                              // would she move to it right now?
  if (!music.on || doze.on || mind.hold || mind.stage !== 'idle') return false;
  return !(mind.lewd || mind.row === 'grudge' || warmthBand() === 'cool');
}
function musicFree() { return musicMood() && !handsFull(); }      // and dance to it?
function musicEvent(ev) {
  const was = music.on;
  Object.assign(music, { on: !!ev.on && ev.kind !== 'speech', bpm: +ev.bpm || 0, beatAt: +ev.beat_at || 0,
                         energetic: !!ev.energetic, rave: !!ev.rave, danceOff: ev.dance === false });
  props?.setBeat?.(music.on ? music.bpm : 0, music.beatAt);
  if (music.on && !was) { music.next = clock.elapsedTime + rand(1.5, 4); music.run = 0; }
  music.raveOk = ev.rave_ok !== false;
  if (ev.song !== music.song) { music.song = ev.song; music.raveTried = false; }   // a new song: a new chance
  // the music stopped, or the next song isn't a rave one: the set goes
  if (music.raved && (!music.on || !music.rave)) {
    music.raved = false;
    if (!given.pacifier) propEvent({ name: 'pacifier', on: false });    // (a binky she took herself stays in,
    if (!given.glowstick_pink) propEvent({ name: 'glowstick_pink', on: false });   // and glow sticks off her nightstand)
  }
}
// called from idleMoves: dance in runs of a few, with short breaks of bobbing
function musicDance(now) {
  if (music.danceOff || !musicFree() || moves.busy() || now < music.next) return false;
  if (!music.energetic) {                       // calm: a sway at the song's tempo, then a while of just bobbing
    const name = CALM.find(n => GESTURES[n]), g = GESTURES[name];
    if (!name) return false;
    let speed = g.bpm && music.bpm ? music.bpm / g.bpm : 1;
    while (speed > 1.35) speed /= 2;
    while (speed < 0.7) speed *= 2;
    if (!gesture(name, false, speed)) return false;
    music.next = now + (lengthOf(g) || 6) / speed + rand(8, 20);
    return true;
  }
  // the rave set: decided once a song, as she starts to dance (60% for rave styles)
  if (!music.raveTried) {
    music.raveTried = true;
    if (music.rave && music.raveOk && !music.raved && Math.random() < 0.6) {
      music.raved = true;
      propEvent({ name: 'pacifier', on: true });
      propEvent({ name: 'glowstick_pink', on: true });
    }
  }
  // glow sticks out (hers for this song, or /rave): the dance that's made for them.
  // propWanted, not props.held: a stick shown a moment ago is still loading.
  const sticks = propWanted.glowstick_pink, pool = (sticks ? RAVE_DANCES : DANCES).filter(n => GESTURES[n]);
  if (!pool.length) return false;
  const name = pool[Math.floor(Math.random() * pool.length)], g = GESTURES[name];
  let speed = g?.bpm ? music.bpm / g.bpm : 1;
  while (speed > 1.35) speed /= 2;
  while (speed && speed < 0.7) speed *= 2;
  if (!gesture(name, false, speed || 1)) return false;
  music.run++;
  const left = (lengthOf(g) || 8) / (speed || 1);
  music.next = now + left + (music.run % 3 === 0 ? rand(6, 14) : rand(0.3, 1.5));   // every few, a breather
  return true;
}
// The head nod on the beat while music plays and she isn't dancing: down on
// the beat and smoothly back up (a raised cosine), never a jump. How deep it
// goes eases in and out over a moment (bob.amp), so starting, stopping, or a
// gesture taking her head doesn't snap it, and what comes out is smoothed once
// more (bob.v), so even the beat moving under it (a new song's) can't jerk it.
// Fast songs nod every other beat.
const BOB = { depth: 0.08, rate: 2.5, follow: 25, halfOver: 140 };
const bob = { amp: 0, phase: 0, v: 0 };
function musicBob(dt) {
  const on = music.on && !music.danceOff && music.bpm > 0 && music.beatAt > 0 && musicMood() && !eyesFull() && !moves?.busy();
  if (on) {
    const per = music.bpm > BOB.halfOver ? 2 : 1;            // beats to a nod
    const x = ((Date.now() / 1000 - music.beatAt) * music.bpm / 60 / per) % 1;
    bob.phase = x < 0 ? x + 1 : x;
  }                                       // (off: it stays where it was and fades, no jump)
  bob.amp = damp(bob.amp, on ? BOB.depth : 0, BOB.rate, dt);
  bob.v = damp(bob.v, bob.amp * (0.5 + 0.5 * Math.cos(2 * Math.PI * bob.phase)), BOB.follow, dt);
  return bob.v;
}

let noteToken = 0;
function noteEvent(ev) {
  if (!props || !moves || doze.on) return;
  if (props.names().some(n => n !== 'note' && props.held(n))) {
    const wait = putDownFirst();
    if (wait) setTimeout(() => noteEvent(ev), wait * 1000);
    return;
  }
  const name = ev.mode === 'show' ? 'note_show' : 'note_write', g = GESTURES[name];
  if (!g) return;
  props.noteText(ev.text || '');
  if (g.place) props.set('note', g.place);           // each gesture holds it its own way
  if (!gesture(name)) return;
  const token = ++noteToken;                         // a newer note owns the prop from here on
  setTimeout(() => token === noteToken && props.show('note'), (+g.prop_at || 0) * 1000);
  setTimeout(() => token === noteToken && props.hide('note'), (+g.prop_off || g.dur) * 1000);
}

// A prop with no pickup gesture that's gripped (the glow sticks, grip: how
// far her fingers curl): her fist closed round it, and its pair's in the other
// hand, for as long as it's out. A firm hold: dances and waves move her arms
// but keep her fingers shut, or the stick floats out of an open hand.
function gripPose(name) {
  const out = {};
  for (const n of [name, props.PROPS[name]?.pair]) {
    const p = props.PROPS[n];
    if (p?.grip && p.hand) Object.assign(out, fingers(p.hand, +p.grip));
  }
  return Object.keys(out).length ? out : null;
}

// What each prop should be doing now. The pickup shows it and sets her hold
// on timers; a "down" that comes first (a phone waking up hands both over at
// once) must not have them put it back in her hands afterwards.
const propWanted = {}, goingDown = {};       // goingDown: when a thing on its way down is down
function propEvent(ev) {
  const p = props?.PROPS[ev.name];
  if (!p || !moves) return;
  propWanted[ev.name] = !!ev.on;
  const still = fn => () => { if (propWanted[ev.name] === !!ev.on) fn(); };
  if (p.wear || p.bone) {   // something she wears (the blanket, the pacifier): on and off, her hands stay free
    if (ev.on) props.show(ev.name); else props.hide(ev.name);
    return;
  }
  if (ev.on) {
    if (props.held(ev.name)) {
      // on its way down (put back and taken again at once, or Luna restarted with the page open): once it is, up again
      const left = (goingDown[ev.name] || 0) - clock.elapsedTime;
      if (left > 0) setTimeout(still(() => propEvent(ev)), left * 1000);
      return;
    }
    // one thing in her hands at a time: whatever she's holding goes down first
    const other = props.names().find(n => n !== ev.name && n !== p.pair && props.held(n));
    if (other) {
      const putName = props.PROPS[other].putdown || other + '_putdown', put = GESTURES[putName];
      if (!moves.playing().includes(putName)) propEvent({ name: other, on: false });   // (already going down: just wait)
      setTimeout(still(() => propEvent(ev)), ((put ? lengthOf(put) : 0) + 0.2) * 1000);
      return;
    }
    const g = GESTURES[p.pickup || ev.name + '_pickup'];
    if (!g) {
      props.show(ev.name);
      if (p.pair) props.show(p.pair);
      const grip = gripPose(ev.name);
      if (grip) moves.hold(grip, true);
      return;
    }
    gesture(p.pickup || ev.name + '_pickup');
    setTimeout(still(() => props.show(ev.name)), (+g.prop_at || 0) * 1000);
    setTimeout(still(() => moves.hold(heldPose(g))), Math.max(0, g.dur - (g.fade?.[1] ?? 0.4)) * 1000);
  } else {
    if (!props.held(ev.name)) return;      // (a pickup still on its way sees propWanted and stops)
    const g = GESTURES[p.putdown || ev.name + '_putdown'];
    if (!g) { props.hide(ev.name); if (p.pair) props.hide(p.pair); moves.hold(null); return; }
    gesture(p.putdown || ev.name + '_putdown');
    goingDown[ev.name] = clock.elapsedTime + lengthOf(g) + 0.1;
    setTimeout(() => moves.hold(null), (g.fade?.[0] ?? 0.3) * 1000 + 50);   // once the gesture has her arm
    setTimeout(() => props.hide(ev.name), (+g.prop_at || 0) * 1000);
  }
}

// What she can drift into right now: her mood's own idles, and the everyday
// ones (gestures with idle: true, or idle: ['warm', 'cool', ...] for only
// those warmth bands, or 'grudge'; clips marked "idle" join in). Legs-only
// moves wait for full body (or a fan), lewd ones for arousal.
// (a mood or arousal word in the list is that one's own: the server sends
// those in mind.idle)
function idleFits(v) {
  if (v === true) return true;
  const list = [].concat(v || []).map(s => String(s).toLowerCase());
  return list.includes('any') || list.includes(moodBand());
}
function idlePool() {
  if (!moves) return { mood: [], everyday: [] };
  // (something in her hands: only what leaves her arms alone, or it would swing about)
  const seen = n => !busyHands(n) && !(GESTURES[n]?.full && framing !== 'full' && !fan?.status().connected) && !lewdBlocked(n);
  const mood = mind.idle.filter(n => moves.names.includes(n) || moves.hasClip(n)).filter(seen);
  const everyday = IDLE.filter(n => idleFits(GESTURES[n].idle)).concat(moves.clipsWhere('idle', idleFits)).filter(seen);
  return { mood, everyday };
}

function idleMoves(now, talking) {
  if (doze.on) return;             // asleep: nothing on her own
  if (takeBack(now)) return;
  const inHand = handsFull() && props.names().find(n => props.held(n) && !props.PROPS[n].free);
  if (inHand && mind.stage === 'idle' && now > keepTill && !moves.busy() && armsWanted(inHand)) { putDownFirst(); return; }
  if (music.on && musicDance(now)) return;
  // Holding a pose: nothing else on her own, and back into it as soon as
  // anything that interrupted it has finished.
  if (moves && mind.hold && (moves.names.includes(mind.hold) || moves.hasClip(mind.hold))) {
    if (!moves.busy() && !busyHands(mind.hold)) moves.play(mind.hold);       // (sulking with Mochi in her arms: he's the pose)
    return;
  }
  if (!moves || moves.busy()) return;
  if (eyesFull()) return;                         // reading: she turns pages instead
  if (mind.stage === 'idle' && now > idle.next) {
    let pick;
    // half the time, something that suits her mood (agent/moods.json "idle"),
    // else one of the everyday idles that fits her mood band
    const { mood: fits, everyday } = idlePool();
    const pool = fits.length && (Math.random() < 0.5 || !everyday.length) ? fits : everyday;
    if (pool.length) {
      do { pick = pool[Math.floor(Math.random() * pool.length)]; } while (pick === idle.last && pool.length > 1);
      idle.last = pick;
      moves.play(pick);
    }
    idle.next = now + rand(25, 55);
  }
  if (talking && now > idle.talkNext && !handsFull()) {
    const talk = moves.clipsWhere('talk');                  // clips marked "talk" too
    if (idle.talkNext && Math.random() < 0.55)
      moves.play(talk.length && Math.random() < 0.5 ? talk[Math.floor(Math.random() * talk.length)]
                 : Math.random() < 0.6 ? 'explain' : 'explain_left');
    idle.talkNext = now + rand(5, 11);
  }
}

function connect() {
  // relative: /portrait/events on the PC, a relay station's own cut-down stream on a tablet
  const es = new EventSource('events');
  es.onmessage = m => { try { handle(JSON.parse(m.data)); } catch (_) {} };
  es.onopen = () => { say(''); tellOutfit?.(); };      // back after Luna restarted: what she has on
  es.onerror = () => {
    if (!params.get('demo')) say('waiting for Luna…', true);
  };
}

// ---------------------------------------------------------------------------
// Little motions
// ---------------------------------------------------------------------------
const rand = (a, b) => a + Math.random() * (b - a);
const damp = (cur, target, rate, dt) => cur + (target - cur) * (1 - Math.exp(-rate * dt));

// Blinking: every few seconds, sometimes twice.
const blink = { next: rand(1.5, 4), t: -1, double: false };

function blinkValue(now, dt) {
  if (blink.t < 0 && now >= blink.next) {
    blink.t = 0;
    blink.double = Math.random() < 0.18;
  }
  if (blink.t < 0) return 0;
  blink.t += dt;
  const len = 0.16 * (1 + moodNow.sad * 0.8);   // heavier lids when she's low
  const k = blink.t / len;
  let v = k < 0.45 ? k / 0.45 : Math.max(0, 1 - (k - 0.45) / 0.55);
  if (blink.t >= len) {
    blink.t = -1;
    blink.next = now + (blink.double ? 0.09 : rand(2.2, 6.5) * (1 + moodNow.sad * 0.6));
    blink.double = false;
  }
  return Math.max(0, Math.min(1, v));
}

// Where she looks: a target in front of her face that jumps (saccades)
// and that her head follows, slower and only part of the way.
const gaze = { x: 0, y: 0 };
const lookTarget = new THREE.Object3D();
scene.add(lookTarget);

// Where it aims comes from look.js (-1..1); these scale that to this
// scene: how far the look target moves, how far the head tilts.
const look = createLook();
const LOOK_X = 0.24, LOOK_Y = 0.2, LOOK_TILT = 0.11;

// Ears: a damped spring per ear per axis. twitch() kicks it.
function twitch(side = 0, strength = 1) {
  for (const e of ears) {
    if (side && e.side !== side) continue;
    e.vz += strength * rand(9, 14) * (Math.random() < 0.5 ? 1 : -1) * 0.6;
    e.vx += strength * rand(-6, 6);
  }
}
const earsNext = { t: rand(3, 7) };
// How far the ears may move. VRoid's cat ears are separate pieces that float
// off the head if they turn far, so they get a small range; "vrm":
// {"ear_range": 0..1} in the model's luna.json sets it (1 = full).
let earRange = 1;
const tilt = { v: 0, target: 0 };

function earTargets() {
  // perked forward when listening, back and down when low, flicked out when cross
  if (mind.stage === 'listening') return { x: -0.18, z: 0.05 };
  if (mind.energy < -0.35) return { x: 0.25, z: 0.35 };
  if (mind.warmth < -0.4) return { x: 0.35, z: -0.1 };
  return { x: 0, z: 0 };
}

const qa = new THREE.Quaternion();
const eul = new THREE.Euler();

function updateEars(now, dt) {
  if (now > earsNext.t) {
    twitch(Math.random() < 0.6 ? (Math.random() < 0.5 ? 1 : -1) : 0, rand(0.4, 1));
    earsNext.t = now + rand(2.5, 9) / (mind.stage === 'idle' ? 1 : 1.6);
  }
  const t = earTargets();
  for (const e of ears) {
    const k = 160, c = 14;
    e.vx += (-k * (e.x - t.x) - c * e.vx) * dt;
    e.vz += (-k * (e.z - t.z * e.side) - c * e.vz) * dt;
    e.x += e.vx * dt;
    e.z += e.vz * dt;
    eul.set(e.x * earRange, 0, e.z * e.side * earRange);
    qa.setFromEuler(eul);
    e.node.quaternion.copy(e.rest).multiply(qa);
  }
}

// Mouth: the loudness envelope of whatever's playing, shaped into the five
// VRM vowels by how hissy the sound is (zero-crossing rate).
const mouth = { level: 0, aa: 0, ih: 0, ou: 0, ee: 0, oh: 0 };

function voiceNow() {
  const now = performance.now();
  while (mind.voice.length) {
    const v = mind.voice[0];
    const i = Math.floor((now - v.start) / 1000 * v.fps);
    if (i < v.env.length) return { level: v.env[i] || 0, zcr: v.zcr[i] ?? 0.1 };
    mind.voice.shift();
    if (mind.voice[0]) mind.voice[0].start = Math.max(mind.voice[0].start, now);
  }
  return null;
}

function updateMouth(dt) {
  const v = voiceNow();
  const level = v ? Math.min(1, v.level * 1.25) : 0;
  mouth.level = damp(mouth.level, level, level > mouth.level ? 30 : 16, dt);
  const z = v ? v.zcr : 0.1;
  const target = { aa: 0, ih: 0, ou: 0, ee: 0, oh: 0 };
  if (mouth.level > 0.02) {
    if (z > 0.22) { target.ih = 0.6; target.ee = 0.4; }
    else if (z > 0.12) { target.aa = 0.75; target.ee = 0.25; }
    else if (z > 0.06) { target.aa = 0.5; target.oh = 0.5; }
    else { target.ou = 0.55; target.oh = 0.45; }
  }
  for (const k of ['aa', 'ih', 'ou', 'ee', 'oh']) {
    mouth[k] = damp(mouth[k], target[k] * mouth.level, 22, dt);
    setExpr(k, mouth[k]);
  }
  return mouth.level;
}

function setExpr(name, v) {
  if (has.has(name)) vrm.expressionManager.setValue(name, v);
}

// set by the portrait every frame; a gesture can only add to these
const PORTRAIT_SETS = new Set(['blink', 'happy', 'sad', 'angry', 'relaxed', 'surprised', 'aa', 'ih', 'ou', 'ee', 'oh']);
const gestureOwned = new Set();

// Moods: gentle, never a full grin from the dials alone.
const moodNow = { happy: 0, sad: 0, angry: 0, relaxed: 0, surprised: 0 };
// Heavy lids. A feeling's lids (playful) hold for its few seconds. A
// mood's (flirty) come as moments - held all the time they read as sleepy,
// not sultry - so her eyes stay mostly open and every so often she gives
// a half-lidded glance for a few seconds. Blinks go from wherever they are.
const lids = { now: 0, mood: 0, feel: 0, glance: 0, next: 0 };
const LIDS_AT_REST = 0.25;      // of the mood's lids, between glances
function lidsTarget(now) {
  if (!lids.mood) { lids.glance = 0; lids.next = now + rand(3, 8); }
  else if (now >= lids.next) { lids.glance = now; lids.next = now + rand(8, 20); }
  const t = now - lids.glance;                        // a glance: ease in, hold, ease out over ~3 s
  const g = lids.glance && t < 3.2 ? Math.min(1, t / 0.6, (3.2 - t) / 0.8) : 0;
  return Math.max(lids.feel, lids.mood * (LIDS_AT_REST + (1 - LIDS_AT_REST) * g));
}

// A quick feeling: in fast, held, out over the last second and a half.
const feel = { face: {}, start: -99, seconds: 6 };
function feelWeight(now) {
  const t = now - feel.start;
  if (t < 0 || t > feel.seconds) return 0;
  return Math.min(1, t / 0.4, (feel.seconds - t) / 1.5);
}

function updateMood(dt, talking) {
  const w = mind.warmth, e = mind.energy;
  const fw = feelWeight(clock.elapsedTime);
  // A quick feeling, or a gesture's sad/cross face (a sulk): on a model
  // with separate brow/eye/mouth shapes those two only show through here,
  // since the whole-face presets are kept at 0 for them.
  const gx = moves?.expr() || {};
  const fromGesture = k => (k === 'sad' || k === 'angry') && moodParts() ? (gx[k] || 0) : 0;
  const over = k => Math.min(1, Math.max((feel.face[k] || 0) * fw, fromGesture(k)));
  if (mind.face) {
    // the mood's own face, from agent/moods.json; a model without separate
    // brow/eye/mouth shapes shows sad and cross at half, or the presets take over
    const f = mind.face, half = moodParts() ? 1 : 0.5;
    const target = {
      happy: Math.max(f.happy || 0, over('happy')) + (talking ? 0.08 : 0),
      relaxed: Math.max(f.relaxed || 0, over('relaxed')),
      sad: Math.max(f.sad || 0, over('sad')) * half,
      angry: Math.max(f.angry || 0, over('angry')) * half,
      surprised: Math.max(mind.stage === 'waking' ? 0.35 : 0, f.surprised || 0, over('surprised')),
    };
    blush.mood = Math.max(f.blush || 0, over('blush'));
    lids.mood = f.lids || 0;
    lids.feel = over('lids');
    return applyMood(target, dt);
  }
  blush.mood = over('blush');
  lids.mood = 0;
  lids.feel = over('lids');
  const target = {
    happy: Math.max(0, Math.min(0.55, w * 0.45 + e * 0.15 + (talking ? 0.08 : 0))),
    relaxed: Math.max(0, Math.min(0.4, w * 0.3 - e * 0.2)),
    // with separate brow/eye/mouth shapes she can show more without the
    // whole-face presets taking over
    sad: moodParts() ? Math.max(0, Math.min(0.9, -e * 0.7 - w * 0.15)) : Math.max(0, Math.min(0.45, -e * 0.35 - w * 0.1)),
    angry: moodParts() ? Math.max(0, Math.min(0.85, -w * 0.8 - 0.1)) : Math.max(0, Math.min(0.4, -w * 0.4 - 0.1)),
    surprised: mind.stage === 'waking' ? 0.35 : 0,
  };
  for (const k in target) target[k] = Math.max(target[k], over(k));
  applyMood(target, dt);
}
function applyMood(target, dt) {
  for (const k in target) {
    moodNow[k] = damp(moodNow[k], target[k], 2.5, dt);
    // a quiet smile while she isn't talking: VRoid's "happy" opens the mouth
    setExpr(k, k === 'happy' && quietSmile() ? moodNow[k] * mouthShut.talk
               : (k === 'sad' || k === 'angry') && moodParts() ? 0 : moodNow[k]);
  }
}

// ---------------------------------------------------------------------------
// The loop
// ---------------------------------------------------------------------------
// THREE.Clock is deprecated in newer three.js; THREE.Timer replaces it. Everything here
// reads clock.elapsedTime, so a tiny stand-in keeps that, filled each frame.
const timer = new THREE.Timer();
const clock = { elapsedTime: 0 };
const headRot = { x: 0, y: 0, z: 0 };

function bone(name) { return vrm.humanoid.getNormalizedBoneNode(name); }
const breathing = { phase: Math.random() * 6, jitter: 1 };
const posture = { z: 0, y: 0, cz: 0, cy: 0, next: 10 };
let armsDown = null;
function inTPose() {
  // rest pose: does the upper arm run out sideways (T-pose) or down?
  const up = vrm.humanoid.getRawBoneNode('leftUpperArm'), lo = vrm.humanoid.getRawBoneNode('leftLowerArm');
  if (!up || !lo) return true;
  const a = new THREE.Vector3(), b = new THREE.Vector3();
  up.getWorldPosition(a); lo.getWorldPosition(b);
  return Math.abs(b.x - a.x) > Math.abs(b.y - a.y);
}

function animate() {
  requestAnimationFrame(animate);
  timer.update();
  const raw = timer.getDelta();
  const dt = Math.min(raw, 0.05);
  const now = clock.elapsedTime = timer.getElapsed();

  if (vrm) {
    const L = look.update(now);
    gaze.x = damp(gaze.x, L.x * LOOK_X, 22, dt);
    gaze.y = damp(gaze.y, L.y * LOOK_Y, 22, dt);
    lookTarget.position.set(gaze.x * 1.6, base.lookY + gaze.y * 1.6, base.headZ + 0.9);
    if (vrm.lookAt) vrm.lookAt.target = lookTarget;

    const talking = updateMouth(dt);
    updateMood(dt, talking > 0.05);
    dozeUpdate(now, dt);
    lids.now = damp(lids.now, mind.stage === 'waking' ? 0 : Math.min(0.7, lidsTarget(now)), 2.5, dt);
    setExpr('blink', mind.stage === 'waking' ? 0 : Math.max(lids.now, doze.v, blinkValue(now, dt)));

    // Head: follows the gaze part of the way, breathes, nods with her voice.
    tilt.v = damp(tilt.v, tilt.target + L.tilt * LOOK_TILT, 3, dt);
    const sway = Math.sin(now * 0.7) * 0.025 + Math.sin(now * 0.31 + 1) * 0.02;
    const rate = L.thinking ? 2.5 : 3.5;
    const awake = 1 - doze.v;      // asleep, the head stops following her eyes
    headRot.y = damp(headRot.y, ((gaze.x * L.headGain + L.wander.x * LOOK_X) * 0.9 + sway) * awake + doze.v * 0.08, rate, dt);
    headRot.x = damp(headRot.x, -(gaze.y * L.headGain + L.wander.y * LOOK_Y) * 0.7
                     + (mind.stage === 'listening' ? 0.06 : 0)
                     + moodNow.sad * 0.12 + moodNow.angry * 0.05
                     + talking * 0.05 * Math.sin(now * 9)
                     + doze.v * 0.3 + doze.nod, L.thinking ? 2.5 : 4, dt);
    headRot.z = damp(headRot.z, tilt.v + Math.sin(now * 0.45) * 0.02 + doze.v * 0.14, 3, dt);
    const head = bone('head'), neck = bone('neck');
    const nod = headRot.x + musicBob(dt);   // a nod on every beat (eases in and out by itself)
    if (head) head.rotation.set(fx * nod * 0.6, headRot.y * 0.6, fx * headRot.z * 0.6);
    if (neck) neck.rotation.set(fx * nod * 0.4, headRot.y * 0.4, fx * headRot.z * 0.4);

    // Breathing: in quicker than out, each breath a little different, the
    // shoulders lifting with it so it reads on a skinned model.
    breathing.phase += Math.PI * 2 * (talking > 0.05 ? 0.3 : mind.stage === 'thinking' ? 0.28 : 0.22) * breathing.jitter * (1 - 0.35 * doze.v) * dt;
    if (breathing.phase > Math.PI * 2) { breathing.phase -= Math.PI * 2; breathing.jitter = 0.85 + Math.random() * 0.3; }
    const k = breathing.phase / (Math.PI * 2);
    const breath = k < 0.4 ? (1 - Math.cos(Math.PI * k / 0.4)) / 2 : (1 + Math.cos(Math.PI * (k - 0.4) / 0.6)) / 2;
    const chest = bone('upperChest') || bone('chest');
    if (chest) chest.rotation.set(-fx * breath * (0.035 + 0.02 * doze.v), 0, 0);   // asleep: slower, deeper
    const ls = bone('leftShoulder'), rs = bone('rightShoulder');
    if (ls) ls.rotation.set(0, 0, fx * breath * 0.05);
    if (rs) rs.rotation.set(0, 0, -fx * breath * 0.05);

    // The body sways on its own and shifts its weight now and then, so the
    // hair (spring bones) has something to swing from besides the head.
    if (now > posture.next) { posture.z = (Math.random() - 0.5) * 0.08; posture.y = (Math.random() - 0.5) * 0.1; posture.next = now + 18 + Math.random() * 22; }
    posture.cz = damp(posture.cz, posture.z + Math.sin(now * 0.23) * 0.015, 1, dt);
    posture.cy = damp(posture.cy, posture.y + Math.sin(now * 0.11 + 2) * 0.02, 1, dt);
    const spine = bone('spine');
    if (spine) spine.rotation.set(fx * (mind.stage === 'listening' ? 0.04 : 0), posture.cy, fx * posture.cz);

    // Arms down - but only on a model that ships in a T-pose - elbows
    // soft, fingers a little curled. Then whatever gesture is playing.
    if (armsDown === null) armsDown = inTPose();
    moves.rest(armsDown);
    idleMoves(now, talking > 0.05);
    moves.update(Math.min(raw, 0.2));   // real time, so a wave lasts as long on a slow machine
    props.update(Math.min(raw, 0.2));
    const hy = moves.hipsY() * base.follow;
    if (view.back && now > view.back) turnTo(0);                       // drift back to the front
    roomLookUpdate(Math.min(raw, 0.2));                                 // the 3D room's own look around
    if (view.target != null) {
      orbit.yaw = damp(orbit.yaw, view.target, 3.5, Math.min(raw, 0.2));
      if (Math.abs(orbit.yaw - view.target) < 0.002) { orbit.yaw = view.target; view.target = null; }
    }
    let ty = base.lookY + hy;
    if (inRoom() && orbit.zoom < 1)    // coming closer in the room: towards her face, not her middle
      ty += (base.headY - 0.05 - base.lookY) * Math.min(1, (1 - orbit.zoom) / (1 - ROOM_LOOK.near));
    const d = base.dist * orbit.zoom;
    camera.position.set(Math.sin(orbit.yaw) * Math.cos(orbit.pitch) * d, ty + 0.01 + Math.sin(orbit.pitch) * d,
                        base.headZ + Math.cos(orbit.yaw) * Math.cos(orbit.pitch) * d);
    camera.lookAt(0, ty, base.headZ);
    // Expressions the portrait sets itself every frame (blink, moods, mouth)
    // are only ever raised by a gesture. Any other one a gesture touches
    // (a wink's blinkRight) belongs to the gesture alone: set outright, and
    // put back to 0 when the gesture lets go - or the eye stays shut.
    const gx = moves.expr();
    for (const k of gestureOwned) if (!Object.hasOwn(gx, k)) { vrm.expressionManager.setValue(k, 0); gestureOwned.delete(k); }
    for (const [k, v] of Object.entries(gx)) {
      if (k === 'blush') blush.gesture = v;
      else if (k === 'tears') tears.gesture = v;
      else if (k === 'drool') drool.gesture = v;
      else if (!has.has(k)) continue;
      else if ((k === 'sad' || k === 'angry') && moodParts()) continue;   // through updateMood's parts
      else if (PORTRAIT_SETS.has(k)) vrm.expressionManager.setValue(k, Math.max(vrm.expressionManager.getValue(k) || 0, v));
      else { vrm.expressionManager.setValue(k, v); gestureOwned.add(k); }
    }
    if (!Object.hasOwn(moves.expr(), 'blush')) blush.gesture = 0;
    if (!Object.hasOwn(moves.expr(), 'tears')) tears.gesture = 0;
    if (!Object.hasOwn(moves.expr(), 'drool')) drool.gesture = 0;
    updateBlush(dt);
    updateSpank(dt);
    updateBrows();
    updateTears(dt, now);
    moodEmote(now);
    emotes.update(dt, bone('head'), camera);

    vrm.update(dt);
    closeMouth(talking);
    updateEars(now, dt);   // after update: spring bones won't overwrite a twitch
    lights?.update(dt, { stage: mind.stage, energy: mind.energy, warmth: mind.warmth, row: mind.row, lewd: mind.lewd,
                         tame: mind.tame, talking, glow: Math.max(moves?.glow?.() || 0, throbTest(now)) });
  }

  room?.shown(!(holo && holo.isOn()));   // the hologram is her alone
  room?.update(camera);
  if (holo && holo.isOn()) {
    holo.set('rim', Math.min(1.3, Math.max(0.4, base.rim / Math.sqrt(orbit.zoom))));   // the viewer's zoom too
    holo.render(scene, camera);
  }
  else if (room?.draw(renderer, camera)) {          // the room in its own light, then her in hers (room.js)
    renderer.autoClear = false;
    try { renderer.render(scene, camera); }
    finally { renderer.autoClear = true; }           // never left off: frames would pile up on each other
  }
  else renderer.render(scene, camera);
  if (fan && vrm) { room?.shown(false); fan.update(performance.now()); }   // the fan shows her alone: no floor shadow either
}

// ---------------------------------------------------------------------------
// Hologram fan (fan.js, holofan.py): a WiFi fan gets her live, from a camera
// of its own - centred, square, all of her (or bust), turning when she turns.
// ---------------------------------------------------------------------------
function placeFan(cam, how) {
  // framed on her standing height, not where her head is this moment: a bow
  // or a crouch moves her in the circle, the camera stays put (bust follows a jump)
  const headY = base.headY || 1.4, bust = how === 'bust';
  const height = bust ? 0.62 : headY + 0.3;                             // what fits the circle
  const lookY = bust ? headY - 0.12 + moves.hipsY() * 0.7 : (headY + 0.15) / 2;
  const dist = (height / 2) / Math.tan(THREE.MathUtils.degToRad(cam.fov / 2));
  cam.position.set(Math.sin(orbit.yaw) * dist, lookY, base.headZ + Math.cos(orbit.yaw) * dist);
  cam.lookAt(0, lookY, base.headZ);
}

// ---------------------------------------------------------------------------
// Debug panel and demo
// ---------------------------------------------------------------------------
function fakeVoice(seconds = 2.4) {
  const fps = 30, env = [], zcr = [];
  for (let i = 0; i < seconds * fps; i++) {
    const syll = Math.abs(Math.sin(i / fps * Math.PI * 4.2));
    env.push(+(syll * rand(0.45, 0.9)).toFixed(2));
    zcr.push(+rand(0.03, 0.28).toFixed(2));
  }
  handle({ t: 'voice', env, zcr, fps });
}

// Many VRoid faces rest with the lips parted, and their happy and relaxed
// expressions open the mouth further. When she isn't talking, a "mouth
// closed" morph (VRoid: Fcl_MTH_Close) holds it shut; it lets go as her
// voice opens it. How firmly: "vrm": {"mouth_close": 0..1} in the model
// folder's luna.json, or the slider on the ?debug=1 page.
//
// Her mood's smile has the same problem: VRoid's "happy" is an open-mouthed
// grin. While she's quiet, a model with VRoid's separate eye and mouth
// shapes (Fcl_EYE_Joy, Fcl_MTH_Fun) smiles with them instead, mouth closed;
// the grin comes back as she talks. Gestures keep their open smiles.
const mouthShut = { amount: cfg.vrm?.mouth_close ?? 0.7, targets: null, smile: null, now: 0, talk: 0 };
function findMorphs() {
  mouthShut.targets = []; mouthShut.smile = []; mouthShut.parts = [];
  vrm.scene.traverse(o => {
    const d = o.morphTargetDictionary;
    if (!d) return;
    const key = Object.keys(d).find(k => /(^|_)mth_close$|mouth_?close/i.test(k));
    if (key !== undefined) mouthShut.targets.push([o, d[key]]);
    if ('Fcl_EYE_Joy' in d && 'Fcl_MTH_Fun' in d) mouthShut.smile.push([o, d.Fcl_EYE_Joy, d.Fcl_MTH_Fun]);
    const parts = [];
    for (const [mood, list] of Object.entries(MOOD_PARTS))
      for (const [name, wgt, isMouth, onTop] of list) if (name in d) parts.push([mood, d[name], wgt, !!isMouth, !!onTop]);
    if (parts.length) mouthShut.parts.push([o, parts]);
  });
}
function quietSmile() {
  if (!mouthShut.smile) findMorphs();
  return mouthShut.smile.length > 0 && cfg.vrm?.quiet_smile !== false;
}
function closeMouth(talking) {
  if (!mouthShut.targets) findMorphs();
  mouthShut.talk += ((talking > 0.03 ? 1 : 0) - mouthShut.talk) * (talking > 0.03 ? 0.3 : 0.05);
  const em = vrm.expressionManager, v = k => em?.getValue(k) || 0;
  const open = Math.max(Math.min(1, talking * 5), v('surprised'), v('happy'),
                        v('aa'), v('ih'), v('ou'), v('ee'), v('oh'));   // a pucker or a yawn isn't held shut
  mouthShut.now += (mouthShut.amount * (1 - open) - mouthShut.now) * 0.25;
  for (const [o, i] of mouthShut.targets) o.morphTargetInfluences[i] = mouthShut.now;
  if (quietSmile()) {
    const s = moodNow.happy * (1 - mouthShut.talk);
    for (const [o, eye, mth] of mouthShut.smile) { o.morphTargetInfluences[eye] = s * 0.8; o.morphTargetInfluences[mth] = s; }
  }
  // sad and cross, part by part: brows lead, eyes follow, the mouth eases off
  // while she talks so the words still read
  if (moodParts()) {
    for (const [o, parts] of mouthShut.parts) for (const [mood, idx, wgt, isMouth, onTop] of parts) {
      const val = moodNow[mood] * wgt * (isMouth ? 1 - 0.7 * mouthShut.talk : 1);
      // a shape a VRM expression also drives (the blink): never pull it below that
      o.morphTargetInfluences[idx] = onTop ? Math.max(o.morphTargetInfluences[idx], val) : val;
    }
  }
}

// VRoid faces carry brows, eyes and mouth as separate shapes; sad and cross
// are built from those instead of the whole-face presets.
const MOOD_PARTS = {
  // (brows are often under the bangs, so the eyes and mouth do the work)
  sad: [['Fcl_BRW_Sorrow', 1], ['Fcl_EYE_Sorrow', 1.1], ['Fcl_MTH_Sorrow', 1.2, true]],
  angry: [['Fcl_BRW_Angry', 1.9], ['Fcl_EYE_Angry', 1.8], ['Fcl_MTH_Angry', 1.3, true], ['Fcl_EYE_Close', 0.45, false, true]],
};
function moodParts() {
  if (!mouthShut.smile) findMorphs();
  return mouthShut.parts.length > 0 && cfg.vrm?.mood_parts !== false;
}

// the debug panel's "throb": a 10 s build and release, as a lewd gesture would drive them
let throbAt = -99;
function throbTest(now) {
  const t = now - throbAt;
  return t < 0 || t > 10 ? 0 : t < 7 ? 0.2 + t / 7 * 1.2 : 1.4 * (1 - (t - 7) / 3);
}

async function demo() {
  const step = (ms, ev) => new Promise(r => setTimeout(() => { if (ev) handle(ev); r(); }, ms));
  for (;;) {
    await step(2500, { t: 'stage', status: 'Listening...' });
    await step(2200, { t: 'turn', text: 'hey luna' });
    await step(10, { t: 'tok', p: 'a', s: 'hey you! *waves*' });
    await step(300, { t: 'stage', status: 'Thinking...' });
    await step(2600, { t: 'stage', status: 'Speaking...' });
    fakeVoice(3.0);
    await step(3200, { t: 'mood', energy: 0.5, warmth: 0.9 });
    await step(400, { t: 'stage', status: 'Idle' });
    await step(5000, { t: 'mood', energy: 0, warmth: 0.2 });
  }
}

// ---------------------------------------------------------------------------
// Animation clips: the .vrma files in portrait/animations (livefeed lists
// them, with clips.json's settings). They load in the background; until
// one has, its gesture plays the built-in way.
async function loadClips() {
  const list = cfg.clips || [], loaded = [], failed = [];
  const loader = new GLTFLoader();
  loader.register(parser => new VRMAnimationLoaderPlugin(parser));
  await Promise.all(list.map(async c => {
    try {
      const gltf = await loader.loadAsync(encodeURI(c.file));
      const anim = gltf.userData.vrmAnimations?.[0];
      if (!anim) throw new Error('no VRM animation in it');
      moves.addClip(c.name, createVRMAnimationClip(anim, vrm), c);
      loaded.push(c);
    } catch (e) {
      console.warn('clip', c.file, e);
      failed.push(`${c.file}: ${e.message || e}`);
    }
  }));
  const box = document.getElementById('dclips');
  if (box && list.length) {
    box.textContent = '';
    for (const name of moves.clipNames()) {
      const b = document.createElement('button');
      const v = loaded.filter(c => c.name === name);
      b.textContent = name + (v.length > 1 ? ` (${v.length})` : '') + (v.some(c => c.private) ? ' 🔒' : '');
      b.title = v.map(c => c.file).join('\n');
      b.onclick = () => moves.play(name);
      box.appendChild(b);
    }
    if (failed.length) {
      const p = document.createElement('pre');
      p.textContent = failed.join('\n');
      box.appendChild(p);
    }
  }
}

// ---------------------------------------------------------------------------
// ---------------------------------------------------------------------------
// Touching her: click a part of her and she reacts (3D models). touch.js
// works out where (a ray from the cursor, the nearest bone); what she does
// is portrait/touch.json, by zone and by how warm her mood is.
// ---------------------------------------------------------------------------
const touchCfg = legacyTouch(await fetch('touch.json').then(r => r.ok ? r.json() : {}).catch(() => ({})));
// A touch.json from before arousal was its own track keyed reactions by the
// lewd row (lewd, teasing, frisky, heated): read as the arousal words they meant.
function legacyTouch(cfg) {
  const fix = t => { if (t && typeof t === 'object') for (const [old, now] of Object.entries(LEGACY_TAGS)) if (t[old] && !t[now]) t[now] = t[old]; };
  for (const t of Object.values(cfg.zones || {})) fix(t);
  fix(cfg.too_much_reaction);
  return cfg;
}
const toucher = createTouch(THREE, camera, renderer.domElement);
const touched = { last: -99, recent: [], build: {} };

// Touches that add up (touch.json "build" and "soft" on a reaction): while
// she's tired it takes a few touches on a part of her before the full
// reaction plays; until then she gets the soft one - its gesture on the first
// touch only, then just the face, so not every touch is a big move. A zone
// she hasn't been touched on for build_seconds starts over, and so does one
// that's just had its full reaction. build and soft can be one value or
// { tired, even, wired } (her energy, the same edges as moods.json).
// her mood's place in its row (tired / even / wired) when the server says,
// else the dial with moods.json's default edges
function energyBand() {
  if (mind.energyStep != null) return ['tired', 'even', 'wired'][Math.max(0, Math.min(2, mind.energyStep))];
  const e = mind.energy; return e < -0.2 ? 'tired' : e < 0.35 ? 'even' : 'wired';
}
function byEnergy(v) {
  return v && typeof v === 'object' && !Array.isArray(v) && ['tired', 'even', 'wired'].some(k => k in v) ? v[energyBand()] : v;
}
function buildNeed(r) { return Math.max(1, Math.round(+byEnergy(r?.build) || 1)); }
function buildOf(zone, now) {
  const b = touched.build[zone];
  return b && now - b.at < (+touchCfg.build_seconds || 15) ? b : { n: 0, at: now };
}

function warmthBand() {        // the same edges as moods.json's warmth
  const w = mind.warmth;
  return w < -0.2 ? 'cool' : w < 0.35 ? 'neutral' : w < 0.66 ? 'warm' : 'loving';
}
function moodBand() { return mind.row === 'grudge' ? 'grudge' : warmthBand(); }
// What can answer now, most specific first (the server's mood.tags()):
// arousal's words (very aroused, then aroused, then slightly aroused), her
// mood by name (loving), grudge, then the warmth band - so a table without a
// "very aroused" entry falls back to "aroused", and without a grudge one to
// cool.
// A gesture file's enter: ['put off'] plays once as the mood takes on that
// tag (recoil when arousal drops into put off), not on every mood update
// while it holds. Most specific new tag first; one move at most.
function enterMove(before, now) {
  if (gmode.mode === 'off') return;
  for (const tag of now.filter(t => !before.includes(t))) {
    const gs = Object.keys(GESTURES).filter(n => !n.endsWith('_left') && GESTURES[n].enter?.includes(tag));
    if (gs.length) { gesture(gs[Math.floor(Math.random() * gs.length)]); return; }
  }
}
function moodKeys() {
  return mind.tags.length ? mind.tags : [mind.label, mind.row, warmthBand()].filter(Boolean);
}
function reactionKey(table) {
  if (!table) return '';
  return moodKeys().find(k => table[k]) || '';
}
function pickReaction(table) {
  const key = reactionKey(table);
  return key ? table[key] : null;
}
// Gesture files can say which touches they answer: touch: ['legs'],
// moods: ['warm', 'loving'], an arousal word ('aroused'), 'grudge' or a mood
// name (no moods: any). Drop one in and it joins; a lewd one only while lewd.
function taggedFor(zone, only) {
  const keys = only ? [only] : moodKeys();
  return Object.keys(GESTURES).filter(n => {
    const g = GESTURES[n];
    if (n.endsWith('_left') || n.startsWith('__') || !Array.isArray(g.touch) || !g.touch.includes(zone)) return false;
    if (lewdBlocked(n)) return false;
    return !Array.isArray(g.moods) || keys.some(k => g.moods.includes(k));
  });
}
// The one mood a touch answers from: the table's own (most specific first), else
// the most specific one a tagged gesture has. Tagged gestures only join for that
// mood: very aroused answers the chest from "aroused", so a gesture tagged
// "loving" stays out, though she may be loving too.
function touchKey(zone) {
  return reactionKey(touchCfg.zones?.[zone]) || moodKeys().find(k => taggedFor(zone, k).length) || '';
}
function react(r, zone, side) {
  const tagged = zone ? taggedFor(zone, touchKey(zone)) : [];
  const gs = [...new Set([...(Array.isArray(r.gestures) ? r.gestures : []), ...tagged])];
  if (gs.length) {
    let g = gs[Math.floor(Math.random() * gs.length)];
    if (side === 'left' && GESTURES[g + '_left']) g += '_left';   // a one-sided gesture: the side you touched
    gesture(g);
  }
  if (r.face && typeof r.face === 'object') {
    feel.face = r.face; feel.start = clock.elapsedTime; feel.seconds = +r.seconds || 3.5;
  }
  if (r.emote) emote(r.emote);
  if (r.ears) twitch(0, 1);
}
// Spanks. From warm up (warm, very warm, or lewd) a click on her bum is a
// spank: she flinches (spank_flinch), and her bum reddens - a glow painted
// over her cheeks (her skin only: clothes and underwear keep their own colour,
// so the red shows around panties and not at all under shorts), a step redder each spank, fading slowly as they're forgotten
// (one every SPANK_FORGET seconds). Not while a tame stream is live.
// Each one also goes to Luna as 'spank' (touches.py -> mood.note_spank): the
// first SPANK_FREE of a burst are playful, every one after cools her off. A
// burst ends after SPANK_RESET quiet seconds; the same numbers as
// mind/mood/exchange.py, so the emote turns when her mood does.
const SPANK_FORGET = 45, SPANK_FREE = 3, SPANK_RESET = 30;   // FORGET: the glow only; her mood counts by RESET
const spank = { n: 0, flash: 0, layers: [], built: false, burst: 0, at: -1e9 };
function spankMode() { return !mind.tame && (mind.lewd || ['warm', 'loving'].includes(warmthBand())); }
const CLOTH_STENCIL = 1;      // clothes mark the pixels they cover; the bum blush leaves those alone
function buildBumBlush() {
  spank.built = true;
  // every piece of clothing marks where it's drawn (opaque, so before the blush)
  vrm.scene.traverse(o => {
    if (!o.isMesh || !outfits?.owns?.(o)) return;
    for (const m of [].concat(o.material))
      Object.assign(m, { stencilWrite: true, stencilRef: CLOTH_STENCIL, stencilFunc: THREE.AlwaysStencilFunc,
                         stencilZPass: THREE.ReplaceStencilOp });
  });
  // which vertices are her cheeks: in the hips bone's own frame at rest (from
  // the skin's bind matrices, so it doesn't matter how she's posed right now),
  // behind her and either side of the middle, fading out toward the edges
  const rawHips = vrm.humanoid.getRawBoneNode('hips');
  const p = new THREE.Vector3(), m = new THREE.Matrix4();
  vrm.scene.traverse(o => {
    if (!o.isSkinnedMesh || !o.skeleton || o.userData.bumBlush) return;
    if (outfits?.owns?.(o)) return;                              // a piece of clothing: not her skin
    const bi = o.skeleton.bones.indexOf(rawHips);
    if (bi < 0) return;
    m.multiplyMatrices(o.skeleton.boneInverses[bi], o.bindMatrix);
    const pos = o.geometry.attributes.position, n = pos.count;
    const si = o.geometry.attributes.skinIndex, sw = o.geometry.attributes.skinWeight;
    const tail = new Set(o.skeleton.bones.map((b, k) => (/tail/i.test(b.name) ? k : -1)).filter(k => k >= 0));
    const w = new Float32Array(n);
    let any = 0;
    for (let i = 0; i < n; i++) {
      if (tail.size && si && sw) {                                 // not her tail, however close it sits
        let t = 0;
        for (let c = 0; c < 4; c++) if (tail.has(si.getComponent(i, c))) t += sw.getComponent(i, c);
        if (t > 0.3) continue;
      }
      p.fromBufferAttribute(pos, i).applyMatrix4(m);
      if (fx < 0) { p.x = -p.x; p.z = -p.z; }
      if (p.z > -0.02) continue;                                   // her front half
      const dx = (Math.abs(p.x) - 0.065) / 0.075, dy = (p.y + 0.07) / 0.085;
      const d = Math.sqrt(dx * dx + dy * dy);
      if (d < 1) { w[i] = Math.pow(1 - d, 0.6); any++; }          // full in the middle, soft at the edge
    }
    if (any < 12) return;
    const src = o.geometry.index ? o.geometry.index.array : [...Array(n).keys()];
    const tri = [];
    for (let i = 0; i < src.length; i += 3)
      if (w[src[i]] > 0 || w[src[i + 1]] > 0 || w[src[i + 2]] > 0) tri.push(src[i], src[i + 1], src[i + 2]);
    const g = new THREE.BufferGeometry();
    for (const k of ['position', 'normal', 'skinIndex', 'skinWeight']) if (o.geometry.attributes[k]) g.setAttribute(k, o.geometry.attributes[k]);
    const col = new Float32Array(n * 4);
    for (let i = 0; i < n; i++) col.set([1, 0.02, 0.03, w[i]], i * 4);   // a deep red (linear: three.js lightens it)
    g.setAttribute('color', new THREE.BufferAttribute(col, 4));
    g.setIndex(tri);
    // multiplied into her skin, not painted over it: her own shading and
    // highlights stay, the skin just goes red (white where there's no blush)
    const mat = new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: 0, depthWrite: false,
                                              blending: THREE.CustomBlending, blendEquation: THREE.AddEquation,
                                              blendSrc: THREE.ZeroFactor, blendDst: THREE.SrcColorFactor,
                                              polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
                                              // not where clothes were drawn (marked below): underwear sits a hair
                                              // off the skin, closer than the offset, and went red with it
                                              stencilWrite: true, stencilRef: CLOTH_STENCIL, stencilFunc: THREE.NotEqualStencilFunc });
    mat.onBeforeCompile = sh => {
      sh.fragmentShader = sh.fragmentShader.replace('#include <dithering_fragment>',
        '#include <dithering_fragment>\n  gl_FragColor = vec4(mix(vec3(1.0), gl_FragColor.rgb, clamp(gl_FragColor.a, 0.0, 1.0)), 1.0);');
    };
    const layer = new THREE.SkinnedMesh(g, mat);
    layer.userData.bumBlush = true;
    layer.frustumCulled = false;
    layer.renderOrder = 5;
    layer.position.copy(o.position); layer.quaternion.copy(o.quaternion); layer.scale.copy(o.scale);
    o.parent.add(layer);
    layer.bind(o.skeleton, o.bindMatrix);
    mat.userData.on = layer; mat.userData.from = o;     // a sibling, not a child: follows the piece it's made from by hand (updateSpank)
    spank.layers.push(mat);
  });
}
function spankHit() {
  if (!spank.built) { try { buildBumBlush(); } catch (e) { console.warn('bum blush:', e); } }
  const now = clock.elapsedTime;
  spank.burst = now - spank.at > SPANK_RESET ? 1 : spank.burst + 1;
  spank.at = now;
  spank.n += 1;
  spank.flash = 1;
  if (moves.playing().includes('spank_flinch')) moves.stop();
  gesture('spank_flinch');
  twitch(0, 1);
  // the first of a burst is play (hearts while lewd); the first one past
  // the playful few is where it starts cooling her off, and she shows it
  if (spank.burst === 1) { emoteLast = -99; emote(mind.lewd ? 'hearts' : 'sweat'); }
  else if (spank.burst === SPANK_FREE + 1) { emoteLast = -99; emote('anger'); }
}
// The debug panel's preview: drag to any number of spanks and the glow holds
// there (no fading) until you let go of it with 'fade'. Any mood, no flinch.
function spankSlider() {
  const row = document.createElement('div'), r = document.createElement('input'), out = document.createElement('span');
  const hit = document.createElement('button'), fade = document.createElement('button');
  row.className = 'row';
  Object.assign(r, { type: 'range', min: 0, max: 10, step: 1, value: 0, title: 'bum redness: how many spanks' });
  r.style.width = '120px';
  hit.textContent = 'spank'; hit.title = 'one spank, flinch and all (any mood)';
  fade.textContent = 'fade'; fade.title = 'let it fade like it does live';
  const show = () => { out.textContent = `${Math.round(spank.n)} · ${Math.round(spankLevel() * 100)}%`; r.value = Math.round(spank.n); };
  r.oninput = () => {
    if (!spank.built) { try { buildBumBlush(); } catch (e) { console.warn('bum blush:', e); } }
    spank.n = +r.value; spank.hold = true; fade.style.borderColor = 'var(--accent)'; show();
  };
  hit.onclick = () => { spankHit(); show(); };
  fade.onclick = () => { spank.hold = false; fade.style.borderColor = ''; };
  setInterval(show, 500);
  const label = document.createElement('span');
  label.className = 'dim'; label.textContent = 'red bum ';
  row.append(label, r, out, hit, fade);
  return row;
}
function spankLevel() { return Math.min(0.92, spank.n * 0.24); }     // a big step redder each spank, deep red by the fourth
function updateSpank(dt) {
  if (!spank.layers.length) return;
  if (!spank.hold) spank.n = Math.max(0, spank.n - dt / SPANK_FORGET);
  spank.flash = Math.max(0, spank.flash - dt * 2.5);
  const a = mind.tame ? 0 : Math.min(0.97, spankLevel() + spank.flash * 0.25);
  // a layer made from a piece of clothing (her shorts) goes with it: taken off
  // (outfits.js), the glow mustn't float where it was
  for (const m of spank.layers) {
    m.opacity = a;
    m.visible = a > 0.003;
    if (m.userData.on) m.userData.on.visible = m.userData.from ? m.userData.from.visible : true;
  }
}

function touch(zone, side) {
  lights?.touched(zone);
  if (zone === 'butt' && moves && spankMode()) { spankHit(); return 'spank'; }   // every click, no cooldown
  const now = clock.elapsedTime;
  // every click counts toward "too much", even ones too quick to answer
  const lim = touchCfg.too_much || {};
  touched.recent = touched.recent.filter(t => now - t < (+lim.seconds || 8)).concat(now);
  if (now - touched.last < (+touchCfg.cooldown || 1.5)) return;
  touched.last = now;
  const tooMuch = touched.recent.length >= (+lim.touches || 5);
  const r = pickReaction(tooMuch ? touchCfg.too_much_reaction : touchCfg.zones?.[zone])
            || (!tooMuch && taggedFor(zone, touchKey(zone)).length ? {} : null);
  if (tooMuch) touched.recent = [];
  if (!r) return;
  const need = tooMuch ? 1 : buildNeed(r);
  if (need > 1) {
    const b = buildOf(zone, now);
    b.n += 1; b.at = now; touched.build[zone] = b;
    if (b.n < need) {
      const s = byEnergy(r.soft);
      // its gesture on the first touch only, and never over one still playing
      // (the full reaction she's just had): then it's the face alone
      if (s && typeof s === 'object') react({ ...s, gestures: b.n === 1 && !moves?.busy() ? s.gestures : [] }, '', side);
      return;
    }
    delete touched.build[zone];                // the full one: the next touches build up again
  }
  react(r, tooMuch ? '' : zone, side);
}

// ...and Luna hears about it (livefeed -> touches.py): with touch talk on
// she answers out loud, a moment later, in one short line. Every click
// goes, so "on the head, 3 times" is right; the cooldown is hers. Not from
// the pose studio (?debug=1): a click there is testing a reaction, not
// touching her, so she plays it but doesn't answer it in the chat.
let studio = null;      // the pose studio (studio.js), debug viewer only
let props = null;       // things in her hands (props.js): the morning mug
let outfits = null;     // her clothes, piece by piece (outfits.js); null for a model without separate clothes

function tell(zone) {
  if (params.get('demo') || params.get('debug')) return;
  fetch('touch', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                   body: JSON.stringify({ zone }) }).catch(() => {});
}

if (touchCfg.enabled !== false) {
  const el = renderer.domElement;
  const tip = params.get('debug') ? Object.assign(document.body.appendChild(document.createElement('div')), { id: 'touchtip' }) : null;
  let down = null, hoverTimer = 0;
  el.addEventListener('pointerdown', e => { down = e.button === 0 ? { x: e.clientX, y: e.clientY, t: performance.now() } : null; });
  el.addEventListener('pointerup', e => {
    // a click, not the end of a drag (the debug page turns her by dragging)
    if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 6 || performance.now() - down.t > 600) return;
    down = null;
    const hit = toucher.at(vrm, e.clientX, e.clientY, true);
    if (!hit) return;
    if (studio?.active) { studio.pick(hit.bone); return; }     // posing: a click picks the bone
    tell(touch(hit.zone, hit.side) || hit.zone);
  });
  // over a part of her: a pointing hand, and on the debug page the zone's
  // name. Looked up once the cursor rests (a ray through a skinned model
  // isn't free), not on every move.
  el.addEventListener('pointermove', e => {
    const x = e.clientX, y = e.clientY;
    clearTimeout(hoverTimer);
    hoverTimer = setTimeout(() => {
      const hit = toucher.at(vrm, x, y);
      const table = hit && touchCfg.zones?.[hit.zone];
      const key = reactionKey(table), tagged = hit ? taggedFor(hit.zone, touchKey(hit.zone)).length : 0;
      if (!params.get('debug')) el.style.cursor = key || tagged ? 'pointer' : '';
      if (tip) {
        const need = hit ? buildNeed(pickReaction(touchCfg.zones?.[hit.zone])) : 1;
        const built = need > 1 ? ` · ${buildOf(hit.zone, clock.elapsedTime).n}/${need} (${energyBand()})` : '';
        tip.textContent = !hit ? '' : `${hit.zone} · ${key || (tagged ? `gestures (${moodBand()})` : `nothing set (${mind.label || moodBand()})`)}${built}`;
        tip.style.left = x + 14 + 'px';
        tip.style.top = y + 10 + 'px';
      }
    }, 120);
  });
  el.addEventListener('pointerleave', () => { clearTimeout(hoverTimer); if (tip) tip.textContent = ''; });
}

try {
  vrm = await load(cfg.model);
  moves = createGestures(THREE, vrm, () => view.target ?? orbit.yaw);      // where the camera is, or is heading
  props = createProps({ THREE, GLTFLoader, vrm, fx: vrm.meta?.metaVersion === '0' ? -1 : 1 });
  // not awaited: looking for <model>.outfits.json mustn't hold up her first frame
  createOutfits({ THREE, vrm, url: cfg.model }).then(o => { outfits = o; wireOutfits(o); }).catch(e => { console.error(e); outfits = null; });
  setJiggle(params.has('jiggle') ? params.get('jiggle') : cfg.jiggle ?? 0.3);
  earRange = cfg.vrm?.ear_range ?? (ears.some(e => /catear/i.test(e.node.name)) ? 0.3 : 1);
  fx = vrm.meta?.metaVersion === '0' ? -1 : 1;
  frame();
  say('');
  setLights(cfg.lights);
  // the debug page's frame picker: bust / face / full without reloading (the studio keeps going)
  const setFrame = f => { if (['bust', 'face', 'full'].includes(f)) { framing = f; frame(); } };
  window.portrait = { setFrame, get fan() { return fan?.status(); }, handle, twitch, fakeVoice, blink, doze, mind, gesture, emote, emotes, mouthShut, blush, tears, drool, orbit, get moves() { return moves; }, get vrm() { return vrm; }, get holo() { return holo; },
                      touchAt: (x, y) => toucher.at(vrm, x, y), touch, spank, get props() { return props; }, get outfits() { return outfits; },
                      get lights() { return lights; }, setLights, setJiggle };
  if (cfg.fan?.cast && !params.has('nocast'))
    fan = createFan({ THREE, renderer, scene, cfg: { ...cfg.fan, ...(params.get('fanframe') ? { framing: params.get('fanframe') } : {}) }, place: placeFan });
  if (params.get('debug')) debugPanel();
  buildActs();
  loadClips().then(buildActs);
  if (params.get('demo')) demo(); else connect();
} catch (e) {
  console.error(e);
  say(`couldn't load the model: ${e.message}`, true);
}
animate();
