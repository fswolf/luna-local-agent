// tremble: a shiver runs through her - shoulders up and shaking, knees drawn
// in and quivering, hands pressed to her chest, eyes squeezed half shut,
// breath catching. For the run-up to a peak in a roleplay, or a touch that
// lands. The shake is osc on plain bones (gestures.js), fastest at the knees.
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
  keywords: ["trembles", "trembling", "shivers", "shivering", "quivers", "quivering",
             "legs shaking", "legs shake", "body shaking", "shaking with pleasure", "body tensing", "whole body tenses"],
  about: "lewd, overwhelmed: a shiver runs through her, trembling, knees weak",
  offer: ['aroused'],
  touch: ['neck', 'tummy', 'back'], moods: ['aroused'],
  lewd: true, private: true,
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
  expr: { blush: [[0, 0.5], [0.4, 0.85], [3.2, 0.7]],
          blink: [[0, 0], [0.3, 0.6], [2.4, 0.7], [3.2, 0.1]],            // eyes squeezed half shut
          aa: [[0, 0], [0.35, 0.3], [0.8, 0.1], [1.4, 0.3], [2.0, 0.1], [3.2, 0]],   // the breath catching
          sad: [[0, 0], [0.3, 0.25], [3.2, 0]] },                         // brows up
};
