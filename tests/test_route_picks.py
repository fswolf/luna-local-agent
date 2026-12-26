"""tools.route_groups picks groups that aren't going already, and the Wardrobe is matched by what it
holds (2026-12-26: "take off your bra please" three times, never with change_outfit in the list)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

import config  # noqa: E402
import tools  # noqa: E402
from core import turnctx  # noqa: E402
from life import clothes  # noqa: E402
from tools import routing  # noqa: E402

CORE = ["Time", "Math", "Reminders", "Memory", "Shell", "Help"]
GOING = {*CORE, "Files", "Code", "Projects"}
NAMES = [*sorted(GOING), "Lists", "Wardrobe", "Email", "Network", "Web", "Games", "Music"]
POOL = {n: {"spec": {"function": {"name": n, "description": f"{n} tool."}}} for n in NAMES}
SAID = {"Memory": .6, "Projects": .55, "Lists": .5, "Wardrobe": .48, "Email": .4, "Web": .3, "Network": .2, "Games": .1, "Music": .05}


class Picks(unittest.TestCase):
    def setUp(self):
        for m in (mock.patch.object(config, "TOOLS_CORE", CORE), mock.patch.object(config, "TOOLS_ROUTE_GROUPS", 3),
                  mock.patch.object(config, "TOOLS_STICKY_TURNS", 3), mock.patch.dict(routing._state, turn=10, used={}),
                  mock.patch.object(routing, "_last", {})):
            m.start()
            self.addCleanup(m.stop)

    def sent(self, scores=SAID, previous="", before=None):
        with mock.patch.object(routing, "_meaning", side_effect=lambda q, docs: before if q == previous and before else scores), \
                turnctx.begin():
            routing.begin_turn()
            return routing.choose("take off your bra please", POOL, lambda n: n, previous=previous, quiet=True)

    def test_three_beyond_the_ones_that_go_anyway(self):
        self.assertEqual(self.sent() - GOING, {"Lists", "Wardrobe", "Email"})

    def test_a_group_used_lately_doesnt_take_a_place(self):
        routing._state["used"]["Lists"] = 10
        self.assertEqual(self.sent() - GOING, {"Lists", "Wardrobe", "Email", "Web"})

    def test_what_you_said_before_brings_its_own(self):
        got = self.sent(scores={"Memory": .6, "Lists": .5, "Email": .4, "Web": .3, "Wardrobe": .1},
                        previous="take off your bra", before={"Memory": .6, "Wardrobe": .5, "Lists": .1})
        self.assertEqual(got - GOING, {"Lists", "Email", "Web", "Wardrobe"})

    def test_the_eval_scores_the_same_picks(self):
        with mock.patch.object(routing, "_meaning", return_value=SAID):
            self.assertEqual(routing.groups_for("take off your bra please", POOL, lambda n: n), self.sent())

    def test_nothing_left_to_choose_from_sends_it_all(self):
        few = {n: POOL[n] for n in [*GOING, "Lists", "Web", "Email"]}
        with mock.patch.object(routing, "_meaning", side_effect=AssertionError("asked for nothing")), turnctx.begin():
            routing.begin_turn()
            self.assertEqual(routing.choose("hi", few, lambda n: n, quiet=True), set(few))


class WhatTheWardrobeHolds(unittest.TestCase):
    def doc(self, **state):
        blank = {"pieces": [], "sets": [], "outfits": [], "outfit_pieces": {}, "off": [], "wearing": ""}
        with mock.patch.dict(clothes._state, {**blank, **state}), mock.patch.dict(clothes._going, look={}):
            return routing._doc("Wardrobe", [tools._REGISTRY["change_outfit"]])

    def test_every_piece_and_set_it_has(self):
        doc = self.doc(wearing="dressed", pieces=["nightgown", "socks", "bra", "panties"], sets=["white", "cherry"],
                       outfits=["clothes", "nightgown"], outfit_pieces={"clothes": ["top 2"], "nightgown": ["nightgown"]})
        self.assertIn("You have: bra, nightgown, panties, socks, top. Underwear sets: cherry, white.", doc)

    def test_the_same_whatever_is_on(self):
        a = dict(pieces=["bra", "panties"], sets=["white"], outfits=["clothes"], outfit_pieces={})
        self.assertEqual(self.doc(wearing="dressed", **a), self.doc(wearing="partly", off=["bra"], **a))    # one vector, kept

    def test_no_portrait_reported(self):
        self.assertNotIn("You have", self.doc())

    def test_not_readable_is_no_failed_turn(self):
        with mock.patch.dict(routing.ABOUT_NOW, Wardrobe=mock.Mock(side_effect=OSError("gone"))):
            self.assertIn("putting clothes on", self.doc())


if __name__ == "__main__":
    unittest.main()
