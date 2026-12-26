"""After a reply: adaptive thinking, follow-through on promised actions, rethinking, voting, calibration and grounding.

Part of the llm package (it was one llm.py); see llm/__init__.py.
"""

import json
import re

import config
from life import gestures
from web import livefeed
from core import logbook

from .prompts import _calibration_note
from .replay import _strip_leading_timestamps
from .rounds import _log_tool_call, _tool_rounds
from .streaming import _Narrator, _chat_completion, _last_raw
from core.specifics import _key_terms, _unsure_of_a_specific

# ---------------------------------------------------------------------------
# Adaptive thinking
#
# A small echo of mini-AGI's halting rule - stop when another step
# wouldn't change the answer - built from what's already measured. Every
# turn thinks on a modest budget. If the reply comes out shaky by its
# own token probabilities, the same question is asked again with the
# budget lifted, silently, and the second answer only replaces the
# first, out loud, when it is both different and surer. A confident
# reply never pays for the second look.
# ---------------------------------------------------------------------------
def _adaptive_on(remember):
    """Only for turns from Ryan, only on llama-server, and only while
    token probabilities are being collected - they are the signal."""
    return bool(remember and getattr(config, "ADAPTIVE_ENABLED", True)
                and getattr(config, "LLM_BACKEND", "") == "llama"
                and getattr(config, "THOUGHTS_ENABLED", True)
                and getattr(config, "THOUGHTS_TOKEN_PROBS", True))


def _same_answer(a, b):
    """Do two replies say the same thing? By meaning when the embedding
    server is up, by shared words otherwise - stricter, so a rephrasing
    isn't mistaken for a correction."""
    a, b = str(a or "").strip(), str(b or "").strip()

    if not a or not b:
        return a == b

    try:
        from mind import embedmem

        if embedmem.available():
            va, vb = embedmem._embed([a, b])

            return sum(x * y for x, y in zip(va, vb)) >= 0.88
    except Exception:
        pass

    wa, wb = set(re.findall(r"\w+", a.lower())), set(re.findall(r"\w+", b.lower()))

    return len(wa & wb) / max(1, len(wa | wb)) >= 0.6


# "Let me read the file and fix it~" - and then the turn ends, with no
# tool called. Small models announce the step instead of taking it, and
# from the outside that looks like she stalled. Only the closing stretch
# of the reply is checked: a promise in the middle that she went on to
# keep in words isn't one. And only a sentence that starts with it
# ("Let me check the log." / "Okay, I'll fix it."): "maybe you'll let me
# test it" is asking, not promising.
_PROMISE = re.compile(
    r"(?:^|[.!?~\u2026\n;:][\W_]*|,?\s+(?:and\s+)?then\s+)"   # a sentence or clause starts ("Say no more; I'm going to", "and then I'll")
    r"(?:(?:ok(?:ay)?|alright|right|so|now|oh|hm+|mm+)\W+)?"   # "Okay, ..."
    r"(let me|lemme|i'll|i will|i'm going to|i'm gonna|gonna|going to)\s+"
    r"(?:just\s+|quickly\s+|actually\s+|now\s+)?"
    r"(read|check(?!\s+(?:back|in|on)\b)|look(?!\s+forward)|open|search|find|list|fix|edit|rewrite|update|write|create|"
    r"run|test|grab|pull up|see what|take a (?:\w+\s+){0,2}?look)\b"
    # a look at someone is a moment in a scene, not a step: "let me look at you~",
    # "I'll take a long look at you", "let me check you out"
    r"(?!\s+(?:(?:at|over|into|on)\s+)?(?:you|him|her|me|us|them|your\s+(?:face|eyes|body))\b)",
    re.IGNORECASE)


# "Alright, let's give the site that polish Claude talked about:" - and the
# turn ends. A reply whose last line ends on a colon is announcing what comes
# next, and nothing came; the same with "let's fix / add / edit ..." (work
# verbs only: "let's get cozy" in a roleplay is no promise of a tool).
_LETS = re.compile(r"(?:^|[.!?~\u2026\n][\W_]*)(?:(?:ok(?:ay)?|alright|right|so|now)\W+)?(?:\w+\W+){0,2}?"
                   r"(let's|let us)\s+(?:\w+\s+){0,2}?"
                   r"(fix|add|polish|build|change|clean up|edit|update|rewrite|patch)\b",
                   re.IGNORECASE)


def _promised_action(answer):
    """What she said she'd do ("let me check the log"), if the reply ends
    on a promise she didn't keep; otherwise ""."""
    text = str(answer or "")

    if text.rstrip().endswith("?"):
        return ""

    tail = text.rstrip()
    if tail.endswith(":") and not tail.endswith("::"):
        # the last line announces something that never came
        last = tail.splitlines()[-1].strip()
        last = re.split(r"(?<=[.!?~*])\s+", last)[-1].strip(" *")
        return last[:120]

    lets = [m for m in _LETS.finditer(text) if m.end() > len(text) - 240]
    if lets:
        start = lets[-1].start(1)
        end = re.search(r"[.!?~\u2026\n]|$", text[start:]).start() + start
        return text[start:end].strip()[:120]

    # Matched in the whole reply, so a sentence start is a real one, not
    # wherever the closing stretch happens to begin.
    found = [m for m in _PROMISE.finditer(text) if m.end() > len(text) - 240]

    if not found:
        return ""

    start = found[-1].start(1)
    end = re.search(r"[.!?~\u2026\n]|$", text[start:]).start() + start

    return text[start:end].strip()[:120]


# Her thinking deciding on a step: "I need to", "let me", "first", "then"
# - and not deciding against one ("no need to read it again").
_DECIDES = re.compile(r"\b(?:let me|let's|i'll|i will|i need to|i should|i'm going to|i must|i have to|"
                      r"i want to|first|then|next|now)\b")
