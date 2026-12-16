"""2026-12-03: her music player - "play some Daft Punk", from the music
folder, the same on Linux, Windows and macOS (life/musicplayer.py)."""
import array
import math
import os
import shutil
import sys
import tempfile
import unittest
import wave
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

import config  # noqa: E402
from life import musicplayer as mp  # noqa: E402

try:
    import miniaudio  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False


def tone(path, seconds=1.2, hz=440):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(44100)
        frames = array.array("h", (int(8000 * math.sin(2 * math.pi * hz * i / 44100))
                                   for i in range(int(44100 * seconds)) for _ in (0, 1)))
        w.writeframes(frames.tobytes())


class FakeDevice:
    """The sound card: pulls from the feed when the test says so."""
    made = []

    def __init__(self, **kw):
        self.feed, self.closed = None, False
        FakeDevice.made.append(self)

    def start(self, feed):
        self.feed = feed

    def pull(self, frames=4410):
        return self.feed.send(frames)

    def close(self):
        self.closed = True


@unittest.skipUnless(HAVE, "miniaudio isn't installed")
class Player(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        music = os.path.join(self.dir, "Music")
        tone(os.path.join(music, "Daft Punk", "Discovery", "01 - One More Time.wav"))
        tone(os.path.join(music, "Daft Punk", "Discovery", "02 - Aerodynamic.wav"))
        tone(os.path.join(music, "Chill", "Boards of Canada - Dayvan Cowboy.wav"))
        tone(os.path.join(music, "Chill", "Tycho - Awake.wav"))
        with open(os.path.join(music, "notes.txt"), "w") as f:
            f.write("not music")
        for p in (mock.patch.object(config, "MUSIC_FOLDER", music, create=True),
                  mock.patch.object(config, "MUSIC_VOLUME", 100, create=True),
                  mock.patch.object(config, "BASE_DIR", self.dir),
                  mock.patch.object(config, "AGENT_DIR", os.path.join(self.dir, "agent")),
                  mock.patch("miniaudio.PlaybackDevice", FakeDevice)):
            p.start()
            self.addCleanup(p.stop)
        mp._index.update(folder=None, tracks=[], at=0.0)
        self.addCleanup(mp._close)
        FakeDevice.made.clear()

    def test_the_folder_is_listed_with_names_from_where_files_are(self):
        tracks = {t["title"]: t for t in mp.scan()}
        self.assertEqual(set(tracks), {"One More Time", "Aerodynamic", "Dayvan Cowboy", "Awake"})
        self.assertEqual((tracks["One More Time"]["artist"], tracks["One More Time"]["album"],
                          tracks["One More Time"]["number"]), ("Daft Punk", "Discovery", 1))
        self.assertEqual(tracks["Awake"]["artist"], "Tycho")
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "agent", "music_index.json")))

    def test_finding_what_was_asked_for(self):
        songs, what = mp.find("daft punk")
        self.assertEqual({s["title"] for s in songs}, {"One More Time", "Aerodynamic"})
        self.assertIn("artist Daft Punk", what)
        songs, what = mp.find("one more time")
        self.assertEqual(songs[0]["title"], "One More Time")
        self.assertEqual(songs[1]["title"], "Aerodynamic")           # then more of that artist
        songs, what = mp.find("my chill folder")
        self.assertEqual({s["title"] for s in songs}, {"Dayvan Cowboy", "Awake"})
        songs, what = mp.find("discovery")
        self.assertEqual([s["number"] for s in songs], [1, 2])       # an album plays in order
        self.assertEqual(len(mp.find("")[0]), 4)                     # anything: all of it
        self.assertEqual(len(mp.find("some music")[0]), 4)
        self.assertEqual(mp.find("metallica")[0], [])

    def test_how_people_ask(self):
        """The words around what they want don't count; with nothing else, it's everything."""
        for said in ("play something", "put on some music", "play anything please", "shuffle my music"):
            self.assertEqual(len(mp.find(said)[0]), 4, said)
        songs, what = mp.find("put on my chill folder")
        self.assertEqual(len(songs), 2)
        self.assertIn("Chill (2 songs)", what)          # untagged: its folder is its album too

    def test_a_folder_of_folders_is_named_for_itself(self):
        tone(os.path.join(mp.folder(), "Phonk", "Night Drive", "Kordhell - Murder.wav"))
        tone(os.path.join(mp.folder(), "Phonk", "Gym", "Dxrk - Rave.wav"))
        mp.scan(force=True)
        songs, what = mp.find("phonk")
        self.assertEqual(len(songs), 2)
        self.assertIn("folder Phonk (2 songs)", what)

    def test_the_command_by_hand(self):
        import threading
        from commands import life

        said = []
        done = threading.Event()
        with mock.patch("ui.add_message", lambda kind, text: (said.append(text), done.set())):
            self.assertTrue(life.handle("/music play tycho"))
            self.assertTrue(done.wait(5))
        self.assertIn("Tycho - Awake", said[-1])

    def test_play_skip_back_pause_stop(self):
        out = mp.play("discovery")
        self.assertIn("One More Time", out)
        dev = FakeDevice.made[0]
        self.assertEqual(len(dev.pull()), 4410 * 4)                  # sound comes out
        self.assertIn("Aerodynamic", mp.skip())
        self.assertIn("Back to Daft Punk - One More Time", mp.back())     # a second in: the song before
        mp._state["frames"] = mp.RATE * 30
        self.assertIn("Started Daft Punk - One More Time again", mp.back())   # well into it: from the start
        mp.pause()
        self.assertEqual(dev.pull(), b"")                            # paused: silence
        self.assertIn("Paused", mp.status())
        mp.resume()
        self.assertTrue(dev.pull())
        self.assertIn("Stopped", mp.stop())
        self.assertTrue(dev.closed)
        self.assertFalse(mp.active())
        self.assertEqual(mp.status(), "Nothing is playing.")

    def test_a_song_ending_moves_on_and_the_queue_ending_stops(self):
        mp.play("discovery")
        dev = FakeDevice.made[0]
        for _ in range(30):                                          # 1.2 s songs, 0.1 s a pull
            dev.pull()
            if mp._state["ended"].is_set():
                break
        self.assertTrue(mp._state["ended"].wait(1))
        for _ in range(50):
            if mp.current() and mp.current()["title"] == "Aerodynamic":
                break
            import time
            time.sleep(0.02)
        self.assertEqual(mp.current()["title"], "Aerodynamic")
        for _ in range(30):
            dev.pull()
        for _ in range(100):
            if not mp.active():
                break
            import time
            time.sleep(0.02)
        self.assertFalse(mp.active())                                # the end of the queue: stopped

    def test_quieter_while_she_talks_and_listens(self):
        mp.play("one more time")
        dev = FakeDevice.made[0]
        import numpy as np
        dev.pull()
        loud = np.abs(np.frombuffer(dev.pull(), dtype=np.int16)).max()
        mp.on_status("Speaking...")
        dev.pull()                                                   # the change ramps over one pull
        quiet = np.abs(np.frombuffer(dev.pull(), dtype=np.int16)).max()
        self.assertLess(quiet, loud * 0.3)
        mp.on_status("Recording...")
        dev.pull()
        self.assertLess(np.abs(np.frombuffer(dev.pull(), dtype=np.int16)).max(), loud * 0.15)
        mp.on_status("Idle")
        dev.pull()
        self.assertGreater(np.abs(np.frombuffer(dev.pull(), dtype=np.int16)).max(), loud * 0.9)

    def test_a_sound_card_that_starts_by_pulling_doesnt_hang_her(self):
        """2026-12-03: starting the device made its own thread pull from the
        feed, and wait for it, while the lock the feed wanted was held: Luna
        froze. The feed hands back silence rather than wait."""
        import threading

        class Pulls(FakeDevice):
            def start(self, feed):
                self.feed = feed
                t = threading.Thread(target=lambda: feed.send(441))
                t.start()
                t.join(2)
                self.stuck = t.is_alive()

        with mock.patch("miniaudio.PlaybackDevice", Pulls):
            done = []
            t = threading.Thread(target=lambda: done.append(mp.play("tycho")))
            t.start()
            t.join(5)
        self.assertTrue(done and "Tycho" in done[0], "play() never came back")
        self.assertFalse(FakeDevice.made[-1].stuck)

    def test_the_folder_is_read_once_when_asked_twice(self):
        import threading

        reads = []
        real = mp._tags
        with mock.patch.object(mp, "_tags", lambda p: (reads.append(p), real(p))[1]):
            ts = [threading.Thread(target=mp.scan) for _ in range(3)]
            [t.start() for t in ts]
            [t.join() for t in ts]
        self.assertEqual(len(reads), 4)                     # four songs, read once

    def test_what_she_cant_do_she_says(self):
        with mock.patch.object(config, "MUSIC_FOLDER", os.path.join(self.dir, "nowhere")):
            self.assertFalse(mp.available())
            self.assertIn("no music folder", mp.why_unavailable())
            self.assertIn("Can't play music", mp.play("anything"))
        self.assertIn("Nothing played", mp.play("metallica"))
        self.assertEqual(mp.pause(), "Nothing is playing.")

    def test_the_tool_and_control_audio_reach_it(self):
        import tools
        from tools import desktop

        self.assertEqual(tools.group_of("music_player"), "Music")
        run = tools._REGISTRY["music_player"]["run"]
        out = (run or (lambda **k: mp.play(k.get("query", ""))))(action="play", query="tycho")
        self.assertIn("Tycho - Awake", out)
        self.assertIn("Paused", desktop._control_audio("pause"))      # "pause the music" either way
        self.assertIn("Tycho", mp.describe())
        self.assertIn("Paused", mp.describe())


class NotAPlan(unittest.TestCase):
    def test_music_in_her_notes_isnt_a_plan_to_call_the_player(self):
        """2026-12-03: "Music is playing" in her thinking, on the 5pm email
        reminder, and the follow-through made her call the player (then
        named music) instead of anything to do with email."""
        from llm import second_look

        thinking = [{"text": "Music is playing - chill phonk. There's a reminder to check emails."}]
        self.assertEqual(second_look._planned_not_called(thinking, "Hi~", {"music_player", "check_email"}, set()), "")
        thinking = [{"text": "Let me call music_player to see what's on."}]
        self.assertEqual(second_look._planned_not_called(thinking, "Hi~", {"music_player"}, set()), "music_player")


if __name__ == "__main__":
    unittest.main()
