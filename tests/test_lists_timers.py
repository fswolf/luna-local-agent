"""Lists (life/lists.py) and kitchen timers (life/timers.py).

    python -m unittest discover tests        (from the repo folder)
"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from life import lists, timers  # noqa: E402
from tools import lists as list_tools, timers as timer_tools  # noqa: E402


class Lists(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(lists, "DB_FILE", os.path.join(self.tmp.name, "lists.db"))
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_names(self):
        self.assertEqual(lists.name("Groceries"), "shopping")
        self.assertEqual(lists.name("my to do list"), "to-do")
        self.assertEqual(lists.name("the camping list"), "camping")

    def test_add_show_tick(self):
        self.assertIn("Added to the shopping list: milk, eggs", list_tools._list_add(["milk", "eggs"]))
        self.assertIn("Already on it: Milk", list_tools._list_add(["Milk", "bread"], list="groceries"))
        self.assertEqual(list_tools._list_show("shopping"), "The shopping list: milk; eggs; bread.")
        self.assertIn("Ticked off: eggs", list_tools._list_change("done", ["egg"]))
        out = list_tools._list_show("shopping")
        self.assertIn("The shopping list: milk; bread.", out)
        self.assertIn("Ticked off today: eggs", out)
        self.assertIn("Back on the list: eggs", list_tools._list_change("undo", ["eggs"]))
        self.assertIn("Not on the shopping list: caviar", list_tools._list_change("done", ["caviar"]))
        list_tools._list_change("done", ["milk"])
        self.assertIn("Cleared 1 item", list_tools._list_change("clear"))
        self.assertIn("Lists: shopping (2 items), to-do (0 items)", list_tools._list_show())

    def test_ticked_item_comes_back_when_added_again(self):
        lists.add("shopping", ["milk"])
        lists.tick("shopping", ["milk"])
        added, _ = lists.add("shopping", ["milk"])
        self.assertEqual(added, ["milk"])
        self.assertEqual([i["text"] for i in lists.items("shopping")], ["milk"])

    def test_ambiguous_asks(self):
        lists.add("shopping", ["green apples", "red apples"])
        self.assertIn("Ask which", list_tools._list_change("done", ["apples"]))

    def test_page_ticks_by_id_and_wakes_waiters(self):
        lists.add("to-do", ["call the dentist"])
        v = lists.version()
        item = lists.items("to-do")[0]
        self.assertTrue(lists.by_id(item["id"], True))
        self.assertNotEqual(lists.wait(v, timeout=0.1), v)
        self.assertEqual(lists.items("to-do"), [])


class Timers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(timers, "FILE", os.path.join(self.tmp.name, "timers.json"))
        self.p.start()
        timers._timers.clear()

    def tearDown(self):
        timers._timers.clear()
        self.p.stop()
        self.tmp.cleanup()

    def test_durations(self):
        for text, secs in (("10 minutes", 600), ("1h30m", 5400), ("90 seconds", 90), ("4:30", 270), ("15", 900),
                           ("an hour and a half", 5400), ("half an hour", 1800), ("two minutes", 120),
                           ("1 hour 5 min", 3900), ("a minute and a half", 90),
                           ("five and a half minutes", 330)):
            self.assertEqual(timers.seconds(text), secs, text)
        with self.assertRaises(ValueError):
            timers.seconds("soon")

    def test_named_timers_run_side_by_side(self):
        self.assertEqual(timer_tools._set_timer("10 minutes", "the pasta timer"), "Pasta timer set for 10 minutes.")
        timer_tools._set_timer("6 minutes", "eggs")
        out = timer_tools._check_timers()
        self.assertTrue(out.startswith("eggs: 6 minutes left of 6 minutes; pasta: 10 minutes left"), out)
        self.assertIn("eggs timer has 8 minutes left", timer_tools._set_timer("2 minutes", "eggs", add=True))
        self.assertIn("Cancelled the pasta timer", timer_tools._cancel_timer("pasta"))
        self.assertIn("No pasta timer", timer_tools._check_timers("pasta"))
        self.assertIn("Timers running: eggs", timers.situation())

    def test_unnamed_timers_get_numbers(self):
        timer_tools._set_timer("5 minutes")
        timer_tools._set_timer("9 minutes")
        self.assertEqual(sorted(t["name"] for t in timers._timers), ["timer", "timer 2"])

    def test_no_name_with_several_running_asks(self):
        timer_tools._set_timer("5 minutes", "eggs")
        timer_tools._set_timer("9 minutes", "pasta")
        self.assertIn("which one, or all?", timer_tools._cancel_timer())
        self.assertEqual(len(timers._timers), 2)
        self.assertIn("Cancelled 2 timers", timer_tools._cancel_timer("all"))

    def test_snooze_sets_it_again(self):
        with mock.patch("life.alarm.ring", return_value=5), mock.patch("life.alarm.ringing", return_value=False):
            timers._ring([{"name": "pasta", "ends": time.time(), "length": 600}], None)
        self.assertIn("pasta: 5 minutes left", timers.describe())

    def test_too_long_is_a_reminder(self):
        self.assertIn("set a reminder", timer_tools._set_timer("30 hours", "roast"))

    def test_ending_rings_with_its_own_lines(self):
        rung = []
        timers._timers.append({"name": "pasta", "ends": time.time() - 1, "length": 600})
        with mock.patch("life.alarm.ring", lambda model, item: rung.append(item)), \
                mock.patch("life.alarm.ringing", return_value=False):
            timers._ring([timers._timers.pop()], None)
        self.assertEqual(rung[0]["text"], "pasta timer")
        self.assertEqual(rung[0]["lines"][0], "The pasta timer is done!")

    def test_saved_across_a_restart(self):
        timer_tools._set_timer("10 minutes", "laundry")
        timers._timers.clear()
        self.assertEqual([t["name"] for t in timers._load()], ["laundry"])


class AlarmLines(unittest.TestCase):
    def test_a_timer_says_its_lines_without_asking_the_model(self):
        from life import alarm
        said = []
        with mock.patch.object(alarm, "_wake_line", side_effect=AssertionError("asked the model")), \
                mock.patch("voice.speech.speak", lambda line: said.append(line)), \
                mock.patch.object(alarm, "play_tone", lambda: alarm.dismiss()), \
                mock.patch("ui.add_message"), mock.patch("ui.set_status"):
            alarm.ring(None, {"text": "pasta timer", "lines": ["The pasta timer is done!", "Pasta timer!"]})
        self.assertEqual(said, ["The pasta timer is done!"])


if __name__ == "__main__":
    unittest.main()
