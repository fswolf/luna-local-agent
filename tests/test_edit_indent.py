"""edit_file puts lines at the depth they were meant to have (tools/files.py).

29 of the 35 edits on a project that didn't match word for word (2026-12-22 to 25) were off by two spaces:
the gap read_file put between a line's number and the line. New lines then went in at a guessed depth,
and in Python that moved one out of its if."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

from core import turnctx  # noqa: E402
from tools import files  # noqa: E402

PY = """class A:
    def run(self):
        for x in self.items:
            if x.ok:
                self.go(x)
        return True
"""
IF = "            if x.ok:\n                self.go(x)"
MORE = IF + "\n                self.count += 1\n            else:\n                self.skip(x)"


def shifted(text, by, bare=True):
    rows = [" " * by + x for x in text.split("\n")]
    return "\n".join([rows[0].lstrip() if bare else rows[0]] + rows[1:])


def deeper_by(text, size):
    """Its four-space levels in steps of size, from the left."""
    low = min(len(x) - len(x.lstrip()) for x in text.split("\n"))
    return "\n".join(" " * ((len(x) - len(x.lstrip()) - low) // 4 * size) + x.lstrip() for x in text.split("\n"))


class _Files(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        for p in (mock.patch.object(files, "HOME", self.home), mock.patch.object(files, "_ask", return_value=True),
                  mock.patch.object(files, "_ask_read", return_value=True), mock.patch.dict(os.environ, HOME=self.home)):
            p.start()
            self.addCleanup(p.stop)

    def edit(self, text, find, replace, name="a.py"):
        path = os.path.join(self.home, name)
        with open(path, "w", newline="") as f:
            f.write(text)
        with turnctx.begin(source="typed"):
            self.said = files._edit_file(path, find, replace)
        with open(path, newline="") as f:
            return f.read()

    def read(self, text, part):
        path = os.path.join(self.home, "a.py")
        with open(path, "w") as f:
            f.write(text)
        with turnctx.begin(source="typed"):
            return files._read_file(path, part)


class Reading(_Files):
    def test_the_number_ends_where_the_line_begins(self):
        rows = self.read(PY, "4-5").split("\n")[1:]
        self.assertEqual(rows, ["     4|            if x.ok:", "     5|                self.go(x)"])

    def test_what_it_shows_can_be_copied_numbers_and_all(self):
        shown = "\n".join(self.read(PY, "4-5").split("\n")[1:])
        new = "     4|            if x.ok:\n     5|                self.go(x)\n     6|                self.n = 1"
        for find in (shown, shown.split("|", 1)[1]):                 # the first number left out too
            got = self.edit(PY, find, new)
            self.assertEqual(got, PY.replace(IF, IF + "\n                self.n = 1"))
            self.assertNotIn("ignoring", self.said)

    def test_a_file_with_such_lines_of_its_own(self):
        table = "1|one\n2|two\n"
        self.assertEqual(self.edit(table, "1|one\n2|two", "1|one\n2|three", "t.txt"), "1|one\n2|three\n")


class Placing(_Files):
    def test_however_the_copy_is_off(self):
        want = PY.replace(IF, MORE)
        for how in (lambda t: shifted(t, 2), lambda t: shifted(t, 1), lambda t: shifted(t, 2, bare=False),
                    lambda t: deeper_by(t, 4), lambda t: deeper_by(t, 1),
                    lambda t: deeper_by(t, 2), lambda t: t.replace("    ", "\t")):
            got = self.edit(PY, how(IF), how(MORE))
            self.assertEqual(got, want, (how(IF), self.said))
            self.assertIn("ignoring spacing", self.said)
            self.assertIn("     6|                self.count += 1", self.said)          # the lines as they stand

    def test_lines_put_inside_something_new_go_in_with_it(self):
        got = self.edit(PY, shifted(IF, 2), "if self.on:\n                  if x.ok:\n                      self.go(x)")
        self.assertEqual(got, PY.replace(IF, "            if self.on:\n                if x.ok:\n                    self.go(x)"))

    def test_two_closing_braces_keep_their_own_depth(self):
        js = "function f() {\n    if (a) {\n        if (b) {\n            go();\n        }\n    }\n}\n"
        got = self.edit(js, "if (a) {\n          if (b) {\n              go();\n          }\n      }",
                        "if (a) {\n          if (b) {\n              go();\n              stop();\n          }\n      }", "a.js")
        self.assertEqual(got, js.replace("go();", "go();\n            stop();"))

    def test_a_file_in_tabs(self):
        tabs = PY.replace("    ", "\t")
        for size in (1, 2, 4):
            self.assertEqual(self.edit(tabs, deeper_by(IF, size), deeper_by(MORE, size)),
                             tabs.replace(IF.replace("    ", "\t"), MORE.replace("    ", "\t")))

    def test_windows_line_ends_stay(self):
        dos = PY.replace("\n", "\r\n")
        self.assertEqual(self.edit(dos, IF, MORE), PY.replace(IF, MORE).replace("\n", "\r\n"))

    def test_taking_lines_out(self):
        self.assertEqual(self.edit(PY, shifted(IF, 2), ""), PY.replace(IF + "\n", ""))

    def test_uneven_python_isnt_guessed(self):
        find, new = "if x.ok:\n       self.go(x)\n   return True", "if x.ok:\n       self.go(x)\n    self.n = 1\n   return True"
        self.assertEqual(self.edit(PY, find, new), PY)
        self.assertTrue(self.said.startswith("Not changed"), self.said)
        self.assertIn("     5|                self.go(x)", self.said)                    # what to copy
        self.assertIn("self.n = 1", self.edit(PY, find, new, "a.js"))                      # there it's only untidy

    def test_one_line_copied_from_its_first_word(self):
        self.edit(PY, "return True", "self.n = 1\nreturn True")
        self.assertIn("     6|        self.n = 1\n     7|return True", self.said)          # word for word: told how it stands
        self.edit(PY, "return True", "return False")
        self.assertNotIn("Those lines now", self.said)


if __name__ == "__main__":
    unittest.main()
