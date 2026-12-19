// tuck_hair
import { fingers } from './_pose.js';

export default {
  about: "tucks a strand of hair behind her ear",
  keywords: ["tucks her hair", "tucks a strand", "brushes her hair"],   // in what she writes, *like this*
  idle: ['cool', 'neutral', 'warm', 'loving', 'aroused', 'happy'],   // bands: everyday idles there; moods by name: that mood's own (studio: Details)
  left: true,         // also a left-handed version, tuck_hair_left
  dur: 2.6, fade: [0.55, 0.6],
  // the elbow a real hinge: the lower arm bends on y only, the hand where it was
  // (solved per key from the old pose, which bent the forearm sideways at the elbow)
  keys: [
    [0.0, { rightUpperArm: [-1.127, -0.305, 0.469], rightLowerArm: [0, 2.551, 0, 0.014], rightHand: [-0.502, 0.465, -0.326], ...fingers('right', 0.15),
            '+head': [0, -0.1, -0.14] }],
    [1.4, { rightUpperArm: [-1.183, -0.279, 0.47], rightLowerArm: [0, 2.649, 0, 0.009], rightHand: [-0.496, 0.617, -0.334], ...fingers('right', 0.15),
            '+head': [0, -0.12, -0.18] }],
    [2.6, { rightUpperArm: [-1.035, -0.317, 0.372], rightLowerArm: [0, 2.447, 0, 0.002], rightHand: [-0.504, 0.547, -0.432], ...fingers('right', 0.15),
            '+head': [0, -0.08, -0.1] }],
  ],
  // the old keys:
  // keys: [
  //   [0.0, { rightUpperArm: [0, 0.7, 0.5], rightLowerArm: [0, 0, -2.55, -1.0], rightHand: [-1.1, 0.3, 0], ...fingers('right', 0.15),
  //           '+head': [0, -0.1, -0.14] }],
  //   [1.4, { rightUpperArm: [0, 0.7, 0.45], rightLowerArm: [0, 0, -2.65, -1.0], rightHand: [-1.2, 0.45, 0], ...fingers('right', 0.15),
  //           '+head': [0, -0.12, -0.18] }],
  //   [2.6, { rightUpperArm: [0, 0.68, 0.55], rightLowerArm: [0, 0, -2.45, -1.0], rightHand: [-1.1, 0.3, 0], ...fingers('right', 0.15),
  //           '+head': [0, -0.08, -0.1] }],
  // ],
  expr: { relaxed: 0.4 },
};
