"""Conversation history, and the running summary that stands in for the
part of it that's been dropped.

Two things were wrong with the old version.

The summary only ever grew. Every time older turns were folded away,
another paragraph was appended to it and nothing ever re-read the
whole. After a few weeks of daily use the "summary" was longer than the
history it replaced, which is the opposite of the job. It is now
re-compressed whenever it passes a cap, so it converges instead of
climbing.

And summarizing blocked the reply. It fired on the turn that tipped the
message count over the limit, in front of the user, adding a whole
extra model call to that one answer - so every fifteenth thing you said
took twice as long for no visible reason. It now runs on a worker and
applies its result when it's ready.
"""
import json
import os
import threading
import time

import requests

from core import logbook

from datetime import datetime

import config
from config import LM_URL, LLM_HEADERS, BASE_DIR

HISTORY_DIR = os.path.join(BASE_DIR, "history")
HISTORY_FILE = os.path.join(HISTORY_DIR, "conversation.json")

_data = {"summary": "", "messages": []}

# Guards _data against the reminder scanner and a typed turn landing at
# the same moment, and against the background summarizer writing back
# into a list that has moved on since it started.
_lock = threading.RLock()
_summarizing = False
# Set when the file on disk couldn't be read or moved aside: saving would
# replace it with this session's (empty) history, so nothing is saved.
_hold_saves = ""
# After a failed summary, when the next try may start (time.monotonic()).
# Without it every turn after a failure started another long request.
_retry_after = 0.0
RETRY_SECONDS = 600


def load():
    global _data, _hold_saves

    _data = {"summary": "", "messages": []}
    _hold_saves = ""

    if not os.path.exists(HISTORY_FILE):
        return

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            loaded = json.load(f)
    except OSError as e:
        # There but unreadable (permissions, a disk error). Starting empty
        # is fine; writing an empty history over it is not.
        _hold_saves = f"couldn't read {HISTORY_FILE}: {e}"
        logbook.error("history", "%s", _hold_saves)
        logbook.tell(f"Conversation history couldn't be read, so it won't be saved this "
                     f"session either (it would overwrite yours): {e}")
        return
    except ValueError as e:
        _set_aside(f"isn't valid JSON ({e})")
        return

    if not isinstance(loaded, dict):
        _set_aside(f"holds a {type(loaded).__name__}, not a {{...}} block")
        return

    # Anything that isn't a {"role", "content"} message would raise on
    # every turn that reads the history; drop it and say so.
    messages = loaded.get("messages")
    messages = messages if isinstance(messages, list) else []
    kept = [m for m in messages
            if isinstance(m, dict) and isinstance(m.get("role"), str) and "content" in m]

    if len(kept) != len(messages):
        logbook.warn("history", "skipped %d malformed message(s)", len(messages) - len(kept))

    summary = loaded.get("summary")
    loaded["summary"] = summary if isinstance(summary, str) else ""
    loaded["messages"] = kept
    _data = loaded

    if _repair_arguments():
        # A file written before arguments were truncated safely. Left
        # alone it would 500 every turn, and the only visible cure was
        # /clear - which throws away the conversation to fix a field
        # nobody can see.
        logbook.warn("history", "repaired tool arguments that weren't valid JSON")
        save()


def _set_aside(why):
    """A history file that can't be used is kept, renamed, rather than
    quietly replaced by the next save - a crash mid-write used to cost
    the whole conversation that way."""
    global _hold_saves

    backup = f"{HISTORY_FILE}.bad-{datetime.now().strftime('%Y%m%d-%H%M%S')}"

    try:
        os.replace(HISTORY_FILE, backup)
        kept = f"kept as {os.path.basename(backup)}"
    except OSError as e:
        _hold_saves = f"couldn't set aside {HISTORY_FILE}: {e}"
        kept = "left in place, and history won't be saved this session"

    logbook.error("history", "%s %s - starting empty, %s", HISTORY_FILE, why, kept)
    logbook.tell(f"Conversation history {why}. Starting fresh; the old file was {kept}.")


