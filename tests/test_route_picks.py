"""tools.route_groups picks groups that aren't going already, and the Wardrobe is matched by what it
holds (2026-12-26: "take off your bra please" three times, never with change_outfit in the list)."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

import config  # noqa: E402
import tools  # noqa: E402
from core import turnctx  # noqa: E402
from life import clothes  # noqa: E402
from mind import embedmem, plan  # noqa: E402
from tools import routing  # noqa: E402

CORE = ["Time", "Math", "Reminders", "Memory", "Shell", "Help"]
GOING = {*CORE, "Files"}
WORK = {"Code", "Projects"}
NAMES = [*sorted(GOING | WORK), "Lists", "Wardrobe", "Email", "Network", "Web", "Games", "Music"]
POOL = {n: {"spec": {"function": {"name": n, "description": f"{n} tool."}}} for n in NAMES}
SAID = {"Memory": .6, "Projects": .05, "Code": .02, "Files": .1, "Lists": .5, "Wardrobe": .48, "Email": .4, "Web": .3, "Network": .2, "Games": .1, "Music": .05}


class Picks(unittest.TestCase):
    def setUp(self):
        for m in (mock.patch.object(config, "TOOLS_CORE", CORE), mock.patch.object(config, "TOOLS_ROUTE_GROUPS", 3),
                  mock.patch.object(config, "TOOLS_STICKY_TURNS", 3), mock.patch.dict(routing._state, turn=10, used={}),
                  mock.patch.object(routing, "_last", {})):
            m.start()
            self.addCleanup(m.stop)

    def test_code_and_projects_stay_home_when_its_not_about_work(self):
        self.assertFalse(self.sent() & WORK)
        self.assertEqual(self.sent() & GOING, GOING)          # Files still goes with Shell

    def test_work_brings_both_and_takes_no_ones_place(self):
        for group in ("Files", "Code", "Projects"):
            self.assertEqual(self.sent({**SAID, group: .45}) - GOING, {"Lists", "Wardrobe", "Email"} | WORK, group)

    def test_work_a_few_turns_ago_keeps_both(self):
        for group in ("Files", "Code", "Projects"):
            with mock.patch.dict(routing._state, turn=10, used={group: 9}, clear=True):
                self.assertLessEqual(WORK, self.sent(), group)
            with mock.patch.dict(routing._state, turn=10, used={group: 7}, clear=True):
                self.assertFalse(self.sent() & WORK, group)
        with mock.patch.dict(routing._state, turn=10, used={"Email": 10, "Shell": 10}, clear=True):
            self.assertFalse(self.sent() & WORK)

    def test_yes_do_it_after_talk_of_work_keeps_both(self):
        self.assertLessEqual(WORK, self.sent(previous="fix the banner", before={**SAID, "Code": .7}))

    def test_an_unfinished_plan_brings_both(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "AGENT_DIR", d):
            plan.save([{"text": "one", "done": True}, {"text": "two", "done": False}])
            self.assertLessEqual(WORK, self.sent())
            plan.save([{"text": "one", "done": True}, {"text": "two", "done": True}])
            self.assertFalse(self.sent() & WORK)

    def test_free_time_and_project_steps_get_their_whole_list(self):
        """A step is a job with its own list: nothing is routed away, whatever its prompt is about."""
        from llm import turns
        from mind import worker

        with turnctx.begin(job="project #5"), \
                mock.patch.object(routing, "choose", side_effect=AssertionError("a step was routed")):
            self.assertIsNone(turns._routing_query("play in the sandbox", worker.WORK_TOOLS))
            sent = {s["function"]["name"] for s in tools.specs(only=worker.WORK_TOOLS, query=None)}
        there = {n for n in worker.WORK_TOOLS if n in tools._pool()}
        self.assertEqual(sent, there)
        self.assertLessEqual({"write_file", "edit_file", "check_code", "code_outline", "update_plan", "update_project"}, sent)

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


class AVagueGroupDoesntWinEverything(unittest.TestCase):
    """The score is how much more a group matches what was said than it matches small talk."""
    DOCS = {"Vague": "vague", "Wardrobe": "clothes", "Email": "mail"}
    # what a description, or something said, is made of: [anything, clothes, mail]
    TEXT = {"vague": [.9, .1, .1], "clothes": [.1, .6, 0], "mail": [.2, 0, .6], "take off your bra": [.6, .6, 0]}

    def setUp(self):
        self.embedded = []
        for m in (mock.patch.dict(embedmem._state, up=True, checked=time.monotonic() + 1e6, model="m"),
                  mock.patch.object(embedmem, "_usual", {}), mock.patch.object(embedmem, "_queries", {}),
                  mock.patch.object(embedmem, "DB_FILE", os.path.join(tempfile.mkdtemp(), "e.db")),
                  mock.patch.object(embedmem, "_embed", self.embed)):
            m.start()
            self.addCleanup(m.stop)

    def embed(self, texts):
        self.embedded += texts
        return [next((v for t, v in self.TEXT.items() if x.endswith(t)), [.7, .05, .05]) for x in texts]

    def test_the_specific_one_wins(self):
        plain = embedmem.rank("take off your bra", list(self.DOCS.values()), routing.ROUTE_INSTRUCT)
        self.assertEqual(plain[0][1], "vague")                                       # as it was
        got = routing._meaning("take off your bra", self.DOCS)
        self.assertEqual(max(got, key=got.get), "Wardrobe")

    def test_small_talk_is_embedded_once(self):
        for said in ("take off your bra", "hello there", "and now?"):
            routing._meaning(said, self.DOCS)
        self.assertEqual(sum(t.endswith("good morning") for t in self.embedded), 1)
        with mock.patch.object(embedmem, "_usual", {}):                              # after a restart
            routing._meaning("hi again", self.DOCS)
        self.assertEqual(sum(t.endswith("good morning") for t in self.embedded), 1)

    def test_without_them_it_still_routes(self):
        with mock.patch.object(embedmem, "usual", return_value=None):
            self.assertEqual(set(routing._meaning("take off your bra", self.DOCS)), set(self.DOCS))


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
