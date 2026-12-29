"""Mochi the plushie (life/plushie.py). The clock, her mood and the portrait are faked.
That he's hers to take is in test_nightstand.py.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from life import nightstand, plushie  # noqa: E402


class Plushie(unittest.TestCase):
    def setUp(self):
        self.events, self.asleep, self.away = [], False, False
        plushie._state.update(on=False, since=0.0, next=0.0, ended=None)
        self.addCleanup(plushie._state.update, on=False, ended=None)
        for p in (mock.patch.object(plushie, "_emit", lambda kind, **d: self.events.append((kind, d))),
                  mock.patch.object(plushie, "_busy", lambda: False),
                  mock.patch.object(plushie, "_walked_away", lambda: self.away),
                  mock.patch.object(plushie, "_asleep", lambda: self.asleep),
                  mock.patch.object(nightstand, "changed", lambda: None),
                  mock.patch.object(plushie.random, "uniform", lambda a, b: a)):
            p.start()
            self.addCleanup(p.stop)

    def props(self):
        return [d["on"] for k, d in self.events if k == "prop" and d["name"] == "plush"]

    def test_not_by_her_mood(self):
        with mock.patch("mind.mood.label", return_value="sad"):
            for now in range(0, 3600, 60):
                plushie.tick(now=now)
        self.assertFalse(plushie.holding())

    def test_kept_and_squeezed(self):
        plushie.begin(now=0)
        self.assertFalse(plushie.begin(now=1))
        plushie.tick(now=41)
        self.assertIn(("gesture", {"name": "plush_squeeze", "src": "plushie"}), self.events)
        plushie.tick(now=10 * 3600)
        self.assertTrue(plushie.holding())           # as long as she likes
        self.assertTrue(plushie.finish())
        self.assertFalse(plushie.squeeze())
        self.assertEqual(self.props(), [True, False])

    def test_asleep_with_him(self):
        plushie.begin(now=0)
        self.asleep = True
        plushie.tick(now=400)
        self.assertTrue(plushie.holding())
        self.assertNotIn("gesture", [k for k, _ in self.events])

    def test_walking_off_puts_him_down(self):
        plushie.begin(now=0)
        self.away = True
        plushie.tick(now=5)
        self.assertFalse(plushie.holding())

    def test_what_she_knows(self):
        plushie.begin(now=0)
        self.assertIn("In your arms: Mochi", plushie.describe(now=5))
        self.assertNotIn("low", plushie.describe(now=5))
        plushie.finish(now=10)
        self.assertIn("you've set him down since", plushie.describe(now=20))
        self.assertEqual(plushie.describe(now=10 + plushie.RECENT + 1), "")


if __name__ == "__main__":
    unittest.main()
