"""The tool loop: run the model, execute what it calls, repeat until it answers.

Part of the llm package (it was one llm.py); see llm/__init__.py.
"""

import config
from life import gestures
from core import interrupts
from web import livefeed
from core import logbook
import tools
from core import turnctx
from mind import coding
from . import compact
from senses import vision

from .streaming import _Narrator, _THINK_BLOCK, _calls_from_text, _chat_completion, _content, _last_raw, _visible

_SAY_WHAT_YOU_DID = "(Tell me what you just did, in one short sentence. Do not call any more tools.)"
# After a tool came back with something to pass on (an answer from a
# bigger model, a search result): what she did isn't the point, what it said is.
_ANSWER_WITH_IT = ("(You have what your tools returned. Answer me now, in your own words, "
                   "using it. Do not call any more tools.)")


def _out_of_rounds(rounds):
    return (f"(That was the last of your {rounds} rounds of tool calls for this turn, so you can't call "
            f"any more now. In a sentence or two, tell {config.USER} what you've done and what's still "
            f"left, and that you ran out of steps this turn - they can say carry on. Don't guess at "
            f"anything you didn't get to check. Do not call any more tools.)")


def _force_prose(payload, on_text=None, on_sentence=None, nudge=_SAY_WHAT_YOU_DID):
    """Ask again with no tools offered.

    After a tool result some models keep trying to call something, or
    answer with nothing at all. Removing the tools takes that option
    away, so they have to produce words.
    """
    if interrupts.current().generating.is_set():
        return ""       # stopped: no new request to make up for it

    payload = dict(payload)
    payload.pop("tools", None)
    payload.pop("tool_choice", None)
    payload["messages"] = payload["messages"] + [{"role": "user", "content": nudge}]

    if on_text or on_sentence:
        narrator = _Narrator(on_text, on_sentence)
        _chat_completion(payload, narrator)

        return narrator.finish()

    return _content(_chat_completion(payload))


def _asked(payload):
    """The last thing the user said in payload, as text ('' when none)."""
    for m in reversed(payload.get("messages") or []):
        if m.get("role") == "user":
            content = m.get("content")
            if isinstance(content, list):
                content = " ".join(str(c.get("text") or "") for c in content if isinstance(c, dict))
            return str(content or "")
    return ""


def _made_room(cut):
    """Say on screen that older results were cut from this turn's prompt."""
    try:
        import ui
        from core import spill

        ui.add_message("system", f"This turn is long: {cut} older tool result{'s' if cut != 1 else ''} "
                       f"cut down to make room (the whole text is kept in {spill.shown(spill.folder())}).")
    except Exception:
        pass


