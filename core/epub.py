"""EPUB books: their title and author, their chapters in reading order, and
each chapter as clean paragraphs of text. Standard library only.

An EPUB is a zip of web pages. META-INF/container.xml names the package
file (.opf); that lists the book's details, every file in it, and the
spine: the pages in reading order. The chapter names come from the table
of contents (EPUB 3's nav page, or EPUB 2's toc.ncx), else a page's first
heading.

    book = epub.open_book(path)        # Book: title, author, chapters
    book.chapters[0].title, book.chapters[0].paragraphs
    epub.details(path)                 # (title, author), quickly: no pages read

What it doesn't do: DRM-locked books (their pages are scrambled), and
.mobi/.azw (another format).
"""
import html
import os
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree as ET

PAGES = ("application/xhtml+xml", "text/html", "application/x-dtbook+xml")
SHORT = 120          # characters: less than this in a page is a cover, a title page or a divider
_SPACES = re.compile(r"[ \t\r\n\u00a0\u2007\u202f\u2009\u200a\u3000]+")
_INVISIBLE = re.compile("[\u00ad\u200b\u200c\u200d\u2060\ufeff]")


class BookError(Exception):
    """Not a book this can read: not an EPUB, broken, or DRM-locked."""


class Chapter:
    def __init__(self, title, paragraphs, href=""):
        self.title = title
        self.paragraphs = paragraphs
        self.href = href

    def __len__(self):
        return sum(len(p) for p in self.paragraphs)

    def __repr__(self):
        return f"<Chapter {self.title!r}: {len(self.paragraphs)} paragraphs>"


class Book:
    def __init__(self, path, title, author, chapters):
        self.path = path
        self.title = title
        self.author = author
        self.chapters = chapters

    def __repr__(self):
        return f"<Book {self.title!r} by {self.author!r}: {len(self.chapters)} chapters>"


# A drop cap set apart from the rest of its word in the page's source: "M"
# then a line break or a run of spaces, then "r. Dursley". One plain space
# is left alone ("X marks the spot").
_DROP_CAP = re.compile(r"^\s*([A-Z])(?:[ \t\u00a0]*\n\s*|[ \t\u00a0]{2,})(?=[a-z])")


def clean(text):
    """One paragraph's text: entities decoded, invisible marks out, runs of
    spaces (no-break ones included) made one."""
    return _SPACES.sub(" ", _INVISIBLE.sub("", html.unescape(text or ""))).strip()


# ---------------------------------------------------------------------------
# The package: details, files, reading order
# ---------------------------------------------------------------------------
def _zip(path):
    try:
        return zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise BookError(f"not an EPUB (or can't be opened): {e}") from None


def _local(name):
    return name.rsplit("}", 1)[-1].rsplit(":", 1)[-1]


def _xml(z, name):
    """The XML file name in the zip, with every tag and attribute down to its
    local name (dc:title -> title), so books that bind their prefixes
    oddly, or not at all, read the same as the tidy ones."""
    try:
        data = z.read(name)
    except KeyError:
        raise BookError(f"{name} is missing from the book") from None
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        # an undeclared prefix (opf:scheme with no xmlns:opf): drop prefixes and try again
        text = data.decode("utf-8", errors="replace")
        text = re.sub(r"\sxmlns(:[\w.-]+)?=(\"[^\"]*\"|'[^']*')", "", text)
        text = re.sub(r"(</?|\s)[A-Za-z_][\w.-]*:(?=[A-Za-z_])", r"\1", text)
        try:
            root = ET.fromstring(text.encode("utf-8"))
        except ET.ParseError as e:
            raise BookError(f"{name} can't be read: {e}") from None
    for node in root.iter():
        node.tag = _local(node.tag) if isinstance(node.tag, str) else node.tag
        for k in list(node.attrib):
            if _local(k) != k:
                node.attrib[_local(k)] = node.attrib.pop(k)
    return root


def _all(root, tag):
    return [n for n in root.iter() if n.tag == tag]


def _first(root, tag):
    return next(iter(_all(root, tag)), None)


def _opf_path(z):
    root = _xml(z, "META-INF/container.xml")
    node = _first(root, "rootfile")
    if node is None or not node.get("full-path"):
        raise BookError("the book doesn't say where its contents are (container.xml)")
    return node.get("full-path")


def _text(node):
    return clean("".join(node.itertext())) if node is not None else ""


