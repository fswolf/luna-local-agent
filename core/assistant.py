"""One turn, from text to speech.

Both input paths end here - typed lines from the TUI and spoken turns
from push-to-talk - so the two behave identically. That matters more
than it sounds: before this they each had their own copy of "ask, then
print, then speak", and the copies drifted.
"""
import threading

import config
from llm import ask
from llm import rounds as llm_rounds
from voice.speech import record_audio, transcribe

from core import interrupts
from core import logbook
from core import safe
from senses import people
from voice import hearing
from voice import speech
from core import turnctx
import ui

# One turn at a time. Every Enter spawns its own worker, so without
# this a second message sent while she's still speaking would run
# alongside the first: two replies generating at once, both feeding the
# same audio device, and history written in whatever order they
# happened to finish.
_turn = threading.Lock()

# The Stop of whichever turn holds _turn: a new message from you cuts its
# reply short (and only its).
_holder = {"stop": None}


def _hold(stop):
    """Inside `with _turn`: this turn is the one a new message cuts off."""
    _holder["stop"] = stop


def _plugins_hear(text):
    """Your message reaches running plugins first - so a stop word stops a
    toy now, not after she's finished thinking about it."""
    try:
        import plugins

        plugins.user_text(text)
    except Exception:
        pass


def _heavy_from(speaker):
    """Heavy moments are about you: a guest's rough day isn't read as yours."""
    try:
        from mind.mood import heavy

        heavy.listening(speaker is None)
    except Exception:
        pass


def _note_mood(text, answer, model):
    """Her mood hears what Ryan says and what she answered. Deliberately
    not wired into respond_to_chat: a stranger in stream chat being sweet
    to her shouldn't move the same dial he does."""
    try:
        from mind import mood

        mood.note_exchange(text, answer, model)
    except Exception:
        pass  # decoration; never the reason a turn fails


def _drift_mood():
    """After every turn of yours, typed, spoken or from a station: the dials
    take their step home. It used to run only after typed turns (main.py),
    so a voice evening never drifted at all, only gained."""
    try:
        from mind import mood

        mood.note_turn()
    except Exception:
        pass  # decoration; never the reason a turn fails


def _gone(text=None, model=None):
    """mood.walk_away: has she walked away? None if she's here. Otherwise
    what she says: her one leaving line the first time, then "".

    By the time this runs, stop words have been heard (_plugins_hear
    comes first), and alarms and reminders never come through here, so
    those keep working. Your own message (text and model given) gets one
    small check for making up, which brings her back to answer it."""
    try:
        from mind import mood

        if not mood.away():
            return None

        if text is not None and mood.heard_while_away(text, model):
            return None

        return mood.leaving_line()
    except Exception:
        return None     # a sulk is never the reason a turn breaks


def _say_away(said):
    """Her leaving line at the desk, shown and spoken; after that, quiet."""
    if not said:
        ui.set_status(f"{config.AGENT_NAME} isn't talking right now")
        return

    ui.begin_message(config.AGENT_NAME.lower())
    ui.extend_message(said)
    ui.end_message()
    player = speech.Player()
    player.say(said)
    player.wait()
    ui.set_status("Idle")


