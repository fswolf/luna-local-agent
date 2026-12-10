// recoil: "ew, no." Arousal dropped into put off (enter: played once as it
// gets there), or a touch on her face while put off: she jerks back from you,
// right hand up by her mouth, head turned away, face screwed up.
import { open } from './_pose.js';

// surprise.js's right arm (hand up at her upper chest), the hand turned in
// by her mouth
const HAND = { rightUpperArm: [-0.2, 0.5, 0.7], rightLowerArm: [0, 2.25, 0.2, -1.35], rightHand: [0, 0.6, -0.5], ...open('right') };
const BACK = { hips: [0, 0.01, -0.03], '+spine': [-0.1, 0.12, 0], '+upperChest': [-0.05, 0.05, 0],
               '+head': [-0.08, 0.45, 0.08], '+rightShoulder': [0, 0, -0.08], '+leftShoulder': [0, 0, 0.08] };

export default {
  about: "disgusted, grossed out, put off: jerks back, a hand up by her mouth, turns her face away, ew",
  offer: ['put off'],          // offered to her as a [tag] while put off (tags mode)
  enter: ['put off'],          // played once when the mood drops into put off
  keywords: ["recoils", "grimaces", "pulls back", "ew", "eww", "🤢", "🤮"],
  touch: ['head', 'nose', 'mouth'], moods: ['put off'],
  dur: 2.6, fade: [0.12, 0.7],
  keys: [
    [0.0, {}],
    [0.2, { ...HAND, ...BACK }],                                             // the jerk back
    [0.7, { ...HAND, ...BACK, '+head': [-0.06, 0.55, 0.1] }],
    [2.0, { ...HAND, ...BACK, hips: [0, 0, -0.02], '+head': [-0.04, 0.5, 0.08] }],
    [2.6, { '+spine': [-0.03, 0.05, 0], '+head': [0, 0.2, 0.03] }],
  ],
  expr: { angry: [[0, 0], [0.2, 0.55], [2.0, 0.5], [2.6, 0.25]],
          sad:   [[0, 0], [0.2, 0.2], [2.6, 0.1]],
          ih:    [[0, 0], [0.2, 0.5], [1.6, 0.4], [2.6, 0]],                // the grimace
          blink: [[0, 0], [0.2, 0.45], [2.0, 0.35], [2.6, 0]] },             // eyes narrowed
};
