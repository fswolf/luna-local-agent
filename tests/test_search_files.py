"""search_files (tools/files.py) never says "No match" for something that's there.

Of the first 171 searches a project's work steps made (2026-12-22 to 25), 82 did:
a pattern sent without regex, or a files filter with a path in it."""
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

GAME = """const KEYS = {ArrowLeft: 'left', ArrowRight: 'right'};
const LEVELS = [[1]];
function startGame() { load(LEVELS[0]); }
function movePlayer() {
  if (keys.jump || keys.left) player.vy = 0;
}
window.addEventListener('keydown', e => {});
window.addEventListener('keyup', e => {});
""" + "// tick\n" * 30


class _Search(unittest.TestCase):
    RG = None

    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.site = os.path.join(self.home, "box", "site")
        for rel, text in (("assets/js/game.js", GAME), ("game.html", '<p id="movePlayer">\n'),
                          ("made/game.js", "movePlayer in a build\n"), ("api.pem", "movePlayer\n")):
            full = os.path.join(self.site, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as f:
                f.write(text)
        with open(os.path.join(self.site, ".gitignore"), "w") as f:
            f.write("made/\n")
        os.makedirs(os.path.join(self.site, ".git"))
        for p in (mock.patch.object(files, "HOME", self.home), mock.patch.dict(os.environ, HOME=self.home),
                  mock.patch.object(files.shutil, "which", lambda name: self.RG)):
            p.start()
            self.addCleanup(p.stop)

    def find(self, text, only="", regex=False, path="~/box/site"):
        with turnctx.begin(source="typed"):
            return files._search_files(text, path, only, regex)


class WithoutRipgrep(_Search):
    def test_a_filter_however_its_put(self):
        for only in ("assets/js/game.js", "./assets/js/game.js", "site/assets/js/game.js", "~/box/site/assets/js/game.js",
                     "js/game.js", "assets/js", "assets/js/", "assets/**/*.js", "assets/js/*.{js,ts}", "'assets/js/game.js'"):
            out = self.find("movePlayer", only)
            self.assertIn("assets/js/game.js:4: function movePlayer() {", out, only)
            self.assertNotIn("game.html", out, only)
        for only in ("*.js", "js", ".js", "**/*.js", "game.js", "*.{js,css}"):
            out = self.find("movePlayer", only)
            self.assertIn("assets/js/game.js:4:", out, only)
            self.assertNotIn("game.html", out, only)
        both = self.find("movePlayer", "*.js, *.html")
        self.assertIn("game.html:1:", both)
        self.assertIn("assets/js/game.js:4:", both)

    def test_a_file_asked_for_by_name_is_searched_even_when_git_ignores_it(self):
        self.assertIn("made/game.js:1:", self.find("movePlayer", "made/game.js"))

    def test_all_but_some_files_and_the_folder_itself(self):
        out = self.find("movePlayer", "!*.html")
        self.assertIn("game.js", out)
        self.assertNotIn("game.html", out)
        self.assertNotIn("No file here", out)
        self.assertNotIn("No file here", self.find("movePlayer", "~/box/site"))

    def test_a_filter_nothing_matches_says_so_and_looks_anyway(self):
        out = self.find("movePlayer", "player.js")
        self.assertIn("No file here matches 'player.js'", out)
        self.assertIn("assets/js/game.js:4:", out)

    def test_a_pattern_is_noticed(self):
        for text, line in (("keydown|keyup", 7), (r"function movePlayer\(\)", 4), (r"LEVELS\[0\]", 3), ("keys.*jump", 5),
                           (r"window\.addEventListener", 7), (r"^const LEVELS", 2)):
            out = self.find(text)
            self.assertIn(f"assets/js/game.js:{line}:", out, text)
            self.assertIn("read as a pattern", out, text)

    def test_plain_text_is_plain_text_first(self):
        out = self.find("load(LEVELS[0])")
        self.assertIn("game.js:3:", out)
        self.assertNotIn("read as", out)
        for text in ("LEVELS[0]", "load(LEVELS[0]"):             # sent as a pattern, and it isn't one
            self.assertIn("read as plain text", self.find(text, regex=True))
            self.assertIn("game.js:3:", self.find(text, regex=True))

    def test_several_lines(self):
        out = self.find("function movePlayer() {\n  if (keys.jump")
        self.assertIn("Searched for one line of that", out)
        self.assertIn("game.js:4:", out)

    def test_what_isnt_there_isnt_there(self):
        for text, only in (("notHere", ""), ("nor|this_one", ""), ("notHere", "assets/js/game.js"), ("a(b", "")):
            self.assertTrue(self.find(text, only).startswith("No match for"), text)

    def test_one_file_is_that_file(self):
        out = self.find("movePlayer", path="~/box/site/made/game.js")
        self.assertEqual(out.count("game.js:"), 1)               # not every game.js under its folder
        self.assertIn("made/game.js:1:", out)

    def test_many_in_one_file_says_there_are_more(self):
        out = self.find("tick")
        self.assertEqual(out.count("// tick"), files.PER_FILE)
        self.assertIn(f"only the first {files.PER_FILE} in", out)

    def test_keys_stay_out(self):
        self.assertNotIn("api.pem", self.find("movePlayer"))
        self.assertNotIn("api.pem:", self.find("movePlayer", "api.pem"))
        self.assertIn("No match", self.find("movePlayer", "../../../etc/passwd").replace("No file here matches", "No match"))


@unittest.skipUnless(shutil.which("rg"), "ripgrep isn't installed")
class WithRipgrep(WithoutRipgrep):
    RG = shutil.which("rg")


del _Search

if __name__ == "__main__":
    unittest.main()