def respond(text, model, source="typed", speaker=None, sink=None, approver=None, recording=None,
            attachment=None, retry=False, station=None):
    """Send a turn to the model and speak the reply as it arrives.

    Nothing here waits for the whole answer. Text appears on screen as
    it is generated and each finished sentence goes to the speaker
    immediately, so Luna starts talking about a sentence in rather than
    after the entire reply has been written.

    Turns are serialized. Sending a second message while she's still
    talking means you've moved on, so the previous reply stops being
    spoken - but it is still allowed to finish generating and stays on
    screen, the same bargain barge-in makes. Interrupting should cost
    you the audio, never the answer.

    speaker: someone other than the owner, recognised by voice or face
    (people.decide); None is the owner. Their name, pronouns and facts
    are used for the turn instead of his.

    sink: where the reply's sentences go instead of the PC's speakers (a
    relay station plays them on its own speaker). approver: who answers her
    permission questions for this turn (a station asks on its own screen).

    recording: what was said, as WAV bytes (hearing.clip), sent with the
    words when stt.send_audio is on and her model can hear; None otherwise.

    attachment: one file sent with the message (core/attachments.py), for
    this turn only.

    source: "typed", "voice" or "station". Runs as the caller's Stop (interrupts)
    if it opened one - ptt does, at the key press - else its own, opened
    now, before waiting: a HOME pressed while it waits still reaches it.

    retry: try her last reply again (llm/retry.py); text is ignored, it's
    your last message. Returns None, and says why, when that can't be done.
    The plugins don't hear it again, and her mood doesn't read it again.
    """
    if not retry:
        _plugins_hear(text)

    with interrupts.ensure(source) as stop:
        running = _holder["stop"]

        if _turn.locked() and running is not None:
            logbook.info("turn", "new message while speaking - cutting the last one short")
            # a project's background work step stops altogether: you come first
            running.stop(speaking=True, generating=running.kind == "work")

        with _turn:
            _hold(stop)

            try:
                if retry:
                    from llm import retry as retrying

                    text, undo = retrying.take()
                    if text is None:
                        ui.add_message("system", f"Can't try again: {undo}.")
                        return None
                    try:
                        return _respond(text, model, source, stop, speaker, sink, approver, recording,
                                        attachment, retry=True, station=station)
                    except Exception as e:
                        retrying.put_back(undo, e)
                        logbook.exception("turn", "trying again failed")
                        return None

                said = _gone(text, model)

                if said is not None:
                    if sink is not None:
                        sink(said)
                    else:
                        _say_away(said)
                    return said

                answer = _respond(text, model, source, stop, speaker, sink, approver, recording, attachment,
                                  station=station)
                _drift_mood()
                return answer
            finally:
                _hold(None)
                # the turn is over, however it came in: a relay station's turn
                # (its phone speaks the reply, so no voice here ever ends) left
                # "Thinking..." up for good when only the typed and spoken paths
                # put it back
                ui.set_status("Idle")


def busy():
    """Is a turn in flight? Stream chat waits rather than barging in."""
    return _turn.locked()


def respond_to_chat(prompt, model, source, who, said,
                    context=None, tools_allowed=None, speak=True):
    """A turn that came from stream chat rather than from Ryan.

    Same speaking path - answering out loud is the whole point on a
    stream - but it waits for the lock instead of cutting the current
    reply short. Ryan interrupting her is him changing his mind; a
    viewer interrupting her is a stranger talking over him.

    speak=False makes it a silent turn: still thought about, still shown
    on screen, just never sent to the voice. That is for a room she
    answers in writing - IRC, where the reply is posted as text and
    reading it aloud would mean every stranger in the channel can make
    noise in the room he is sitting in.

    The prompt, the context and the tool list are built by the plugin,
    and nothing here is stored: remember=False keeps a stranger's words
    out of history and out of the transcript.
    """
    # Its own Stop (interrupts), opened once it holds the lock, so HOME
    # cancels the reply it was pressed during and nothing after it: one
    # press used to leave a global flag set, and every stream-chat and IRC
    # message after came back empty with "you interrupted it" - which
    # looks exactly like the chat plugin having died.
    with _turn, interrupts.using(kind="chat") as stop:
        _hold(stop)

        if _gone() is not None:
            _hold(None)
            return ""       # walked away: strangers get nothing either

        # Not constructed at all when silent. A Player opens an output
        # stream on the sound device; one made and never spoken to is a
        # device handle held for the length of the turn for nothing.
        player = speech.Player() if speak else None

        # What they said, not just that somebody said something. The
        # first version showed only the name, which made the one thing
        # you actually want to read - the question she is about to
        # answer on stream - the one thing that wasn't on screen.
        ui.add_message(f"chat:{source}", f"{who}: {said}")
        ui.set_status("Chat..." if speak else "Chat (silent)...")
        ui.begin_message(config.AGENT_NAME.lower())

        def on_sentence(sentence):
            return False if stop.speaking.is_set() else player.say(sentence)

        try:
            answer = ask(
                prompt, model,
                on_text=ui.extend_message,
                # None is the documented "don't speak" path through
                # ask() - the same one the reminder scanner uses.
                on_sentence=on_sentence if speak else None,
                context=context, tools_allowed=tools_allowed, remember=False,
                source=f"chat:{source}",          # how it's labelled in the thought log
            )

            ui.replace_message(answer)
            ui.end_message()

            if player is not None:
                player.wait()

            return answer
        except Exception:
            ui.end_message()
            raise
        finally:
            _hold(None)
            ui.set_status("Idle")


