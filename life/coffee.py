"""Her coffee.

Hers to take from her nightstand whenever she feels like one (life/nightstand.py),
or yours to give her with /coffee: the portrait gets a "prop" event and plays
coffee_pickup, and the mug (portrait/props/mug.glb) appears in her hand. Every
few minutes after that she takes a sip (coffee_sip), and each sip wakes her up a
little (the cup's "wake" in portrait/nightstand.json, a small nudge to her mood's energy). After
the cup's "minutes" the cup is empty: she's told so, and has it in her hand
until she puts it back (coffee_putdown) or takes a fresh one.

A sip waits while she's in the middle of a turn, so she never drinks over her
own words. Walking off puts the mug down. Switched off (portrait/nightstand.json): there's no
cup on the nightstand.
"""
import random
import threading
import time

from core import logbook

FIRST_SIP = (25, 50)          # seconds after picking it up

_state = {"on": False, "since": 0.0, "sip_at": 0.0, "sips": 0, "thread": None}
_lock = threading.Lock()


def enabled():
    from life import nightstand

    return nightstand.enabled("cup")


def _busy():
    try:
        from core import assistant

        return assistant.busy()
    except Exception:
        return False


def _walked_away():
    try:
        from mind import mood

        return bool(mood.away())
    except Exception:
        return False


def _emit(kind, /, **data):
    try:
        from web import livefeed

        livefeed.emit(kind, **data)
    except Exception:
        pass


def _next_sip(now):
    from life import nightstand

    minutes = max(0.5, nightstand.number("cup", "sip_minutes", nightstand.DEFAULTS["sip_minutes"]))
    return now + minutes * 60 * random.uniform(0.7, 1.3)


def begin(now=None):
    """Pick up the mug, or pour a fresh one into an empty cup. False if there's still some in it."""
    now = time.monotonic() if now is None else now
    with _lock:
        if _state["on"] and not empty(now):
            return False
        refill = _state["on"]
        _state.update(on=True, since=now, sips=0, sip_at=now + random.uniform(*FIRST_SIP))
    if not refill:
        _emit("prop", name="mug", on=True)
    logbook.info("coffee", "poured another" if refill else "coffee picked up")
    return True


def finish():
    """Put the mug down."""
    with _lock:
        if not _state["on"]:
            return False
        _state["on"] = False
    _emit("prop", name="mug", on=False)
    logbook.info("coffee", "coffee put down after %d sips", _state["sips"])
    return True


def empty(now=None):
    """Drunk up: it's been the cup's "minutes" (portrait/nightstand.json) since she poured it."""
    now = time.monotonic() if now is None else now
    from life import nightstand

    minutes = max(1.0, nightstand.number("cup", "minutes", nightstand.DEFAULTS["minutes"]))
    return _state["on"] and now - _state["since"] >= minutes * 60


def sip(now=None):
    """One sip: the gesture, and a little more awake."""
    now = time.monotonic() if now is None else now
    with _lock:
        if not _state["on"]:
            return False
        _state["sips"] += 1
        _state["sip_at"] = _next_sip(now)
    _emit("gesture", name="coffee_sip", src="coffee")
    from life import nightstand

    wake = nightstand.number("cup", "wake", nightstand.DEFAULTS["wake"])
    if wake:
        try:
            from mind import mood

            mood._nudge(energy=wake, why="a sip of coffee")
        except Exception:
            pass
    return True


def holding():
    return _state["on"]


def describe():
    """A line for her prompt (mind/situation.py) while she has her coffee, or ""."""
    if not _state["on"]:
        return ""
    if empty():
        return "In your hands: your coffee mug, empty now"
    sips = _state["sips"]
    return "In your hands: your coffee in your mug" + (f", {sips} sip{'s' if sips != 1 else ''} in" if sips else ", just poured")


def tick(now=None):
    """One look at the clock; the loop calls this every few seconds."""
    now = time.monotonic() if now is None else now

    if not _state["on"]:
        return
    from life import nightstand

    if _walked_away() or nightstand.switched_off("cup"):
        finish()
        nightstand.changed()
    elif now >= _state["sip_at"] and not empty(now) and not _busy():
        sip(now)


def _loop():
    while True:
        try:
            tick()
        except Exception as e:
            logbook.warn("coffee", "tick failed: %s", e)
        time.sleep(15)


def start():
    if _state["thread"] is None:
        # A restart forgets a cup in progress, so tell an open portrait the
        # mug is down: kept as the last prop event, a page that reconnects
        # puts it away instead of holding it all day.
        _emit("prop", name="mug", on=False)
        _state["thread"] = threading.Thread(target=_loop, daemon=True, name="coffee")
        _state["thread"].start()
