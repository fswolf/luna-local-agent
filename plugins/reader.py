"""Reader - your EPUB books read aloud, in her voice, a paragraph at a time.

    /reader                     what's being read, and where each book is up to
    /reader books [words]       the books in your library (those matching the words)
    /reader read <book>         read it from its bookmark (or its first chapter)
    /reader read <book> chapter 3
    /reader read <book> from the start
    /reader stop                stop; the bookmark stays where you got to

Or ask her: "read me Dune", "carry on with the book", "read chapter 4 of
Gone". She starts it with the reader_read tool and that's all she does:
the reading runs on its own, outside her. She doesn't see the book, it
doesn't go in her memory or her conversation, and she doesn't comment on
it. (Books for her own free time are a different thing: agent/knowledge/books.)

Where it's heard: the device you asked from. At the desk, through the
PC's speakers, each paragraph showing in the chat as it's read. On a
relay station (the phone app, a tablet), through that device, in pieces
it plays as they come, so a whole chapter never has to be made at once.

Stopping is done where it's heard. At the desk: the Stop button, typing
anything, push to talk or the chat page's mic; with hands-free listening
and a wake word, saying her name stops the book and she hears you, and
without a wake word the mic waits until the book stops (it would hear the
book as you). On a station: its own Stop button. Asking her to stop
("reader_stop", /reader stop) works for either.

It reads to the end of the chapter, says so, and stops with the bookmark
at the next one; "the whole book" keeps going. Each book keeps its own
bookmark (agent/reader.json), the paragraph you stopped in.

    "reader": {
        "enabled": false,
        "library": "~/Books"       # a folder of .epub files, searched all the way down
    }

.epub only: .mobi, .azw and PDFs aren't read, and a DRM-locked EPUB says so.
"""
import difflib
import json
import os
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import config
from core import epub, interrupts, logbook

NAME = "reader"
TITLE = "Book reader"
SUMMARY = "reads your EPUB books aloud, at the desk or on a phone station"

DEFAULTS = {"library": ""}
KIND = "reader"                   # a desk reading's interrupts.Stop kind (voice/ptt.py knows it)
# Anything speaking at the desk that a paragraph waits for: her reply to
# "read me...", a reminder, an alarm. The book carries on after.
DESK = ("typed", "voice", "touch", "speak", "alarm", "greeting", "reminder", "replay")
LIBRARY_FRESH = 120               # seconds a scan of the library is reused
AHEAD_CLIPS = 3                   # a station: clips made ahead of the one playing
AHEAD_SECONDS = 45                # ...or seconds ahead, for a device that doesn't say what's playing
KEEP_CLIPS = 12                   # a station: clips kept behind the one playing (older ones emptied)
GONE = 90                         # a station that hasn't asked after the turn this long isn't listening
_STOPWORDS = {"the", "a", "an", "of", "and", "book", "by", "read", "me"}

_running = False
_lock = threading.Lock()
_session = None                   # the reading going now (one at a time)
_scan = {"at": 0.0, "root": None, "books": [], "known": {}}
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reader-voice")


def settings():
    s = config.plugin_settings(NAME)
    library = str(s.get("library") or DEFAULTS["library"]).strip()
    return {"library": os.path.expanduser(library) if library else ""}


def _marks_file():
    return os.path.join(str(config.AGENT_DIR), "reader.json")


# ---------------------------------------------------------------------------
# The library
# ---------------------------------------------------------------------------
def library(refresh=False):
    """Every .epub under the library folder: [{path, title, author}], by
    title. Read from each book's package file (cached by file size and
    date), so a folder of a few hundred takes a moment the first time only."""
    root = settings()["library"]
    now = time.monotonic()
    if not refresh and _scan["root"] == root and now - _scan["at"] < LIBRARY_FRESH:
        return _scan["books"]
    books, known = [], _scan["known"] if _scan["root"] == root else {}
    if root and os.path.isdir(root):
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in files:
                if not name.lower().endswith(".epub") or name.startswith("."):
                    continue
                path = os.path.join(folder, name)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                key = (st.st_size, int(st.st_mtime))
                cached = known.get(path)
                if not cached or cached[0] != key:
                    try:
                        title, author = epub.details(path)
                    except Exception:
                        title, author = os.path.splitext(name)[0], ""
                    cached = (key, title, author)
                    known[path] = cached
                books.append({"path": path, "title": cached[1], "author": cached[2]})
    books.sort(key=lambda b: (b["title"].lower(), b["author"].lower()))
    _scan.update(at=now, root=root, books=books, known=known)
    return books


