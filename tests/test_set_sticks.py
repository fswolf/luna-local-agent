"""2026-12-02: in her free time she picked the midnight set while only the chat
page was open; the event went nowhere, and the portrait opened in sakura. And
picking what to have on while naked left her naked. Now the set she's given is
kept until a page shows it, and picking one puts the bra and panties on."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

from life import clothes  # noqa: E402
from web import livefeed  # noqa: E402

SETS = ["white", "midnight", "sakura"]
PIECES = ["top", "bottoms", "bra", "panties"]


class Sticks(unittest.TestCase):
    def setUp(self):
        clothes._wanted.update(set="", on=[], at=0.0)
        self.addCleanup(clothes._wanted.update, set="", on=[], at=0.0)
        for p in (mock.patch.dict(clothes._state, wearing="", off=[], pieces=[], set="", sets=[]),
                  mock.patch.object(clothes, "saved", lambda model: None)):
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(livefeed, "emit")
        self.emit = p.start()
        self.addCleanup(p.stop)

    def test_sent_again_when_a_page_shows_something_else(self):
        clothes.note("bare", PIECES, PIECES, "sakura", SETS)
        clothes.wear_set("midnight", put_on=True)
        self.emit.assert_called_with("outfit", set="midnight", on=["bra", "panties"], show=True)
        self.emit.reset_mock()
        with mock.patch.object(clothes.time, "time", return_value=clothes.time.time() + 5):
            clothes.note("bare", PIECES, PIECES, "sakura", SETS)        # the portrait opens, in sakura
        self.emit.assert_called_once_with("outfit", set="midnight", on=["bra", "panties"])
        self.emit.reset_mock()
        clothes.note("underwear", ["top", "bottoms"], PIECES, "midnight", SETS)   # on her now
        self.assertEqual(clothes._wanted["set"], "")
        with mock.patch.object(clothes.time, "time", return_value=clothes.time.time() + 5):
            clothes.note("underwear", ["top", "bottoms"], PIECES, "sakura", SETS)  # you changed it after
        self.emit.assert_not_called()

    def test_not_resent_while_the_page_is_still_loading_it(self):
        clothes.note("dressed", [], PIECES, "sakura", SETS)
        clothes.wear_set("midnight")
        self.emit.reset_mock()
        clothes.note("dressed", [], PIECES, "sakura", SETS)
        self.emit.assert_not_called()

    def test_a_set_this_model_doesnt_have_is_let_go(self):
        clothes.note("dressed", [], PIECES, "sakura", SETS)
        clothes.wear_set("midnight")
        clothes.note("dressed", [], PIECES, "white", ["white", "mint"])
        self.assertEqual(clothes._wanted["set"], "")


class FreeTimePutsItOn(unittest.TestCase):
    def setUp(self):
        clothes._wanted.update(set="", on=[], at=0.0)
        self.addCleanup(clothes._wanted.update, set="", on=[], at=0.0)

    def wear(self, wearing, off, reply):
        from mind import freetime

        clothes.note(wearing, off, PIECES, "sakura", SETS)
        with mock.patch.object(clothes, "_open", return_value=True), mock.patch.object(livefeed, "emit") as emit:
            done = freetime._do_wear(lambda *a, **k: reply, "")
        return done, emit

    def test_naked_and_picking_a_set(self):
        done, emit = self.wear("bare", PIECES, "midnight")
        emit.assert_called_once_with("outfit", look=True, outfit="", set="midnight", colours={}, off=["top", "bottoms"], show=True)
        self.assertEqual(done["title"], "just underwear, midnight")

    def test_keeping_the_set_she_has_off(self):
        done, emit = self.wear("bare", PIECES, "sakura")
        emit.assert_called_once_with("outfit", look=True, outfit="", set="sakura", colours={}, off=["top", "bottoms"], show=True)
        self.assertEqual(done["title"], "just underwear, sakura")

    def test_keeping_the_set_she_has_on(self):
        done, emit = self.wear("underwear", ["top", "bottoms"], "sakura")
        emit.assert_not_called()
        self.assertEqual(done["note"], "kept it on")


if __name__ == "__main__":
    unittest.main()
