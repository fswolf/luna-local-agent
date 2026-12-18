// bend_over: made in the pose studio's format. Bends forward from the hips (upper legs kept upright under her,
// her back nearly straight, so her bum goes out behind her), and her hands rest
// flat on her cheeks, fingers down. The arms and hands were solved against the
// sora model in the pose studio's terms (palm on the cheek, fingertips toward the
// thigh); both sides mirrored. Before 2026-12-17 the bend was all in her spine
// with the legs straight up, and the forearms were twisted round (lower arm x
// -2.36), which turned the elbows inside out.
// lewd, teasing: bends right over with her back to you, hands on her backside
export default {
  dur: 9.0,
  fade: [1.3, 1.4],
  keys: [
    [0, {"+hips": [1.0, 0.0, 0.0], "+spine": [0.15, 0.0, 0.0], "+upperChest": [0.0, 0.0, 0.0], "+neck": [-0.35, 0.0, 0.0], "+head": [-0.35, 0.0, 0.0], "rightUpperLeg": [-1.0, 0.0, -0.06], "leftUpperLeg": [-1.0, 0.0, 0.06], "rightUpperArm": [0.243, 0.229, 1.6], "rightLowerArm": [0.0, 0.211, 0.0], "rightHand": [-0.695, 0.188, -0.028], "leftUpperArm": [0.243, -0.229, -1.6], "leftLowerArm": [0.0, -0.211, 0.0], "leftHand": [-0.695, -0.188, 0.028]}],
    [2.6, {"+upperChest": [0.02, 0.0, 0.0]}],
    [4.2, {"+upperChest": [0.0, 0.0, 0.0]}],
    [5.8, {"+upperChest": [0.02, 0.0, 0.0]}],
    [7.4, {"+upperChest": [0.0, 0.0, 0.0]}],
    [9.0, {"+hips": [1.0, 0.0, 0.0], "+spine": [0.15, 0.0, 0.0], "+upperChest": [0.0, 0.0, 0.0], "+neck": [-0.35, 0.0, 0.0], "+head": [-0.35, 0.0, 0.0], "rightUpperLeg": [-1.0, 0.0, -0.06], "leftUpperLeg": [-1.0, 0.0, 0.06], "rightUpperArm": [0.243, 0.229, 1.6], "rightLowerArm": [0.0, 0.211, 0.0], "rightHand": [-0.695, 0.188, -0.028], "leftUpperArm": [0.243, -0.229, -1.6], "leftLowerArm": [0.0, -0.211, 0.0], "leftHand": [-0.695, -0.188, 0.028]}],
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
