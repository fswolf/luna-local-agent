"""Her plushie: Mochi, a little moon-cat she hugs.

Hers to take from her nightstand whenever she likes (life/nightstand.py), or
yours to give her with /plushie: she picks Mochi up and holds him close to her
chest (plush_pickup; portrait/props/plush.glb, made in
portrait/source/props/plush/plush.blend). Every minute or so she gives him a
squeeze (plush_squeeze), until she puts him back (plush_putdown). She keeps him
when she falls asleep. Walking off puts him down. Switched off (portrait/nightstand.json): he
isn't on the nightstand.
"""
import random
import threading
import time

from core import logbook

NAME = "Mochi"
SQUEEZE_EVERY = (40, 90)      # seconds between squeezes
RECENT = 15 * 60              # seconds she still remembers holding him

_state = {"on": False, "since": 0.0, "next": 0.0, "ended": None, "thread": None}
_lock = threading.Lock()


def enabled():
    from life import nightstand

    return nightstand.enabled("mochi")


def holding():
    return _state["on"]


def _busy():
    from life import reading

    return reading._busy()


def _walked_away():
    from life import reading

    return reading._walked_away()


def _asleep():
    try:
        from life import dozing

        return dozing.asleep()
    except Exception:
        return False


def _emit(kind, /, **data):
    try:
        from web import livefeed

        livefeed.emit(kind, **data)
    except Exception:
        pass


def begin(now=None):
    """She picks Mochi up. False if she has him."""
    now = time.monotonic() if now is None else now
    with _lock:
        if _state["on"]:
            return False
        _state.update(on=True, since=now, next=now + random.uniform(*SQUEEZE_EVERY))
    _emit("prop", name="plush", on=True)
    logbook.info("plushie", "%s picked up", NAME)
    return True


def finish(now=None):
    """She sets him down."""
    with _lock:
        if not _state["on"]:
            return False
        _state["on"] = False
        _state["ended"] = time.monotonic() if now is None else now
    _emit("prop", name="plush", on=False)
    logbook.info("plushie", "%s set down", NAME)
    return True


def squeeze():
    if not _state["on"]:
        return False
    _emit("gesture", name="plush_squeeze", src="plushie")
    return True


def describe(now=None):
    """A line for her prompt (mind/situation.py)."""
    now = time.monotonic() if now is None else now
    if _state["on"]:
        return f"In your arms: {NAME}, your little moon-cat plushie, held close; mention him only if it fits"
    if _state["ended"] is not None and now - _state["ended"] < RECENT:
        return f"A little while ago you were hugging {NAME}, your moon-cat plushie; you've set him down since"
    return ""


def tick(now=None):
    """One look around; the loop calls this every few seconds."""
    now = time.monotonic() if now is None else now
    if not _state["on"]:
        return
    from life import nightstand

    if nightstand.switched_off("mochi") or _walked_away() and not _asleep():      # she keeps him while she sleeps
        finish(now)
        nightstand.changed()
    elif _asleep():
        return
    elif now >= _state["next"] and not _busy():
        squeeze()
        _state["next"] = now + random.uniform(*SQUEEZE_EVERY)


def _loop():
    while True:
        try:
            tick()
        except Exception as e:
            logbook.warn("plushie", "tick failed: %s", e)
        time.sleep(5)


def start():
    if _state["thread"] is None:
        _emit("prop", name="plush", on=False)            # a restart forgets he was in her arms
        _state["thread"] = threading.Thread(target=_loop, daemon=True, name="plushie")
        _state["thread"].start()
