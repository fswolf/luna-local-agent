"""Keeping a long turn inside the model's window.

Between turns, core/history.py keeps the conversation sized: older turns
are summarised and folded away. Inside one turn nothing did. A coding
turn of fifteen tool rounds sends every file it read and every command's
output with each new request, and on a 32k window that runs out: the
server refuses the request and the turn ends with an error instead of an
answer. Two things here stop that:

  fit_result  One tool result is at most a share of the window
              (RESULT_SHARE). Bigger, and the whole of it is saved to a
              file (core/spill.py) and the start, the end and where the
              rest is go in its place.

  fit         Before each request of a turn: when what's about to be sent
              is over the window less the room for the reply, the oldest
              tool results are swapped for a short stub (their whole text
              saved to a file first, so nothing is lost), and big
              arguments the model wrote in its own calls (a whole file
              into write_file) for a note of their size. The newest
              KEEP_ROUNDS rounds are left alone: they're what it's working
              on. Oldest first, only until it fits.

The window is the server's (core/lmstudio.py), asked at most once a
minute. A server that won't say: nothing is cut here, as before.
"""
import json
import time

import config
from core import lmstudio
from core import logbook
from core import spill

RESULT_SHARE = 0.15        # of the window, one tool result at most
MIN_RESULT_CHARS = 4000
MAX_RESULT_CHARS = 24000
KEEP_ROUNDS = 2            # the newest tool rounds are never cut
STUB_CHARS = 300           # what's left of a cut result
BIG_ARGUMENT = 800         # characters: an argument bigger than this can be cut
MARGIN = 0.05              # of the window, kept free for the estimate being rough
REPLY_DEFAULT = 4800       # tokens kept for the reply when generation.max_tokens isn't set

_window = {"at": -1e9, "n": 0}


def window():
    """The server's context length in tokens (0: unknown), cached a minute."""
    if time.monotonic() - _window["at"] > 60:
        try:
            n = int(lmstudio.context_length() or 0)
        except Exception:
            n = 0
        _window.update(at=time.monotonic(), n=n)
    return _window["n"]


def _reply_tokens():
    try:
        return int((getattr(config, "GENERATION", {}) or {}).get("max_tokens") or REPLY_DEFAULT)
    except (TypeError, ValueError):
        return REPLY_DEFAULT


def result_limit(n=None):
    """Characters one tool result may take in the prompt."""
    n = window() if n is None else n
    if not n:
        return MAX_RESULT_CHARS
    return max(MIN_RESULT_CHARS, min(MAX_RESULT_CHARS, int(n * RESULT_SHARE * 3.5)))


def fit_result(name, result, n=None):
    """A tool's result as it goes in the prompt (core/spill.py when it's too big)."""
    if not isinstance(result, str):
        return result
    return spill.fit(name, result, result_limit(n))


def budget(n=None):
    """Tokens a request may be before older results are cut, or 0 (unknown window)."""
    n = window() if n is None else n
    if not n:
        return 0
    return int(n * (1 - MARGIN)) - min(_reply_tokens(), n // 3)


def _protected_from(messages):
    """Index of the first message of the newest KEEP_ROUNDS tool rounds."""
    calls = [i for i, m in enumerate(messages) if m.get("role") == "assistant" and m.get("tool_calls")]
    if len(calls) <= KEEP_ROUNDS:
        return calls[0] if calls else len(messages)
    return calls[-KEEP_ROUNDS]


def _stub(message):
    """A tool result cut down, its whole text kept in a file first."""
    text = str(message.get("content") or "")
    name = message.get("name") or "tool"
    path = spill.save(name, text)
    head = text[:STUB_CHARS].rstrip()
    where = (f" The whole of it is in {spill.shown(path)} (read_file with part: lines, or search_files)."
             if path else "")
    return f"{head}\n[... cut to make room in the prompt: {len(text)} characters in all.{where}]"


def _shrunk(call):
    """A copy of a call with its big string arguments swapped for a note of
    their size, or None when there's nothing big in it. A copy: the call
    itself is also the turn's record (training examples, the thought log)."""
    fn = call.get("function") or {}
    raw = fn.get("arguments")
    try:
        args = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    except (ValueError, TypeError):
        return None
    if not isinstance(args, dict):
        return None
    changed = False
    for key, value in list(args.items()):
        if isinstance(value, str) and len(value) > BIG_ARGUMENT and not value.startswith("<left out"):
            args[key] = f"<left out to make room: {len(value)} characters>"
            changed = True
    if not changed:
        return None
    return dict(call, function=dict(fn, arguments=json.dumps(args, ensure_ascii=False)))


def fit(payload, n=None):
    """Cut the oldest tool results and big call arguments in payload, in
    place, until it fits the window. Returns how many were cut."""
    limit = budget(n)
    if not limit or lmstudio.estimate_tokens(payload) <= limit:
        return 0
    messages = payload.get("messages") or []
    stop = _protected_from(messages)
    cut = 0
    for i in range(stop):
        m = messages[i]
        if m.get("role") == "tool":
            text = str(m.get("content") or "")
            if len(text) <= STUB_CHARS * 2 or "cut to make room in the prompt" in text:
                continue
            m["content"] = _stub(m)
            cut += 1
        elif m.get("role") == "assistant" and m.get("tool_calls"):
            calls = [_shrunk(c) for c in m["tool_calls"]]
            if not any(calls):
                continue
            m["tool_calls"] = [new or old for new, old in zip(calls, m["tool_calls"])]   # a new list, see _shrunk
            cut += sum(1 for c in calls if c)
        else:
            continue
        if lmstudio.estimate_tokens(payload) <= limit:
            break
    left = lmstudio.estimate_tokens(payload)
    if cut:
        logbook.info("compact", "cut %d older result(s) to fit: now ~%d of %d tokens", cut, left, limit)
    if left > limit:
        logbook.warn("compact", "still ~%d tokens against %d after cutting what could be cut", left, limit)
    return cut
