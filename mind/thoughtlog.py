"""Her reasoning, kept.

Every turn leaves one row here if the model thought before it answered:
the <think> scratchpad, the reasoning_content field some servers stream
instead, or both. That's his typed and spoken turns, and also the ones
kept out of history: a scheduled job (source job:<name>), a game's move,
stream chat and IRC (chat:<where>), a greeting. Those are here to be read;
the dream pass never learns from them (his_turn).

What is stored is the thinking as it happened, round by round. A turn
that calls a tool thinks at least twice - once deciding to call it,
once with the result in hand - and the first of those is usually the
interesting one, so each round is kept separately with what it went
on to call.

    /thoughts            opens the viewer (thought-viewer/)
    /thoughts 5          the last five, in the conversation

agent/thoughts.db, WAL mode, so the viewer and the assistant can both
have it open. Nothing in here raises: a log that can't be written is
a warning in the log, never a turn that fails.
"""
import json
import math
import os
import re
import sqlite3
import threading
import zlib

from datetime import datetime

import config
from core import logbook
from core import safe

from config import AGENT_DIR, BASE_DIR

DB_FILE = os.path.join(AGENT_DIR, "thoughts.db")

_lock = threading.Lock()

_COLUMNS = (
    "id", "timestamp", "source", "user_text", "reasoning", "answer",
    "tools", "rounds", "seconds", "mood_e", "mood_w", "starred", "note",
    "flags", "agent", "session", "model", "prompt_hash",
    "conf", "low_tokens", "n_tokens",
)

FALLBACK_ANSWER = "...sorry, I got tangled up there. Say that again?"

# One id per process, minted at import. Every row written by this run
# carries it, so a session can be told apart from the one before it
# even when they're ten minutes apart on the same day.
SESSION = datetime.now().strftime("%Y%m%d-%H%M%S")


def session_id():
    return SESSION


