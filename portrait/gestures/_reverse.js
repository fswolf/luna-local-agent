// A gesture played backwards: bra_off run in reverse puts the bra on (her arm comes
// in from the side, the cups to her chest, hands behind to the clasp). Keys, the
// face timeline and clothes are mirrored in time, and what came off goes on.
const r2 = t => Math.round(t * 100) / 100;
const flip = (v, dur) => Array.isArray(v) ? v.map(([t, x]) => [r2(dur - t), x]).reverse() : v;

export function reverse(g) {
  const dur = g.dur;
  const keys = g.keys.map(([t, p]) => [r2(dur - t), p]).reverse();
  if (keys[0][0] > 0) keys.unshift([0, keys[0][1]]);           // start where the old one ended
  const expr = Object.fromEntries(Object.entries(g.expr || {}).map(([k, v]) => [k, flip(v, dur)]));
  const clothes = (g.clothes || []).map(e => ({ at: r2(dur - e.at), on: [].concat(e.off || []) }));
  return { ...g, keys, expr, clothes };
}
