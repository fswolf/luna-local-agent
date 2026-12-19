"""When you touch her portrait, she knows.

The portrait reacts on its own the instant you click her (touch.js, a
gesture and a face). This is the second half: the touch comes here
(livefeed, POST /portrait/touch) and she answers it out loud, in
character, with one short line - knowing her mood and what you were
just talking about, so a poke mid-argument and one mid-scene play
differently.

Kept quick and small, so it never feels like waiting:

  - pokes within a moment of each other are one touch ("on the head, 3 times")
  - one short line: a hard token cap, no tools, no thinking, cut at the
    first line break
  - at most one every portrait.touch_talk_cooldown seconds; touches in
    between get the portrait's reaction only
  - never while you're talking, while she's answering, or when she's
    walked away
  - into her history and transcript as one short exchange, so she
    remembers it, her mood reads it like any exchange, and her idle
    notes pick it up

portrait.touch_talk (the settings pane's "touch talk") turns it off.
"""
import re
import threading
import time

import config
from core import logbook

# The zones touch.js names, and how she's told where
PLACES = {
    "head": "on the head", "nose": "on the nose", "mouth": "on the lips", "chest": "on the chest",
    "tummy": "on the tummy", "groin": "between the legs", "legs": "on the leg", "neck": "on the neck",
    "arms": "on the arm", "back": "on the back", "butt": "on the butt", "tail": "on the tail",
    "spank": "with a spank on the butt",     # the portrait's spank (warm and up): mood.note_spank
}
WINDOW = 1.5          # seconds of pokes gathered into one touch
MAX_TOKENS = 100      # a ceiling for her line, not a target: 40 cut *actions* and emoji off mid-word
# MAX_TOKENS = 40

_lock = threading.Lock()
_pending = {}         # zone -> times, since the last touch she answered
_state = {"model": None, "timer": None, "last": 0.0, "cooling": False, "cut": False}


def start(model):
    """main.py, at startup: the model her lines come from."""
    _state["model"] = model


def enabled():
    return bool(getattr(config, "PORTRAIT_TOUCH_TALK", True))


def cooldown():
    try:
        return max(0.0, float(getattr(config, "PORTRAIT_TOUCH_TALK_COOLDOWN", 12)))
    except (TypeError, ValueError):
        return 12.0


def note(zone):
    """A touch on the portrait. True if it was taken (she may still not
    answer it: too soon after the last, or she's busy)."""
    cooling = False
    if zone == "spank":
        # counted whether or not she talks about it: past the first few,
        # each one cools her off (mood.note_spank)
        try:
            from mind import mood

            cooling = mood.note_spank()
        except Exception:
            pass
    if zone not in PLACES or not enabled() or not _state["model"]:
        return False
    with _lock:
        # only with a touch she'll answer: set with touch talk off, it waited
        # and told some later, unrelated touch line that it was cooling her off
        _state["cooling"] = _state["cooling"] or cooling
        _pending[zone] = _pending.get(zone, 0) + 1
        if _state["timer"] is None:
            timer = threading.Timer(WINDOW, _fire)
            timer.daemon = True
            _state["timer"] = timer
            timer.start()
    return True


def describe(touches):
    """{zone: times} -> "on the head, 3 times, and on the nose"."""
    parts = [PLACES[z] + (f", {n} times" if n > 1 else "") for z, n in touches.items() if z in PLACES]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1] if parts else ""


def _fire():
    with _lock:
        _state["timer"] = None
        touches = dict(_pending)
        _pending.clear()
        cooling, _state["cooling"] = _state["cooling"], False
        too_soon = time.monotonic() - _state["last"] < cooldown()
    if not touches or too_soon or not enabled():
        return
    try:
        _answer(touches, cooling)
    except Exception:
        logbook.exception("touches", "touch turn failed")


def _quiet_now():
    """Is anything else going on? Then the portrait's reaction is enough."""
    try:
        from core import assistant
        from core import interrupts
        from mind import mood

        return not (assistant.busy() or interrupts.recording() or mood.away())
    except Exception:
        return False


def _tired():
    """Is she tired (the tired column of her mood)? Her portrait
    builds up slowly then, and her line should know why."""
    try:
        if not getattr(config, "MOOD_ENABLED", True):
            return False
        from mind.mood import show
        return show.energy_step(show.state()[0]) == 0
    except Exception:
        return False


