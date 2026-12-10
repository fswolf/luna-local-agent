// cold_shoulder: idle while very put off. Arms crossed low, turned a little
// away, chin up, eyes off to the side; a flat glance back at you, then away.
import { fingers } from './_pose.js';

const ARMS = {
  rightShoulder: [0, 0, -0.08], leftShoulder: [0, 0, 0.08],
  rightUpperArm: [-0.4, 0.8, 1.1, 0.6], rightLowerArm: [0, 1.45, 0], rightHand: [0, 0.35, 0],
  leftUpperArm: [0.1, -0.95, -0.95, -0.2], leftLowerArm: [0, -1.45, -0.3], leftHand: [0, -0.35, 0],
  ...fingers('right', 0.5), ...fingers('left', 0.5),
};
const AWAY = { '+spine': [0, 0.12, 0], '+head': [-0.05, 0.55, -0.03] };

export default {
  about: "cold, unimpressed, not interested: arms crossed, turned away, a flat look back at you",
  offer: ['very put off'],     // offered to her as a [tag] while very put off (tags mode)
  idle: ['very put off'],      // drifts into it on her own while very put off
  keywords: ["cold shoulder", "unimpressed", "turns away from you"],
  dur: 5.5, fade: [0.6, 0.9],
  keys: [
    [0.0, { ...ARMS, ...AWAY }],
    [1.8, { ...ARMS, '+spine': [0, 0.06, 0], '+head': [0, 0.12, 0] }],       // the flat look back
    [2.8, { ...ARMS, '+spine': [0, 0.06, 0], '+head': [0, 0.1, 0] }],
    [3.4, { ...ARMS, ...AWAY, '+head': [-0.07, 0.6, -0.04] }],               // and away again, chin up
    [5.5, { ...ARMS, ...AWAY }],
  ],
  expr: { angry: 0.35, sad: 0.15, blink: [[0, 0.2], [2.0, 0.4], [2.8, 0.4], [3.4, 0.15], [5.5, 0.2]] },
};
