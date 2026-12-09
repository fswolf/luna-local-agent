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


    def test_the_sound_player_is_not_shadowed(self):
        """speak_queue plays each sentence with playback._play: a helper of the
        same name in speech.py took its place, and every reply failed with
        "'numpy.ndarray' object has no attribute 'get'"."""
        from voice import playback

        self.assertIs(speech._play, playback._play)


    def test_a_reply_really_plays(self):
        """The whole path, only the sound server and the speakers faked: each
        sentence made into sound and played, and the status Idle after."""
        import numpy as np

        played = []
        with mock.patch.object(speech, "_synthesize", side_effect=lambda t: (np.zeros(10, np.float32), 24000)), \
                mock.patch("voice.playback._play", side_effect=lambda s, r, st: played.append(len(s)) or True), \
                mock.patch.object(speech, "_play", side_effect=lambda s, r, st: played.append(len(s)) or True):
            player = speech.Player(barge_in=False, stop=mock.Mock(speaking=threading.Event()))
            player.say("Hi there.")
            player.say("Second one.")
            player.wait()
        self.assertEqual(len(played), 2)
        self.assertEqual(ui.state["status"], "Idle")



class TurnStatus(unittest.TestCase):
    """Every turn puts the status back when it's done, not only the typed and
    spoken ones: a relay station's turn left "Thinking..." up for good."""

    def test_a_station_turn_ends_idle(self):
        from core import assistant

        def fake(*a, **kw):
            ui.set_status("Thinking...")
            return "hi"

        saved = ui.state.get("status")
        self.addCleanup(lambda: ui.state.__setitem__("status", saved))
        with mock.patch.object(assistant, "_respond", side_effect=fake), \
                mock.patch.object(assistant, "_gone", return_value=None), \
                mock.patch.object(assistant, "_drift_mood"):
            assistant.respond("hello", None, source="station", sink=lambda s: None)
        self.assertEqual(ui.state["status"], "Idle")


if __name__ == "__main__":
    unittest.main()
