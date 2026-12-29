"""The book on her nightstand (life/storybook.py): a chapter each time it's picked up, a note on
it, a bookmark. The model is faked, the notebook is a temporary one.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

import config  # noqa: E402
from life import nightstand, reading, storybook  # noqa: E402
from mind import freetime, notebook, recall, reflect, situation  # noqa: E402
from tools import nightstand as stand  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.asked, self.reply, self.busy, self.shown = [], "Ink got wet and got a name. I like the librarian.", False, []

        def ask(model, prompt, think=0, max_tokens=700, temperature=0.3):
            self.asked.append(prompt)
            if isinstance(self.reply, Exception):
                raise self.reply
            return self.reply

        reading._state.update(on=False, since=0.0, ended=None, read=None, busy=False, in_turn=False, away=False)
        self.addCleanup(reading._state.update, on=False, ended=None, read=None, busy=False)
        for p in (mock.patch.object(notebook, "DB_FILE", os.path.join(self.dir, "nb.db")), mock.patch.object(reflect, "_ask", ask),
                  mock.patch.object(reflect, "_busy", lambda: self.busy), mock.patch.object(reflect, "_failed", {}),
                  mock.patch.object(reading, "_emit", lambda *a, **k: None),
                  mock.patch.object(config, "PORTRAIT_MODEL", "models/sora/sora.vrm"),
                  mock.patch("ui.add_message", lambda who, text: self.shown.append(text))):
            p.start()
            self.addCleanup(p.stop)


class TheBook(Base):
    def test_twelve_chapters(self):
        book = storybook.chapters()
        self.assertEqual([c["n"] for c in book], list(range(1, 13)))
        self.assertEqual(storybook.name(book[2]), "chapter three, The Island That Wasn't There")
        for c in book:
            self.assertGreater(len(c["text"]), 2500, c["label"])
            self.assertLess(len(c["text"]), 7000, c["label"])           # one model call, with room on a small context
            self.assertNotRegex(c["text"], r"^## |[\u2013\u2014]")
            self.assertFalse(c["text"].endswith("---"), c["label"])

    def test_chapter_seven_is_the_one_on_the_portrait(self):
        """The pages drawn on the book in her hands (portrait/source/props/book/pages.py) are its opening."""
        with open(os.path.join(os.path.dirname(storybook.FILE), "..", "..", "portrait", "source", "props", "book", "pages.py"), encoding="utf-8") as f:
            drawn = f.read()
        text = storybook.chapter(7)["text"]
        page = re.findall(r'^ "(.+)",$', drawn, re.M)
        self.assertGreater(len(page), 8)
        for p in page:
            self.assertIn(re.sub("[\u201c\u201d]", '"', p).replace("\u2019", "'"), text)

    def test_no_file_no_story(self):
        with mock.patch.object(storybook, "FILE", os.path.join(self.dir, "gone.md")), mock.patch.object(storybook, "_read", {"mtime": None, "chapters": []}):
            self.assertIsNone(storybook.coming())
            self.assertIsNone(storybook.read_next())
            reading.begin(now=0)
            self.assertIn("The Moonlit Library", reading.describe(now=5))
            self.assertIn("On your nightstand: your book and Mochi", stand._whats_there(["book", "mochi"]))
        self.assertEqual(self.asked, [])


class ReadingIt(Base):
    def test_one_after_another_and_round_again(self):
        for n in range(1, 13):
            self.reply = f"Note {n}."
            self.assertEqual(storybook.read_next()["n"], n)
        self.assertEqual(storybook.coming()["n"], 1)
        self.assertIn("The Moonlit Library had a slot", self.asked[0])
        self.assertIn("- chapter four: Note 4.", self.asked[6])
        self.assertNotIn("Note 3.", self.asked[6])                     # the last few, not all of them
        self.reply = "Again! Ink sneezes."
        storybook.read_next()
        self.assertIn("You've read this chapter before. What you wrote about it that time:\nNote 1.", self.asked[-1])
        self.assertEqual(storybook.notes()[1][1], "Again! Ink sneezes.")
        self.assertEqual(len(storybook.notes()), 12)

    def test_the_bookmark_only_moves_when_its_read(self):
        self.busy = True
        with self.assertRaises(reflect.Interrupted):
            storybook.read_next()
        self.assertFalse(reflect._running.locked())
        self.busy = False
        with reflect._running:
            self.assertIsNone(storybook.read_next())                   # something else of hers is running
        for self.reply in ("", RuntimeError("down")):
            reflect._failed.clear()
            self.assertIsNone(storybook.read_next())
            self.assertTrue(reflect._resting("book"))
        self.assertEqual((storybook.coming()["n"], storybook.notes()), (1, {}))

    def test_a_note_is_whole_sentences_and_fits(self):
        self.assertEqual(storybook._tidy('"Ink is a cat.\n\nI like him."'), "Ink is a cat. I like him.")
        self.assertEqual(storybook._tidy("Ink is a cat. The ledger is"), "Ink is a cat.")
        self.assertEqual(storybook._tidy("So soft 🐾"), "So soft 🐾")
        long = storybook._tidy("The atlas has an island that isn't there. " * 30)
        self.assertLessEqual(len(long), storybook.NOTE_CHARS)
        self.assertTrue(long.endswith("there."))

    def test_junk_for_a_bookmark(self):
        for junk in ("x", 99, 0, {"a": 1}, None):
            notebook.put(storybook._KEPT, junk)
            self.assertEqual(storybook.coming()["n"], 1, junk)

    def test_not_one_of_her_free_time_choices(self):
        """Kept with her free time, but the next choice isn't shown it as one she made."""
        freetime.add_entry("nightstand", "", "Mochi", freetime.KEPT_ON)
        storybook.read_next()
        self.assertEqual([e["what"] for e in freetime.recent_entries()], ["book", "nightstand"])
        self.assertEqual([e["what"] for e in freetime.recent_entries(chosen=True)], ["nightstand"])
        self.assertTrue(freetime._kept_on_again("nightstand", {"title": "Mochi", "note": freetime.KEPT_ON}))
        self.assertEqual(freetime.journal(), [])


