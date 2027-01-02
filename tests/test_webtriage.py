"""The webtriage plugin (plugins/webtriage.py): local scans against temporary web
roots, and a fake ssh, so nothing touches a real server."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from plugins import webtriage  # noqa: E402


class TargetsFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="webtriage-targets-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.file = os.path.join(self.tmp, "webtriage.json")
        patcher = mock.patch.object(webtriage, "TARGETS_FILE", self.file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, data):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_a_missing_file_says_where_it_goes(self):
        out = webtriage._scan()
        self.assertIn("No webtriage targets file:", out)
        self.assertIn("webtriage.json", out)
        self.assertIn('"targets"', out)

    def test_broken_json_and_missing_root_are_told_apart(self):
        with open(self.file, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertIn("isn't valid JSON", webtriage._scan())
        self.write({"targets": {"site": {"host": ""}}})
        self.assertIn('target "site" needs a "root" directory', webtriage._scan())

    def test_listing_and_unknown_target(self):
        self.write({"targets": {"site": {"root": "/srv/site", "host": "ryan@example",
                                         "logs": ["/var/log/a.log"]}}})
        listed = webtriage._scan()
        self.assertIn("site: ryan@example, root /srv/site, 1 log file(s)", listed)
        self.assertIn('No webtriage target called "other"', webtriage._scan("other"))


class Scanning(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="webtriage test ")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = os.path.join(self.tmp, "my app")

        self.write(self.root, "index.php", '<?php echo "hello";\n')
        self.write(self.root, "scp/q10c037bd85.php", "<?=$_POST[0];\n")
        self.write(self.root, "uploads/evil.php", "<?php system($_POST['cmd']); ?>\n")
        self.write(self.root, "views/page.php", "<?php echo 'needle'; ?>\n")
        self.write(self.root, "views/decoder.php", "<?php $x = base64_decode($y);\n")
        ww = self.write(self.root, "cache/data.txt", "x\n")
        os.chmod(ww, 0o666)

        self.clean = os.path.join(self.tmp, "clean app")
        self.write(self.clean, "index.php", '<?php echo "ok";\n')

        self.log = os.path.join(self.tmp, "access.log")
        with open(self.log, "w", encoding="utf-8") as f:
            f.write('10.0.0.5 - - [25/Dec/2026:01:54:00] "POST /support/tickets.php HTTP/1.1" 200 - '
                    'objattr=O:9:"ModelMeta" cleaners\n')
            f.write('10.0.0.5 - - [25/Dec/2026:02:00:00] "GET /scp/q10c037bd85.php HTTP/1.1" 200 -\n')

        self.targets = os.path.join(self.tmp, "webtriage.json")
        with open(self.targets, "w", encoding="utf-8") as f:
            json.dump({"targets": {
                "site": {"root": self.root, "logs": [self.log]},
                "clean": {"root": self.clean},
                "bare": {"root": self.root},
                "nolog": {"root": self.root, "logs": [os.path.join(self.tmp, "missing.log")]},
                "broken": {"root": os.path.join(self.tmp, "nope")},
            }}, f)
        patcher = mock.patch.object(webtriage, "TARGETS_FILE", self.targets)
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def write(root, rel, text):
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_the_osticket_shape(self):
        out = webtriage._scan("site", names=["q*.php"],
                           terms=["objattr=", "<?=$_POST[0];", "cleaners"])
        self.assertIn(f"== webtriage: site (this computer, root {self.root})", out)
        self.assertRegex(out, r"\[HIGH\] file matches an indicator name: .*scp/q10c037bd85\.php")
        self.assertRegex(out, r"\[HIGH\] short webshell pattern: .*scp/q10c037bd85\.php:1: <\?=\$_POST\[0\];")
        self.assertRegex(out, r"\[HIGH\] short webshell pattern: .*uploads/evil\.php:1:")
        self.assertRegex(out, r"\[MED\] PHP file in an upload/cache/temp directory: .*uploads/evil\.php")
        self.assertRegex(out, r"\[LOW\] suspicious PHP construct \(heuristic\): .*views/decoder\.php:1:")
        self.assertRegex(out, r'\[HIGH\] file contains indicator "<\?=\$_POST\[0\];": .*scp/q10c037bd85\.php:1:')
        self.assertRegex(out, r"\[HIGH\] log matches indicator .*access\.log:1: .*objattr=")
        self.assertRegex(out, r"\[HIGH\] log matches indicator .*access\.log:2: .*q10c037bd85\.php")
        self.assertRegex(out, r"\[LOW\] world-writable file: .*cache/data\.txt")
        self.assertIn("no git repository under root", out)
        self.assertRegex(out, r"== summary: \d+ high, \d+ medium, \d+ low")

    def test_a_planted_name_is_found_in_the_log_even_when_given_as_a_glob(self):
        out = webtriage._scan("site", names=["q*.php"])
        self.assertRegex(out, r'\[HIGH\] log matches indicator "q10c037bd85\.php": .*access\.log:2:')

    def test_a_term_in_a_file_is_found(self):
        out = webtriage._scan("site", terms=["needle"])
        self.assertRegex(out, r'\[HIGH\] file contains indicator "needle": .*views/page\.php:1:')

    def test_terms_are_data_not_shell(self):
        marker = os.path.join(self.tmp, "pwned")
        out = webtriage._scan("site", terms=["$(touch " + marker + ")"])
        self.assertFalse(os.path.exists(marker))
        self.assertIn("no files contained the indicator terms", out)

    def test_a_clean_app_has_no_highs(self):
        out = webtriage._scan("clean")
        self.assertNotIn("[HIGH]", out)
        self.assertIn("no suspicious PHP constructs found", out)
        self.assertIn("no PHP files in upload/cache/temp directories", out)
        self.assertIn("no world-writable files found", out)

    def test_a_missing_root_is_reported(self):
        out = webtriage._scan("broken")
        self.assertIn("is not a directory", out)

    def test_logs_say_when_they_are_missing_or_not_configured(self):
        self.assertIn("[INFO] log not found:", webtriage._scan("nolog"))
        self.assertIn("[INFO] no logs configured for this target", webtriage._scan("bare"))

    def test_a_scan_can_be_limited_to_a_recent_window(self):
        out = webtriage._scan("clean", since="1 hour ago")
        self.assertIn("[INFO] modified since \"1 hour ago\":", out)
        self.assertIn("index.php", out)
        self.assertNotIn("[OK] no files modified since", out)

    def test_a_too_long_term_is_refused(self):
        out = webtriage._scan("site", terms=["x" * (webtriage.MAX_INDICATOR_CHARS + 1)])
        self.assertIn("at most", out)

    def test_indicators_are_capped(self):
        out = webtriage._scan("site", terms=[str(i) for i in range(webtriage.MAX_INDICATORS + 1)])
        self.assertIn("give at most", out)

    def test_a_remote_target_uses_ssh_batch_mode(self):
        spec = {"host": "ryan@example", "root": "/var/www/app", "logs": [], "port": 2222}
        fake = mock.Mock()
        fake.returncode = 0
        fake.communicate.return_value = (b"NOGIT\nDONE\n", b"")
        with mock.patch.object(webtriage, "targets", lambda: {"site": spec}), \
                mock.patch.object(webtriage.subprocess, "Popen", return_value=fake) as popen:
            out = webtriage._scan("site", names=["q*.php"])
        argv = popen.call_args.args[0]
        self.assertEqual(argv[0], "ssh")
        self.assertIn("BatchMode=yes", argv)
        self.assertIn("-p", argv)
        self.assertEqual(argv[-4:], ["--", "ryan@example", "bash", "-s"])
        self.assertIn(b"q*.php", fake.communicate.call_args.kwargs["input"])
        self.assertIn("== webtriage: site (ryan@example, root /var/www/app)", out)


if __name__ == "__main__":
    unittest.main()
