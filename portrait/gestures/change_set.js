// change_set: her free time picked another underwear set (portrait.js changeSet).
// She turns her back to you, thumbs in her waistband, bends as if pushing them
// down, and straightens up again; the new set's pictures go on at swap_at, while
// she's bent over with her back to you. Rough first pass from bottoms_off's moves
// (no stepping out); refine it in the pose studio. No about or keywords: only
// changeSet plays it.
import bottoms from './bottoms_off.js';

const [thumbs, bend, low, , , , rest] = bottoms.keys.map(k => k[1]);
const up = { ...bend, hips: [0, 0, 0] };

export default {
  dur: 5,
  fade: [0.6, 0.8],
  face: 'away',
  keys: [[0.6, thumbs], [1.4, bend], [2.2, low], [3.0, up], [3.7, thumbs], [4.5, rest], [5, rest]],
  expr: { relaxed: [[0, 0], [1, 0.3], [5, 0.2]], blush: [[1.5, 0], [2.4, 0.3], [5, 0.15]] },
  private: true,
  swap_at: 2.2,
};
