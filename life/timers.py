"""Kitchen timers: named, several at once, and they ring until you stop them.

    "Set a pasta timer for 10 minutes."     "How long left on the pasta?"
    "Add two minutes to the eggs."          "Cancel the pasta timer."

A reminder says its piece once; a timer that ends while you're across the
kitchen has to keep going, so an ending timer rings like an alarm
(life/alarm.py): a line, the tone, again, until /alarm off, HOME or the
stop button. Its lines are canned ("The pasta timer's done!") rather
than a fresh model call, so it rings the second it ends.

Kept in agent/timers.json, so a restart doesn't lose them. One that ended
while Luna was closed is mentioned, not rung, if it's more than a few
minutes late.
"""
import json
import os
import re
import threading
import time

import config
from core import logbook

FILE = os.path.join(config.BASE_DIR, "agent", "timers.json")
LATE = 300                      # ended this long ago while she was closed: say so, don't ring
MAX_SECONDS = 24 * 3600

_lock = threading.RLock()
_wake = threading.Event()
_timers = []                    # [{"name", "ends", "length"}]
_started = [False]


# ---------------------------------------------------------------------------
# Durations: Python reads them, the model only passes the words on
# ---------------------------------------------------------------------------
_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
          "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
          "thirty": 30, "forty": 40, "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90}
_UNITS = {"h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
          "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
          "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1}


def seconds(text):
    """'10 minutes', '1h30m', '1:30', 'an hour and a half', '90 seconds', '15' (minutes) -> seconds."""
    t = str(text or "").lower().strip()
    if not t:
        raise ValueError("no time given")
    m = re.fullmatch(r"(\d+):(\d{1,2})(?::(\d{1,2}))?", t)
    if m:
        a, b, c = int(m.group(1)), int(m.group(2)), m.group(3)
        return a * 3600 + b * 60 + int(c) if c is not None else a * 60 + b
    if re.fullmatch(r"\d+(\.\d+)?", t):
        return round(float(t) * 60)
    for w, n in sorted(_WORDS.items(), key=lambda kv: -len(kv[0])):
        t = re.sub(rf"\b{re.escape(w)}\b", str(n), t)
    total = 0.0
    last_unit = None
    m = re.search(r"(\d+(?:\.\d+)?) and (?:1 )?half (?:an? |1 )?([a-z]+)", t)     # "five and a half minutes"
    if m and m.group(2) in _UNITS:
        return round((float(m.group(1)) + 0.5) * _UNITS[m.group(2)])
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([a-z]+)", t):
        if unit in _UNITS:
            total += float(num) * _UNITS[unit]
            last_unit = _UNITS[unit]
    if re.search(r"\b(and )?a half\b|\b1 half\b", t):
        if last_unit:
            total += last_unit / 2
        elif "hour" in t:
            total += 1800
        elif "minute" in t:
            total += 30
    if re.fullmatch(r"(1 )?half (an? |1 )?(hour|hr)", t.replace("1 half", "half")):
        total = 1800
    if total <= 0:
        raise ValueError(f"couldn't read a time in {text!r}")
    return round(total)


def say(secs):
    secs = max(0, int(round(secs)))
    h, rest = divmod(secs, 3600)
    m, s = divmod(rest, 60)
    bits = []
    if h:
        bits.append(f"{h} hour{'s' if h != 1 else ''}")
    if m:
        bits.append(f"{m} minute{'s' if m != 1 else ''}")
    if s and not h:
        bits.append(f"{s} second{'s' if s != 1 else ''}")
    return " ".join(bits) or "no time"


# ---------------------------------------------------------------------------
# The timers
# ---------------------------------------------------------------------------
def _norm(name):
    n = re.sub(r"\s+", " ", str(name or "").strip().lower())
    n = re.sub(r"^(the|my|a)\s+", "", n)
    n = re.sub(r"\s+timer$", "", n).strip()
    return n[:40] or "timer"


def _save():
    try:
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        tmp = FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_timers, f)
        os.replace(tmp, FILE)
    except OSError as e:
        logbook.warn("timers", "couldn't save: %s", e)


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        return [t for t in data if isinstance(t, dict) and t.get("name") and isinstance(t.get("ends"), (int, float))]
    except (OSError, ValueError):
        return []


def _find(name):
    n = _norm(name)
    exact = [t for t in _timers if t["name"] == n]
    if exact:
        return exact[0]
    near = [t for t in _timers if n in t["name"] or t["name"] in n]
    if len(near) > 1:
        raise ValueError("more than one timer matches: " + ", ".join(t["name"] for t in near))
    return near[0] if near else None


