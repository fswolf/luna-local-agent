"""run_command's time limit: its own timeout argument (capped), the line
that says a stopped command's output is partial, and TERM before KILL so
a script can say what it had done."""
import os
import shutil
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

import config  # noqa: E402
from core import turnctx  # noqa: E402
from tools import shell  # noqa: E402


@unittest.skipIf(os.name == "nt" or not shutil.which("bash"), "needs bash")
class Limit(unittest.TestCase):
    def run_it(self, command, usual=1, **kw):
        self.asked = []
        approve = lambda *a, **k: self.asked.append(a) or True  # noqa: E731
        with mock.patch.object(config, "SHELL_TIMEOUT", usual, create=True), \
                mock.patch.object(config, "SHELL_ENABLED", True, create=True), mock.patch("ui.add_message"):
            with turnctx.begin(remote="test", approver=approve):
                started = time.monotonic()
                out = shell._run_command(command, **kw)
        self.took = time.monotonic() - started
        return out

    def popup(self):
        return "\n".join(map(str, self.asked))

    def test_stopped_by_the_limit_says_it_is_partial_and_how_to_finish(self):
        out = self.run_it("echo started; sleep 30")
        self.assertIn("(Stopped at 1 s, before it finished: the output below is partial. "
                      "To let it finish, run it again with timeout up to 600.)", out)
        self.assertIn("started", out)
        self.assertLess(self.took, 15)

    def test_the_timeout_argument_lets_it_finish(self):
        out = self.run_it("sleep 1.5; echo done", timeout=4)
        self.assertIn("exit code 0", out)
        self.assertIn("done", out)
        self.assertIn("timeout: 4s", self.popup())                   # you see what you approve

    def test_the_timeout_argument_is_capped(self):
        self.run_it("true", timeout=5000)
        self.assertIn(f"timeout: {shell.MAX_TIMEOUT}s", self.popup())
        for odd in ("nonsense", 0, -5):
            self.asked = []
            self.run_it("true", timeout=odd)
            self.assertIn("timeout: 1s", self.popup())               # the usual limit
        self.run_it("true", usual=900, timeout=800)                     # a higher shell.timeout still holds
        self.assertIn("timeout: 800s", self.popup())

    def test_a_script_is_asked_to_stop_first(self):
        out = self.run_it("trap 'echo cleaned up; exit 3' TERM; echo going; sleep 30")
        self.assertIn("cleaned up", out)
        self.assertLess(self.took, 15)

    def test_one_that_ignores_it_is_made_to(self):
        with mock.patch.object(shell, "GRACE", 1):
            out = self.run_it("trap '' TERM; echo stubborn; sleep 30")
        self.assertIn("stubborn", out)
        self.assertIn("Stopped at 1 s", out)
        self.assertLess(self.took, 15)

    def test_a_script_behind_a_wrapper_still_gets_to_finish(self):
        # the bash -c in front dies at once on TERM; the script under it is still printing
        out = self.run_it("timeout 30 bash -c 'trap \"sleep 0.5; echo report; exit 3\" TERM; sleep 30' 2>&1", timeout=1)
        self.assertIn("report", out)
        self.assertLess(self.took, 15)

    def test_a_leading_timeout_is_the_limit_it_meant(self):
        self.run_it("timeout 420 true")
        self.assertIn(f"timeout: {420 + shell.GRACE:g}s", self.popup())
        self.run_it("timeout 420 true", timeout=30)                     # the argument wins
        self.assertIn("timeout: 30s", self.popup())
        self.run_it("timeout 2h true")
        self.assertIn(f"timeout: {shell.MAX_TIMEOUT}s", self.popup())   # capped

    def test_what_counts_as_a_leading_timeout(self):
        for line, secs in (("timeout 420 bash scan.sh", 420), ("timeout 5m nuclei -u x", 300),
                           ("timeout -s INT 90 x", 90), ("timeout --foreground -k 5 2.5 x", 2.5),
                           ("timeout --signal=INT 1h x", 3600),
                           ("a || timeout 180 a", 0), ("echo timeout 30 x", 0), ("timeout 420", 0),
                           ("timeout abc x", 0), ("timeouts 30 x", 0)):
            self.assertEqual(shell._leading_timeout(line), secs, line)

    def test_the_model_is_told_where_the_limit_is(self):
        import tools

        fn = tools._REGISTRY["run_command"]["spec"]["function"]
        self.assertIn("a \"timeout\" command inside the line can't make the limit longer", fn["description"])
        self.assertEqual(fn["parameters"]["properties"]["timeout"]["description"],
                         "Seconds before the command is stopped. Default 60, at most 600. "
                         "Set it for anything that takes longer than a minute.")

if __name__ == "__main__":
    unittest.main()
