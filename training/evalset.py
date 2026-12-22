"""The eval set: real moments from your own history, frozen, to score a
model, a patch or a setting against (training/evaluate.py, docs/eval.md).

    agent/eval/items.jsonl      the set, one item per line
    agent/eval/proposed.jsonl   found in the logs, waiting for you (the Eval page)
    agent/eval/results/         scorecards, one per run

Four kinds of item, each frozen when it's added so a score from March means
the same thing in June:

  tool      a turn of yours that called a tool and it worked: the request as
            the model saw it (thought_requests in mind/thoughtlog.py), the
            names of the tools it was offered, and the call it made first.
            Replayed, the call is read and scored, never run.
  recall    a question and the fact that answers it, scored against the
            retriever (mind/longterm.py), no chat model needed.
  gesture,  an example from the training set's held-back side (one in ten,
  habit     training/export.py held_back): never trained on, so a patch
            can't have learned the answer. The conversation, your version
            of the reply, and the one you corrected if there was one.

Where they come from: the "add to eval" button on a turn in the thought
viewer, /eval recall, and propose(), which looks through the logs for
good candidates and leaves them on the Eval page for you to add or drop.
Nothing goes in on its own: a bad item is a wrong answer key.
"""
import hashlib
import json
import os
import re
import threading
from datetime import datetime

import config
from core import logbook

FOLDER = os.path.join(config.AGENT_DIR, "eval")
ITEMS = os.path.join(FOLDER, "items.jsonl")
PROPOSED = os.path.join(FOLDER, "proposed.jsonl")
RESULTS = os.path.join(FOLDER, "results")

KINDS = ("tool", "recall", "gesture", "habit")
MAX_PROPOSED = 200          # waiting at once; the oldest go first
NOTE_CHARS = 140            # the line an item is listed under

_lock = threading.Lock()


class Bad(ValueError):
    """Why something can't be an item, in words for the page."""


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------
def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            rows = []
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict) and row.get("kind") in KINDS:
                    rows.append(row)
            return rows
    except FileNotFoundError:
        return []


def _write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def items(kind=None):
    with _lock:
        rows = _read(ITEMS)
    return [r for r in rows if kind is None or r["kind"] == kind]


def proposed():
    with _lock:
        rows = _read(PROPOSED)
    known = {r["id"] for r in items()}
    return [r for r in rows if r["id"] not in known]


def counts():
    out = {k: 0 for k in KINDS}
    for r in items():
        out[r["kind"]] += 1
    out["proposed"] = len(proposed())
    return out


def _note(text):
    text = " ".join(str(text or "").split())
    return text if len(text) <= NOTE_CHARS else text[:NOTE_CHARS - 3] + "..."


def _stamp():
    return datetime.now().isoformat(timespec="seconds")


def add(item):
    """Put an item in the set (from a proposal, or made here). False if it's
    already in."""
    if item.get("kind") not in KINDS or not item.get("id"):
        raise Bad("not an eval item")
    with _lock:
        rows = _read(ITEMS)
        if any(r["id"] == item["id"] for r in rows):
            return False
        rows.append(dict(item, added=_stamp()))
        _write(ITEMS, rows)
        waiting = [r for r in _read(PROPOSED) if r["id"] != item["id"]]
        _write(PROPOSED, waiting)
    logbook.info("eval", "added %s (%s)", item["id"], item["kind"])
    return True


def remove(item_id):
    with _lock:
        rows = _read(ITEMS)
        kept = [r for r in rows if r["id"] != item_id]
        if len(kept) == len(rows):
            return False
        _write(ITEMS, kept)
    logbook.info("eval", "removed %s", item_id)
    return True


def accept(item_id):
    """A proposal into the set."""
    with _lock:
        found = next((r for r in _read(PROPOSED) if r["id"] == item_id), None)
    if not found:
        return False
    return add(found)


def drop(item_id):
    """A proposal set aside: it isn't proposed again."""
    with _lock:
        rows = _read(PROPOSED)
        kept = [r for r in rows if r["id"] != item_id]
        if len(kept) == len(rows):
            return False
        _write(PROPOSED, kept)
        _dropped_add(item_id)
    return True


