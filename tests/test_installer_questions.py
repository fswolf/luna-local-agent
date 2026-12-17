"""The installer's questions: yes/no asks again on a stray key, a pick from
a list does the same, and the extras are one checklist.

    python -m unittest discover tests        (from the repo folder)
"""
import argparse
import contextlib
import importlib.util
import io
import os
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "installer", file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


install = load("luna_installer_questions", "install.py")
uninstall = load("luna_uninstaller_questions", "uninstall.py")


def answering(*answers):
    """input() that gives these answers in turn, and what was printed."""
    out = io.StringIO()
    it = iter(answers)
    return (mock.patch("builtins.input", side_effect=lambda prompt="": next(it)),
            contextlib.redirect_stdout(out), out)


class Questions(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(install, "ARGS", argparse.Namespace(yes=False))
        p.start()
        self.addCleanup(p.stop)

    def run_with(self, answers, fn, *a):
        typed, quiet, out = answering(*answers)
        with typed, quiet:
            return fn(*a), out.getvalue()

    def test_a_stray_key_is_asked_again_not_taken_as_no(self):
        got, out = self.run_with(["t", "y"], install.ask, "chat?", False)
        self.assertTrue(got)
        self.assertIn("y or n", out)
        self.assertEqual(self.run_with([""], install.ask, "chat?", True)[0], True)
        self.assertEqual(self.run_with(["no"], install.ask, "chat?", True)[0], False)

    def test_the_uninstaller_asks_again_too(self):
        typed, quiet, out = answering("yy", "n")
        with typed, quiet:
            self.assertFalse(uninstall.ask("remove it?", default=True))
        self.assertIn("y or n", out.getvalue())

    def test_a_pick_from_a_list_asks_again_on_anything_not_on_it(self):
        got, out = self.run_with(["7", "2"], install.choose, "which?", [("a", "A"), ("b", "B")], "a")
        self.assertEqual(got, "b")
        self.assertIn("1 to 2", out)
        self.assertEqual(self.run_with([""], install.choose, "which?", [("a", "A"), ("b", "B")], "b")[0], "b")

    def test_the_checklist_ticks_by_number_or_name_and_enter_keeps_it(self):
        opts = [("mcp", "x"), ("portrait", "y"), ("chat", "z"), ("toys", "w")]
        self.assertEqual(self.run_with([""], install.pick_many, "Pick:", opts, ["mcp", "portrait"])[0],
                         ["mcp", "portrait"])
        got, out = self.run_with(["2 3,4", "toys", ""], install.pick_many, "Pick:", opts, ["mcp", "portrait"])
        self.assertEqual(got, ["mcp", "chat"])
        got, out = self.run_with(["2 9", "none", "1 1 3", ""], install.pick_many, "Pick:", opts, ["mcp"])
        self.assertIn("not on the list: 9", out)
        self.assertEqual(got, ["mcp", "chat"])                  # 9 changed nothing; 1 twice is still 1
        self.assertEqual(self.run_with(["all", ""], install.pick_many, "Pick:", opts, [])[0],
                         ["mcp", "portrait", "chat", "toys"])

    def test_with_yes_nothing_is_asked(self):
        with mock.patch.object(install, "ARGS", argparse.Namespace(yes=True)), \
                mock.patch("builtins.input", side_effect=AssertionError("asked")):
            self.assertEqual(install.pick_many("Pick:", [("mcp", "x"), ("chat", "z")], ["chat", "gone"]), ["chat"])
            self.assertFalse(install.ask("chat?", default=False))

    def test_every_extra_says_what_leaving_it_out_means_or_is_plainly_optional(self):
        for key, (_pkgs, what) in install.EXTRAS.items():
            self.assertNotIn("\u2014", what, key)
            self.assertTrue("Without it" in what or "without it" in what
                            or key in ("satellites", "mesh", "gameboy"), key)


if __name__ == "__main__":
    unittest.main()
