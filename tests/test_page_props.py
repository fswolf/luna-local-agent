"""What's in her hands on the portrait page (page_props.mjs, the page's own code run through node):
taken and put back as the PC says (life/nightstand.py), down for a move that needs her arms and up
again after, and the binky left in when the rave set goes."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def prop(name, on, **more):
    return dict({"t": "prop", "name": name, "on": on}, **more)


@unittest.skipUnless(shutil.which("node"), "needs node")
class InHerHands(unittest.TestCase):
    def page(self, *steps):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump([steps], f)
        try:
            out = subprocess.run(["node", os.path.join(ROOT, "tests", "page_props.mjs"), os.path.join(ROOT, "portrait", "viewer"), f.name],
                                 capture_output=True, text=True, timeout=60)
        finally:
            os.unlink(f.name)
        self.assertEqual(out.returncode, 0, out.stderr[-2000:])
        return json.loads(out.stdout)[0]

    def test_taken_and_put_back(self):
        up, down = self.page(prop("plush", True, wait=4), prop("plush", False, wait=4))
        self.assertEqual((up["has"], up["played"]), (["plush"], ["plush_pickup"]))
        self.assertEqual((down["has"], down["played"]), ([], ["plush_putdown"]))

    def test_one_thing_in_her_hands(self):
        got = self.page(prop("mug", True, wait=4), prop("mug", False, wait=0.1), prop("plush", True, wait=8), {"wait": 60})
        self.assertEqual(got[2]["has"], ["plush"])
        self.assertEqual(got[3]["has"], ["plush"])

    def test_down_for_a_wave_and_up_again(self):
        """Hers to keep as long as she likes, so it can't cost her every wave and hug."""
        got = self.page(prop("plush", True, wait=4), {"t": "gesture", "name": "wave", "src": "tag", "wait": 5}, {"wait": 25})
        self.assertEqual(got[1]["has"], [])
        self.assertEqual(got[1]["played"][:2], ["plush_putdown", "wave"])
        self.assertEqual((got[2]["has"], got[2]["played"]), (["plush"], ["plush_pickup"]))

    def test_not_while_you_two_are_talking(self):
        got = self.page(prop("mug", True, wait=4), {"t": "gesture", "name": "wave", "src": "tag", "wait": 5}, {"stage": "Speaking", "wait": 40},
                        {"stage": "idle", "wait": 6})
        self.assertEqual(got[2]["has"], [])
        self.assertEqual(got[3]["has"], ["mug"])

    def test_put_back_while_its_down_stays_down(self):
        got = self.page(prop("plush", True, wait=4), {"t": "gesture", "name": "wave", "src": "tag", "wait": 5}, prop("plush", False, wait=60))
        self.assertEqual((got[2]["has"], got[2]["played"]), ([], []))

    def test_a_hug_for_mochi_isnt_one_for_you(self):
        for step in ({"does": "hug", "says": "hugs Mochi close"}, {"t": "gesture", "name": "hug", "src": "meaning"}, {"you": "go hug mochi", "wait": 3}):
            got = self.page(prop("plush", True, wait=4), dict(step, wait=step.get("wait", 2)))
            self.assertEqual((got[1]["has"], got[1]["played"]), (["plush"], ["plush_squeeze"]), step)
        got = self.page(prop("plush", True, wait=4), {"does": "hug", "says": "hugs you tight", "wait": 4})
        self.assertEqual(got[1]["played"], ["plush_putdown", "hug"])

    def test_a_routines_own_moves(self):
        got = self.page(prop("mug", True, wait=4), {"t": "gesture", "name": "coffee_sip", "src": "coffee", "wait": 6},
                        {"t": "gesture", "name": "stretch", "src": "dozing", "wait": 6},             # hers, but not worth putting it down for
                        {"t": "gesture", "name": "wave", "src": "tag", "wait": 4}, {"t": "gesture", "name": "coffee_sip", "src": "coffee", "wait": 1})
        self.assertEqual(got[1]["played"], ["coffee_sip"])
        self.assertEqual((got[2]["has"], got[2]["played"]), (["mug"], []))
        self.assertNotIn("coffee_sip", got[4]["played"])             # no sip with the mug down

    def test_worn_things_keep_her_hands_free(self):
        got = self.page(prop("blanket", True), prop("pacifier", True), {"t": "gesture", "name": "wave", "src": "tag", "wait": 4}, prop("plush", True, wait=4))
        self.assertEqual(got[2]["played"], ["wave"])
        self.assertEqual(got[3]["has"], ["blanket", "pacifier", "plush"])

    def test_the_rave_ends_and_her_binky_stays(self):
        over = {"t": "music", "on": False, "wait": 2}
        self.assertEqual(self.page({"rave": True, "wait": 1}, over)[-1]["has"], [])
        got = self.page(prop("pacifier", True), {"rave": True, "wait": 1}, over)
        self.assertEqual(got[1]["has"], ["glowstick_blue", "glowstick_pink", "pacifier"])
        self.assertEqual(got[2]["has"], ["pacifier"])

    def test_two_moves_while_its_going_down(self):
        """The newer one plays, once her hands are free: not the first cutting it off."""
        got = self.page(prop("plush", True, wait=4), {"does": "wave", "says": "waves", "wait": 0.5}, {"does": "shrug", "says": "shrugs", "wait": 6})
        self.assertEqual(got[1]["played"] + got[2]["played"], ["plush_putdown", "shrug"])

    def test_back_and_taken_again_at_once(self):
        """Luna restarting does this to an open page: what she had is put away, then comes out again."""
        got = self.page(prop("plush", True, wait=4), prop("plush", False, wait=0), prop("plush", True, wait=8))
        self.assertEqual(got[2]["has"], ["plush"])

    def test_down_to_dance_and_up_again_after(self):
        """She can have Mochi for days: your music still gets danced to. Not the moment she takes him, and not over a book."""
        music = {"t": "music", "on": True, "bpm": 120, "beat_at": 1, "energetic": True}
        got = self.page(prop("plush", True, wait=4), dict(music, wait=40), {"wait": 60}, dict(music, on=False, wait=40))
        self.assertEqual(got[1]["has"], ["plush"])
        self.assertEqual((got[2]["has"], got[2]["played"][:2]), ([], ["plush_putdown", "dance"]))
        self.assertEqual(got[3]["has"], ["plush"])
        got = self.page(prop("book_open", True, wait=70), dict(music, wait=60))
        self.assertEqual((got[1]["has"], got[1]["played"]), (["book_open"], []))

    def test_down_while_shes_aroused(self):
        got = self.page(prop("mug", True, wait=70), {"lewd": True, "wait": 60}, {"lewd": False, "wait": 5})
        self.assertEqual((got[1]["has"], got[2]["has"]), ([], ["mug"]))

    def test_still_moves_with_mochi(self):
        """Her idles go on with him in her arms, the ones that don't need them."""
        got = self.page({"idles": ["look_around"]}, prop("plush", True, wait=60))
        self.assertIn("look_around", got[1]["played"])
        got = self.page({"idles": ["stretch"]}, prop("plush", True, wait=60))
        self.assertEqual(got[1]["played"], ["plush_pickup"])
        got = self.page({"idles": ["look_around"]}, prop("book_open", True, wait=60))
        self.assertEqual(got[1]["played"], ["book_open_pickup"])

    def test_a_reminder_note_waits_for_her_hands(self):
        got = self.page(prop("book_open", True, wait=4), {"t": "note", "mode": "show", "text": "dentist", "wait": 7}, {"wait": 30})
        self.assertEqual(got[1]["played"], ["book_open_putdown", "note_show"])
        self.assertEqual(got[2]["has"], ["book_open"])


if __name__ == "__main__":
    unittest.main()
