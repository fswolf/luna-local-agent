"""The tools a turn could call: the thought viewer's list and /thoughts tools (mind/thoughtlog.py offered)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests.offline  # noqa: F401,E402

import commands  # noqa: E402
import config  # noqa: E402
import tools  # noqa: E402,F401
import ui  # noqa: E402
from mind import thoughtlog  # noqa: E402

FIRST = ["get_datetime", "run_command", "read_file", "change_outfit", "more_tools"]


class Offered(unittest.TestCase):
    def setUp(self):
        for m in (mock.patch.object(thoughtlog, "DB_FILE", os.path.join(tempfile.mkdtemp(), "t.db")),
                  mock.patch.object(thoughtlog, "enabled", lambda: True),
                  mock.patch.object(config, "TOOLS_CORE", ["Time", "Shell"])):
            m.start()
            self.addCleanup(m.stop)

    def turn(self, said, *rounds, called=()):
        run = [["hi", "a", 0.9, []]]
        thoughtlog.record(said, [{"text": "thinking", "called": []}], "done", tools=called, tokens=[run] * len(rounds),
                          requests=[{"model": "m", "messages": [], "tool_names": r} for r in rounds])
        return thoughtlog.rows(limit=1)[0]["id"]

    def say(self, line):
        with mock.patch.object(ui, "add_message") as add:
            self.assertTrue(commands.handle(line))
        return add.call_args.args[1]

    def test_what_was_added_what_always_goes_and_what_was_kept_back(self):
        got = thoughtlog.offered(self.turn("take it off", FIRST))
        self.assertEqual(got["added"], [("Wardrobe", ["change_outfit"])])
        self.assertEqual({g for g, _n in got["always"]}, {"Time", "Shell", "Files"})     # Files goes with Shell
        self.assertIn("Memory", got["held"])
        self.assertNotIn("Wardrobe", got["held"])
        self.assertEqual((got["n"], got["called"], got["later"]), (5, [], []))

    def test_a_group_that_came_partway_and_a_call(self):
        got = thoughtlog.offered(self.turn("add milk", FIRST, [*FIRST, "list_add"], called=["more_tools", "list_add"]))
        self.assertEqual((got["later"], got["called"]), (["list_add"], ["more_tools", "list_add"]))

    def test_the_console(self):
        self.turn("take it off", FIRST, called=["change_outfit"])
        self.turn("thanks", ["get_datetime"])
        last, before = self.say("/thoughts tools"), self.say("/thoughts tools 2")
        self.assertIn("thanks", last)
        self.assertIn("called none", last)
        self.assertIn("called change_outfit", before)
        self.assertIn("Wardrobe: change_outfit*", before)
        self.assertIn("kept back:", before)
        self.assertIn("No turn that far back", self.say("/thoughts tools 9"))
        self.assertIn("the one before it", self.say("/thoughts tools zero"))

    def test_not_kept(self):
        thoughtlog.record("old", [{"text": "thinking", "called": []}], "done")
        self.assertIsNone(thoughtlog.offered(thoughtlog.rows(limit=1)[0]["id"]))
        self.assertIn("weren't kept", self.say("/thoughts tools"))

    def test_without_the_tools_loaded(self):
        i = self.turn("x", FIRST)
        with mock.patch.dict(sys.modules, tools=None):
            self.assertEqual(thoughtlog.offered(i)["always"], [("", FIRST)])


if __name__ == "__main__":
    unittest.main()
