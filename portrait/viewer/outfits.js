// Her clothes, piece by piece (VRM models whose clothes are their own parts).
//
// A VRoid export keeps each piece of clothing as its own part of the body
// mesh, with a material named like N00_010_01_Onepiece_00_CLOTH_02. three.js
// makes each of those its own object, so a piece comes off by hiding it, and
// the body underneath is whole. Nothing is reloaded or swapped.
//
// Which piece is which (top, tie, bottoms...) is guessed from where it sits
// on her: the numbers after CLOTH change from one export to the next, the
// shape doesn't. A model can name its pieces itself in <model>.outfits.json
// next to it, {"pieces": {"CLOTH_02": "top"}} (part of the material name ->
// label), for anything the guess gets wrong. A part named there is clothing
// whatever its material is called, so a model that isn't VRoid's, with
// materials like "Jacket" and "Skirt", works from that file alone.
//
//   pieces()          [{ id, label, called, on, under, shown }]  shown: on and not under something
//   set(id, on)       one piece on or off (by id or label)
//   wear(name)        'dressed' (everything on), 'underwear' (everything but
//                     the underwear off) or 'bare' (everything off)
//   state()           'dressed', 'underwear', 'bare' or 'partly'
//   onChange(fn)      called after any change, with state()
//   owns(object)      is this mesh part of a piece of clothing (the bum blush skips those)
//   sets()            the underwear sets: the model's own first, then outfits.json "sets"
//   wearSet(name, colours)  put one on (its pictures on those pieces); wearing: which one is on.
//                     colours: { bra: 'ocean' }, the pieces in another set's pictures
//   setShows()        whether a change of set would be seen (portrait.js changeSet)
//   outfits()         the whole outfits: the everyday one first, then outfits.json "outfits"
//   wearOutfit(name, {off})  change into one (outfit: which one is on), dressed in it but for
//                     the labels in off (her nightgown with nothing under it); onOutfit(fn) after a change
//   outfitPieces()    {outfit: [labels]}: each outfit's own pieces (not underwear or kept ones)
//   outfitTame(name)  whether it can be worn in tame mode (streaming with lewd off)
//
// Underwear is a piece labelled bra, panties, boxers, briefs or undershirt
// (UNDER), or any label the file lists itself: {"underwear": ["loincloth"]}.
// <model>.outfits.json names the pieces: a VRoid export paints underwear on the skin, so a model only has
// these when they were made as parts of their own). A model without them
// works as it always did: 'underwear' takes every piece off, and so does 'bare'.
//
// "called" and "pronouns" there are how the clothes are talked about (life/clothes_lang.py):
// {"called": {"top": ["dress", "sundress"]}, "pronouns": "she/her"}. The label stays "top" here.
//
// Underwear under clothes is hidden while they're on: it sits a hair off the
// skin and pokes through the shorts here and there. It shows the moment what
// covers it comes off. What covers what is outfits.json "covers", by label:
// the bra and undershirt under the top, the rest under the bottoms, unless the file says otherwise (a
// skirt you can see up: "covers": {"top": ["bra"]}; none: "covers": {}).
// Hidden that way it's still on: pieces(), state() and the rest say so.
//
// Whole outfits: one model can carry more than one change of clothes (her
// everyday clothes and a nightgown), each its own pieces. outfits.json names
// the extra ones, by label: {"outfits": {"nightgown": {"pieces": ["nightgown"],
// "tame": false}}} (or just {"nightgown": ["nightgown"]}). Every other piece
// that isn't underwear or kept is the everyday outfit, "default_outfit" in the
// file ("clothes" when it doesn't say). Underwear and kept pieces go with every
// outfit. Only the outfit she's in counts: the others' pieces are off and
// hidden, and pieces(), set(), wear() and state() don't see them, so "dressed"
// means dressed in the outfit she has on. "tame": false: not worn on a stream
// with lewd off (a sheer nightgown); tame mode puts the everyday one back on.

