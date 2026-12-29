"""One turn end to end (ask), the thought log record, and the prompt budget for /context.

Part of the llm package (it was one llm.py); see llm/__init__.py.
"""

import hashlib
import json
import time
from datetime import datetime

import config
from core import history
from life import clothes_words, gestures
from web import livefeed
from core import lmstudio
from core import logbook
from mind import mood
from mind import longterm
from life import reminders
import tools
from core import transcript
from core import turnctx
from mind import websearch
from voice import hearing

from . import claims, session
from .prompts import _calibration_note, _previous_user_text, build_generation_params, build_memory_prompt, build_self_prompt, build_tools_prompt, turn_prompt, with_live
from .replay import _demonstration, _has_tool_example, _replay, _strip_leading_timestamps, _timestamped
from .rounds import _generate, _log_tool_call, _tool_rounds, _why_empty
from .second_look import (_LOOK_ONLY, _look_key, _paired,
                          _adaptive_on, _calibrate, _IN_ITS_PLACE, _ONLY_WHAT_CHANGED, _follow_through, _ground,
                          _planned_not_called, _planned_step, _promised_action, _rethink, _second_look_for,
                          _vote, takes_over, turn_steps)
from .streaming import _last_raw

# what a turn of yours gets when the model said nothing at all (mind/thoughtlog.py knows it too)
FALLBACK = "...sorry, I got tangled up there. Say that again?"


# How a server says the model itself can't take tools, as opposed to one
# tool call going wrong. Only these switch tools off for the session.
_NO_TEMPLATE_SIGNS = ("template", "jinja", "not support", "unsupported", "doesn't support",
                      "does not support", "tools param requires")



# Tools that only look: a turn that called nothing else and then stopped on a
# promise can be sent back to finish, since nothing it did would happen twice.
FOLLOW_PASSES = 6       # times she's sent back to finish a step she announced


