"""Her book.

Hers to take from her nightstand when she feels like reading (life/nightstand.py),
or yours to give her with /read: she brings up an open book (the portrait gets a
"prop" event and plays book_open_pickup; the book is
portrait/props/book_open.glb). Every minute or so she turns a page
(book_read_turn) or looks up at you over it (book_read_lookup). The moment you
talk or type to her, or presence sees you come back after being away, she looks
up and puts the book down. Her own work in the background doesn't make her: only
someone talking to her does. Walking off puts it down too.

What's in it is life/storybook.py: once she's had it open for a quiet moment she
reads the next chapter, one each time she takes it, and writes a note on it.
That note is what she knows of it when you talk (describe).

Switched off (portrait/nightstand.json): there's no book on the nightstand.
"""
import random
import threading
import time

import config
from core import logbook

PAGE_EVERY = (35, 80)         # seconds between page turns and glances
LOOKUP_SHARE = 0.3            # of those, how many are a look up at you
READ_AFTER = 30               # seconds of quiet with it open before she reads the chapter
PUT_DOWN_AFTER = 2.6          # seconds: she looks up, then the book goes down

# in_turn: she took it while talking to you, and that turn isn't you interrupting her.
# read: the chapter she's read since she took it; busy: she's in the middle of it
_state = {"on": False, "since": 0.0, "next": 0.0, "in_turn": False, "away": False, "ended": None, "back": False,
          "read": None, "busy": False, "thread": None}

RECENT = 15 * 60              # seconds she still remembers she was reading
_lock = threading.Lock()


def enabled():
    from life import nightstand

    return nightstand.enabled("book")


def holding():
    return _state["on"]


def _idle():
    """Seconds since anyone talked to her (her own work in the background doesn't count)."""
    try:
        from mind import reflect

        return reflect.quiet_seconds()
    except Exception:
        return 0.0


def _present():
    """True / False from presence, or None when presence isn't running."""
    try:
        from senses import presence

        return presence.present() if presence.running() else None
    except Exception:
        return None


def _watching():
    try:
        from web import livefeed

        return livefeed.watching()
    except Exception:
        return False


def _busy():
    try:
        from core import assistant

        return assistant.busy()
    except Exception:
        return False


def _walked_away():
    try:
        from mind import mood

        return bool(mood.away())
    except Exception:
        return False


def _not_now():
    """Her mood says no: lewd (aroused), a grudge, or she's walked away."""
    try:
        from mind import mood

        return mood.away() or mood.lewd() or mood._row_of(mood.label()) == "grudge"
    except Exception:
        return False


def _emit(kind, /, **data):
    try:
        from web import livefeed

        livefeed.emit(kind, **data)
    except Exception:
        pass


def begin(now=None):
    """Bring up the book. False if she's already reading."""
    now = time.monotonic() if now is None else now
    with _lock:
        if _state["on"]:
            return False
        _state.update(on=True, since=now, read=None, in_turn=_busy(), next=now + random.uniform(*PAGE_EVERY),
                      away=_present() is False)
    _emit("prop", name="book_open", on=True)
    logbook.info("reading", "book picked up")
    return True


def finish(look_up=True):
    """Put the book down: a look up first (she noticed you), then down."""
    with _lock:
        if not _state["on"]:
            return False
        _state["on"] = False
        _state["ended"], _state["back"] = time.monotonic(), look_up
    if look_up:
        _emit("gesture", name="book_read_lookup", src="reading")
        # (unless she's picked it up again meanwhile: /read straight after)
        threading.Timer(PUT_DOWN_AFTER, lambda: _state["on"] or _emit("prop", name="book_open", on=False)).start()
    else:
        _emit("prop", name="book_open", on=False)
    logbook.info("reading", "book put down")
    return True


def page(lookup=None):
    """One page turn, or a glance up at you (lookup=True)."""
    if not _state["on"]:
        return False
    if lookup is None:
        lookup = random.random() < LOOKUP_SHARE
    _emit("gesture", name="book_read_lookup" if lookup else "book_read_turn", src="reading")
    return True