def _dropped_path():
    return os.path.join(FOLDER, "dropped.json")


def _dropped():
    try:
        with open(_dropped_path(), encoding="utf-8") as f:
            data = json.load(f)
        return set(data) if isinstance(data, list) else set()
    except (OSError, ValueError):
        return set()


def _dropped_add(item_id):
    done = _dropped() | {item_id}
    os.makedirs(FOLDER, exist_ok=True)
    tmp = _dropped_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sorted(done), f)
    os.replace(tmp, _dropped_path())


# ---------------------------------------------------------------------------
# Tool items, from a turn in the thought log
# ---------------------------------------------------------------------------
def _first_call(requests):
    """(the request that led to the turn's first tool call, that call) from a
    turn's stored requests, or (None, None). A later request carries the
    earlier one's messages, then the assistant's tool_calls, then the results."""
    asked = [r for r in requests or () if isinstance(r, dict) and r.get("messages")]
    for i, first in enumerate(asked):
        n = len(first["messages"])
        for later in asked[i + 1:]:
            msgs = later["messages"]
            if len(msgs) > n and msgs[:n] == first["messages"]:
                reply = msgs[n]
                calls = reply.get("tool_calls") if reply.get("role") == "assistant" else None
                if calls:
                    fn = calls[0].get("function") or {}
                    result = next((m.get("content") for m in msgs[n + 1:] if m.get("role") == "tool"), "")
                    return first, {"name": fn.get("name", ""), "args": _args(fn.get("arguments")),
                                   "result": str(result or "")}
                break
    return None, None


def _args(raw):
    if isinstance(raw, dict):
        return raw
    try:
        out = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return out if isinstance(out, dict) else {}


_FAILED = re.compile(r"^(error|failed|couldn't|could not|no such|not allowed|refused|denied)\b", re.IGNORECASE)


def tool_item(row_id):
    """A tool item from a turn in the thought log. Bad says why not."""
    from mind import thoughtlog

    row = thoughtlog.row(row_id)
    if not row:
        raise Bad("there's no such turn")
    if not row["tools"]:
        raise Bad("that turn didn't call a tool")
    if any(str(f).startswith("tool failed") for f in row["flags"]):
        raise Bad("a tool failed on that turn: not an example of the right call")
    first, call = _first_call(thoughtlog.requests_for(row_id))
    if not first:
        raise Bad(f"that turn's prompt wasn't kept (only the newest {thoughtlog.REQUESTS_KEPT} are, "
                  "and only from a server that reports tokens)")
    if not call["name"]:
        raise Bad("couldn't read the call it made")
    if _FAILED.match(call["result"].strip()):
        raise Bad("the call it made failed")
    names = first.get("tool_names") or []
    return {
        "id": f"tool-{row_id}",
        "kind": "tool",
        "from": f"turn {row_id}, {str(row['timestamp'])[:16].replace('T', ' ')}",
        "note": _note(row["user_text"]),
        "messages": first["messages"],
        "tool_names": names,              # [] on turns logged before names were kept: the called tool's group is offered
        "expected": {"name": call["name"], "args": call["args"]},
        "model": row.get("model") or first.get("model") or "",
    }


def add_turn(row_id):
    """The thought viewer's "add to eval". (True, message) or Bad."""
    item = tool_item(row_id)
    if not add(item):
        return False, "that turn is in the eval set already"
    return True, f"added: {item['expected']['name']} for \"{item['note']}\""


# ---------------------------------------------------------------------------
# Recall items
# ---------------------------------------------------------------------------
def _key(*parts):
    return hashlib.sha1("\x00".join(str(p) for p in parts).encode()).hexdigest()[:12]


def recall_item(query, fact):
    """A question and the stored fact that answers it."""
    from mind import longterm

    query, fact = " ".join(str(query or "").split()), " ".join(str(fact or "").split())
    if not query or not fact:
        raise Bad("give a question and the fact that answers it")
    facts = longterm.get_facts()
    match = fact if fact in facts else next((f for f in facts if fact.lower() in f.lower()), None)
    if not match:
        raise Bad(f"no remembered fact says {fact!r} (/memory lists them)")
    return {"id": f"recall-{_key(query, match)}", "kind": "recall", "from": "by hand",
            "note": _note(query), "query": query, "fact": match}