def respond_to_job(prompt, model, job, tools_allowed, speak=True, max_rounds=None,
                   project_id=None, exchanges=None, time_limit=None, clock=False,
                   workspace=None, outcome=None, outside=True):
    """A scheduled job firing (plugins/cron.py).

    clock: the time goes in her note - a scheduled job's (cron passes it),
    not a game's. On a game turn a 9B read the clock in front of the turn
    as the question, and opened with "07:26 on a Wednesday morning, my
    dear" instead of playing.

    Waits its turn like chat does. Fresh context and nothing stored, so a
    job's tool output never lands in history. The turn is begun here and
    only here with the job's name (turnctx) - that's what lets files.py
    tell a job's write from yours, and it ends with the turn.

    workspace: a project's background work step (mind/worker.py) - changes
    and commands inside that folder don't ask, and a message from you cuts
    the step off rather than waiting for it. outcome: a dict the caller
    keeps, told whether the turn ran ("ran") and was cut off ("cut").

    outside: does the prompt carry someone else's words? True (a game's
    turn: other players' chat, a city's agents) marks the turn as having
    read outside content from the start, so a file read asks and a search
    after reading your files asks (tools/files.py, tools/web.py). A string
    names what it is. False for a prompt that's all yours: a project's
    work step, a scheduled job with no script output in it.
    """
    outcome = outcome if outcome is not None else {}
    outcome.update(ran=False, cut=False)

    with _turn, interrupts.using(kind="work" if workspace else "job") as stop:
        _hold(stop)

        if _gone() is not None:
            _hold(None)
            return ""       # walked away: jobs and games wait

        outcome["ran"] = True

        if speak:
            from senses import presence
            # Nobody in front of the camera for a while: the job still
            # runs and shows on screen, it just doesn't talk to an empty room.
            speak = not presence.nobody_here()

        player = speech.Player() if speak else None

        ui.add_message("system", f"Job: {job}")
        ui.set_status(f"Job {job}...")
        ui.begin_message(config.AGENT_NAME.lower())

        def on_sentence(sentence):
            return False if stop.speaking.is_set() else player.say(sentence)

        # time_limit (seconds): a game turn that runs past it is cut off,
        # the way talking to her cuts one off, so the next turn can start.
        # What she's already saying is left to finish.
        def overtime():
            logbook.warn("assistant", "job %s ran past %ss - cut short", job, time_limit)
            stop.stop(speaking=False, generating=True)

        # Clamped: the limit is a plugin setting someone can type, and a
        # Timer handed 1e12 or inf raises OverflowError in its own thread
        # (a traceback over the screen, every game turn); NaN fires at once.
        limit = safe.seconds(time_limit, 0) if time_limit else 0
        timer = threading.Timer(limit, overtime) if limit > 0 else None
        if timer:
            timer.daemon = True
            timer.start()

        try:
            # max_rounds None: the usual tools.max_rounds; project_id: a
            # game's notes, for game_note.
            # exchanges: a list the caller keeps, filled with this turn's tool
            # calls - a game's record of what it did, whatever runs next.
            label = (outside if isinstance(outside, str) else f"the {job} turn's prompt") if outside else None
            with turnctx.begin(source=f"job:{job}", private=False, job=job, clock=bool(clock), outside=label,
                               max_rounds=max_rounds, project_id=project_id, workspace=workspace,
                               exchanges=exchanges if exchanges is not None else []):
                answer = ask(prompt, model, on_text=ui.extend_message,
                             on_sentence=on_sentence if speak else None,
                             context=[], tools_allowed=tools_allowed,
                             remember=False, source=f"job:{job}")
                if workspace:
                    # how the step was worked out, read while this turn still holds the model (mind/worker.py)
                    outcome["trace"] = llm_rounds.trace(answer)
            ui.replace_message(answer)
            ui.end_message()

            if player is not None:
                player.wait()

            return answer
        except Exception:
            ui.end_message()
            raise
        finally:
            if timer:
                timer.cancel()
            outcome["cut"] = stop.generating.is_set()
            _hold(None)
            ui.set_status("Idle")


