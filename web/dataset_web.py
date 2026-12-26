"""The examples page: look through what her patches will learn from.

    http://127.0.0.1:8792/examples/      (or /examples in the terminal)

Every example kept with /good or /fix (and, later, the gesture-tagged
ones), newest first: your message, her reply, your version if you fixed
it. The Projects page's Collect examples adds its own here too, waiting
(training/fixes.py). Approve, mark bad (a reply not to give: KTO learns from it, like a
thumbs down), drop (kept, but never trained on either way), edit the reply,
or delete
it for good. The prompt she was answering is there too, folded away.

Served by livefeed, so localhost only and Host/Origin checked; a change
also needs this run's key, which only this page carries (as on the
settings page).
"""
import json
import os
import secrets

from core import logbook

NAME = "examples"
KEY = secrets.token_urlsafe(24)       # this run's; the page re-reads it after a restart


def _row(r):
    from llm.prompts import split_live
    from training import dataset

    msgs = r.get("messages") or []
    said = next((m["content"] for m in reversed(msgs) if m.get("role") == "user"), "")
    # With llm.stable_prompt the message she answered starts with the turn's
    # note (the time, her mood, the memories picked for it): "said" is your
    # words, and the note is shown with the prompt, folded away, where it
    # belongs. The example itself keeps both - it's what she saw.
    note, said = split_live(said)
    system = next((m["content"] for m in msgs if m.get("role") == "system"), "")
    return {"id": r.get("id"), "when": r.get("when"), "kind": r.get("kind"), "source": r.get("source"),
            "model": r.get("model"), "approved": r.get("approved"), "state": dataset.state(r),
            "said": said, "reply": r.get("reply"),
            "original": r.get("original"), "followed": bool(r.get("followed")),
            "note": r.get("note"), "fix": r.get("fix"),
            "context": [m for m in msgs if m.get("role") != "system"][:-1],
            "steps": _steps(r.get("rounds")),
            "system": f"{system}\n\n{note}" if note else system,
            "copied": _copied(r.get("reply"), msgs, said, key=r.get("id"))}


_copies = {}        # (id, reply) -> measure: the page asks for every example each time it loads


def _copied(reply, msgs, said, key=None):
    """How much the reply copies her replies before it in the conversation she
    saw (mind/selfcopy.py), when it's copying rather than a habit; else None.
    A reply that copies herself teaches the copying: worth a look before it's
    approved."""
    from mind import selfcopy

    if key is not None and (key, reply) in _copies:
        return _copies[(key, reply)]
    past = [m["content"] for m in msgs if m.get("role") == "assistant" and isinstance(m.get("content"), str)]
    m = selfcopy.measure(reply, past, said)
    out = m if m["run"] >= selfcopy.COPIED else None
    if key is not None:
        if len(_copies) > 5000:
            _copies.clear()
        _copies[(key, reply)] = out
    return out


def _steps(rounds):
    """A tool turn's calls and results as lines to read: what she called, what came back."""
    out = []
    for m in rounds or ():
        if m.get("role") == "assistant":
            if m.get("content"):
                out.append(f"Luna: {m['content']}")
            for c in m.get("tool_calls") or ():
                f = c.get("function") or {}
                out.append(f"called {f.get('name', '?')}({f.get('arguments') or ''})")
        elif m.get("role") == "tool":
            text = str(m.get("content") or "")
            out.append(f"{m.get('name') or 'tool'} said: {text if len(text) <= 1500 else text[:1500] + ' ...'}")
    return out


def handle(method, sub, body):
    """(status, content type, body) for /examples/<sub>."""
    from training import dataset

    sub = sub or "/"

    if method == "GET" and sub == "/":
        return 200, "text/html; charset=utf-8", PAGE.replace("__KEY__", KEY)

    if method == "GET" and sub == "/api":
        rows = [_row(r) for r in reversed(dataset.examples())]
        return 200, "application/json", json.dumps({"examples": rows, "counts": dataset.counts()})

    if method == "POST" and sub == "/api":
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict) or not secrets.compare_digest(str(data.get("key", "")), KEY):
            return 403, "application/json", json.dumps({"ok": False, "message": "this page is out of date - reload it"})

        action, ex = data.get("action"), str(data.get("example", ""))
        try:
            if action == "approve":
                ok = dataset.approve(ex)
            elif action == "bad":
                ok = dataset.mark_bad(ex)
            elif action == "drop":
                ok = dataset.drop(ex)
            elif action == "edit":
                ok = dataset.update(ex, reply=str(data.get("reply", "")))
            elif action == "kind":
                ok = dataset.update(ex, kind=str(data.get("kind", "")))
            elif action == "delete":
                ok = dataset.remove(ex)
            else:
                return 400, "application/json", json.dumps({"ok": False, "message": "unknown action"})
        except ValueError as e:
            return 400, "application/json", json.dumps({"ok": False, "message": str(e)})

        if ok:
            logbook.info("dataset", "web: %s %s", action, ex)
        row = next((r for r in dataset.examples() if r.get("id") == ex), None) if ok else None
        return (200 if ok else 404), "application/json", json.dumps(
            {"ok": ok, "message": "done" if ok else "no such example", "counts": dataset.counts(),
             **({"example": _row(row)} if row else {})})

    return 404, "text/plain; charset=utf-8", "not found"


def register():
    from web import livefeed

    livefeed.add_page(NAME, "examples", lambda method, sub, body: handle(method, sub, body))


def url():
    from web import livefeed

    return livefeed.url() + "/examples/"


def _web_page(name):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), encoding="utf-8") as f:
        return f.read()


PAGE = _web_page("dataset.html")   # the page itself: web/dataset.html
