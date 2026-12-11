// lean_kiss: she looks at you, reaches out and cups your cheek, her hand at your
// face's height in front of the camera, leans in with her head tipped and her eyes
// closing, lips pursed for a kiss, holds it, then eases back with a shy smile.
import { fingers } from './_pose.js';

// the right arm reaching toward the camera at face height, the palm turned in
// to cup a cheek, fingers softly curved
const CUP = { rightUpperArm: [-0.4, 1.35, 0.1], rightLowerArm: [0, 0.25, 0, -1.5], rightHand: [0, 0, 0.2],
              ...fingers('right', 0.06),
              // the thumb laid along the cheek, not sticking up (it read as a thumbs-up)
              rightThumbMetacarpal: [0, -0.35, 0.25], rightThumbProximal: [0, -0.45, 0], rightThumbDistal: [0, -0.3, 0] };
const REACH = { rightUpperArm: [-0.1, 1.2, 0.3], rightLowerArm: [0, 0.8, 0, -1.3], rightHand: [0, 0, 0.2], ...fingers('right', 0.3) };

export default {
  keywords: ["leans in and kisses", "leans in to kiss", "cups your cheek", "cups your face", "kisses you softly",
             "kisses you gently", "presses a kiss to your lips", "kisses your lips"],
  about: "tender, loving: cups your cheek and leans in to kiss you",
  offer: ['loving', 'aroused'],
  touch: ['mouth'], moods: ['loving'],
  dur: 4.8, fade: [0.5, 0.8],
  keys: [
    [0.0, {}],
    [0.7, { ...REACH, '+spine': [0.04, 0, 0], '+head': [0.02, 0, 0.04] }],                       // she looks at you, the hand comes up
    [1.4, { ...CUP, '+spine': [0.08, 0, 0], '+upperChest': [0.03, 0, 0], '+head': [0, 0, 0.1] }],   // your cheek in her hand
    [2.1, { ...CUP, '+spine': [0.16, 0, 0], '+upperChest': [0.06, 0, 0], '+head': [-0.04, 0.04, 0.2] }],  // and in, head tipped
    [3.2, { ...CUP, '+spine': [0.17, 0, 0], '+upperChest': [0.06, 0, 0], '+head': [-0.05, 0.04, 0.21] }], // the kiss
    [3.9, { ...REACH, '+spine': [0.06, 0, 0], '+head': [0.06, 0, 0.08] }],                       // easing back
    [4.8, { '+head': [0.04, 0, 0.04] }],
  ],
  expr: { blush: [[0, 0.2], [1.4, 0.5], [3.2, 0.8], [4.8, 0.6]],
          blink: [[0, 0], [1.8, 0], [2.2, 1], [3.3, 1], [3.6, 0]],                // eyes close as she leans in
          ou: [[0, 0], [1.9, 0], [2.2, 0.7], [3.2, 0.7], [3.4, 0]],             // the kiss
          relaxed: [[0, 0.2], [2, 0.5], [4.8, 0.3]], happy: [[0, 0.2], [3.4, 0.1], [4.0, 0.6], [4.8, 0.5]] },
};