// Material names that are clothing. Skin, face, eyes and hair never are.
const CLOTHING = /(_CLOTH|Tops?_|Bottoms?_|Onepiece|Shoes_|Socks_|Accessory_)/i;
// ...and cat ears, a tail, horns or wings are part of her, even when VRoid files them as accessories.
// Those by their capital (CatEar, Tail): "ear" in any case was in "underwear" too.
const NOT = /_SKIN|_FACE|_EYE|_HAIR/i, HERS = /Ear|Tail|Horn|Wing/;
const base = n => String(n || '').replace(/\s*\(Instance\)$/, '');
// a piece that's underwear, by its label ("bra", "boxers", "bra 2")
export const UNDER = /^(?:bra|panties|boxers|briefs|undershirt)(?: \d+)?$/;

export async function createOutfits({ THREE, vrm, url = '' }) {
  // The model's own names (<model>.outfits.json), read first: a part it names
  // is clothing whatever its material is called, so a model that isn't
  // VRoid's ("Jacket", "Skirt_mat") works too, not only VRoid's _CLOTH names.
  let named = {}, file = {};
  if (url) {
    try {
      const r = await fetch(url.replace(/\.vrm$/i, '') + '.outfits.json', { cache: 'no-store' });
      if (r.ok) file = (await r.json()) || {};
      if (!file || typeof file !== 'object' || Array.isArray(file)) file = {};
      named = file.pieces || {};
      if (!named || typeof named !== 'object' || Array.isArray(named)) named = {};
    } catch (e) { named = {}; file = {}; /* no file, or not JSON: the guesses stand */ }
  }
  // a part as a whole word of the name: "Bra" is in "Underwear_Bra_CLOTH",
  // not in "Hair_Braid" or "Cobra"; "CLOTH_02" is in "..._CLOTH_02 (Instance)"
  const esc = x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const parts = Object.entries(named).filter(([part]) => part)
    .map(([part, label]) => [new RegExp(`(?<![A-Za-z])${esc(part)}(?![a-z0-9])`), label]);
  const namedAs = name => parts.find(([re]) => re.test(name));
  const groups = new Map();                       // id -> { id, label, objects: [], tris }
  vrm.scene.traverse(o => {
    if (!o.isMesh) return;
    const name = base([].concat(o.material)[0]?.name);
    if (!namedAs(name) && (!CLOTHING.test(name) || NOT.test(name) || HERS.test(name))) return;
    const tris = o.geometry.index ? o.geometry.index.count / 3 : (o.geometry.attributes.position?.count || 0) / 3;
    if (!groups.has(name)) groups.set(name, { id: name, label: '', objects: [], tris: 0, on: false });
    const g = groups.get(name);
    g.objects.push(o);
    g.tris += tris;
    g.on = g.on || o.visible !== false;
  });
  // VRoid leaves an empty two-triangle placeholder in every outfit: not a piece
  for (const [id, g] of groups) if (g.tris <= 4) groups.delete(id);
  // seams that don't meet (see closeSeams): pulled shut, once, on every piece
  for (const g of groups.values()) for (const o of g.objects) {
    try { closeSeams(o.geometry); } catch (e) { console.warn('seams:', g.id, e); }
  }

  guessLabels(THREE, vrm, [...groups.values()]);

  // the model's own names win over the guess
  for (const g of groups.values()) {
    const hit = namedAs(g.id);
    if (hit) g.label = String(hit[1]);
  }

  // two pieces guessed the same ("top", "top"): number them so both show
  const seen = {};
  for (const g of groups.values()) seen[g.label] = (seen[g.label] || 0) + 1;
  const count = {};
  for (const g of groups.values())
    if (seen[g.label] > 1) g.label = `${g.label} ${(count[g.label] = (count[g.label] || 0) + 1)}`;

  const listeners = [];
  const kind = label => String(label).replace(/ \d+$/, '');
  const isOn = g => g.on;                         // on her, even when hidden under something
  const alsoUnder = new Set((Array.isArray(file.underwear) ? file.underwear : []).map(String));
  const isUnder = g => UNDER.test(g.label) || alsoUnder.has(kind(g.label));
  // what covers what ("covers" in outfits.json), by label without its number
  let covers = file.covers;
  if (!covers || typeof covers !== 'object' || Array.isArray(covers)) covers = { top: ['bra', 'undershirt'], bottoms: ['panties', 'boxers', 'briefs'] };
  // pieces that stay on through "underwear" and "bare" ("keep" in outfits.json,
  // by label): only taken off by name. Sora's socks: under them the feet aren't
  // finished (Ryan 2026-12-15). They don't count toward dressed / bare either.
  const keep = new Set([].concat(Array.isArray(file.keep) ? file.keep : []).map(String));
  const kept = g => keep.has(kind(g.label));
  // whole outfits ("outfits" in outfits.json): which one each piece belongs to
  // a name the harness can keep and send back ("Day Clothes" came back lowercased and matched nothing)
  const defaultOutfit = /^[a-z0-9][a-z0-9_-]{0,23}$/.test(String(file.default_outfit || '')) ? String(file.default_outfit) : 'clothes';
  const outfitDefs = {};                         // name -> { pieces: Set(labels), tame }
  for (const [name, def] of Object.entries(file.outfits && typeof file.outfits === 'object' ? file.outfits : {})) {
    if (!/^[a-z0-9][a-z0-9_-]{0,23}$/.test(name) || name === defaultOutfit) continue;
    const list = Array.isArray(def) ? def : def && typeof def === 'object' && Array.isArray(def.pieces) ? def.pieces : [];
    const labels = new Set(list.map(String));
    // one the model has no pieces for isn't one she can wear
    if (![...groups.values()].some(g => !isUnder(g) && !kept(g) && labels.has(kind(g.label)))) continue;
    outfitDefs[name] = { pieces: labels, tame: !(def && def.tame === false) };
  }
  const outfitOf = g => {
    if (isUnder(g) || kept(g)) return '';        // goes with every outfit
    for (const [name, d] of Object.entries(outfitDefs)) if (d.pieces.has(kind(g.label))) return name;
    return defaultOutfit;
  };
  let outfit = defaultOutfit;
  const outfitListeners = [];
  const active = g => { const o = outfitOf(g); return !o || o === outfit; };
  const live = () => [...groups.values()].filter(active);
  for (const g of groups.values()) if (!active(g)) g.on = false;   // she starts in her everyday clothes
  const coveredBy = Object.entries(covers).flatMap(([over, unders]) =>
    [].concat(unders || []).map(under => [String(over), String(under)]));
  const covered = g => isUnder(g) && coveredBy.some(([over, under]) => under === kind(g.label)
    && [...groups.values()].some(x => x !== g && x.on && kind(x.label) === over));
  // each piece shown as it is: on, and not under something
  function show() {
    for (const g of groups.values()) {
      const vis = g.on && active(g) && !covered(g);
      for (const o of g.objects) if (o.visible !== vis) o.visible = vis;
    }
  }
  function state() {
    const all = live().filter(g => !kept(g)), under = all.filter(isUnder);
    if (!all.length || all.every(isOn)) return 'dressed';
    if (all.every(g => !isOn(g))) return under.length ? 'bare' : 'underwear';
    if (under.length && under.every(isOn) && all.every(g => isUnder(g) || !isOn(g))) return 'underwear';
    return 'partly';
  }
  const changed = () => { const s = state(); for (const fn of listeners) { try { fn(s); } catch (e) { console.error(e); } } };

  // listeners hear about real changes only: tame mode re-sends "dressed" with
  // every mood update, and that shouldn't post anything
  // id, a label, or a numbered label's name: "top" is "top 1" and "top 2" both
  function set(id, on) {
    // only the outfit she's in: the nightgown doesn't go on over her everyday clothes
    let gs = groups.has(id) && active(groups.get(id)) ? [groups.get(id)] : live().filter(x => x.label === id);
    if (!gs.length) gs = live().filter(x => x.label.startsWith(id + ' ') && /^\d+$/.test(x.label.slice(id.length + 1)));
    if (!gs.length) return false;
    let any = false;
    for (const g of gs) if (g.on !== !!on) { g.on = !!on; any = true; }
    show();
    if (any) changed();
    return true;
  }
  function wear(name) {
    if (!['dressed', 'underwear', 'bare'].includes(name)) return false;
    let any = false;
    for (const g of groups.values()) {
      const on = active(g) && (name === 'dressed' || (name === 'underwear' && isUnder(g)) || (kept(g) && g.on));
      if (g.on !== on) { g.on = on; any = true; }
    }
    show();
    if (any) changed();
    return true;
  }
  // what a piece is called on this model (outfits.json "called": {"top": ["dress"]}), for the studio's list
  const calledFor = g => String([].concat((file.called || {})[kind(g.label)] || [])[0] || '');
  const pieces = () => live().map(g => ({ id: g.id, label: g.label, called: calledFor(g), on: isOn(g), under: isUnder(g), shown: isOn(g) && !covered(g) }));

  // -- sets: the same pieces in other textures (outfits.json "sets") ----------
  // {"sets": {"mint": {"bra": "sets/mint-bra.png", "panties": "sets/mint-panties.png"}},
  //  "default_name": "white"}: by piece label, a picture next to the model. The
  // model's own textures are the default set. Only the picture changes: the
  // pieces stay where they are, on or off.
  const SAFE = /^[A-Za-z0-9][A-Za-z0-9_./-]*\.(png|jpe?g|webp)$/i;
  const dir = url.replace(/[^/]*$/, '');
  const defaultName = String(file.default_name || 'default');
  const sets = {};
  for (const [name, parts] of Object.entries(file.sets || {})) {
    if (!/^[a-z0-9][a-z0-9_-]{0,23}$/.test(name) || name === defaultName || !parts || typeof parts !== 'object') continue;
    const ok = Object.entries(parts).filter(([, f]) => typeof f === 'string' && SAFE.test(f) && !f.includes('..'));
    if (ok.length) sets[name] = Object.fromEntries(ok);
  }
  const originals = new Map();                     // material -> { map, shade }, the model's own
  const textures = new Map();                      // file -> Promise<Texture>
  const setListeners = [];
  let wearing = defaultName, colours = {}, asked = 0;
  const materialsOf = label => [...groups.values()].filter(g => kind(g.label) === label)
    .flatMap(g => g.objects.flatMap(o => [].concat(o.material)));
  const load = f => {
    if (!textures.has(f))   // a failed load is forgotten, so picking the set again tries again
      textures.set(f, new THREE.TextureLoader().loadAsync(dir + f).catch(e => { textures.delete(f); throw e; }));
    return textures.get(f);
  };
  async function wearSet(name, own = {}) {
    name = String(name || defaultName);
    if (name !== defaultName && !sets[name]) return false;
    const mine = ++asked;                          // a quicker pick after this one wins
    own = Object.fromEntries(Object.entries(own || {}).filter(([, s]) => s !== name && (s === defaultName || sets[s])));
    const pick = { ...(sets[name] || {}) };
    for (const [label, s] of Object.entries(own)) pick[label] = sets[s]?.[label];
    const labels = new Set(Object.values(sets).flatMap(p => Object.keys(p)));
    const want = [];
    for (const label of labels) for (const m of materialsOf(label)) {
      if (!m || !m.map) continue;
      if (!originals.has(m)) originals.set(m, { map: m.map, shade: m.shadeMultiplyTexture });
      want.push([m, pick[label] ? load(pick[label]) : null]);
    }
    let pics;
    try { pics = await Promise.all(want.map(([, p]) => p)); }
    catch (e) { console.error('outfit set', name, e); return false; }
    if (mine !== asked) return false;
    want.forEach(([m], i) => {
      const own = originals.get(m), t = pics[i];
      if (t) {                                     // as the model's own was read: VRM textures aren't flipped
        t.flipY = own.map.flipY; t.colorSpace = own.map.colorSpace;
        t.wrapS = own.map.wrapS; t.wrapT = own.map.wrapT; t.needsUpdate = true;
      }
      m.map = t || own.map;
      if ('shadeMultiplyTexture' in m && own.shade) m.shadeMultiplyTexture = t || own.shade;
      m.needsUpdate = true;
    });
    wearing = name; colours = own;
    // the other sets' pictures leave the GPU (2048² each); picked again, they go back up
    const inUse = new Set(pics.filter(Boolean));
    for (const p of textures.values()) p.then(t => { if (!inUse.has(t) && mine === asked) t.dispose(); }, () => {});
    for (const fn of setListeners) { try { fn(name); } catch (e) { console.error(e); } }
    return true;
  }
  const setNames = () => [defaultName, ...Object.keys(sets)];
  // would changing sets show: a piece some set has pictures for is on her and not under anything
  function setShows() {
    const labels = new Set(Object.values(sets).flatMap(p => Object.keys(p)));
    return [...groups.values()].some(g => isOn(g) && !covered(g) && (labels.has(g.label) || labels.has(kind(g.label))));
  }

  // -- whole outfits: changing into one is getting dressed in it ------------
  // its pieces and the underwear on, the other outfits' pieces off; kept
  // pieces (socks) stay as they were. off: labels left off of it (her free
  // time's look: the nightgown with nothing under, or just her underwear).
  // exact: off is all that's off, kept pieces too (portrait.js changeLook)
  function wearOutfit(name, opts = {}) {
    name = String(name || defaultOutfit);
    if (name !== defaultOutfit && !outfitDefs[name]) return false;
    const leave = new Set([].concat(opts?.off || []).map(String));
    let any = name !== outfit;
    outfit = name;
    for (const g of groups.values()) {
      const on = active(g) && (kept(g) && !opts?.exact ? g.on : !(leave.has(g.label) || leave.has(kind(g.label))));
      if (g.on !== on) { g.on = on; any = true; }
    }
    show();
    if (any) {
      for (const fn of outfitListeners) { try { fn(name); } catch (e) { console.error(e); } }
      changed();
    }
    return true;
  }
  const outfitNames = () => [defaultOutfit, ...Object.keys(outfitDefs)];
  const outfitTame = name => name === defaultOutfit || !!outfitDefs[name]?.tame;
  const outfitPieces = () => Object.fromEntries(outfitNames().map(n =>
    [n, [...new Set([...groups.values()].filter(g => outfitOf(g) === n).map(g => kind(g.label)))]]));

  show();                                          // dressed at the start: nothing poking through
  const clothing = new Set([...groups.values()].flatMap(g => g.objects));
  return { pieces, set, wear, state, onChange: fn => listeners.push(fn), get has() { return groups.size > 0; },
           owns: o => clothing.has(o),
           sets: setNames, wearSet, setShows, get wearing() { return wearing; }, get colours() { return { ...colours }; }, defaultSet: defaultName,
           onSet: fn => setListeners.push(fn),
           outfits: outfitNames, wearOutfit, outfitTame, outfitPieces, get outfit() { return outfit; }, defaultOutfit,
           onOutfit: fn => outfitListeners.push(fn) };
}

