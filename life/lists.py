"""Lists: shopping, to-do, and any other you name.

    "Add milk and eggs to the shopping list."     "What's on the list?"
    "Got the milk."     "Put call the dentist on my to-do list."

Kept in agent/lists.db. A paired phone opens them at /lists on the relay
station server (web/station.py), so the list is in your pocket at the
store, with boxes to tick.

An item is ticked off rather than deleted, so "what did I get?" still
works and an item ticked by mistake comes back; ticked items are cleared
after a day, or when you ask.
"""
import contextlib
import os
import re
import sqlite3
import threading
import time

import config

DB_FILE = os.path.join(config.BASE_DIR, "agent", "lists.db")
DONE_KEPT = 24 * 3600            # ticked items show this long, then go
MAX_ITEM = 200
MAX_ITEMS = 500

# What people call them -> the list's name
ALIASES = {
    "shopping": "shopping", "shopping list": "shopping", "grocery": "shopping", "groceries": "shopping",
    "grocery list": "shopping", "store": "shopping",
    "todo": "to-do", "to do": "to-do", "to-do": "to-do", "todo list": "to-do", "to do list": "to-do",
    "to-do list": "to-do", "tasks": "to-do", "chores": "to-do",
}

_lock = threading.RLock()
_changed = threading.Condition(_lock)
_version = [0]


def _connect():
    os.makedirs(os.path.dirname(DB_FILE), exist_ok=True)
    c = sqlite3.connect(DB_FILE, timeout=10)
    c.execute("""CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY, list TEXT NOT NULL, text TEXT NOT NULL, added REAL NOT NULL,
        done REAL, who TEXT NOT NULL DEFAULT '')""")
    c.execute("CREATE INDEX IF NOT EXISTS items_list ON items(list)")
    return c


@contextlib.contextmanager
def _db():
    """A connection for one job: committed (or rolled back) and closed after."""
    c = _connect()
    try:
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()


def name(text):
    """'Groceries' -> 'shopping', 'my to do list' -> 'to-do', 'Camping' -> 'camping'."""
    t = re.sub(r"[^a-z0-9 -]", "", str(text or "").lower()).strip()
    t = re.sub(r"^(my|the|our)\s+", "", t)
    if not t:
        return "shopping"
    if t in ALIASES:
        return ALIASES[t]
    t = re.sub(r"\s+list$", "", t).strip()
    return ALIASES.get(t, t)[:40] or "shopping"


def _clean(text):
    return re.sub(r"\s+", " ", str(text or "")).strip(" .,;")[:MAX_ITEM]


def _bump():
    with _changed:
        _version[0] += 1
        _changed.notify_all()


def version():
    return _version[0]


def wait(since, timeout=25):
    """Block until the lists change after version `since` (for the page)."""
    with _changed:
        _changed.wait_for(lambda: _version[0] != since, timeout=timeout)
        return _version[0]


def _tidy(c):
    c.execute("DELETE FROM items WHERE done IS NOT NULL AND done < ?", (time.time() - DONE_KEPT,))


def items(which, done=False):
    """[{id, text, done}] on a list: open ones, and ticked ones too with done=True."""
    with _lock, _db() as c:
        _tidy(c)
        rows = c.execute("SELECT id, text, done FROM items WHERE list = ? ORDER BY done IS NOT NULL, added",
                         (name(which),)).fetchall()
    return [{"id": i, "text": t, "done": bool(d)} for i, t, d in rows if done or not d]


def lists():
    """{list: open items} for every list with anything on it (shopping and to-do always)."""
    with _lock, _db() as c:
        _tidy(c)
        rows = c.execute("SELECT list, SUM(done IS NULL) FROM items GROUP BY list").fetchall()
    out = {"shopping": 0, "to-do": 0}
    out.update({k: int(n or 0) for k, n in rows})
    return out


def _same(a, b):
    a, b = a.lower(), b.lower()
    return a == b or a.rstrip("s") == b.rstrip("s")


