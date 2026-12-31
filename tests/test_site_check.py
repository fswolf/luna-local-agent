"""examples/jobs/site-check.sh with nuclei: the automatic scan and its
exclusions, nuclei's own time limit, and a scan stopped early still
reporting. Every tool it calls is a fake on PATH: nothing is scanned."""
import os
import shutil
import signal
import stat
import subprocess
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(HERE, "examples", "jobs", "site-check.sh")
FINDING = "[cookie-without-samesite] [http] [medium] https://example.com/ [\"OSTSESSID\"]"

FAKES = {
    "dig": "exit 0",
    "curl": "exit 7",
    "openssl": "exit 1",
    "nmap": "echo '443/tcp open  https   nginx'",
    # its arguments for the test to read, a finding, then it waits (exec: a signal reaches it)
    "nuclei": 'echo "$@" > "$FAKE_ARGS"; echo "$FAKE_FINDING"; exec sleep "${FAKE_SLEEP:-0}"',
}


@unittest.skipIf(os.name == "nt" or not shutil.which("bash") or not shutil.which("timeout"), "needs bash and timeout")
class SiteCheck(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.bin = os.path.join(self.dir, "bin")
        os.mkdir(self.bin)
        self.args = os.path.join(self.dir, "nuclei-args")

    def fakes(self, nuclei=True):
        for name, body in FAKES.items():
            if name == "nuclei" and not nuclei:
                continue
            path = os.path.join(self.bin, name)
            with open(path, "w") as f:
                f.write("#!/bin/bash\n" + body + "\n")
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)

    def env(self, **more):
        return dict(PATH=f"{self.bin}:/usr/bin:/bin", HOME=self.dir, FAKE_ARGS=self.args,
                    FAKE_FINDING=FINDING, LANG="C.UTF-8", **more)

    def run_it(self, *flags, nuclei=True, **env):
        self.fakes(nuclei)
        r = subprocess.run(["bash", SCRIPT, "example.com", *flags], capture_output=True, text=True,
                           env=self.env(**env), timeout=60)
        return r.stdout

    def test_without_nuclei_it_says_so_and_nothing_else_changes(self):
        out = self.run_it("--active", nuclei=False)
        self.assertIn("[INFO] nuclei isn't installed: its checks skipped (optional)", out)
        self.assertNotIn("nuclei:", out)
        self.assertIn("[OK] port 443 open", out)
        self.assertTrue(out.rstrip().splitlines()[-1].startswith("== summary:"))

    def test_the_automatic_scan_with_the_exclusions(self):
        out = self.run_it("--active", "--report")
        with open(self.args) as f:
            args = f.read().split()
        self.assertIn("-as", args)
        self.assertEqual(args[args.index("-etags") + 1], "intrusive,dos,fuzz,bruteforce,default-login")
        self.assertEqual(args[args.index("-rl") + 1], "20")
        self.assertIn("OSTSESSID", out)                                 # the finding makes the report
        self.assertIn("**Medium**", out)
        self.assertNotIn("Stopped early", out)

    def test_nuclei_past_its_limit_is_partial_not_a_hang(self):
        started = time.monotonic()
        out = self.run_it("--active", NUCLEI_MINUTES="0.03", FAKE_SLEEP="60")
        self.assertLess(time.monotonic() - started, 30)
        self.assertIn("[INFO] nuclei stopped after 0.03 minutes, before it finished: its findings here are partial", out)
        self.assertIn("OSTSESSID", out)                                 # what it found by then is kept

    def test_nuclei_that_fails_to_start_says_why(self):
        FAKES_FAIL = 'echo "[FTL] Could not run nuclei: no templates found" >&2; exit 1'
        self.fakes()
        with open(os.path.join(self.bin, "nuclei"), "w") as f:
            f.write("#!/bin/bash\n" + FAKES_FAIL + "\n")
        r = subprocess.run(["bash", SCRIPT, "example.com", "--active"], capture_output=True, text=True,
                           env=self.env(), timeout=60)
        self.assertIn("[INFO] nuclei didn't run (exit 1): [FTL] Could not run nuclei: no templates found", r.stdout)
        self.assertNotIn("nuclei found nothing", r.stdout)

    def test_stopped_mid_scan_it_reports_what_it_found(self):
        self.fakes()
        p = subprocess.Popen(["bash", SCRIPT, "example.com", "--active", "--report"], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True, env=self.env(FAKE_SLEEP="60"),
                             start_new_session=True)
        deadline = time.monotonic() + 30
        while not os.path.exists(self.args) and time.monotonic() < deadline:
            time.sleep(0.1)
        time.sleep(0.5)                                                  # its finding written
        os.killpg(p.pid, signal.SIGTERM)                                 # as run_command stops a command
        out, _ = p.communicate(timeout=20)
        lines = out.splitlines()
        self.assertEqual(lines[0], "**Stopped early, during nuclei (active, non-intrusive templates): "
                                   "these are the findings up to then.**")
        self.assertTrue(lines[1].startswith("**Security check: example.com**"))
        self.assertIn("OSTSESSID", out)
        self.assertEqual(p.returncode, 143)

    def test_stopped_by_run_command_with_timeout_in_front_it_still_reports(self):
        # what the model wrote (2026-12-31): the bash -c in front used to die first, and the
        # KILL that followed cut the report off: "(no output)"
        import sys
        sys.path.insert(0, HERE)
        from tests.offline import FAKE  # noqa: F401
        from tools import shell

        self.fakes()
        code, text, status = shell.execute(
            ["/bin/bash", "-c", f"timeout 420 bash {SCRIPT} example.com --active --report 2>&1"],
            self.dir, 2, 6000, self.env(FAKE_SLEEP="60"))
        self.assertIsNone(code)
        self.assertTrue(text.startswith("**Stopped early, during nuclei"), text[:200])
        self.assertIn("OSTSESSID", text)

    def test_the_length_is_said_up_front(self):
        out = self.run_it("--active", nuclei=False)
        self.assertEqual(out.splitlines()[1], "== the public face takes about a minute; ports a minute or two more, "
                                              "and nuclei up to 4 minutes")
        self.assertNotIn("takes about a minute", self.run_it("--active", "--report", nuclei=False))


if __name__ == "__main__":
    unittest.main()
