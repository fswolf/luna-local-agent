// Luna's portrait: the control panel (?debug=1), its light tour and its Cards tab (cards.js).
// Test buttons for her states, gestures, moods, face layers and lights, the
// model and view switches, and the bone list.
//
// Split out of portrait.js; it reaches back for what it needs through ctx.

import { FAILED as GESTURE_FAILED, NAMES as GESTURE_NAMES, GESTURES } from './gestures.js';
import { blush, tears } from './face_layers.js';
import { THREE } from './vendor/luna-three.js';
import { cardsPage } from './cards.js';

// What this borrows from portrait.js, read live (see bindDebugPanel there).
let ctx = null;
export function bindDebugPanel(c) { ctx = c; }

// The debug panel's "light tour": every way her light strips react, one
// after another, with a caption saying what you're looking at. Press again to stop.
let tourRun = 0, tourWas = null;
async function lightTour(toggle) {
  const run = ++tourRun;
  const cap = document.getElementById('lighttour') || Object.assign(document.body.appendChild(document.createElement('div')), { id: 'lighttour' });
  Object.assign(cap.style, { position: 'fixed', left: '50%', bottom: '18px', transform: 'translateX(-50%)', zIndex: 50,
    background: 'rgba(20,10,30,0.85)', color: '#ffd6ef', padding: '8px 14px', borderRadius: '8px', font: '14px sans-serif', pointerEvents: 'none' });
  const running = !!cap.dataset.on;
  if (!running) tourWas = { on: !!ctx.lights?.enabled, e: ctx.mind.energy, w: ctx.mind.warmth, label: ctx.mind.label, row: ctx.mind.row,
                            lewd: ctx.mind.lewd, tags: ctx.mind.tags };
  const was = tourWas;
  const done = () => { cap.remove(); ctx.handle({ t: 'stage', status: 'Idle' }); ctx.throbAt = -99;
    ctx.handle({ t: 'mood', energy: was.e, warmth: was.w, label: was.label, row: was.row, lewd: was.lewd, tags: was.tags });
    if (!was.on && ctx.lights?.enabled) toggle(); };
  if (running) { tourRun++; done(); return; }                        // pressed while running: stop
  cap.dataset.on = '1';
  if (!ctx.lights?.enabled) toggle();
  const wait = s => new Promise(ok => setTimeout(ok, s * 1000));
  const step = async (text, s, fn) => { if (run !== tourRun) throw 0; cap.textContent = text; fn?.(); await wait(s); };
  const mood = (energy, warmth, lewd = false) => ctx.handle({ t: 'mood', energy, warmth, lewd, label: '',
    arousal: lewd ? 0.9 : 0, arousal_band: lewd ? 'very aroused' : '', tags: lewd ? ['very aroused', 'aroused', 'slightly aroused'] : [] });
  try {
    await step('light tour · at rest: dark', 2.5, () => { mood(0, 0.2); ctx.handle({ t: 'stage', status: 'Idle' }); });
    await step('listening: the ears glow', 3, () => ctx.handle({ t: 'stage', status: 'Listening...' }));
    await step('thinking: a sweep runs down the body', 4.5, () => ctx.handle({ t: 'stage', status: 'Thinking...' }));
    await step('talking: they pulse with the voice', 3.5, () => { ctx.handle({ t: 'stage', status: 'Speaking...' }); ctx.fakeVoice(3.2); });
    await step('back to idle: dark again', 2, () => ctx.handle({ t: 'stage', status: 'Idle' }));
    for (const z of ['head', 'chest', 'arms', 'tummy', 'legs', 'tail'])
      await step(`a touch lights that part: ${z}`, 1.3, () => ctx.lights?.touched(z));
    await step('a tool failed: flicker', 2, () => ctx.lights?.failed());
    for (const [name, e, w, row] of [['sad: blue', -0.8, -0.1], ['mad: red', 0.2, -0.9], ['tired: violet', -0.8, 0.5], ['aroused: hot pink', 0.3, 0.9, true]])
      await step(`the mood picks the colour · ${name}`, 3, () => { mood(e, w, row); ctx.handle({ t: 'stage', status: 'Speaking...' }); ctx.fakeVoice(2.6); });
    await step('a lewd gesture: the throb builds, peaks, fades', 10.5, () => { ctx.handle({ t: 'stage', status: 'Idle' }); mood(0.3, 0.9, true); ctx.throbAt = ctx.clock.elapsedTime; });
    await step('end of the tour', 1.5);
  } catch (_) { return; }
  if (run === tourRun) done();
}