_DECIDES_NOT = re.compile(r"\b(?:no need|don't need|do not need|not|shouldn't|won't|wouldn't|"
                          r"instead of|rather than|without)\b")


# Only thought about, or taken straight back.
_DECIDES_MAYBE = re.compile(r"\b(?:could|can|might|may|maybe|perhaps|if|unless|whether|keep (?:it )?in mind)\b")
_TAKES_BACK = re.compile(r"\b(?:wait,? no|actually,? no|scratch that|never ?mind|that's not right|no need|don't need|not needed)\b")
_USES = re.compile(r"\b(?:use|call|run|try|invoke|check)\s+(?:the\s+|my\s+)?[`'\"*]*$")
_LISTED = re.compile(r"\b(?:first|then|next|now)[,:]?\s+[`'\"*]*$")
_WEAK = re.compile(r"\b(?:first|then|next|now)\b")


def _decided(plan, name):
    """Did her thinking decide to call this tool: "I should use send_email", "- Use
    web_search for it", "then call edit_file"? Its name alone isn't that: "the weather
    is cold", "according to get_datetime" and "I have `run_command`, but" sent her back
    to call it, for a second whole reply (12 of 19 send-backs in Dec 2026)."""
    for m in re.finditer(rf"(?<![\w]){re.escape(name.lower())}(?![\w])", plan):
        lead = re.split(r"[.!?\n;]", plan[:m.start()])[-1]
        if _DECIDES_NOT.search(lead) or _DECIDES_MAYBE.search(lead) or _TAKES_BACK.search(plan[m.end():m.end() + 160]):
            continue
        uses = _USES.search(lead)
        if uses and not re.sub(r"[\s\d.)*\u2022-]+", "", lead[:uses.start()]):
            return True                          # a step on its own: "- Use city__realiti_look to see"
        # a name that's an everyday word (weather, music) needs the verb right before it
        if _DECIDES.search(lead) and (uses or "_" in name and (_LISTED.search(lead) or _DECIDES.search(_WEAK.sub("", lead)))):
            return True
    return False


def _planned_not_called(thinking, answer, offered, called):
    """The tool her thinking planned to use when she then called nothing,
    else "": "let me call city__realiti_look and see" in the scratchpad, and
    a reply that describes the fountain without having looked. The thought
    log flags the same ("promised a tool"); this is what acts on it.

    Only a tool her thinking decided on (_decided), one she was offered this turn, only when nothing at all
    was called, and not when the reply names the tool itself: then the reply is
    about the tool ("I can use city__realiti_look"), not a scene in place of it."""
    if called:
        return ""
    import tools

    plan = "\n".join(str(t.get("text") or "") for t in thinking or () if isinstance(t, dict)).lower().replace("\u2019", "'")
    said = str(answer or "").lower()
    for name in sorted(n for n in offered or () if tools.followed(n)):
        word = re.compile(rf"(?<![\w]){re.escape(name.lower())}(?![\w])")
        if _decided(plan, name) and not word.search(said):
            return name
    return ""


def _planned_step(thinking, offered, called):
    """A step her thinking decided on in plain words, as a tool describes it
    ("let me read both files first" is read_file's, tools plans=), when she
    then called nothing at all; else "". The step, for the follow-through
    to send her back to, the whole job like any promise she made."""
    if called:
        return ""
    import tools

    plan = "\n".join(str(t.get("text") or "") for t in thinking or () if isinstance(t, dict))
    found = []
    for name in offered or ():
        if not tools.followed(name):
            continue
        pattern = tools.plans_for(name)
        for hit in (pattern.finditer(plan) if pattern else ()):
            # the clause it's in, from its last sentence or clause break
            lead = re.split(r"[.!?\n;]", plan[:hit.start()])[-1].lower()
            if _DECIDES.search(lead) and not _DECIDES_NOT.search(lead):
                found.append((hit.start(), hit.group(0)))
                break
    return min(found)[1] if found else ""


# A change she says she made ("I've rewritten it", "done and done", "it's
# fixed", "I'm saving it to ~/x.py right now"), checked against what actually ran this turn: a small model writes
# the "done!" that usually follows "let me fix that" whether or not a tool did.
_CLAIM = re.compile(
    r"\bi(?:'ve|\s+have)?\s+(?:just\s+|now\s+|already\s+|also\s+)?"
    r"(?:wrote|written|rewrote|rewritten|updated|edited|fixed|changed|saved|created|"
    r"applied|patched|sent|emailed|added|removed)\b"
    # "I've marked them as read": only with read/unread, so a marked calendar isn't a claim
    r"|\bi(?:'ve|\s+have)?\s+(?:just\s+|now\s+|already\s+|also\s+)?marked\b[^.!?\n]{0,40}?\b(?:un)?read\b"
    # "I'm writing it to ~/lunas_sandbox/cube.py right now": doing it, somewhere
    r"|\bi(?:'m|\s+am)\s+(?:now\s+|just\s+|already\s+)?(?:writing|saving|putting|creating|copying)\s+"
    r"(?:(?:it|this|that|them|the\s+\w+|your\s+\w+|a\s+\w+)\s+)?(?:to|in|into|as)\s+[`'\"]?"
    r"(?:~|/|\.{1,2}/|[\w-]+\.\w{1,5}\b|(?:your|my|the)\s+(?:sandbox|folder|desktop|downloads|documents|home))"
    r"|\b(?:it|that|the script|the file)(?:'s| is) (?:fixed|updated)\b"
    # the email told as a scene: "the email goes through", "your email's on its way", "clicks the send button"
    r"|\be-?mail(?:'s|\s+is|\s+has|\s+goes|\s+went)?\s+(?:through|out|off|sent|gone|on\s+its\s+way)\b|\bsend\s+button\b",
    re.IGNORECASE)
