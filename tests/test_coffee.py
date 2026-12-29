"""Her coffee (life/coffee.py) and the pose studio's prop placement (livefeed.prop_entry,
the gesture file's prop fields). Nothing real is touched: the portrait events are caught
instead of sent. That it's hers to take is in test_nightstand.py.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from life import coffee, nightstand  # noqa: E402
import config  # noqa: E402
from web import livefeed  # noqa: E402


class Coffee(unittest.TestCase):
    def setUp(self):
        self.events, self.nudges, self.away = [], [], False
        coffee._state.update(on=False, since=0.0, sip_at=0.0, sips=0)
        self.addCleanup(coffee._state.update, on=False)
        for p in (mock.patch.object(coffee, "_emit", lambda kind, **d: self.events.append((kind, d))),
                  mock.patch.object(coffee, "_busy", lambda: False),
                  mock.patch.object(coffee, "_walked_away", lambda: self.away),
                  mock.patch.object(nightstand, "changed", lambda: None),
                  mock.patch("mind.mood._nudge", lambda **kw: self.nudges.append(kw)),
                  mock.patch.object(config, "PORTRAIT_COFFEE_MINUTES", 10, create=True),
                  mock.patch.object(config, "PORTRAIT_COFFEE_WAKE", 0.05, create=True)):
            p.start()
            self.addCleanup(p.stop)

    def test_never_by_the_clock(self):
        for now in range(0, 24 * 3600, 900):
            coffee.tick(now=now)
        self.assertEqual((coffee.holding(), self.events), (False, []))

    def test_sips_until_its_empty(self):
        coffee.begin(now=0)
        self.assertEqual(self.events, [("prop", {"name": "mug", "on": True})])
        coffee.tick(now=10)                              # too soon for the first sip
        self.assertEqual(len(self.events), 1)
        coffee.tick(now=60)
        self.assertEqual(self.events[-1], ("gesture", {"name": "coffee_sip", "src": "coffee"}))
        self.assertEqual(self.nudges, [{"energy": 0.05, "why": "a sip of coffee"}])
        coffee._state["sip_at"] = 0
        with mock.patch.object(coffee, "_busy", lambda: True):
            coffee.tick(now=500)                         # mid-turn: no sip over her words
        self.assertEqual(coffee._state["sips"], 1)
        coffee.tick(now=601)                             # ten minutes: nothing left to sip, and still hers to hold
        self.assertEqual((coffee._state["sips"], coffee.holding(), coffee.empty(now=601)), (1, True, True))

    def test_a_fresh_one(self):
        coffee.begin(now=0)
        self.assertFalse(coffee.begin(now=300))          # still some in it
        self.assertTrue(coffee.begin(now=700))           # empty: poured again, without picking the mug up twice
        self.assertFalse(coffee.empty(now=701))
        self.assertEqual([k for k, _ in self.events], ["prop"])

    def test_what_she_knows(self):
        with mock.patch.object(coffee.time, "monotonic", lambda: 100.0):
            self.assertEqual(coffee.describe(), "")
            coffee.begin()
            self.assertIn("just poured", coffee.describe())
            coffee.sip()
            self.assertIn("1 sip in", coffee.describe())
        with mock.patch.object(coffee.time, "monotonic", lambda: 1000.0):
            self.assertEqual(coffee.describe(), "In your hands: your coffee mug, empty now")

    def test_walking_off_puts_it_down(self):
        coffee.begin(now=0)
        self.away = True
        coffee.tick(now=5)
        self.assertFalse(coffee.holding())
        self.assertEqual(self.events[-1], ("prop", {"name": "mug", "on": False}))

    def test_start_clears_a_stale_mug(self):
        thread = coffee._state["thread"]
        self.addCleanup(coffee._state.update, thread=thread)
        coffee._state["thread"] = None
        with mock.patch.object(coffee.threading, "Thread"):
            coffee.start()
        self.assertEqual(self.events[0], ("prop", {"name": "mug", "on": False}))

    def test_begin_twice(self):
        self.assertTrue(coffee.begin(now=0))
        self.assertFalse(coffee.begin(now=1))
        self.assertTrue(coffee.finish())
        self.assertFalse(coffee.finish())
        self.assertFalse(coffee.sip())


class PropPlacement(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "portrait", "props"))
        open(os.path.join(self.tmp, "portrait", "props", "mug.glb"), "wb").close()
        self.p = mock.patch.object(config, "BASE_DIR", self.tmp)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_entry(self):
        name, e = livefeed.prop_entry({"name": "mug", "hand": "left", "at": [0.01, -2, 0.03],
                                       "turn": [1.5, 3.1, 0], "scale": 0.74})
        self.assertEqual(name, "mug")
        self.assertEqual(e, {"hand": "left", "at": [0.01, -0.5, 0.03], "turn": [1.5, 3.1, 0], "scale": 0.74})

    def test_refused(self):
        for bad in ({"name": "cup", "at": [0, 0, 0], "turn": [0, 0, 0]},              # no cup.glb
                    {"name": "../mug", "at": [0, 0, 0], "turn": [0, 0, 0]},
                    {"name": "mug", "hand": "foot", "at": [0, 0, 0], "turn": [0, 0, 0]},
                    {"name": "mug", "at": [0, 0], "turn": [0, 0, 0]},
                    {"name": "mug", "at": ["x", 0, 0], "turn": [0, 0, 0]},
                    "mug"):
            with self.assertRaises((ValueError, TypeError)):
                livefeed.prop_entry(bad)

    def test_list(self):
        open(os.path.join(self.tmp, "portrait", "props", "Bad Name.glb"), "wb").close()
        self.assertEqual(livefeed.props_list(), ["mug"])

    def test_gesture_fields(self):
        _name, text = livefeed.gesture_file({"name": "pick", "keys": [[0, {"rightHand": [0, 0, 0]}]],
                                             "prop": "mug", "prop_at": 0.9, "hold": True})
        self.assertIn('prop: "mug"', text)
        self.assertIn("prop_at: 0.9", text)
        self.assertIn("hold: true", text)
        _name, text = livefeed.gesture_file({"name": "pick", "keys": [[0, {"rightHand": [0, 0, 0]}]],
                                             "hold": "yes"})
        self.assertNotIn("hold", text)                   # only a real true
        with self.assertRaises(ValueError):
            livefeed.gesture_file({"name": "pick", "keys": [[0, {"rightHand": [0, 0, 0]}]], "prop": "a b"})

    def test_face_kept(self):
        k = [[0, {"rightHand": [0, 0, 0]}]]
        self.assertIn('face: "away"', livefeed.gesture_file({"name": "s", "keys": k, "face": "away"})[1])
        self.assertNotIn("face", livefeed.gesture_file({"name": "s", "keys": k, "face": "sideways"})[1])

    def test_idle_moods(self):
        k = [[0, {"rightHand": [0, 0, 0]}]]
        _n, text = livefeed.gesture_file({"name": "s", "keys": k, "idle": ["warm", "aroused", "nope"]})
        self.assertIn('idle: ["warm", "aroused"]', text)    # only her mood's words
        _n, text = livefeed.gesture_file({"name": "s", "keys": k, "idle": True})
        self.assertIn("idle: true", text)
        _n, text = livefeed.gesture_file({"name": "s", "keys": k, "idle": []})
        self.assertNotIn("idle", text)


if __name__ == "__main__":
    unittest.main()
