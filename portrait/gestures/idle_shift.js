// idle_shift: standing a while, she settles her weight onto one leg, the other knee
// softening, a slight counter-lean through her body, then back. weight_shift's pose
// at about a third, slow in and out: something she does without meaning to, not a
// pose for you. left: the copy onto the other leg.
const POSE = {
  hips: [0.02, -0.006, 0],
  leftUpperLeg: [0, 0, -0.032], leftLowerLeg: [0.014, 0, 0], leftFoot: [0, 0, 0.032],   // feet stay put
  rightUpperLeg: [-0.13, 0.05, 0.075], rightLowerLeg: [0.24, 0, 0], rightFoot: [-0.085, 0, -0.035],
  '+spine': [0, 0.025, 0.04], '+head': [0.01, -0.02, 0.05],
};

export default {
  idle: true,
  left: true,
  dur: 6, fade: [1.4, 1.6],
  keys: [[0, POSE], [3, { ...POSE, '+head': [0.01, -0.03, 0.06] }], [6, POSE]],
};