def add(which, things, who=""):
    """Add items; one already open on the list isn't added twice. Returns
    (added, already there)."""
    which = name(which)
    added, there = [], []
    with _lock, _db() as c:
        _tidy(c)
        open_now = [t for (t,) in c.execute("SELECT text FROM items WHERE list = ? AND done IS NULL", (which,))]
        if len(open_now) + len(things) > MAX_ITEMS:
            raise ValueError(f"the {which} list is full ({MAX_ITEMS} items)")
        for thing in things:
            thing = _clean(thing)
            if not thing:
                continue
            if any(_same(thing, t) for t in open_now):
                there.append(thing)
                continue
            ticked = c.execute("SELECT id FROM items WHERE list = ? AND done IS NOT NULL AND lower(text) = lower(?)",
                               (which, thing)).fetchone()
            if ticked:                                 # got it last time, needed again
                c.execute("UPDATE items SET done = NULL, added = ? WHERE id = ?", (time.time(), ticked[0]))
            else:
                c.execute("INSERT INTO items (list, text, added, who) VALUES (?, ?, ?, ?)",
                          (which, thing, time.time(), str(who or "")[:40]))
            open_now.append(thing)
            added.append(thing)
    if added:
        _bump()
    return added, there


def _match(rows, words):
    """The row that best fits what was said: exact, then plural, then words."""
    w = _clean(words).lower()
    for i, t in rows:
        if _same(w, t):
            return i, t
    hits = [(i, t) for i, t in rows if w in t.lower() or t.lower() in w]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        raise ValueError(f"\"{words}\" could be " + " or ".join(f"\"{t}\"" for _, t in hits[:4]) + ". Ask which.")
    return None


def tick(which, things, undo=False):
    """Tick items off (or back on). Returns (changed, not found)."""
    which = name(which)
    done, missing = [], []
    with _lock, _db() as c:
        rows = c.execute("SELECT id, text FROM items WHERE list = ? AND done IS " + ("NOT NULL" if undo else "NULL"),
                         (which,)).fetchall()
        for thing in things:
            hit = _match(rows, thing)
            if not hit:
                missing.append(_clean(thing))
                continue
            c.execute("UPDATE items SET done = ? WHERE id = ?", (None if undo else time.time(), hit[0]))
            rows = [r for r in rows if r[0] != hit[0]]
            done.append(hit[1])
    if done:
        _bump()
    return done, missing


def remove(which, things):
    which = name(which)
    gone, missing = [], []
    with _lock, _db() as c:
        rows = c.execute("SELECT id, text FROM items WHERE list = ?", (which,)).fetchall()
        for thing in things:
            hit = _match(rows, thing)
            if not hit:
                missing.append(_clean(thing))
                continue
            c.execute("DELETE FROM items WHERE id = ?", (hit[0],))
            rows = [r for r in rows if r[0] != hit[0]]
            gone.append(hit[1])
    if gone:
        _bump()
    return gone, missing


def clear(which, ticked_only=True):
    which = name(which)
    with _lock, _db() as c:
        n = c.execute("DELETE FROM items WHERE list = ?" + (" AND done IS NOT NULL" if ticked_only else ""),
                      (which,)).rowcount
    if n:
        _bump()
    return n


def by_id(item_id, done):
    """The phone page ticking one box."""
    with _lock, _db() as c:
        n = c.execute("UPDATE items SET done = ? WHERE id = ?", (time.time() if done else None, int(item_id))).rowcount
    if n:
        _bump()
    return bool(n)


def describe(which=None):
    """The list (or every list) as text for her."""
    if which:
        which = name(which)
        rows = items(which, done=True)
        open_ = [r["text"] for r in rows if not r["done"]]
        ticked = [r["text"] for r in rows if r["done"]]
        out = f"The {which} list: " + ("; ".join(open_) if open_ else "nothing on it") + "."
        if ticked:
            out += " Ticked off today: " + "; ".join(ticked) + "."
        return out
    return "Lists: " + ", ".join(f"{k} ({n} item{'s' if n != 1 else ''})" for k, n in lists().items()) + "."
