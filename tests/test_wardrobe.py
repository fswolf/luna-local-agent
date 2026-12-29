"""change_outfit (tools/wardrobe.py): what she has on changes by her own call and
nothing else, piece by piece."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests.offline  # noqa: F401,E402

from core import turnctx  # noqa: E402
from life import clothes, clothes_words  # noqa: E402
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

    def test_one_set_for_everything_on(self):
        """The model's own colour for a piece is the colour of all of it: it never mixes them itself."""
        for wear, look in (("ocean bra", ("clothes", "ocean", {}, [])), ("the night sky panties", ("clothes", "night-sky", {}, [])),
                           ("ocean bra and panties", ("clothes", "ocean", {}, [])), ("ocean", ("clothes", "ocean", {}, [])),
                           ("ocean underwear", ("clothes", "ocean", {}, [])), ("ocean nightgown", ("nightgown", "ocean", {}, [])),
                           ("night sky bra, ocean nightgown", ("nightgown", "ocean", {}, []))):     # the outfit's comes first
            for said in ("", "put your bra and panties back on"):
                self.on_her()
                with turnctx.begin(said=said):
                    self.assertEqual(self.call(wear)[1], look, wear)
        self.on_her(off=("top",))                               # a white shirt isn't the white set's
        self.assertEqual(self.call("white top")[1], ("clothes", "cherry", {}, []))
        self.on_her("nightgown", ("bra",), colours={"panties": "ocean"})       # mixed, and a set by name: all of it
        self.assertEqual(self.call("cherry nightgown")[1], ("nightgown", "cherry", {}, ["bra"]))

    def test_a_piece_in_the_colour_the_user_asked_for(self):
        for said, wear, look in (
                ("put on your ocean bra", "ocean bra", ("clothes", "cherry", {"bra": "ocean"}, [])),        # the panties stay cherry
                ("Your blue bra please", "ocean bra", ("clothes", "cherry", {"bra": "ocean"}, [])),         # its name for blue
                ("the night sky panties", "night-sky panties", ("clothes", "cherry", {"panties": "night-sky"}, [])),
                ("ocean socks", "ocean socks", ("clothes", "cherry", {"socks": "ocean"}, [])),
                ("ocean bra and panties", "ocean bra and panties", ("clothes", "ocean", {}, [])),           # all of the underwear: the set
                ("your ocean nightgown", "ocean nightgown", ("nightgown", "ocean", {}, [])),                # an outfit takes the rest with it
                ("the ocean nightgown and your cherry bra", "ocean nightgown, cherry bra", ("nightgown", "ocean", {"bra": "cherry"}, []))):
            self.on_her()
            with turnctx.begin(said=said):
                self.assertEqual(self.call(wear)[1], look, said)
        for was, wear, look in (({"bra": "ocean"}, "ocean panties", ("clothes", "ocean", {}, [])),
                                ({"bra": "ocean"}, "cherry bra", ("clothes", "cherry", {}, []))):
            self.on_her(colours=was)
            with turnctx.begin(said=f"your {wear}"):
                said, got = self.call(wear)
            self.assertEqual(got, look, wear)
        self.assertIn("cherry bra, cherry panties", said)

    def test_the_users_words_are_the_ones_that_count(self):
        """What the turn starts with, not what's in the prompt; and not a job's or a greeting's."""
        for source, heard in (("typed", True), ("voice", True), ("greeting", False), ("job:x", False)):
            with turnctx.begin(source=source):
                clothes_words.from_user("Put on your Night-Sky bra")
                self.assertEqual(clothes_words.named_colour("night-sky"), heard, source)
                self.assertFalse(clothes_words.named_colour("ocean"), source)
        with turnctx.begin():
            self.assertFalse(clothes_words.named_colour("night-sky"))          # the next turn starts with nothing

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
            self.assertIn("It's already like that" if args in (("cherry",), ("dressed",)) else "Nothing has changed", said)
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