def _norm(text):
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _score(query, book):
    q = _norm(query)
    words = [w for w in q.split() if w not in _STOPWORDS] or q.split()
    if not words:
        return 0.0
    hay = _norm(f"{book['title']} {book['author']} {os.path.basename(book['path'])}").split()

    def has(word):
        return any(h == word or (len(word) >= 4 and (h.startswith(word) or word.startswith(h) and len(h) >= 4))
                   for h in hay)

    overlap = sum(1 for w in words if has(w)) / len(words)
    ratio = difflib.SequenceMatcher(None, q, _norm(book["title"])).ratio()
    return max(overlap * 0.9 + ratio * 0.1, ratio)


def find(query, limit=10):
    """The library's books best matching query, best first: [(score, book)]."""
    scored = [(_score(query, b), b) for b in library()]
    scored = [x for x in scored if x[0] >= 0.5]
    scored.sort(key=lambda x: -x[0])
    return scored[:limit]


def _pick(query):
    """(book, "") for the one book query means, or (None, why)."""
    if not query:
        last = _marks().get("last")
        if last and os.path.exists(last):
            return next((b for b in library() if b["path"] == last), {"path": last, "title": os.path.basename(last),
                                                                          "author": ""}), ""
        return None, "no book has been read yet - say which one"
    found = find(query, 5)
    if not found:
        return None, f"nothing in the library matches \"{query}\""
    best = found[0]
    close = [b for s, b in found[1:] if best[0] - s < 0.05 and _norm(b["title"]) != _norm(best[1]["title"])]
    if close and best[0] < 0.99:
        names = "; ".join(_label(b) for b in [best[1]] + close[:4])
        return None, f"\"{query}\" could be more than one book: {names}"
    return best[1], ""


def _label(book):
    return book["title"] + (f" by {book['author']}" if book.get("author") else "")


# ---------------------------------------------------------------------------
# Bookmarks: agent/reader.json
# ---------------------------------------------------------------------------
_marks_lock = threading.Lock()


def _marks():
    try:
        with open(_marks_file(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_mark(book, chapter, paragraph, finished=False):
    with _marks_lock:
        data = _marks()
        books = data.setdefault("books", {})
        if not isinstance(books, dict):
            books = data["books"] = {}
        books[book.path] = {"title": book.title, "chapter": int(chapter), "paragraph": int(paragraph),
                            "chapter_title": book.chapters[chapter].title if 0 <= chapter < len(book.chapters) else "",
                            "finished": bool(finished), "at": int(time.time())}
        data["last"] = book.path
        path = _marks_file()
        tmp = path + ".tmp"
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, path)
        except OSError as e:
            logbook.warn("reader", "couldn't save the bookmark: %s", e)


def _mark_of(path):
    m = (_marks().get("books") or {}).get(path)
    return m if isinstance(m, dict) else None


def _where(mark):
    if not mark:
        return "not started"
    if mark.get("finished"):
        return "finished"
    return f"at {mark.get('chapter_title') or 'chapter ' + str(mark.get('chapter', 0) + 1)}"


# ---------------------------------------------------------------------------
# Where to start
# ---------------------------------------------------------------------------
_NUMBERS = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}


def _number(text):
    text = _norm(text)
    if text.isdigit():
        return int(text)
    if text in _NUMBERS:
        return _NUMBERS[text]
    roman = text.upper()
    if roman and re.fullmatch(r"[IVXLC]+", roman):
        values, total = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}, 0
        for a, b in zip(roman, roman[1:] + " "):
            total += -values[a] if b != " " and values[a] < values[b] else values[a]
        return total
    return None