# Saying the job is done, whatever the job was
_DONE = re.compile(r"\bdone and done\b|\ball (?:done|fixed)\b|\ball set\b(?!\s+(?:to|for|up)\b)"
                   r"|\b(?:it|that|the script|the file)(?:'s| is) done\b", re.IGNORECASE)
# Claims only one tool backs: (what the claim says, the tool, what didn't happen).
_SPECIFIC = ((re.compile(r"\bmarked\b", re.IGNORECASE), "mark_email", "marked any email"),
             (re.compile(r"\b(?:emailed|mailed|e-?mail|send\s+button)\b", re.IGNORECASE), "send_email", "sent an email"))
_SENT = re.compile(r"\bsent\b", re.IGNORECASE)            # an email, when the talk is of one ("I sent the pause" isn't)
_EMAIL = re.compile(r"\be-?mail(?:s|ed)?\b", re.IGNORECASE)
# ...and not one she quotes or supposes: "you're saying I wrote it to the wrong place"
_NOT_HERS = re.compile(r"\b(?:say(?:s|ing)?|said|think|thought|if|whether|like)\W{0,3}$", re.IGNORECASE)
_NOT_SO = re.compile(r"\b(?:not|never|haven't|hasn't|isn't|wasn't|didn't|until|once|when)\b[^.!?\n]{0,30}$", re.IGNORECASE)
# Saying it works, which a failed run right before contradicts.
_WORKS = re.compile(r"\b(?:done|works|working|fixed|all set|ready|success(?:ful)?|perfect(?:ly)?)\b",
                    re.IGNORECASE)
_OWNED_UP = re.compile(r"\b(?:fail(?:ed|s|ing)?|error|crash(?:ed|es)?|didn't work|doesn't work|"
                       r"broke|exit(?:ed)? (?:with )?code|traceback|couldn't|can't)\b", re.IGNORECASE)
_NOT_DONE = re.compile(r"\b(?:not|never|haven't|hasn't|isn't|wasn't|didn't)\s+(?:\w+\s+){0,2}?"
                       r"(?:done|sent|send|saved|written|changed|fixed|called|run)\b", re.IGNORECASE)
_SHELL_WRITES = re.compile(r"\bsed\s+-i|\btee\b|>>?\s*[~/\w.]|\b(?:mv|cp|chmod|rm|touch|mkdir)\b")
_EXIT_CODE = re.compile(r"\(exited straight away with code ([1-9]\d*)\)|\(exit code ([1-9]\d*) after")


def _failed(result):
    """What went wrong, from a tool's result, or "" when it worked."""
    from mind import thoughtlog

    text = str(result or "")
    if thoughtlog._TOOL_ERROR.match(text):
        return text.strip().splitlines()[0][:160]
    m = _EXIT_CODE.search(text)
    if m:
        return f"exited with code {m.group(1) or m.group(2)}"
    return ""


def _changed(exchange):
    """Did this call change something: a file written, an email sent, the music
    paused, a reminder set? Every tool that doesn't only look does; a command,
    when it writes."""
    name = exchange.get("name", "")
    if _failed(exchange.get("result")) or name in _LOOK_ONLY or name in _ONLY_TELLS:
        return False
    if name == "run_command":
        try:
            command = json.loads(exchange.get("arguments") or "{}").get("command", "")
        except (ValueError, AttributeError):
            command = str(exchange.get("arguments") or "")
        return bool(_SHELL_WRITES.search(str(command)))
    return True


# Your message asked for work: a claim in her reply is about this turn, not
# "I wrote it for you" said back to praise. An email to look at isn't one to send
# ("check my email", "any new emails").
_ASKED_WORK = re.compile(r"\b(?:fix|update|edit|change|rewrite|write|make|create|add|remove|send|"
                         r"(?<!the )(?<!my )(?<!our )(?<!your )(?<!an )(?<!any )(?<!new )(?<!check )(?<!read )(?<!this )(?<!that )email|"
                         r"reply|save|patch|apply|run)\b", re.IGNORECASE)


def _unbacked(answer, exchanges, asked="", since=None):
    """A nudge when her reply says she did something this turn's tools
    don't back up, else "": a change claimed with nothing behind it, or "it
    works" right after the last run of something failed. Only on a working
    turn (she used a tool, or your message asked for work), so a reply to
    praise ("I wrote it for you~") isn't held to it. since: what she's said
    since she was sent back; owning up there settles it."""
    text = str(answer or "").replace("\u2019", "'")
    exchanges = list(exchanges or ())
    work = bool(_ASKED_WORK.search(str(asked or "")))
    owned = since is not None and bool(_OWNED_UP.search(since) or _NOT_DONE.search(since))

    unbacked = []
    for claim in (() if owned else [*_CLAIM.finditer(text), *_DONE.finditer(text)]):
        said, before = claim.group(0).strip(), re.split(r"[.!?\n]", text[:claim.start()])[-1]
        if _NOT_HERS.search(before) or _NOT_SO.search(before):
            continue
        wanted, what = next(((name, what) for words, name, what in _SPECIFIC if words.search(said)), (None, ""))
        around = before + re.split(r"[.!?\n]", text[claim.start():])[0]
        if not wanted and _SENT.search(said) and _EMAIL.search(f"{asked or ''} {around}"):
            wanted, what = "send_email", "sent an email"
        if wanted:
            backed = any(x.get("name") == wanted and _changed(x) for x in exchanges)
        elif _DONE.fullmatch(said):
            # "all done" after a run, or after a look when a look was all you asked for
            backed = any(_changed(x) or not _failed(x.get("result")) and (not work or x.get("name") == "run_command")
                         for x in exchanges)
        else:
            backed = any(_changed(x) for x in exchanges)
        if not backed and (exchanges or work):
            unbacked.append((not wanted, claim.start(), said, what or "changed a file or sent anything"))
    if unbacked:
        _general, _at, said, what = min(unbacked)       # the one that names what didn't happen, over "that's done"
        return (f"your reply says \u201c{said}\u201d, but nothing this turn {what}. If you "
                "meant to, do it now with your tools. If you can't, say plainly that it "
                "isn't done yet.")

    last = {}
    for x in exchanges:
        last[x.get("name", "")] = x
    for name, x in last.items():
        why = _failed(x.get("result"))
        if why and _WORKS.search(text) and not _OWNED_UP.search(text):
            return (f"the last {name} failed ({why}), but your reply reads as if it worked. "
                    "Say plainly what failed and what you'll do about it. If it needs a real "
                    f"terminal or a screen, ask {config.USER} to try it.")
    return ""


