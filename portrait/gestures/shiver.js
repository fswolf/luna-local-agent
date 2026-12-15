// shiver: cold - shoulders up and shaking, knees drawn in and quivering,
// hands pressed to her chest, eyes half shut, teeth chattering. Made as a
// lewd "tremble" (2026-12-10); it read as cold, not heated, so it's this now
// (Ryan 2026-12-15). The shake is osc on plain bones (gestures.js).
import { both, open } from './_pose.js';

// hands_on_chest's hands, pressed a little harder
const HANDS = {
  ...both({ rightUpperArm: [0.2, 0.45, 0.85], rightLowerArm: [0, 2.05, 0, -1.35], rightHand: [0, 0.4, 1.0] }),
  ...open('right'), ...open('left'),
};
const TENSE = {
  ...HANDS,
  rightShoulder: [0, 0, -0.1], leftShoulder: [0, 0, 0.1],     // shoulders up
  neck: [0.04, 0, 0],
  rightUpperLeg: [0, 0, -0.05], leftUpperLeg: [0, 0, 0.05],   // knees drawn in
  rightLowerLeg: [0.08, 0, 0], leftLowerLeg: [0.08, 0, 0],
  '+spine': [0.05, 0, 0], '+head': [0.06, 0, 0.05],
};

export default {
  keywords: ["shivers", "shivering", "teeth chattering", "teeth chatter", "chattering teeth", "so cold", "it's cold",
             "it's freezing", "i'm freezing", "freezing cold", "rubs her arms", "🥶"],
  about: "cold, chilly, freezing: shivering, shoulders up, teeth chattering",
  offer: ['any'],
  dur: 3.2, fade: [0.25, 0.7],
  keys: [
    [0.0, {}],
    [0.3, TENSE],
    [2.4, { ...TENSE, '+head': [0.1, 0, 0.08] }],
    [3.2, {}],
  ],
  osc: [['rightShoulder', 2, 0.03, 9], ['leftShoulder', 2, 0.03, 9.6],
        ['neck', 1, 0.025, 7.5],
        ['rightUpperLeg', 2, 0.025, 11], ['leftUpperLeg', 2, 0.025, 10.4]],
  expr: { blink: [[0, 0], [0.3, 0.45], [2.4, 0.5], [3.2, 0.1]],            // eyes half shut
          aa: [[0, 0], [0.3, 0.15], [0.45, 0], [0.6, 0.15], [0.75, 0], [0.9, 0.15], [1.05, 0], [1.2, 0.15],
               [1.35, 0], [1.5, 0.15], [1.65, 0], [1.8, 0.15], [1.95, 0], [2.1, 0.15], [2.25, 0], [3.2, 0]],   // teeth chattering
          sad: [[0, 0], [0.3, 0.35], [3.2, 0]] },                         // brows up
};