def describe(now=None):
    """A line for her prompt (mind/situation.py): what she's reading, or was, or "". Her own
    note on the chapter, never the chapter; before she's read it, only that she's opened it."""
    from life import storybook

    now = time.monotonic() if now is None else now
    if not _state["on"] and (_state["ended"] is None or now - _state["ended"] >= RECENT):
        return ""
    book, had = f"{storybook.TITLE}, a story by {storybook.AUTHOR}", storybook.notes()
    read, coming = _state["read"], storybook.coming()
    # what's in her note is what she knows of it; said last, since it's what a long line would lose
    if read:
        said = f"You've read {storybook.name(read)}."
    elif coming:
        said = f"You'd only just opened {storybook.name(coming)}, and haven't read it yet."
        read = storybook.chapter(coming["n"] - 1)
        said += f" The one before it was {storybook.name(read)}." if read and read["n"] in had else ""
    else:
        said = ""
    note = had[read["n"]][1] if read and read["n"] in had else ""
    note = f' Your own note on {"it" if _state["read"] else "that one"}: "{note}"' if note else ""
    if _state["on"]:
        mins = int((now - _state["since"]) // 60)
        long = f"for {mins} minutes" if mins >= 2 else "for a moment"
        return (f"In your hands: a book you've had open {long}, {book}. Someone just spoke to you, so you're looking up from "
                f"it and putting it down - mention it only if it fits. {said}{note}").strip()
    why = f"when {config.USER} came back" if _state.get("back") else "a little while ago"
    return f"A few minutes ago you were reading {book}; you put it down {why}. {said}{note}".strip()


def tick(now=None):
    """One look around; the loop calls this every few seconds."""
    now = time.monotonic() if now is None else now
    if not _state["on"]:
        return
    if _state["in_turn"]:
        if _busy():
            return
        _state.update(in_turn=False, since=now)               # that turn is over: from here, talking to her is
    here = _present()
    back = _idle() < now - _state["since"]                    # someone has talked to her since she started
    if here and _state["away"]:
        back = True                                           # presence: you walked back in
    _state["away"] = _state["away"] or here is False
    from life import nightstand

    if back or _walked_away() or nightstand.switched_off("book"):
        finish(look_up=back)
        nightstand.changed()
    elif now >= _state["next"] and not _busy():
        page()
        _state["next"] = now + random.uniform(*PAGE_EVERY)
    if (_state["on"] and not _state["read"] and not _state["busy"] and now - _state["since"] >= READ_AFTER
            and _idle() >= READ_AFTER and not _busy() and not _resting()):
        _state["busy"] = True
        threading.Thread(target=_chapter, daemon=True, name="chapter").start()


def _resting():
    """The model couldn't be reached for the last chapter: not again for a while."""
    from mind import reflect

    return reflect._resting("book")


def _chapter():
    """The next chapter, in the background (life/storybook.py). Yours to interrupt: it's
    tried again when it's quiet."""
    from life import storybook
    from mind import reflect

    try:
        read = storybook.read_next()
        if read:
            _state["read"] = read
            import ui

            ui.add_message("system", f"{config.AGENT_NAME} read {read['label']} of {storybook.TITLE} (/read notes)")
    except reflect.Interrupted:
        pass
    except Exception:
        logbook.exception("reading", "the chapter failed")
    finally:
        _state["busy"] = False


def _loop():
    while True:
        try:
            tick()
        except Exception as e:
            logbook.warn("reading", "tick failed: %s", e)
        time.sleep(2 if _state["on"] else 10)        # reading: notice you quickly, before her reply's gestures


def start():
    if _state["thread"] is None:
        # a restart forgets a book in progress: an open portrait puts it away
        _emit("prop", name="book_open", on=False)
        _state["thread"] = threading.Thread(target=_loop, daemon=True, name="reading")
        _state["thread"].start()
