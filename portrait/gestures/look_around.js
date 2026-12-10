// look_around: glances off to one side, then the other, then back to you -
// taking in the room. A small idle that makes her feel present.
const LOOK = (y, x = 0) => ({ '+head': [x, y, 0], '+neck': [0, y * 0.35, 0], '+spine': [0, y * 0.12, 0] });

export default {
  keywords: ["looks around", "glances around", "looks about"],
  about: "curious, taking in the room: glances to one side, then the other, then back",
  idle: ['cool', 'neutral', 'warm', 'focused', 'calm'],
  dur: 5.0, fade: [0.5, 0.7],
  keys: [
    [0.0, LOOK(0)],
    [0.7, LOOK(0.45, -0.04)], [1.8, LOOK(0.48, -0.05)],
    [2.6, LOOK(-0.4, 0.02)], [3.7, LOOK(-0.42, 0.03)],
    [4.4, LOOK(0)], [5.0, LOOK(0)],
  ],
  expr: { blink: [[0, 0], [0.55, 0], [0.62, 1], [0.7, 0], [2.45, 0], [2.52, 1], [2.6, 0]] },
};
