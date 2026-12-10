// cry: head down, shoulders shaking with little sobs, tears; she wipes one eye
// with the back of her fingers, then the other. The hand-to-eye pose is coffee
// sip's (the cup's hand comes up to her face), fingers loosely curled.
import { REST, fingers, open, mirrorPose } from './_pose.js';

const DOWN = { rightUpperArm: REST.rightUpperArm, rightLowerArm: REST.rightLowerArm, rightHand: REST.rightHand, ...open('right') };
const EYE = { rightUpperArm: [-0.66, 0.42, 0.63], rightLowerArm: [0, 2.31, -0.07], rightHand: [-0.9, -0.34, -0.3],
              ...fingers('right', 0.4) };
// a little sideways swipe across the eye: the forearm and wrist roll a touch
const SWIPE = d => ({ ...EYE, rightLowerArm: [0, 2.31 + 0.08 * d, -0.07], rightHand: [-0.9, -0.34 + 0.18 * d, -0.3] });
const L = p => mirrorPose(p);
const LDOWN = L(DOWN);

export default {
  keywords: ["cries", "crying", "sob", "tears up", "wipes her eyes", "wipes away a tear", "😭", "😢"],
  about: "deeply sad, hurt, grieving, moved to tears: head down, shoulders shaking, wiping her eyes",
  offer: ['sad', 'hurt'],   // offered to her as a [tag] in these moods (tags mode)
  dur: 7.0, fade: [0.9, 1.4],
  keys: [
    [0.0, { ...DOWN, ...LDOWN, '+spine': [0.06, 0, 0], '+head': [0.1, 0, 0.05] }],
    // the right hand up to her eye, two little wipes, and down
    [0.9, { ...EYE, ...LDOWN, '+head': [0.14, 0.04, 0.06] }],
    [1.3, { ...SWIPE(1), ...LDOWN }],
    [1.7, { ...SWIPE(-0.4), ...LDOWN }],
    [2.1, { ...SWIPE(1), ...LDOWN }],
    [2.6, { ...EYE, ...LDOWN }],
    [3.5, { ...DOWN, ...LDOWN, '+spine': [0.08, 0, 0], '+head': [0.13, 0.05, 0.08] }],
    // then the left eye, a little quicker
    [4.3, { ...DOWN, ...L(EYE), '+head': [0.14, -0.04, 0.04] }],
    [4.7, { ...DOWN, ...L(SWIPE(1)) }],
    [5.1, { ...DOWN, ...L(SWIPE(-0.4)) }],
    [5.5, { ...DOWN, ...L(EYE) }],
    [6.3, { ...DOWN, ...LDOWN }],
    [7.0, { ...DOWN, ...LDOWN, '+spine': [0.06, 0, 0], '+head': [0.1, 0, 0.04] }],
  ],
  osc: [],
  sob: true,
  expr: { tears: [[0, 0], [1.5, 1], [6, 1], [7, 0.8]], sad: 0.9,
          blink: [[0, 0], [0.8, 0.8], [2.6, 0.8], [3.0, 0], [4.2, 0.8], [5.5, 0.8], [5.8, 0]] },
};
