"""2026-12-01: what she's offered as a [tag], and what she idles into, is each
gesture file's own (offer: [...], idle: [...], the studio's Details tab) -
not a list in life/gestures.py, and not split between the files and
agent/moods.json."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

from life import gestures  # noqa: E402
from web import gesture_files  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _moods_json():
    with open(os.path.join(ROOT, "agent", "moods.json"), encoding="utf-8") as f:
        return json.load(f)


def _mood_names():
    m = _moods_json()
    arousal = {b["word"] for side in ("aroused", "put_off") for b in m["arousal"][side]}
    return set(m["states"]) | arousal | set(m["grudge"]["row"])


class Reading(unittest.TestCase):
    def test_names_in(self):
        f = gestures._names_in
        self.assertEqual(f("  idle: ['warm', \"Happy\"],   // x", "idle"), ["warm", "happy"])
        self.assertIs(f("  idle: true,", "idle"), True)
        self.assertEqual(f("  about: 'x',", "idle"), [])
        self.assertEqual(f("  offer: [],", "offer"), [])
        self.assertEqual(f("  // idle: ['warm']\n  offer: ['sad'],", "offer"), ["sad"])

    def test_as_names(self):
        self.assertIs(gestures.as_names(True), True)
        self.assertEqual(gestures.as_names("Warm"), ["warm"])
        self.assertEqual(gestures.as_names(["Sad", " ", "hurt"]), ["sad", "hurt"])
        self.assertEqual(gestures.as_names(None), [])
        self.assertEqual(gestures.as_names(3), [])
        # from before arousal was its own track: the arousal word they meant
        self.assertEqual(gestures.as_names(["lewd", "Frisky", "teasing", "heated"]), ["aroused", "very aroused"])

    def test_fits(self):
        f = gestures.fits
        self.assertEqual(f(["sad", "hurt"], ["sad", "cool"]), 2)                 # her mood by name
        self.assertEqual(f(["warm", "loving"], ["happy", "warm"]), 1)            # her band
        self.assertEqual(f(["aroused"], ["very aroused", "aroused", "slightly aroused", "loving"]), 2)
        self.assertEqual(f(["very aroused"], ["aroused", "slightly aroused", "loving"]), 0)
        self.assertEqual(f(["cool"], ["aroused", "slightly aroused", "loving"]), 0)
        self.assertEqual(f(True, ["furious", "grudge"]), 1)
        self.assertEqual(f(["any"], ["aroused"]), 1)
        self.assertEqual(f([], ["happy", "warm"]), 0)
        self.assertEqual(f(["warm", "loving"], ["loving"]), 1)   # the loving mood is its band's, no more
        self.assertEqual(f(["lewd"], ["aroused", "loving"]), 2)  # an old tag


class TheFiles(unittest.TestCase):
    """The real gesture files, as they ship."""

    def setUp(self):
        gestures._files["at"] = 0.0
        self.found = gestures.builtin()

    def test_read_from_the_files(self):
        self.assertEqual(self.found["cry"]["offer"], ["sad", "hurt"])
        self.assertEqual(self.found["hug"]["offer"], ["warm", "loving"])
        self.assertIn("annoyed", self.found["look_hand"]["idle"])
        self.assertIn("warm", self.found["look_hand"]["idle"])
        self.assertEqual(self.found["sulk"]["offer"], [])            # a state, not a tag (sulk.js)

    def test_every_word_is_a_band_or_a_mood(self):
        known = set(gestures.BANDS) | _mood_names() | {"any"}
        for name, g in self.found.items():
            for field in ("offer", "idle"):
                if isinstance(g[field], list):
                    self.assertFalse(set(g[field]) - known, f"{name}.js {field}: {set(g[field]) - known}")

    def test_offered_ones_have_an_about(self):
        for name, g in self.found.items():
            if g["offer"]:
                self.assertTrue(g["about"], f"{name}.js is offered but has no about, so she's never given it")

    def test_nothing_lost_moving_the_mood_idles(self):
        """agent/moods.json's idle lists (before 2026-12-01) are the gesture files' now.
        The loving mood's shy is the loving band's now: 'loving' in a list is the band."""
        before = {"sad": ["hands_on_chest"], "annoyed": ["look_hand"], "mad": ["look_hand"], "tired": ["stretch"],
                  "calm": ["standing_split", "finger_fidget", "look_around", "music_sway"], "focused": ["look_hand", "finger_fidget", "look_around"],
                  "sleepy": ["stretch"], "happy": ["tuck_hair", "bounce", "music_sway"],
                  "excited": ["bounce", "dance"], "snug": ["shy", "stretch", "music_sway", "finger_poke"],   # finger_poke added 2026-12-15 "loving": [],
                  # 2026-12-18: cuddly, loving, flirty renamed snug, affectionate, playful, and
                  # flirty's suggestive two moved to the slightly aroused band
                  "playful": ["wink"], "slightly aroused": ["beckon_kiss", "finger_lips"],
                  "sulky": ["hands_on_chest"], "hurt": ["shrug"], "furious": ["hands_on_chest"],
                  # the lewd row's moods are arousal's bands now: teasing, frisky and
                  # heated are one pool, aroused (Ryan 2026-12-09: all of it at random)
                  # (leg_hold no longer an idle: Ryan 2026-12-10, too much to drift into)
                  "aroused": ["shy", "wink", "bounce", "look_back", "tuck_hair", "cup_breasts", "touch_self"]}
        from mind.mood import show

        for mood, names in before.items():
            with mock.patch.object(gestures, "clips", return_value=[]):
                self.assertEqual(sorted(show._idles(mood, {})), sorted(names), mood)
        self.assertIn("loving", self.found["shy"]["idle"])

    def test_the_offers_match_the_old_lists(self):
        """life/gestures.py BAND_PICKS and SAD_PICKS (before 2026-12-01), as the files say them now.
        sulk was listed for grudge but never offered (no about, on purpose: sulk.js)."""
        before = {"grudge": ["huff", "step_back", "shrug"],
                  "cool": ["shrug", "huff", "explain", "wave", "step_back"],
                  "neutral": ["wave", "shrug", "explain", "bounce", "surprise", "giggle", "shy", "bend_forward", "finger_fidget",
                              "finger_poke"],  # added 2026-12-15
                  "warm": ["wave", "hug", "giggle", "bounce", "shy", "wink", "bend_forward", "surprise", "shrug",
                           "finger_poke"],  # added 2026-12-15
                  "loving": ["hug", "blow_kiss", "giggle", "shy", "wink", "beckon_kiss", "bounce", "wave",
                             "lean_kiss", "finger_poke"],  # added 2026-12-10, 2026-12-15
                  "aroused": ["sultry_beckon", "beckon_kiss", "blow_kiss", "look_back", "bend_over", "touch_self", "wink", "shy",
                             "climax", "masturbate", "hand_stroke", "finger_lips",  # added 2026-12-09
                             "lean_kiss"],  # added 2026-12-10 (tremble too, which is shiver now: not lewd)
                  "sad": ["cry", "hands_on_chest"], "hurt": ["cry", "hands_on_chest"]}
        for key, names in before.items():
            got = sorted(n for n, g in self.found.items() if key in g["offer"])
            self.assertEqual(got, sorted(names), key)

    def test_moods_json_has_no_idle_left(self):
        self.assertFalse([k for k, v in _moods_json()["states"].items() if "idle" in v])


class Offered(unittest.TestCase):
    def offered(self, tags, files=None, clips=(), limit=8, lewd=False, private=True):
        files = files or {}
        found = {n: dict({"about": "x", "private": False, "lewd": False, "full": False, "offer": []}, **g)
                 for n, g in files.items()}
        with mock.patch.object(gestures, "builtin", return_value=found), \
                mock.patch.object(gestures, "clips", return_value=list(clips)), \
                mock.patch.object(gestures, "_tags", return_value=tags), \
                mock.patch.object(gestures, "_lewd_ok", return_value=lewd):
            return gestures.offered(private=private, limit=limit)

    def test_mood_by_name_first_then_the_most_specific(self):
        files = {"wave": {"offer": ["cool", "neutral", "warm", "loving"]}, "hug": {"offer": ["warm", "loving"]},
                 "cry": {"offer": ["sad"]}, "wink": {"offer": ["warm"]}}
        self.assertEqual(self.offered(["happy", "warm"], files), ["wink", "hug", "wave"])
        self.assertEqual(self.offered(["sad", "cool"], files), ["cry", "wave"])

    def test_arousal_and_the_mood_by_name_come_first(self):
        files = {"hug": {"offer": ["warm", "loving"]}, "kiss": {"offer": ["aroused"]},
                 "pant": {"offer": ["very aroused"], "lewd": True}}
        aroused = ["aroused", "slightly aroused", "loving"]
        self.assertEqual(self.offered(aroused, files, lewd=True), ["kiss", "hug"])
        very = ["very aroused", "aroused", "slightly aroused", "loving"]
        self.assertEqual(self.offered(very, files, lewd=True), ["pant", "kiss", "hug"])

    def test_a_short_mood_is_topped_up_with_unsorted_ones_only(self):
        files = {"huff": {"offer": ["grudge"]}, "hug": {"offer": ["warm"]}, "boop": {}, "lick": {"lewd": True},
                 "tease": {"lewd": True, "offer": ["aroused"]}}
        self.assertEqual(self.offered(["furious", "grudge"], files), ["huff", "boop"])     # not hug, never a lewd one
        self.assertEqual(self.offered(["aroused", "loving"], files, lewd=True), ["tease", "boop", "lick"])

    def test_lewd_ones_only_while_lewd(self):
        files = {"tease": {"lewd": True, "offer": ["aroused"]}, "kiss": {"offer": ["aroused"], "private": True},
                 "quiet": {"offer": ["aroused"], "about": ""}}
        # tame, or not in a lewd band: mood.lewd() is false
        self.assertEqual(self.offered(["aroused", "loving"], files, lewd=False), ["kiss"])
        self.assertEqual(self.offered(["aroused", "loving"], files, lewd=True, private=False), ["tease"])

    def test_true_and_any_fit_every_mood(self):
        files = {"nod": {"offer": True}, "hug": {"offer": ["warm"]}}
        self.assertEqual(self.offered(["happy", "warm"], files), ["hug", "nod"])
        self.assertEqual(self.offered(["furious", "grudge"], files), ["nod"])

    def test_a_clips_offer(self):
        clips = [{"name": "twirl", "about": "x", "offer": "warm"}, {"name": "sway", "about": "x", "offer": ["sad"]}]
        self.assertEqual(self.offered(["happy", "warm"], {}, clips), ["twirl"])
        self.assertEqual(self.offered(["sad", "cool"], {}, clips), ["sway"])

    def test_the_limit(self):
        files = {f"g{i}": {"offer": ["warm"]} for i in range(12)}
        self.assertEqual(len(self.offered(["happy", "warm"], files, limit=8)), 8)
        self.assertEqual(self.offered(["happy", "warm"], files, limit=0), [])


class MoodIdles(unittest.TestCase):
    def test_idles_for(self):
        found = {"stretch": {"idle": ["cool", "sleepy"]}, "bounce": {"idle": True}, "nod": {"idle": []}}
        clips = [{"name": "sway", "idle": ["Sleepy"]}, {"name": "spin", "idle": True}, {"name": "stretch", "idle": ["sleepy"]}]
        with mock.patch.object(gestures, "builtin", return_value=found), \
                mock.patch.object(gestures, "clips", return_value=clips):
            self.assertEqual(gestures.idles_for("Sleepy"), ["stretch", "sway"])
            self.assertEqual(gestures.idles_for("cool"), [])          # a band: the page's everyday idles, not a mood's own
            self.assertEqual(gestures.idles_for(""), [])

    def test_moods_json_and_the_files_together(self):
        from mind.mood import show

        with mock.patch.object(gestures, "idles_for", return_value=["stretch", "yawn"]):
            self.assertEqual(show._idles("sleepy", {"idle": ["yawn", "nap"]}), ["yawn", "nap", "stretch"])
        with mock.patch.object(gestures, "idles_for", side_effect=OSError):
            self.assertEqual(show._idles("sleepy", {"idle": ["nap"]}), ["nap"])

    def test_the_portrait_gets_them(self):
        from mind import mood
        from mind.mood import show

        with mock.patch.object(show, "_view", return_value=("sleepy",)), \
                mock.patch.object(show, "_arousal", return_value=(0, {})), \
                mock.patch.object(show, "_intensity", return_value=1.0), \
                mock.patch.object(show, "_state", return_value={"idle": ["nap"]}), \
                mock.patch.object(gestures, "idles_for", return_value=["stretch"]), \
                mock.patch("config.MOOD_ENABLED", True), mock.patch("config.MOOD_GESTURES", True, create=True):
            self.assertEqual(mood.idle(), ["nap", "stretch"])
        # aroused: arousal's own first (the band's idle, files naming its words), then the mood's
        with mock.patch.object(show, "_view", return_value=("sleepy",)), \
                mock.patch.object(show, "_arousal", return_value=(2, {"idle": ["sway"]})), \
                mock.patch.object(show, "_chain", return_value=["aroused", "slightly aroused"]), \
                mock.patch.object(show, "_intensity", return_value=1.0), \
                mock.patch.object(show, "_state", return_value={"idle": ["nap"]}), \
                mock.patch.object(gestures, "idles_for", side_effect=lambda t: {"aroused": ["wink"], "sleepy": ["stretch"]}.get(t, [])), \
                mock.patch("config.MOOD_ENABLED", True), mock.patch("config.MOOD_GESTURES", True, create=True):
            self.assertEqual(mood.idle(), ["sway", "wink", "nap", "stretch"])
        with mock.patch("config.MOOD_GESTURES", False, create=True):
            self.assertEqual(mood.idle(), [])                                   # mood.gestures off: none


class StudioSave(unittest.TestCase):
    K = [[0, {"rightHand": [0, 0, 0]}]]

    def text(self, **extra):
        return gesture_files.gesture_file(dict({"name": "s", "keys": self.K}, **extra))[1]

    def test_offer_and_mood_names(self):
        t = self.text(offer=["warm", "Sad", "nope"], idle=["aroused", "very aroused", "hapy"])
        self.assertIn('offer: ["warm", "sad"]', t)
        self.assertIn('idle: ["aroused", "very aroused"]', t)
        # old tags are saved as the arousal words they meant
        self.assertIn('idle: ["aroused", "very aroused"]', self.text(idle=["lewd", "heated"]))
        self.assertIn('moods: ["aroused"]', self.text(moods=["lewd", "frisky"], touch=["legs"]))
        self.assertEqual(gesture_files.dropped_moods({"offer": ["warm", "Sad", "nope"], "idle": ["hapy"]}), ["hapy", "nope"])
        self.assertIn("offer: true", self.text(offer=["any"]))
        self.assertNotIn("offer", self.text(offer=[]))
        self.assertNotIn("offer", self.text(offer=["nope"]))

    def test_fields_the_form_doesnt_show_are_kept(self):
        t = self.text(sob=True, bpm=120, prop_off=4.8, place={"at": [0.1, 0, 0], "turn": [1, 2, 3]})
        self.assertIn("sob: true", t)
        self.assertIn("bpm: 120,", t)
        self.assertIn("prop_off: 4.8", t)
        self.assertIn('place: {"at": [0.1, 0.0, 0.0], "turn": [1.0, 2.0, 3.0]}', t)
        t = self.text(bpm=9999, place={"at": [1]}, sob="yes")
        self.assertIn("bpm: 300,", t)
        self.assertNotIn("place", t)
        self.assertNotIn("sob", t)

    def test_every_real_gesture_survives_a_round_trip(self):
        """What the studio sends for a file it opened (every field, the form's and
        the carried ones) writes the same settings back: nothing dropped on save."""
        import shutil
        import subprocess

        node = shutil.which("node")
        if not node:
            self.skipTest("no node")
        script = r"""