class InHerHands(Base):
    def setUp(self):
        super().setUp()
        self.idle, self.turn = 100.0, False
        for p in (mock.patch.object(reading, "_idle", lambda: self.idle), mock.patch.object(reading, "_busy", lambda: self.turn),
                  mock.patch.object(reading, "_present", lambda: None), mock.patch.object(reading, "_walked_away", lambda: False),
                  mock.patch.object(reading.threading, "Thread", lambda target, **k: mock.Mock(start=target)),
                  mock.patch.object(reading.threading, "Timer", lambda s, f: mock.Mock(start=f))):
            p.start()
            self.addCleanup(p.stop)

    def test_a_chapter_each_time_she_has_it(self):
        reading.begin(now=0)
        reading.tick(now=10)
        self.assertEqual(self.asked, [])                               # just opened
        for now in (40, 80, 4000):
            self.idle = now + 100
            reading.tick(now=now)
        self.assertEqual(len(self.asked), 1)                           # one, however long she has it
        self.assertEqual(self.shown, [f"{config.AGENT_NAME} read chapter one of The Moonlit Library (/read notes)"])
        reading.finish()
        reading.begin(now=5000)
        self.idle = 9000
        reading.tick(now=5040)
        self.assertIn("The First Lamp", self.asked[1])

    def test_never_while_you_two_are_talking(self):
        self.turn = True
        reading.begin(now=0)
        reading.tick(now=60)
        self.turn, self.idle = False, 3
        reading.tick(now=62)                                           # the turn she took it in is over
        self.idle = 11
        reading.tick(now=70)
        self.assertEqual(self.asked, [])
        self.idle = 51
        reading.tick(now=110)
        self.assertEqual(len(self.asked), 1)

    def test_interrupted_its_read_later(self):
        reading.begin(now=0)
        self.idle, self.busy = 500, True                               # a turn gets in just before the call
        reading.tick(now=40)
        self.assertEqual((self.asked, reading._state["busy"]), ([], False))
        self.busy = False
        reading.tick(now=42)
        self.assertEqual(len(self.asked), 1)

    def test_the_server_is_down(self):
        self.reply = RuntimeError("down")
        reading.begin(now=0)
        self.idle = 9000
        for now in range(40, 400, 20):
            reading.tick(now=now)
        self.assertEqual(len(self.asked), 1)                           # not every two seconds
        self.assertEqual(self.shown, [])

    def test_what_she_knows_of_it(self):
        reading.begin(now=0)
        line = reading.describe(now=5)
        self.assertIn("only just opened chapter one, The Cat in the Returns, and haven't read it yet", line)
        self.assertNotIn("slot", line)
        self.reply = "The librarian wrote Ink down as on loan, and left the due date blank. " * 6
        self.idle = 500
        reading.tick(now=200)
        line = reading.describe(now=200)
        self.assertIn("You've read chapter one, The Cat in the Returns. Your own note on it: \"The librarian", line)
        with mock.patch.object(situation, "SOURCES", (("hands", lambda: line),)), mock.patch.object(situation, "_part", lambda n: True):
            self.assertEqual(situation._read(), [("hands", line)])     # it all fits
        reading.finish()
        self.assertIn("Your own note on it", reading.describe())       # you're talking about it now
        reading.begin(now=900)
        line = reading.describe(now=905)
        self.assertIn("opened chapter two", line)
        self.assertIn("The one before it was chapter one, The Cat in the Returns. Your own note on that one", line)
        storybook.move_to(6)                                           # the longest it gets, with a blanket and a nap beside it
        freetime.add_entry("book", "", "The Moonlit Library, chapter five", "x" * storybook.NOTE_CHARS)
        self.assertLessEqual(len(reading.describe(now=9000)) + 150, 1000)

    def test_the_nightstand_says_where_she_is(self):
        storybook.move_to(3)
        with mock.patch.object(nightstand, "changed", lambda: None), mock.patch.object(nightstand, "_hers", set()):
            self.assertIn("- your book (The Moonlit Library, next: chapter three)", stand.listing())
            self.assertIn("It's open at chapter three, The Island That Wasn't There", stand._use_nightstand("book"))
        self.assertEqual(stand.choose("your book (The Moonlit Library, next: chapter three)"), ["book"])


