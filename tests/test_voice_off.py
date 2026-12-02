"""tts.enabled off keeps her quiet (voice/speech.py): nothing is made or
played, the reply stays on screen, and it switches mid-conversation.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: F401,E402  (first: no real servers)

from voice import speech  # noqa: E402


class VoiceOff(unittest.TestCase):
    def test_player_stays_quiet(self):
        with mock.patch("config.TTS_ENABLED", False, create=True), \
                mock.patch.object(speech, "speak_queue") as spoke:
            player = speech.Player(barge_in=False)
            player.say("Hello there.")
            player.wait()
        self.assertFalse(player.started)
        spoke.assert_not_called()

    def test_speak_stays_quiet(self):
        with mock.patch("config.TTS_ENABLED", False, create=True), \
                mock.patch.object(speech, "speak_queue") as spoke:
            speech.speak("Reminder: stretch.")
        spoke.assert_not_called()

    def test_on_speaks(self):
        with mock.patch("config.TTS_ENABLED", True, create=True), \
                mock.patch.object(speech, "speak_queue") as spoke:
            speech.speak("Reminder: stretch.")
        spoke.assert_called_once()

    def test_a_setting_you_can_flip(self):
        from config import schema
        import config
        self.assertIn("tts.enabled", schema.BASIC)
        self.assertEqual(config.SETTINGS["tts.enabled"], ("TTS_ENABLED", True))   # no restart

    def test_switched_off_mid_reply(self):
        import queue

        inbox = queue.Queue()
        for line in ("One.", "Two.", None):
            inbox.put(line)
        played = []

        def play(samples, rate, stop):
            played.append(samples)
            speech.config.TTS_ENABLED = False      # flipped while the first sentence plays
            return True

        with mock.patch("config.TTS_ENABLED", True, create=True), \
                mock.patch.object(speech, "_synthesize", return_value=([0.0], 24000)), \
                mock.patch.object(speech, "_play", side_effect=play):
            speech.speak_queue(inbox, speech.interrupts.Stop())
        self.assertEqual(len(played), 1)

    def test_a_reply_you_ask_to_hear_still_plays(self):
        """The speaker under a reply: voice off means she doesn't say every
        reply, not that you can't hear one (2026-12-01)."""
        import queue

        with mock.patch("config.TTS_ENABLED", False, create=True), \
                mock.patch.object(speech, "speak_queue") as spoke:
            player = speech.Player(barge_in=False, always=True)
            player.say("Hello there.")
            player.wait()
        self.assertTrue(spoke.call_args[0][2])
        inbox = queue.Queue()
        for line in ("One.", "Two.", None):
            inbox.put(line)
        played = []
        with mock.patch("config.TTS_ENABLED", False, create=True), \
                mock.patch.object(speech, "_synthesize", return_value=([0.0], 24000)), \
                mock.patch.object(speech, "_play", side_effect=lambda s, r, stop: played.append(s) or True):
            speech.speak_queue(inbox, speech.interrupts.Stop(), always=True)
        self.assertEqual(len(played), 2)

    def test_header_says_so(self):
        from ui import conversation_pane as pane

        def text():
            return "".join(t for _s, t in pane._status_lines())

        with mock.patch("config.TTS_ENABLED", False, create=True):
            self.assertIn("voice off", text())
        with mock.patch("config.TTS_ENABLED", True, create=True):
            self.assertNotIn("voice off", text())

    def test_one_voice_section_switch_first(self):
        from ui import settings_pane as pane
        from web import settings_web

        voice = [g for g in settings_web.listing()["groups"] if g["key"] == "voice"][0]
        names = [s["name"] for s in voice["settings"]]
        self.assertEqual(voice["title"], "Voice")
        self.assertEqual(names[:2], ["enabled", "voice"])
        self.assertIn("speed", names)                          # tts.* is here now
        self.assertNotIn("tts", [g["key"] for g in settings_web.listing()["groups"]])
        self.assertEqual(pane._short("plugins.chess.side", "plugins.chess"), "side")


if __name__ == "__main__":
    unittest.main()
