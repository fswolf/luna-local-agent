"""The Eval page: the eval set, what's proposed for it, and the runs.

    http://127.0.0.1:8792/eval/      (or /eval in the terminal)

Three tabs: the set (each item, what counts as right, Remove), proposed
(candidates found in the logs: Add or Drop) and runs (each scorecard, the
last two compared, and Run to score whatever the model server has loaded
now). training/evalset.py keeps the set, training/evaluate.py scores it.

Served by livefeed, so localhost only and Host/Origin checked; a change
also needs this run's key, which only this page carries.
"""
import json
import os
import secrets
import threading

from core import logbook

NAME = "eval"
KEY = secrets.token_urlsafe(24)
RUNS_SHOWN = 20
_last = {"message": ""}          # how the last run from this page ended, for the page to show


def _detail(item):
    """What counts as right for an item, in a line."""
    if item["kind"] == "tool":
        e = item["expected"]
        return f"{e['name']}({json.dumps(e['args'], ensure_ascii=False)[:200]})"
    if item["kind"] == "recall":
        return item["fact"]
    if item["kind"] == "gesture":
        from training.evaluate import _gestures

        return "gestures: " + (", ".join(sorted(_gestures(item["reply"]))) or "none")
    return item["reply"][:200]


def _slim(item):
    return {"id": item["id"], "kind": item["kind"], "from": item.get("from", ""), "note": item.get("note", ""),
            "detail": _detail(item), "was": item.get("original", "")[:200] if item["kind"] == "habit" else ""}


def state():
    from training import evalset, evaluate

    runs = evaluate.cards()
    shown = [{"name": os.path.basename(p), "when": c["when"][:16].replace("T", " "), "label": c["label"],
              "model": c["model"], "line": evaluate.line(c), "seconds": c.get("seconds", 0)}
             for p, c in reversed(runs[-RUNS_SHOWN:])]
    compare = None
    if len(runs) >= 2:
        d = evaluate.compare(runs[-2][1], runs[-1][1])
        compare = {"text": evaluate.describe_compare(runs[-2][1], runs[-1][1]), "worse": d["worse"][:30]}
    return {"items": [_slim(i) for i in evalset.items()], "proposed": [_slim(i) for i in evalset.proposed()],
            "counts": evalset.counts(), "runs": shown, "compare": compare,
            "progress": evaluate.progress(), "last": _last["message"]}


def _run(label):
    from training import evaluate

    if evaluate.progress()["running"]:
        return False, "a run is already going"
    if not evaluate._plan():
        return False, "the set is empty: add items first"

    def go():
        try:
            _path, card = evaluate.run(label)
            _last["message"] = f"done: {evaluate.line(card)}"
        except Exception as e:
            _last["message"] = f"the run stopped: {e}"
            logbook.warn("eval", "run from the page failed: %s", e)

    _last["message"] = ""
    threading.Thread(target=go, daemon=True, name="eval-run").start()
    return True, "running: the page follows it"


def handle(method, sub, body):
    """(status, content type, body) for /eval/<sub>."""
    from training import evalset

    sub = sub or "/"
    if method == "GET" and sub == "/":
        return 200, "text/html; charset=utf-8", PAGE.replace("__KEY__", KEY)
    if method == "GET" and sub == "/api":
        return 200, "application/json", json.dumps(state())
    if method == "POST" and sub == "/api":
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict) or not secrets.compare_digest(str(data.get("key", "")), KEY):
            return 403, "application/json", json.dumps({"ok": False, "message": "this page is out of date - reload it"})
        action, item = data.get("action"), str(data.get("id", ""))
        try:
            if action == "add":
                ok, said = evalset.accept(item), "added"
            elif action == "drop":
                ok, said = evalset.drop(item), "dropped: it won't be proposed again"
            elif action == "remove":
                ok, said = evalset.remove(item), "removed from the set"
            elif action == "propose":
                n = evalset.propose()
                ok, said = True, f"{n} new candidate{'s' if n != 1 else ''}"
            elif action == "run":
                ok, said = _run(str(data.get("label", ""))[:60])
            else:
                return 400, "application/json", json.dumps({"ok": False, "message": "unknown action"})
        except evalset.Bad as e:
            ok, said = False, str(e)
        if not ok and said in ("added", "dropped: it won't be proposed again", "removed from the set"):
            said = "no such item"
        return 200, "application/json", json.dumps({"ok": ok, "message": said, **state()})
    return 404, "text/plain; charset=utf-8", "not found"


def register():
    from web import livefeed

    livefeed.add_page(NAME, "eval", lambda method, sub, body: handle(method, sub, body))


def url():
    from web import livefeed

    return livefeed.url() + "/eval/"


def _web_page(name):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), encoding="utf-8") as f:
        return f.read()


PAGE = _web_page("eval.html")   # the page itself: web/eval.html