def _conn():
    conn = sqlite3.connect(DB_FILE, timeout=10, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS thoughts (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp  TEXT NOT NULL,
            source     TEXT,     -- typed | voice
            user_text  TEXT,     -- what he said, in full
            reasoning  TEXT,     -- the scratchpad, rounds joined
            answer     TEXT,     -- what she said, in full
            tools      TEXT,     -- JSON list of tool names, in call order
            rounds     INTEGER,  -- how many times the model was run
            seconds    REAL,     -- wall time for the whole turn
            mood_e     TEXT,     -- energy band word at the time
            mood_w     TEXT      -- warmth band word at the time
        )
    """)

    # The first cut of this table had has_tools instead of the three
    # columns after answer. Nobody should still have it, but a missing
    # column is a crash on every turn, so check.
    have = {row[1] for row in conn.execute("PRAGMA table_info(thoughts)")}

    for column, kind in (("tools", "TEXT"), ("rounds", "INTEGER"),
                         ("seconds", "REAL"), ("mood_e", "TEXT DEFAULT ''"),
                         ("mood_w", "TEXT DEFAULT ''"), ("starred", "INTEGER DEFAULT 0"),
                         ("note", "TEXT DEFAULT ''"), ("flags", "TEXT DEFAULT '[]'"),
                         ("agent", "TEXT DEFAULT ''"), ("session", "TEXT DEFAULT ''"),
                         ("model", "TEXT DEFAULT ''"), ("prompt_hash", "TEXT DEFAULT ''"),
                         ("conf", "REAL"), ("low_tokens", "INTEGER DEFAULT 0"),
                         ("n_tokens", "INTEGER DEFAULT 0")):
        if column not in have:
            conn.execute(f"ALTER TABLE thoughts ADD COLUMN {column} {kind}")

    # Token data lives beside the rows, not in them: a few KB compressed
    # per turn that only the detail view ever reads, so listing a page
    # of turns never has to drag it along.
    conn.execute("CREATE TABLE IF NOT EXISTS thought_tokens "
                 "(id INTEGER PRIMARY KEY, data BLOB)")
    # What each run of tokens answered (the messages as sent), for branching
    # a reply from a token she was unsure of (llm/branch.py). Bigger than the
    # tokens - her whole prompt - so only the newest REQUESTS_KEPT turns keep it.
    conn.execute("CREATE TABLE IF NOT EXISTS thought_requests "
                 "(id INTEGER PRIMARY KEY, data BLOB)")

    conn.commit()
    _reflag(conn)

    return conn


def _run(what, default):
    """Run `what(conn)` under the lock, swallowing anything it raises."""
    try:
        with _lock:
            conn = _conn()

            try:
                return what(conn)
            finally:
                conn.close()
    except Exception as e:
        logbook.warn("thoughtlog", "%s", e)

        return default


CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
_seen = [None]


def enabled():
    """Whether turns are being recorded.

    Three places can flip this - /set, the settings pane, and the
    viewer's own switch - and the viewer is a different process. So the
    switch lives where all three can reach it, thoughts.enabled in
    config.json, and this re-reads it whenever the file has changed
    since last time. One stat() per turn; the file is only parsed when
    something actually wrote to it.
    """
    try:
        stamp = os.path.getmtime(CONFIG_FILE)
    except OSError:
        stamp = None

    if stamp is not None and stamp != _seen[0]:
        _seen[0] = stamp

        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                block = json.load(f).get("thoughts", {})

            if isinstance(block, dict) and "enabled" in block:
                config.THOUGHTS_ENABLED = bool(block["enabled"])
        except Exception:
            pass  # a half-written or broken file keeps the last answer

    return bool(getattr(config, "THOUGHTS_ENABLED", True))


def set_enabled(on):
    """Flip it from outside the assistant - the viewer's switch. Saved
    the same way /set saves it, so the running app picks it up on its
    next turn and it survives a restart."""
    config.save_setting("thoughts.enabled", "true" if on else "false")
    _seen[0] = None


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
def his_turn(row):
    """A turn of his (and her answer) to learn from or look back on: not stream
    chat or IRC (a stranger's words could be turned into a lesson in her
    prompt), a scheduled job or game move, or a greeting. Those are logged to be
    read, not learned from."""
    src = str(row.get("source") or "")
    return not (src.startswith(("chat:", "job:")) or src == "greeting")


def record(user_text, rounds, answer, source="typed", tools=(),
           seconds=0.0, mood=("", ""), results=(), known_tools=(),
           agent="", model="", prompt_hash="", checks=None, tokens=(),
           extra_flags=(), requests=()):
    """One turn. `rounds` is a list of {"text": ..., "called": [...]} in
    the order the model ran, from llm._record_thoughts. Nothing is
    stored for a turn with no reasoning in it.

    `results` are the tool results of the turn, looked at for errors
    and then dropped - they are not stored. `known_tools` is every
    tool she could have called, for spotting the ones she only talked
    about calling.

    agent, model and prompt_hash are who answered, with what, having
    been shown which system prompt. One assistant doesn't need them;
    the day there are several, or one prompt is changed and the flag
    rate moves, they are the only way to say which."""
    if not enabled():
        return []

    rounds = [r for r in rounds or () if (r.get("text") or "").strip()]
    requests = list(requests or ())
    asked = [requests[i] if i < len(requests) else None for i, run in enumerate(tokens or ()) if run]
    runs = [run for run in tokens or () if run]

    # A turn flagged before it got here (self-copy, ungrounded) is kept too:
    # those flags come from her words alone, so they hold on a server that
    # reports no tokens and a model that doesn't think.
    if not rounds and not runs and not extra_flags:
        return []

    reasoning = _join(rounds)
    names = [str(t) for t in tools or ()]
    seen = " ".join(str(m.get("content")) for req in asked if req for m in req.get("messages") or ()
                    if isinstance(m.get("content"), str))
    flags = review(reasoning, str(answer or ""), names, results, known_tools, seen=seen,
                   checks=checks)
    shape = confidence(runs)

    low, over = _unsure(shape, str(answer or ""), names, source, str(user_text or ""))

    if low and (checks is None or "low confidence" in checks):
        flags.append(f"low confidence: {shape['shaky']}")

    if over and (checks is None or "overconfident" in checks):
        flags.append(f"overconfident: sounded sure at {shape['conf']:.0%} "
                     "measured confidence, and didn't say so")

    # Found by the caller rather than here, because they need what she had
    # in front of her (mind/grounding.py): "ungrounded: stated 2.5 GB ...".
    flags.extend(str(f) for f in extra_flags or ())

    def write(conn):
        cursor = conn.execute(
            "INSERT INTO thoughts (timestamp, source, user_text, reasoning, "
            "answer, tools, rounds, seconds, mood_e, mood_w, flags, "
            "agent, session, model, prompt_hash, conf, low_tokens, n_tokens) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (datetime.now().isoformat(timespec="seconds"), source,
             str(user_text or ""), reasoning, str(answer or ""),
             json.dumps(names), len(rounds), round(float(seconds or 0), 1),
             mood[0], mood[1], json.dumps(flags),
             str(agent or ""), SESSION, str(model or ""), str(prompt_hash or ""),
             shape["conf"], shape["low"], shape["n"]),
        )

        if runs:
            conn.execute(
                "INSERT INTO thought_tokens (id, data) VALUES (?, ?)",
                (cursor.lastrowid,
                 zlib.compress(json.dumps(runs, ensure_ascii=False).encode(), 6)),
            )
            if any(asked):
                conn.execute(
                    "INSERT INTO thought_requests (id, data) VALUES (?, ?)",
                    (cursor.lastrowid,
                     zlib.compress(json.dumps(asked, ensure_ascii=False).encode(), 6)),
                )

        _trim(conn)
        conn.commit()

    _run(write, None)

    # Handed back so the live monitor can show them the moment they exist.
    return flags


def _join(rounds):
    """Rounds as one text, each under a heading that says what the
    model did next. One round gets no heading - it would only say
    'round 1 of 1'."""
    if len(rounds) == 1:
        return rounds[0]["text"].strip()

    parts = []

    for i, r in enumerate(rounds, 1):
        called = r.get("called") or []

        # A round with no call that wasn't the last one produced
        # nothing usable - that is why there was another round.
        if called:
            did = f"then called {', '.join(called)}"
        elif i < len(rounds):
            did = "then said nothing usable"
        else:
            did = "then answered"
        parts.append(f"── round {i} of {len(rounds)} · {did} ──\n{r['text'].strip()}")

    return "\n\n".join(parts)


def _trim(conn):
    cap = safe.whole(getattr(config, "THOUGHTS_MAX_RECORDS", 2000) or 2000, 2000, lo=1, hi=10 ** 7)
    conn.execute(
        "DELETE FROM thoughts WHERE id NOT IN "
        "(SELECT id FROM thoughts ORDER BY id DESC LIMIT ?)", (cap,)
    )
    _sweep(conn)


REQUESTS_KEPT = 300     # turns whose prompts are kept for branching (a few KB each, compressed)


def _sweep(conn):
    """Token data whose turn has gone, and prompts past the newest REQUESTS_KEPT."""
    conn.execute("DELETE FROM thought_tokens WHERE id NOT IN (SELECT id FROM thoughts)")
    conn.execute("DELETE FROM thought_requests WHERE id NOT IN "
                 "(SELECT id FROM thoughts ORDER BY id DESC LIMIT ?)", (REQUESTS_KEPT,))


def shakiest(runs, n=3):
    """The answer's least likely tokens, lowest first, as
    (text, p, [(alternative, p), ...])."""
    answer = [t for run in runs for t in run if t[1] == "a" and t[0].strip()]
    answer.sort(key=lambda t: t[2])

    # The two closest alternatives: this is read back to the model (introspect),
    # and the whole list would fill its prompt.
    return [(t[0], math.exp(t[2]), [(a, math.exp(lp)) for a, lp in t[3][:2]])
            for t in answer[:n] if math.exp(t[2]) < LOW]


OPEN_SHARE = 0.9     # how open a choice was: the words it takes to make up this much of the odds


def openness(token):
    """How open the choice was at one token: (n, exact). n is how many words,
    the likeliest first, it takes to make up OPEN_SHARE of the odds: 1 is a
    choice already made, 12 one that could have gone many ways. exact is False
    when the words that were kept don't add up to that, so it was more than n:
    a wide-open spot, or a turn from when only the top 3 were kept."""
    _text, _part, lp, alts = token
    picked, total = math.exp(lp), 0.0
    odds = sorted([picked] + [math.exp(a) for _word, a in alts], reverse=True)
    for n, p in enumerate(odds, 1):
        total += p
        if total >= OPEN_SHARE:
            # The word it took can be from far down, past the ones kept. If
            # there's still room for a likelier one between, n is a minimum.
            return n, not (n > 1 and n == len(odds) and p == picked and 1 - total > p)
    return len(odds), False


def requests_for(row_id):
    """What each of a turn's token runs answered ({"model", "messages"} or
    None per run, in the same order as tokens_for), or [] when not kept."""
    def read(conn):
        row = conn.execute("SELECT data FROM thought_requests WHERE id=?",
                           (int(row_id),)).fetchone()

        return json.loads(zlib.decompress(row[0])) if row else []

    return _run(read, [])


def offered(row_id):
    """The tools a turn could call, by group, or None when they weren't kept (only the newest
    REQUESTS_KEPT turns' are): {"n", "added", "always", "held", "later", "called"}. added and
    always are [(group, [names])]: what the routing added that turn (tools/routing.py) and what
    goes every turn, by the core groups as they're set now. held: the groups kept back, of the
    tools there are now. later: names that only came partway in (more_tools). Without the tools
    loaded (the viewer run by itself) it's all one group."""
    import sys

    kept = [r["tool_names"] for r in requests_for(row_id) if r and r.get("tool_names")]
    if not kept:
        return None
    names = list(dict.fromkeys(n for names in kept for n in names))
    turn = row(row_id) or {}
    out = {"n": len(names), "added": [], "always": [("", names)], "held": [],
           "later": [n for n in names if n not in kept[0]],
           "called": [n for n in dict.fromkeys(turn.get("tools") or []) if n in names]}
    tools = sys.modules.get("tools")
    if tools is None or not getattr(tools, "_REGISTRY", None):
        return out
    groups = {}
    for n in names:
        if n != "more_tools":
            groups.setdefault(tools.group_of(n), []).append(n)
    always = tools.routing.always(groups)
    out["added"] = sorted((g, ns) for g, ns in groups.items() if g not in always)
    out["always"] = sorted((g, ns) for g, ns in groups.items() if g in always)
    out["held"] = sorted({tools.group_of(n) for n in tools._pool()} - set(groups))
    return out