def _tool_rounds(payload, model, on_text=None, on_sentence=None):
    """Run the model, execute any tools it asks for, repeat.

    Returns the final assistant text. Each round appends the assistant's
    tool_calls message and one `tool` message per call, which is the
    shape OpenAI-compatible servers expect on the way back in.

    Every round is streamed, including the ones that turn out to be
    tool calls - those simply produce no prose, so nothing is spoken.
    The round that finally answers starts talking while it is still
    being generated.
    """

    streaming = bool(on_text or on_sentence)
    _last_raw["called"] = set()
    _last_raw["exchanges"] = []
    # The turn as the training examples keep it (training/dataset.py): each
    # round's words and calls, each result, then the answer that followed.
    # "final" stays None when the turn didn't end in one (stopped, a picture
    # handed in, out of rounds): such a turn can't be kept.
    _last_raw["rounds"] = []
    _last_raw["round_runs"] = []         # which model run each of "rounds"' assistant entries was (trace)
    _last_raw["rounds_final"] = None
    _last_raw["rounds_image"] = False
    _last_raw["out_of_rounds"] = False
    _last_raw["ran_out"] = False         # the loop hit its round limit (any turn: _why_empty)
    _last_raw["round_limit"] = 0

    # A round can produce prose *and* a tool call ("let me check that
    # for you" followed by get_datetime). That preamble is spoken and
    # shown as it arrives, so it has to end up in the returned text
    # too, or replace_message would wipe it off the screen.
    said = []

    # A game turn can ask for more rounds than chat gets (Vibe City's
    # checklist is a dozen calls); assistant.respond_to_job sets it.
    rounds = int(turnctx.current().max_rounds or config.MAX_TOOL_ROUNDS)
    request = _asked(payload)        # what this turn was asked, for the review of a coding turn's change
    _round = -1
    made_room = 0                    # results cut to fit so far this turn (said once, llm/compact.py)
    notes_round = False              # a work step's extra round, for its notes (mind/coding.py last_notes)
    reply_nudged = False             # a free-time step sent back once after ending on a reply (coding.reply_notes)

    while True:
        # A chat turn working in a project's folder gets the worker's budget
        # from its first call there on (mind/coding.py).
        rounds = coding.rounds(rounds)
        _last_raw["round_limit"] = rounds
        _round += 1
        # Stopped (HOME, !stop) - while a tool ran, or before the turn
        # even got the model: no new round.
        stopped = interrupts.current().generating.is_set()
        if _round >= rounds:
            _last_raw["ran_out"] = True
            if stopped or notes_round or not coding.last_notes(payload):
                break
            notes_round = _last_raw["rounds_fed"] = True         # asked mid-turn: not a training example
        elif stopped:
            return " ".join(said).strip()

        _last_raw["tool_rounds"] = _round + 1
        livefeed.emit("round", n=_round)
        # a long turn outgrowing the window: its oldest results cut down first (llm/compact.py)
        cut = compact.fit(payload)
        if cut and not made_room:
            _made_room(cut)
        made_room += cut
        narrator = _Narrator(on_text, on_sentence)
        try:
            message = _chat_completion(payload, narrator)
        except RuntimeError as e:
            # A pass that has to start with a call (second_look._follow_through):
            # a server that won't take tool_choice gets the pass as it was before.
            if payload.get("tool_choice") != "required":
                raise
            logbook.warn("llm", "the server turned down tool_choice=required (%s) - sending it without", e)
            payload.pop("tool_choice")
            narrator = _Narrator(on_text, on_sentence)
            message = _chat_completion(payload, narrator)
        if payload.get("tool_choice") == "required":
            # Only the first step has to be a call: left on, she could never
            # answer, and every pass would end out of rounds.
            payload.pop("tool_choice")
        calls = message.get("tool_calls") or []
        text = narrator.finish() if streaming else _content(message)

        if not streaming:
            gestures.from_tags(_THINK_BLOCK.sub("", message.get("content") or ""))

        # Some turns the model writes the call out as text instead of
        # sending it (Qwen's <function=...> form slipping past the
        # server's parser). It's already kept off the screen and out of
        # the voice; here it's run like any other call.
        if not calls:
            raw = narrator.raw if streaming else (message.get("content") or "")
            calls = _calls_from_text(raw, payload)
            if calls:
                logbook.info("tools", "ran %d tool call(s) the model wrote as text", len(calls))
                text = _visible(raw).strip() if not streaming else text
                message = dict(message, content=text)

        if text:
            said.append(text)

        # Stopped while she was still writing a call: its arguments are cut
        # off mid-way (a whole web page in write_file's content), so running
        # it is never right - it fails as "not valid JSON", or worse, writes
        # half a file. Said plainly, and nothing runs.
        if calls and interrupts.current().generating.is_set():
            for call in calls:
                name = (call.get("function") or {}).get("name", "") or "a tool"
                logbook.info("tools", "%s not run: stopped while the call was still being written", name)
                _log_tool_call(name, "not run - you stopped it while the call was still being written")
            return " ".join(said).strip()

        if not calls:
            if text or not said:
                # A coding turn that changed files: the project's check runs
                # first, and a failure goes back to it to fix (mind/coding.py).
                room = _round + 1 < rounds
                failed = coding.final_check(room=room) if said else ""
                if said and not failed:
                    # checks pass: a second look at the change against what was asked (mind/review.py)
                    failed = coding.final_review(request, model, room=room)
                if failed:
                    payload["messages"].append({"role": "assistant", "content": message.get("content") or text})
                    payload["messages"].append({"role": "user", "content": failed})
                    _last_raw["rounds_fed"] = True     # told something mid-turn: not a training example
                    continue
                if (not reply_nudged and not notes_round and _round + 1 < rounds
                        and coding.reply_notes(payload, message.get("content") or text)):
                    reply_nudged = _last_raw["rounds_fed"] = True
                    continue
                if said:
                    _last_raw["rounds_final"] = text
                    return " ".join(said).strip()
                # Nothing usable and nothing to call: the model has finished
                # but said nothing. One more attempt with tools removed,
                # asked for the answer if a tool already brought one back.
                nudge = _ANSWER_WITH_IT if _last_raw["exchanges"] else _SAY_WHAT_YOU_DID
                forced = _force_prose(payload, on_text, on_sentence, nudge=nudge) or ""
                _last_raw["rounds_final"] = forced.strip() or None
                return forced

            # The round after a tool came back empty. Only the preamble
            # from before the call ("let me ask Claude") was said, so
            # returning that would end the turn without the result ever
            # being passed on. Ask once more, tools removed, for the answer.
            logbook.warn("llm", "the round after %s said nothing - asking once more for the answer",
                         ", ".join(sorted(_last_raw["called"])) or "a tool")
            coding.final_check(room=False)      # a coding turn's check still runs, for the record
            more = _force_prose(payload, on_text, on_sentence, nudge=_ANSWER_WITH_IT)
            if more:
                said.append(more)
                _last_raw["rounds_final"] = more.strip() or None
            return " ".join(said).strip()

        # The thinking that led here gets told what it decided. Only if
        # this run actually thought - a run with no scratchpad added no
        # entry, and the names would land on the previous round's.
        if _last_raw["thinking"] and _last_raw["thinking"][-1].get("run") is None:
            _last_raw["thinking"][-1]["run"] = _round
            _last_raw["thinking"][-1]["called"] = [
                _call_label(c.get("function") or {}) for c in calls
            ]

        # Echo the assistant turn back verbatim - dropping it breaks the
        # pairing between tool_call_id and result.
        payload["messages"].append({
            "role": "assistant",
            "content": message.get("content") or "",
            "tool_calls": calls,
        })
        _last_raw["rounds"].append({"role": "assistant", "content": text or "", "tool_calls": calls})
        _last_raw["round_runs"].append(_round)

        # Held speech (llm/turns.py): a turn that calls a tool gets no second
        # look, so what she said before the call ("let me check") is spoken
        # now, not after the tool - or after its approval popup - comes back.
        release = getattr(on_sentence, "release", None)
        if release:
            release()

        for call in calls:
            function = call.get("function", {})
            name = function.get("name", "")
            arguments = function.get("arguments", "{}")
            _last_raw["called"].add(name)
            logbook.info("tools", "%s(%s)", name, str(arguments)[:300])
            livefeed.emit("tool", name=name, args=" ".join(str(arguments).split())[:300])

            # Only what this turn was offered. A model can name any tool
            # it has heard of - from the prompt, from history - and a
            # stream-chat turn's narrow list means nothing if a name
            # outside it still runs.
            offered = {(t.get("function") or {}).get("name") for t in payload.get("tools") or ()}

            # Routing sends only the groups a turn seems to need. A tool
            # that was allowed but not sent - she knew its name from the
            # prompt or history - is attached and run, not refused. The
            # turn's ceiling still decides what "allowed" means.
            if name not in offered and tools.attach(name):
                offered.add(name)

            mine = turnctx.current().private and turnctx.current().speaker is None
            if name not in offered and mine and tools.switched_off(name):   # only he hears what's switchable
                result = (f"Error: {name} is switched off. Tell the user; they can switch it on "
                          f"in the tools pane (Tab twice) and ask again.")
            elif name not in offered:
                result = f"Error: {name} isn't available right now."
                logbook.warn("tools", "refused %s - not offered this turn", name)
            else:
                turnctx.current().prompt = payload["messages"]
                coding.before_call(name, arguments)
                # too big for the prompt: the whole of it kept in a file, a preview here (llm/compact.py)
                result = compact.fit_result(name, tools.call(name, arguments))
                result = coding.after_call(name, arguments, result)
            livefeed.emit("tool_result", name=name,
                          result=result if len(result) <= 200 else result[:197] + "...")
            logbook.info("tools", "%s -> %s", name, str(result)[:300])
            _last_raw["exchanges"].append(
                {"name": name, "arguments": arguments, "result": result}
            )
            turnctx.current().exchanges.append(
                {"name": name, "arguments": arguments, "result": result})

            _log_tool_call(name, result)

            payload["messages"].append({
                "role": "tool",
                "tool_call_id": call.get("id", ""),
                "name": name,
                "content": result,
            })
            _last_raw["rounds"].append({"role": "tool", "tool_call_id": call.get("id", ""),
                                        "name": name, "content": result})

        # nearly out of rounds: said where it's read next. Only in the prompt, so the
        # turn's record (training examples, a step's Changes tab) keeps the tool's own words
        note = coding.rounds_left(rounds - _round - 1, rounds, payload)
        if note and payload["messages"][-1].get("role") == "tool":
            payload["messages"][-1]["content"] = f"{payload['messages'][-1]['content']}{note}"

        # more_tools, or a hidden tool called by name, attached a group:
        # the next round gets the longer list.
        routed = tools.refresh()

        if routed is not None and payload.get("tools"):
            payload["tools"] = routed

        # look_at_screen has no way to put an image in a tool result -
        # the field is a string - so it stashes the capture and we hand
        # it over here as a user turn instead. A text-only model will
        # reject this payload, and the error says so plainly rather than
        # us pretending she looked.
        label = vision.label()
        image = vision.take()

        if image:
            _last_raw["rounds_image"] = True
            payload["messages"].append({
                "role": "user",
                "content": [
                    {"type": "text",
                     "text": f"(Here is {label} you asked for.)"},
                    {"type": "image_url", "image_url": {"url": image}},
                ],
            })

    # Out of rounds, in the middle of a job or stuck in a call loop: she's
    # told it was the limit, so she says what's done and what's left
    # instead of inventing a reason she stopped ("the file didn't load").
    # The limit is the limit: nothing sends her back for more this turn
    # (llm/turns.py), she says so and he can say carry on.
    # A coding turn's check still runs, for the record (mind/coding.py).
    coding.final_check(room=False)
    # A game's or job's own budget (turnctx max_rounds) running out is its
    # turn ending as planned: that keeps the old quiet ending.
    if turnctx.current().max_rounds:
        if said:
            return " ".join(said).strip()
        forced = _force_prose(payload, on_text, on_sentence) or ""
        _last_raw["rounds_final"] = forced.strip() or None
        return forced
    _last_raw["out_of_rounds"] = True
    logbook.info("tools", "out of tool rounds (%d) - asking for where it got to", rounds)
    forced = _force_prose(payload, on_text, on_sentence, nudge=_out_of_rounds(rounds)) or ""
    # not an answer to keep for training: it was said to a note the trainer never sees
    _last_raw["rounds_final"] = None
    return " ".join(said + [forced]).strip() if said else forced


