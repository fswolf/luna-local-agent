"""The webwatch plugin (plugins/webwatch.py): the HTTP and certificate lookups
are fakes, so no real site is contacted."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from plugins import webwatch  # noqa: E402


def response(status, text=""):
    return SimpleNamespace(status_code=status, text=text)


def reading(ok, reason="", status=200, ms=100, cert_days=None):
    return {"ok": ok, "reason": reason, "status": status, "ms": ms, "cert_days": cert_days}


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


class CertText(unittest.TestCase):
    def test_expired_and_upcoming(self):
        self.assertEqual(webwatch._cert_text("store", -3), "store's certificate expired 3 days ago.")
        self.assertEqual(webwatch._cert_text("store", 5), "store's certificate expires in 5 days.")


class Look(unittest.TestCase):
    """The state machine: down needs two failures, back on recovery, slow twice,
    and a certificate warning is said once."""

    def make_target(self, name="x", **kw):
        target = {"name": name, "url": "https://x.example.com/", "expect": 200,
                  "contains": None, "not_contains": None, "max_ms": None}
        target.update(kw)
        return target

    def test_one_failure_says_nothing_two_say_down_then_back(self):
        target = self.make_target()
        readings = [
            reading(False, "timed out", None, None),
            reading(False, "timed out", None, None),
            reading(True, status=200, ms=100),
        ]
        with mock.patch.dict(webwatch._targets, {"x": target}, clear=True), \
                mock.patch.dict(webwatch._state, {}, clear=True), \
                mock.patch.object(webwatch, "_reload_targets"), \
                mock.patch.object(webwatch, "_save_state"), \
                mock.patch.object(webwatch, "_check", side_effect=readings), \
                mock.patch.object(webwatch, "_tell") as tell:
            webwatch._look(True)
            self.assertEqual(tell.call_count, 0)          # one blip: nothing said
            webwatch._look(True)
            tell.assert_called_once_with("down", "x is down: timed out.")
            webwatch._look(True)
            self.assertEqual(tell.call_args_list[1], mock.call("back", "x is back up: HTTP 200, 100 ms."))

    def test_an_expired_certificate_says_expired_days_ago(self):
        target = self.make_target()
        with mock.patch.dict(webwatch._targets, {"x": target}, clear=True), \
                mock.patch.dict(webwatch._state, {}, clear=True), \
                mock.patch.object(webwatch, "_reload_targets"), \
                mock.patch.object(webwatch, "_save_state"), \
                mock.patch.object(webwatch, "_check", return_value=reading(True, cert_days=-3)), \
                mock.patch.object(webwatch, "_tell") as tell:
            webwatch._look(True)
        tell.assert_called_once_with("cert", "x's certificate expired 3 days ago.")

    def test_slow_twice_then_back_to_normal(self):
        target = self.make_target(max_ms=1000)
        readings = [
            reading(True, ms=5000),
            reading(True, ms=5000),
            reading(True, ms=100),
        ]
        with mock.patch.dict(webwatch._targets, {"x": target}, clear=True), \
                mock.patch.dict(webwatch._state, {}, clear=True), \
                mock.patch.object(webwatch, "_reload_targets"), \
                mock.patch.object(webwatch, "_save_state"), \
                mock.patch.object(webwatch, "_check", side_effect=readings), \
                mock.patch.object(webwatch, "_tell") as tell:
            webwatch._look(True)
            self.assertEqual(tell.call_count, 0)          # first slow look: nothing said
            webwatch._look(True)
            tell.assert_called_once_with("slow", "x is slow: 5000 ms.")
            webwatch._look(True)
            self.assertEqual(tell.call_args_list[1], mock.call("speed", "x is back to normal speed."))


class State(unittest.TestCase):
    def test_state_saved_and_reloaded(self):
        folder = tempfile.mkdtemp(prefix="webwatch-state-")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        path = os.path.join(folder, "webwatch-state.json")
        snap = {"name": "x", "down": True, "misses": 2, "slow": 0, "status": None,
                "ms": None, "reason": "timed out", "cert_days": None, "cert_alerted": False, "at": 123}
        with mock.patch.object(webwatch, "_state_file", lambda: path):
            webwatch._state.clear()
            webwatch._state["x"] = snap
            webwatch._save_state()
            self.assertTrue(os.path.exists(path))
            self.assertEqual(webwatch._load_state()["x"]["down"], True)
            webwatch._state.clear()


class Reload(unittest.TestCase):
    def test_an_edit_is_picked_up_by_mtime(self):
        folder = tempfile.mkdtemp(prefix="webwatch-reload-")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        path = os.path.join(folder, "webwatch.json")

        def write(targets):
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"targets": targets}, f)

        write([{"name": "a", "url": "https://a.example.com/"}])
        os.utime(path, (1000, 1000))                       # a fixed old mtime
        with mock.patch.object(webwatch, "TARGETS_FILE", path):
            webwatch._last_mtime = None
            webwatch._reload_targets()
            self.assertEqual(list(webwatch._targets), ["a"])
            write([{"name": "b", "url": "https://b.example.com/"}])   # new content, new mtime
            webwatch._reload_targets()
            self.assertEqual(list(webwatch._targets), ["b"])


class StatusTool(unittest.TestCase):
    def test_status_lists_each_site_and_does_not_announce(self):
        target = {"name": "store", "url": "https://store.example.com/", "expect": 200,
                  "contains": None, "not_contains": None, "max_ms": None}
        snap = {"name": "store", "down": False, "misses": 0, "slow": 0, "status": 200,
                "ms": 123, "reason": "", "cert_days": 30, "cert_alerted": False, "at": time.time()}
        with mock.patch.object(webwatch, "targets", lambda: {"store": target}), \
                mock.patch.dict(webwatch._state, {"store": snap}, clear=True), \
                mock.patch.object(webwatch, "_tell") as tell, \
                mock.patch.object(webwatch, "_wake"):
            out = webwatch._webwatch_status()
        tell.assert_not_called()                            # answering must not announce
        self.assertIn("store: HTTP 200, 123 ms, certificate 30 days left", out)

    def test_a_site_with_no_data_yet_says_so(self):
        target = {"name": "store", "url": "https://store.example.com/", "expect": 200,
                  "contains": None, "not_contains": None, "max_ms": None}
        with mock.patch.object(webwatch, "targets", lambda: {"store": target}), \
                mock.patch.dict(webwatch._state, {}, clear=True):
            out = webwatch._webwatch_status()
        self.assertIn("store: no data yet", out)

    def test_prompt_line_names_the_down_sites(self):
        with mock.patch.dict(webwatch._state, {"store": {"name": "store", "down": True}}, clear=True):
            self.assertEqual(webwatch.prompt_line(), "Websites down: store.\n")


if __name__ == "__main__":
    unittest.main()