def _meta(opf):
    md = _first(opf, "metadata")
    if md is None:
        md = opf
    title = _text(_first(md, "title"))
    authors = [_text(a) for a in _all(md, "creator") if _text(a)]
    return title, ", ".join(dict.fromkeys(authors))


def _title_from_file(path):
    return re.sub(r"[_-]+", " ", os.path.splitext(os.path.basename(path))[0]).strip()


def details(path):
    """(title, author) from the package file alone, without reading any page.
    The file's name stands in for a missing title."""
    with _zip(path) as z:
        opf = _xml(z, _opf_path(z))
        title, author = _meta(opf)
    return title or _title_from_file(path), author


def _join(base, href):
    return posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(href.split("#")[0])))


# ---------------------------------------------------------------------------
# The table of contents: page -> chapter name
# ---------------------------------------------------------------------------
def _toc(z, opf_path, opf, manifest):
    names = {}
    # EPUB 3: the nav page's toc list
    for item in _all(opf, "item"):
        if "nav" in (item.get("properties") or "").split():
            nav_path = _join(opf_path, item.get("href", ""))
            try:
                nav = _xml(z, nav_path)
            except BookError:
                break
            navs = _all(nav, "nav")
            toc = next((n for n in navs if n.get("type") == "toc"), navs[0] if navs else None)
            for a in (_all(toc, "a") if toc is not None else []):
                href = a.get("href") or ""
                if href and not href.startswith("#"):
                    names.setdefault(_join(nav_path, href), _text(a))
            break
    if names:
        return names
    # EPUB 2: toc.ncx
    spine = _first(opf, "spine")
    ncx_id = spine.get("toc") if spine is not None else None
    ncx_href = manifest.get(ncx_id, (None, None))[0] if ncx_id else None
    if not ncx_href:
        ncx_href = next((h for h, t in manifest.values() if t == "application/x-dtbncx+xml"), None)
    if ncx_href:
        try:
            ncx = _xml(z, ncx_href)
        except BookError:
            return names
        for point in _all(ncx, "navPoint"):
            label = _first(point, "text")
            content = next((c for c in point if c.tag == "content"), None)
            if content is not None and content.get("src"):
                names.setdefault(_join(ncx_href, content.get("src")), _text(label))
    return names