def _log_tool_call(name, result):
    """Surface tool use in the conversation, so it's never a mystery why
    a reminder appeared or where a fact came from."""
    try:
        import ui
    except Exception:
        return

    summary = result if len(result) <= 160 else result[:157] + "..."
    ui.add_message("system", f"{name}() -> {summary}")


def _why_empty():
    """Best explanation for a reply that came back with no words in it."""
    stop = interrupts.current()

    if stop.generating.is_set():
        return "you interrupted it, so generation was cut short"

    if stop.speaking.is_set():
        return (
            "playback was stopped mid-reply - if you didn't press HOME, "
            "barge-in is firing on its own voice. Check /barge and raise "
            "stt.barge_in_margin"
        )

    if _last_raw.get("reasoning") and not _last_raw.get("content"):
        return (
            "the model produced only reasoning and no answer - lower "
            "generation.reasoning in agent.json, or raise max_tokens"
        )

    if _last_raw.get("ran_out"):
        limit = _last_raw.get("round_limit") or _last_raw.get("tool_rounds", 0)
        where = ("its own round limit" if turnctx.current().max_rounds
                 else "raise tools.max_rounds")
        return f"it used all {limit} tool rounds without answering - {where}, or the model is stuck in a loop"

    if _last_raw.get("exchanges"):
        # finished calling tools, then said nothing, even asked once more with tools taken away
        n = len(_last_raw["exchanges"])
        return (f"it made {n} tool call{'s' if n != 1 else ''}, then stopped without a word, "
                "even when asked again")

    if not _last_raw.get("deltas"):
        return f"{config.llm_backend_label()} streamed nothing at all - is the model still loaded?"

    return "the model returned no usable text"


