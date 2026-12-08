// bend_over: made in the pose studio (portrait/viewer/studio.js). Hands flat on her
// backside: the forearm rolls the hand over (lower arm x), the elbow only bends
// as a hinge (no lower arm z), both sides mirrored.
// lewd, teasing: bends right over with her back to you, hands on her backside
export default {
  dur: 9.0,
  fade: [1.3, 1.4],
  keys: [
    [0, {"+spine": [1.0, 0.0, 0.0], "+chest": [0.24, 0.0, 0.0], "+upperChest": [0.25, 0.0, 0.0], "+neck": [-0.3, 0.0, 0.0], "+head": [-0.45, 0.0, 0.0], "rightUpperArm": [-0.674, 1.714, 1.79], "rightLowerArm": [-2.359, -0.041, 0.0], "leftUpperArm": [-0.674, -1.714, -1.79], "leftLowerArm": [-2.359, 0.041, -0.0], "rightUpperLeg": [0.0, 0.0, -0.08], "leftUpperLeg": [0.0, 0.0, 0.08], "rightHand": [0.249, 0.23, 0.337], "leftHand": [0.249, -0.23, -0.337]}],
    [2.6, {"+upperChest": [0.28, 0.0, 0.0]}],
    [4.2, {"+upperChest": [0.24, 0.0, 0.0]}],
    [5.8, {"+upperChest": [0.28, 0.0, 0.0]}],
    [7.4, {"+upperChest": [0.25, 0.0, 0.0]}],
    [9.0, {"+spine": [1.0, 0.0, 0.0], "+chest": [0.24, 0.0, 0.0], "+upperChest": [0.25, 0.0, 0.0], "+neck": [-0.3, 0.0, 0.0], "+head": [-0.45, 0.0, 0.0], "rightUpperArm": [-0.674, 1.714, 1.79], "rightLowerArm": [-2.359, -0.041, 0.0], "leftUpperArm": [-0.674, -1.714, -1.79], "leftLowerArm": [-2.359, 0.041, -0.0], "rightUpperLeg": [0.0, 0.0, -0.08], "leftUpperLeg": [0.0, 0.0, 0.08], "rightHand": [0.249, 0.23, 0.337], "leftHand": [0.249, -0.23, -0.337]}],
  ],
  expr: {"blush": [[0, 0.5], [1.0, 1], [7.6, 1], [9.0, 0.6]], "relaxed": [[0, 0], [1.3, 0.45], [7.6, 0.45], [9.0, 0.1]], "happy": [[0, 0], [1.5, 0.25], [7.6, 0.25], [9.0, 0.1]]},
  about: "lewd, teasing: bends right over with her back to you, hands on her backside",
  offer: ['aroused'],   // offered to her as a [tag] in these moods (tags mode)
  keywords: ["bends over", "bends right over", "bends over for you", "sticks her butt out", "presents herself"],
  private: true,
  lewd: true,
  full: true,
  touch: ["back", "butt"],
  moods: ["aroused"],
  tail_up: 0.9,
  face: "away",      // back square to you from wherever you look (was a fixed 2.2 turn to her left)
};