# ---------------------------------------------------------------------------
# A page: its paragraphs
# ---------------------------------------------------------------------------
class _Paragraphs(HTMLParser):
    """Block elements' text as paragraphs; <br> breaks a line inside one.
    Scripts, styles and the page's <head> are left out."""
    BLOCKS = {"p", "div", "li", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "dt", "dd",
              "section", "article", "aside", "figcaption", "td", "th", "tr", "header", "footer", "hr"}
    SKIP = {"script", "style", "head", "title", "svg", "math"}
    HEADS = {"h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.buf, self.skip, self.heading, self.first_heading = [], [], 0, 0, ""

    def _flush(self):
        text = clean(_DROP_CAP.sub(r"\1", "".join(self.buf)))
        self.buf = []
        if text:
            self.out.append(text)
            if self.heading and not self.first_heading:
                self.first_heading = text

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCKS:
            self._flush()
            if tag in self.HEADS:
                self.heading += 1
        elif tag == "br":
            self.buf.append(" ")

    def handle_startendtag(self, tag, attrs):
        if tag.lower() == "br":
            self.buf.append(" ")
        elif tag.lower() in self.BLOCKS:
            self._flush()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCKS:
            self._flush()
            if tag in self.HEADS:
                self.heading = max(0, self.heading - 1)

    def handle_data(self, data):
        if not self.skip:
            self.buf.append(data)

    def result(self):
        self._flush()
        return self.out, self.first_heading


def paragraphs(markup):
    """(paragraphs, first heading) of one page's XHTML or HTML."""
    if isinstance(markup, bytes):
        # EPUB pages are UTF-8 or UTF-16, and UTF-16 ones start with a byte order mark
        utf16 = markup[:2] in (b"\xff\xfe", b"\xfe\xff")
        markup = markup.decode("utf-16" if utf16 else "utf-8", errors="replace")
    p = _Paragraphs()
    p.feed(markup)
    p.close()
    return p.result()


# ---------------------------------------------------------------------------
# The whole book
# ---------------------------------------------------------------------------
def _locked(z):
    """DRM: encryption.xml lists pages as encrypted. (Fonts alone are often
    obfuscated in books that aren't locked at all.)"""
    if "META-INF/encryption.xml" not in z.namelist():
        return False
    try:
        enc = _xml(z, "META-INF/encryption.xml")
    except BookError:
        return True
    uris = [n.get("URI") or "" for n in _all(enc, "CipherReference")]
    return any(u.lower().split("#")[0].endswith((".xhtml", ".html", ".htm", ".xml")) for u in uris)


def open_book(path):
    """The Book at path: its pages in reading order, each a Chapter, the
    near-empty ones (cover, title page, dividers) left out. Raises BookError."""
    with _zip(path) as z:
        if _locked(z):
            raise BookError("this book is DRM-locked, so its pages can't be read")
        opf_path = _opf_path(z)
        opf = _xml(z, opf_path)
        title, author = _meta(opf)
        manifest = {}
        for item in _all(opf, "item"):
            if item.get("id") and item.get("href"):
                manifest[item.get("id")] = (_join(opf_path, item.get("href")), item.get("media-type") or "")
        nav_pages = {_join(opf_path, i.get("href", "")) for i in _all(opf, "item")
                     if "nav" in (i.get("properties") or "").split()}
        names = _toc(z, opf_path, opf, manifest)
        chapters = []
        for ref in _all(opf, "itemref"):
            if ref.get("linear") == "no":
                continue
            href, kind = manifest.get(ref.get("idref"), (None, None))
            if not href or (kind and kind not in PAGES) or href in nav_pages:
                continue
            try:
                paras, heading = paragraphs(z.read(href))
            except KeyError:
                continue
            if sum(len(p) for p in paras) < SHORT:
                continue
            name = names.get(href) or heading or ""
            if not name and paras and _looks_like_title(paras[0]):
                name = paras[0]
            paras = _without_heading(paras, name)       # the chapter's own heading: said as its title instead
            if _CONTENTS.match(name) or (paras and _CONTENTS.match(paras[0])):
                continue                              # a list of chapters is no use read aloud
            if not name and chapters:
                chapters[-1].paragraphs.extend(paras)  # an untitled page carries on the chapter before it
                continue
            chapters.append(Chapter(name or "Opening pages", paras, href))
    if not chapters:
        raise BookError("no readable pages in this book")
    for ch in chapters:
        if ch.title.isdigit():
            ch.title = f"Chapter {ch.title}"
    return Book(path, title or _title_from_file(path), author, chapters)


_CONTENTS = re.compile(r"(table of )?contents$", re.I)
_FRONT = re.compile(r"(also by|other books|books by|by the same|copyright|dedication|epigraph|title page|"
                    r"cover|contents|table of contents|praise for|acknowledg\w*|about the (author|publisher)|"
                    r"opening pages|front ?matter|map|maps)\b", re.I)


def _words(text):
    return " " + re.sub(r"[^\w]+", " ", text.lower()).strip() + " "


def _without_heading(paras, name):
    """The page's paragraphs without the lines at its top that only repeat
    the chapter's name ("CHAPTER 1" under "Chapter 1 - The End of the
    Earth"). A subtitle that adds something ("THE BOY WHO LIVED") stays."""
    if not name:
        return paras
    title = _words(name)
    top = [p for p in paras[:3] if len(p) <= 80 and _words(p).strip() and _words(p) in title]
    return [p for i, p in enumerate(paras) if not (i < 3 and p in top)]


def _looks_like_title(text):
    """A page's first line, when the book has no table of contents for it:
    short, and not a sentence ("1", "CHAPTER TWO", "The Sending of Eight")."""
    text = text.strip()
    if len(text) > 60 or (len(text) < 2 and not text.isdigit()):
        return False
    return not text.startswith(_QUOTES) and not text.endswith((".", ",", ";", ":", "?", "!", "-", "\u2014") + _QUOTES)


_QUOTES = ("\"", "'", "\u2018", "\u2019", "\u201c", "\u201d", "\u00ab", "\u00bb")


TITLE_PAGE = 400     # characters: a "chapter" this short at the front is a title page or a notice


def first_chapter(book):
    """Where the story starts: the first chapter that isn't front matter
    (copyright, dedication, a list of the author's other books, a title
    page with little more than the author's name on it)."""
    for n, ch in enumerate(book.chapters):
        if not _FRONT.match(ch.title) and len(ch) >= TITLE_PAGE:
            return n
    return 0


# Not used yet: the whole book as plain text, for the knowledge base or free-time
# reading to take .epub files one day.
# def text(path):
#     book = open_book(path)
#     return "\n\n".join(f"{ch.title}\n\n" + "\n\n".join(ch.paragraphs) for ch in book.chapters)
