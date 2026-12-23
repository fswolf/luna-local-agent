"""try_page and page tests (tools/page.py, tools/page_runner.py): a web page
opened in a headless browser, steps done, values read before and after.
The real-browser tests skip without playwright and its Chromium.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from core import turnctx  # noqa: E402
from mind import workspace  # noqa: E402
from senses import vision  # noqa: E402
from tools import page  # noqa: E402
from tools.files import HOME  # noqa: E402

GAME = """<!doctype html><title>t</title><canvas id=c width=200 height=100></canvas><script>
let player = {x: 60}, keys = {}, last = 0, acc = 0;
addEventListener('keydown', e => keys[e.code] = true);
addEventListener('keyup', e => keys[e.code] = false);
function loop(now) {
  const dt = (now - last) / 1000; last = now; acc += dt;
  while (acc >= 1 / 60) { if (keys.ArrowRight) player.x += 3; acc -= 1 / 60; }
  requestAnimationFrame(loop);
}
%s
</script>"""
FROZEN = GAME % "loop();"                         # no timestamp: acc is NaN, nothing moves, nothing thrown
RUNS = GAME % "requestAnimationFrame(t => { last = t; loop(t); });"
BAD = """<script src="missing.js"></script><img src="https://example.com/x.png">
<script>console.error("boom"); undefinedThing();</script>"""


def browser():
    return page.ready()[0]


class Folder(unittest.TestCase):
    def setUp(self):
        self.ws = os.path.realpath(tempfile.mkdtemp(prefix="luna-page-test-", dir=HOME))
        self.addCleanup(shutil.rmtree, self.ws, True)
        for name, text in (("frozen.html", FROZEN), ("runs.html", RUNS), ("bad.html", BAD)):
            with open(os.path.join(self.ws, name), "w") as f:
                f.write(text)

    def pages(self, tests):
        os.makedirs(os.path.join(self.ws, "tests"), exist_ok=True)
        with open(os.path.join(self.ws, page.PAGES_FILE), "w") as f:
            f.write(tests if isinstance(tests, str) else json.dumps(tests))


@unittest.skipUnless(browser(), "no headless browser here (playwright)")
class InABrowser(Folder):
    def try_(self, name, **kw):
        with turnctx.begin(source="typed", workspace=self.ws), \
                mock.patch.object(vision, "_model_is_blind", return_value=False):
            text = page._try_page(name, **kw)
            return text, vision.take()

    def test_a_silent_freeze_shows(self):
        text, image = self.try_("frozen.html", steps=["hold ArrowRight 500"], watch=["player.x", "acc"],
                                expect=["player.x > 60"])
        self.assertIn("Errors thrown: none", text)
        self.assertIn("player.x: 60 -> 60", text)
        self.assertIn("acc: NaN -> NaN", text)                  # NaN stays NaN, not JSON's null
        self.assertIn("player.x > 60: NO", text)
        self.assertTrue(image.startswith("data:image/jpeg;base64,"))
        self.assertIn("arrive in the next message", text)

    def test_a_working_one(self):
        text, _ = self.try_("runs.html", steps=["hold ArrowRight 500"], watch=["player.x"], expect=["player.x > 60"])
        self.assertIn("player.x > 60: yes", text)

    def test_errors_missing_files_and_the_outside_world(self):
        text, _ = self.try_("bad.html")
        self.assertIn("undefinedThing is not defined", text)
        self.assertIn("error: boom", text)
        self.assertIn("missing.js", text)
        self.assertIn("Blocked (not on this machine):\n  https://example.com/x.png", text)
        self.assertNotIn("Failed to load resource", text)        # not said twice

    def test_a_bad_step_says_so(self):
        text, _ = self.try_("runs.html", steps=["dance", "hold ArrowRight"])
        self.assertIn("unknown step 'dance'", text)
        self.assertIn("hold needs a key and milliseconds", text)

    def test_a_blind_model_gets_no_picture(self):
        with turnctx.begin(source="typed", workspace=self.ws), \
                mock.patch.object(vision, "_model_is_blind", return_value=True):
            text = page._try_page("runs.html")
            self.assertIsNone(vision.take())
        self.assertNotIn("next message", text)

    def test_a_page_that_hangs_is_cut_off(self):
        with open(os.path.join(self.ws, "hang.html"), "w") as f:
            f.write("<script>setTimeout(() => { while (true) {} }, 200)</script>")
        with mock.patch.object(page, "TIMEOUT", 10):
            out = page.open_page("file://" + os.path.join(self.ws, "hang.html"), self.ws, ["wait 500"])
        self.assertIn("didn't finish within 10s", out["fatal"])

    def test_page_tests_run_with_the_check(self):
        self.pages([{"page": "runs.html", "steps": ["hold ArrowRight 500"], "expect": ["player.x > 60"]}])
        code, out, status = workspace.run_check("true", self.ws, timeout=200)
        self.assertEqual(code, 0, out)
        self.assertIn("PASS", out)
        self.pages([{"page": "frozen.html", "steps": ["hold ArrowRight 500"], "expect": ["player.x > 60"]},
                    {"page": "bad.html"}])
        code, out, status = workspace.run_check("true", self.ws, timeout=200)
        self.assertEqual(code, 1)
        self.assertIn("page tests failed", status)
        self.assertEqual(out.count("FAIL "), 2)
        # its last line stands for the whole check: what failed, not a note to the model
        last = out.strip().splitlines()[-1]
        self.assertTrue(last.startswith("page tests: 2 of 2 failed: frozen.html (player.x > 60: NO)"), last)
        self.assertNotIn("report it as it is", out)


class WithoutABrowser(Folder):
    def test_refused(self):
        with turnctx.begin(source="typed"):
            for p, why in (("http://example.com/", "only pages on this machine"), ("~/.ssh/id_rsa", "off limits"),
                           ("/etc/passwd", "outside your home"), ("", "no page")):
                self.assertIn(why, page._try_page(p), p)

    def test_relative_to_the_project(self):
        with turnctx.begin(source="typed", workspace=self.ws):
            url, root, shown, full = page._where("runs.html")
        self.assertEqual(full, os.path.join(self.ws, "runs.html"))
        self.assertEqual(root, self.ws)
        self.assertEqual(page._where("http://localhost:8000/")[1:], ("", "http://localhost:8000/", ""))

    def test_not_offered_without_it_and_says_how(self):
        with mock.patch.object(page, "ready", return_value=(False, "playwright isn't installed")):
            self.assertFalse(page.available())
            self.assertIn("pick the browser extra", page.why_unavailable())

    def test_why_the_browser_didnt_start_is_readable(self):
        banner = ("Traceback (most recent call last):\n  File \"x\", line 1\nplaywright._impl._errors.Error: "
                  "BrowserType.launch:\n╔════════╗\n║ Host system is missing dependencies to run browsers. ║\n"
                  "║ Missing libraries:     ║\n║     libnss3.so      ║\n╚════════╝")
        why = page._reason(banner)
        self.assertIn("missing dependencies", why)
        self.assertIn("libnss3.so", why)
        self.assertNotIn("═", why)
        self.assertEqual(page._reason(""), "no error was printed")

    def test_page_tests(self):
        self.assertEqual(page.run_tests(self.ws), (None, ""))     # none kept
        self.pages("not json")
        with mock.patch.object(page, "ready", return_value=(True, "")):
            self.assertFalse(page.run_tests(self.ws)[0])
        self.pages([{"page": "../elsewhere.html"}])
        with mock.patch.object(page, "ready", return_value=(True, "")):
            passed, text = page.run_tests(self.ws)
        self.assertFalse(passed)
        self.assertIn("no such page in the project", text)
        with mock.patch.object(page, "ready", return_value=(False, "playwright isn't installed")):
            passed, text = page.run_tests(self.ws)
        self.assertIsNone(passed)
        self.assertIn("skipped", text)

    def test_the_check_fails_when_page_tests_do(self):
        with mock.patch.object(page, "run_tests", return_value=(False, "page tests: FAIL game.html")):
            code, out, status = workspace.run_check("true", self.ws)
        self.assertEqual(code, 1)
        self.assertIn("FAIL game.html", out)
        with mock.patch.object(page, "run_tests", return_value=(None, "page tests skipped: no browser")):
            code, out, _ = workspace.run_check("true", self.ws)
        self.assertEqual(code, 0)
        self.assertIn("skipped", out)

    def test_a_work_step_is_told(self):
        from mind import worker

        with mock.patch.object(page, "ready", return_value=(True, "")):
            self.assertIn("try_page is the only way", worker._seeing_line())
        with mock.patch.object(page, "ready", return_value=(False, "no")):
            self.assertIn("You can't open a browser", worker._seeing_line())
            self.assertEqual(worker._page_line({"check_cmd": "web"}, self.ws), "")


if __name__ == "__main__":
    unittest.main()


class TestsThatCantRun(unittest.TestCase):
    def test_the_summary_says_the_step_not_the_expect_after_it(self):
        out = {"steps": [["press Space", ""], ["release Space", "unknown step 'release' (hold, press, type, click, wait)"]],
               "expect": {"player.y < 300": False}}
        self.assertIn("unknown step 'release'", page._why_failed(out))

    def test_an_expect_still_shows_when_the_steps_ran(self):
        out = {"steps": [["hold Space 300", ""]], "expect": {"player.y < 300": False}}
        self.assertEqual(page._why_failed(out), "player.y < 300: NO")

    def test_malformed_tests_are_found_without_a_browser(self):
        import tempfile, shutil
        ws = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, ws, True)
        os.makedirs(os.path.join(ws, "tests"))
        with open(os.path.join(ws, "tests", "pages.json"), "w") as f:
            json.dump([{"page": "game.html", "steps": ["hold Space 300"]},
                       {"page": "game.html", "steps": ["press Space", "release Space", "hold Space"]}], f)
        found = page.malformed_tests(ws)
        self.assertEqual(len(found), 2)
        self.assertIn("unknown step 'release'", found[0])
        self.assertIn("hold needs a key and milliseconds", found[1])