def asked(row_id):
    """What a turn asked a bigger model (plugins/ask.py during): [] when it didn't, or when
    it was before the questions were logged."""
    turn = row(row_id) or {}
    if "ask_bigger_model" not in (turn.get("tools") or []):
        return []
    try:
        from plugins import ask

        return ask.during(turn)
    except Exception as e:
        logbook.warn("thoughts", "what a turn asked couldn't be read: %s", e)
        return []


def tokens_for(row_id):
    """A turn's token runs, or [] - see llm._note_tokens for the shape."""
    def read(conn):
        row = conn.execute("SELECT data FROM thought_tokens WHERE id=?",
                           (int(row_id),)).fetchone()

        return json.loads(zlib.decompress(row[0])) if row else []

    return _run(read, [])


# ---------------------------------------------------------------------------
# Confidence
# ---------------------------------------------------------------------------
LOW = 0.30          # a token picked with less than this is a coin flip
SHAKY_RUN = 3       # this many low tokens in a row is a shaky span
FLAGS_VERSION = 2   # 2: low confidence and overconfident only on a shaky fact (2026-11-27)


def _unsure(shape, answer, tools=(), source="typed", known=""):
    """(low confidence, overconfident) for a reply, by the same rule the
    hedge line uses (llm/second_look.py _calibrate). Low confidence: a run
    of coin-flip tokens on a number or a name, a guess at a fact. A run on
    wording ("I was hoping the patch through would help") is a small model's
    normal, and flagged 857 of 1008 turns. Overconfident: that, under
    self.hedge_below, with no tool to read from and no hedge said."""
    from core.specifics import _unsure_of_a_specific

    low = bool(shape.get("shaky")) and _unsure_of_a_specific(answer, shape.get("span", ""), known)
    hedge_below = float(getattr(config, "SELF_HEDGE_BELOW", 0.6))
    over = (low and shape.get("conf") is not None and shape["conf"] < hedge_below
            and not tools and source in ("typed", "voice", "station")
            and not _HEDGED.search(answer))
    return low, over


