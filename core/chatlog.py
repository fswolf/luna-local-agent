"""The owner's conversation as a list of messages with stable ids, for
devices that show it (relay stations' chat sync: GET /chat, /chat/events in
web/station.py).

It follows the PC's conversation view (ui/messages.py calls the hooks
below): the person's lines and the agent's replies, in the order they
start; system and tool lines are left out. History loaded at start-up is
in it too, so a phone opening the chat sees the conversation so far.

    message   {"id": int, "role": "user" | "assistant", "text", "source",
               "at": ISO time, "turn": a station turn id or absent,
               "partial": true while a reply is still being written}

Ids are integers that only go up, in the order messages start. A reply's
text never carries the model's thinking (<think>...</think>), the same cut
as the portrait stream (web/portrait_serve._spoken).

Events to subscribers (one queue each):
    {"t": "message", ..., "done": bool}   a message: done false is a reply
                                          starting (empty), done true its
                                          final text, or a finished line
    {"t": "delta", "id", "text"}          the new piece of a reply being written
    {"t": "gone", "id"}                   a reply that ended empty, removed
    {"t": "clear"}                        /clear: start over
"""
import contextlib
import contextvars
import datetime
import queue
import threading

KEEP = 2000                 # messages kept; older ones drop off the front

_lock = threading.Lock()
_log = []                   # message dicts, oldest first
_next = {"id": 1}
# the reply being written: its raw text, how much was sent, and whether its text was
# swapped partway (the pieces sent don't add up to it any more)
_open = {"id": None, "raw": "", "sent": 0, "swapped": False}
_subs = set()
_tag = contextvars.ContextVar("chatlog_tag", default=None)
_active = {"tag": None}


@contextlib.contextmanager
def tagged(source, turn=None, prefix=""):
    """Messages added inside come from source (a station's room, "discord"),
    with that station turn's id; prefix is what the PC view puts before the
    person's line ("[kitchen] "), left out here."""
    tag = {"source": source, "turn": turn, "prefix": prefix}
    token = _tag.set(tag)
    # also held here: turns run one at a time, and a reply can be written from
    # another thread (contextvars don't follow a new thread)
    before, _active["tag"] = _active["tag"], tag
    try:
        yield
    finally:
        _tag.reset(token)
        _active["tag"] = before


def _role(speaker):
    import config

    if speaker == "user":
        return "user"
    if speaker == str(getattr(config, "AGENT_NAME", "") or "").lower():
        return "assistant"
    return None


def _visible(raw):
    from web.portrait_serve import _spoken

    return _spoken(raw)


def _new(role, text):
    tag = _tag.get() or _active["tag"] or {}
    if role == "user" and tag.get("prefix") and text.startswith(tag["prefix"]):
        text = text[len(tag["prefix"]):]
    msg = {"id": _next["id"], "role": role, "text": text, "source": tag.get("source") or "pc",
           "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
    if tag.get("turn"):
        msg["turn"] = tag["turn"]
    _next["id"] += 1
    _log.append(msg)
    del _log[:-KEEP]
    return msg


def _send(event):
    for q in list(_subs):
        try:
            q.put_nowait(event)
        except queue.Full:
            pass


# -- hooks, from ui/messages.py ----------------------------------------------
def added(speaker, text):
    role = _role(speaker)
    if role is None:
        return
    with _lock:
        msg = _new(role, _visible(str(text)) if role == "assistant" else str(text))
        event = dict(msg, t="message", done=True)
    _send(event)


def began(speaker):
    role = _role(speaker)
    if role is None:
        return
    with _lock:
        msg = _new(role, "")
        msg["partial"] = True
        _open.update(id=msg["id"], raw="", sent=0, swapped=False)
        event = dict(msg, t="message", done=False)
    _send(event)


def extended(text):
    with _lock:
        if _open["id"] is None:
            return
        _open["raw"] += str(text)
        shown = _visible(_open["raw"])
        piece = shown[_open["sent"]:]
        if not piece:
            return
        _open["sent"] = len(shown)
        msg = _find(_open["id"])
        if msg is not None:
            msg["text"] = shown
        if _open["swapped"]:
            return
        event = {"t": "delta", "id": _open["id"], "text": piece}
    _send(event)


def replaced(text):
    """The open reply's text, taken over: its final, cleaned text, or partway,
    a reply written in place of the first (llm/second_look.py). A device can
    only add pieces to what it has, so it gets the whole text with the
    closing event and no more pieces before that."""
    with _lock:
        if _open["id"] is None:
            return
        _open["raw"] = str(text)
        msg = _find(_open["id"])
        if msg is not None:
            msg["text"] = _visible(_open["raw"])
        _open.update(sent=len(_visible(_open["raw"])), swapped=True)


def ended():
    with _lock:
        mid = _open["id"]
        _open.update(id=None, raw="", sent=0, swapped=False)
        if mid is None:
            return
        msg = _find(mid)
        if msg is None:
            return
        msg.pop("partial", None)
        if not msg["text"].strip():
            _log.remove(msg)
            event = {"t": "gone", "id": mid}
        else:
            event = dict(msg, t="message", done=True)
    _send(event)


def cleared():
    with _lock:
        _log.clear()
        _open.update(id=None, raw="", sent=0, swapped=False)
    _send({"t": "clear"})


def _find(mid):
    for msg in reversed(_log):
        if msg["id"] == mid:
            return msg
    return None


# -- reading ------------------------------------------------------------------
def messages(before=None, after=None, limit=50):
    """Up to limit messages, oldest first: the newest ones, those before an
    id (paging back) or those after one (catching up). A reply still being
    written comes with what's there so far and "partial": true."""
    limit = max(1, min(int(limit or 50), 500))
    with _lock:
        out = [dict(m) for m in _log]
    if after is not None:
        return [m for m in out if m["id"] > after][:limit]
    if before is not None:
        out = [m for m in out if m["id"] < before]
    return out[-limit:]


def subscribe():
    q = queue.Queue(maxsize=5000)
    with _lock:
        _subs.add(q)
    return q


def unsubscribe(q):
    with _lock:
        _subs.discard(q)
