// climax: touch_self building into pant - she peaks, then is left out of
// breath, bent over, and gets it back with a long sigh. Two gestures chained;
// the sound (moan-climax.mp3) is the loudest 11 s of the old touch-self.mp3,
// fading as she recovers. In the aroused pool with the rest of the lewd ones.
export default {
  chain: ['touch_self', 'pant'],
  peak: true,           // takes over from masturbate or touch_self, and nothing takes over from it
  sound: 'moan-climax',
  lights: [[0, 0], [3, 0.4], [8, 0.9], [9.5, 1.4], [11, 0.5], [16, 0.15]],   // her light strips throb with it (build, peak, fade)
  keywords: ["climax", "orgasm", "comes undone", "comes hard", "cums", "cumming", "shudders and moans",
             "reaches her peak", "over the edge"],
  about: "lewd, heated: peaks, then left out of breath",
  offer: ['aroused'],   // offered to her as a [tag] in these moods (tags mode)
  private: true,      // never from stream chat
  lewd: true,         // only while aroused (moods.json "lewd" bands); never on a stream with lewd off
  touch: ['groin'], moods: ['aroused'],
};
