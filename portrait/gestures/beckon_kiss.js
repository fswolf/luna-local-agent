// beckon_kiss: a come-hither curl of the finger, a wink... then she blows
// you a kiss. Two gestures chained (see chain in viewer/gestures.js).
export default {
  chain: ['sultry_beckon', 'blow_kiss'],
  keywords: ["beckons and blows a kiss", "come here, mwah"],
  about: "flirty, teasing, wants you closer: beckons you over with a finger, winks, then blows you a kiss",
  offer: ['loving', 'aroused'],   // offered to her as a [tag] in these moods (tags mode)
  idle: ['slightly aroused'],   // only with some arousal there (studio: Details)
  private: true,      // never from stream chat
  touch: ['mouth', 'chest'], moods: ['loving'],      // the very warm row: the lead-up to arousal
};
