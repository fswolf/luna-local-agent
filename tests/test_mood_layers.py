"""Arousal, the track beside the grid (-1 put off .. +1 aroused), and the
grudge row (hostile while cool). The appraisal is faked - no model calls.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

import config  # noqa: E402
from mind import mood  # noqa: E402


def appraised(rating=0, energy=0, warmth=0, feeling=None, flirt=0):
    return mock.patch("mind.mood.appraise._appraise", return_value=(rating, energy, warmth, feeling, flirt))


class Layers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            mock.patch.object(config, "MOOD_ENABLED", True),
            mock.patch.object(config, "MOOD_INTENSITY", 1.0, create=True),
            mock.patch.object(config, "MOOD_WALK_AWAY", False, create=True),
            mock.patch("mind.mood.saving.STATE_FILE", os.path.join(self.tmp.name, "mood.json")),
            mock.patch("mind.mood.show._announce", lambda: None),
            mock.patch("mind.mood.exchange._feel", lambda f: None),
            mock.patch("mind.mood.exchange._compliment", lambda r, f: None),
        ]
        for p in self.patches:
            p.start()
        mood.reset()
        mood._label = ""
        mood._affection_recent = 0.0

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def exchange(self, **kw):
        with appraised(**kw):
            mood._apply_exchange("hi", "hello", "model")

    # -- arousal ------------------------------------------------------------
    def test_bands_both_ways(self):
        for value, word in ((0.0, ""), (0.2, "slightly aroused"), (0.5, "aroused"), (0.9, "very aroused"),
                            (-0.2, "slightly put off"), (-0.5, "put off"), (-0.9, "very put off")):
            mood.reset()
            mood.set_mood(warmth=0.5, arousal=value)
            self.assertEqual(mood.layers()["arousal_band"], word, value)

    def test_the_emotion_and_arousal_dont_overwrite_each_other(self):
        mood.set_mood(energy=-0.6, warmth=0.5, arousal=0.2)        # sleepy, slightly aroused
        self.assertEqual(mood.label(), "sleepy")
        self.assertEqual(mood.layers()["arousal_band"], "slightly aroused")
        self.assertEqual(mood.header(), "sleepy")       # the header on every page shows the emotion alone
        mood.set_mood(arousal=-0.5)
        self.assertEqual((mood.label(), mood.layers()["arousal_band"]), ("sleepy", "put off"))

    def test_aroused_is_lewd_and_layered_on_the_emotion(self):
        mood.set_mood(energy=0.0, warmth=0.5, arousal=0.8)
        self.assertEqual(mood.label(), "happy")                  # the emotion stays the emotion
        self.assertTrue(mood.lewd())
        face = mood.face()
        self.assertEqual(face["happy"], 0.3)                     # happy's own face...
        self.assertEqual(face["blush"], 0.85)                    # ...with very aroused's over it
        self.assertEqual(mood.emote(), "hearts")
        mood.set_mood(energy=-0.6)
        self.assertEqual(mood.label(), "sleepy")

    def test_allowed_with_moods_off_but_never_tame(self):
        mood.set_mood(arousal=0.0)
        self.assertFalse(mood.lewd_allowed())
        with mock.patch.object(config, "MOOD_ENABLED", False):
            self.assertFalse(mood.lewd())
            self.assertTrue(mood.lewd_allowed())             # no arousal to go by
            mood.set_tame("twitch", True)
            try:
                self.assertFalse(mood.lewd_allowed())
            finally:
                mood.set_tame("twitch", False)

    def test_hidden_arousal_reads_as_none(self):
        mood.set_mood(warmth=-0.5, arousal=0.8)
        self.assertEqual(mood.arousal(), (0.0, ""))
        self.assertEqual(mood.layers()["arousal"], 0.8)
        self.assertEqual(mood.portrait_state()["arousal"], 0.0)

    def test_tags_most_specific_first(self):
        mood.set_mood(energy=0.0, warmth=0.5, arousal=0.8)
        self.assertEqual(mood.tags(), ["very aroused", "aroused", "slightly aroused", "happy", "warm"])
        mood.set_mood(arousal=0.0)
        self.assertEqual(mood.tags(), ["happy", "warm"])
        mood.set_mood(arousal=-0.5)
        self.assertEqual(mood.tags(), ["put off", "slightly put off", "happy", "warm"])
        mood.set_mood(warmth=-0.5, grudge_minutes=20, arousal=0)
        self.assertEqual(mood.tags()[-1], "grudge")
        self.assertEqual(mood.portrait_state()["tags"], mood.tags())

    def test_slightly_aroused_has_no_look_but_a_blush(self):
        mood.set_mood(energy=0.0, warmth=0.5, arousal=0.2)
        self.assertEqual(mood.label(), "happy")
        self.assertFalse(mood.lewd())
        self.assertGreater(mood.face().get("blush", 0), 0)

    def test_a_tame_stream_shows_none(self):
        mood.set_mood(energy=0.0, warmth=0.5, arousal=0.7)
        mood.set_tame("twitch", True)
        try:
            self.assertEqual(mood.label(), "happy")
            self.assertEqual(mood.tags(), ["happy", "warm"])
            self.assertFalse(mood.lewd())
            self.assertTrue(mood.portrait_state()["tame"])
            self.assertFalse(mood.portrait_state()["row"])
            self.assertEqual(mood.portrait_state()["arousal"], 0.0)
            self.assertNotIn("aroused", mood.line())
            self.assertEqual(mood.layers()["arousal"], 0.7)      # still there underneath
        finally:
            mood.set_tame("twitch", False)
        self.assertTrue(mood.lewd())

    def test_cool_hides_aroused_but_not_put_off(self):
        mood.set_mood(warmth=-0.5, arousal=0.7)
        self.assertFalse(mood.lewd())
        self.assertEqual(mood.arousal()[1], "")
        mood.set_mood(arousal=-0.5)
        self.assertEqual(mood.arousal()[1], "put off")

    def test_flirting_builds_it_without_a_warmth_gate_faster_when_warm(self):
        mood.set_mood(warmth=0.0)
        self.exchange(flirt=1)
        cool = mood.layers()["arousal"]
        self.assertGreater(cool, 0)
        mood.reset()
        mood.set_mood(warmth=0.9)
        self.exchange(flirt=1)
        self.assertGreater(mood.layers()["arousal"], cool)
        for _ in range(3):
            self.exchange(rating=2, flirt=2)
        self.assertEqual(mood.layers()["arousal_band"], "very aroused")

    def test_compliments_alone_dont_arouse(self):
        mood.set_mood(warmth=0.9)
        for _ in range(5):
            self.exchange(rating=3, warmth=1)
        self.assertEqual(mood.layers()["arousal"], 0.0)

    def test_off_putting_drops_it_below_zero_at_once(self):
        mood.set_mood(energy=0.0, warmth=0.8, arousal=0.9)
        self.exchange(flirt=-1)
        self.assertEqual(mood.layers()["arousal_band"], "put off")
        self.assertFalse(mood.lewd())
        self.assertIn("not interested", mood.line())

    def test_put_off_eases_back_only_to_zero(self):
        mood.set_mood(warmth=0.8, arousal=-0.5)
        self.exchange(rating=0)
        self.assertGreater(mood.layers()["arousal"], -0.5)
        self.assertLess(mood.layers()["arousal"], 0)
        self.exchange(rating=2, warmth=1, flirt=2)
        self.exchange(rating=2, warmth=1, flirt=2)
        self.assertLessEqual(mood.layers()["arousal"], 0.0)       # flirting while put off only eases it
        self.exchange(flirt=2)                                     # the last of it
        self.exchange(flirt=2)
        self.assertGreater(mood.layers()["arousal"], 0.0)          # from zero, it builds again

    def test_hostility_puts_her_off(self):
        mood.set_mood(energy=0.0, warmth=0.8, arousal=0.9)
        self.exchange(warmth=-1)
        self.assertLess(mood.layers()["arousal"], 0)
        self.assertFalse(mood.lewd())
        self.assertLess(mood.state()[2], 0.5)

    def test_no_arousal_in_a_grudge(self):
        mood.set_mood(warmth=-0.5, grudge_minutes=20)
        mood.set_mood(arousal=0.8)
        self.assertLessEqual(mood.layers()["arousal"], 0.0)
        self.exchange(flirt=2)
        self.assertLessEqual(mood.layers()["arousal"], 0.0)

    def test_a_cooler_warmth_doesnt_wipe_it(self):
        mood.set_mood(warmth=0.8, arousal=0.8)
        mood._nudge(warmth=-0.6)
        self.assertEqual(mood.layers()["arousal"], 0.8)

    def test_no_fade_per_turn(self):
        mood.set_mood(warmth=0.8, arousal=0.5)
        mood.note_turn()
        self.assertAlmostEqual(mood.layers()["arousal"], 0.5, places=2)

    def test_the_scene_holds_it_until_it_moves_on(self):
        mood.set_mood(warmth=0.8)
        self.exchange(flirt=2)
        self.assertGreater(mood.layers()["held"], 0)
        for _ in range(2):
            self.exchange(rating=0)
        self.assertGreater(mood.layers()["held"], 0)
        self.exchange(rating=0)                     # the third ordinary message: the scene is over
        self.assertEqual(mood.layers()["held"], 0)

    def test_a_finish_takes_most_of_it_and_ends_the_scene(self):
        # 2026-12-18: only time and three ordinary messages wound it down,
        # so she stayed worked up after it was over
        mood.set_mood(warmth=0.8, energy=0.2)
        for _ in range(4):
            self.exchange(flirt=2)
        before, energy = mood.layers(), mood.state()[1]
        self.assertIn(before["arousal_band"], ("aroused", "very aroused"))
        self.exchange(flirt=3)
        after = mood.layers()
        self.assertAlmostEqual(after["arousal"], before["arousal"] * 0.25, places=1)
        self.assertEqual(after["held"], 0)
        self.assertLess(mood.state()[1], energy)

    def test_a_finish_with_nothing_built_changes_nothing_much(self):
        mood.set_mood(warmth=0.5, energy=0.2, arousal=-0.3)
        energy = mood.state()[1]
        self.exchange(flirt=3)
        self.assertAlmostEqual(mood.layers()["arousal"], -0.3, places=2)
        self.assertAlmostEqual(mood.state()[1], energy, places=1)     # nothing spent

    def test_affection_is_not_arousal(self):
        mood.set_mood(warmth=0.9)
        for _ in range(5):
            self.exchange(rating=3, flirt=0)         # hugs and cuddles: field 5 reads 0 now
        self.assertEqual(mood.layers()["arousal"], 0.0)

    def test_lines(self):
        mood.set_mood(warmth=0.45, energy=0.0)
        self.assertNotIn("aroused", mood.line())             # neither, no flirting: nothing about it
        self.exchange(flirt=1)
        mood.set_mood(arousal=0.0)
        self.assertIn("not aroused right now", mood.line())  # neither, but flirting lately
        mood._flirted_at -= 31 * 60
        self.assertNotIn("aroused", mood.line())
        mood.set_mood(arousal=0.5)
        self.assertIn("You're aroused:", mood.line())
        mood.set_mood(arousal=-0.5)
        self.assertIn("You're put off:", mood.line())
        mood.set_mood(warmth=-0.5, grudge_minutes=20)
        line = mood.line()
        self.assertIn("grudge", line)
        self.assertIn("alarms", line)

    # -- grudge -------------------------------------------------------------
    def test_one_insult_while_warm_is_no_grudge(self):
        mood.set_mood(warmth=0.6)
        self.exchange(warmth=-1)
        self.assertEqual(mood.layers()["grudge"], 0)

    def test_insult_while_cool_starts_a_grudge(self):
        mood.set_mood(energy=0.8, warmth=-0.1)
        self.exchange(warmth=-1)
        self.assertGreater(mood.layers()["grudge"], 0)
        self.assertEqual(mood.label(), "furious")
        mood.set_mood(energy=0.0)
        self.assertEqual(mood.label(), "hurt")

    def test_grudge_holds_against_drift_and_kindness_short_of_making_up(self):
        mood.set_mood(warmth=-0.5, grudge_minutes=20)
        for _ in range(10):
            mood.note_turn()
        mood._nudge(warmth=0.5)
        self.assertLess(mood.state()[2], -0.2)
        self.exchange(rating=1)                 # polite isn't an apology
        self.assertGreater(mood.layers()["grudge"], 0)

    def test_apology_ends_it(self):
        mood.set_mood(warmth=-0.5, grudge_minutes=20)
        self.exchange(rating=2, warmth=1)
        self.assertEqual(mood.layers()["grudge"], 0)

    def test_grudge_runs_out(self):
        mood.set_mood(warmth=-0.5, grudge_minutes=20)
        mood._grudge_until = 1.0                 # long past
        self.assertEqual(mood.layers()["grudge"], 0)
        self.assertNotIn(mood.label(), ("sulky", "hurt", "furious"))

    def test_making_up_lifts_her_a_little(self):
        mood.set_mood(warmth=-0.5, grudge_minutes=20)
        before = mood.state()[2]
        self.exchange(rating=2, warmth=1)
        self.assertGreater(mood.state()[2], before)

    def test_making_up_while_shes_away_ends_the_grudge(self):
        mood.set_mood(warmth=-0.5, grudge_minutes=20)
        with appraised(rating=2, warmth=1), mock.patch("mind.mood.walkaway._back", lambda why: None):
            self.assertTrue(mood.heard_while_away("I'm sorry, Luna", "model"))
        self.assertEqual(mood.layers()["grudge"], 0)

    def test_a_polite_hello_brings_her_back_but_doesnt_end_the_grudge(self):
        mood.set_mood(warmth=-0.5, grudge_minutes=20)
        with appraised(rating=1), mock.patch("mind.mood.walkaway._back", lambda why: None):
            self.assertTrue(mood.heard_while_away("hi", "model"))
        self.assertGreater(mood.layers()["grudge"], 0)

    # -- what everything else sees ------------------------------------------
    def test_blunt_isnt_hostile(self):
        mood.set_mood(warmth=0.8, arousal=0.8)
        self.exchange(rating=0, energy=-1, warmth=0)
        self.assertEqual(mood.layers()["arousal"], 0.8)

    def test_portrait_and_log_see_the_row(self):
        mood.set_mood(energy=0.0, warmth=0.8, arousal=0.8)
        self.assertEqual(mood.portrait_state()["row"], "")
        self.assertTrue(mood.portrait_state()["lewd"])
        self.assertEqual(mood.portrait_state()["arousal_band"], "very aroused")
        self.assertEqual(mood.bands()[1], "very warm")          # the emotion's band, beside arousal
        mood.set_mood(warmth=-0.5, grudge_minutes=20)
        self.assertEqual(mood.portrait_state()["row"], "grudge")
        self.assertEqual(mood.bands()[1], "grudge")
        mood.set_mood(warmth=0.45, grudge_minutes=0, arousal=0)
        self.assertEqual(mood.portrait_state()["row"], "")
        self.assertEqual(mood.bands()[1], "warm")

    # -- reading the exchange ------------------------------------------------
    def test_parse_with_and_without_flirt(self):
        feelings = ["playful"]
        self.assertEqual(mood._parse_appraisal("2 + + playful 1", feelings), (2, 1, 1, "playful", 1))
        self.assertEqual(mood._parse_appraisal("0 = - none", feelings), (0, 0, -1, None, 0))
        self.assertEqual(mood._parse_appraisal("3", feelings), (3, 0, 0, None, 0))

    def test_flirt_read_where_a_small_model_put_it(self):
        # Ryan's roleplay, 2026-11-27: the most explicit turns came back with the
        # feeling as a number and a stray digit, and scored no arousal at all
        feelings = ["playful", "laughing"]
        for line, flirt in (("3 + = 2 2 5 normal", 2), ("2 + = + 2 5 normal", 2), ("0 = = 0 1 0 normal", 0),
                            ("1 3 3 + playful 2 normal", 2), ("2 + = = playful 1 normal", 1),
                            ("0 = = none 0 normal", 0), ("0 = = 1 0 normal", 0)):
            self.assertEqual(mood._parse_appraisal(line, feelings)[4], flirt, line)

    def test_done_read_as_a_finish(self):
        feelings = ["playful"]
        self.assertEqual(mood._parse_appraisal("1 = + touched done normal", feelings)[4], 3)
        self.assertEqual(mood._parse_appraisal("1 = + playful done", feelings)[4], 3)
        # a stray 3 in field 5's place is still nothing: only the word is a finish
        self.assertEqual(mood._parse_appraisal("0 = = none 3 normal", feelings)[4], 0)

    def test_put_off_read_as_minus_one(self):
        feelings = ["playful"]
        self.assertEqual(mood._parse_appraisal("0 = = none -1 normal", feelings), (0, 0, 0, None, -1))
        self.assertEqual(mood._parse_appraisal("0 = - none -1 normal", feelings), (0, 0, -1, None, -1))
        # a bare "-" where field 5 goes is put off, never a hostile warmth
        self.assertEqual(mood._parse_appraisal("0 = = none - normal", feelings), (0, 0, 0, None, -1))
        self.assertEqual(mood._parse_appraisal("0 = = playful - normal", feelings), (0, 0, 0, "playful", -1))

    def test_the_question_counts_actions(self):
        from mind.mood import appraise
        text = appraise._APPRAISE_PROMPT.format(name="Luna", said="x", user="Ryan", them="him",
                                               their="his", answer="y", feelings="playful")
        self.assertIn("Ryan's own words are, his *actions* included", text)
        self.assertIn("-1 if something in them would put Luna off", text)
        self.assertIn("how sexual Ryan's own words are", text)
        self.assertIn("affection too (hugs, cuddles", text)
        self.assertIn("done if a sexual moment just finished", text)

    def test_survives_a_restart(self):
        mood.set_mood(warmth=-0.5, grudge_minutes=20)
        mood._save()
        mood.set_mood(grudge_minutes=0)          # forget it in memory only
        self.assertEqual(mood.layers()["grudge"], 0)
        mood._restore()
        self.assertGreater(mood.layers()["grudge"], 0)


if __name__ == "__main__":
    unittest.main()