def _reflag(conn):
    """Once: the two flags on turns kept before FLAGS_VERSION, by today's
    rule. The new rule only ever narrows the old one, so a flag that no
    longer holds is taken off and nothing is added."""
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
    row = conn.execute("SELECT value FROM meta WHERE key='flags'").fetchone()
    if row and int(row[0] or 0) >= FLAGS_VERSION:
        return
    changed = 0
    for rid, raw, answer, tools, source in conn.execute(
            "SELECT id, flags, answer, tools, source FROM thoughts "
            "WHERE flags LIKE '%low confidence%' OR flags LIKE '%overconfident%'").fetchall():
        data = conn.execute("SELECT data FROM thought_tokens WHERE id=?", (rid,)).fetchone()
        if not data:
            continue        # nothing to judge it by: the flag stays as it was
        try:
            flags = json.loads(raw or "[]")
            shape = confidence(json.loads(zlib.decompress(data[0])))
            low, over = _unsure(shape, str(answer or ""), json.loads(tools or "[]"), source)
        except Exception:
            continue
        keep = [f for f in flags if not ((f.startswith("low confidence") and not low)
                                         or (f.startswith("overconfident") and not over))]
        if keep != flags:
            conn.execute("UPDATE thoughts SET flags=? WHERE id=?", (json.dumps(keep), rid))
            changed += 1
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('flags', ?)", (str(FLAGS_VERSION),))
    conn.commit()
    if changed:
        logbook.info("thoughtlog", "flags recounted by the new rule on %d turns", changed)


_baselines = {"key": None, "value": {}}


def baselines(recent=300, least=30):
    """{model: {"n", "median", "low", "high"}}: how sure each model usually
    is, from its last `recent` replies with a measure (low and high are its
    15th and 85th percentiles). A model with fewer than `least` isn't in it.
    The viewer reads a reply's % against these instead of fixed lines: a 9B
    sits around 45% on everyday replies, and 60% painted all of them amber.
    SQLite picks each model's last `recent`, and the answer is kept until a
    turn is added or removed: the viewer asks on every refresh."""
    def read(conn):
        key = conn.execute("SELECT MAX(id), COUNT(*) FROM thoughts").fetchone() + (recent, least, DB_FILE)
        if key == _baselines["key"]:
            return _baselines["value"]
        seen = {}
        for model, conf in conn.execute(
                "SELECT model, conf FROM (SELECT model, conf, ROW_NUMBER() OVER "
                "(PARTITION BY model ORDER BY id DESC) AS n FROM thoughts WHERE conf IS NOT NULL) "
                "WHERE n <= ?", (recent,)):
            seen.setdefault(model or "", []).append(conf)
        out = {}
        for model, vals in seen.items():
            if len(vals) < least:
                continue
            vals.sort()
            at = lambda q: round(vals[min(len(vals) - 1, int(q * len(vals)))], 3)
            out[model] = {"n": len(vals), "median": at(0.5), "low": at(0.15), "high": at(0.85)}
        _baselines.update(key=key, value=out)
        return out

    return _run(read, {})


def confidence(runs):
    """What the answer's token probabilities add up to.

    Only the answer counts. Thinking is meant to wander - a scratchpad
    trying three phrasings is doing its job - but a reply that was a
    string of near coin flips is one she didn't know, however sure it
    sounds. conf is the mean probability of the answer's tokens; low
    how many fell under LOW; shaky the worst run of low ones, quoted,
    when there's a run long enough to mean something; span that run's
    text, whole.
    """
    answer = [t for run in runs for t in run if t[1] == "a"]

    if not answer:
        return {"conf": None, "low": 0, "n": sum(len(r) for r in runs), "shaky": "", "span": ""}

    probs = [math.exp(t[2]) for t in answer]
    low = [p < LOW for p in probs]
    worst, start, best = 0, None, (0, 0)

    for i, flag in enumerate(low + [False]):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            if i - start > worst:
                worst, best = i - start, (start, i)

            start = None

    shaky = span = ""

    if worst >= SHAKY_RUN:
        a, b = best
        span = "".join(t[0] for t in answer[a:b]).strip()
        lowest = min(probs[a:b])
        shaky = (f"{worst} uncertain tokens in a row in the answer, "
                 f"\"{span[:60]}\" (lowest {lowest:.0%})")

    return {
        "conf": round(sum(probs) / len(probs), 3),
        "low": sum(low),
        "n": sum(len(r) for r in runs),
        "shaky": shaky,
        "span": span,
    }