const fs = require('fs'), path = require('path');
(async () => {
  const dir = process.argv[1], out = {};
  for (const f of fs.readdirSync(dir).filter(f => f.endsWith('.js') && !f.startsWith('_'))) {
    const g = (await import(path.join(dir, f))).default;
    if (g.chain || g.view != null || !Array.isArray(g.keys)) continue;
    out[f.slice(0, -3)] = JSON.parse(JSON.stringify(g));
  }
  process.stdout.write(JSON.stringify(out));
})();
"""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            for f in os.listdir(os.path.join(ROOT, "portrait", "gestures")):
                if f.endswith(".js"):
                    shutil.copy(os.path.join(ROOT, "portrait", "gestures", f), tmp)
            with open(os.path.join(tmp, "package.json"), "w") as f:
                f.write('{"type": "module"}')
            run = subprocess.run([node, "-e", script, tmp], capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            files = json.loads(run.stdout)
        self.assertGreater(len(files), 40)
        for name, g in files.items():
            text = gesture_files.gesture_file(dict(g, name=name))[1]
            for field in g:
                if field in ("keys", "expr", "fade", "dur") or g[field] in ([], {}, False, None):
                    continue
                self.assertRegex(text, rf"(?m)^  {field}: ", f"{name}.js: {field} is lost when the studio saves it")


if __name__ == "__main__":
    unittest.main()