def chapter_index(book, want):
    """The chapter want names ("3", "chapter three", "The Hunter"), or None.
    A number means the story's chapter: one titled with it, else counted
    from where the story starts (front matter doesn't count)."""
    want = str(want or "").strip()
    if not want:
        return None
    w = _norm(want)
    titles = [_norm(ch.title) for ch in book.chapters]
    if w in titles:
        return titles.index(w)
    n = _number(re.sub(r"^(chapter|part|book)\s+", "", w))
    if n is not None:
        for i, t in enumerate(titles):          # "Chapter 3", "CHAPTER THREE - The Hunter", "Chapter III"
            words = t.split()
            if len(words) > 1 and words[0] in ("chapter", "part", "book") and _number(words[1]) == n:
                return i
        for i, t in enumerate(titles):          # a bare "3" or "Three"
            if _number(t) == n:
                return i
        i = epub.first_chapter(book) + n - 1
        return i if 0 <= i < len(book.chapters) else None
    close = difflib.get_close_matches(w, titles, n=1, cutoff=0.6)
    if close:
        return titles.index(close[0])
    for i, t in enumerate(titles):
        if w in t:
            return i
    return None


def _start_at(book, chapter="", from_start=False, back=0):
    """(chapter, paragraph) to read from, or raise ValueError(why)."""
    if chapter:
        c = chapter_index(book, chapter)
        if c is None:
            raise ValueError(f"{book.title} has no chapter \"{chapter}\" "
                             f"(it has {', '.join(ch.title for ch in book.chapters[:12])}"
                             f"{' ...' if len(book.chapters) > 12 else ''})")
        return c, 0
    mark = _mark_of(book.path)
    if from_start or not mark or mark.get("finished"):
        return epub.first_chapter(book), 0
    c = max(0, min(int(mark.get("chapter", 0)), len(book.chapters) - 1))
    p = max(0, int(mark.get("paragraph", 0)))
    back = max(0, int(back or 0))
    while back and (c or p):
        if p >= back:
            p, back = p - back, 0
        else:
            back -= p + 1
            c -= 1
            p = max(0, len(book.chapters[c].paragraphs) - 1) if c >= 0 else 0
            c = max(c, 0)
    if p >= len(book.chapters[c].paragraphs):
        c, p = min(c + 1, len(book.chapters) - 1), 0
    return c, p


# ---------------------------------------------------------------------------
# A reading
# ---------------------------------------------------------------------------
class Session:
    def __init__(self, book, chapter, paragraph, whole, where):
        self.book = book
        self.chapter = chapter
        self.paragraph = paragraph          # the next one to read
        self.whole = whole
        self.where = where                  # "desk", or a station's name
        # At the desk, the PC's Stop button (interrupts) reaches it from now.
        # A station's isn't one of the PC's: its own Stop button stops it,
        # and the PC's mic, push to talk and Stop leave it alone.
        self.stop = interrupts.open(KIND) if where == "desk" else interrupts.Stop(KIND)
        self.turn = None                    # a station's Turn
        self.started = False                # a station's: its turn has got to the reading
        self.marks = []                     # a station's: (clip, bookmark once it's been played)
        self.ended = threading.Event()

    def stopped(self):
        return self.stop.speaking.is_set()

    def items(self):
        """(chapter, paragraph, text, kind) from where it starts: the
        chapter's name, its paragraphs, then "End of ..." (or on into the
        next chapter, reading the whole book)."""
        book, c, p = self.book, self.chapter, self.paragraph
        while c < len(book.chapters):
            ch = book.chapters[c]
            yield c, p, ch.title + ("" if p == 0 else ", carrying on"), "head"
            for i in range(p, len(ch.paragraphs)):
                yield c, i, ch.paragraphs[i], "para"
            if not self.whole and c + 1 < len(book.chapters):
                yield c + 1, 0, f"End of {ch.title}.", "end"
                return
            c, p = c + 1, 0
        yield len(book.chapters), 0, f"The end of {book.title}.", "end"

    def mark(self, chapter, paragraph):
        """The bookmark: the next thing to read is (chapter, paragraph)."""
        book = self.book
        while chapter < len(book.chapters) and paragraph >= len(book.chapters[chapter].paragraphs):
            chapter, paragraph = chapter + 1, 0
        self.chapter, self.paragraph = chapter, paragraph
        if chapter >= len(book.chapters):
            _save_mark(book, epub.first_chapter(book), 0, finished=True)
        else:
            _save_mark(book, chapter, paragraph)

    def after(self, c, p, kind):
        """Where the bookmark goes once this item has been heard."""
        if kind == "para":
            return c, p + 1
        if kind == "end":
            return c, p
        return None

    def close(self):
        interrupts.close(self.stop)
        self.ended.set()


