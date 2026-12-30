"""A line too long to show whole (tools/longline.py): minified code, data saved on one line."""
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

from core import turnctx  # noqa: E402
from mind import workspace  # noqa: E402
from tests.test_coding import Base, _read, _write  # noqa: E402
from tools import files, longline  # noqa: E402

try:
    import cssbeautifier  # noqa: F401
    import jsbeautifier  # noqa: F401
except ImportError:
    jsbeautifier = None

ONE = "function add(a,b){return a+b}" * 2500


class LongLine(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(files, "_ask", return_value=True)
        p.start()
        self.addCleanup(p.stop)

    def path(self, name, text=ONE):
        _write(self.ws, name, text)
        return os.path.join(self.ws, name)

    def run_in(self, fn, *args, **turn):
        with turnctx.begin(source="typed", **turn):
            return fn(*args)

    def test_a_read_says_it_was_cut(self):
        p = self.path("app.js")
        for part in ("", "1", "1-50"):
            out = self.run_in(files._read_file, p, part)
            self.assertIn(f"is {len(ONE):,} characters long. Only the first 12,000 are shown.", out, part)
            self.assertIn("change the source file instead", out)
            self.assertNotIn("like 1-0", out)

    def test_the_lines_after_it_can_still_be_read(self):
        p = self.path("app.js", ONE + "\nlast();\n")
        self.assertIn("read on from 2", self.run_in(files._read_file, p, "1-2"))
        self.assertIn("last();", self.run_in(files._read_file, p, "2"))
        p = self.path("app.js", "// one\n" + ONE + "\nlast();\n")
        out = self.run_in(files._read_file, p, "1-3")
        self.assertIn("read on from 2", out)
        self.assertIn("Only the first", self.run_in(files._read_file, p, "2"))

    def test_a_first_line_of_exactly_the_limit(self):
        p = self.path("app.js", "x" * longline.room() + "\n" + "y();\n" * 3000)
        out = self.run_in(files._read_file, p, "")
        self.assertNotIn("lines 1-0", out)
        self.assertIn("lines 1-1 of", out)

    def test_old_mac_line_endings(self):
        """\r alone doesn't end a line (grep and wc agree): the file is one long line, said so, never empty."""
        p = self.path("mac.js", "a();\r" * 4000)
        out = self.run_in(files._read_file, p, "")
        self.assertTrue(out.startswith("a();\r"), out[:40])
        self.assertIn("Line 1 of", out)
        self.assertIn("is 20,000 characters long", out)

    def test_every_tool_counts_the_same_lines(self):
        """A form feed, a Unicode line separator and Windows endings: line 2 is line 2 everywhere."""
        from tools import code, unseen

        text = "// top\x0c more \u2028 still line one\r\nfind_me = 1\r\n" + ONE + "\r\nlast();\r\n"
        p = self.path("ff.js", text)
        self.assertEqual(files.lines_of(text)[1], "find_me = 1")
        self.assertEqual(len(files.lines_of(text)), 4)
        self.assertIn("2|find_me = 1", self.run_in(files._read_file, p, "2"))
        self.assertIn("lines 1-2 of 4", self.run_in(files._read_file, p, ""))          # the plain read stops before the long one
        self.assertEqual([h[1] for h in files._search_py("find_me", p, (), True)], [2])
        self.assertTrue(code._where(p, 1).endswith("2  find_me = 1"))                  # code tools: 0-based in, line 2 out
        self.assertEqual(longline.first(text), 3)
        self.assertIn(f"Line 3 of", self.run_in(files._read_file, p, "3"))
        self.assertIn(f"is {len(ONE):,} characters long", self.run_in(files._edit_file, p, "nowhere", "x"))
        rows = text.split("\n")                                                          # the overwrite check's own count
        self.assertEqual(rows[1].strip(), "find_me = 1")

    def test_an_ordinary_file_says_nothing(self):
        p = self.path("app.js", "one();\n" * 3000)
        self.assertNotIn("characters long", self.run_in(files._read_file, p, ""))
        self.assertNotIn("characters long", self.run_in(files._read_file, p, "1-9"))

    def test_a_picture_in_a_source_file_isnt_called_minified(self):
        p = self.path("page.js", "code();\n" * 9000 + "const img = '" + "A" * 20000 + "';\n")
        out = self.run_in(files._read_file, p, "9001")
        self.assertIn("characters long", out)
        self.assertNotIn("minified", out)
        self.assertNotIn("minified", self.run_in(files._edit_file, p, "const img", "const pic"))

    def test_an_edit(self):
        p = self.path("app.js", ONE + "unique()")
        out = self.run_in(files._edit_file, p, "unique()", "other()")
        self.assertTrue(out.startswith("Edited"), out[:200])
        self.assertIn("minified", out)
        self.assertTrue(_read(self.ws, "app.js").endswith("other()"))
        self.assertIn("minified", self.run_in(files._edit_file, p, "add(a,b)", "x"))         # many times
        self.assertLess(len(self.run_in(files._edit_file, p, "nowhere", "x")), 4000)         # not there

    def test_the_popup_shows_the_change_not_the_line(self):
        p = self.path("app.js", ONE[:30000] + "speed=0.25" + ONE[30000:])
        with mock.patch.object(files, "_ask", return_value=True) as ask:
            self.run_in(files._edit_file, p, "speed=0.25", "speed=0.35")
        body = ask.call_args.args[2]
        self.assertLess(max(map(len, body)), 1000)
        gone = next(x for x in body if x.startswith("-") and not x.startswith("---"))
        came = next(x for x in body if x.startswith("+") and not x.startswith("+++"))
        self.assertIn("speed=0.25", gone)
        self.assertIn("speed=0.35", came)
        self.assertIn("… [29,8", gone)                                 # what's left out, counted
        self.assertTrue(_read(self.ws, "app.js").count("speed=0.35") == 1)   # the file itself: whole

    def test_the_popup_for_a_new_file_and_an_ordinary_change(self):
        with mock.patch.object(files, "_ask", return_value=True) as ask:
            self.run_in(files._write_file, os.path.join(self.ws, "new.js"), "- " + ONE + "\nend();\n")
        body = ask.call_args.args[2]
        self.assertTrue(body[0].startswith("- function add"))
        self.assertTrue(body[0].endswith(f"… [{len(ONE) + 2 - 400:,} characters]"))   # cut, not read as a removed line
        self.assertEqual(body[1], "end();")
        short = ["--- a", "+++ b", "@@ -1 +1 @@", "-x = 1", "+x = 2", " y"]
        self.assertEqual(files._shown(short), short)                    # nothing long: as it was
        sql = ["--- a", "+++ b", "@@ -1 +1 @@", "---" + "x" * 5000, "+--" + "y" * 5000]
        self.assertTrue(all(len(x) < 1000 for x in files._shown(sql)))  # a line that starts "--" is still a line

    def copy_made(self, name, text, **turn):
        p = self.path(name, text)
        line = self.run_in(longline.command, p, **turn)
        if turn and workspace.sandbox_ok()[0]:
            code, out, _ = workspace.run(line, self.ws)
            self.assertEqual(code, 0, out)
        else:
            subprocess.run(line, shell=True, check=True, capture_output=True)
        self.assertEqual(_read(self.ws, name), text)                                        # the file itself: as it was
        stem, ext = os.path.splitext(name)
        return _read(self.ws, f"{stem}.readable{ext}")

    @unittest.skipIf(jsbeautifier is None or os.name == "nt", "jsbeautifier isn't installed")
    def test_the_command_works(self):
        for turn in ({}, {"workspace": self.ws}):                 # at the desk, and boxed in as background work is
            with self.subTest(**turn):
                self.assertGreater(self.copy_made("my app.js", ONE, **turn).count("\n"), 2500)
                self.assertGreater(self.copy_made("s.css", "a{color:red}" * 2000, **turn).count("\n"), 2000)
                rows = [{"n": i} for i in range(3000)]
                self.assertGreater(self.copy_made("d.json", json.dumps(rows), **turn).count("\n"), 3000)

    def test_no_command_for_what_it_cant_do(self):
        self.assertEqual(longline.command("/x/notes.txt"), "")
        with mock.patch("importlib.util.find_spec", return_value=None):
            self.assertEqual(longline.command("/x/app.js"), "")
        self.assertIn("use run_command to search it", longline.note("/x/notes.txt", "x" * 20000, 1, "x" * 20000))

    def test_a_package_with_no_folder_is_left_out_of_the_box(self):
        spec = mock.Mock(submodule_search_locations=["/nowhere/jsbeautifier.zip/jsbeautifier"])
        with mock.patch("importlib.util.find_spec", return_value=spec):
            argv = workspace.sandbox_argv(["true"], self.ws)
        self.assertNotIn("/nowhere/jsbeautifier.zip/jsbeautifier", argv)

    @unittest.skipUnless(shutil.which("bwrap"), "no bubblewrap")
    def test_what_the_box_lets_in_is_read_only(self):
        if workspace.sandbox_ok()[0] and jsbeautifier:
            code, _out, _ = workspace.run(f"touch {workspace.BEAUTIFY_IN_BOX}/jsbeautifier/x", self.ws)
            self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
