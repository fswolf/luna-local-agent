// Luna's portrait: the 3D room (portrait.scene "3d"). portrait/room/room.glb is
// made in Blender (portrait/room/room.blend); she stands on its spot_stand node,
// which is moved to the origin, so her framing and the camera work as they do
// without it. The background setting isn't used while the room shows.
//
// Two things in it change on their own:
//   the window   a picture from portrait/room/textures/window/ by the date and
//                time of day (spring_day.png, winter_night.png ... the same
//                naming as seasonal backgrounds, seasonal.js); none fitting
//                keeps the night view baked into room.glb
//   the picture  on the wall: the pictures in portrait/room/img/, stretched to
//                the frame, a new one every PICTURE_MINUTES when there's more
//   decorations  a set from portrait/room/seasonal/ (christmas.glb, halloween.glb ...)
//                by the date, picked like the window; none on other days. Each is
//                made in room.blend (its Decor collection) in the room's own place.
// The lists are read again every few minutes, so a picture dropped into either
// folder turns up without reloading the page.
//
// Never in a hologram, on a fan or see-through (OBS): those get her alone.
//
// The room has a scene and lights of its own, drawn before her each frame (draw()),
// so the hologram and the fan, which draw only her scene, never show it:
// the room's materials and her toon material answer light very differently, so one
// set of lights can't suit both. Its lights are the ones it was always lit by (her
// old studio light, plus its lamp); hers in the room are set in ambient.js.
//
// Her shadow on the floor grounds her in it: a floor that shows only shadow, in her
// scene (stage) just above the floor and the rug, and a light that only casts it
// (it adds no light), high up and a little behind her on the lamp's side, so a short
// shadow falls just in front of her feet and to the left, where it's seen.
// portrait.room_shadow turns it off and portrait.room_shadow_darkness sets how dark it
// is, both live (the room_shadow event, portrait.js).
//
// The camera can end up outside the room (full body from far back, or turned to
// look at her from behind): a wall (with its door) or the ceiling between it and her is left out
// while it's there, so the room opens up like a cutaway instead of blocking the view.

import { seasonalPick } from './seasonal.js';

const PICTURE_MINUTES = 15;
const SHELL_GAP = 0.15;        // metres: a wall the camera is this close to (or in) is left out
const RELIST_MINUTES = 5;   // how often the folders are looked at again

const SHADOW_AT = [0.35, 3.0, -0.9];   // metres from where she stands: high, a little behind her, the lamp's side
const SHADOW_FLOOR = 0.015;            // just above the floor (0) and the rug (1.3 cm)

