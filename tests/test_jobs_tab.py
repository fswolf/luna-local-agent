"""The Projects page's Jobs tab (plugins/cron.py page_list / page_cancel,
web/projects_web.py): the jobs in words, whether cron is on or off, and
cancelling one from the page.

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

from tests.offline import FAKE  # noqa: E402,F401

from plugins import cron  # noqa: E402


class Words(unittest.TestCase):
    def test_describe(self):
        self.assertEqual(cron.describe("0 4 * * 0"), "Sundays at 04:00")
        self.assertEqual(cron.describe("0 4 * * 7"), "Sundays at 04:00")
        self.assertEqual(cron.describe("30 9 * * *"), "every day at 09:30")
        self.assertEqual(cron.describe("0 4 1 * *"), "the 1st of each month at 04:00")
        self.assertEqual(cron.describe("0 4 22 * *"), "the 22nd of each month at 04:00")
        self.assertEqual(cron.describe("every 2h"), "every 2 hours")
        self.assertEqual(cron.describe("*/5 * * * 1-5"), "*/5 * * * 1-5")     # not simple: as written


class Tab(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.p = mock.patch.object(cron, "JOBS_FILE", os.path.join(self.dir, "cron.json"))
        self.p.start()
        with open(cron.JOBS_FILE, "w") as f:
            json.dump([{"name": "nas-backups", "schedule": "0 4 * * 0", "task": "run the backups"},
                       {"name": "mail", "schedule": "every 2h", "task": "check mail", "speak": False},
                       {"name": "broken", "schedule": "not a time", "task": "x"}], f)

    def tearDown(self):
        self.p.stop()
        cron._jobs[:] = []
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_listed_while_cron_is_off(self):
        out = cron.page_list()
        self.assertFalse(out["on"])
        self.assertEqual([j["name"] for j in out["jobs"]], ["nas-backups", "mail"])
        self.assertEqual(out["jobs"][0]["when"], "Sundays at 04:00")
        self.assertEqual([s["name"] for s in out["skipped"]], ["broken"])

    def test_cancel_keeps_the_rest_even_the_broken_one(self):
        self.assertIn("Cancelled", cron.page_cancel("mail"))
        with open(cron.JOBS_FILE) as f:
            names = [e["name"] for e in json.load(f)]
        self.assertEqual(names, ["nas-backups", "broken"])
        with self.assertRaises(ValueError):
            cron.page_cancel("mail")

    def test_the_page_action(self):
        from web import projects_web
        ok, msg = projects_web._act({"action": "job_cancel", "name": "nas-backups"})
        self.assertTrue(ok, msg)
        ok, msg = projects_web._act({"action": "job_cancel", "name": "nope"})
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
