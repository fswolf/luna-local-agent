"""Books to text for a style patch (training/books.py)."""
import contextlib
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

from tests import test_epub
from training import books


class Books(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.out = os.path.join(self.tmp, "out")
        p = mock.patch.object(books, "OUT", self.out)
        p.start()
        self.addCleanup(p.stop)
        self.lib = os.path.join(self.tmp, "my books", "it's here")
        os.makedirs(self.lib)
        self.path = os.path.join(self.lib, "one.epub")
        pages = [("copy.xhtml", f"<h1>Copyright</h1><p>All rights reserved. {'Printed. ' * 200}</p>"),
                 ("c1.xhtml", f"<h1>Chapter One</h1><p>He looked at her.</p><p>She looked back. {test_epub.LONG * 3}</p>"),
                 ("about.xhtml", f"<h1>About the Author</h1><p>Lives by the sea. {'With a dog. ' * 200}</p>")]
        test_epub.make(self.path, pages, extra_files={"OEBPS/toc.ncx": test_epub.ncx(
            [("Copyright", "copy.xhtml"), ("Chapter One", "c1.xhtml"), ("About the Author", "about.xhtml")])})

    def run_on(self, *paths):
        with contextlib.redirect_stdout(io.StringIO()):
            return books.convert(paths)

    def text(self):
        (name,) = os.listdir(self.out)
        with open(os.path.join(self.out, name), encoding="utf-8") as f:
            return f.read()

    def test_a_folder_gives_only_the_story(self):
        self.assertEqual(self.run_on(os.path.join(self.tmp, "my books")), "1 book converted")
        self.assertTrue(self.text().startswith("He looked at her.\n\nShe looked back."))
        self.assertNotIn("rights reserved", self.text())
        self.assertNotIn("by the sea", self.text())

    def test_a_bad_book_is_named_and_the_rest_go_on(self):
        bad = os.path.join(self.lib, "bad.epub")
        with open(bad, "w") as f:
            f.write("no")
        said = self.run_on(bad, "/nowhere/x.mobi", "file://" + self.path.replace(" ", "%20"))
        self.assertIn("1 book converted, 2 left out", said)
        self.assertIn("bad.epub", said)
        self.assertIn("x.mobi: only .epub can be read", said)

    def test_other_ebooks_in_a_folder_are_named(self):
        open(os.path.join(self.lib, "kindle.azw3"), "w").close()
        open(os.path.join(self.lib, "cover.jpg"), "w").close()
        said = self.run_on(self.lib)
        self.assertIn("1 book converted, 1 left out", said)
        self.assertIn("kindle.azw3: only .epub can be read", said)

    def test_the_same_title_twice_keeps_both(self):
        twin = os.path.join(self.tmp, "twin.epub")
        shutil.copy(self.path, twin)
        self.assertEqual(self.run_on(self.path, twin), "2 books converted")
        self.assertEqual(len(os.listdir(self.out)), 2)
        self.assertTrue(any(n.endswith(" (2).txt") for n in os.listdir(self.out)))

    def test_a_last_chapter_named_like_front_matter_stays(self):
        path = os.path.join(self.tmp, "map.epub")
        pages = [("c1.xhtml", f"<h1>Chapter One</h1><p>It began. {test_epub.LONG * 3}</p>"),
                 ("c2.xhtml", f"<h1>Map of the Dead</h1><p>It ended at the sea. {test_epub.LONG * 3}</p>"),
                 ("ack.xhtml", f"<h1>Acknowledgements</h1><p>Thanks to all. {'Many. ' * 200}</p>")]
        test_epub.make(path, pages, extra_files={"OEBPS/toc.ncx": test_epub.ncx(
            [("Chapter One", "c1.xhtml"), ("Map of the Dead", "c2.xhtml"), ("Acknowledgements", "ack.xhtml")])})
        self.run_on(path)
        self.assertIn("It ended at the sea", self.text())
        self.assertNotIn("Thanks to all", self.text())

    def test_windows_drops(self):
        """Windows quotes only a path with a space, and keeps its backslashes."""
        line = r'C:\Users\r\a.epub "C:\My Books\b.epub" D:\c.epub'
        with mock.patch.object(books.os, "name", "nt"):
            self.assertEqual(books.dropped(line), [r"C:\Users\r\a.epub", r"C:\My Books\b.epub", r"D:\c.epub"])

    def test_dragged_into_the_window(self):
        """Terminals paste a dropped name quoted, escaped or bare."""
        import shlex

        for line in (shlex.quote(self.path), self.path.replace(" ", "\\ ").replace("'", "\\'"), self.path):
            shutil.rmtree(self.out, True)
            with mock.patch("sys.argv", ["books.py"]), mock.patch("builtins.input", side_effect=[line, ""]), \
                    contextlib.redirect_stdout(io.StringIO()):
                books.main()
            self.assertIn("He looked", self.text(), line)


if __name__ == "__main__":
    unittest.main()
