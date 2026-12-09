"""The status goes back to Idle when she's done speaking (voice/speech.py
Player), not only when the turn that spoke remembers to: a replay from the
chat page left "Speaking..." on screen for good."""
import threading
import unittest
from unittest import mock

import tests.offline  # noqa: F401
import ui
from voice import speech


class SpeakingStatus(unittest.TestCase):
    def setUp(self):
        self.saved = ui.state.get("status")
        self.addCleanup(lambda: ui.state.__setitem__("status", self.saved))
        p = [mock.patch.object(speech, "voice_on", return_value=True),
             mock.patch.object(speech, "barge_in_available", return_value=False)]
        for x in p:
            x.start()
            self.addCleanup(x.stop)

    def play(self, during=None):
        def queue(inbox, stop=None, always=False):
            while inbox.get() is not None:
                if during:
                    during()
        with mock.patch.object(speech, "speak_queue", side_effect=queue):
            player = speech.Player(barge_in=False, stop=mock.Mock(speaking=threading.Event()))
            player.say("Hi there.")
            self.assertEqual(ui.state["status"], "Speaking...")
            player.wait()

    def test_idle_when_she_is_done(self):
        self.play()
        self.assertEqual(ui.state["status"], "Idle")

    def test_a_newer_status_is_left_alone(self):
        self.play(during=lambda: ui.set_status("Thinking..."))
        self.assertEqual(ui.state["status"], "Thinking...")


if __name__ == "__main__":
    unittest.main()