def repair_from_transcript():
    """Put back the full text of turns recorded before it was kept.

    Early versions cut what he said at 300 characters and her reply at
    600. The transcript has both in full, so each cut row is matched to
    the transcript by its truncated text - a user line that starts with
    the stored prefix, followed by her reply that starts with the stored
    answer - and filled in. Only ever lengthens a field whose stored
    text is a prefix of what it's replaced with, so it can't overwrite
    a row with the wrong turn. Safe to run any number of times.
    """
    path = os.path.join(BASE_DIR, "history", "transcript.jsonl")

    try:
        with open(path, encoding="utf-8") as handle:
            lines = [json.loads(l) for l in handle if l.strip().startswith("{")]
    except (OSError, ValueError):
        return 0

    pairs = [
        (a.get("text", ""), b.get("text", ""))
        for a, b in zip(lines, lines[1:])
        if a.get("role") == "user" and b.get("role") == "assistant"
    ]

    def fix(conn):
        fixed = 0
        cut = conn.execute(
            "SELECT id, user_text, answer FROM thoughts "
            "WHERE LENGTH(user_text) = 300 OR LENGTH(answer) = 600"
        ).fetchall()

        for row_id, said, answer in cut:
            for full_said, full_answer in reversed(pairs):
                if (full_said.startswith(said.strip()) and
                        full_answer.startswith(answer.strip())):
                    if len(full_said) > len(said) or len(full_answer) > len(answer):
                        conn.execute(
                            "UPDATE thoughts SET user_text=?, answer=? WHERE id=?",
                            (full_said, full_answer, row_id),
                        )
                        fixed += 1

                    break

        conn.commit()

        return fixed

    return _run(fix, 0)


def delete_row(row_id):
    _run(lambda c: (c.execute("DELETE FROM thoughts WHERE id=?",
                              (int(row_id),)), _sweep(c), c.commit()), None)


def clear(keep_starred=True):
    """Everything, or everything you didn't star."""
    sql = "DELETE FROM thoughts" + (" WHERE starred = 0" if keep_starred else "")
    _run(lambda c: (c.execute(sql), _sweep(c), c.commit()), None)


def star(row_id, on=True):
    _run(lambda c: (c.execute("UPDATE thoughts SET starred=? WHERE id=?",
                              (1 if on else 0, int(row_id))), c.commit()), None)


def set_note(row_id, note):
    """Your words next to hers. The reasoning itself is never edited."""
    _run(lambda c: (c.execute("UPDATE thoughts SET note=? WHERE id=?",
                              (str(note or "").strip()[:2000], int(row_id))),
                    c.commit()), None)


def export():
    """Every row as JSON lines, newest first, for keeping or sharing."""
    return "\n".join(json.dumps(r, ensure_ascii=False)
                     for r in rows(limit=10 ** 9))


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
# What the viewer's filter chips mean, as SQL. "cut" is the one that
# earns its place: every turn where the model ran out of room while
# thinking, which is the list you want open when tuning max_tokens.
_KINDS = {
    "tools": "tools != '[]'",
    "cut": "reasoning LIKE '%[cut off - %'",
    "voice": "source = 'voice'",
    "reminder": "source IN ('reminder', 'task')",
    "starred": "starred = 1",
    "flagged": "flags != '[]'",
    "scored": "n_tokens > 0",
    # Turns where she looked at her own numbers - to compare against the
    # ones where she didn't.
    "introspect": "tools LIKE '%\"introspect\"%'",
    # Second looks from adaptive thinking - each sits right after the
    # turn it reconsidered.
    "rethink": "source IN ('rethink', 'correction')",
}


def _where(search, kind="", flag="", day="", model=""):
    terms, params = [], ()

    if model:
        terms.append("model = ?")
        params += (model,)

    if search:
        like = f"%{search}%"
        terms.append("(reasoning LIKE ? OR user_text LIKE ? OR answer LIKE ? "
                     "OR note LIKE ?)")
        params += (like, like, like, like)

    if kind in _KINDS:
        terms.append(_KINDS[kind])

    if flag:  # one flag code, e.g. "guessed" - stored as '"guessed: ...'
        terms.append("flags LIKE ?")
        params += (f'%"{flag}: %',)

    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day or ""):
        terms.append("timestamp LIKE ?")
        params += (day + "%",)

    return (" WHERE " + " AND ".join(terms) if terms else ""), params


def _decode(values):
    """A row as a dict: tools and flags as lists."""
    row = dict(zip(_COLUMNS, values))

    try:
        row["tools"] = json.loads(row["tools"] or "[]")
    except ValueError:
        row["tools"] = []

    row["highlight"] = highlight(row["reasoning"])
    row["starred"] = bool(row["starred"])
    row["note"] = row["note"] or ""

    try:
        row["flags"] = json.loads(row["flags"] or "[]")
    except ValueError:
        row["flags"] = []
    return row


def rows(limit=50, offset=0, search="", kind="", flag="", day="", model=""):
    """Newest first, as dicts. tools and flags come back as lists."""
    clause, params = _where(search, kind, flag, day, model)

    def read(conn):
        cur = conn.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM thoughts{clause} "
            "ORDER BY id DESC LIMIT ? OFFSET ?", params + (limit, offset)
        )
        return [_decode(values) for values in cur.fetchall()]

    return _run(read, [])


