"""change_outfit (tools/wardrobe.py): what she has on changes by her own call and
nothing else, piece by piece."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests.offline  # noqa: F401,E402

from life import clothes  # noqa: E402
from tools import wardrobe  # noqa: E402
from web import livefeed  # noqa: E402

SETS = ["white", "cherry", "ocean", "night-sky"]
OWN = {"clothes": ["top"], "nightgown": ["nightgown"]}


class ChangeOutfit(unittest.TestCase):
    def setUp(self):
        self.sent, self.open = [], True
        for p in (mock.patch.dict(clothes._state), mock.patch.dict(clothes._wanted), mock.patch.dict(clothes._going, look={}),
                  mock.patch.object(clothes, "_tame", lambda: False), mock.patch.object(clothes, "saved", lambda m: None),
                  mock.patch("config.PORTRAIT_CLOTHES", "model", create=True),
                  mock.patch.object(livefeed, "portrait_open", lambda: self.open),
                  mock.patch.object(livefeed, "emit", lambda kind, **d: self.sent.append(d))):
            p.start()
            self.addCleanup(p.stop)

    def on_her(self, outfit="clothes", off=(), set_="cherry", colours=None):
        clothes._going["look"] = {}
        clothes.note("partly" if off else "dressed", list(off), OWN[outfit] + ["socks", "bra", "panties"], set_, SETS,
                     outfit=outfit, outfits=list(OWN), not_tame=["nightgown"], outfit_pieces=OWN, colours=colours or {})
        self.sent.clear()

    def call(self, wear="", take_off=""):
        """(what it says, the look sent: outfit, set, colours, off)"""
        said = wardrobe._change_outfit(wear, take_off)
        looks = [(d["outfit"], d["set"], d["colours"], sorted(d["off"])) for d in self.sent]
        self.assertLessEqual(len(looks), 1)
        return said, looks[0] if looks else None

    def test_one_piece_at_a_time(self):
        bare = ("top", "bra", "panties")
        for wear, look in (("bra", ("clothes", "cherry", {}, ["panties", "top"])),
                           ("bra, panties", ("clothes", "cherry", {}, ["top"])),
                           ("bra and panties", ("clothes", "cherry", {}, ["top"])),
                           ("bra, panties, nightgown", ("nightgown", "cherry", {}, [])),
                           ("nightgown", ("nightgown", "cherry", {}, ["bra", "panties"])),
                           ("your dress", ("clothes", "cherry", {}, ["bra", "panties"])),
                           ("dressed", ("clothes", "cherry", {}, []))):
            self.on_her(off=bare)
            self.assertEqual(self.call(wear)[1], look, wear)

    def test_a_piece_in_a_sets_colours(self):
        for wear, look in (("ocean bra", ("clothes", "cherry", {"bra": "ocean"}, [])),           # the panties stay cherry
                           ("ocean blue bra", ("clothes", "cherry", {"bra": "ocean"}, [])),
                           ("the night sky panties", ("clothes", "cherry", {"panties": "night-sky"}, [])),
                           ("ocean bra and panties", ("clothes", "ocean", {}, [])),              # all of it: the set
                           ("ocean", ("clothes", "ocean", {}, [])),
                           ("ocean underwear", ("clothes", "ocean", {}, []))):
            self.on_her()
            self.assertEqual(self.call(wear)[1], look, wear)
        self.on_her(off=("top",))                               # a white shirt isn't the white set's
        self.assertEqual(self.call("white top")[1], ("clothes", "cherry", {}, []))
        self.on_her(colours={"bra": "ocean"})
        self.assertEqual(self.call("ocean panties")[1], ("clothes", "ocean", {}, []))
        self.on_her(colours={"bra": "ocean"})
        said, look = self.call("cherry bra")
        self.assertEqual(look, ("clothes", "cherry", {}, []))
        self.assertIn("cherry bra, cherry panties", said)

    def test_taking_off(self):
        for outfit, take_off, off in (("clothes", "dress", ["top"]), ("clothes", "bra", ["bra"]),
                                      ("clothes", "bra, panties", ["bra", "panties"]),
                                      ("clothes", "everything", ["bra", "panties", "top"]),       # socks only by name
                                      ("clothes", "socks", ["socks"]), ("nightgown", "nightgown", ["nightgown"]),
                                      ("nightgown", "dress", ["nightgown"]), ("nightgown", "underwear", ["bra", "panties"])):
            self.on_her(outfit)
            said, look = self.call(take_off=take_off)
            self.assertEqual(look, (outfit, "cherry", {}, off), take_off)
            self.assertTrue(said.startswith("Done. You have on: "), said)

    def test_everything_but(self):
        for take_off, off in (("everything but bra", ["panties", "top"]), ("everything except the bra and panties", ["top"]),
                              ("everything but your underwear", ["top"]), ("all your clothes", ["bra", "panties", "top"])):
            self.on_her()
            self.assertEqual(self.call(take_off=take_off)[1], ("clothes", "cherry", {}, off), take_off)
        self.on_her(off=("bra",))                               # left alone, not put back on
        self.assertEqual(self.call(take_off="everything but the bra")[1][3], ["bra", "panties", "top"])
        self.on_her()
        self.assertEqual(self.call("nightgown", "everything")[1], ("nightgown", "cherry", {}, ["bra", "panties"]))

    def test_a_command_or_tag_ends_what_was_going_on(self):
        self.on_her()
        self.call(take_off="bra, panties")
        self.assertEqual(clothes.known()["off"], ["bra", "panties"])
        clothes.wear_pieces(wear="dressed")                     # /outfit dressed, halfway through
        self.assertEqual(clothes.known()["off"], [])

    def test_off_and_on_in_one_call(self):
        self.on_her()
        self.assertEqual(self.call("nightgown", "everything")[1], ("nightgown", "cherry", {}, ["bra", "panties"]))
        self.on_her()
        self.assertEqual(self.call("ocean set", "underwear")[1], ("clothes", "ocean", {}, []))

    def test_a_call_during_the_change_goes_by_what_she_chose(self):
        self.on_her()
        self.call(take_off="bra, panties")
        clothes.note("partly", ["bra"], OWN["clothes"] + ["socks", "bra", "panties"], "cherry", SETS,     # halfway there
                     outfit="clothes", outfits=list(OWN), not_tame=["nightgown"], outfit_pieces=OWN)
        self.sent.clear()
        self.assertEqual(self.call("nightgown")[1], ("nightgown", "cherry", {}, ["bra", "panties"]))
        self.on_her("nightgown", ("bra", "panties"))
        self.assertEqual(clothes._going["look"], {})

    def test_a_name_she_doesnt_have(self):
        self.on_her()
        said, look = self.call("blue")
        self.assertIsNone(look)
        self.assertIn("Nothing has changed", said)
        self.assertIn("nothing called 'blue'", said)
        self.assertIn("white, cherry, ocean, night-sky", said)
        said, look = self.call("nightgown, covered")            # what she does have still goes on
        self.assertEqual(look[0], "nightgown")
        self.assertIn("nothing called 'covered'", said)

    def test_nothing_to_change_and_the_list(self):
        self.on_her()
        for args in (("cherry",), ("dressed",), ("", "nightgown"), ("list",), ()):
            said, look = self.call(*args)
            self.assertIsNone(look, args)
            self.assertIn("It's already like that" if any(args) and args[0] != "list" else "Nothing has changed", said)
            self.assertIn("You have on: top, socks, cherry bra, cherry panties.", said)

    def test_tame_mode(self):
        with mock.patch.object(clothes, "_tame", lambda: True):
            self.on_her()
            for args in (("nightgown",), ("ocean",), ("ocean bra",), ("", "bra")):
                self.assertIn("tame mode", self.call(*args)[0])
            self.assertEqual(self.sent, [])
            self.on_her(off=("top",))
            self.assertEqual(self.call("dressed")[1], ("clothes", "cherry", {}, []))      # dressing is always fine

    def test_nothing_comes_off_in_front_of_someone_else(self):
        from core import turnctx

        for turn in (dict(speaker="Sam"), dict(private=False)):
            self.on_her()
            with turnctx.begin(**turn):
                self.assertIsNone(self.call(take_off="bra")[1])
                self.assertIsNotNone(self.call("ocean")[1])

    def test_with_the_portrait_closed_its_saved(self):
        self.on_her()
        self.open = False
        with mock.patch.object(clothes, "_record_closed") as kept:
            self.call("nightgown", "underwear")
        self.assertEqual(kept.call_args.kwargs, {
            "outfit": "nightgown", "set": "cherry", "colours": {}, "off": ["bra", "panties"],
            "pieces": ["nightgown", "socks", "bra", "panties"], "wearing": "partly"})

    def test_offered(self):
        import config
        import tools

        self.on_her()
        self.assertTrue(wardrobe._has_clothes())
        with mock.patch("config.PORTRAIT_CLOTHES", "off", create=True):
            self.assertFalse(wardrobe._has_clothes())
        clothes.note("none", [], [], "default", ["default"])
        self.assertFalse(wardrobe._has_clothes())
        self.assertEqual(tools.group_of("change_outfit"), "Wardrobe")
        self.assertNotIn("change_outfit", config.CHAT_TOOLS)
        # the call in the training examples marked before 2026-12-26 still means the same
        self.on_her()
        tools._REGISTRY["change_outfit"]["run"](**{"wear": "ocean"})
        self.assertEqual(self.sent[0]["set"], "ocean")


if __name__ == "__main__":
    unittest.main()