def _repair_arguments():
    """Make every stored tool call parseable again. Returns True if
    anything needed fixing."""
    fixed = False

    for message in _data.get("messages", []):
        for call in message.get("tools") or []:
            raw = call.get("arguments", "")

            try:
                json.loads(raw or "{}")
            except ValueError:
                call["arguments"] = _compact_arguments(raw, limit=0)
                fixed = True

    return fixed


def save():
    if _hold_saves:
        return

    try:
        with _lock:
            snapshot = json.dumps(_data, indent=2)

        os.makedirs(HISTORY_DIR, exist_ok=True)

        # Written beside it and swapped in, so a crash mid-write leaves
        # the old file whole instead of a torn one.
        tmp = HISTORY_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(snapshot)
        os.replace(tmp, HISTORY_FILE)
    except (OSError, TypeError, ValueError) as e:
        # Best effort - a failed save shouldn't kill the turn - but it
        # shouldn't be a secret either.
        logbook.error("history", "save failed: %s", e)
        logbook.tell(f"Couldn't save the conversation history: {e}")


def get_summary() -> str:
    with _lock:
        return _data.get("summary", "")


def get_messages() -> list:
    """Recent raw messages, oldest first, as {"role","content"} dicts.

    Timestamps are stripped here since this is what gets sent straight
    to the model's API - use get_messages_full() if you need them.
    """
    with _lock:
        return [
            {"role": m["role"], "content": m["content"]}
            for m in _data.get("messages", [])
        ]


def recent() -> list:
    """The stored messages a prompt may carry: all of them normally, but
    never more than limits() keeps plus one chunk waiting to be folded.
    After a switch to a smaller window there can be far more stored than
    fit; the extra wait for the summary instead of overflowing the prompt.
    Starts on one of your messages, so no reply arrives without its question."""
    keep = limits()[0] + int(config.SUMMARIZE_CHUNK)

    with _lock:
        messages = list(_data.get("messages", []))

    if len(messages) <= keep:
        return messages

    messages = messages[-keep:]

    while messages and messages[0].get("role") != "user":
        messages.pop(0)

    return messages


def get_messages_full() -> list:
    """Same as get_messages(), but keeps the "timestamp" field on each
    message - use this for display purposes (e.g. showing timestamps
    in the UI) rather than feeding it to the model."""
    with _lock:
        return list(_data.get("messages", []))


# Tool results can be long - a page of search results, a whole reminder
# list. Only enough is kept to show the shape of the exchange.
MAX_STORED_RESULT = 200
# ...but an answer from a bigger model is asked for to be used, often a turn later. Cut to 200,
# a working script was lost before "try again with what you learned" (2026-12-27).
KEPT_LONGER = {"ask_bigger_model": 6000}


def _stored_result(name, result):
    text = str(result)
    if name in KEPT_LONGER and text.endswith(")"):
        text = text.rpartition("\n\n(")[0] or text         # what to do with it (plugins/ask.py) was for that turn
    return text[:KEPT_LONGER.get(name, MAX_STORED_RESULT)]


