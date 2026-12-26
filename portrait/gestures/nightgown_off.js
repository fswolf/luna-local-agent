// nightgown_off: takes her nightgown off over her head. She bends a little to gather
// the hem at her thighs, draws it up her front to her waist and her collar (top_off's
// moves from there), over her face with her arms up (it comes off there: clothes),
// carries it out to her right side and lets it drop, then a shake of her hair.
// No about or keywords: it plays when her clothes come off (portrait.js undress).
import { both, fingers, REST } from './_pose.js';

const GRIP = { ...fingers('right', 0.8), ...fingers('left', 0.8) };
// the hem gathered at her thighs: arms low and a little forward, elbows soft
const HEM = { ...both({ rightUpperArm: [0.3, 0.35, 1.15], rightLowerArm: [0, 0.6, 0, -0.5], rightHand: [0, 0, 0.2] }), ...GRIP };
// up to her waist (top_off's first key), her collar, over her face, arms up
const WAIST = { ...both({ rightUpperArm: [0.3, 0.65, 1.05], rightLowerArm: [0, 1.5, 0, -0.8], rightHand: [0, 0, 0.3] }), ...GRIP };
const COLLAR = { ...both({ rightUpperArm: [0.3, 0.9, 0.35], rightLowerArm: [0, 1.9, 0, -0.8], rightHand: [0, 0, 0.3] }), ...GRIP };
const FACE = { ...both({ rightUpperArm: [0.15, 0.85, -0.15], rightLowerArm: [0, 2.3, 0, -0.4], rightHand: [0, 0.1, 0.2] }), ...GRIP };
const UP = { ...both({ rightUpperArm: [0, 0.45, -0.7], rightLowerArm: [0, 1.5, 0], rightHand: [0, 0.2, 0] }), ...GRIP };
// her right arm out to the side, the gown in her fist (bra_off's AWAY and DROP); her left down
const LEFT_DOWN = Object.fromEntries(Object.entries(REST).filter(([k]) => k.startsWith('left') && !/Leg|Foot/.test(k)));
const AWAY = { rightUpperArm: [0, 0.45, 0.45], rightLowerArm: [0, 0.5, 0], rightHand: [0, 0, 0.2], ...fingers('right', 0.7), ...LEFT_DOWN };
const DROP = { rightUpperArm: [0, 0.3, 0.75], rightLowerArm: [0, 0.35, 0], rightHand: [0, 0, 0.35], ...fingers('right', 0.05) };
const BODY0 = { '+spine': [0, 0, 0], '+chest': [0, 0, 0], '+head': [0, 0, 0] };

export default {
  dur: 5.6,
  fade: [0.5, 0.8],
  keys: [
    [0.8, { ...HEM, '+spine': [0.12, 0, 0], '+chest': [0.04, 0, 0], '+head': [0.22, 0, 0] }],
    [1.5, { ...WAIST, '+spine': [0.08, 0, 0], '+chest': [0, 0, 0], '+head': [0.15, 0, 0] }],
    [2.1, { ...COLLAR, '+spine': [0, 0, 0], '+head': [0.2, 0, 0] }],
    [2.45, { ...FACE, '+spine': [-0.02, 0, 0], '+head': [0.25, 0, 0] }],
    [2.85, { ...UP, '+spine': [-0.05, 0, 0], '+head': [0.1, 0, 0] }],
    [3.5, { ...AWAY, '+spine': [0, 0, 0], '+chest': [0, -0.06, 0], '+head': [0, -0.15, -0.05] }],
    [4.0, { ...DROP, '+head': [0.05, -0.08, 0] }],
    [4.4, { ...REST, '+head': [0.05, 0.12, 0.1] }],
    [4.8, { '+head': [0.05, -0.12, -0.1] }],
    [5.6, { ...REST, ...BODY0 }],
  ],
  expr: { relaxed: [[0, 0], [1, 0.3], [5.6, 0.25]], blush: [[2.6, 0], [3.2, 0.5], [5.6, 0.45]] },
  private: true,
  clothes: [{ at: 2.9, off: ['nightgown'] }],
};