# A check after she's already answered: her reply is out (on screen, and
# spoken unless her voice is off), so she only adds what the check changed.
# Told to give "the corrected answer", she retold the whole reply with one
# number swapped.
_ONLY_WHAT_CHANGED = ("Your reply is already out, so don't repeat it. "
                      "Say only what changed, in a sentence or two, or that it checks out.")


# Tools that only look (read a file, list a folder): doing one twice, with
# nothing changed in between, gets nothing new.
_LOOK_ONLY = {"read_file", "list_files", "search_files", "project_notes", "read_manual",
              "code_outline", "find_definition", "find_references", "check_code"}
# The rest that only tell her something: nothing is different after them, so they
# back no "I've changed it" (_changed). A tool that isn't in either set counts as
# doing something, an MCP server's or a plugin's too.
_ONLY_TELLS = {"ask_bigger_model", "ask_memory", "calculate", "calendar", "check_email", "check_timers",
                "chess_board", "find_device", "get_datetime", "introspect", "jellyfin_find",
                "kiwix_read", "kiwix_search", "last_boot", "list_jobs", "list_reminders",
                "list_show", "look_at_camera", "look_at_screen", "lovense_toys", "mesh_messages",
                "mesh_nodes", "more_tools", "network_map", "read_email", "read_page",
                "reader_books", "recall_episodes", "recall_facts", "research", "scan_network",
                "search_email", "search_history", "self_status", "system_health", "system_status",
                "time_until", "toy_list", "try_page", "weather", "web_search"}


def _look_key(call):
    """A call as what it asked for: its name and its arguments, spacing aside."""
    f = call.get("function") or {}
    return f.get("name"), " ".join(str(f.get("arguments") or "").split())


def _paired(rounds):
    """A turn's rounds as (call message, [(call, its result or None)]), in
    order. Results pair by id, or by place when the server gave none."""
    i = 0
    while i < len(rounds):
        m = rounds[i]
        if m.get("role") != "assistant" or not m.get("tool_calls"):
            i += 1
            continue
        results = []
        j = i + 1
        while j < len(rounds) and rounds[j].get("role") == "tool":
            results.append(rounds[j])
            j += 1
        by_id = {r.get("tool_call_id"): r for r in results if r.get("tool_call_id")}
        pairs = []
        for n, c in enumerate(m["tool_calls"]):
            got = by_id.get(c.get("id")) if c.get("id") else None
            if got is None and not by_id and n < len(results):
                got = results[n]
            pairs.append((c, got))
        yield m, pairs
        i = j


def _carried(chain):
    """Every call this turn so far and what it got back, for the pass she's
    sent back on. Started from just her reply and a note, she spent each
    pass reading game.js again - and stalled at the same point every time.
    A look repeated with nothing changed in between goes once; a call with
    no result is left out (a server won't take one); her words aren't here,
    the reply after them has them."""
    out, looked = [], set()
    for part in [chain["first"]] + chain["passes"]:
        for _m, pairs in _paired(part.get("rounds") or []):
            calls, results = [], []
            for c, got in pairs:
                key = _look_key(c)
                if key[0] in _LOOK_ONLY:
                    if key in looked:
                        continue
                    looked.add(key)
                else:
                    looked.clear()               # something changed: a look after it is new
                if got is not None:
                    calls.append(c)
                    results.append(dict(got))
            if calls:
                out.append({"role": "assistant", "content": "", "tool_calls": calls})
                out += results
    return out