// A piece's seams, closed. Some exports leave a piece's UV seams (down the
// side of a sock, round its sole and heel) as two rows of vertices a fraction
// of a millimetre apart instead of one: the skin shows through the crack as a
// thin light line. Every edge that only one triangle uses is a seam or an
// opening; an end of one within TOL of another such end it isn't joined to is
// its other half. Each such set of vertices gets one position, one normal and
// the same skinning (so posing doesn't pull them apart again), and the same
// shape-key offsets. Openings (a sock's top) have no other half, so stay open.
const SEAM_TOL = 0.0015;      // metres: well under any real gap between pieces
export function closeSeams(geo) {
  const pos = geo?.attributes?.position, index = geo?.index?.array;
  if (!pos || !index) return 0;
  const n = pos.count, edges = new Map(), key = (a, b) => (a < b ? a * n + b : b * n + a);
  for (let t = 0; t < index.length; t += 3)
    for (const [a, b] of [[index[t], index[t + 1]], [index[t + 1], index[t + 2]], [index[t + 2], index[t]]]) {
      const k = key(a, b); edges.set(k, (edges.get(k) || 0) + 1);
    }
  const open = new Set();
  for (const [k, c] of edges) if (c === 1) { open.add(Math.floor(k / n)); open.add(k % n); }
  // the open ends, in a grid of TOL-sized cells: only neighbours are compared
  const cell = i => [pos.getX(i), pos.getY(i), pos.getZ(i)].map(v => Math.floor(v / SEAM_TOL));
  const grid = new Map();
  for (const i of open) { const c = cell(i).join(); if (!grid.has(c)) grid.set(c, []); grid.get(c).push(i); }
  const up = new Map(open.size ? [...open].map(i => [i, i]) : []);
  const root = i => { while (up.get(i) !== i) i = up.get(i); return i; };
  const d2 = (i, j) => (pos.getX(i) - pos.getX(j)) ** 2 + (pos.getY(i) - pos.getY(j)) ** 2 + (pos.getZ(i) - pos.getZ(j)) ** 2;
  for (const i of open) {
    const [x, y, z] = cell(i);
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++)
      for (const j of grid.get([x + dx, y + dy, z + dz].join()) || [])
        if (j > i && !edges.has(key(i, j)) && d2(i, j) < SEAM_TOL * SEAM_TOL) up.set(root(j), root(i));
  }
  const sets = new Map();
  for (const i of open) { const r = root(i); if (!sets.has(r)) sets.set(r, []); sets.get(r).push(i); }
  const nor = geo.attributes.normal, si = geo.attributes.skinIndex, sw = geo.attributes.skinWeight;
  const morphs = [...(geo.morphAttributes.position || []), ...(geo.morphAttributes.normal || [])];
  const mean = (attr, set) => [0, 1, 2].map(c => set.reduce((s, i) => s + attr.getComponent(i, c), 0) / set.length);
  let closed = 0;
  for (const set of sets.values()) {
    if (set.length < 2) continue;
    const p = mean(pos, set), nm = nor ? mean(nor, set) : null, len = nm ? Math.hypot(...nm) || 1 : 1;
    const ms = morphs.map(m => mean(m, set));
    for (const i of set) {
      pos.setXYZ(i, ...p);
      if (nm) nor.setXYZ(i, nm[0] / len, nm[1] / len, nm[2] / len);
      morphs.forEach((m, k) => m.setXYZ(i, ...ms[k]));
      if (si && sw && i !== set[0]) {
        si.setXYZW(i, si.getX(set[0]), si.getY(set[0]), si.getZ(set[0]), si.getW(set[0]));
        sw.setXYZW(i, sw.getX(set[0]), sw.getY(set[0]), sw.getZ(set[0]), sw.getW(set[0]));
      }
    }
    closed += set.length;
  }
  if (closed) {
    for (const a of [pos, nor, si, sw, ...morphs]) if (a) a.needsUpdate = true;
    geo.computeBoundingSphere();
  }
  return closed;
}