def _path_of(arguments):
    """The path a tool call named. Its arguments come as the model sent them:
    a JSON string, usually, or already a dict."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError:
            return ""
    return str(arguments.get("path") or "") if isinstance(arguments, dict) else ""

def _no_tool_template(error):
    text = str(error).lower()
    return "tool" in text and any(sign in text for sign in _NO_TEMPLATE_SIGNS)


def _window():
    """The context length, asked for at most once a minute - it's an
    HTTP round trip, and it only changes when a model is reloaded. One
    cache for the turn and its rounds (llm/compact.py)."""
    from . import compact

    return compact.window()


def _record_thoughts(user_text, answer, started, source=None, model="",
                     prompt_hash="", extra_flags=()):
    """This turn's scratchpad, to the thought log.

    Every turn that thinks lands here, remembered or not: a scheduled
    job, a game move and stream chat too, each under its own source
    (job:<name>, chat:<where>...), so whatever a model reasoned can be read
    back. Turns from outside never feed her lessons (reflect.py keeps them
    out). Never raises: the log is for reading later, and a failed write
    must not cost the reply in front of him now.
    """
    try:
        from mind import thoughtlog

        rounds = _last_raw.get("thinking") or []

        # A turn with token data is worth keeping even when the model
        # didn't think - the confidence of the answer is the point. So is
        # one already flagged (self-copy reads her words alone, any model).
        if not rounds and not _last_raw.get("tokens") and not extra_flags:
            return

        # In the order they were called, with repeats, which is what the
        # scratchpad will be talking about. _last_raw["called"] is a set.
        called = [x["name"] for x in _last_raw.get("exchanges") or []]

        try:
            known = tools.names()
        except Exception:
            known = []

        from .streaming import request_for

        runs = _last_raw.get("tokens") or []
        flags = thoughtlog.record(
            user_text, rounds, answer,
            source=source or turnctx.current().source,
            tools=called,
            seconds=time.monotonic() - started,
            mood=mood.bands(),
            results=[x.get("result", "") for x in _last_raw.get("exchanges") or []],
            known_tools=known,
            tokens=runs,
            requests=[request_for(run) for run in runs],
            agent=config.AGENT_NAME,
            model=model,
            prompt_hash=prompt_hash,
            extra_flags=extra_flags,
        )
        livefeed.emit("flags", flags=flags or [])
    except Exception:
        logbook.exception("llm", "thought log write failed")


def _self_copy(answer, said):
    """The thought log's self-copy flag for this reply, against her last few
    in history (this turn isn't in it yet), or []. mind/selfcopy.py."""
    try:
        from mind import selfcopy

        past = [m.get("content") for m in history.recent()
                if m.get("role") == "assistant" and isinstance(m.get("content"), str)]
        found = selfcopy.flag(selfcopy.measure(answer, past, said))
        return [found] if found else []
    except Exception:
        logbook.exception("llm", "self-copy check failed")
        return []


def prompt_budget(text="hello"):
    """What a turn would send, in rough tokens, part by part - built the
    same way ask() builds it, without sending. For /context, and for
    the moment a request starts failing and the question is "how big
    has this got".
    """
    past = history.recent()
    system, live = turn_prompt(text, past)
    replayed = []

    for m in past:
        replayed.extend(_replay(m))

    roleplay = session.roleplay()
    demo = (_demonstration() if session._tools_supported and not roleplay and not _has_tool_example(replayed)
            else [])
    specs = ((tools.specs(only=tools.roleplay_names()) if roleplay else tools.specs(query=text, quiet=True))
             if session._tools_supported else [])
    every = len(tools.specs()) if session._tools_supported else 0
    memory_block = build_memory_prompt(text)
    tools_block = build_tools_prompt()
    self_block = build_self_prompt(text)

    try:
        from mind import situation

        situation_block = situation.block()
    except Exception:
        situation_block = ""

    from .prompts import _profile

    profile_block = _profile(True)
    whole = system + live
    parts = {
        "persona + rules": lmstudio.estimate_tokens(whole) - lmstudio.estimate_tokens(memory_block) - lmstudio.estimate_tokens(tools_block) - lmstudio.estimate_tokens(self_block) - lmstudio.estimate_tokens(situation_block) - lmstudio.estimate_tokens(profile_block),
        "profile of who you're talking to": lmstudio.estimate_tokens(profile_block),
        "situation (live)": lmstudio.estimate_tokens(situation_block),
        "memory (facts + preferences)": lmstudio.estimate_tokens(memory_block),
        "lessons, recipes, projects + past sessions": lmstudio.estimate_tokens(self_block),
        "tools nudge": lmstudio.estimate_tokens(tools_block),
        f"tool schemas ({len(specs)} of {every} sent)": lmstudio.estimate_tokens(specs),
        "tool example": lmstudio.estimate_tokens(demo),
        f"history ({len(past)} turns + summary)": lmstudio.estimate_tokens(replayed),
    }
    total = sum(max(0, v) for v in parts.values())

    return parts, total, lmstudio.context_length()


def _tool_steps(answer):
    """(the tool rounds, her answer after them) for a training example, or
    None when the reply on screen isn't exactly those rounds' words: put
    right by a second look or a follow-through, stopped partway, or a
    screenshot handed in, which an example can't hold."""
    rounds, final = _last_raw.get("rounds") or [], _last_raw.get("rounds_final")
    if not rounds or not final or _last_raw.get("rounds_image") or _last_raw.get("rounds_fed"):
        return None
    said = [m["content"] for m in rounds if m.get("role") == "assistant" and m.get("content")]
    if _strip_leading_timestamps(" ".join(said + [final]).strip()) != answer.strip():
        return None
    return [dict(m) for m in rounds], _strip_leading_timestamps(final).strip()


def _followed_steps():
    """A turn she was sent back on (a follow-through, a second look that
    wanted tools), as an example of what she should have done the first time,
    or None: (rounds, answer, first_reply, first_rounds). The rounds are every
    call of every pass, in order, without the note that sent her back; a read
    she was told to repeat ("read it again first") goes once, unless something
    was changed in between. first_reply is what she said before she was sent
    back, with the calls before it: a reply not to give. None when any pass
    was stopped, ran out of rounds, failed, or took a screenshot."""
    chain = _last_raw.get("chain")
    if not chain or not chain.get("passes") or chain.get("broken"):
        return None
    parts = [chain["first"]] + chain["passes"]
    last = chain["passes"][-1]
    if not last.get("final") or any(p.get("image") for p in parts) or _last_raw.get("out_of_rounds") \
            or _last_raw.get("rounds_fed"):
        return None
    out, looked, carry = [], set(), ""
    for part in parts:
        for m, pairs in _paired(part.get("rounds") or []):
            calls, kept = [], []
            for c, got in pairs:
                key = _look_key(c)
                if key[0] in _LOOK_ONLY:
                    if key in looked:
                        continue                     # the same look again: once is what it should have been
                    looked.add(key)
                else:
                    looked.clear()                   # something changed: a look after it is new
                if got is None:
                    return None                      # a call without its result: not a whole turn
                calls.append(c)
                kept.append(got)
            text = (carry + " " + str(m.get("content") or "")).strip()
            if calls:
                out.append(dict(m, content=text, tool_calls=calls))
                out += kept
                carry = ""
            else:
                carry = text                         # her words before a dropped look go with the next call
    # (no calls at all: sent back, she answered in words - "I can't do that from
    # here" - and that answer, not the stall and it glued together, is the reply)
    first = chain["first"]
    first_reply = str(first.get("final") or "").strip()
    return out, _strip_leading_timestamps(last["final"]).strip(), first_reply, [dict(m) for m in first.get("rounds") or []]


def _heard(send, payload, *args):
    """Send the turn; if the server turned the recording away, once more
    as words only (hearing.drop says so in the log)."""
    try:
        return send(payload, *args)
    except RuntimeError as e:
        if not hearing.drop(payload, e):
            raise
        _log_tool_call("hearing", "the server wouldn't take the recording, sent the words only")
        return send(payload, *args)


def _routing_query(text, tools_allowed):
    """What routing picks the tool groups by, or None to send every allowed tool.

    A job (a project's work step, a scheduled job) has a short tool list picked
    for it, and all of it goes: routed on a long step prompt, a step told about
    ask_bigger_model found it hidden ("hidden: Ask a bigger model")."""
    if tools_allowed is not None and turnctx.current().job:
        return None
    return text


def ask(text, model, on_text=None, on_sentence=None,
        context=None, tools_allowed=None, remember=True, source=None):
    """One turn, inside a turnctx turn (see _ask for the turn itself)."""
    with turnctx.ensure(source=source or "typed"):
        return _ask(text, model, on_text=on_text, on_sentence=on_sentence, context=context,
                    tools_allowed=tools_allowed, remember=remember, source=source)


def _ask(text, model, on_text=None, on_sentence=None,
         context=None, tools_allowed=None, remember=True, source=None):
    """One turn. Returns the finished reply.

    Runs inside a turnctx turn: the caller's if it began one (a job or a
    Discord turn, carrying its passes), otherwise a new one.

    on_text receives visible text as it streams, for the screen.
    on_sentence receives each complete sentence, for the voice. Pass
    neither and this is the blocking request it always was, which is
    what the reminder scanner wants - it has no screen to draw on.

    The last three arguments are for a turn that did not come from the
    person sitting at the keyboard - stream chat is the reason they
    exist - and they are deliberately separate switches rather than one
    "untrusted" flag, because they defend different things:

      context        replaces the stored conversation. A stranger's turn
                     must not see Ryan's history, and Ryan's history must
                     not be built out of strangers' turns.
      tools_allowed  narrows the tool list to names that are safe for
                     whoever is asking.
      remember       False keeps the turn out of history and the
                     transcript entirely, so a hostile message can't be
                     replayed into a later prompt. Today proved how much
                     weight stored turns carry; a poisoned one would
                     carry the same.

    source labels the turn in the thought log when it didn't come from
    the keyboard or the mic - a reminder firing says "reminder". Left
    None, it's the running turn's (turnctx), or "typed".
    """

    now = datetime.now()
    started = time.monotonic()
    _last_raw["thinking"] = []
    _last_raw["tokens"] = []
    # This turn's tool calls. Only the tool rounds reset these, so a turn
    # without tools kept the last turn's: saved into this turn's history,
    # and read as "a tool was called" by the second look and held speech.
    _last_raw["exchanges"] = []
    _last_raw["called"] = set()
    _last_raw["out_of_rounds"] = False   # the same: only the tool rounds set it
    _last_raw["rounds_fed"] = False      # a coding turn's failed check put to it (mind/coding.py): the whole turn
    _last_raw["chain"] = None            # a sent-back turn's passes (second_look._follow_through)
    _last_raw["steps"] = []           # follow-throughs, in order (second_look._note_step)
    _last_raw["steps_said"] = ""

    past = [] if context is not None else history.recent()
    turn = turnctx.current()
    turn.private = context is None
    # A fresh turn starts clean. A stream-chat turn starts marked: its
    # words are a stranger's from the first token. A job turn also comes
    # with a context (an empty one), but it isn't stream chat: it starts
    # marked only when its prompt carries someone else's words (a game's
    # chat, a script's output; respond_to_job's outside), and clean when
    # it's yours (a project's work step, a scheduled job's own prompt).
    if context is None:
        turn.seen = None
    elif turn.job:
        turn.seen = turn.outside
    else:
        turn.seen = "stream chat"
    turn.read_local = False
    turn.lessons = []
    turn.skills = []
    # A turn from stream chat never sees her notes on Ryan's
    # conversations - "last time" is his business, not the room's.
    # live: what changes every turn, in front of the latest message so the
    # system prompt stays the same and the server can reuse it
    # (llm.stable_prompt); "" when that's off.
    system, live = turn_prompt(text, past, private=context is None)
    messages = [{"role": "system", "content": system}]

    if context is None:
        _calibration_note["text"] = ""  # read once, by the prompt just built

    # get_messages_full() keeps each message's stored timestamp, so
    # the model can see how much time passed between past turns too,
    # not just how old the newest message is.
    replayed = []

    for m in past:
        replayed.extend(_replay(m))

    if context is not None:
        replayed = list(context)

    # Ahead of history, so it reads as the oldest thing in the window
    # and anything real that follows takes precedence over it. Not on a
    # game's turn (clock off): its worked example is "what day is it?",
    # and a game turn starts with no history, so that question was the
    # only conversation she saw - and she answered it, every turn.
    roleplay = session.roleplay()   # tools.roleplay: her clothes and toys only, no example, no nudge
    if session._tools_supported and not roleplay and not _has_tool_example(replayed) and turnctx.current().clock:
        messages.extend(_demonstration())

    messages.extend(replayed)

    # Folded into the *user* turn's content rather than a second
    # "system" message - some chat templates (Jinja-based, incl. this
    # one) hard-require system to be the first and only system-role
    # message, and raise a template error if another one shows up
    # anywhere else in the list.
    #
    # Only needed when tools are unavailable: with tools, the model calls
    # web_search itself instead of needing the phrase "web search" in
    # your sentence.
    user_content = text

    if not session._tools_supported and not roleplay and websearch.looks_like_search(text):
        query = websearch.extract_query(text)
        results = websearch.search(query)
        search_block = websearch.format_results(query, results)
        user_content = f"{search_block}\n\n{text}"

    # Said out loud with stt.send_audio on and a model that can hear: the
    # recording goes with the words (voice/hearing.py). Words only otherwise.
    # Taken off the turn as it's used: a second ask inside the same turn
    # (some other question entirely) mustn't get this recording too.
    recording, turn.recording = turn.recording, None
    # A file sent with the message (core/attachments.py): this request only,
    # and the history keeps just a line. A document (a PDF, a text file) is
    # outside content: the turn counts as having read some, so her tools ask
    # before acting on it and "allow all" steps aside - it could be anyone's
    # words. A picture you send is yours, like what you type: you send her
    # screenshots all the time, and every edit asking again over one was the
    # wrong trade (2026-12-01).
    attached, turn.attachment = turn.attachment, None
    if attached is not None:
        from core import attachments

        if attached.kind != "image":
            turn.seen = turn.seen or f"a file you sent ({attached.name})"
        body = attachments.content(user_content, attached)
    else:
        body = hearing.content(user_content, recording)
    # The turn's note goes in front of the words (and of the line saying a
    # recording is attached). Only on this message, and only in the request:
    # history.add_message below stores what was said, so the note never
    # piles up turn after turn.
    messages.append(_timestamped("user", with_live(live, body), now))
    # The same message as /good would keep it: the words and that a file was
    # sent, never the file or a document's text (core/attachments.py).
    kept_user = (_timestamped("user", with_live(live, f"{user_content}\n{attached.marker()}"), now)
                 if attached is not None else None)

    # Use whatever is loaded now rather than what was loaded at startup.
    # Unloading a model to free VRAM and loading another is a normal
    # thing to do mid-session, and it used to mean every subsequent turn
    # asked for a model that wasn't there.
    swapped = lmstudio.take_change()

    if swapped:
        logbook.info("llm", "model changed to %s", swapped)
        _log_tool_call("model", f"LM Studio is now running {swapped}")

    payload = {
        "model": lmstudio.model or model,
        "messages": messages,
    }

    payload.update(build_generation_params(payload["model"]))

    # Adaptive thinking: a modest budget up front, a deeper second look
    # only if the answer comes out shaky. The messages are copied now,
    # before tool rounds append to them, so a rethink asks the same
    # question afresh rather than continuing the first attempt.
    adaptive = _adaptive_on(remember)
    base_messages = list(messages)

    # Held speech: her sentences wait until the reply has had its second
    # look, so a reply that gets corrected is never half-said and only the
    # one she settles on is spoken. Once a tool is called there's no second
    # look, and from then on she speaks as she goes. Held or not, it knows
    # whether any of this turn has been heard.
    speech = (_HeldSpeech(on_sentence, hold=adaptive and getattr(config, "ADAPTIVE_HOLD_SPEECH", True))
              if on_sentence else None)

    if adaptive and config.ADAPTIVE_FIRST_BUDGET >= 0:
        payload["reasoning_budget_tokens"] = int(config.ADAPTIVE_FIRST_BUDGET)
    elif (turnctx.current().job and getattr(config, "LLM_BACKEND", "") == "llama"
          and getattr(config, "ADAPTIVE_JOB_BUDGET", 1024) >= 0):
        # A job or game turn gets no second look, so nothing else bounds
        # its thinking - and minutes of silent thinking is what a stalled
        # game turn looks like from outside.
        payload["reasoning_budget_tokens"] = int(config.ADAPTIVE_JOB_BUDGET)

    # The live monitor's view of the turn's start. Chat turns pass a
    # context of their own, which is how they're told apart here.
    gestures.new_turn()
    livefeed.emit("turn", text=text,
                  source=source or ("chat" if context is not None else turnctx.current().source),
                  guest=bool(getattr(turnctx.current(), "speaker", None)))    # not the owner: the portrait won't undress for them
    # portrait.clothes "both": your words count too. After the prompt is built, so the
    # model answers from what it had on when you said them
    clothes_words.from_user(text, source or ("chat" if context is not None else ""))
    livefeed.emit("server", model=payload["model"], backend=getattr(config, "LLM_BACKEND", ""))
    # Roleplay mode: only her clothes, and her toys when one's running; none, and
    # it's a plain reply. Routing and its sticky groups sit it out.
    kept = tools.specs(only=tools.roleplay_names()) if session._tools_supported and roleplay else None
    use_tools = session._tools_supported and (kept is None or bool(kept))

    if use_tools:
        # Sticky groups follow your conversation: a turn counts when it
        # joins your history (typed, spoken, Discord, a reminder firing),
        # not stream chat, jobs or the greeting.
        if kept is None:
            tools.begin_turn(track=context is None and remember)
        payload["tools"] = kept if kept is not None else tools.specs(only=tools_allowed,
                                                                     query=_routing_query(text, tools_allowed),
                                                                     previous=_previous_user_text(replayed))

    # Measured with the tools in: they're sent with every request. (It was
    # measured before they were added, and the context bar read ~12k on a
    # turn self_status put at ~21k.)
    livefeed.emit("context", used=lmstudio.estimate_tokens(payload), window=_window())

    try:
        livefeed.emit("mood", **mood.portrait_state())
    except Exception:
        pass

    if use_tools:
        try:
            answer = _heard(_tool_rounds, payload, model, on_text, speech)
        except RuntimeError as e:
            if "image" in str(e).lower() or "vision" in str(e).lower():
                if getattr(config, "LLM_BACKEND", "") == "llama":
                    fix = ("llama-server was started without the model's vision "
                           "adapter - put its mmproj GGUF next to the model (or "
                           "set MMPROJ in server/llama/server.env) and restart it")
                else:
                    fix = "load a vision model in LM Studio"

                raise RuntimeError(
                    f"This model can't accept images - {fix}, or turn vision "
                    f"off in agent.json. ({e})"
                ) from e

            if "tool" not in str(e).lower():
                raise

            payload.pop("tools", None)
            payload["messages"] = messages

            if _no_tool_template(e):
                # This model has no tool template. Drop tools for the rest
                # of the session and retry the same turn without them, so
                # the user sees an answer rather than an error.
                session._tools_supported = False
                _log_tool_call(
                    "tools", "unsupported by this model - using keyword triggers"
                )
            else:
                # Anything else that mentions tools ("failed to parse tool
                # call arguments") is one bad generation, not the model:
                # this turn goes without, the next one gets them back.
                logbook.warn("llm", "tool round failed, answering this turn without tools: %s", e)
                _log_tool_call("tools", "that went wrong, answering without tools this once")

            if speech:
                speech.forget()     # the failed attempt's sentences: only the retry's are hers

            answer = _heard(_generate, payload, on_text, speech)
    else:
        answer = _heard(_generate, payload, on_text, speech)

    answer = _strip_leading_timestamps(answer)

    if not answer.strip():
        # This used to be a bare apology, which told nobody anything.
        # An empty reply has a small number of distinct causes and the
        # app knows which one it hit, so say so.
        reason = _why_empty()
        logbook.warn("llm", "empty reply: %s | deltas=%s content=%s reasoning=%s rounds=%s",
                     reason, _last_raw.get("deltas"), _last_raw.get("content"),
                     _last_raw.get("reasoning"), _last_raw.get("tool_rounds"))
        if _last_raw.get("thinking"):
            reason += " - /thoughts shows what it was thinking"

        # A job (a project's work step, a game turn, a cron job) gets neither:
        # nobody asked her anything, so "say that again?" is said to no one,
        # and its tool calls already did and reported the work. Its empty
        # message is dropped from the screen (ui.end_message); the log has why.
        if not turnctx.current().job:
            _log_tool_call("empty reply", reason)
            answer = FALLBACK

    # A turn that called tools is never re-run: a second pass could set
    # the reminder twice or write the file twice. Nor is the fallback
    # apology - there's nothing there to double-check.
    second = None
    kept_promise = False
    # Sent back, she writes the reply again and it takes the first one's place,
    # or it's added after it (second_look.takes_over).
    said_since = None       # where what she said after being sent back begins, if she was

    # Only looking (reading a file, listing a folder) and then announcing the
    # change and stopping is the same stall: nothing could be done twice by
    # going on. A turn that changed anything is never re-run.
    # Up to FOLLOW_PASSES times: she reads the files when sent back, and then
    # stops again on "let me fix it:" - reading was never the job.
    checked = 0             # how much of the answer earlier passes already looked at
    read = set()            # every file she's read this turn: all of it goes back with her
    for _pass in range(FOLLOW_PASSES):
        looked_only = all(e.get("name") in _LOOK_ONLY for e in _last_raw.get("exchanges") or [])
        # only what she said since she was last sent back: a short answer after
        # it ("I can't open that from here") left the first promise in the reply's
        # closing stretch, and sent her back for it again, up to six times
        promise, said_where = _promised_action(answer[checked:]), "your reply ended with"
        if not promise and not _pass and getattr(config, "FOLLOW_THROUGH", True) and payload.get("tools"):
            # her thinking decided on the step in plain words ("let me read both
            # files first") and the turn ended with nothing called: the same stall
            offered_now = {(t.get("function") or {}).get("name") for t in payload.get("tools") or []
                           if isinstance(t, dict)} - {None}
            promise = _planned_step(_last_raw.get("thinking"), offered_now, _last_raw.get("exchanges"))
            said_where = "your thinking decided to"
        if _last_raw.get("out_of_rounds"):
            break           # she ran out of steps and said so: the limit stands (llm/rounds.py)
        # Not in roleplay mode: "I'm going to make you..." is the scene, and
        # the note that sends her back is about files and edit_file, which a
        # roleplay turn doesn't have (only her clothes, and toys when one's running)
        if not (remember and payload.get("tools") and looked_only and not roleplay
                and getattr(config, "FOLLOW_THROUGH", True) and promise):
            break
        # She said she'd do it and stopped. Do it - no prefix, the reply
        # already said what's coming. Unless nothing she has does it: then
        # one honest line, not some other tool for the sake of calling one.
        _log_tool_call("follow-through", f"{'planned' if said_where.startswith('your thinking') else 'said'} "
                                         f"\u201c{promise}\u201d but called nothing - doing it now")
        livefeed.emit("rethink", step="done", outcome="follow-through: promised a step, taking it")
        read |= {_path_of(e.get("arguments")) for e in _last_raw.get("exchanges") or []
                 if e.get("name") == "read_file"} - {""}
        # Sent back once already and answered in words again: this time her
        # first step has to be a call (the game.js loop - read, describe the
        # fix, "Say no more; I'm going to update it", again and again).
        # The first send-back can still end in "I can't do that from here".
        force = _pass > 0
        if force:
            _log_tool_call("follow-through", "sent back again and still no call - her next step has to be one")
        take = takes_over(answer[checked:], speech, promised=said_where.startswith("your reply"))
        start, checked = checked, len(answer)
        answer = _follow_through(
            payload, base_messages, answer, model, on_text, speech, "",
            f"(Not from {config.USER}, and nothing new has been said: {said_where} "
            f"\u201c{promise}\u201d but you didn't do it. "
            + (f"What you read ({', '.join(sorted(read))}) is above: work from it, and don't read it again "
               "unless you've changed it since. " if read else "")
            + ("You've been sent back before and answered in words again, so this time start with "
               "the tool call itself. " if force else "")
            + "Do the whole job now with your tools: if it means changing a file, change it "
            "(edit_file or write_file), don't stop at reading it or describing the change. "
            + ("" if force else "If none of your tools does it, don't reach for a different one - say "
               "in a sentence that you can't do that from here. ")
            + (_IN_ITS_PLACE if take else
               "Your reply is already out, so don't repeat any of it: once "
               "it's done, say in a sentence or two what you changed.") + ")",
            force_call=force, take=take, start=start)
        checked = _last_raw.pop("went_on", checked)
        said_since = checked if said_since is None else min(said_since, checked)
        kept_promise = True

    # Her thinking planned a tool ("let me call city__realiti_look") and she
    # called nothing: what the reply describes came from nowhere. Make the
    # call now and say what it really showed. Nothing ran, so nothing can
    # run twice.
    offered = {(t.get("function") or {}).get("name") for t in payload.get("tools") or [] if isinstance(t, dict)} - {None}
    planned = (_planned_not_called(_last_raw.get("thinking"), answer, offered, _last_raw.get("exchanges"))
               if remember and offered and not kept_promise and getattr(config, "FOLLOW_THROUGH", True) else "")
    if planned:
        take = takes_over(answer, speech)
        said_since = len(answer)
        _log_tool_call("follow-through", f"planned {planned} but called nothing - calling it now")
        livefeed.emit("rethink", step="done", outcome="follow-through: planned a tool, calling it")
        answer = _follow_through(
            payload, base_messages, answer, model, on_text, speech, "",
            f"(Not from {config.USER}, and nothing new has been said: your thinking planned to use "
            f"{planned}, but you didn't call it, so what your reply describes didn't come from it. "
            f"Call it now, and do anything else {config.USER} asked for in this message that isn't done yet, "
            "unless you decided against it. "
            + (f"{_IN_ITS_PLACE})" if take else
               "Then say in a sentence or two what it actually showed and what you did, and if that's not "
               "what you described, say so plainly. Your reply is already out: don't repeat it.)"),
            take=take)
        said_since = _last_raw.pop("went_on", said_since)
        kept_promise = True

    # Sent back or not: a send-back for one tool left "the email goes through" standing
    # with nothing sent (2026-12-25). Out of rounds: she's said what's left, and the limit
    # stands (llm/rounds.py)
    unbacked = (claims.unbacked(answer, _last_raw.get("exchanges"), text, since=answer[said_since:] if kept_promise else None)
                if remember and payload.get("tools") and not _last_raw.get("out_of_rounds")
                and not roleplay and getattr(config, "FOLLOW_THROUGH", True) else "")

    if unbacked:
        # She said she did it, or that it works, and the record says
        # otherwise. Back to it, out loud: do it now or own up.
        take = takes_over(answer, speech)
        _log_tool_call("follow-through", unbacked[0].upper() + unbacked[1:].split(". ")[0])
        livefeed.emit("rethink", step="done", outcome="follow-through: a claim the tools don't back")
        answer = _follow_through(
            payload, base_messages, answer, model, on_text, speech, "",
            f"(Not from {config.USER} - your own check: {unbacked} {_IN_ITS_PLACE if take else _ONLY_WHAT_CHANGED})",
            take=take)
        kept_promise = True

    if (adaptive and not kept_promise and not _last_raw.get("exchanges")
            and _last_raw.get("tokens")
            and answer != FALLBACK):
        how = _vote if _second_look_for(answer) == "vote" else _rethink
        try:
            second = how(payload, base_messages, answer, on_text, speech.say if speech else None,
                         held=bool(speech and speech.holding))
        except Exception:
            if speech:
                speech.release()    # the second look failed: the reply she wrote still gets said
            raise

    if speech and second and second.get("corrected"):
        speech.drop()       # the first reply was never said, and now never will be

    if second and second.get("wants_tools"):
        # She answered without looking, and the second look says she
        # should have. Go and look now, out loud, as a normal tool turn:
        # the first pass called nothing, so nothing runs twice.
        second = None
        take = takes_over(answer, speech)
        answer = _follow_through(
            payload, base_messages, answer, model, on_text, speech,
            "Hang on, let me check.",
            f"(Not from {config.USER} - your own second look: you can check this "
            "yourself with your tools instead of asking. Do it now. "
            + (_IN_ITS_PLACE if take else _ONLY_WHAT_CHANGED) + ")", take=take)

    first_answer = answer

    if second and second["corrected"]:
        # The answer she settled on takes the first one's place, on screen
        # and in history: glued on after it, she said nearly the same thing
        # twice, and then copied that from her own history. The thought log
        # still keeps both, side by side (below).
        answer = second["answer"]

    pre_calibration = answer
    spoken = _calibrate(answer, second, remember and source is None, on_text, speech)

    if spoken != answer and not (second and second["corrected"]):
        first_answer = spoken  # the log records what she said, hedge included

    answer = spoken
    extra_flags = []

    if remember and source is None and turn.private:
        answer, first_answer, extra_flags, checked = _ground(
            answer, first_answer, second, payload, base_messages, model, on_text, speech,
            already_hedged=spoken != pre_calibration)

        if checked:
            # The grounding check ran a tool turn: its calls are what the
            # thought log should show, not the vote's empty exchanges.
            second = None

    if speech:
        speech.release()        # every check is done: what she settled on is said

    if remember and source is None and turn.private and not turn.speaker and not turn.job \
            and not turn.remote:
        # Your own turn, offered for /good and /fix (training/dataset.py):
        # held in memory only, written nowhere unless you keep it.
        try:
            from training import dataset

            used = bool(_last_raw.get("exchanges")) or bool(turn.exchanges)
            # (sent back: the last pass's rounds alone aren't the turn, even when
            # its reply is the one on screen)
            steps, reply = (_tool_steps(answer) if used and not _last_raw.get("chain") else None) or (None, answer)
            first = None
            if _last_raw.get("chain"):
                # sent back and finished: kept as what she should have done,
                # with what she said first as the reply not to give
                followed = _followed_steps()
                if followed:
                    steps, reply, first_reply, first_rounds = followed
                    first = {"reply": first_reply, "rounds": first_rounds}
            dataset.note_turn(base_messages[0]["content"], replayed, kept_user or hearing.words_only(base_messages[-1]), reply,
                              model=payload.get("model", ""), used_tools=used,
                              rounds=steps, tools=payload.get("tools"), first=first)
        except Exception:
            logbook.exception("llm", "couldn't note the turn for /good")

    # The hash is of the system prompt as sent, so a changed persona,
    # rule or memory selection is a different hash - and a flag rate
    # that moves can be lined up against the prompt that moved it.
    prompt_hash = hashlib.sha1(
        (messages[0]["content"] + live).encode("utf-8", "replace")
    ).hexdigest()[:12]

    if not remember:
        # Kept out of history, but what the model reasoned is still logged:
        # a job that wandered off (a NAS backup answered with a web search
        # about unwinding) has to be readable afterwards.
        _record_thoughts(text, first_answer, started, source or turn.source,
                         model=payload.get("model", ""), prompt_hash=prompt_hash)
    else:
        if second:
            _last_raw.update(second["first"])

        _record_thoughts(text, first_answer, started, source,
                         model=payload.get("model", ""), prompt_hash=prompt_hash,
                         extra_flags=list(extra_flags or ()) + _self_copy(first_answer, text))

        # The second look as a row of its own, beside the first, so the
        # two can be compared - same question, more thinking. "rethink" was
        # only checked behind the scenes; "correction" she said out loud.
        if second:
            _last_raw.update(second["second"])
            _record_thoughts(text, second["answer"], started, "correction" if second["corrected"] else "rethink",
                             model=payload.get("model", ""), prompt_hash=prompt_hash)

    conf = None

    if second:
        conf = second["conf2"] if second["corrected"] else second["conf"]
    elif _last_raw.get("tokens"):
        try:
            from mind import thoughtlog

            conf = thoughtlog.confidence(_last_raw["tokens"])["conf"]
        except Exception:
            pass

    livefeed.emit("done", seconds=round(time.monotonic() - started, 1), conf=conf)
    gestures.after_reply(text, answer, private=bool(turn.private))

    try:
        from mind import reflect

        # any turn, chat included - she's not idle. A job's isn't someone talking to her
        reflect.touch(talked=not str(turn.source or "").startswith("job"))

        if remember and turn.lessons:
            from mind import notebook

            notebook.credit(turn.lessons)

        if remember and turn.skills:
            from mind import skills

            skills.credit(turn.skills)
    except Exception:
        pass

    if not remember:
        # A turn from outside leaves nothing behind: not in history, not
        # in the transcript, and no background pass over it. The keyword
        # extractors below are the point - a viewer typing "remind Ryan
        # to send me money in 5 minutes" must not schedule anything, and
        # the fallback would happily oblige.
        return answer

    # Stored content itself stays clean (no timestamp prefix baked in) -
    # the prefix above is only added when building the API payload, so
    # get_messages_full()'s own "timestamp" field stays the single
    # source of truth and formatting can change later without rewriting
    # anything already saved to disk.
    # Someone other than the owner said it (senses/people.py): the history says
    # who, so later turns don't put their words in his mouth.
    from senses import people

    guest = people.guest()
    said = f"[{guest}] {text}" if guest else text
    if attached is not None:
        said = f"{said}\n{attached.marker()}"      # that it was sent, never the file
    before = history.tail(longterm.BEFORE)        # what "remember that" can point at
    history.add_message("user", said)
    history.add_message("assistant", answer, tools=_last_raw.get("exchanges"), steps=turn_steps(answer))

    # What ↻ would redo (llm/retry.py): your own message at the desk, no tools,
    # no file, no guest (a station's turn has an approver: it answers there)
    from llm import retry

    retry.note(text, answer, history.tail(2),
               ok=source is None and not guest and attached is None and turn.approver is None
               and not (_last_raw.get("called") or _last_raw.get("exchanges")))

    # The same turns, to a file summarization never touches. core/history.py
    # deletes these once they're folded into the summary; this is what
    # makes "what did we decide last week" answerable.
    transcript.add("user", said)
    transcript.add("assistant", answer)
    history.maybe_summarize(model)
    history.save()

    called = _last_raw.get("called") or set()

    if turn.retry:
        # The same message again: what it says was already read for facts
        # and reminders the first time.
        return answer

    if source in ("reminder", "task"):
        # Her own reminder or task firing. Its text names a time ("6 PM daily
        # inbox sweep"), so the nets below read it as a new request and tried
        # to schedule it again. It's a note she wrote, not something you said.
        return answer

    if roleplay:
        # A scene isn't facts or reminders: the tool-less nets stay out of it
        # ("I'll never forget tonight" is not a fact to keep). You asking her
        # to remember something still counts.
        if "remember_fact" not in called and longterm.asked_to_remember(text):
            longterm.extract_in_background(model, text, answer, asked=True, before=before)
    elif not session._tools_supported:
        longterm.extract_in_background(model, text, answer)
        reminders.extract_in_background(model, text)
    elif not called & tools.SCHEDULES:
        # She will sometimes say "Got it, setting that for you!" without
        # ever calling set_reminder - a small model choosing to sound
        # helpful over being helpful, and it gets likelier as the tool
        # list grows. The failure is silent and total: a confident
        # confirmation, and nothing scheduled.
        #
        # So when a turn looks like a reminder request and no reminder
        # tool ran, the old keyword extractor gets a go at it. It
        # self-guards (nothing that isn't a reminder reaches the model,
        # and the model answers NONE when it isn't one), it does its
        # date arithmetic in the same timeutil everything else uses, and
        # it announces what it scheduled - so a caught one is visible
        # rather than quietly patched over.
        if reminders.looks_like_reminder(text):
            logbook.warn(
                "reminders",
                "claimed but never called set_reminder - falling back: %s",
                text[:120],
            )

        reminders.extract_in_background(model, text)

        # The same safety net for memory: you said "remember this" and she
        # answered without calling remember_fact (it happened: "Remember
        # this: your mind runs on UnraidTower's RX 7900 XT" got a warm reply
        # and nothing saved). The extraction pass looks at the turn, told
        # you asked, and keeps what you meant unless it's known already.
        if "remember_fact" not in called and longterm.asked_to_remember(text):
            logbook.info("longterm", "asked to remember, no remember_fact call - extracting: %s", text[:120])
            longterm.extract_in_background(model, text, answer, asked=True, before=before)

    return answer


class _HeldSpeech:
    """Her sentences for the voice, held back until the turn knows whether
    the reply stands (hold False: said as they come). Called like on_sentence.
    release() speaks what's held and lets the rest through; drop() throws it
    away for good (the reply was replaced); forget() throws it away and keeps
    holding (a retry); say() speaks past what's held. spoke: something was
    heard this turn (on_sentence gives False when it wasn't)."""

    def __init__(self, on_sentence, hold=True):
        self._on_sentence = on_sentence
        self._held = []
        self._open = not hold
        self.spoke = False

    @property
    def holding(self):
        return not self._open

    def say(self, sentence):
        if self._on_sentence(sentence) is not False:
            self.spoke = True

    def __call__(self, sentence):
        if not self._open and _last_raw.get("exchanges"):
            self.release()      # a tool was called: no second look, so no reason to wait
        if self._open:
            self.say(sentence)
        else:
            self._held.append(sentence)

    def release(self):
        held, self._held, self._open = self._held, [], True
        for sentence in held:
            self.say(sentence)

    def drop(self):
        self._held, self._open = [], True

    def forget(self):
        self._held = []