def _follow_through(payload, base_messages, answer, model, on_text, on_sentence,
                    prefix, nudge, force_call=False):
    """Run a proper tool turn after a reply that should have been one, with
    what she's called this turn in front of her. force_call: her first step
    has to be a call (a pass after one that already ended in words again).
    Returns the full answer: what she said, the prefix, and the rest."""
    follow = dict(payload)
    follow.pop("reasoning_budget_tokens", None)
    follow.pop("tool_choice", None)

    if getattr(config, "LLM_BACKEND", "") == "llama":
        # The normal budget, not the rethink's unlimited one - a silent
        # minute of thinking is what "stalled" looks like from outside.
        follow["reasoning_budget_tokens"] = int(getattr(config, "ADAPTIVE_FIRST_BUDGET", 1024))
    if force_call and follow.get("tools"):
        follow["tool_choice"] = "required"      # first round only (llm/rounds.py)
    before, called = list(_last_raw.get("exchanges") or []), set(_last_raw.get("called") or ())

    if prefix:
        say = _Narrator(on_text, on_sentence)
        say.feed("\n\n" + prefix + " ")
        say.finish()

    # The whole turn as calls, for a training example (llm/turns.py
    # _followed_steps): the first go's rounds and answer, then each pass's.
    # Each _tool_rounds starts its own record, so they're copied as they finish.
    chain = _last_raw.get("chain")
    if chain is None:
        chain = _last_raw["chain"] = {"first": {"rounds": [dict(m) for m in _last_raw.get("rounds") or []],
                                                "final": _last_raw.get("rounds_final"),
                                                "image": bool(_last_raw.get("rounds_image"))},
                                      "passes": []}
    follow["messages"] = list(base_messages) + _carried(chain) + [
        {"role": "assistant", "content": answer},
        {"role": "user", "content": nudge},
    ]
    try:
        more = _tool_rounds(follow, model, on_text, on_sentence)
        chain["passes"].append({"rounds": [dict(m) for m in _last_raw.get("rounds") or []],
                                "final": _last_raw.get("rounds_final"),
                                "image": bool(_last_raw.get("rounds_image"))})
    except Exception as e:
        chain["broken"] = True
        logbook.warn("llm", "follow-through failed: %s", e)
        more = "...actually, I couldn't get at it. Can you paste it for me?"
        say = _Narrator(on_text, on_sentence)
        say.feed("\n\n" + more + " ")
        say.finish()

    full = f"{answer}\n\n{prefix} {more}".replace("\n\n ", "\n\n").strip()
    _note_step(answer, before, nudge, f"{prefix} {more}".strip(), list(_last_raw.get("exchanges") or []), full)
    # the pass started its own record: the turn's is every call in it, the ones before too
    _last_raw["exchanges"] = before + list(_last_raw.get("exchanges") or [])
    _last_raw["called"] = called | set(_last_raw.get("called") or ())
    return full


def _note_step(answer, before, nudge, more, calls, full):
    """Keep the turn in the order it happened, for history (turn_steps):
    what she'd said (with the calls made before it), the note that sent her
    back, then what she called and said after. A second follow-through in
    the same turn carries on from the first; anything said in between (a
    hedge line) joins the step before it."""
    steps = _last_raw.setdefault("steps", [])
    said = _last_raw.get("steps_said", "")
    if not steps:
        steps.append({"content": answer, "tools": before})
    elif answer.startswith(said) and answer[len(said):].strip():
        steps[-1]["content"] = (steps[-1]["content"] + " " + answer[len(said):].strip()).strip()
    steps.append({"note": nudge})
    steps.append({"content": more, "tools": calls})
    _last_raw["steps_said"] = full


def turn_steps(answer):
    """This turn's steps for history, or None when she wasn't sent back.
    Whatever was added after the last one (calibration's hedge line, a
    grounding hedge) joins the last step, so the steps say what she said."""
    steps = _last_raw.get("steps")
    if not steps:
        return None
    steps = [dict(s) for s in steps]
    said = _last_raw.get("steps_said", "")
    if answer.startswith(said) and answer[len(said):].strip():
        steps[-1]["content"] = (steps[-1]["content"] + " " + answer[len(said):].strip()).strip()
    return steps


# A tool call written out as text, which a model falls back to when the
# request it's answering offers no tools (Qwen's XML form, and the JSON
# one inside <tool_call> tags).
_TOOL_MARKUP = re.compile(r"<tool_call>|<function=", re.IGNORECASE)


def _say_correction(text, on_sentence, held):
    """Speak the answer she settled on. The reply on screen and in history
    becomes this answer (ask() swaps it in): it's never added after the first.
    Held speech means nothing of the first was said, so she just says this
    one; otherwise the first is already out loud and the prefix owns up."""
    said = str(text or "").strip() if held else f"{config.ADAPTIVE_PREFIX} {text}".strip()

    if on_sentence:
        speaker = _Narrator(None, on_sentence)
        speaker.feed(said + " ")
        speaker.finish()
    else:
        gestures.from_tags(said)        # no voice, so no narrator to play what's in it
    livefeed.emit("said", s=text)       # the portrait's own reading of it: the draft's tokens didn't count

    return said