export function createRoom({ THREE, GLTFLoader, info, stage, shadow = {} }) {
  const loader = new GLTFLoader();
  const group = new THREE.Group();
  group.name = 'room';
  group.visible = false;
  const scene = new THREE.Scene();
  scene.add(group);
  // the room's own light: what it was made and looked at under
  scene.add(new THREE.HemisphereLight(0xf3e6ff, 0x2a1838, 1.35));
  const key = new THREE.DirectionalLight(0xfff4f8, 1.6);
  key.position.set(-0.6, 1.2, 1.4);
  const rim = new THREE.DirectionalLight(0xd070ff, 1.4);
  rim.position.set(0.8, 0.6, -1.2);
  scene.add(key, rim);
  // her shadow (in her scene: stage): a light that only casts it, and a floor that only shows it
  const caster = new THREE.DirectionalLight(0xffffff, 0);
  caster.position.set(...SHADOW_AT);
  caster.castShadow = true;
  caster.shadow.mapSize.set(1024, 1024);
  Object.assign(caster.shadow.camera, { left: -1.2, right: 1.2, top: 1.2, bottom: -1.2, near: 0.1, far: 6 });
  caster.shadow.radius = 8;
  caster.shadow.bias = -0.0005;
  const catcher = new THREE.Mesh(new THREE.PlaneGeometry(6, 6),
                                 new THREE.ShadowMaterial({ depthWrite: false }));
  catcher.rotation.x = -Math.PI / 2;
  catcher.position.y = SHADOW_FLOOR;
  catcher.frustumCulled = false;
  catcher.receiveShadow = true;
  caster.visible = catcher.visible = false;
  // portrait.room_shadow and portrait.room_shadow_darkness: on or off, and how dark
  let shadowOn = true;
  function setShadow({ on, darkness } = {}) {
    if (on !== undefined) shadowOn = !!on;
    if (typeof darkness === 'number') catcher.material.opacity = Math.max(0, Math.min(1, darkness));
  }
  setShadow({ on: shadow.on ?? true, darkness: shadow.darkness ?? 0.35 });
  stage?.add(caster, caster.target, catcher);
  const texLoader = new THREE.TextureLoader();
  let loading = null, glass = null, poster = null, picIndex = -1, picFile = '', windowFile = '', listed = Date.now();
  let wanted = false, ready = false, roomRoot = null, decor = null, decorFile = '', decorLoading = false;
  const shells = [];          // walls, skirting and ceiling: {obj, centre, inward}

  // a picture for a glTF material: glTF's UVs are upside down from three's default
  const texture = url => new Promise(ok => texLoader.load(url, t => {
    t.flipY = false; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; ok(t);
  }, undefined, () => ok(null)));

  function swap(mesh, tex) {
    if (!mesh || !tex) return;
    const m = mesh.material, old = m.map;
    m.map = tex;
    m.color.setRGB(1, 1, 1);                    // the picture as it is, not tinted by the colour room.glb left there
    if (m.emissiveMap) m.emissiveMap = tex;      // the window glows with its own picture
    m.needsUpdate = true;
    if (old && old !== tex && old.userData.ours) old.dispose();
    tex.userData.ours = true;
  }

  async function load() {
    const gltf = await loader.loadAsync(`room/room.glb?v=${info.v || 0}`);
    const root = gltf.scene;
    root.updateMatrixWorld(true);
    const spot = new THREE.Vector3();
    (root.getObjectByName('spot_stand') || root).getWorldPosition(spot);
    root.position.sub(spot.setY(0));              // her feet on the spot, the floor at her feet
    // each wall (and its skirting) and the ceiling: where it is and which way the room is
    root.updateMatrixWorld(true);
    const box = new THREE.Box3(), mid = new THREE.Box3().setFromObject(root).getCenter(new THREE.Vector3());
    root.traverse(o => {
      if (!o.isMesh || !/^(wall_|skirting_|ceiling|door)/.test(o.name)) return;   // the door goes with its wall
      box.setFromObject(o);
      const size = box.getSize(new THREE.Vector3()), centre = box.getCenter(new THREE.Vector3());
      const axis = size.x <= size.y && size.x <= size.z ? 'x' : size.y <= size.z ? 'y' : 'z';   // its thin side
      const inward = new THREE.Vector3();
      inward[axis] = Math.sign(mid[axis] - centre[axis]) || 1;
      shells.push({ obj: o, centre, inward, half: size[axis] / 2 });
    });
    glass = root.getObjectByName('window_glass');
    poster = root.getObjectByName('poster');
    // the lamp: a warm light where its bulb is
    const bulb = root.getObjectByName('lamp_bulb');
    if (bulb) {
      root.updateMatrixWorld(true);
      const at = new THREE.Vector3(); bulb.getWorldPosition(at);
      const lamp = new THREE.PointLight(0xffa860, 1.1, 6, 1.8);   // soft: a bedside lamp, not a floodlight
      lamp.position.copy(at);                    // the room's already moved: this is where the bulb is
      group.add(lamp);
    }
    group.add(root);
    roomRoot = root;
    setInterval(tick, 60 * 1000);
  }

  // the window by the date and time, the picture on the wall in turn; nothing while
  // the room isn't wanted (it picks up the right ones when it's switched back on)
  async function tick() {
    if (!wanted || !ready) return;
    if (Date.now() - listed > RELIST_MINUTES * 60 * 1000) {
      listed = Date.now();
      const cfg = await fetch('config.json' + location.search).then(r => r.json()).catch(() => null);
      if (cfg?.room) Object.assign(info, { windows: cfg.room.windows || [], pictures: cfg.room.pictures || [], decor: cfg.room.decor || [] });
    }
    const at = new URLSearchParams(location.search).get('bgdate');
    const f = seasonalPick(info.windows || [], at ? new Date(at) : new Date());
    if (f && f !== windowFile && glass) {
      windowFile = f;
      const t = await texture(`room/textures/window/${encodeURIComponent(f)}`);
      if (t) swap(glass, t); else windowFile = '';            // try again next minute
    }
    decorate(seasonalPick(info.decor || [], at ? new Date(at) : new Date()));
    const pics = info.pictures || [];
    if (poster && pics.length) {
      const step = Math.floor(Date.now() / (PICTURE_MINUTES * 60 * 1000)) % pics.length;
      if (step !== picIndex || pics[step] !== picFile) {
        picIndex = step; picFile = pics[step];
        const t = await texture(`room/img/${encodeURIComponent(pics[step])}`);
        if (t) swap(poster, t); else picFile = '';
      }
    }
  }

  // the decorations for today ('' for none), in place of the last ones
  async function decorate(f) {
    if (f === decorFile || decorLoading || !roomRoot) return;
    decorLoading = true;
    try {
      const next = f ? (await loader.loadAsync(`room/seasonal/${encodeURIComponent(f)}?v=${info.v || 0}`)).scene : null;
      if (next) { next.position.copy(roomRoot.position); group.add(next); }
      if (decor) {
        group.remove(decor);
        decor.traverse(o => { o.geometry?.dispose(); [].concat(o.material || []).forEach(m => { m.map?.dispose(); m.dispose(); }); });
      }
      decor = next; decorFile = f;
    } catch (e) {
      console.error('room decorations:', f, e);   // tried again next minute
    } finally { decorLoading = false; }
  }

  return {
    // on or off; the first time on loads the room (a second or two). Whether it's
    // drawn is up to the page each frame (shown()): never in a hologram or on a fan.
    async want(on) {
      wanted = !!on;
      if (wanted && !loading) loading = load().then(() => { ready = true; }).catch(e => { console.error('room:', e); loading = null; });
      if (wanted) { await loading; tick(); }
      return wanted && ready;
    },
    get wanted() { return wanted && ready; },
    shown(v) {
      group.visible = !!v && wanted && ready;
      caster.visible = catcher.visible = group.visible && shadowOn && catcher.material.opacity > 0;   // no shadow pass when it's off
    },
    shadow: setShadow,
    // draw the room (clearing the frame); she's drawn after it without a clear, so its
    // depth still hides her behind what's in front of her. false when it isn't showing.
    draw(renderer, camera) {
      if (!group.visible) return false;
      renderer.render(scene, camera);
      return true;
    },
    // each frame while it shows: leave out what's between the camera and the room
    update(camera) {
      if (!group.visible) return;
      const at = camera.getWorldPosition(new THREE.Vector3());
      // shown only while the camera is well inside the room: never from inside the wall's own
      // thickness (where it fills the whole view) or just behind it
      for (const s of shells) s.obj.visible = at.clone().sub(s.centre).dot(s.inward) > s.half + SHELL_GAP;
    },
    group,
  };
}
