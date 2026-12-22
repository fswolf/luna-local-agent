"""Scoring a model against the eval set (training/evalset.py, docs/eval.md).

    /eval run [label]                     in the app (the full tool list is there)
    python3 -m training.evaluate run [--label 21B-q4] [--only tool,recall]
    python3 -m training.evaluate compare [older.json newer.json]

Every item is replayed against whatever the model server has loaded now (a
new model, a patch at some strength, a setting changed), at temperature 0
with a fixed seed so two runs differ only by what changed. Scores, 0 to 1:

  tool      1: the first call names the right tool with the same values for
            every argument it had then (extra ones don't count against it).
            0.5: the right tool, other values. 0: another tool, or none.
            Nothing is run: the call is read and scored.
  routing   the same tool items, no chat model: would tool routing offer the
            right tool for that message, on its own (tools/routing.py
            groups_for)? 1 or 0. Skipped when routing is off or there's no
            embedding server.
  recall    the retriever picks a set of facts, not a ranked list: the fact
            picked with room for only 3 is 1, with room for 10 (what
            recall_facts shows) 0.5, not picked 0. No chat model either.
            With 10 facts or fewer every one is sent, so it's skipped.
  gesture   which gestures the reply has, against your version: both with
            none is 1, otherwise the overlap (F1) of the two sets. Where in
            the reply they go isn't scored yet.
  habit     a softer score: is the new reply closer in meaning to your
            version than to the one you corrected (the embedding model)? 1 or 0.

An item that can't be scored now (its tool isn't available here, the fact was
forgotten, a server is down) is skipped and counted as skipped, never as a 0.

A scorecard is saved per run in agent/eval/results/: each kind's mean, and
every item's score and what it did, so compare can list exactly which items
got worse.
"""
import argparse
import json
import os
import re
import sys
import threading
import time
from datetime import datetime

import config
from core import logbook
from training import evalset

SEED = 1234
NARROW, WIDE = 3, 10      # recall: picked with room for 3 facts, or for 10 (recall_facts' own limit)
REPLY_TOKENS = 700         # room for the reply or the call, after the thinking budget
TIMEOUT = 300

_running = threading.Lock()
_progress = {"done": 0, "total": 0, "label": ""}