class LookingBack(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch("mind.embedmem.rank", lambda *a: None)          # by words
        p.start()
        self.addCleanup(p.stop)
        for self.reply in ("Ink came in the rain.", "Ink lit nine lamps.", "The atlas had a made up island and felt awful."):
            storybook.read_next()

    def test_the_chapters_she_has_read_and_no_further(self):
        found = "\n".join(recall._book("what was the island in your book called?"))
        self.assertIn("(your note on chapter three, The Island That Wasn't There) The atlas had a made up island", found)
        self.assertIn("Saint Orrin", found)
        self.assertEqual([x for x in recall._book("who drowned in the story? the spoon, the parrot") if "Percival" in x], [])

    def test_only_when_its_about_the_book(self):
        self.assertEqual(recall._book("does Ryan like rain and cats?"), [])
        self.assertEqual(recall._book("what's Ryan's favourite book about submarines?"), [])
        self.assertIn("felt awful", recall._book("what are you reading?")[0])

    def test_a_note_forgotten_is_gone(self):
        freetime.delete_entry(next(e["id"] for e in freetime.recent_entries() if e["title"].endswith("chapter three")))
        self.assertEqual(sorted(storybook.notes()), [1, 2])
        self.assertNotIn("Saint Orrin", "\n".join(recall._book("the island in your book")))


class ByHand(Base):
    def test_notes_and_the_bookmark(self):
        from commands import life

        def run(text):
            self.assertTrue(life.handle(text))
            return self.shown[-1]

        self.assertIn("Next: chapter one, The Cat in the Returns", run("/read notes"))
        self.assertIn("No notes yet", run("/read notes"))
        storybook.read_next()
        said = run("/read notes")
        self.assertIn("Next: chapter two", said)
        self.assertIn("chapter one, The Cat in the Returns (", said)
        self.assertIn("I like the librarian.", said)
        self.assertEqual(run("/read chapter 9"), "The bookmark is at chapter nine, The Drowning at Dry Hall.")
        self.assertEqual(run("/read chapter three"), "The bookmark is at chapter three, The Island That Wasn't There.")
        for bad in ("/read chapter", "/read chapter 13", "/read chapter zero", "/read chapter half"):
            self.assertEqual(run(bad), "Which one? /read chapter 1 to 12.", bad)
        with mock.patch.object(nightstand, "changed", lambda: None), mock.patch.object(nightstand, "_hers", set()):
            self.assertEqual(run("/read"), "She picks up her book, at chapter three, The Island That Wasn't There.")
            self.assertEqual(run("/read"), "She's already reading.")


if __name__ == "__main__":
    unittest.main()