def _rethink(payload, base_messages, answer, on_text, on_sentence, held=False):
    """A deeper second look at a shaky reply. Returns None when the
    first reply was sure enough, otherwise a dict with both passes'
    thinking and tokens, the outcome, and what (if anything) was said.

    Shaky means less sure than adaptive.rethink_below on the whole, or a
    run of coin-flip tokens on a specific - a number, a name, a time.
    rethink_below has to fit the model: a small one sits around 40-50% on
    everyday replies, so at 0.75 every turn got a second look (2026-11-26
    that was narrowed to specifics only; Ryan found a fresh try at a shaky
    everyday reply often better, so it's back, with the bar set per setup).
    It's also the bar the second answer has to clear to replace the first.
    For everyday replies use adaptive.mode "rethink": the vote (_vote) only
    swaps an answer when the facts in it differ."""
    from mind import thoughtlog

    first = {"thinking": _last_raw.get("thinking") or [],
             "tokens": _last_raw.get("tokens") or [],
             "exchanges": [], "called": set()}
    shape = thoughtlog.confidence(first["tokens"])
    conf = shape["conf"]

    shaky = _unsure_of_a_specific(answer, shape.get("span", ""))

    # Under rethink_below, whatever the reply is about; or surer than that
    # but shaky on a number or a name. Set rethink_below to fit the model:
    # a small one sits around 40-50% on everyday replies, and 0.75 looked
    # again at every one of them.
    if conf is None or not (shaky or conf < config.ADAPTIVE_RETHINK_BELOW):
        return None

    reason = (f"shaky: {shape['shaky'].split(',')[0]}" if shaky
              else f"only {conf:.0%} sure")

    try:
        import ui

        ui.set_status("Rethinking...")
    except Exception:
        pass

    livefeed.emit("rethink", step="start", reason=reason, conf=conf)
    logbook.info("llm", "rethinking - %s", reason)

    # Tools stay in the request. Without them a model that decides on a
    # second look it should check something writes the call out as text
    # - "<tool_call><function=list_files>..." - and that was being spoken
    # as her correction. With them it comes back as a real tool call,
    # which is caught below and handed back to run properly.
    deep = {k: v for k, v in payload.items() if k != "tool_choice"}
    deep["messages"] = list(base_messages)
    deep["reasoning_budget_tokens"] = int(config.ADAPTIVE_DEEP_BUDGET)

    _last_raw.update(thinking=[], tokens=[], exchanges=[], called=set())
    quiet = _Narrator()  # nothing to the screen or the voice yet

    try:
        reply = _chat_completion(deep, quiet)
    except Exception as e:
        logbook.warn("llm", "rethink failed: %s", e)
        _last_raw.update(first)
        livefeed.emit("rethink", step="done", outcome=f"failed: {e}"[:120])

        return None

    second_text = _strip_leading_timestamps(quiet.finish())

    wants_tool = (reply or {}).get("tool_calls") or _TOOL_MARKUP.search(second_text or "")

    if wants_tool and not payload.get("tools"):
        # No tools this turn to do it with: the first answer stands.
        _last_raw.update(first)
        outcome = "kept the first answer - the second look reached for a tool"
        _log_tool_call("rethink", f"{reason} → {outcome}")
        livefeed.emit("rethink", step="done", outcome=outcome)

        return None

    if wants_tool:
        # The second look's answer is "I should go and check" - which is
        # better than either reply. ask() runs that as a proper tool turn.
        _last_raw.update(first)
        outcome = "second look wants to check with a tool - doing that"
        _log_tool_call("rethink", f"{reason} → {outcome}")
        livefeed.emit("rethink", step="done", outcome=outcome)

        return {"wants_tools": True, "corrected": False, "answer": "", "said": "",
                "conf": conf, "conf2": None, "outcome": outcome}

    second = {"thinking": _last_raw.get("thinking") or [],
              "tokens": _last_raw.get("tokens") or [],
              "exchanges": [], "called": set()}
    shape2 = thoughtlog.confidence(second["tokens"])
    conf2 = shape2["conf"]
    same = _same_answer(answer, second_text)

    # Surer than the first, and sure in its own right: trading a 25%
    # guess for a 30% guess out loud is worse than leaving it. And not
    # shaky on a number or a name of its own: any unsure run blocked it
    # before, and on a small model a run of unsure word choice is normal,
    # so a clearly surer everyday reply was thrown away.
    surer = (conf2 is not None and not _unsure_of_a_specific(second_text, shape2.get("span", ""))
             and conf2 >= max(conf + config.ADAPTIVE_MIN_GAIN,
                              config.ADAPTIVE_RETHINK_BELOW))
    corrected = bool(second_text) and not same and surer and config.ADAPTIVE_SPEAK_CORRECTIONS
    said = ""

    if corrected:
        said = _say_correction(second_text, on_sentence, held)
        outcome = f"corrected herself - {conf:.0%} → {conf2:.0%} sure"
    elif not second_text:
        outcome = "second look came back empty - kept the first answer"
    elif same:
        outcome = f"held - same answer on a second look ({conf2:.0%} sure)"
    elif not surer:
        outcome = (f"kept the first answer - the second wasn't sure enough "
                   f"either ({conf2:.0%} vs {conf:.0%})" if conf2 is not None
                   else "kept the first answer")
    else:
        outcome = f"would have corrected ({conf2:.0%} sure) - speak_corrections is off"

    _log_tool_call("rethink", f"{reason} → {outcome}")
    livefeed.emit("rethink", step="done", outcome=outcome, conf=conf2)

    return {"first": first, "second": second, "answer": second_text, "said": said,
            "corrected": corrected, "conf": conf, "conf2": conf2, "outcome": outcome}


def _second_look_for(answer):
    """Which second look this reply gets, "vote" or "rethink" (adaptive.mode):
    auto picks the vote when the shaky part is a number or a name (asking
    twice more and going with the majority is what catches a wrong fact),
    and the deeper rethink for everything else (the vote only ever swaps a
    reply whose facts differ, so on banter it always kept the first)."""
    mode = str(getattr(config, "ADAPTIVE_MODE", "vote")).lower()
    if mode == "auto":
        from mind import thoughtlog

        span = thoughtlog.confidence(_last_raw.get("tokens") or []).get("span", "")
        return "vote" if _unsure_of_a_specific(answer, span) else "rethink"
    return "vote" if mode == "vote" else "rethink"




