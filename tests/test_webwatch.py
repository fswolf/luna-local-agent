"""The webwatch plugin (plugins/webwatch.py): the HTTP and certificate lookups
are fakes, so no real site is contacted."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from plugins import webwatch  # noqa: E402


def response(status, text=""):
    return SimpleNamespace(status_code=status, text=text)


class TargetsFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="webwatch-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.file = os.path.join(self.tmp, "webwatch.json")
        patcher = mock.patch.object(webwatch, "TARGETS_FILE", self.file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, data):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_parses_targets(self):
        self.write({"targets": [
            {"name": "store", "url": "https://store.example.com/", "expect": 200},
            {"name": "api", "url": "https://api.example.com/health", "contains": "ok", "max_ms": 3000},
        ]})
        got = webwatch.targets()
        self.assertEqual(list(got), ["store", "api"])
        self.assertEqual(got["api"]["contains"], "ok")
        self.assertEqual(got["api"]["max_ms"], 3000)

    def test_a_missing_file_and_bad_json_are_told_apart(self):
        with self.assertRaises(webwatch.Cant) as ctx:
            webwatch.targets()
        self.assertIn("No webwatch targets file:", str(ctx.exception))
        with open(self.file, "w", encoding="utf-8") as f:
            f.write("{not json")
        with self.assertRaises(webwatch.Cant) as ctx:
            webwatch.targets()
        self.assertIn("isn't valid JSON", str(ctx.exception))

    def test_a_target_needs_an_http_url_and_a_unique_name(self):
        self.write({"targets": [{"name": "a", "url": "ftp://x"}]})
        with self.assertRaises(webwatch.Cant):
            webwatch.targets()
        self.write({"targets": [{"name": "a", "url": "https://x"}, {"name": "a", "url": "https://y"}]})
        with self.assertRaises(webwatch.Cant):
            webwatch.targets()


class Checking(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(webwatch, "_cert_days_for", lambda url, timeout: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.target = {"name": "x", "url": "https://x.example.com/", "expect": 200,
                       "contains": None, "not_contains": None, "max_ms": None}

    def test_a_good_answer(self):
        with mock.patch.object(webwatch.requests, "get", return_value=response(200, "all good")) as get:
            got = webwatch._check(self.target, 5)
        self.assertTrue(got["ok"])
        self.assertEqual(got["status"], 200)
        self.assertEqual(got["reason"], "")
        self.assertTrue(get.called)

    def test_a_wrong_status_is_down(self):
        with mock.patch.object(webwatch.requests, "get", return_value=response(500, "boom")):
            got = webwatch._check(self.target, 5)
        self.assertFalse(got["ok"])
        self.assertIn("500", got["reason"])

    def test_missing_and_unexpected_text_are_down(self):
        t = dict(self.target, contains="ok")
        with mock.patch.object(webwatch.requests, "get", return_value=response(200, "nope")):
            self.assertFalse(webwatch._check(t, 5)["ok"])
        t = dict(self.target, not_contains="error")
        with mock.patch.object(webwatch.requests, "get", return_value=response(200, "an error occurred")):
            self.assertFalse(webwatch._check(t, 5)["ok"])

    def test_a_failed_request_is_down(self):
        with mock.patch.object(webwatch.requests, "get", side_effect=Exception("boom")):
            got = webwatch._check(self.target, 5)
        self.assertFalse(got["ok"])


class Changes(unittest.TestCase):
    def test_down_back_and_certificate(self):
        up = {"ok": True, "reason": "", "status": 200, "ms": 100, "cert_days": 20}
        down = {"ok": False, "reason": "timed out", "status": None, "ms": None, "cert_days": None}
        self.assertEqual(webwatch.changes(up, down, "store", 14), [("down", "store is down: timed out.")])
        self.assertEqual(webwatch.changes(down, up, "store", 14), [("back", "store is back up: HTTP 200, 100 ms.")])

        short = dict(up, cert_days=5)
        self.assertEqual(webwatch.changes(up, short, "store", 14),
                         [("cert", "store's certificate expires in 5 days.")])


class StatusTool(unittest.TestCase):
    def test_status_lists_each_site(self):
        targets = {"store": {"name": "store", "url": "https://store.example.com/", "expect": 200,
                             "contains": None, "not_contains": None, "max_ms": None}}
        readings = {"store": {"ok": True, "status": 200, "ms": 123, "cert_days": 30}}
        with mock.patch.dict(webwatch._targets, targets, clear=True), \
                mock.patch.object(webwatch, "look", lambda: readings):
            out = webwatch._webwatch_status()
        self.assertIn("store: HTTP 200, 123 ms, certificate 30 days left.", out)

    def test_prompt_line_names_the_down_sites(self):
        with mock.patch.dict(webwatch._state, {"store": {"name": "store", "ok": False}}, clear=True):
            self.assertEqual(webwatch.prompt_line(), "Websites down: store.\n")


if __name__ == "__main__":
    unittest.main()