SAID = [        # what it has on, what's off of it, its answer in free time, what goes on
        ('clothes', (), 'nightgown, cherry', 'nightgown, cherry'),
        ('clothes', (), 'the nightie, ocean', 'nightgown, ocean'),
        ('clothes', (), 'The **nightgown**, cherry, bra, panties', 'nightgown, cherry'),
        ('clothes', (), 'ocean nightgown, cherry bra, mint panties', 'nightgown, ocean'),
        ('clothes', (), 'nightgown, cherry bra, cherry panties', 'nightgown, cherry'),
        ('clothes', (), 'nightgown with nothing under it', 'nightgown with nothing under it, cherry'),
        ('clothes', (), 'ocean nightgown and nothing else', 'nightgown with nothing under it, ocean'),
        ('clothes', (), 'nightgown, panties', 'nightgown without the bra, cherry'),
        ('clothes', (), 'nightgown, no bra', 'nightgown without the bra, cherry'),
        ('clothes', (), 'nightgown without bra and panties, mint', 'nightgown with nothing under it, mint'),
        ('clothes', (), 'ocean bra, mint panties', 'just underwear, ocean'),
        ('clothes', (), 'just my underwear', 'just underwear, cherry'),
        ('clothes', (), 'ocean bra and panties', 'just underwear, ocean'),
        ('clothes', (), 'just my socks', 'nothing'),
        ('clothes', (), 'nothing at all', 'nothing'),
        ('clothes', (), 'nothing but my panties', 'just panties, cherry'),
        ('nightgown', (), 'clothes, white', 'clothes, white'),
        ('nightgown', (), 'back to my everyday clothes', 'clothes, cherry'),
        ('nightgown', (), 'tired of the nightie, back to my clothes, ocean', 'clothes, ocean'),
        ('nightgown', (), 'out of the nightgown and into my clothes', 'clothes, cherry'),
        ('nightgown', (), 'same', 'nightgown, cherry'),
        ('nightgown', (), 'stay as I am', 'nightgown, cherry'),
        ('clothes', (), 'nothing says holiday cheer like something sparkling and cozy', None),
        ('clothes', (), "I'll go naked", 'nothing'),
        ('clothes', (), 'nothing', 'nothing'),
        ('clothes', (), 'because I feel like the nightie, ocean', 'nightgown, ocean'),
        ('nightgown', (), "I think I'll stay as I am", 'nightgown, cherry'),
        ('nightgown', (), 'no change', 'nightgown, cherry'),
        ('nightgown', (), 'keep the nightgown but in ocean', 'nightgown, ocean'),
        ('clothes', (), 'not the nightgown', 'clothes, cherry'),
        ('nightgown', (), 'not the nightgown, just panties', 'just panties, cherry'),
        ('clothes', (), 'The same nightie as last night, sakura', 'nightgown, sakura'),
        ('clothes', (), 'Wearing: nightgown, cherry set', 'nightgown, cherry'),
        ('clothes', (), 'nightgown (cherry), nothing underneath', 'nightgown with nothing under it, cherry'),
        ('clothes', (), "I'd like the cherry nightgown with matching bra and panties", 'nightgown, cherry'),
        ('nightgown', (), 'top, bra, panties', 'clothes, cherry'),
        ('nightgown', ('bra', 'panties'), 'keep the nightgown', 'nightgown with nothing under it, cherry'),
        ('nightgown', (), 'From cherry to midnight tonight.', 'nightgown, midnight'),
        ('nightgown', ('bra', 'panties'), 'mint', 'nightgown with nothing under it, mint'),
        ('nightgown', ('nightgown',), 'lavender', 'just underwear, lavender'),
        ('clothes', ('top', 'bra', 'panties'), 'mint', 'just underwear, mint'),
        ('nightgown', (), 'no socks', 'nightgown, cherry'),
        ('clothes', (), 'top and panties', 'clothes without the bra, cherry'),
        ('clothes', (), 'clothes, cherry bra, ocean panties', 'clothes, cherry'),
        ('clothes', (), 'nightgown, cherry - because my clothes feel stuffy', 'nightgown, cherry'),
        ('clothes', (), 'hmm, something cute', None),
        ('clothes', (), '', None),
        ('clothes', (), 'Nightgown, bra, panties, socks', 'nightgown, cherry'),
        ('clothes', (), 'my nightgown over the lavender bra and panties', 'nightgown, lavender'),
        ('clothes', (), 'I want to wear the nightgown in sakura', 'nightgown, sakura'),
        ('nightgown', (), 'bra', 'just bra, cherry'),
        ('clothes', ('top',), 'dressed', 'clothes, cherry'),
        ('clothes', (), 'clothes with nothing under it', 'clothes with nothing under it'),
]