def _pieces(session):
    """What the voice says, in pieces short enough for it: (item, first, last, text)."""
    from voice.tts import _speakable, _split_chunks

    for item in session.items():
        chunks = [c for c in _split_chunks(_speakable(item[2])) if _speakable(c)]
        for j, chunk in enumerate(chunks):
            yield item, j == 0, j == len(chunks) - 1, chunk


def _awake():
    """A book being read isn't you gone quiet: free time, games and the
    rest that wait for an idle desk keep waiting."""
    try:
        from mind import reflect

        reflect.still_busy()
    except Exception:
        pass


def _show(item):
    import ui

    c, p, text, kind = item
    ui.add_message("book" if kind == "para" else "book:head", text)


def _desk(session):
    """Read through the PC's speakers, each paragraph shown as it starts."""
    import ui
    from voice.playback import _play
    from voice.tts import _synthesize

    pending = deque()
    pieces = _pieces(session)
    try:
        _quiet(session)
        ui.set_status("Reading...")
        while not session.stopped():
            while len(pending) < 3:
                nxt = next(pieces, None)
                if nxt is None:
                    break
                pending.append((nxt, _pool.submit(_synthesize, nxt[3])))
            if not pending:
                break
            (item, first, last, _text), future = pending.popleft()
            try:
                samples, rate = future.result()
            except RuntimeError as e:          # the speech server is gone: say so once and stop
                ui.add_message("system", f"The book stopped: {e}")
                break
            except Exception as e:             # one piece that couldn't be made: skipped, not the rest
                logbook.warn("reader", "a piece couldn't be voiced, skipped: %s", e)
                samples = None
            _quiet(session)
            if session.stopped():
                break
            if first:
                _show(item)
                _awake()
            if samples is not None and not _play(samples, rate, session.stop):
                break
            if last:
                where = session.after(item[0], item[1], item[3])
                if where:
                    session.mark(*where)
    except Exception:
        logbook.exception("reader", "reading at the desk failed")
    finally:
        for _item, future in pending:
            future.cancel()
        ui.end_status("Reading...")
        _finish(session)


def _quiet(session, limit=600):
    """Wait while something else is speaking at the desk (her reply to
    "read me...", a reminder): the book doesn't talk over it."""
    until = time.monotonic() + limit
    while interrupts.busy(kinds=DESK) and not session.stopped() and time.monotonic() < until:
        time.sleep(0.2)


def _silence():
    from web.station import _wav
    import numpy as np

    return _wav(np.zeros(240, dtype=np.float32), 24000)