def start_timer(duration, name="timer", add=False):
    """Set (or with add=True, lengthen) a timer. Returns its line."""
    secs = seconds(duration)
    now = time.time()
    with _lock:
        if add:
            t = _find(name)
            if not t:
                raise ValueError(f"no {_norm(name)} timer running")
            t["ends"] = min(t["ends"] + secs, now + MAX_SECONDS)
            t["length"] += secs
            out = f"Added {say(secs)}: the {t['name']} timer has {say(t['ends'] - now)} left."
        else:
            if secs > MAX_SECONDS:
                raise ValueError("timers go up to 24 hours: for longer, set a reminder")
            n = _norm(name)
            if n == "timer":                                       # unnamed: one more, numbered
                k = 1
                while any(x["name"] == (n if k == 1 else f"timer {k}") for x in _timers):
                    k += 1
                n = n if k == 1 else f"timer {k}"
            else:
                _timers[:] = [x for x in _timers if x["name"] != n]     # same name: set again
            _timers.append({"name": n, "ends": now + secs, "length": secs})
            out = f"{n.capitalize()} timer set for {say(secs)}."
        _save()
    _wake.set()
    return out


def cancel(name=None):
    with _lock:
        if not _timers:
            return "No timers running."
        if not name and len(_timers) > 1:
            return "Several are running (" + ", ".join(t["name"] for t in _timers) + "): which one, or all?"
        if not name or _norm(name) in ("all", "every", "everything", "timers"):
            n = len(_timers)
            _timers.clear()
            _save()
            _wake.set()
            return f"Cancelled {n} timer{'s' if n != 1 else ''}."
        t = _find(name)
        if not t:
            return f"No {_norm(name)} timer. Running: " + ", ".join(x["name"] for x in _timers) + "."
        _timers.remove(t)
        _save()
    _wake.set()
    return f"Cancelled the {t['name']} timer ({say(t['ends'] - time.time())} were left)."


def describe(name=None):
    now = time.time()
    with _lock:
        if name:
            t = _find(name)
            if not t:
                return f"No {_norm(name)} timer running."
            rows = [t]
        else:
            rows = sorted(_timers, key=lambda x: x["ends"])
    if not rows:
        return "No timers running."
    return "; ".join(f"{t['name']}: {say(t['ends'] - now)} left of {say(t['length'])}" for t in rows) + "."


def situation():
    """A line for her situation while any timer runs."""
    with _lock:
        if not _timers:
            return ""
    return "Timers running: " + describe()


# ---------------------------------------------------------------------------
# Ringing
# ---------------------------------------------------------------------------
def _ring(done, model):
    from life import alarm
    import ui

    names = [t["name"] for t in done]
    what = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    plural = "s are" if len(names) > 1 else " is"
    first = f"The {what} timer{plural} done!" if what != "timer" else "Your timer is done!"
    lines = [first, f"{what.capitalize()} timer{'s' if len(names) > 1 else ''}!", first]
    while alarm.ringing():                    # an alarm is going: after it
        time.sleep(1)
    if not getattr(config, "ALARMS_ENABLED", True):
        ui.add_message(config.AGENT_NAME.lower(), first)
        try:
            from voice.speech import speak
            speak(first)
        except Exception as e:
            logbook.warn("timers", "couldn't speak: %s", e)
        return
    snooze = alarm.ring(model, {"text": f"{what} timer", "lines": lines})
    if snooze:                                # /snooze: the same timers, again in that many minutes
        with _lock:
            for t in done:
                _timers.append({"name": t["name"], "ends": time.time() + snooze * 60, "length": snooze * 60})
            _save()
        _wake.set()


def _loop(model):
    import ui

    with _lock:
        _timers[:] = _load()
        now = time.time()
        late = [t for t in _timers if t["ends"] < now - LATE]
        for t in late:
            _timers.remove(t)
        if late:
            _save()
    for t in late:
        ui.add_message("system", f"The {t['name']} timer ended while Luna was closed.")
    while True:
        with _lock:
            now = time.time()
            done = [t for t in _timers if t["ends"] <= now]
            for t in done:
                _timers.remove(t)
            if done:
                _save()
            nxt = min((t["ends"] for t in _timers), default=None)
        if done:
            try:
                _ring(done, model)
            except Exception:
                logbook.exception("timers", "ringing failed")
            continue
        _wake.clear()
        _wake.wait(None if nxt is None else max(0.2, nxt - time.time()))


def start(model):
    if not _started[0]:
        _started[0] = True
        threading.Thread(target=_loop, args=(model,), daemon=True, name="timers").start()