export function debugPanel() {
  const putDown = () => { for (const n of ctx.props?.names?.() || []) if (ctx.props.held(n)) ctx.handle({ t: 'prop', name: n, on: false }); };
  const buttons = {
    'light tour': () => lightTour(buttons['lights on/off']),
    'lights on/off': () => { const on = !(ctx.lights?.enabled ?? ctx.lightsCfg(ctx.cfg.lights || {}).enabled);
                             ctx.params.delete('lights'); ctx.setLights({ ...(ctx.cfg.lights || {}), enabled: on }); },
    throb: () => { if (!ctx.lights?.enabled) buttons['lights on/off'](); ctx.throbAt = ctx.clock.elapsedTime; },
    flicker: () => ctx.lights?.failed(),
    blink: () => { ctx.blink.next = 0; },
    twitch: () => ctx.twitch(0, 1),
    'left ear': () => ctx.twitch(1, 1),
    // a real turn has Luna put down what's in her hands (the book, the plushie: life/reading.py
    // and the others); these test buttons don't reach her, so they do it here
    talk: () => { putDown(); ctx.handle({ t: 'stage', status: 'Speaking...' }); ctx.fakeVoice(); },
    listen: () => { putDown(); ctx.handle({ t: 'stage', status: 'Listening...' }); },
    think: () => { putDown(); ctx.handle({ t: 'stage', status: 'Thinking...' }); },
    idle: () => ctx.handle({ t: 'stage', status: 'Idle' }),
    'you: left': () => ctx.handle({ t: 'gaze', x: -0.8, y: -0.1 }),
    'you: right': () => ctx.handle({ t: 'gaze', x: 0.8, y: -0.1 }),
    'you: ahead': () => ctx.handle({ t: 'gaze', none: true }),
    glitch: () => ctx.holo?.glitch(1),
    fluster: () => { blush.fluster = 1; },
    'tears on/off': () => { tears.test = tears.test ? null : 1; },
    'wag tail': () => { ctx.moves.wag(1); setTimeout(() => ctx.moves.wag(0), 3000); },
    'holo on/off': () => ctx.setHolo(!(ctx.holo && ctx.holo.isOn())),
    hearts: () => { ctx.emoteLast = -99; ctx.emote('hearts'); },
    'sweat drop': () => { ctx.emoteLast = -99; ctx.emote('sweat'); },
    anger: () => { ctx.emoteLast = -99; ctx.emote('anger'); },
    question: () => { ctx.emoteLast = -99; ctx.emote('question'); },
  };
  const tune = document.getElementById('dtune');
  if (tune) {
    const row = document.createElement('label');
    row.style.display = 'block';
    row.textContent = 'mouth closed ';
    const r = document.createElement('input');
    Object.assign(r, { type: 'range', min: 0, max: 1, step: 0.05, value: ctx.mouthShut.amount });
    const out = document.createElement('span');
    out.textContent = ` ${ctx.mouthShut.amount}`;
    r.oninput = () => { ctx.mouthShut.amount = +r.value; out.textContent = ` ${r.value}  ("vrm": {"mouth_close": ${r.value}} in luna.json)`; };
    row.append(r, out);
    tune.appendChild(row);
    const row2 = document.createElement('label');
    row2.style.display = 'block';
    row2.textContent = 'blush ';
    const r2 = document.createElement('input');
    Object.assign(r2, { type: 'range', min: -0.05, max: 1, step: 0.05, value: -0.05, title: 'left end: automatic' });
    const out2 = document.createElement('span');
    out2.textContent = ' auto';
    r2.oninput = () => { blush.test = +r2.value < 0 ? null : +r2.value; out2.textContent = blush.test == null ? ' auto' : ` ${r2.value}`; };
    row2.append(r2, out2);
    row.after(row2);
    // her lights from the room behind her (ambient.js): a preview; portrait.match_light keeps it
    const row3 = document.createElement('label');
    row3.style.display = 'block';
    row3.textContent = 'light from the room ';
    row3.title = 'how much the light strips take on the colours of the background picture (portrait.match_light saves it)';
    const r3 = document.createElement('input');
    Object.assign(r3, { type: 'range', min: 0, max: 1, step: 0.05, value: ctx.ambient?.amount ?? 0.6 });
    const out3 = document.createElement('span');
    out3.textContent = ` ${r3.value}`;
    r3.oninput = () => { ctx.ambient?.set(+r3.value); out3.textContent = ` ${r3.value}`; };
    row3.append(r3, out3);
    row2.after(row3);
  }
  // a button for every gesture file, labelled by its file name (blow_kiss.js -> "blow kiss"),
  // with a hover line saying what it is: about, touch zones, moods, and
  // 🔥 lewd, 🔒 private (never from stream chat), 🧍 full body only, ⛓ a chain of others
  const tips = {};
  for (const n of GESTURE_NAMES) {
    if (n.endsWith('_left')) continue;
    const label = n.replace(/_/g, ' '), g = GESTURES[n] || {};
    // one that takes clothes off (tie_off...) puts them back first, so it can be tried again and again
    buttons[label] = () => {
      if (g.clothes && ctx.outfits?.has && !ctx.moves?.playing().includes(n))
        for (const e of [].concat(g.clothes)) for (const p of [].concat(e.off || [])) ctx.outfits.set(p, true);
      ctx.gesture(n, false, 1, true);       // asked for by name: a lewd one plays whatever her mood
    };
    tips[label] = [`${n}.js` + (g.lewd ? ' 🔥' : '') + (g.private ? ' 🔒' : '') + (g.full ? ' 🧍' : '') + (g.chain ? ` ⛓ ${g.chain.join(' → ')}` : ''),
                   g.about, g.offer && `offered in: ${[].concat(g.offer).join(', ')}`,
                   g.idle && `idle: ${g.idle === true ? 'any mood' : [].concat(g.idle).join(', ')}`,
                   g.touch && `touch: ${g.touch.join(', ')}` + (g.moods ? ` (in ${g.moods.join(', ')})` : '')].filter(Boolean).join('\n');
  }
  // Five tabs: Model, Mood, Moves, Effects, Cards. The old "try" list on the
  // Model tab stays for live2d and the line face (they fill #dbuttons themselves).
  for (const id of ['dmood', 'dmoves', 'dfx']) document.querySelector(`#dtabs button[data-tab="${id}"]`).hidden = false;
  document.getElementById('dtryh').hidden = true;
  const moodBox = document.getElementById('dmoodbox'), movesBox = document.getElementById('dmovesbox'), fxBox = document.getElementById('dfxbox');
  const heading = (box, text) => box.appendChild(Object.assign(document.createElement('h4'), { textContent: text }));
  const row = (box, labels) => {
    const r = box.appendChild(document.createElement('div'));
    for (const label of labels) {
      if (!buttons[label]) continue;
      const b = r.appendChild(document.createElement('button'));
      b.textContent = label;
      if (tips[label]) b.title = tips[label];
      b.onclick = buttons[label];
    }
    return r;
  };
  const special = new Set(['idle', 'listen', 'talk', 'think', 'blink', 'fluster', 'tears on/off', 'you: ahead', 'you: left', 'you: right',
    'left ear', 'twitch', 'wag tail', 'glitch', 'holo on/off', 'flicker', 'light tour', 'lights on/off', 'throb',
    'anger', 'hearts', 'question', 'sweat drop']);
  const gestureLabels = Object.keys(buttons).filter(l => !special.has(l)).sort((x, y) => x.localeCompare(y));

  // ---- Mood: the portrait state, the mood grid, arousal, face extras, idles
  heading(moodBox, 'portrait state');
  row(moodBox, ['idle', 'listen', 'talk', 'think']);
  heading(moodBox, 'mood');
  const moods = Array.isArray(ctx.cfg.moods) ? ctx.cfg.moods : [];
  const cells = moods.filter(m => m.group !== 'arousal'), bands = moods.filter(m => m.group === 'arousal');
  const axes = ctx.cfg.mood_axes || {};
  let cell = cells.find(m => m.name === 'happy') || cells[0] || null, arousal = 0;
  const bandFor = v => {          // the arousal band word for a slider value (moods.json arousal.edges)
    const edges = axes.arousal_edges || [], side = v > 0 ? 'aroused' : 'put off';
    let i = -1;
    edges.forEach((e, n) => { if (Math.abs(v) >= e) i = n; });
    if (i < 0 || !v) return null;
    return bands.filter(m => (m.arousal > 0) === (v > 0)).sort((x, y) => Math.abs(x.arousal) - Math.abs(y.arousal))[i] || null;
  };
  const apply = () => {
    if (!cell) return;
    const band = bandFor(arousal), chain = band ? band.tags.slice(0, -2) : [];
    const face = { ...cell.face };
    if (band) for (const k of ['blush', 'lids', 'relaxed']) if (band.face?.[k] != null) face[k] = Math.max(face[k] || 0, band.face[k]);
    const emote = (band && band.emote) || cell.emote;
    ctx.handle({ t: 'mood', label: cell.label || cell.name, row: cell.row, energy: cell.energy, energy_step: cell.energy_step, warmth: cell.warmth,
                 face, idle: band ? [...new Set([...(band.idle || []), ...(cell.idle || [])])] : cell.idle, emote, hold: '', tame: false,
                 arousal: band ? arousal : 0, arousal_band: band ? band.name : '', lewd: !!(band && band.lewd), tags: [...chain, ...cell.tags] });
    if (emote) { ctx.emoteLast = -99; ctx.emote(emote); }
    drawGrid(); drawPool();
  };
  const grid = moodBox.appendChild(document.createElement('div'));
  grid.className = 'moodgrid';
  const words = axes.energy || ['tired', 'even', 'wired'];
  grid.style.gridTemplateColumns = `auto repeat(${words.length}, 1fr)`;
  grid.append(document.createElement('span'), ...words.map(w => Object.assign(document.createElement('span'), { className: 'dim ax', textContent: w })));
  const cellButtons = [];
  for (const group of [...new Set(cells.map(m => m.group))]) {
    grid.appendChild(Object.assign(document.createElement('span'), { className: 'dim ax l', textContent: group }));
    for (const m of cells.filter(c => c.group === group)) {
      const b = grid.appendChild(document.createElement('button'));
      b.textContent = m.name;
      b.title = `${m.name}: warmth ${m.warmth}, energy ${m.energy}` + (m.idle?.length ? `\nidles: ${m.idle.join(', ')}` : '');
      b.onclick = () => { cell = m; apply(); };
      cellButtons.push([b, m]);
    }
  }
  const drawGrid = () => {
    const now = (ctx.mind.label || '').toLowerCase();
    for (const [b, m] of cellButtons) b.classList.toggle('on', m.name.toLowerCase() === now || (m.label || '').toLowerCase() === now && m === cell);
  };
  // arousal: put off (left) .. aroused (right), the band word beside it
  const ar = moodBox.appendChild(document.createElement('div'));
  ar.className = 'row';
  const slider = Object.assign(document.createElement('input'), { type: 'range', min: -1, max: 1, step: 0.05, value: 0,
    title: 'arousal, on top of the mood above: put off to the left, aroused to the right' });
  slider.style.width = '110px';
  const arWord = Object.assign(document.createElement('div'), { textContent: 'neither' });
  ar.append(Object.assign(document.createElement('span'), { className: 'l', textContent: 'arousal' }),
            Object.assign(document.createElement('span'), { className: 'dim', textContent: 'put off ' }), slider,
            Object.assign(document.createElement('span'), { className: 'dim', textContent: ' aroused' }));
  arWord.className = 'arword';
  ar.after(arWord);
  slider.oninput = () => { arousal = +slider.value; const b = bandFor(arousal); arWord.textContent = b ? b.name : 'neither'; };
  slider.onchange = apply;
  const ex = moodBox.appendChild(document.createElement('div'));
  ex.className = 'row';
  ex.appendChild(Object.assign(document.createElement('span'), { className: 'l', textContent: 'face' }));
  for (const label of ['blink', 'fluster', 'tears on/off']) {
    const b = ex.appendChild(document.createElement('button'));
    b.textContent = label; b.onclick = buttons[label];
  }
  // what she'd drift into in this mood, and a button to play one of them
  const pool = moodBox.appendChild(document.createElement('div'));
  pool.className = 'dim'; pool.style.margin = '6px 0 3px';
  const one = moodBox.appendChild(document.createElement('button'));
  one.textContent = '▶ play an idle';
  one.onclick = () => {
    const { mood, everyday } = ctx.idlePool(), all = [...new Set([...mood, ...everyday])];
    if (all.length) ctx.moves.play(all[Math.floor(Math.random() * all.length)]);
  };
  const drawPool = () => {
    const { mood, everyday } = ctx.idlePool();
    pool.textContent = `idles now (${ctx.mind.label || ctx.moodBand()}): ${mood.join(', ') || 'none of its own'}` +
      ` · everyday: ${everyday.join(', ') || 'none'}`;
  };
  drawGrid(); drawPool();
  setInterval(() => { drawGrid(); drawPool(); }, 3000);       // her mood moves on its own too

  // ---- Moves: gestures, clothes, where she looks, ears and tail, the pose studio
  heading(movesBox, 'gestures');
  {
    // one menu, by file name: pick to play, ▶ to play it again
    const sel = document.createElement('select'), again = document.createElement('button');
    sel.style.maxWidth = '100%';
    sel.add(new Option(`pick a gesture (${gestureLabels.length})`, ''));
    for (const label of gestureLabels) {
      const n = label.replace(/ /g, '_'), g = GESTURES[n] || {};
      const o = new Option(n + (g.lewd ? ' 🔥' : '') + (g.private ? ' 🔒' : '') + (g.full ? ' 🧍' : '') + (g.chain ? ' ⛓' : ''), label);
      o.title = tips[label] || '';
      sel.add(o);
    }
    const play = () => { if (sel.value) buttons[sel.value](); sel.title = tips[sel.value] || ''; };
    sel.onchange = play;
    again.textContent = '▶'; again.title = 'play it again'; again.onclick = play;
    const edit = document.createElement('button');
    edit.textContent = '✎ edit'; edit.title = 'open it in the pose studio';
    edit.onclick = () => { const n = sel.value.replace(/ /g, '_'); if (n) ctx.studio?.open(n); else ctx.studio?.show(); };
    const studio = document.createElement('button');
    studio.textContent = '🎬 pose studio';
    studio.onclick = () => ctx.studio?.show();
    const key = document.createElement('div');
    key.className = 'dim';
    key.textContent = '🔥 lewd · 🔒 never from stream chat · 🧍 full body only · ⛓ a chain';
    movesBox.append(sel, again, edit, studio, key);
  }
  heading(movesBox, 'clothes');
  {
    const dress = document.createElement('button');
    dress.textContent = '👕 all back on'; dress.title = 'every piece of clothing back on (the Clothes tab in the pose studio does one at a time)';
    dress.onclick = () => ctx.outfits?.wear('dressed');
    // the same underwear in other pictures (outfits.json "sets"); the model's clothes load a moment after her
    const set = document.createElement('select');
    set.title = 'underwear set: the bra and panties in other pictures (only the picture changes)';
    set.style.display = 'none';
    const fillSets = () => {
      const o = ctx.outfits, names = o?.sets?.() || [];
      if (names.length < 2) return false;
      set.textContent = '';
      for (const n of names) set.add(new Option('👙 ' + (n === o.defaultSet ? n + ' (default)' : n), n));
      set.value = o.wearing;
      set.style.display = '';
      return true;
    };
    set.onchange = () => ctx.outfits?.wearSet(set.value);
    // whole outfits (outfits.json "outfits": her clothes, a nightgown), when the model has more than one
    const outfit = document.createElement('select');
    outfit.title = 'outfit: a whole change of clothes (changed into while dressed)';
    outfit.style.display = 'none';
    const fillOutfits = () => {
      const o = ctx.outfits, names = o?.outfits?.() || [];
      if (names.length < 2) return;
      outfit.textContent = '';
      for (const n of names) outfit.add(new Option('👗 ' + n, n));
      outfit.value = o.outfit;
      outfit.style.display = '';
      o.onOutfit?.(() => { outfit.value = ctx.outfits.outfit; });
    };
    outfit.onchange = () => ctx.outfits?.wearOutfit(outfit.value);
    const wait = setInterval(() => {
      if (!ctx.outfits) return;
      fillOutfits();
      if (!fillSets()) { if (ctx.outfits.sets) clearInterval(wait); return; }
      clearInterval(wait);
      ctx.outfits.onSet?.(() => { set.value = ctx.outfits.wearing; });
    }, 500);
    setTimeout(() => clearInterval(wait), 30000);
    movesBox.append(dress, outfit, set);
  }
  heading(movesBox, 'looking');
  row(movesBox, ['you: left', 'you: ahead', 'you: right']);
  heading(movesBox, 'ears and tail');
  row(movesBox, ['left ear', 'twitch', 'wag tail']);
  // a gesture file with a mistake in it: say which and why, instead of a missing entry
  if (Object.keys(GESTURE_FAILED).length) {
    const p = document.createElement('pre');
    p.style.color = '#ff8aa8';
    p.textContent = Object.entries(GESTURE_FAILED).map(([n, why]) => n.startsWith('(') ? why : `gestures/${n}.js didn't load: ${why}`).join('\n');
    movesBox.appendChild(p);
  }

  // ---- Effects: hologram, light strips, emotes, red bum, the fan
  heading(fxBox, 'hologram');
  row(fxBox, ['holo on/off', 'glitch']);
  heading(fxBox, 'light strips');
  row(fxBox, ['lights on/off', 'light tour', 'throb', 'flicker']);
  fxBox.appendChild(Object.assign(document.createElement('div'), { className: 'dim', textContent: 'they also follow the portrait state, the mood and a click on the model' }));
  heading(fxBox, 'emotes');
  row(fxBox, ['hearts', 'anger', 'question', 'sweat drop']);
  heading(fxBox, 'red bum');
  fxBox.appendChild(ctx.spankSlider());
  if (ctx.fan) {            // the WiFi hologram fan, while casting is on
    heading(fxBox, 'hologram fan');
    const line = fxBox.appendChild(Object.assign(document.createElement('div'), { className: 'dim' }));
    const show = () => {
      const f = ctx.fan.status();
      line.textContent = !f.enabled ? 'cast is off (portrait.fan.cast)'
        : !f.connected ? `waiting for a fan (on its WiFi, or your router)${f.error ? ' · ' + f.error : ''}`
        : !f.type ? `a fan at ${f.ip}: asking which model it is...`
        : !f.geometry ? `a fan at ${f.ip} (type ${f.type}): a model we can't draw for`
        : `${f.model} (type ${f.type}) at ${f.ip} · ${f.casting ? `live ${f.fps}/s` : 'idle'} · jpeg q${f.quality}`
          + (f.geometry.support === 'legacy' ? ' · older format: may not show live' : '')
          + (f.error ? ' · ' + f.error : '');
    };
    show(); setInterval(show, 2000);
  }
  import('./studio.js').then(m => { ctx.studio = m.createStudio({ vrm: ctx.vrm, moves: ctx.moves, GESTURES, gesture: ctx.gesture, THREE, orbit: ctx.orbit, camera: ctx.camera, canvas: ctx.renderer.domElement, fx: ctx.fx, props: () => ctx.props, outfits: () => ctx.outfits }); })
    .catch(e => console.warn('pose studio:', e));
  document.getElementById('dears').textContent = ctx.ears.length
    ? ctx.ears.map(e => `${e.node.name} (${e.side > 0 ? 'left' : 'right'})`).join('\n')
    : 'none found - name them in config.json: "portrait": {"ear_bones": [...]}';
  document.getElementById('dexpr').textContent = [...ctx.has].join(', ') || 'none';
  const names = [];
  ctx.vrm.scene.traverse(o => { if (o.isBone || /ear|hair|j_sec/i.test(o.name)) names.push(o.name); });
  document.getElementById('dbones').textContent = names.filter(n => /ear|hair|sec/i.test(n)).join('\n') || '(none)';
  // two tabs: Model (everything above) and Cards, made the first time it's opened
  let cards = null;
  const tabs = [...document.querySelectorAll('#dtabs button')];
  const showTab = id => {
    for (const b of tabs) { b.classList.toggle('on', b.dataset.tab === id); document.getElementById(b.dataset.tab).hidden = b.dataset.tab !== id; }
    if (id === 'dcards') {
      cards ??= cardsPage({ page: document.getElementById('dcards'), canvas: ctx.renderer.domElement, GESTURES });
      cards.show();
    }
    try { localStorage.setItem('luna.controlTab', id); } catch (_) { /* not kept */ }
  };
  for (const b of tabs) b.onclick = () => showTab(b.dataset.tab);
  let was = null;
  try { was = localStorage.getItem('luna.controlTab'); } catch (_) { /* none */ }
  if (was && tabs.some(b => b.dataset.tab === was)) showTab(was);
  // what she's doing now: her stage, the mood she's acting out, and the gesture
  // playing (or the last one played), always three lines so nothing below jumps
  let last = '';
  setInterval(() => {
    const m = ctx.mind, playing = (ctx.moves?.playing?.() || []).join(', '), r = ctx.refused;
    if (playing) last = playing;
    const third = r && r.why && ctx.clock.elapsedTime - r.at < 8 ? `didn't play ${r.name.replace(/_/g, ' ')}: ${r.why}`
      : playing ? `playing ${playing}` : last ? `last played ${last}` : 'nothing played yet';
    const box = document.getElementById('dstate');
    box.title = third;
    box.textContent =
      `${m.stage} · ${m.label || 'no mood word'}${m.arousalBand ? ' · ' + m.arousalBand : ''}\nenergy ${m.energy.toFixed(2)} · warmth ${m.warmth.toFixed(2)}\n${third}`;
  }, 300);
}