def _station(session, turn):
    """Read to a relay station: each piece a clip on the station's turn,
    which it plays as they come. Only a few are made ahead of the one
    playing, and old ones are emptied, so a chapter never sits in memory."""
    from web.station import _wav
    from voice.tts import _synthesize

    if session.ended.is_set():       # stopped, or another book asked for, before her answer was done
        return
    session.started = True
    starts = []                      # clip index -> (seconds into the reading it starts, chapter, paragraph)
    made = 0.0
    began = None
    first_clip = len(turn.clips)
    turn.reading = True
    base = list(turn.reply)
    silent = None
    try:
        if turn.error:                   # her answer failed: nothing gets read
            session.stop.stop()
        for item, first, last, text in _pieces(session):
            if session.stopped() or turn.stopped:
                break
            # paced: no more than a few clips ahead of what's playing
            while not (session.stopped() or turn.stopped):
                if time.time() - getattr(turn, "seen", time.time()) > GONE:
                    logbook.info("reader", "%s stopped asking after the reading; stopped", session.where)
                    session.stop.stop()
                    break
                playing = getattr(turn, "playing", -1)
                if playing >= first_clip:
                    ahead_ok = len(turn.clips) - playing <= AHEAD_CLIPS
                else:
                    ahead_ok = began is None or made - (time.monotonic() - began) <= AHEAD_SECONDS
                if ahead_ok:
                    break
                time.sleep(0.3)
            if session.stopped() or turn.stopped:
                break
            try:
                samples, rate = _synthesize(text)
            except RuntimeError as e:          # the speech server is gone
                turn.error = f"no voice: {e}"
                break
            except Exception as e:             # one piece that couldn't be made: skipped
                logbook.warn("reader", "a piece couldn't be voiced, skipped: %s", e)
                if last and item[3] == "para":
                    _pending_mark(session, len(turn.clips) - 1, session.after(item[0], item[1], item[3]))
                continue
            index = len(turn.clips)
            starts.append((made, item[0], item[1]))
            turn.captions = (getattr(turn, "captions", None) or []) + [(index, item[2] if item[3] == "para" else "")]
            turn.clips.append(_wav(samples, rate))
            if began is None:
                began = time.monotonic()
            made += len(samples) / float(rate)
            if first:
                turn.reply = base + [item[2]]
                _awake()
            # clips long played are emptied: the list keeps its numbering
            playing = getattr(turn, "playing", -1)
            done = playing if playing >= first_clip else index - AHEAD_CLIPS
            for k in range(first_clip, max(first_clip, done - KEEP_CLIPS)):
                if len(turn.clips[k]) > 1000:
                    silent = silent or _silence()
                    turn.clips[k] = silent
            if turn.captions and turn.captions[0][0] < done - KEEP_CLIPS:
                turn.captions = [x for x in turn.captions if x[0] >= done - KEEP_CLIPS]
            if last:
                where = session.after(item[0], item[1], item[3])
                if where and not session.stopped():
                    _pending_mark(session, index, where)
        # the clips made are still to be played: wait for the last (or Stop)
        while not (session.stopped() or turn.stopped) and turn.clips and len(turn.clips) > first_clip:
            playing = getattr(turn, "playing", -1)
            if playing >= len(turn.clips) - 1:
                break
            if playing < first_clip and began is not None and time.monotonic() - began >= made:
                break
            if time.time() - getattr(turn, "seen", time.time()) > GONE:
                session.stop.stop()            # nobody heard the end: the bookmark stays where they got to
                break
            time.sleep(0.3)
    except Exception:
        logbook.exception("reader", "reading to %s failed", session.where)
    finally:
        _station_mark(session, turn, starts, first_clip, began)
        turn.reading = False
        _finish(session)


def _pending_mark(session, index, where):
    """A station's bookmark moves once the device has played past the
    paragraph's last clip, not when the clip is made."""
    session.marks.append((index, where))


def _station_mark(session, turn, starts, first_clip, began):
    """The bookmark after a station reading: past every paragraph whose
    last clip finished. Which clip was playing comes from the device when
    it says (station /playing), else from the time since the first clip."""
    if not session.marks:
        return
    cut = turn.stopped or session.stopped()
    playing = getattr(turn, "playing", -1)
    if playing < first_clip:
        if began is None:
            return
        heard = time.monotonic() - began
        playing = first_clip + max(0, sum(1 for at, _c, _p in starts if at <= heard) - 1)
    reached = [where for index, where in session.marks if index < playing or (not cut and index <= playing)]
    if reached:
        session.mark(*reached[-1])


def _finish(session):
    global _session
    session.close()
    with _lock:
        if _session is session:
            _session = None


# ---------------------------------------------------------------------------
# Starting and stopping
# ---------------------------------------------------------------------------
def _station_turn():
    """The relay station turn this is being asked from, or None (the desk)."""
    try:
        from core import turnctx

        key = turnctx.current().station
        if not key:
            return None
        from web import station

        with station._lock:
            return next((t for t in station._turns.values() if t.device == key and not t.done_at), None)
    except Exception:
        return None


