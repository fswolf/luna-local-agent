// masturbate: touch_self for 20 s (twice through) into pant - a sweat drop
// as she catches her breath, then hearts. Aroused and up; she does it when she
// writes it. The sound (moan-orgasm.mp3, 27.5 s) builds with her and
// peaks about 19 s in, as the second touch_self ends.
export default {
  chain: ['touch_self', 'touch_self', 'pant'],
  sound: 'moan-orgasm',
  lights: [[0, 0], [3, 0.3], [12, 0.6], [17.5, 1.0], [19.3, 1.4], [21, 0.5], [26, 0.15]],   // her light strips throb with it (build, peak, fade)
  emote: [{ name: 'sweat', at: 20 }, { name: 'hearts', at: 23.2 }],   // hearts once the sweat drop is gone
  keywords: ["masturbat", "pleasures herself", "gets herself off", "touches herself until", "rubs herself",
             "brings herself", "strokes herself", "stroking herself", "rubbing herself", "working herself",
             "hand moving between her legs", "hand still moving between her legs", "fingers working faster"],
  about: "lewd, heated: touches herself until she's spent, then out of breath",
  offer: ['aroused'],   // offered to her as a [tag] in these moods (tags mode)
  private: true,      // never from stream chat
  lewd: true,         // only while aroused (moods.json "lewd" bands); never on a stream with lewd off
  touch: ['groin'], moods: ['aroused'],
};
