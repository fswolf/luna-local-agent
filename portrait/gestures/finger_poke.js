// finger_poke: the shy anime fidget - both index fingers out, the other
// fingers curled, the fingertips tapping together in front of her chest,
// head down a little and eyes glancing up at you, a blush.
import { both, fingers } from './_pose.js';

const POINT = side => ({ ...fingers(side, 0.9), [side + 'IndexProximal']: [0, 0, 0], [side + 'IndexIntermediate']: [0, 0, 0],
                         [side + 'IndexDistal']: [0, 0, 0], [side + 'ThumbProximal']: [0, 0.3, 0.3] });
const ARMS = { ...both({ rightUpperArm: [0, 0.65, 1.05], rightLowerArm: [0, 1.85, -0.2, 0.2], rightHand: [0.2, -0.45, 0.4] }),
               ...POINT('right'), ...POINT('left') };

export default {
  keywords: ["pokes her fingers together", "pokes her index fingers together", "taps her fingers together",
             "fingertips together", "twiddles her fingers", "fidgets shyly"],
  about: "shy and sheepish: index fingertips poking together in front of her chest, eyes glancing up",
  offer: ['neutral', 'warm', 'loving'],
  idle: ['warm', 'cuddly'],
  dur: 3.6, fade: [0.5, 0.6],
  keys: [
    [0.0, { ...ARMS, '+head': [0.14, 0.05, 0.06], '+spine': [0.04, 0, 0] }],
    [1.8, { ...ARMS, '+head': [0.17, -0.04, 0.08], '+spine': [0.05, 0, 0] }],
    [3.6, { ...ARMS, '+head': [0.14, 0.05, 0.06], '+spine': [0.04, 0, 0] }],
  ],
  osc: [['rightHand', 2, 0.12, 2.4], ['leftHand', 2, -0.12, 2.4]],   // the fingertips tap together
  expr: { blush: 0.7, happy: 0.15, relaxed: 0.2 },
};