def _note(where, cooling=False):
    who = getattr(config, "USER", "the user")
    tired = " You're tired right now." if _tired() else ""
    # past the playful few (mood.note_spank): her line cools with her dials
    enough = " That's more spanking than you're in the mood for: it's cooling you off, let it show." if cooling else ""
    return (f"(Not words from {who}: {who} just touched you {where} on your portrait. React to it in "
            f"character, out loud, in one short line - under 12 words. Don't narrate the touch back.{tired}{enough})")


def _request(messages, model):
    import requests

    from core import lmstudio

    from llm.prompts import sampling_for

    gen = getattr(config, "GENERATION", None) or {}
    sampling = sampling_for(model)          # her words: the model's own settings, as in her replies
    body = lmstudio.chore({"model": model, "messages": messages, **sampling,
                           "temperature": sampling.get("temperature", gen.get("temperature", 0.8))},
                          max_tokens=MAX_TOKENS, think=0)
    r = requests.post(config.LM_URL, headers=config.LLM_HEADERS, json=body, timeout=60)
    r.raise_for_status()
    choice = r.json()["choices"][0]
    text = choice["message"].get("content") or ""
    # it ran into the cap: back to where it last made sense, never half a word
    _state["cut"] = choice.get("finish_reason") == "length"
    return trim(text) if _state["cut"] else text


def trim(text):
    """A line cut off at the token cap, back to its last finished sentence,
    or its last whole word when that would leave too little. An *action*
    left open is dropped, or closed when it's the whole line."""
    text = str(text or "").rstrip()
    ends = [m.end() for m in re.finditer(r"[.!?…~]+[\"”*)]*(?=\s|$)", text)]
    if ends and ends[-1] >= len(text) / 3:
        text = text[:ends[-1]]
    elif " " in text:
        text = text[:text.rfind(" ")].rstrip(" ,;:-")
    if text.count("*") % 2:                          # an *action* that never closed:
        before = text[:text.rfind("*")].rstrip()     # dropped, or closed when it's all there is
        text = before or text + "*"
    return text


def clean(reply):
    """Her line: thinking cut, the first line only, no quotes around it."""
    text = re.sub(r"<think>.*?(</think>|$)", "", str(reply or ""), flags=re.DOTALL)
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    return line.strip('"“” ')[:200]


def _answer(touches, cooling=False):
    from core import assistant
    from core import history
    from core import interrupts
    from voice import speech
    from core import transcript
    from core import turnctx
    import ui
    from llm import _replay, turn_prompt, with_live

    if not _quiet_now() or not assistant._turn.acquire(blocking=False):
        return
    model = _state["model"]
    where = describe(touches)
    note = _note(where, cooling)
    if "qwen3" in str(model).lower() and getattr(config, "LLM_BACKEND", "") != "llama":
        note += " /no_think"      # LM Studio has no thinking budget; Qwen3 listens for this

    try:
        with interrupts.using(kind="touch") as stop, turnctx.begin(source="touch"):
            assistant._hold(stop)
            _state["last"] = time.monotonic()
            past = history.get_messages_full()
            # laid out like any turn, so it reuses the same cached start
            system, live = turn_prompt(note, past)
            messages = [{"role": "system", "content": system}]
            for m in past:
                messages.extend(_replay(m))
            messages.append({"role": "user", "content": with_live(live, note)})

            ui.set_status("Touched...")
            reply = _request(messages, model)
            try:
                from life import gestures

                gestures.new_turn()
                gestures.from_tags(reply)        # a [tag] she writes plays as well
                reply = gestures.strip(reply)
            except Exception:
                pass
            said = clean(reply)
            logbook.info("touches", "%s -> %r%s", where, said, " (trimmed at the token cap)" if _state["cut"] else "")
            if not said:
                return

            ui.add_message("system", f"(you touched her {where})")
            ui.begin_message(config.AGENT_NAME.lower())
            ui.extend_message(said)
            ui.end_message()

            remembered = f"*touches you {where}*"
            history.add_message("user", remembered)
            history.add_message("assistant", said)
            history.save()
            transcript.add("user", remembered)
            transcript.add("assistant", said)
            # Spanks move her mood themselves (mood.note_spank): read as a
            # message they scored as flirting and added desire every time.
            # Any other touch with them is still read.
            others = {z: n for z, n in touches.items() if z != "spank"}
            if others:
                try:
                    from mind import mood

                    mood.note_exchange(f"*touches you {describe(others)}*", said, model)
                except Exception:
                    pass

            if not stop.speaking.is_set():
                player = speech.Player()
                player.say(said)
                player.wait()
    finally:
        assistant._hold(None)
        assistant._turn.release()
        ui.set_status("Idle")