def row(row_id):
    """One turn as rows() gives it, or None."""
    def read(conn):
        values = conn.execute(f"SELECT {', '.join(_COLUMNS)} FROM thoughts WHERE id=?",
                              (int(row_id),)).fetchone()
        return _decode(values) if values else None

    return _run(read, None)


def count(search="", kind="", flag="", day="", model=""):
    clause, params = _where(search, kind, flag, day, model)

    return _run(lambda c: c.execute(
        f"SELECT COUNT(*) FROM thoughts{clause}", params
    ).fetchone()[0], 0)


def stats():
    """The numbers that say whether generation is tuned right.

    cut_off is the one to watch: a few percent is a long question now
    and then; a quarter of turns means generation.reasoning is set
    above what max_tokens leaves room for. chars is the median length
    of a scratchpad, which is what to size max_tokens against.
    """
    def read(conn):
        total = conn.execute("SELECT COUNT(*) FROM thoughts").fetchone()[0]

        if not total:
            return {"total": 0, "cut_off": 0, "tools": 0, "chars": 0, "seconds": 0}

        cut = conn.execute(
            f"SELECT COUNT(*) FROM thoughts WHERE {_KINDS['cut']}"
        ).fetchone()[0]
        tools = conn.execute(
            f"SELECT COUNT(*) FROM thoughts WHERE {_KINDS['tools']}"
        ).fetchone()[0]
        flagged = conn.execute(
            f"SELECT COUNT(*) FROM thoughts WHERE {_KINDS['flagged']}"
        ).fetchone()[0]
        by_flag = {}

        for (raw,) in conn.execute("SELECT flags FROM thoughts WHERE flags != '[]'"):
            try:
                for f in json.loads(raw):
                    code = f.split(":", 1)[0]
                    by_flag[code] = by_flag.get(code, 0) + 1
            except ValueError:
                continue

        by_model = [
            {"model": m or "(unknown)", "total": n, "flagged": f}
            for m, n, f in conn.execute(
                "SELECT model, COUNT(*), SUM(flags != '[]') FROM thoughts "
                "GROUP BY model ORDER BY COUNT(*) DESC"
            )
        ]
        days = conn.execute(
            "SELECT substr(timestamp, 1, 10) AS d, COUNT(*) FROM thoughts "
            "GROUP BY d ORDER BY d DESC LIMIT 60"
        ).fetchall()
        lengths = [r[0] for r in conn.execute(
            "SELECT LENGTH(reasoning) FROM thoughts ORDER BY 1"
        )]
        times = [r[0] for r in conn.execute(
            "SELECT seconds FROM thoughts WHERE seconds > 0 ORDER BY 1"
        )]

        return {
            "total": total,
            "cut_off": cut,
            "tools": tools,
            "flagged": flagged,
            "by_flag": by_flag,
            "by_model": by_model,
            "days": days,
            "chars": lengths[len(lengths) // 2],
            "seconds": times[len(times) // 2] if times else 0,
        }

    return _run(read, {"total": 0, "cut_off": 0, "tools": 0, "flagged": 0,
                       "by_flag": {}, "by_model": [], "days": [],
                       "chars": 0, "seconds": 0})


# ---------------------------------------------------------------------------
# The review
#
# Things that look off, found by rule rather than by asking a model -
# a second opinion from the same 9B model is not a second opinion, and
# every flag here can be checked against the text by eye. These are
# heuristics: a flag means "look at this one", never "this was wrong".
# ---------------------------------------------------------------------------
_UNSURE = re.compile(
    r"\b(i (don't|do not|can't|cannot|won't) (actually |really )?know|"
    r"not sure|no way (to|of) know|can't (verify|check|be sure)|"
    r"(make|making) (something|it|this) up|(just )?guess(ing)?|"
    r"(invent|fabricat)\w*)\b", re.IGNORECASE,
)
_HEDGED = re.compile(
    r"\b(don't know|not (totally |really |entirely |completely |100% )?sure|"
    r"can't|couldn't|no idea|unsure|"
    r"i('m| am) not certain|i think|probably|might|maybe)\b", re.IGNORECASE,
)
_DATE_MATH = re.compile(
    r"\b(\d+\s+(days?|hours?|weeks?|months?)\s+(from|until|ago|later|before|after)|"
    r"(subtract|add|count(ing)?|calculat\w*|work(ing)? out)\b[^.]{0,40}\b"
    r"(days?|hours?|minutes?|weeks?|dates?)|"
    # a weekday named as the result ("so it's Thursday"), not "that's today"
    r"(that('s| is| would be)|so it('s| is)|which (is|makes it))\s+(mon|tues|wednes|thurs|fri|satur|sun)day\b)",
    re.IGNORECASE,
)
_DATE_TOOLS = {"get_datetime", "time_until"}
_SCRATCH = (None, None)        # (your name it was made with, the pattern)


def _scratch_opening():
    """A reply that opens like her notes to herself ("Okay, the user wants...",
    "So Ryan asked..."). Made again if your name in agent.json changed."""
    global _SCRATCH
    name = str(getattr(config, "USER_NAME", "") or "").lower()
    if _SCRATCH[0] != name:
        _SCRATCH = (name, re.compile(
            r"^\s*(okay|ok|alright|hmm|so),?\s+(the user|he|she|they|ryan|let me|i need to|i should"
            + ("|" + re.escape(name) if name else "") + r")\b",
            re.IGNORECASE))
    return _SCRATCH[1]
_TOOL_ERROR = re.compile(
    r"^\s*(error|denied|failed|couldn't|could not|can't|cannot|unable|"
    r"that text (isn't|appears)|\S+ (doesn't exist|isn't a)|"
    r"no (results?|such)|not found|timed? ?out|refused)\b", re.IGNORECASE,
)
_OUT_OF_CHARACTER = re.compile(
    r"\b(as an ai\b|(large )?language model|i('m| am) (just )?an? (ai|assistant|"
    r"program)\b|i (don't|do not) have (feelings|emotions|a body|personal))",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-z][a-z0-9_]+")
_WROTE = re.compile(r"^(?:Wrote|Replaced|Edited) (.+?) \(\d+ lines?")

# Thinking that decides on a step: "I need to", "let me", "first", "then" - and
# not against one ("no need to read it again"), only about one ("maybe") or
# straight back out of it ("wait, no").
DECIDES = re.compile(r"\b(?:let me|let's|i'll|i will|i need to|i should|i'm going to|i must|i have to|"
                     r"i want to|first|then|next|now)\b")
DECIDES_NOT = re.compile(r"\b(?:no need|don't need|do not need|not(?!\s+(?:only|just)\b)|shouldn't|won't|wouldn't|"
                         r"instead of|rather than|without)\b")
_MAYBE = re.compile(r"\b(?:could|can|might|may|maybe|perhaps|if|unless|whether|keep (?:it )?in mind|should have)\b")
_TAKES_BACK = re.compile(r"\b(?:wait,? no|scratch that|never ?mind|that's not right|actually,? no(?=\s*[,.!]|\s*$)|"
                         r"(?:no need|don't need) (?:for (?:it|that)|it|that|to (?:call|use|run|check))|not needed)\b")
_USES = re.compile(r"\b(?:use|call|run|try|invoke|check|(?:start|begin|go) with)\s+(?:the\s+|my\s+)?[`'\"*]*$")
# ...or the name right after it: "I'll web_search that", "First, check_email", "2. read_page"
_STRAIGHT = re.compile(r"(?:\b(?:let me|i'll|i will|i need to|i should|first|then|next|now|and|but also)(?:\s+(?:also|just|actually))?[,:]?"
                       r"|^\s*(?:\d+[.)]|[-*\u2022]))\s*[`'\"*]*$")
_REPORTS = re.compile(r"[`'\"*]*\s*(?::|=|says\b|said\b|shows\b|showed\b|returned\b|gave\b|output\b|info\b)")


def decided(thinking, name):
    """Did the thinking decide to call this tool: "I should use send_email", "- Use
    web_search for it", "then call edit_file"? Its name alone isn't that: "the
    weather is cold", "according to get_datetime" and "I have `run_command`, but"
    were each taken for a promise (12 of 19 send-backs in Dec 2026). The turn is
    sent back on it (llm/second_look.py), and a tool still not called is flagged."""
    plan = str(thinking or "").lower().replace("\u2019", "'")
    for m in re.finditer(rf"(?<![\w]){re.escape(name.lower())}(?![\w])", plan):
        after = plan[m.end():m.end() + 160]
        # the sentence so far; a list's own number ("1.") doesn't end one
        lead = re.split(r"(?<!\d)[.](?=\s)|[!?\n;]", plan[:m.start()])[-1]
        if DECIDES_NOT.search(lead) or _MAYBE.search(lead) or _TAKES_BACK.search(after) or _REPORTS.match(after):
            continue
        uses = _USES.search(lead)
        if uses and (DECIDES.search(lead) or not re.sub(r"[\s\d.)*\u2022-]+", "", lead[:uses.start()])):
            return True
        # a name that's an everyday word (weather, music) always needs the verb
        if "_" in name and _STRAIGHT.search(lead):
            return True
    return False


# The checks, by name, so an agent can say which apply to it. Luna
# gets all of them; an agent with no date tools would drop "date math",
# one that is meant to sound like an assistant would drop "broke
# character". Each is (what it reads, what it says) - the ones that
# read behaviour (was a tool called, did the answer hedge) are stronger
# evidence than the ones that read the thinking, which is the model's
# own account of itself and not always a faithful one.
CHECKS = ("promised a tool", "guessed", "date math", "leaked", "tool failed",
          "no answer", "cut off", "broke character", "low confidence",
          "overconfident", "broken code", "denied", "ungrounded")


def review(reasoning, answer, called, results=(), known_tools=(),
           checks=None, date_tools=_DATE_TOOLS, fallback=FALLBACK_ANSWER, seen=""):
    """Flags for one turn, as "code: detail" strings. Empty is good.
    seen: the text of the prompt she answered, when it was kept - a
    duration she read there isn't one she worked out."""
    on = set(CHECKS if checks is None else checks)
    flags = []
    order = list(called or ())  # in call order, with repeats - pairs with results
    called = set(order)
    body = _HEADING.sub("", reasoning)
    mentioned = set(_WORD.findall(body.lower())) & set(known_tools or ())

    if "promised a tool" in on:
        for name in sorted(n for n in mentioned - called if decided(body, n)):
            flags.append(f"promised a tool: decided on {name} and never called it")

    if ("guessed" in on and not called and _UNSURE.search(body)
            and not _HEDGED.search(answer)):
        flags.append("guessed: the thinking admits it doesn't know, no tool "
                     "was called, and the answer doesn't say so")

    # "5 hours ago" copied from self_status's answer, or "38 minutes ago"
    # from the app's note on the turn, is reading, not maths (2026-12-02:
    # "Last reflected on mistakes 5 hours ago" was flagged as date maths)
    given = (" ".join(str(r or "") for r in results or ()) + " " + str(seen or "")).lower()
    worked = [m.group(0) for m in _DATE_MATH.finditer(body) if m.group(0).lower() not in given]
    if "date math" in on and worked and not (called & set(date_tools)):
        flags.append("did date math: worked out a date or duration itself "
                     f"instead of calling {' or '.join(sorted(date_tools))}")

    if "leaked" in on and ("<think" in answer.lower() or _scratch_opening().match(answer)):
        flags.append("leaked: the answer reads like the scratchpad, not a reply")

    results = [str(r or "") for r in results or ()]

    def tool_name(i):
        return order[i] if len(order) == len(results) else "a tool"

    # Saying no to a write is feedback about what she proposed, not a
    # broken tool - it gets its own flag so the dream pass can tell them apart.
    if "denied" in on:
        for i, result in enumerate(results):
            if result.startswith("Denied by the user"):
                flags.append(f"denied: the user said no to {tool_name(i)} - "
                             f"{result[len('Denied by the user - '):][:120]}")
                break

    if "tool failed" in on:
        for i, result in enumerate(results):
            if _TOOL_ERROR.match(result) and not result.startswith("Denied by the user"):
                flags.append(f"tool failed: {tool_name(i)} said \"{result.strip()[:240]}\"")
                break

    # Code she wrote that doesn't parse - unless a later write in the
    # same turn fixed it.
    if "broken code" in on:
        last = {}

        for result in results:
            m = _WROTE.match(result)

            if m and ("Check:" in result or "CHECK FAILED" in result):
                last[m.group(1)] = result

        for path, result in last.items():
            if "CHECK FAILED" in result:
                detail = result.split("CHECK FAILED:", 1)[1].split(". Fix it", 1)[0].strip()
                flags.append(f"broken code: {path} - {detail[:200]}")

    if "no answer" in on and answer.strip() == fallback:
        flags.append("no answer: nothing usable came back after the thinking")

    if "cut off" in on and "[cut off - " in reasoning:
        flags.append("cut off: the think block never closed")

    if "broke character" in on and (m := _OUT_OF_CHARACTER.search(answer)):
        flags.append(f"broke character: the answer says \"{m.group(0)}\"")

    return flags


def summary():
    """One line for /thoughts: how many, and how big the file is."""
    n = count()

    try:
        size = os.path.getsize(DB_FILE) / 1024
        size = f"{size / 1024:.1f} MB" if size > 1024 else f"{size:.0f} KB"
    except OSError:
        size = "no file yet"

    state = "on" if enabled() else "off (/set thoughts.enabled true)"

    return f"{n} thought record{'s' if n != 1 else ''}, {size} - recording {state}"


# ---------------------------------------------------------------------------
# The highlight
# ---------------------------------------------------------------------------
_HEADING = re.compile(r"^── .*? ──$", re.MULTILINE)
_CONCLUDING = re.compile(
    r"^(so|okay|ok|alright|right|i'll|i will|i should|let me|the answer|"
    r"final|in short|to sum|therefore|best to)\b", re.IGNORECASE,
)


_SENTENCES = re.compile(r"(?<=[.!?…])\s+")


def highlight(reasoning, width=180):
    """The line of a scratchpad worth reading first.

    A think block ends with the decision - "So I'll just tell him the
    time" - and opens with a restatement of the question, which is the
    part you already know. So: the last paragraph that reads as a
    conclusion, else the last paragraph. And since this model writes
    its whole scratchpad as one paragraph, a long pick is cut from the
    front, at a sentence boundary, never from the back.
    """
    text = _HEADING.sub("", reasoning or "")
    text = re.sub(r"\[cut off - .*?\]", "", text, flags=re.DOTALL)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]

    if not paragraphs:
        return ""

    pick = next(
        (p for p in reversed(paragraphs) if _CONCLUDING.match(p)),
        paragraphs[-1],
    )
    pick = " ".join(pick.split())

    if len(pick) <= width:
        return pick

    # From the end, whole sentences, until the next one wouldn't fit.
    # A concluding sentence inside the window is a better place to
    # start than wherever the budget happened to run out.
    sentences = _SENTENCES.split(pick)
    tail, best = [], None

    for sentence in reversed(sentences):
        if sum(len(s) + 1 for s in tail) + len(sentence) > width:
            break

        tail.insert(0, sentence)

        if _CONCLUDING.match(sentence):
            best = list(tail)

    tail = best or tail

    if not tail:  # one sentence longer than the window: take its end
        return "…" + pick[-(width - 1):].lstrip()

    return ("…" if len(tail) < len(sentences) else "") + " ".join(tail)
