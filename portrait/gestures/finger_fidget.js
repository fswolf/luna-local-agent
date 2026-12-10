// finger_fidget: lost in thought, the right hand up in front of her, the crooked
// index finger fidgeting, the left arm across her middle under the right elbow,
// head tipped, eyes up. Also plays now and then while she's thinking (portrait.js,
// the thinking stage). It started life as chin_tap, but the hand never reached her
// chin and the fidget read better, so it was kept as this (2026-12-09).
import { fingers, mirrorPose } from './_pose.js';

const HAND = { ...fingers('right', 0.85), rightIndexProximal: [0, 0, 0.6], rightIndexIntermediate: [0, 0, 0.5],
               rightIndexDistal: [0, 0, 0.2], rightThumbProximal: [0, 0.4, 0.3] };
const ARM = { rightUpperArm: [0, 1.0, 0.7], rightLowerArm: [0, 2.1, -0.3, 0.18], rightHand: [0.35, -0.3, -0.8], ...HAND };
// the left forearm across her middle, under the right elbow
const PROP = mirrorPose({ rightUpperArm: [0, 0.75, 1.15], rightLowerArm: [0, 1.75, -0.2], rightHand: [0, 0, 0.1] });

export default {
  keywords: ["fidgets", "fiddles with her fingers", "plays with her fingers", "lost in thought", "ponders", "🤔"],
  about: "lost in thought, idly fidgeting: fiddling with her fingers in front of her, eyes drifting up",
  offer: ['focused', 'neutral'],
  idle: ['focused', 'calm'],
  dur: 3.2, fade: [0.45, 0.6],
  keys: [
    [0.0, { ...ARM, ...PROP, '+head': [-0.06, 0.08, 0.1] }],
    [1.6, { ...ARM, ...PROP, '+head': [-0.09, 0.12, 0.12] }],
    [3.2, { ...ARM, ...PROP, '+head': [-0.06, 0.08, 0.1] }],
  ],
  osc: [['rightIndexProximal', 2, 0.25, 2.2]],      // the tap
  expr: { relaxed: 0.2, ou: [[0, 0], [0.8, 0.2], [2.4, 0.2], [3.2, 0]] },
};