// Where each piece sits on her, from its vertices in the rest pose: a piece
// much narrower than the rest, up at the collar, is a tie (lower down, a
// ribbon); above the hips a top, around and below them bottoms, at the feet
// shoes. Heights are taken against her own hips and feet,
// so it doesn't matter how tall the model is.
function guessLabels(THREE, vrm, list) {
  const h = vrm.humanoid;
  const y = name => { const n = h?.getNormalizedBoneNode?.(name); if (!n) return null; const v = new THREE.Vector3(); n.getWorldPosition(v); return v.y; };
  const hips = y('hips') ?? 0.9, feet = Math.min(y('leftFoot') ?? 0.08, y('rightFoot') ?? 0.08), chest = y('upperChest') ?? y('chest') ?? hips + 0.3;
  const v = new THREE.Vector3();
  const seen = [];
  for (const g of list) {
    let sy = 0, n = 0, minX = Infinity, maxX = -Infinity;
    for (const o of g.objects) {
      const pos = o.geometry.attributes.position;
      if (!pos) continue;
      o.updateWorldMatrix(true, false);
      const step = Math.max(1, Math.floor(pos.count / 2000));     // a sample is plenty
      for (let i = 0; i < pos.count; i += step) {
        v.fromBufferAttribute(pos, i).applyMatrix4(o.matrixWorld);
        sy += v.y; n++;
        if (v.x < minX) minX = v.x;
        if (v.x > maxX) maxX = v.x;
      }
    }
    seen.push({ g, cy: n ? sy / n : hips, width: maxX - minX });
  }
  // narrow next to the rest: a tie (with its collar) is about half a top's width
  const widest = Math.max(0.01, ...seen.map(s => s.width));
  for (const { g, cy, width } of seen) {
    if (cy < feet + 0.12) g.label = 'shoes';
    else if (width < 0.6 * widest && cy > hips + 0.1) g.label = cy > chest - 0.05 ? 'tie' : 'ribbon';
    else if (cy >= hips + 0.05) g.label = 'top';
    else if (cy > feet + 0.35) g.label = 'bottoms';
    else g.label = 'socks';
  }
}