def trace(answer=""):
    """This turn as it was worked out, for a project step's Changes tab: one
    entry a round, [{"think", "said", "calls": [{"name", "args", "result"}]}],
    then the reply it ended with. Read before the turn lets go of the model
    (core/assistant.py respond_to_job): the next turn starts these afresh."""
    def cut(text, n):
        text = str(text or "").strip()
        return text if len(text) <= n else text[:n - 3] + "..."

    out, by_id = [], {}
    runs = list(_last_raw.get("round_runs") or [])
    for entry in _last_raw.get("rounds") or []:
        if entry.get("role") == "assistant":
            calls = []
            for call in entry.get("tool_calls") or []:
                fn = call.get("function") or {}
                c = {"name": fn.get("name", "?"), "args": cut(fn.get("arguments"), 600), "result": ""}
                by_id[call.get("id", "")] = c
                calls.append(c)
            out.append({"run": runs[len(out)] if len(out) < len(runs) else None, "think": "",
                        "said": cut(entry.get("content"), 1500), "calls": calls})
        elif entry.get("role") == "tool" and entry.get("tool_call_id", "") in by_id:
            by_id[entry["tool_call_id"]]["result"] = cut(entry.get("content"), 400)
    last = ""
    for t in _last_raw.get("thinking") or []:
        round_ = next((r for r in out if t.get("run") is not None and r["run"] == t.get("run")), None)
        if round_ is not None:
            round_["think"] = cut(t.get("text"), 3000)
        else:
            last = cut(t.get("text"), 3000)        # the run that answered (or one that called nothing)
    for r in out:
        r.pop("run", None)
    if last or answer:
        out.append({"think": last, "said": cut(answer, 1500), "calls": []})
    return out


def _call_label(function):
    """get_datetime({}) as `get_datetime`, set_reminder(...) with its
    arguments, cut short: what she decided is only half the story
    without what she decided to ask for."""
    name = function.get("name", "?")
    args = " ".join(str(function.get("arguments") or "").split())

    if args in ("", "{}"):
        return name

    return f"{name}({args[:90]}{'…' if len(args) > 90 else ''})"


def _generate(payload, on_text=None, on_sentence=None):
    """One completion, streamed or not depending on who's listening."""
    if on_text or on_sentence:
        narrator = _Narrator(on_text, on_sentence)
        _chat_completion(payload, narrator)

        return narrator.finish()

    return _content(_chat_completion(payload))