def _words(text):
    """The words that say something: three letters or more, and any number (an
    address, a port, a year)."""
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) >= 3 or w.isdigit()}


def _recall_from_turn(row, requests):
    """A recall proposal from a turn that called recall_facts: its question, and
    the fact in the result its answer used most."""
    from mind import longterm

    first, call = _first_call(requests)
    if not call or call["name"] != "recall_facts" or not str(call["args"].get("about") or "").strip():
        return None
    said = _words(row["answer"])
    best, overlap = None, 1
    for fact in longterm.get_facts():
        if fact in call["result"]:
            n = len(_words(fact) & said)
            if n > overlap:
                best, overlap = fact, n
    if not best:
        return None
    query = str(call["args"]["about"]).strip()
    return {"id": f"recall-{_key(query, best)}", "kind": "recall", "from": f"turn {row['id']}",
            "note": _note(query), "query": query, "fact": best}


# ---------------------------------------------------------------------------
# Gesture and habit items: the training set's held-back side
# ---------------------------------------------------------------------------
def example_item(example):
    """An item from an approved example that training holds back (never trained on)."""
    from training import export

    if not export.held_back(example.get("id")):
        raise Bad("that example is on the training side: a patch may have learned it")
    if example.get("approved") is not True:
        raise Bad("only approved examples")
    conv = export.conversation(example)
    if not conv:
        raise Bad("that example can't be replayed")
    original = str(example.get("original") or "").strip()
    reply = conv["messages"][-1]["content"]
    if original == reply:
        original = ""
    kind = "gesture" if example.get("kind") == "gesture" else "habit"
    if kind == "habit" and not original:
        # scored by whether a new reply is closer to your version than to the one you
        # corrected: without the corrected one there's nothing to be closer than
        raise Bad("a habit item needs the reply you corrected (a /fix)")
    return {
        "id": f"{example.get('kind', 'habit')}-{example.get('id')}",
        "kind": kind,
        "from": f"example {example.get('id')}",
        "note": _note(next((m["content"] for m in reversed(conv["messages"][:-1]) if m["role"] == "user"), "")),
        "messages": conv["messages"][:-1],
        "tools": conv.get("tools") or [],
        "reply": reply,
        "original": original,
    }


# ---------------------------------------------------------------------------
# Proposals: good candidates from the logs, for you to add or drop
# ---------------------------------------------------------------------------
def propose(limit_turns=300):
    """Look through the thought log and the training examples for candidates
    not in the set, not dropped and not already waiting. Returns how many are new."""
    from mind import thoughtlog
    from training import dataset

    have = {r["id"] for r in items()} | _dropped()
    with _lock:
        waiting = _read(PROPOSED)
    seen = have | {r["id"] for r in waiting}
    found = []

    for row in thoughtlog.rows(limit=limit_turns):
        if not row["tools"] or not thoughtlog.his_turn(row):
            continue
        if any(str(f).startswith(("tool failed", "low confidence", "ungrounded")) for f in row["flags"]):
            continue
        requests = thoughtlog.requests_for(row["id"])
        if not requests:
            continue
        if "recall_facts" in row["tools"]:
            item = _recall_from_turn(row, requests)
            if item and item["id"] not in seen:
                found.append(item)
                seen.add(item["id"])
        try:
            item = tool_item(row["id"])
        except Bad:
            continue
        if item["id"] not in seen:
            found.append(item)
            seen.add(item["id"])

    for ex in dataset.examples():
        try:
            item = example_item(ex)
        except Bad:
            continue
        if item["id"] not in seen:
            found.append(item)
            seen.add(item["id"])

    if found:
        with _lock:
            rows = (_read(PROPOSED) + found)[-MAX_PROPOSED:]
            _write(PROPOSED, rows)
        logbook.info("eval", "%d new candidates proposed", len(found))
    return len(found)