def respond_remote(text, model, source, who, tools_allowed=None,
                   speak=False, remember=True, approver=None):
    """The owner talking to her from somewhere else - Discord.

    A normal private turn (his history, his tools) that waits for the
    lock rather than cutting you off. Its turn is begun here with the
    source and approver (turnctx), so files.py can apply
    files.auto_approve_sources to it and to nothing else.
    """
    _plugins_hear(text)

    with _turn, interrupts.using(kind="remote") as stop:
        _hold(stop)
        said = _gone(text, model) if remember else _gone()

        if said is not None:
            _hold(None)
            return said or f"({config.AGENT_NAME} isn't talking right now.)"

        player = speech.Player() if speak else None

        # As "user", tagged: ui.py labels any speaker it doesn't know
        # (not user/system/chat:) as her, so "discord:Ryan" rendered
        # your message under her name.
        ui.add_message("user", f"[{source}] {text}")
        ui.set_status(f"{source.title()}...")
        ui.begin_message(config.AGENT_NAME.lower())

        def on_sentence(sentence):
            return False if stop.speaking.is_set() else player.say(sentence)

        try:
            # approver: who answers permission questions for this turn,
            # if not the desk popup - approver(kind, title, body, guarded) -> bool.
            with turnctx.begin(source=source, private=remember, remote=source, approver=approver):
                answer = ask(text, model, on_text=ui.extend_message,
                             on_sentence=on_sentence if speak else None,
                             context=None if remember else [],
                             tools_allowed=tools_allowed, remember=remember,
                             source=source)
            ui.replace_message(answer)
            ui.end_message()

            if player is not None:
                player.wait()

            return answer
        except Exception:
            ui.end_message()
            raise
        finally:
            _hold(None)
            ui.set_status("Idle")


def _respond(text, model, source, stop, speaker=None, sink=None, approver=None, recording=None,
             attachment=None, retry=False, station=None):
    # a relay station speaks the reply itself: no Player on the PC's speakers
    player = speech.Player() if sink is None else None
    say = sink or player.say

    ui.set_status("Thinking...")
    ui.begin_message(config.AGENT_NAME.lower())

    def on_sentence(sentence):
        # HOME during generation means "don't bother speaking this" -
        # the reply still finishes and stays on screen.
        # False: it wasn't heard (llm/turns.py _HeldSpeech).
        return False if stop.speaking.is_set() else say(sentence)

    try:
        # Your own turn, typed or spoken: ask() leaves source None for
        # those (it's what turns on the second-look checks), so how it
        # reached her is set on the turn itself.
        with turnctx.begin(source=source, speaker=speaker, approver=approver, recording=recording,
                           attachment=attachment, retry=retry, station=station):
            # a stranger or a session guest gets the short list (people.tools_for)
            answer = ask(
                text, model, on_text=ui.extend_message, on_sentence=on_sentence,
                tools_allowed=people.tools_for(speaker),
            )

        ui.replace_message(answer)
        ui.end_message()
        # Read now, while she's still speaking, so a laugh or a blush
        # lands with the words rather than after them.
        _heavy_from(speaker)
        if not retry:
            _note_mood(text, answer, model)     # a retry: she already heard this message
        if player is not None:
            player.wait()

        return answer
    except Exception:
        ui.end_message()
        raise


def assistant_task(model, mode=None):
    """A spoken turn: record, transcribe, answer.

    Returns True if there was actually something to answer, which is
    how the hands-free loop knows whether to hold the follow-up window
    open or go back to waiting for the wake word.

    Runs as the caller's Stop (ptt opens one at the key press), or its own.
    """
    with interrupts.ensure("voice") as stop:
        return _spoken_turn(model, mode, stop)


# A dictation is yours to stop (a second click, or the pause in auto mode),
# so stt.max_seconds and manual_max_seconds, meant for a turn sent to her,
# don't cut it short. This is only a backstop for a mic left running.
DICTATION_MAX_SECONDS = 3600


