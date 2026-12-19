// finger_lips: a fingertip rests on her bottom lip and slowly drags it down,
// eyes on you, then she lets it go with a little bite of the lip.
import { fingers } from './_pose.js';

const HAND = { ...fingers('right', 0.85), rightIndexProximal: [0, 0, 0.1], rightIndexIntermediate: [0, 0, 0.15],
               rightIndexDistal: [0, 0, 0.05], rightThumbProximal: [0, 0.4, 0.3] };
const AT = x => ({ rightUpperArm: [0, 1.0, 0.55], rightLowerArm: [0, 2.25, -0.3, -1.4], rightHand: [x, -0.2, -0.7], ...HAND });

export default {
  keywords: ["traces her lip", "runs a finger along her lip", "finger to her lip", "touches her lips", "pulls her lip"],
  about: "flirty, teasing, a little heated: a fingertip drags her bottom lip down, then she bites it",
  offer: ['slightly aroused', 'aroused'],
  idle: ['slightly aroused'],
  touch: ['mouth'], moods: ['slightly aroused', 'aroused'],
  dur: 3.6, fade: [0.5, 0.7],
  keys: [
    [0.0, { ...AT(0.25), '+head': [0.04, -0.05, 0.08] }],
    [1.6, { ...AT(0.45), '+head': [0.06, -0.08, 0.1] }],     // dragging the lip down
    [2.4, { ...AT(0.3), '+head': [0.08, -0.08, 0.12] }],
    [3.6, { ...AT(0.25), '+head': [0.06, -0.06, 0.1] }],
  ],
  expr: { relaxed: 0.4, blush: [[0, 0.3], [2, 0.6], [3.6, 0.5]], aa: [[0, 0.12], [1.6, 0.18], [2.2, 0]],
          ih: [[2.2, 0], [2.5, 0.35], [3.4, 0.3], [3.6, 0.1]] },
};
