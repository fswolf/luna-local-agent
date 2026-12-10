// pull_away: a touch while put off. She tugs her body away from your hand,
// shoulders up, arms pulled in across her stomach, and looks off to the side.
import { fingers } from './_pose.js';

// sulk.js's folded arms, low across her stomach, held in tight
const ARMS = {
  rightUpperArm: [-0.4, 0.8, 1.1, 0.6], rightLowerArm: [0, 1.45, 0], rightHand: [0, 0.35, 0],
  leftUpperArm: [0.1, -0.95, -0.95, -0.2], leftLowerArm: [0, -1.45, -0.3], leftHand: [0, -0.35, 0],
  ...fingers('right', 0.5), ...fingers('left', 0.5),
};
const AWAY = { hips: [-0.03, 0, -0.03], '+spine': [-0.05, 0.3, -0.12], '+upperChest': [0, 0.08, 0],
               '+rightShoulder': [0, 0, -0.14], '+leftShoulder': [0, 0, 0.14], '+head': [0.04, 0.5, -0.04] };

export default {
  about: "not into it, put off: pulls away from you, arms in tight, looking off to the side",
  offer: ['put off'],          // offered to her as a [tag] while put off (tags mode)
  keywords: ["pulls away", "shrugs you off", "shrugs off your hand", "steps away from you"],
  touch: ['chest', 'groin', 'butt', 'tummy', 'legs', 'neck', 'back', 'arms'], moods: ['put off'],
  dur: 2.8, fade: [0.15, 0.8],
  keys: [
    [0.0, {}],
    [0.3, { ...ARMS, ...AWAY }],
    [0.6, { ...ARMS, ...AWAY, '+rightShoulder': [0, 0, -0.08], '+leftShoulder': [0, 0, 0.08] }],
    [2.2, { ...ARMS, ...AWAY, '+rightShoulder': [0, 0, -0.06], '+leftShoulder': [0, 0, 0.06], '+head': [0.06, 0.45, -0.03] }],
    [2.8, { '+spine': [0, 0.1, 0], '+head': [0.02, 0.15, 0] }],
  ],
  expr: { angry: [[0, 0], [0.3, 0.4], [2.8, 0.2]], sad: [[0, 0], [0.3, 0.25], [2.8, 0.1]] },
};