def _calibrate(answer, second, remember, on_text, on_sentence):
    """Make what she says match how sure she measured.

    When her own token probabilities say she didn't know and the answer
    doesn't admit it, a short hedge is spoken after it (self.hedge_line),
    and the next prompt tells her how sure that reply was - so a "you
    sure?" gets the truth. Only for Ryan's own turns on llama-server - a
    reminder she's delivering isn't a claim she can be unsure of - never
    after a tool call (wording a tool result back can be low-probability
    without being a guess), and never on top of a spoken correction.
    """
    if not (remember and getattr(config, "SELF_CALIBRATION", True)
            and _last_raw.get("tokens") and not _last_raw.get("exchanges")):
        return answer

    try:
        from mind import thoughtlog

        if second:
            shape = thoughtlog.confidence(second["second" if second["corrected"] else "first"]["tokens"])
        else:
            shape = thoughtlog.confidence(_last_raw["tokens"])
    except Exception:
        return answer

    conf = shape["conf"]

    if conf is None or conf >= config.SELF_HEDGE_BELOW:
        return answer

    # Only when the doubt has a place - a run of coin-flip tokens holding a
    # name, a number or a date - not when a playful reply simply had a lot
    # of ways to be worded. Banter averages low (a roleplay model can sit
    # under hedge_below on almost every reply), and its unsure runs are word
    # choice ("leans in closer"); that isn't a guess. This gates the note
    # for her next turn too: "you were only 57% sure, be upfront" after
    # every flirty reply taught her to say she wasn't sure.
    if not _unsure_of_a_specific(answer, shape.get("span", "")):
        return answer

    shaky = f" - shakiest on {shape['shaky'].split(', ', 1)[-1]}" if shape["shaky"] else ""
    _calibration_note["text"] = (
        f"About your previous reply: your own token probabilities say you were "
        f"only {conf:.0%} sure of it{shaky}. If it comes up, be upfront that you "
        "weren't sure."
    )

    if (second and second["corrected"]) or thoughtlog._HEDGED.search(answer) or not config.SELF_HEDGE_LINE:
        return answer

    line = config.SELF_HEDGE_LINE.strip()
    speaker = _Narrator(on_text, on_sentence)
    speaker.feed(" " + line + " ")
    speaker.finish()
    _log_tool_call("calibration", f"{conf:.0%} sure - added \"{line}\"")
    livefeed.emit("rethink", step="done", outcome=f"hedged - only {conf:.0%} sure", conf=conf)

    return f"{answer} {line}"


# ---------------------------------------------------------------------------
# Self-consistency: on a shaky reply, ask again and go with the majority.
# What counts as a specific is in core/specifics.py.
# ---------------------------------------------------------------------------
def _agrees(a, b):
    """Same answer, for voting. The specifics decide when both have some:
    "The capital is Sydney" and "The capital is Canberra" share almost
    every word and still disagree, while "Canberra." and "It's Canberra,
    the capital of Australia" agree. Without specifics, overall likeness."""
    ka, kb = _key_terms(a), _key_terms(b)

    if ka and kb:
        return bool(ka & kb) and (ka <= kb or kb <= ka)

    return _same_answer(a, b)

def _vote(payload, base_messages, answer, on_text, on_sentence, held=False):
    """Like _rethink, but instead of one deeper look it asks the same
    question `adaptive.votes` more times at the normal thinking budget and
    compares the answers. Whatever most of them agree on wins:

      * the first reply is in the majority -> it stands ("held, 3 of 3")
      * two or more later answers agree with each other and not with the
        first -> she corrects herself with the majority answer
      * nobody agrees with anybody -> the first stands, and calibration
        says she wasn't sure
      * most of the new answers reach for a tool -> she goes and checks

    A correction needs a fact to correct: only when her answer and the
    majority's both carry specifics (numbers, names) that differ does the
    majority's answer replace hers. Playful replies that merely differ in wording are left
    alone, so the vote changes what she knows, never how she sounds.

    Returns the same shape _rethink does, so ask() treats them alike."""
    from mind import thoughtlog

    first = {"thinking": _last_raw.get("thinking") or [],
             "tokens": _last_raw.get("tokens") or [],
             "exchanges": [], "called": set()}
    shape = thoughtlog.confidence(first["tokens"])
    conf = shape["conf"]

    shaky = _unsure_of_a_specific(answer, shape.get("span", ""))

    # Only a shaky number or name: the vote swaps an answer only when the
    # facts in it differ, so on an everyday reply it would ask twice more
    # and always keep the first. Everyday replies are rethink's (and auto's).
    if conf is None or not shaky:
        return None

    reason = (f"shaky: {shape['shaky'].split(',')[0]}" if shaky
              else f"only {conf:.0%} sure")
    n = max(1, min(4, int(getattr(config, "ADAPTIVE_VOTES", 2))))

    try:
        import ui

        ui.set_status("Double-checking...")
    except Exception:
        pass

    livefeed.emit("rethink", step="start", reason=f"{reason} - asking {n} more times", conf=conf)
    logbook.info("llm", "voting - %s, %d more answers", reason, n)

    sample = {k: v for k, v in payload.items() if k != "tool_choice"}
    sample["messages"] = list(base_messages)

    if getattr(config, "LLM_BACKEND", "") == "llama":
        sample["reasoning_budget_tokens"] = int(getattr(config, "ADAPTIVE_FIRST_BUDGET", 1024))

    votes = []

    for _ in range(n):
        _last_raw.update(thinking=[], tokens=[], exchanges=[], called=set())
        quiet = _Narrator()

        try:
            reply = _chat_completion(sample, quiet)
        except Exception as e:
            logbook.warn("llm", "vote sample failed: %s", e)
            continue

        text = _strip_leading_timestamps(quiet.finish())
        shape_n = thoughtlog.confidence(_last_raw.get("tokens") or [])
        votes.append({
            "text": text,
            "tool": bool((reply or {}).get("tool_calls") or _TOOL_MARKUP.search(text or "")),
            "conf": shape_n["conf"],
            "run": {"thinking": _last_raw.get("thinking") or [],
                    "tokens": _last_raw.get("tokens") or [], "exchanges": [], "called": set()},
        })

    _last_raw.update(first)

    if not votes:
        livefeed.emit("rethink", step="done", outcome="the extra answers failed - kept the first")
        return None

    tool_votes = sum(v["tool"] for v in votes)

    if tool_votes * 2 > len(votes) and payload.get("tools"):
        outcome = f"{tool_votes} of {len(votes)} new answers wanted to check with a tool - doing that"
        _log_tool_call("vote", f"{reason} → {outcome}")
        livefeed.emit("rethink", step="done", outcome=outcome)
        return {"wants_tools": True, "corrected": False, "answer": "", "said": "",
                "conf": conf, "conf2": None, "outcome": outcome}

    pool = [{"text": answer, "conf": conf, "run": first, "first": True}]
    pool += [dict(v, first=False) for v in votes if v["text"].strip() and not v["tool"]]

    if len(pool) == 1:
        outcome = ("the extra answers reached for a tool she wasn't offered - kept the first"
                   if tool_votes else "the extra answers came back empty - kept the first")
        _log_tool_call("vote", f"{reason} → {outcome}")
        livefeed.emit("rethink", step="done", outcome=outcome)
        return None

    # How many of the others each answer agrees with.
    for a in pool:
        a["agree"] = sum(1 for b in pool if b is not a and _agrees(a["text"], b["text"]))

    total = len(pool)
    best = max(pool, key=lambda a: (a["agree"], a["first"], a["conf"] or 0))
    first_agree = pool[0]["agree"]
    corrected = False
    said = ""

    if best["first"] or first_agree >= best["agree"]:
        backing = next((a for a in pool[1:] if _agrees(answer, a["text"])), None)
        outcome = (f"held - {first_agree + 1} of {total} answers agree" if first_agree
                   else f"no agreement across {total} answers - kept the first")
        shown = backing or (pool[1] if total > 1 else pool[0])
        second_run, second_text = shown["run"], shown["text"]
        conf2 = (backing or {}).get("conf")
    elif best["agree"] >= 1 and not (_key_terms(answer) and _key_terms(best["text"])):
        # The others agree with each other, but nobody said anything
        # checkable - a number, a name. That's three wordings of the same
        # mood, not a corrected fact, and her first wording stands.
        conf2 = best["conf"]
        second_run, second_text = best["run"], best["text"]
        outcome = f"held - the other {total - 1} answers only differ in wording"
    elif best["agree"] >= 1:
        conf2 = best["conf"]
        second_run, second_text = best["run"], best["text"]

        if config.ADAPTIVE_SPEAK_CORRECTIONS:
            corrected = True
            said = _say_correction(best["text"], on_sentence, held)
            outcome = f"corrected herself - {best['agree'] + 1} of {total} answers agree on another reply"
        else:
            outcome = (f"would have corrected ({best['agree'] + 1} of {total} agree) - "
                       "speak_corrections is off")
    else:
        conf2 = None
        shown = pool[1] if total > 1 else pool[0]
        second_run, second_text = shown["run"], shown["text"]
        outcome = f"no agreement across {total} answers - kept the first"

    _log_tool_call("vote", f"{reason} → {outcome}")
    livefeed.emit("rethink", step="done", outcome=outcome, conf=conf2)

    return {"first": first, "second": second_run, "answer": second_text, "said": said,
            "corrected": corrected, "conf": conf, "conf2": conf2, "outcome": outcome}