def read(query="", chapter="", from_start=False, back=0, whole_book=False):
    """Start reading. (ok, message)."""
    global _session
    if not _running:
        return False, "the reader is off - /reader on"
    found, why = _pick(query)
    if not found:
        return False, why
    try:
        book = epub.open_book(found["path"])
    except epub.BookError as e:
        return False, f"{_label(found)}: {e}"
    try:
        c, p = _start_at(book, chapter, from_start, back)
    except ValueError as e:
        return False, str(e)
    stop_reading(quiet=True)
    turn = _station_turn()
    where = getattr(turn, "room", "") if turn is not None else "desk"
    session = Session(book, c, p, bool(whole_book), where or "a station")
    with _lock:
        _session = session
    if turn is not None:
        session.turn = turn
        turn.after = lambda t: _station(session, t)
    else:
        threading.Thread(target=_desk, args=(session,), daemon=True, name="reader").start()
    _save_mark(book, c, p)
    at = book.chapters[c].title + (f", paragraph {p + 1}" if p else "")
    there = "here" if turn is None else f"on {session.where}"
    until = "to the end of the book" if whole_book else "to the end of the chapter"
    logbook.info("reader", "reading %s from %s, %s", book.title, at, there)
    return True, f"Reading {_label(found)} {there}, from {at}, {until}."


def stop_reading(quiet=False):
    """Stop what's being read. The message says where the bookmark is."""
    with _lock:
        session = _session
    if session is None:
        return "nothing is being read" if not quiet else ""
    session.stop.stop()
    if session.turn is not None and not session.started:
        _finish(session)                # its station turn hasn't got to it yet: nothing to wait for
    session.ended.wait(5)
    m = _mark_of(session.book.path)
    return f"Stopped {session.book.title}; the bookmark is {_where(m)}."


def reading():
    """(book title, chapter title, where) of what's being read, or None."""
    session = _session
    if session is None or session.stopped():
        return None
    ch = session.book.chapters[min(session.chapter, len(session.book.chapters) - 1)]
    return session.book.title, ch.title, session.where


# ---------------------------------------------------------------------------
# Her tools: starting and stopping only. She never sees the book.
# ---------------------------------------------------------------------------
def _books_tool(query=""):
    if query:
        found = [b for _s, b in find(query, 15)]
    else:
        found = library()
    if not found:
        return f"No books match \"{query}\"." if query else "The library folder has no .epub books."
    marks = _marks().get("books") or {}
    lines = [f"{_label(b)} ({_where(marks.get(b['path']))})" for b in found[:40]]
    more = f"\n...and {len(found) - 40} more; search with a few words." if len(found) > 40 else ""
    return f"{len(found)} book{'s' if len(found) != 1 else ''}:\n" + "\n".join(lines) + more


def _read_tool(book="", chapter="", from_start=False, back_paragraphs=0, whole_book=False):
    try:
        back = max(0, int(back_paragraphs or 0))
    except (TypeError, ValueError):
        back = 0
    ok, message = read(str(book or ""), str(chapter or ""), bool(from_start), back, bool(whole_book))
    if not ok:
        return f"Couldn't start reading: {message}"
    return message + " It's reading now. Leave it running; just say it's starting."


def _stop_tool():
    # Started in this same turn: a small model once started a book and stopped it straight
    # away, before a word was read. Stopping is for the user's next message.
    from core import turnctx
    if any(x.get("name") == "reader_read" for x in turnctx.current().exchanges):
        return "It's only just started. Leave it reading."
    return stop_reading()


