// Shared by the plush gestures: her moon-cat plush (portrait/props/plush.glb,
// life/plushie.py) held to her chest, a hand on each side of it, fingers round its front.
// Posed against the VRoid body (Luna and Sora share the skeleton) so her hands sit on
// its sides instead of sinking into it; where it sits in her hand is props.js.
import { both, fingers } from './_pose.js';

export const HUG = { ...both({ rightUpperArm: [0.151, 0.469, 0.931], rightLowerArm: [0, 1.969, 0, -0.396], rightHand: [-0.004, -0.02, -0.39], ...fingers('right', 0.4) }) };
export const REACH = both({ rightUpperArm: [0, 0.45, 1.1], rightLowerArm: [0, 0.9, 0], rightHand: [-0.2, 0, 0.1], ...fingers('right', 0.3) });
export const REST = both({ rightUpperArm: [0, 0.05, 1.22], rightLowerArm: [0, 0.22, 0], rightHand: [0, 0, 0.08], ...fingers('right', 0.2) });
