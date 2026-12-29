"""The book on her nightstand: The Moonlit Library, a chapter at a time.

The story is life/books/moonlit_library.md, twelve chapters ("## Chapter One:
The Cat in the Returns"). Each time she has the book in her hands
(life/reading.py) she reads the next one, for real: the whole chapter in one
model call in the background, and she writes a few sentences on what happened
and what she made of it. The bookmark moves on when that's written, so a
chapter you interrupted is still the next one. After the last it's back to the
first, and she's shown what she wrote about it the time before.

What she talks to you from is her note, not the chapter (life/reading.py
describe): a chapter is about a thousand tokens and never sits in a
conversation. Asked for more than the note has, ask_memory (mind/recall.py)
finds the passages in the chapters she's read, and only those.

The notes are kept with her free time (mind/freetime.py entries, "book"), so
they show in /freetime and on the journal page, and forgetting one there is
forgetting it. The bookmark is in her notebook. /read notes shows what she's
written, /read chapter 3 moves the bookmark.

The pages drawn on the portrait's book (portrait/source/props/book/pages.py)
are the opening of chapter seven, whichever one she's on.
"""
import os
import re
import sys
import threading

import config
from core import logbook

TITLE, AUTHOR = "The Moonlit Library", "E. V. Hollow"
FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "books", "moonlit_library.md")

NOTE_CHARS = 420              # her note as it's kept: it has to fit the situation line (mind/situation.py)
BEFORE = 3                    # her notes on this many chapters before it go with the next
THINK, WARMTH = 300, 0.8      # like her journal (mind/freetime.py): writing, not bookkeeping

_KEPT = "book_next"           # the bookmark, in her notebook
_HEADING = re.compile(r"^## (Chapter [\w -]+): (.+)$", re.M)
_read = {"mtime": None, "chapters": []}
_lock = threading.Lock()


# ---------------------------------------------------------------------------
# The book
# ---------------------------------------------------------------------------
def chapters():
    """[{n, label, title, text}], in order; [] when the file can't be read."""
    with _lock:
        try:
            mtime = os.stat(FILE).st_mtime_ns
            if _read["mtime"] != mtime:
                with open(FILE, encoding="utf-8") as f:
                    parts = _HEADING.split(f.read())[1:]
                _read["chapters"] = [{"n": i // 3 + 1, "label": parts[i].lower(), "title": parts[i + 1].strip(),
                                      "text": re.sub(r"\s*\n---\s*$", "", parts[i + 2]).strip()}
                                     for i in range(0, len(parts), 3)]
                _read["mtime"] = mtime
        except (OSError, ValueError) as e:
            if _read["mtime"] != "missing":
                logbook.warn("storybook", "couldn't read the book: %s", e)
            _read.update(mtime="missing", chapters=[])
        return _read["chapters"]


def chapter(n):
    return next((c for c in chapters() if c["n"] == n), None)


def name(c):
    """"chapter three, The Island That Wasn't There"."""
    return f"{c['label']}, {c['title']}"


# ---------------------------------------------------------------------------
# Where she's got to, and what she's written
# ---------------------------------------------------------------------------
def coming():
    """The chapter the bookmark is at: the one she reads next. None without the book."""
    from mind import notebook

    book = chapters()
    if not book:
        return None
    try:
        return chapter(int(notebook.get(_KEPT) or 1)) or book[0]
    except (TypeError, ValueError):
        return book[0]


def move_to(n):
    """Put the bookmark at chapter n. The chapter, or None when there isn't one."""
    from mind import notebook

    c = chapter(n)
    if c:
        notebook.put(_KEPT, n)
    return c


def _entry_title(c):
    return f"{TITLE}, {c['label']}"


def notes():
    """What she wrote about each chapter, the newest time she read it: {n: (at, note)}."""
    from mind import freetime

    by_title = {_entry_title(c): c["n"] for c in chapters()}
    return {by_title[t]: (at, note) for at, t, note in freetime.written("book") if t in by_title}      # oldest first


