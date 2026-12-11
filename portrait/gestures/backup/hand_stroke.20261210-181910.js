// hand_stroke: lewd. She leans in and reaches toward you, right hand closed
// in a loose grip in front of her at hip height, and strokes, the arm
// reaching out and drawing back, slow and then faster, eyes on you; a sly
// smile, then her lips part. (The first version had the hand on her own
// hips, which was the wrong idea entirely.)

// a closed grip, thumb wrapped over
const GRIP = {
  rightIndexProximal: [0, 0, 0.9], rightIndexIntermediate: [0, 0, 1.0], rightIndexDistal: [0, 0, 0.7],
  rightMiddleProximal: [0, 0, 0.9], rightMiddleIntermediate: [0, 0, 1.0], rightMiddleDistal: [0, 0, 0.7],
  rightRingProximal: [0, 0, 0.9], rightRingIntermediate: [0, 0, 1.0], rightRingDistal: [0, 0, 0.7],
  rightLittleProximal: [0, 0, 0.9], rightLittleIntermediate: [0, 0, 1.0], rightLittleDistal: [0, 0, 0.7],
  rightThumbMetacarpal: [0, -0.3, 0.2], rightThumbProximal: [0, -0.5, 0], rightThumbDistal: [0, -0.4, 0],
};
// k 0: drawn right back to her, 1: reached out toward you (the stroke runs 0.4 to 1)
const ARM = k => ({
  rightUpperArm: [0.75 - 0.13 * k, 1.55 + 0.15 * k, 0.1], rightLowerArm: [0, 0.6 - 0.3 * k, 0, -1.2], rightHand: [0, 0, 0],
  ...GRIP, '+spine': [0.12 + 0.03 * k, 0, 0], '+head': [0.08, 0, 0.03],
});
const KEYS = [[0, {}], [0.5, ARM(0.5)]];
let t = 0.9, out = true;
while (t < 5.4) {
  const gap = t < 2.4 ? 0.55 : t < 4.0 ? 0.38 : 0.26;   // slow, then faster
  KEYS.push([+t.toFixed(2), ARM(out ? 1 : 0.4)]);
  t += gap; out = !out;
}
KEYS.push([6.0, { '+spine': [0.04, 0, 0], '+head': [0.06, 0, 0.04] }]);

export default {
  keywords: ["strokes", "stroking", "handjob", "hand job", "pumps her hand", "jerks"],
  about: "lewd, playful and heated: leans in and reaches for you, stroking, eyes on you",
  offer: ['aroused'],
  touch: ['groin'], moods: ['aroused'],
  lewd: true, private: true,
  dur: 6.0, fade: [0.5, 0.8],
  keys: KEYS,
  expr: { happy: [[0, 0.3], [2.5, 0.2], [6, 0.1]], relaxed: 0.3, blush: [[0, 0.5], [3, 0.8], [6, 0.8]],
          aa: [[0, 0], [3.5, 0], [4.2, 0.25], [6, 0.2]] },
};
