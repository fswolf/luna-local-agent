"""Her book (life/reading.py). Nothing real is touched: the clock, the idle time and
presence are faked and the portrait events caught. That it's hers to take is in
test_nightstand.py, and what's in it in test_storybook.py.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

import config  # noqa: E402
from life import nightstand, reading  # noqa: E402
from mind import reflect  # noqa: E402


class Reading(unittest.TestCase):
    def setUp(self):
        self.events, self.idle, self.here, self.busy, self.away = [], 0.0, None, False, False
        reading._state.update(on=False, since=0.0, next=0.0, in_turn=False, away=False, ended=None, back=False)
        self.addCleanup(reading._state.update, on=False)
        for p in (mock.patch.object(reading, "_emit", lambda kind, **d: self.events.append((kind, d))),
                  mock.patch.object(reading, "_idle", lambda: self.idle),
                  mock.patch.object(reading, "_present", lambda: self.here),
                  mock.patch.object(reading, "_busy", lambda: self.busy),
                  mock.patch.object(reading, "_walked_away", lambda: self.away),
                  mock.patch.object(nightstand, "changed", lambda: None), mock.patch.object(reading, "_chapter", lambda: None),
                  mock.patch.object(reading.threading, "Timer", lambda s, f: mock.Mock(start=f))):      # the put-down at once
            p.start()
            self.addCleanup(p.stop)

    def props(self):
        return [d["on"] for k, d in self.events if k == "prop" and d["name"] == "book_open"]

    def test_never_by_itself(self):
        self.idle = 5 * 3600                         # five quiet hours
        for now in range(0, 5 * 3600, 600):
            reading.tick(now=now)
        self.assertFalse(reading.holding())

    def test_pages_then_you_talk_to_her(self):
        self.idle = 700
        reading.begin(now=1000)
        self.idle = 800
        reading.tick(now=1100)                       # past the first page time (35-80 s)
        self.assertIn(self.events[-1][1]["name"], ("book_read_turn", "book_read_lookup"))
        self.idle = 5
        reading.tick(now=1110)
        self.assertFalse(reading.holding())
        self.assertIn(("gesture", {"name": "book_read_lookup", "src": "reading"}), self.events)
        self.assertEqual(self.props(), [True, False])

    def test_hours_of_it(self):
        reading.begin(now=0)
        self.idle = 10 * 3600
        reading.tick(now=9 * 3600)
        self.assertTrue(reading.holding())

    def test_taken_while_talking_to_you(self):
        """The turn she takes it in isn't you interrupting her; the next one is."""
        self.busy, self.idle = True, 30
        reading.begin(now=100)
        self.idle = 0                                # the turn just ended...
        reading.tick(now=120)                        # ...still saying it
        self.busy = False
        reading.tick(now=122)
        self.idle = 60
        reading.tick(now=182)
        self.assertTrue(reading.holding())
        self.idle = 1
        reading.tick(now=190)
        self.assertFalse(reading.holding())

    def test_presence_back(self):
        self.here, self.idle = False, 900
        reading.begin(now=1000)
        self.idle = 1000
        reading.tick(now=1010)
        self.assertTrue(reading.holding())
        self.here = True                             # walked back in, said nothing yet
        reading.tick(now=1020)
        self.assertFalse(reading.holding())

    def test_walked_away(self):
        self.idle = 900
        reading.begin(now=0)
        self.away = True
        reading.tick(now=10)
        self.assertFalse(reading.holding())
        self.assertNotIn("gesture", [k for k, _ in self.events])         # no look up at you

    def test_reopened_before_it_lands(self):
        landed = []
        with mock.patch.object(reading.threading, "Timer", lambda s, f: mock.Mock(start=lambda: landed.append(f))):
            reading.begin(now=0)
            reading.finish()                         # look up, put-down in 2.6 s...
            reading.begin(now=1)                     # ...but she takes it again first
            landed[0]()
        self.assertTrue(reading.holding())
        self.assertEqual(self.props(), [True, True])

    def test_she_knows(self):
        self.assertEqual(reading.describe(now=0), "")
        reading.begin(now=0)
        line = reading.describe(now=300)
        self.assertIn("The Moonlit Library", line)
        self.assertIn("for 5 minutes", line)
        self.assertIn("mention it only if it fits", line)
        reading.finish()
        self.assertIn(f"put it down when {config.USER} came back", reading.describe())
        self.assertEqual(reading.describe(now=reading._state["ended"] + reading.RECENT + 1), "")


class WhoTalked(unittest.TestCase):
    def test_its_own_work_isnt_someone_talking(self):
        """A step on its project closed its book every hour (2026-12-28)."""
        with mock.patch.dict(reflect._activity, last=0.0, talked=0.0, turns=0), \
                mock.patch.object(reflect.time, "monotonic", lambda: 500.0):
            reflect.touch(talked=False)
            self.assertEqual((reflect.idle_seconds(), reflect.quiet_seconds()), (0.0, 500.0))
            reflect.touch()
            self.assertEqual(reflect.quiet_seconds(), 0.0)


if __name__ == "__main__":
    unittest.main()