def _compact_arguments(raw, limit=MAX_STORED_RESULT):
    """Shrink a tool call's arguments, and keep the result valid JSON.

    Blind truncation used to leave a fragment - `{"path": "x.py",
    "content": "#!/usr/bin/env python3\n\"\"` - which no longer parses.
    llm._replay feeds stored arguments back into *every* later request,
    where LM Studio parses them to render the chat template, so one
    write_file with a long body would 500 every turn that followed it
    until the history was cleared.

    The keys are the part worth keeping: they teach the shape of the
    call. A long value becomes a note about its length instead.
    """
    raw = str(raw if raw is not None else "")

    if len(raw) <= limit:
        return raw

    try:
        data = json.loads(raw)
    except ValueError:
        return "{}"  # unparseable to begin with - store nothing, not a shard

    if not isinstance(data, dict):
        return "{}"

    room = max(24, limit // max(1, len(data)))

    for key, value in list(data.items()):
        if isinstance(value, str) and len(value) > room:
            data[key] = f"{value[:room]}... [{len(value) - room} more characters]"

    return json.dumps(data)


def _stored_calls(calls):
    return [
        {
            "name": call.get("name", ""),
            "arguments": _compact_arguments(call.get("arguments", "")),
            "result": _stored_result(call.get("name", ""), call.get("result", "")),
        }
        for call in calls or []
    ]


def add_message(role: str, content: str, tools=None, steps=None):
    """Record a turn, and what it called to get there.

    `tools` is the interesting part. Storing only the prose meant the
    history was fifteen examples of "reply in words" and none of
    "call a tool" - so a small model, which learns far more from
    examples in front of it than from instructions above them, would
    read its own transcript and conclude that answering in prose is
    the job. It would then say "Got it, setting that for you!" and
    call nothing.
    """
    entry = {
        "role": role,
        "content": content,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }

    if tools:
        entry["tools"] = _stored_calls(tools)

    if role == "assistant" and steps:
        # A turn she was sent back into (a follow-through: llm/second_look.py)
        # in the order it happened - her reply, the note that sent her
        # back, what she did and said then - so llm/replay.py can show it
        # that way. content stays everything she said, for the screen,
        # the summary and search. Stored glued as one reply, it read as
        # "she says it all, then says it all again", and she copied that.
        entry["steps"] = [{"note": str(s["note"])} if "note" in s else
                          {"content": str(s.get("content") or ""), "tools": _stored_calls(s.get("tools"))}
                          for s in steps]

    if role == "assistant":
        # her words and her tool calls, never his: what he told her to forget
        # she doesn't say back into the record (mind/forgetting.py)
        try:
            from mind import forgetting

            tombs = forgetting.tombstones()
            entry["content"] = forgetting.clean(content, tombs)
            if entry.get("tools"):
                entry["tools"] = forgetting.clean_calls(entry["tools"], tombs)
            for step in entry.get("steps") or []:
                if "content" in step:
                    step["content"] = forgetting.clean(step["content"], tombs)
                    step["tools"] = forgetting.clean_calls(step["tools"], tombs) if step["tools"] else []
        except Exception:
            pass

    with _lock:
        _data.setdefault("messages", []).append(entry)


def tail(n=2):
    """The last n stored messages, the dicts themselves (llm/retry.py checks
    by identity that nothing came after a turn)."""
    with _lock:
        return list(_data.get("messages", [])[-n:])


def drop(entries):
    """Take these messages off the end, if they're still the end: a retry
    (llm/retry.py). False, and nothing changed, if anything came after."""
    entries = list(entries)
    with _lock:
        msgs = _data.get("messages", [])
        if not entries or len(msgs) < len(entries) or any(a is not b for a, b in zip(msgs[-len(entries):], entries)):
            return False
        del msgs[-len(entries):]
        return True


def restore(entries):
    """Put messages drop() took back on the end (a retry that failed)."""
    with _lock:
        _data.setdefault("messages", []).extend(entries)


def record_tool_use(name, arguments, result, index=None):
    """Attach a tool exchange to an assistant turn - by default the
    latest one, or `index` for a specific one when repairing the past.

    add_message() covers the normal case, where the model called the
    tool itself and the exchange is in hand when the reply is stored.
    The reminder fallback is the other case: it runs on a worker, after
    the reply has already been written, and it is precisely the turn
    history most needs an example of - one where a tool should have
    been called and wasn't.

    Without this the rescue leaves no trace. The history goes on
    demonstrating that the job is prose, so the next reminder needs
    rescuing too, and the next. Recording it is what lets the pattern
    bootstrap out of the hole it's in.
    """
    call = {
        "name": name,
        "arguments": _compact_arguments(arguments),
        "result": _stored_result(name, result),
    }

    try:
        from mind import forgetting

        call = forgetting.clean_calls([call])[0]
    except Exception:
        pass

    with _lock:
        messages = _data.get("messages", [])

        if index is not None:
            if not 0 <= index < len(messages):
                return False

            if messages[index].get("role") != "assistant":
                return False

            messages[index].setdefault("tools", []).append(call)
        else:
            for entry in reversed(messages):
                if entry.get("role") == "assistant":
                    entry.setdefault("tools", []).append(call)
                    break
            else:
                return False

    save()

    return True


def clear():
    with _lock:
        _data["messages"] = []
        _data["summary"] = ""

    save()


# ---------------------------------------------------------------------------
# Summarization
# ---------------------------------------------------------------------------
def _ask_model(model, prompt):
    from core import lmstudio

    response = requests.post(
        LM_URL, headers=LLM_HEADERS,
        json=lmstudio.chore({"model": model,
                             "messages": [{"role": "user", "content": prompt}]},
                            max_tokens=800),
        timeout=180,
    )
    response.raise_for_status()
    data = response.json()

    if not isinstance(data, dict) or "choices" not in data:
        detail = data.get("error", data) if isinstance(data, dict) else data

        raise RuntimeError(f"{config.llm_backend_label()} error during summarization: {detail}")

    return data["choices"][0]["message"]["content"].strip()


def _summarize_chunk(model, chunk):
    """Compress a batch of older turns into a few sentences."""
    transcript = "\n".join(f"{m['role']}: {m['content']}" for m in chunk)

    return _ask_model(model, (
        "Summarize the key facts, decisions, and context from this "
        "conversation excerpt in a few concise sentences, written for an "
        "AI assistant's own future reference. Skip pleasantries, keep only "
        "information worth remembering.\n\n" + transcript
    ))


def _compress(model, summary):
    """Fold a summary that's grown too long back into itself.

    This is the part that was missing. Without it the notes accumulate
    one paragraph per fold forever, and eventually the thing meant to
    save context is the largest thing in the prompt.
    """
    return _ask_model(model, (
        "These are running notes an AI assistant keeps about an ongoing "
        "conversation. They have grown too long. Rewrite them as a "
        "shorter set of notes that keeps every durable fact, decision, "
        "name, preference and open thread, and drops repetition, "
        "chronology and anything already superseded by a later note. "
        "Write plain sentences, no headings, no preamble.\n\n" + summary
    ))


def _fold(model, keep=None, chars=None):
    """Move the oldest turns into the summary. Runs on a worker."""
    global _summarizing, _retry_after

    keep = config.MAX_RAW_MESSAGES if keep is None else keep
    chars = config.SUMMARY_MAX_CHARS if chars is None else chars

    try:
        with _lock:
            messages = _data.get("messages", [])

            if len(messages) <= keep:
                return

            # Normally one chunk. Far over (a smaller window after a model
            # swap), up to four at once, so it catches up in a turn or two.
            step = int(config.SUMMARIZE_CHUNK)
            count = max(step, min(len(messages) - keep, step * 4))
            chunk = list(messages[:count])
            existing = _data.get("summary", "")

        # The model call happens outside the lock - it's the slow part,
        # and holding a lock across it would stall every other turn.
        piece = _summarize_chunk(model, chunk)
        try:
            from mind import forgetting

            piece = forgetting.clean(piece)
        except Exception:
            pass
        merged = f"{existing}\n{piece}".strip() if existing else piece

        if len(merged) > chars:
            try:
                merged = _compress(model, merged)
            except Exception:
                # Compression failing is survivable; an over-long
                # summary is better than a lost one. Trim the oldest
                # half so it can't grow without bound either way.
                merged = merged[-chars:]

        with _lock:
            messages = _data.get("messages", [])

            # Another turn may have landed while we were waiting. The
            # chunk we summarized is still the oldest, so dropping that
            # many from the front is still correct - but only if they
            # haven't already been dropped by a previous fold.
            if messages[:len(chunk)] != chunk:
                return

            _data["summary"] = merged
            _data["messages"] = messages[len(chunk):]

        save()
    except Exception as e:
        # Summarization is a nicety; never let it break a turn. But a
        # silent failure retried on every turn hid a dead server and
        # cost a long request each time, so: log it and wait a while.
        _retry_after = time.monotonic() + RETRY_SECONDS
        logbook.warn("history", "summarizing failed, next try in %ds: %s", RETRY_SECONDS, e)
    finally:
        _summarizing = False


# ---------------------------------------------------------------------------
# How much history to keep: the settings, or more on a big window
# ---------------------------------------------------------------------------
_scaled = {"at": -1e9, "window": 0, "tools": 0}


def _knob(name, default):
    return getattr(config, name, default)


def _measure(fresh=False):
    """The server's window and what every tool's description costs, at
    most every five minutes: one is an HTTP call, the other only changes
    when tools or plugins are switched."""
    if not fresh and time.monotonic() - _scaled["at"] < 300:
        return _scaled["window"], _scaled["tools"]

    window = tools_cost = 0

    try:
        from core import lmstudio

        window = lmstudio.context_length()

        import tools

        tools_cost = lmstudio.estimate_tokens(tools.specs())   # all of them, as if routing were off
    except Exception as e:
        logbook.warn("history", "couldn't size history to the window: %s", e)

    _scaled.update(at=time.monotonic(), window=window, tools=tools_cost)

    return window, tools_cost


def explain(fresh=False):
    """Every number behind limits(), for the settings page and /context."""
    keep = int(config.MAX_RAW_MESSAGES)
    chars = int(config.SUMMARY_MAX_CHARS)
    out = {"keep": keep, "chars": chars, "settings_keep": keep, "settings_chars": chars,
           "scaled": False, "why": ""}

    if not _knob("HISTORY_AUTO_SCALE", True):
        out["why"] = "auto scaling is off: your history settings are used as they are"
        return out

    window, tools_cost = _measure(fresh)
    reply = int((getattr(config, "GENERATION", {}) or {}).get("max_tokens", 4800) or 4800)
    prompt = int(_knob("HISTORY_SCALE_PROMPT", 6000))
    results = int(_knob("HISTORY_SCALE_RESULTS", 4000))
    use = min(1.0, max(0.0, float(_knob("HISTORY_SCALE_USE", 0.75))))
    left = window - tools_cost - prompt - reply - results
    room = int(left * use)
    out.update(window=window, tools=tools_cost, prompt=prompt, reply=reply, results=results,
               left=left, use=use, room=room)

    if not window:
        out["why"] = "the model server didn't say how big its window is"
        return out

    if window < int(_knob("HISTORY_SCALE_FROM", 32768)):
        out["why"] = f"the window ({window}) is under {_knob('HISTORY_SCALE_FROM', 32768)}"
        return out

    if room <= 0:
        out["why"] = "the tools and reserves fill the window: nothing left over"
        return out

    share = min(1.0, max(0.0, float(_knob("HISTORY_SCALE_SUMMARY_SHARE", 0.2))))
    per = max(1, int(_knob("HISTORY_SCALE_MESSAGE_TOKENS", 150)))
    scaled_chars = min(int(_knob("HISTORY_SCALE_SUMMARY_CAP", 8000)), int(room * share * 3.5))
    scaled_keep = int((room - scaled_chars / 3.5) / per)
    cap = max(keep, int(_knob("HISTORY_SCALE_CAP", 60)))
    out.update(keep=min(cap, max(keep, scaled_keep)), chars=max(chars, scaled_chars),
               fits=scaled_keep, cap=cap)
    out["scaled"] = out["keep"] > keep or out["chars"] > chars
    out["why"] = ("at the cap" if scaled_keep >= cap else
                  "sized to the window" if out["scaled"] else "your settings are already more than the room allows")

    return out


def limits():
    """(messages kept word for word, summary length in characters).

    The settings on a window under history.scale_from (32k), or when
    auto_scale is off. Above it, the room left after every tool
    description, her prompt, a full reply and a turn's tool results;
    history.scale_use of that (three quarters), a fifth of it for the
    summary, the rest for messages. Never less than the settings, never
    more than scale_cap messages. explain() shows the working.
    """
    out = explain()

    return out["keep"], out["chars"]


def maybe_summarize(model):
    """Fold older turns away if there are too many.

    Returns immediately. The work happens on a worker thread, so the
    turn that happens to tip the count over the limit isn't the one
    that pays for it.
    """
    global _summarizing

    keep, chars = limits()   # may ask the server; never under the lock

    with _lock:
        if _summarizing or len(_data.get("messages", [])) <= keep:
            return

        if time.monotonic() < _retry_after:
            return

        _summarizing = True

    threading.Thread(target=_fold, args=(model, keep, chars), daemon=True).start()
