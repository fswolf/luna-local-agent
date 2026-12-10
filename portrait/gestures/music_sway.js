// music_sway: a calm song on - she sways side to side with it, weight from one
// hip to the other, shoulders and head following a beat behind. Played on calm
// music in place of a dance (portrait.js musicDance), at the song's tempo (bpm).
const SIDE = s => ({ hips: [0.025 * s, 0, 0], '+hips': [0, 0, -0.04 * s], '+spine': [0, 0, 0.05 * s],
                     '+upperChest': [0, 0, 0.03 * s], '+head': [0, 0.03 * s, 0.07 * s],
                     '+rightShoulder': [0, 0, -0.03 * Math.max(s, 0)], '+leftShoulder': [0, 0, -0.03 * Math.min(s, 0)] });

export default {
  keywords: ["sways", "swaying", "sways to the music", "hums along"],
  about: "relaxed, enjoying a calm song: sways gently side to side to it",
  idle: ['happy', 'calm', 'cuddly'],
  bpm: 90,                          // 8 beats a loop: half a sway per two beats
  dur: 5.33, fade: [0.8, 0.9],
  keys: [
    [0.0, SIDE(0)], [1.33, SIDE(1)], [2.67, SIDE(0)], [4.0, SIDE(-1)], [5.33, SIDE(0)],
  ],
  expr: { relaxed: 0.45, happy: 0.25, blink: [[0, 0], [1.0, 0.3], [4.4, 0.3], [5.33, 0]] },
};
