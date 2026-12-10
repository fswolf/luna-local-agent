// hand_stroke: lewd. One hand loosely curled in front of her hips, stroking up
// and down, slow and then faster, eyes on you; a sly smile, then her lips part.
import { fingers } from './_pose.js';

const HAND = fingers('right', 0.75);
const ARM = (z = 0) => ({ rightUpperArm: [-0.3, 0, 1.6], rightLowerArm: [0, 0.05, 0.35 + z], rightHand: [0, 0, 0.3], ...HAND });
const KEYS = [[0, { ...ARM(), '+head': [0.06, 0, 0.04] }]];
let t = 0.6, up = true;
while (t < 5.4) {
  const gap = t < 2.4 ? 0.55 : t < 4.0 ? 0.38 : 0.26;   // slow, then faster
  KEYS.push([+t.toFixed(2), ARM(up ? 0.16 : -0.12)]);
  t += gap; up = !up;
}
KEYS.push([6.0, { ...ARM(), '+head': [0.08, 0, 0.05] }]);

export default {
  keywords: ["strokes", "stroking", "handjob", "hand job", "pumps her hand", "jerks"],
  about: "lewd, playful and heated: her hand stroking in front of her hips, eyes on you",
  offer: ['aroused'],
  touch: ['groin'], moods: ['aroused'],
  lewd: true, private: true,
  dur: 6.0, fade: [0.5, 0.8],
  keys: KEYS,
  expr: { happy: [[0, 0.3], [2.5, 0.2], [6, 0.1]], relaxed: 0.3, blush: [[0, 0.5], [3, 0.8], [6, 0.8]],
          aa: [[0, 0], [3.5, 0], [4.2, 0.25], [6, 0.2]] },
};
