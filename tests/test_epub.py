"""EPUB books (core/epub.py): details, chapters in reading order, chapter
names from either kind of table of contents, and the untidy books real
libraries are full of.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: F401,E402  (first: no real servers)

from core import epub  # noqa: E402

CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""

LONG = "It was a bright cold day in April, and the clocks were striking thirteen. " * 3


def page(body):
    return f'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>x</title><style>p{{}}</style></head><body>{body}</body></html>'


def make(path, pages, opf_extra="", toc="ncx", metadata=None, prefixes_ok=True, extra_files=None):
    """An EPUB at path: pages is [(file name, xhtml body)], in reading order."""
    meta = metadata or '<dc:title>Test Book</dc:title><dc:creator>A. Writer</dc:creator>'
    items = "".join(f'<item id="p{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, (n, _b) in enumerate(pages))
    spine = "".join(f'<itemref idref="p{i}"/>' for i in range(len(pages)))
    ns = 'xmlns:dc="http://purl.org/dc/elements/1.1/"' if prefixes_ok else ""
    if toc == "nav":
        items += '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
    elif toc == "ncx":
        items += '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
    opf = (f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
           f'<metadata {ns}>{meta}</metadata><manifest>{items}</manifest>'
           f'<spine toc="ncx">{spine}</spine>{opf_extra}</package>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("OEBPS/content.opf", opf)
        for name, body in pages:
            z.writestr(f"OEBPS/{name}", page(body))
        for name, data in (extra_files or {}).items():
            z.writestr(name, data)
        return z


def ncx(entries):
    points = "".join(f'<navPoint id="n{i}"><navLabel><text>{t}</text></navLabel><content src="{s}"/></navPoint>'
                     for i, (t, s) in enumerate(entries))
    return (f'<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
            f'<navMap>{points}</navMap></ncx>')


class Books(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "book.epub")

    def tearDown(self):
        self.dir.cleanup()

    def test_ncx_names_the_chapters_and_the_reading_order_is_the_spine(self):
        pages = [("cover.xhtml", "<p>Cover</p>"),
                 ("c1.xhtml", f"<h1>Chapter 1</h1><p>{LONG}</p><p>Second &amp; last.</p>"),
                 ("c2.xhtml", f"<h2>Two</h2><p>{LONG}</p>")]
        make(self.path, pages, extra_files={"OEBPS/toc.ncx": ncx([("The First", "c1.xhtml"), ("The Second", "c2.xhtml#x")])})
        book = epub.open_book(self.path)
        self.assertEqual((book.title, book.author), ("Test Book", "A. Writer"))
        self.assertEqual([c.title for c in book.chapters], ["The First", "The Second"])   # the cover is too short to count
        self.assertEqual(book.chapters[0].paragraphs[-1], "Second & last.")
        self.assertNotIn("x", book.chapters[0].paragraphs)   # the page <title> and <style> aren't read

    def test_epub3_nav_and_a_heading_that_is_the_title_is_not_read_twice(self):
        nav = ('<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body>'
               '<nav epub:type="toc"><ol><li><a href="c1.xhtml">Chapter One</a></li></ol></nav></body></html>')
        make(self.path, [("c1.xhtml", f"<h1>Chapter One</h1><p>{LONG}</p>")], toc="nav",
             extra_files={"OEBPS/nav.xhtml": nav})
        book = epub.open_book(self.path)
        self.assertEqual(book.chapters[0].title, "Chapter One")
        self.assertEqual(book.chapters[0].paragraphs, [LONG.strip()])

    def test_no_contents_at_all_names_from_the_first_line_and_untitled_pages_carry_on(self):
        pages = [("a.xhtml", f"<p>1</p><p>{LONG}</p>"),
                 ("b.xhtml", f"<p>{LONG}</p><p>Still chapter one.</p>"),     # a split file: no name of its own
                 ("c.xhtml", f"<p>THE SENDING OF EIGHT</p><p>{LONG}</p>"),
                 ("d.xhtml", f"<p>\u2018You came back?\u2019</p><p>{LONG}</p>")]   # dialogue, not a title
        make(self.path, pages, toc=None)
        book = epub.open_book(self.path)
        self.assertEqual([c.title for c in book.chapters], ["Chapter 1", "THE SENDING OF EIGHT"])
        self.assertIn("Still chapter one.", book.chapters[0].paragraphs)
        self.assertIn("\u2018You came back?\u2019", book.chapters[1].paragraphs)

    def test_a_contents_page_is_left_out_and_reading_starts_after_the_front_matter(self):
        pages = [("cr.xhtml", f"<p>{LONG}</p>"), ("toc.xhtml", "<p>Contents</p>" + "<p>Chapter 1</p>" * 40),
                 ("title.xhtml", "<p>by A. Writer, with thanks to everyone who helped along the way.</p>" * 2),
                 ("c1.xhtml", f"<p>{LONG}</p><p>{LONG}</p>")]
        make(self.path, pages, extra_files={"OEBPS/toc.ncx": ncx([("Copyright", "cr.xhtml"), ("Contents", "toc.xhtml"),
                                                                  ("Test Book", "title.xhtml"), ("Chapter 1", "c1.xhtml")])})
        book = epub.open_book(self.path)
        self.assertEqual([c.title for c in book.chapters], ["Copyright", "Test Book", "Chapter 1"])
        self.assertEqual(epub.first_chapter(book), 2)          # past the copyright and the short title page

    def test_reading_starts_after_a_long_acknowledgements_page(self):
        for title in ("Acknowledgements", "Acknowledgments"):
            pages = [("ack.xhtml", f"<p>{LONG}</p>" * 3), ("c1.xhtml", f"<p>{LONG}</p><p>{LONG}</p>")]
            make(self.path, pages, extra_files={"OEBPS/toc.ncx": ncx([(title, "ack.xhtml"), ("Chapter 1", "c1.xhtml")])})
            self.assertEqual(epub.first_chapter(epub.open_book(self.path)), 1, title)

    def test_an_undeclared_prefix_in_the_package_still_reads(self):
        meta = '<dc:title>Amber</dc:title><dc:creator opf:role="aut">Roger</dc:creator>'
        make(self.path, [("c1.xhtml", f"<p>{LONG}</p>")], metadata=meta)
        self.assertEqual(epub.details(self.path), ("Amber", "Roger"))
        self.assertEqual(epub.open_book(self.path).title, "Amber")

    def test_text_is_cleaned(self):
        self.assertEqual(epub.clean("Mr. and\u00a0Mrs.\u00ad  Dursley\u200b"), "Mr. and Mrs. Dursley")
        paras, _h = epub.paragraphs("<p>one<br/>two</p><div>three<p>four</p></div><script>no()</script>")
        self.assertEqual(paras, ["one two", "three", "four"])

    def test_a_drop_cap_set_apart_in_the_source_is_joined_and_one_space_is_left(self):
        paras, _h = epub.paragraphs("<p>\n   M     r. Dursley</p><p><span>T</span>\nhe end</p><p>X marks it</p>")
        self.assertEqual(paras, ["Mr. Dursley", "The end", "X marks it"])

    def test_lines_that_only_repeat_the_chapters_name_are_not_read_twice(self):
        make(self.path, [("c1.xhtml", f"<p>CHAPTER 1</p><p>The End of the Earth</p><p>{LONG}</p>"),
                         ("c2.xhtml", f"<p>THE BOY WHO LIVED</p><p>{LONG}</p>")],
             extra_files={"OEBPS/toc.ncx": ncx([("CHAPTER 1 - The End of the Earth", "c1.xhtml"),
                                                ("CHAPTER ONE", "c2.xhtml")])})
        book = epub.open_book(self.path)
        self.assertEqual(book.chapters[0].paragraphs, [LONG.strip()])
        self.assertEqual(book.chapters[1].paragraphs[0], "THE BOY WHO LIVED")     # a subtitle stays

    def test_a_utf16_page_reads(self):
        paras, _h = epub.paragraphs("\ufeff<p>caf\u00e9</p>".encode("utf-16"))
        self.assertEqual(paras, ["caf\u00e9"])

    def test_books_it_cannot_read_say_why(self):
        with open(self.path, "wb") as f:
            f.write(b"not a zip")
        with self.assertRaises(epub.BookError):
            epub.open_book(self.path)
        enc = ('<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
               '<EncryptedData><CipherData><CipherReference URI="OEBPS/c1.xhtml"/></CipherData></EncryptedData>'
               '</encryption>')
        make(self.path, [("c1.xhtml", f"<p>{LONG}</p>")], extra_files={"META-INF/encryption.xml": enc})
        with self.assertRaisesRegex(epub.BookError, "DRM"):
            epub.open_book(self.path)

    def test_a_missing_title_is_the_file_name(self):
        path = os.path.join(self.dir.name, "the_long_walk.epub")
        make(path, [("c1.xhtml", f"<p>{LONG}</p>")], metadata="<dc:creator>S. K.</dc:creator>")
        self.assertEqual(epub.details(path), ("the long walk", "S. K."))


if __name__ == "__main__":
    unittest.main()
