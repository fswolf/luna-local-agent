// lip_bite: caught out - she bites her lip and looks away and down, shoulders
// coming up a little, a blush. Small and quick: the first flutter of interest.
export default {
  keywords: ["bites her lip", "biting her lip", "looks away, blushing"],
  about: "a first flutter of interest, flustered and a little turned on: bites her lip and looks away",
  offer: ['slightly aroused'],
  touch: ['neck', 'chest', 'tummy'], moods: ['slightly aroused'],
  dur: 2.6, fade: [0.35, 0.6],
  keys: [
    [0.0, { '+head': [0.12, 0.32, 0.06], '+neck': [0.04, 0.1, 0], '+rightShoulder': [0, 0, -0.05], '+leftShoulder': [0, 0, 0.05] }],
    [1.4, { '+head': [0.15, 0.36, 0.08], '+neck': [0.05, 0.12, 0], '+rightShoulder': [0, 0, -0.06], '+leftShoulder': [0, 0, 0.06] }],
    [2.6, { '+head': [0.1, 0.25, 0.05], '+neck': [0.03, 0.08, 0] }],
  ],
  expr: { blush: [[0, 0.3], [0.8, 0.75], [2.6, 0.6]], ih: [[0, 0], [0.3, 0.35], [2.1, 0.35], [2.6, 0.1]],
          blink: [[0, 0], [0.4, 0.45], [2.2, 0.45], [2.6, 0]], happy: 0.15 },
};