# ---------------------------------------------------------------------------
# The model
# ---------------------------------------------------------------------------
def _ask(messages, tool_specs=None):
    """The model's message for these messages, as a real turn's first round would
    get it (the same thinking budget), at temperature 0."""
    import requests

    from core import lmstudio

    body = {"model": lmstudio.model or getattr(config, "MODEL", ""), "messages": messages,
            "temperature": 0, "seed": SEED}
    if tool_specs:
        body["tools"] = tool_specs
    body = lmstudio.chore(body, max_tokens=REPLY_TOKENS, think=int(getattr(config, "ADAPTIVE_FIRST_BUDGET", 1024)))
    body["temperature"] = 0
    r = requests.post(config.LM_URL, headers=config.LLM_HEADERS, json=body, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()["choices"][0]["message"], body


def model_name():
    """What the server says it has loaded, else the configured name."""
    from core import lmstudio

    try:
        import requests

        base = config.LM_URL.rsplit("/chat/", 1)[0]
        r = requests.get(base + "/models", headers=config.LLM_HEADERS, timeout=5)
        r.raise_for_status()
        data = r.json().get("data") or []
        if data:
            return str(data[0].get("id") or "")
    except Exception:
        pass
    return lmstudio.model or getattr(config, "MODEL", "") or "unknown"


def _visible(text):
    return re.sub(r"<think>.*?(</think>|$)", "", str(text or ""), flags=re.IGNORECASE | re.DOTALL).strip()


# ---------------------------------------------------------------------------
# Scorers: (score or None for skipped, what it did, why skipped)
# ---------------------------------------------------------------------------
def _same(a, b):
    """Two argument values the same: true and "true" are, 5 and "5.0" are,
    "Office Light" and "office light" are."""
    if not isinstance(a, bool) and not isinstance(b, bool):
        try:
            return abs(float(a) - float(b)) < 1e-9
        except (TypeError, ValueError):
            pass
    norm = lambda v: " ".join(str(v).split()).casefold()
    return norm(a) == norm(b)


def _offered(item):
    """The tool definitions to offer: the ones the turn was offered, else (a turn
    logged before the names were kept) the called tool's group."""
    import tools

    names = item.get("tool_names") or []
    if not names:
        group = tools.group_of(item["expected"]["name"])
        names = [n for n in tools.names() if tools.group_of(n) == group]
    return tools.specs(only=names)


def score_tool(item):
    from llm.streaming import _calls_from_text

    want = item["expected"]
    specs = _offered(item)
    if not any((s.get("function") or {}).get("name") == want["name"] for s in specs):
        return None, "", f"{want['name']} isn't available here"
    message, body = _ask(item["messages"], specs)
    calls = message.get("tool_calls") or _calls_from_text(message.get("content") or "", body)
    if not calls:
        return 0.0, "no tool call: " + _visible(message.get("content"))[:120], ""
    fn = calls[0].get("function") or {}
    name, args = fn.get("name", ""), evalset._args(fn.get("arguments"))
    got = f"{name}({json.dumps(args, ensure_ascii=False)[:160]})"
    if name != want["name"]:
        return 0.0, got, ""
    ok = all(k in args and _same(args[k], v) for k, v in want["args"].items())
    return (1.0 if ok else 0.5), got, ""


def _user_text(messages):
    for m in reversed(messages or ()):
        if m.get("role") == "user" and isinstance(m.get("content"), str):
            return m["content"]
    return ""


def score_routing(item):
    import tools

    groups = tools.routed_groups(_user_text(item["messages"]))
    if groups is None:
        return None, "", "routing is off, or no embedding server"
    group = tools.group_of(item["expected"]["name"])
    return (1.0 if group in groups else 0.0), "sent: " + ", ".join(sorted(groups)), ""


def score_recall(item):
    from mind import longterm

    facts = longterm.get_facts()
    if item["fact"] not in facts:
        return None, "", "that fact isn't remembered any more"
    if len(facts) <= WIDE:
        return None, "", f"only {len(facts)} facts: every one is sent, nothing to pick"
    # the retriever picks a set at a limit, not a ranked list: picked with room for
    # only 3 is a 1, picked with room for 10 (what recall_facts shows) is a half
    if item["fact"] in longterm._relevant(item["query"], limit=NARROW):
        return 1.0, f"picked in {NARROW}", ""
    if item["fact"] in longterm._relevant(item["query"], limit=WIDE):
        return 0.5, f"picked in {WIDE}", ""
    return 0.0, f"not picked in {WIDE}", ""


def _gestures(text):
    from life import gestures

    return {m.group(1).lower() for m in gestures._tag().finditer(text or "")}


def score_gesture(item):
    message, _body = _ask(item["messages"], item.get("tools") or None)
    reply = _visible(message.get("content"))
    want, got = _gestures(item["reply"]), _gestures(reply)
    shown = ", ".join(sorted(got)) or "none"
    if not want:
        return (1.0 if not got else 0.0), shown, ""
    if not got:
        return 0.0, shown, ""
    both = len(want & got)
    precision, recall = both / len(got), both / len(want)
    return (0.0 if not both else 2 * precision * recall / (precision + recall)), shown, ""


def score_habit(item):
    from mind import embedmem

    message, _body = _ask(item["messages"], item.get("tools") or None)
    reply = _visible(message.get("content"))
    if not reply:
        return 0.0, "(nothing)", ""
    try:
        new, good, bad = embedmem.embed_fresh([reply, item["reply"], item["original"]])
    except Exception:
        return None, "", "no embedding server"
    closer = embedmem.cosine(new, good) > embedmem.cosine(new, bad)
    return (1.0 if closer else 0.0), reply[:160], ""


SCORERS = {"tool": score_tool, "routing": score_routing, "recall": score_recall,
           "gesture": score_gesture, "habit": score_habit}


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------
def _plan(only=None):
    """[(category, item)]: each tool item twice, once as a call and once for routing."""
    out = []
    for item in evalset.items():
        cats = ["tool", "routing"] if item["kind"] == "tool" else [item["kind"]]
        out += [(c, item) for c in cats if not only or c in only]
    return out


def progress():
    return dict(_progress, running=_running.locked())


def run(label="", only=None, on_item=None):
    """Score everything and save the scorecard. Returns (path, card). RuntimeError
    when a run is already going or the set is empty."""
    if not _running.acquire(blocking=False):
        raise RuntimeError("an eval run is already going")
    try:
        plan = _plan(only)
        if not plan:
            raise RuntimeError("the eval set is empty: add items first (the Eval page, /eval propose)")
        _progress.update(done=0, total=len(plan), label=label)
        started = time.monotonic()
        results = []
        for cat, item in plan:
            try:
                score, got, skipped = SCORERS[cat](item)
            except Exception as e:
                score, got, skipped = None, "", f"failed: {' '.join(str(e).split())[:160]}"
            results.append({"id": item["id"], "category": cat, "note": item.get("note", ""),
                            "score": score, "got": got, "skipped": skipped})
            _progress["done"] += 1
            if on_item:
                on_item(results[-1])
        card = {
            "when": datetime.now().isoformat(timespec="seconds"),
            "label": str(label or ""),
            "model": model_name(),
            "seconds": round(time.monotonic() - started),
            "categories": summarise(results),
            "items": results,
        }
        os.makedirs(evalset.RESULTS, exist_ok=True)
        slug = re.sub(r"[^\w.-]+", "-", (card["label"] or card["model"]))[:60].strip("-") or "run"
        # named by the time to the microsecond, so sorting by name is sorting by when (cards())
        path = os.path.join(evalset.RESULTS, f"{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}-{slug}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False, indent=1)
        logbook.info("eval", "scored %s: %s", card["model"], line(card))
        return path, card
    finally:
        _running.release()


def summarise(results):
    out = {}
    for r in results:
        c = out.setdefault(r["category"], {"score": 0.0, "n": 0, "skipped": 0})
        if r["score"] is None:
            c["skipped"] += 1
        else:
            c["score"] += r["score"]
            c["n"] += 1
    for c in out.values():
        c["score"] = round(c["score"] / c["n"], 3) if c["n"] else None
    return out


def line(card):
    """One line: each category's score."""
    parts = []
    for cat in SCORERS:
        c = card["categories"].get(cat)
        if c:
            parts.append(f"{cat} " + (f"{c['score']:.0%} of {c['n']}" if c["score"] is not None else "skipped")
                         + (f" ({c['skipped']} skipped)" if c["skipped"] and c["score"] is not None else ""))
    return ", ".join(parts) or "nothing scored"


# ---------------------------------------------------------------------------
# Scorecards
# ---------------------------------------------------------------------------
def cards():
    """[(path, card)], oldest first."""
    try:
        names = sorted(n for n in os.listdir(evalset.RESULTS) if n.endswith(".json"))
    except FileNotFoundError:
        return []
    out = []
    for n in names:
        path = os.path.join(evalset.RESULTS, n)
        try:
            with open(path, encoding="utf-8") as f:
                out.append((path, json.load(f)))
        except (OSError, ValueError):
            continue
    return out


def compare(old, new):
    """{"categories": {cat: (old, new)}, "worse": [...], "better": [...]} between two scorecards."""
    cats = {}
    for cat in SCORERS:
        a, b = old["categories"].get(cat), new["categories"].get(cat)
        if a or b:
            cats[cat] = ((a or {}).get("score"), (b or {}).get("score"))
    before = {(r["id"], r["category"]): r for r in old["items"]}
    worse, better = [], []
    for r in new["items"]:
        was = before.get((r["id"], r["category"]))
        if not was or was["score"] is None or r["score"] is None:
            continue
        row = {"id": r["id"], "category": r["category"], "note": r["note"], "was": was["score"],
               "now": r["score"], "got_was": was["got"], "got_now": r["got"]}
        if r["score"] < was["score"]:
            worse.append(row)
        elif r["score"] > was["score"]:
            better.append(row)
    return {"categories": cats, "worse": worse, "better": better}


def describe_compare(old, new):
    """compare() as lines of text."""
    d = compare(old, new)
    name = lambda c: c["label"] or c["model"]
    lines = [f"{name(old)} ({old['when'][:16].replace('T', ' ')})  ->  {name(new)} ({new['when'][:16].replace('T', ' ')})"]
    for cat, (a, b) in d["categories"].items():
        fmt = lambda v: "-" if v is None else f"{v:.0%}"
        delta = "" if a is None or b is None else f"  ({(b - a) * 100:+.0f})"
        lines.append(f"  {cat:8} {fmt(a):>5} -> {fmt(b):>5}{delta}")
    if d["worse"]:
        lines.append(f"Worse on {len(d['worse'])}:")
        lines += [f"  {r['category']}: {r['note']}  ({r['got_was']} -> {r['got_now']})" for r in d["worse"][:20]]
    if d["better"]:
        lines.append(f"Better on {len(d['better'])}.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# From the terminal
# ---------------------------------------------------------------------------
def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m training.evaluate", description="Score the loaded model against the eval set.")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="score whatever the model server has loaded")
    r.add_argument("--label", default="", help="a name for this run: 21B-q4, gesture patch 0.5...")
    r.add_argument("--only", default="", help="some categories: tool,routing,recall,gesture,habit")
    c = sub.add_parser("compare", help="two scorecards side by side (the last two by default)")
    c.add_argument("cards", nargs="*")
    sub.add_parser("list", help="the scorecards so far")
    sub.add_parser("propose", help="look through the logs for new candidates")
    a = p.parse_args(argv)

    if a.cmd == "run":
        import tools  # noqa: F401  (the built-in tools register on import)

        tools.names()

        only = [x.strip() for x in a.only.split(",") if x.strip()] or None
        bad = [x for x in only or () if x not in SCORERS]
        if bad:
            raise SystemExit(f"no such category: {', '.join(bad)}")
        print(f"Scoring {model_name()} on {len(_plan(only))} items...")
        try:
            path, card = run(a.label, only, on_item=lambda x: print(
                f"  {x['category']:8} {'skip' if x['score'] is None else format(x['score'], '.1f'):>4}  {x['note'][:70]}"
                + (f"  ({x['skipped']})" if x["skipped"] else "")))
        except RuntimeError as e:
            raise SystemExit(str(e))
        print(line(card))
        print(f"Saved: {path}")
    elif a.cmd == "compare":
        have = cards()
        if a.cards:
            if len(a.cards) != 2:
                raise SystemExit("give two scorecards, or none for the last two")
            pair = []
            for given in a.cards:
                with open(given, encoding="utf-8") as f:
                    pair.append(json.load(f))
        else:
            if len(have) < 2:
                raise SystemExit("there are fewer than two scorecards yet")
            pair = [have[-2][1], have[-1][1]]
        print(describe_compare(*pair))
    elif a.cmd == "list":
        for path, card in cards():
            print(f"{os.path.basename(path)}  {card['label'] or card['model']}: {line(card)}")
    elif a.cmd == "propose":
        print(f"{evalset.propose()} new candidates (the Eval page lists them).")


if __name__ == "__main__":
    sys.exit(main())