def _register_tools():
    import tools

    off = lambda: "the book reader is off"  # noqa: E731
    tools.register_external(
        "reader_books",
        "List the books in the user's EPUB library (or the ones matching a few words), with where each "
        "is up to.",
        {"query": {"type": "string", "description": "Optional: words from a title or author."}},
        run=_books_tool, group="Book reader", available=running, why=off, looks=True,
    )
    tools.register_external(
        "reader_read",
        "Read one of the user's books aloud to them, from its bookmark. Use it when they ask you to read "
        "them a book or carry on with one. The reading runs on its own on the device they asked from; you "
        "don't see or summarize the text.",
        {"book": {"type": "string", "description": "Words from its title or author. Empty: the last book read."},
         "chapter": {"type": "string", "description": "Optional: a chapter to start at, like \"3\" or its title."},
         "from_start": {"type": "boolean", "description": "Start at the first chapter instead of the bookmark."},
         "back_paragraphs": {"type": "integer", "description": "Go back this many paragraphs from the bookmark."},
         "whole_book": {"type": "boolean", "description": "Keep going past the end of the chapter."}},
        run=_read_tool, group="Book reader", available=running, why=off,
    )
    tools.register_external(
        "reader_stop", "Stop reading the book aloud. The bookmark stays where it got to.", {},
        run=_stop_tool, group="Book reader", available=running, why=off,
    )


# ---------------------------------------------------------------------------
# Plugin interface
# ---------------------------------------------------------------------------
def available():
    root = settings()["library"]
    return bool(root) and os.path.isdir(root)


def why_unavailable():
    root = settings()["library"]
    if not root:
        return "set plugins.reader.library to the folder your .epub books are in"
    if not os.path.isdir(root):
        return f"the library folder isn't there: {root}"
    return ""


def running():
    return _running


def start(model=None):
    global _running
    if not available():
        return False, why_unavailable()
    books = library(refresh=True)
    _running = True
    logbook.info("reader", "on: %d books in %s", len(books), settings()["library"])
    return True, f"the book reader is on: {len(books)} book{'s' if len(books) != 1 else ''} in {settings()['library']}"


def stop():
    global _running
    stop_reading(quiet=True)
    _running = False
    return True, "the book reader is off"


def status():
    lines = [f"reader: {'on' if _running else 'off'}", f"  library   {settings()['library'] or '(not set)'}"]
    if _running:
        lines.append(f"  books     {len(library())}")
    now = reading()
    if now:
        lines.append(f"  reading   {now[0]}, {now[1]} ({now[2]})")
    marks = _marks().get("books") or {}
    recent = sorted(marks.values(), key=lambda m: -int(m.get("at", 0)) if isinstance(m, dict) else 0)[:5]
    for m in recent:
        if isinstance(m, dict):
            lines.append(f"  bookmark  {m.get('title', '?')}: {_where(m)}")
    return "\n".join(lines)


def prompt_line(private=True):
    if not private or not _running:
        return ""
    now = reading()
    line = ("You can read the user's books aloud (reader_read); the reading runs by itself and its text "
            "never reaches you.")
    if now:
        line += f" Being read now: {now[0]}, {now[1]}."
    return line + "\n"


def on_user_text(text):
    """Anything you say or type stops a book read at the desk. One read to a
    station is that station's to stop."""
    session = _session
    if session is not None and session.turn is None:
        session.stop.stop()


def command(text):
    text = str(text or "").strip()
    if not text or text in ("where", "status"):
        return status()
    verb, _, rest = text.partition(" ")
    verb, rest = verb.lower(), rest.strip()
    if verb == "stop":
        return stop_reading()
    if verb == "books":
        return _books_tool(rest)
    if verb in ("read", "play", "continue"):
        chapter, start, whole = "", False, False
        m = re.search(r"\s*\b(the )?whole( book)?$", rest, re.I)
        if m:
            whole, rest = True, rest[:m.start()].strip()
        m = re.search(r"\s*\bfrom the (start|beginning)$", rest, re.I)
        if m:
            start, rest = True, rest[:m.start()].strip()
        m = re.search(r"\s*\bchapter\s+(.+)$", rest, re.I)
        if m:
            chapter, rest = m.group(1).strip(), rest[:m.start()].strip()
        ok, message = read(rest, chapter, start, 0, whole)
        return message
    return "reader: /reader books [words], /reader read <book> [chapter N | from the start | whole], /reader stop"


_register_tools()
