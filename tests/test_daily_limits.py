"""The lessons and recipes saved mid-conversation are counted by the day (tools/introspect.py),
and reflect_now says what happened when it's too soon (mind/reflect.py).

    python -m unittest discover tests        (from the repo folder)
"""
import os
import sys
import unittest
from datetime import date, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from llm import claims  # noqa: E402
from mind import notebook, reflect, skills  # noqa: E402
from tools import introspect  # noqa: E402

STEPS = ["run_command: uptime", "say how long it's been up"]


class Daily(unittest.TestCase):
    def setUp(self):
        import llm
        for p in (mock.patch.dict(llm._last_raw, called=[]), mock.patch.dict(introspect._noted, n=0, day=None), mock.patch.dict(introspect._saved_skills, n=0, day=None),
                  mock.patch.object(introspect, "_private", return_value=True),
                  mock.patch.object(introspect, "_approve", return_value=True),
                  mock.patch.object(introspect, "_approve_skill", return_value=True),
                  mock.patch.object(introspect, "_show"), mock.patch.object(notebook, "lessons", return_value=[]),
                  mock.patch.object(notebook, "similar", return_value=None),
                  mock.patch.object(notebook, "add_lesson", return_value=1),
                  mock.patch.object(skills, "find_same", return_value=None), mock.patch.object(skills, "add", return_value=1)):
            p.start()
            self.addCleanup(p.stop)

    def lesson(self):
        return introspect._note_lesson("When asked for a time elsewhere, call get_datetime first.")

    def recipe(self):
        return introspect._save_skill("check the server", "is the server up", STEPS)

    def test_the_limits_start_over_the_next_day(self):
        for save, count, most in ((self.lesson, introspect._noted, introspect.MAX_NOTED_PER_DAY),
                                  (self.recipe, introspect._saved_skills, introspect.MAX_SKILLS_PER_DAY)):
            for _ in range(most):
                self.assertIn("#1", save())
            out = save()
            self.assertTrue(out.startswith("Nothing was saved:"), out)
            self.assertIn("today", out)
            self.assertFalse(claims.changed({"name": "note_lesson", "result": out}))     # "I've saved it" isn't backed by this
            count["day"] = date.today() - timedelta(days=1)                              # left running overnight
            self.assertIn("#1", save())
            self.assertEqual(count["n"], 1)

    def test_a_no_from_you_isnt_counted(self):
        with mock.patch.object(introspect, "_approve", return_value=False):
            for _ in range(5):
                self.assertIn("wasn't approved", self.lesson())
        self.assertIn("#1", self.lesson())


class TooSoon(unittest.TestCase):
    def test_reflecting_again_within_the_hour(self):
        with mock.patch.dict(reflect._last_manual, at=reflect.time.monotonic()), \
                mock.patch.object(reflect.threading, "Thread") as thread:
            out = reflect.reflect_soon("m")
        self.assertEqual(out, "You reflected less than an hour ago. Nothing was started. It also runs by itself once a day.")
        thread.assert_not_called()


if __name__ == "__main__":
    unittest.main()
