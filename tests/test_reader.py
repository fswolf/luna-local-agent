"""The book reader (plugins/reader.py): finding a book, where it starts,
reading at the desk (shown, spoken, bookmarked, stopped by the Stop button
or by typing) and reading to a relay station in paced clips.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: F401,E402  (first: no real servers)

import numpy as np  # noqa: E402

import config  # noqa: E402
from core import epub, interrupts  # noqa: E402
from plugins import reader  # noqa: E402
from tests.test_epub import LONG, make, ncx  # noqa: E402


def chapters(n, paras=3):
    pages = [(f"c{i}.xhtml", "".join(f"<p>Chapter {i} paragraph {k}. {LONG}</p>" for k in range(paras)))
             for i in range(1, n + 1)]
    toc = ncx([("Copyright", "c1.xhtml")] + [(f"Chapter {i - 1}", f"c{i}.xhtml") for i in range(2, n + 1)])
    return pages, toc


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.lib = os.path.join(self.dir.name, "Books")
        os.makedirs(os.path.join(self.lib, "Herbert"))
        pages, toc = chapters(4)
        self.dune = os.path.join(self.lib, "Herbert", "dune.epub")
        make(self.dune, pages, metadata="<dc:title>Dune</dc:title><dc:creator>Frank Herbert</dc:creator>",
             extra_files={"OEBPS/toc.ncx": toc})
        make(os.path.join(self.lib, "hitch.epub"), pages,
             metadata="<dc:title>The Hitchhiker's Guide to the Galaxy</dc:title><dc:creator>Douglas Adams</dc:creator>",
             extra_files={"OEBPS/toc.ncx": toc})
        make(os.path.join(self.lib, "messiah.epub"), pages,
             metadata="<dc:title>Dune Messiah</dc:title><dc:creator>Frank Herbert</dc:creator>",
             extra_files={"OEBPS/toc.ncx": toc})
        patches = [mock.patch.object(config, "plugin_settings", return_value={"library": self.lib}),
                   mock.patch.object(config, "AGENT_DIR", self.dir.name, create=True)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        reader._scan.update(at=0.0, root=None, books=[], known={})
        reader._running = True
        self.addCleanup(self._tidy)

    def _tidy(self):
        reader.stop_reading(quiet=True)
        reader._running = False
        self.dir.cleanup()


class Finding(Base):
    def test_the_library_is_found_all_the_way_down_with_titles_from_the_books(self):
        titles = [b["title"] for b in reader.library()]
        self.assertEqual(titles, ["Dune", "Dune Messiah", "The Hitchhiker's Guide to the Galaxy"])

    def test_loose_words_find_one_book_and_two_close_ones_are_asked_about(self):
        self.assertEqual(reader._pick("hitchhikers guide")[0]["title"], "The Hitchhiker's Guide to the Galaxy")
        self.assertEqual(reader._pick("Dune")[0]["title"], "Dune")
        self.assertEqual(reader._pick("dune messiah")[0]["title"], "Dune Messiah")
        book, why = reader._pick("frank herbert")
        self.assertIsNone(book)
        self.assertIn("more than one", why)
        self.assertIn("nothing", reader._pick("war and peace")[1])

    def test_chapters_by_number_word_or_name_and_the_bookmark_with_going_back(self):
        book = epub.open_book(self.dune)
        self.assertEqual(epub.first_chapter(book), 1)
        self.assertEqual(reader.chapter_index(book, "2"), 2)
        self.assertEqual(reader.chapter_index(book, "chapter three"), 3)
        self.assertEqual(reader.chapter_index(book, "Copyright"), 0)
        self.assertIsNone(reader.chapter_index(book, "chapter 40"))
        self.assertEqual(reader._start_at(book), (1, 0))                       # not started: the story's first
        reader._save_mark(book, 2, 1)
        self.assertEqual(reader._start_at(book), (2, 1))
        self.assertEqual(reader._start_at(book, back=2), (1, 2))              # back over the chapter's start
        self.assertEqual(reader._start_at(book, from_start=True), (1, 0))
        with self.assertRaises(ValueError):
            reader._start_at(book, chapter="the last one")

    def test_reading_a_chapter_stops_at_its_end_and_the_whole_book_goes_on(self):
        book = epub.open_book(self.dune)
        s = reader.Session(book, 1, 1, False, "desk")
        self.addCleanup(s.close)
        kinds = [(c, p, k) for c, p, _t, k in s.items()]
        self.assertEqual(kinds, [(1, 1, "head"), (1, 1, "para"), (1, 2, "para"), (2, 0, "end")])
        s.whole = True
        self.assertEqual([k for *_x, k in s.items()].count("head"), 3)
        self.assertEqual(list(s.items())[-1][2], "The end of Dune.")


def fake_voice(text):
    return np.zeros(2400, dtype=np.float32), 24000     # a tenth of a second


class Desk(Base):
    def setUp(self):
        super().setUp()
        self.shown = []
        self.played = []
        self.gate = threading.Event()
        self.gate.set()

        def play(samples, rate, stop):
            self.played.append(len(samples))
            self.gate.wait(5)
            return not stop.speaking.is_set()

        for p in [mock.patch("voice.tts._synthesize", side_effect=fake_voice),
                  mock.patch("voice.playback._play", side_effect=play),
                  mock.patch("ui.add_message", side_effect=lambda who, text: self.shown.append((who, text)))]:
            p.start()
            self.addCleanup(p.stop)

    def wait_done(self):
        s = reader._session
        if s is not None:
            self.assertTrue(s.ended.wait(10))

    def test_a_chapter_is_shown_and_spoken_and_the_bookmark_moves_to_the_next(self):
        ok, message = reader.read("dune")
        self.assertTrue(ok, message)
        self.assertIn("from Chapter 1", message)
        self.wait_done()
        self.assertEqual(self.shown[0], ("book:head", "Chapter 1"))
        self.assertEqual([w for w, _t in self.shown].count("book"), 3)
        self.assertEqual(self.shown[-1], ("book:head", "End of Chapter 1."))
        self.assertEqual(reader._mark_of(self.dune)["chapter"], 2)
        self.assertFalse(interrupts.busy(kinds=(reader.KIND,)))           # its Stop is closed again

    def test_the_stop_button_and_typing_stop_it_where_it_got_to(self):
        for stopper in (interrupts.home, lambda: reader.on_user_text("hey")):
            self.shown.clear()
            self.played.clear()
            self.gate.clear()                     # the voice holds on its first piece (the chapter's name)
            ok, _m = reader.read("dune", from_start=True)
            self.assertTrue(ok)
            deadline = time.time() + 5
            while not self.played and time.time() < deadline:
                time.sleep(0.02)
            self.assertTrue(interrupts.busy(kinds=(reader.KIND,)))
            stopper()
            self.gate.set()
            self.wait_done()
            mark = reader._mark_of(self.dune)
            self.assertEqual((mark["chapter"], mark["paragraph"]), (1, 0))    # the paragraph cut off is read again
            self.assertIsNone(reader._session)

    def test_a_piece_that_cannot_be_voiced_is_skipped_and_a_dead_server_stops_it(self):
        calls = []

        def flaky(text):
            calls.append(text)
            if len(calls) == 2:
                raise ValueError("bad audio")
            return fake_voice(text)

        with mock.patch("voice.tts._synthesize", side_effect=flaky):
            reader.read("dune")
            self.wait_done()
        self.assertEqual(reader._mark_of(self.dune)["chapter"], 2)            # it still got to the end
        self.shown.clear()
        with mock.patch("voice.tts._synthesize", side_effect=RuntimeError("TTS server unreachable")):
            reader.read("dune")
            self.wait_done()
        self.assertEqual(self.shown, [("system", "The book stopped: TTS server unreachable")])

    def test_it_waits_for_her_reply_to_finish_first(self):
        stop = interrupts.open("typed")
        try:
            reader.read("dune")
            time.sleep(0.4)
            self.assertEqual(self.played, [])
        finally:
            interrupts.close(stop)
        self.wait_done()
        self.assertTrue(self.played)

    def test_the_commands(self):
        self.assertIn("Dune Messiah", reader.command("books herbert"))
        message = reader.command("read dune chapter 2 whole")
        self.assertIn("from Chapter 2", message)
        self.assertIn("to the end of the book", message)
        self.wait_done()
        self.assertIn("Dune: finished", reader.command(""))     # "whole" went on to the end
        self.assertEqual(reader.command("stop"), "nothing is being read")


class Station(Base):
    def test_clips_go_to_the_stations_turn_and_the_bookmark_follows_what_it_played(self):
        from web import station

        turn = station.Turn("Phone", "dev")
        turn.reply = ["Starting Dune."]
        with mock.patch.object(reader, "_station_turn", return_value=turn), \
                mock.patch("voice.tts._synthesize", side_effect=fake_voice):
            ok, message = reader.read("dune")
            self.assertTrue(ok)
            self.assertIn("on Phone", message)
            self.assertIsNotNone(turn.after)
            t = threading.Thread(target=turn.after, args=(turn,))
            t.start()
            # the device plays each clip as it comes and says so
            deadline = time.time() + 10
            while t.is_alive() and time.time() < deadline:
                if turn.clips:
                    turn.playing = len(turn.clips) - 1
                    turn.seen = time.time()
                    self.assertIn(turn.view()["reply"].split(" ")[0], ("Starting", ))
                time.sleep(0.05)
            t.join(5)
        self.assertGreaterEqual(len(turn.clips), 5)          # name, 3 paragraphs, the end
        self.assertTrue(turn.view()["reply"].startswith("Starting Dune."))
        self.assertEqual(reader._mark_of(self.dune)["chapter"], 2)
        self.assertFalse(turn.reading)

    def test_the_stations_stop_button_stops_it(self):
        from web import station

        turn = station.Turn("Phone", "dev")
        with mock.patch.object(reader, "_station_turn", return_value=turn), \
                mock.patch("voice.tts._synthesize", side_effect=fake_voice):
            reader.read("dune")
            turn.stop()
            reader._station(reader._session, turn)
        self.assertEqual(turn.clips, [])
        self.assertIsNone(reader._session)

    def test_when_her_answer_failed_nothing_is_read(self):
        from web import station

        turn = station.Turn("Phone", "dev")
        with mock.patch.object(reader, "_station_turn", return_value=turn):
            reader.read("dune")
        turn.error = "the model server is down"
        turn.after(turn)
        self.assertEqual(turn.clips, [])
        self.assertIsNone(reader._session)

    def test_a_stations_book_is_not_the_pcs_to_stop(self):
        from web import station

        turn = station.Turn("Phone", "dev")
        with mock.patch.object(reader, "_station_turn", return_value=turn):
            reader.read("dune")
        session = reader._session
        self.assertFalse(interrupts.busy(kinds=None))       # the PC's mic and Stop button don't see it
        interrupts.home()
        reader.on_user_text("typed at the desk")
        self.assertFalse(session.stopped())
        # stopped (or another book asked for) before her answer was done: over at once
        self.assertIn("Stopped Dune", reader.stop_reading())
        self.assertIsNone(reader._session)
        turn.after(turn)
        self.assertEqual(turn.clips, [])

    def test_a_station_runs_what_comes_after_its_answer_before_it_is_done(self):
        from web import station

        turn = station.Turn("Phone", "dev")
        seen = []
        turn.after = lambda t: seen.append(t.state)
        with mock.patch.object(station, "_respond"), mock.patch("senses.people.decide", return_value=None):
            station._run(turn, text="read me dune")
        self.assertEqual(len(seen), 1)
        self.assertEqual(turn.state, "done")


class HandsFree(unittest.TestCase):
    def test_the_open_mic_knows_a_book_is_being_read(self):
        from voice import ptt

        self.assertFalse(ptt._reading())
        stop = interrupts.open(reader.KIND)
        try:
            self.assertTrue(ptt._reading())
        finally:
            interrupts.close(stop)


class NotStoppedInTheSameTurn(unittest.TestCase):
    """A small model started a book and stopped it straight away, then talked as if
    it had read it: reader_stop does nothing in the turn that started the reading."""

    def test_blocked_right_after_starting_allowed_on_the_next_message(self):
        from core import turnctx
        with mock.patch.object(reader, "stop_reading", return_value="Stopped.") as stop:
            with turnctx.begin(source="typed"):
                turnctx.current().exchanges.append({"name": "reader_read", "arguments": {}, "result": "ok"})
                self.assertIn("only just started", reader._stop_tool())
            stop.assert_not_called()
            with turnctx.begin(source="typed"):
                self.assertEqual(reader._stop_tool(), "Stopped.")

    def test_the_start_message_is_short(self):
        with mock.patch.object(reader, "read", return_value=(True, "Reading Dune.")):
            said = reader._read_tool("dune")
        self.assertIn("Leave it running", said)
        self.assertLess(len(said.split()), 20)


if __name__ == "__main__":
    unittest.main()