def dictation(mode=None, on_draft=None):
    """The chat page's mic: record and transcribe like a spoken turn, but
    hand the words back for its text box instead of answering them, so you
    can fix what Whisper misheard before you send it. Runs as the caller's
    Stop (web/chat_web.py opens a "voice" one at the click, so HOME, Stop and
    a second click find it). on_draft(words so far) is told the words while
    you're still talking (voice/drafts.py, stt.live_text). Returns the words,
    "" for nothing heard, or None when it was cancelled (Stop, HOME), so the
    page says nothing then."""
    from voice import drafts as live

    with interrupts.ensure("voice") as stop:
        if not speech.ready():
            ui.add_message("system", "Still loading the speech models - one moment.")
            return None

        ui.set_status("Listening..." if mode != "manual" else "Recording...")
        drafts = live.Drafts(on_draft).start() if on_draft and live.on() else None
        try:
            stop.recording = True
            try:
                filename = record_audio(mode, on_audio=drafts.feed if drafts else None,
                                        max_seconds=DICTATION_MAX_SECONDS)
            finally:
                stop.recording = False
                # Tell the page now: the mic button goes off the moment the
                # recording does. It used to wait for the draft pass below
                # (seconds on a CPU), so the second click looked ignored.
                if not stop.generating.is_set():
                    ui.set_status("Transcribing...")
                if drafts:
                    drafts.close()      # before the full transcription: one Whisper at a time

            if stop.generating.is_set():
                return None
            if filename is None:                  # the detector never heard a sentence
                return ""

            text = transcribe(filename)
            return None if stop.generating.is_set() else (text or "").strip()
        except Exception as e:
            logbook.exception("turn", "dictation failed")
            ui.add_message("system", f"Dictation didn't work: {e}" if str(e) else f"Dictation didn't work: {type(e).__name__}")
            return None
        finally:
            ui.set_status("Idle")


def _whose_voice(filename, heard, at_desk=False):
    try:
        from senses import voices

        heard["enroll"] = voices.enrolling()       # a sample being read out, not a question
        heard["name"], heard["score"] = voices.identify(filename)
    except Exception as e:
        logbook.warn("voices", "couldn't tell whose voice: %s", e)
    if at_desk and heard.get("name") in (None, people.STRANGER) and not heard.get("enroll"):
        # not sure (or no voice prints): the face check, if it's on, looks
        # now while Whisper is still transcribing; decide() later finds the
        # answer ready instead of opening the camera then. Never raises.
        people.decide(heard.get("name"), voice_checked=heard.get("score") is not None,
                      voice_score=heard.get("score"), at_desk=True)


def _spoken_turn(model, mode, stop):
    if not speech.ready():
        ui.add_message("system", "Still loading the speech models - one moment.")
        ui.set_status("Loading...")

        return False

    ui.set_status("Listening..." if mode != "manual" else "Recording...")

    try:
        stop.recording = True

        try:
            filename = record_audio(mode)
        finally:
            stop.recording = False

        # Cancelled rather than finished - throw the audio away instead
        # of transcribing it and then refusing to answer.
        if stop.generating.is_set():
            ui.set_status("Idle")
            return False

        # None means the detector never heard speech, or heard a blip too
        # short to be a sentence. Don't bother Whisper with it.
        if filename is None:
            ui.set_status("Idle")
            return False

        # Whose voice, worked out beside Whisper so it costs no time.
        heard = {}
        who = threading.Thread(target=_whose_voice, args=(filename, heard, True), daemon=True)
        who.start()

        ui.set_status("Transcribing...")
        text = transcribe(filename)
        who.join(timeout=3)

        if not text:
            ui.set_status("Idle")
            return False

        if heard.get("enroll"):
            # an enrolment line read out loud ("please remind me to water the
            # flowers"): a voice sample, so she doesn't act on it
            logbook.info("turn", "voice sample: %s", text[:200])
            ui.add_message("user", f"[voice sample] {text}")
            ui.set_status("Idle")
            return True

        speaker = people.decide(heard.get("name"), voice_checked=heard.get("score") is not None,
                                voice_score=heard.get("score"), at_desk=True)
        logbook.info("turn", "heard%s: %s", f" ({speaker})" if speaker else "", text[:200])
        ui.add_message("user", f"[{speaker}] {text}" if speaker else text)
        respond(text, model, source="voice", speaker=speaker, recording=hearing.clip(filename))
        ui.set_status("Idle")

        return True
    except Exception as e:
        logbook.exception("turn", "spoken turn failed")
        # In the conversation as well as the status bar: the status is
        # replaced by the next thing that happens, and the error often
        # carries the hint (/clear, raise the context) that fixes it.
        ui.add_message("system", f"Error: {e}" if str(e) else f"Error: {type(e).__name__}")
        ui.set_status("Error (see the conversation)")

        return False