# ---------------------------------------------------------------------------
# Grounding: specifics she stated with nothing behind them (mind/grounding.py)
# ---------------------------------------------------------------------------
def _evidence(payload):
    """What she had in front of her this turn: the system prompt, every
    user message, every tool result. Her own earlier replies don't count -
    a guess repeated isn't a source."""
    out = []

    for m in payload.get("messages") or ():
        if m.get("role") not in ("system", "user", "tool"):
            continue

        content = m.get("content")

        if isinstance(content, list):
            content = " ".join(str(p.get("text", "")) for p in content if isinstance(p, dict))

        out.append(str(content or ""))

    out += [str(x.get("result", "")) for x in _last_raw.get("exchanges") or []]
    return out


def _ground(answer, first_answer, second, payload, base_messages, model, on_text, on_sentence,
            already_hedged=False):
    """(answer, first_answer, extra_flags, checked) after the grounding
    check - `checked` when it sent her back to verify with a tool."""
    try:
        from mind import grounding

        loose, strong = grounding.check(answer, _evidence(payload))
    except Exception:
        logbook.exception("llm", "grounding check failed")
        return answer, first_answer, [], False

    if not loose:
        return answer, first_answer, [], False

    flags = [grounding.flag(loose)]
    note = grounding.note(loose)
    _calibration_note["text"] = (_calibration_note["text"] + "\n" + note).strip()
    mode = grounding.mode()
    corrected = bool(second and second.get("corrected"))
    logbook.info("llm", "ungrounded: %s", ", ".join(v for _k, v in loose[:6]))

    if mode == "check" and payload.get("tools") and not _last_raw.get("exchanges"):
        shown = ", ".join(v for _k, v in loose[:4])
        _log_tool_call("grounding", f"unsourced {shown} - checking")
        livefeed.emit("rethink", step="done", outcome=f"grounding: checking {shown}")
        answer = _follow_through(
            payload, base_messages, answer, model, on_text, on_sentence,
            "Actually, let me double-check that.",
            f"(Not from {config.USER} - your own grounding check: you stated {shown} but nothing "
            "you were given says so. Check them with your tools now, or say plainly that "
            "you're not sure. Don't repeat them as fact. " + _ONLY_WHAT_CHANGED + ")")

        if not corrected:
            first_answer = answer

        return answer, first_answer, flags, True

    if mode in ("hedge", "check") and strong and not already_hedged and not corrected:
        line = grounding.hedge_line()

        if line:
            speaker = _Narrator(on_text, on_sentence)
            speaker.feed(" " + line + " ")
            speaker.finish()
            _log_tool_call("grounding", f"unsourced {', '.join(v for _k, v in loose[:4])} - "
                                        f"added \"{line}\"")
            livefeed.emit("rethink", step="done", outcome="grounding: hedged unsourced details")
            answer = f"{answer} {line}"
            first_answer = answer

    return answer, first_answer, flags, False