class InItsOwnWords(unittest.TestCase):
    """choose(): free time's answer, however it's put."""

    def got(self, outfit, off):
        return {"wearing": "dressed", "off": list(off), "pieces": (["nightgown"] if outfit == "nightgown" else ["top"]) + ["socks", "bra", "panties"],
                "set": "cherry", "sets": ["white", "midnight", "sakura", "mint", "lavender", "cream", "espresso", "cherry", "ocean"],
                "outfit": outfit, "outfits": ["clothes", "nightgown"], "not_tame": ["nightgown"],
                "outfit_pieces": {"clothes": ["top"], "nightgown": ["nightgown"]}, "colours": {}}

    def test_what_it_says_is_what_goes_on(self):
        from tools import wardrobe

        for outfit, off, said, want in SAID:
            with mock.patch.object(wardrobe, "_now", lambda: self.got(outfit, off)):
                look = wardrobe.choose(said)
                self.assertEqual(wardrobe.wearing(look) if look else None, want, said)
                if look:
                    self.assertEqual(look.colours, {}, said)       # whatever is on: one set

    def test_its_own_picks_of_one_day(self):
        """2026-12-26: without the bra the nightgown was cream and the panties cherry."""
        from tools import wardrobe

        got = dict(self.got("nightgown", ()), set="lavender")
        for said, off, set_ in (("lavender nightgown, cherry bra, cherry panties, lavender socks", set(), "lavender"),
                                ("lavender panties, cream nightgown, socks", {"bra"}, "cream"),
                                ("nightgown, cherry panties", {"bra"}, "cherry"), ("nightgown, socks, panties", {"bra"}, "cherry")):
            with mock.patch.object(wardrobe, "_now", lambda: got):
                look = wardrobe.choose(said)
            self.assertEqual((look.outfit, look.off, look.set, look.colours), ("nightgown", off, set_, {}), said)
            got = dict(got, off=list(look.off), set=look.set)
        # a piece he asked for in another colour matches again with its next pick
        with mock.patch.object(wardrobe, "_now", lambda: dict(got, colours={"panties": "ocean"})):
            self.assertEqual(wardrobe.choose("nightgown, panties").colours, {})

    def test_nothing_is_nothing(self):
        # socks only come off by name (outfits.json "keep")
        for said, on in (("nothing", ["socks"]), ("naked", ["socks"]), ("nothing, no socks", []), ("naked, without my socks", []),
                         ("no socks", ["nightgown", "bra", "panties"])):
            with mock.patch.object(wardrobe, "_now", lambda: self.got("nightgown", ())):
                self.assertEqual(wardrobe.choose(said).on(), on, said)

    def test_everything_it_has_is_in_front_of_it_in_no_order(self):
        from life import clothes
        from tools import wardrobe

        with mock.patch.object(wardrobe, "_now", lambda: self.got("clothes", ())), mock.patch.object(clothes, "_tame", return_value=False):
            seen = [wardrobe.wardrobe() for _ in range(40)]
        for word in ("clothes", "nightgown", "bra", "panties", "socks", "ocean", "none of it", "stay as you are"):
            self.assertIn(word, seen[0])
        self.assertEqual({s.split(":")[0].splitlines()[0] for s in seen}, {"- clothes", "- nightgown"})      # neither always first


if __name__ == "__main__":
    unittest.main()