# ---------------------------------------------------------------------------
# Reading one
# ---------------------------------------------------------------------------
def _prompt(c):
    had = notes()
    persona = " ".join(str(getattr(config, "PERSONALITY", "") or "").split())[:600]
    before = [f"- {chapter(n)['label']}: {had[n][1]}" for n in range(max(1, c["n"] - BEFORE), c["n"]) if n in had]
    parts = [f"You are {config.AGENT_NAME}." + (f" {persona}" if persona else ""),
             f"You're reading a book: {TITLE}, a story by {AUTHOR}. You're at {c['label']} of {len(chapters())}."]
    if before:
        parts.append("What you wrote about the chapters before it:\n" + "\n".join(before))
    if c["n"] in had:
        parts.append("You've read this chapter before. What you wrote about it that time:\n" + had[c["n"]][1])
    parts.append(f"<chapter>\n{c['title']}\n\n{c['text']}\n</chapter>")
    parts.append("That's the chapter. Write yourself a note on it, three or four short sentences, first person, in your "
                 "own voice: what happened in it, with the names, and what you made of it. Just the note, nothing before "
                 "or after it.")
    return "\n\n".join(parts)


def _tidy(note):
    """Her note on one line, whole sentences, no longer than NOTE_CHARS."""
    note = " ".join(str(note or "").split()).strip('"\u201c\u201d* ')
    if len(note) <= NOTE_CHARS and re.search(r"[.!?~\u2026][\"')\u201d]?$|[^\w\s,;:(-]$", note):
        return note
    ends = [m.end() for m in re.finditer(r"[.!?~\u2026][\"')\u201d]?(?=\s|$)", note[:NOTE_CHARS])]
    return note[:ends[-1]] if ends else note[:NOTE_CHARS]


def read_next():
    """She reads the chapter at the bookmark and writes her note; the bookmark goes on to
    the next. The chapter, or None when it didn't happen (something else of hers is
    running, or the model can't be reached). Raises reflect.Interrupted when a turn is
    in flight: it's read another time."""
    from mind import freetime, notebook, reflect

    c = coming()
    if c is None or not reflect._running.acquire(blocking=False):      # one background job at a time
        return None
    try:
        reflect._yield()
        model = reflect._model(getattr(sys.modules.get("__main__"), "MODEL", None) or getattr(config, "MODEL", ""))
        try:
            note = _tidy(reflect._ask(model, _prompt(c), think=THINK, max_tokens=240, temperature=WARMTH))
        except Exception as e:
            logbook.warn("storybook", "couldn't read %s: %s", c["label"], e)
            note = ""
        if not note:
            reflect._job_failed("book")                               # the model's down, or wrote nothing: an hour's rest
            return None
        reflect._job_ok("book")
    finally:
        reflect._running.release()
    if coming()["n"] == c["n"]:                                       # (unless you moved the bookmark meanwhile)
        notebook.put(_KEPT, c["n"] % len(chapters()) + 1)
    freetime.add_entry("book", "", _entry_title(c), note)
    logbook.info("storybook", "she read %s", name(c))
    return c


# ---------------------------------------------------------------------------
# Looking back (mind/recall.py)
# ---------------------------------------------------------------------------
_ABOUT = re.compile(r"\b(?:(?:your|my|the|this|that) (?:\w+ )?(?:book|story|novel)|chapters?|moonlit|ink|librarian|atlas|"
                    r"(?:you|you've|i|i've|i'm|you're) (?:been )?read(?:ing)?)\b", re.I)
_HERS = re.compile(r"\b(?:your book|my book|moonlit|ink|(?:you|you've|i|i've|i'm|you're) (?:been )?read(?:ing)?)\b", re.I)


def passages(question, pick):
    """Lines from the book for a question about it: her notes, and the paragraphs that bear
    on it from the chapters she's read, never one she hasn't got to. [] for a question about
    anything else: a story about a cat has a word in common with most of them.
    pick(question, texts, limit) chooses."""
    if not _ABOUT.search(str(question or "")):
        return []
    had = notes()
    noted = {f"(your note on {name(chapter(n))}) {note}": n for n, (_at, note) in sorted(had.items())}
    text = {f"({chapter(n)['label']}) {p}": n for n in sorted(had) for p in _paragraphs(chapter(n)["text"])}
    found = pick(question, list(noted), 2) + pick(question, list(text), 4)
    if had and _HERS.search(str(question)):                           # "what are you reading?": the last one, whatever else
        newest = [line for line, n in noted.items() if n == max(had, key=lambda n: (had[n][0], n))]
        found = newest + [line for line in found if line not in newest]
    return found


def _paragraphs(text, size=350):
    """The text in pieces of a few paragraphs: a line of speech alone says nothing."""
    out, now = [], ""
    for p in re.split(r"\n\s*\n", text):
        if p.strip() == "---":
            continue
        now = f"{now} {' '.join(p.split())}".strip()
        if len(now) >= size:
            out.append(now)
            now = ""
    return out + ([now] if now else [])
