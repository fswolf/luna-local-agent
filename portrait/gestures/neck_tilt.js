// neck_tilt: a touch on her neck while she's aroused - she tilts her head to
// the side to give you more of it, eyes half closed, lips just parted, and
// holds it a moment. First pass: small, pat_lean-sized moves; adjust in the
// pose studio and save over this file.
const TILT = { '+neck': [0.02, -0.06, -0.12], '+head': [0.04, -0.1, -0.22], '+upperChest': [0, 0, -0.03] };

export default {
  dur: 3.4, fade: [0.6, 0.9],
  keys: [
    [0.0, TILT],
    [1.8, { '+neck': [0.03, -0.07, -0.14], '+head': [0.05, -0.12, -0.26], '+upperChest': [0, 0, -0.04] }],   // leans into it a little more
    [3.4, TILT],
  ],
  expr: {
    blink: [[0, 0], [0.5, 0.65], [2.9, 0.7], [3.4, 0.3]],     // eyes half closed
    relaxed: [[0, 0], [0.6, 0.4], [3.4, 0.35]],
    aa: [[0, 0], [0.8, 0.12], [3.4, 0.08]],                    // lips just parted
    blush: [[0, 0.3], [0.8, 0.6], [3.4, 0.5]],
  },
  about: "a touch on her neck: tilts her head to the side, eyes half closed",
  touch: ['neck'], moods: ['aroused'],
};
