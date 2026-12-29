"""The situation block: what's going on around her, right now.

A few lines at the top of every one of Ryan's turns, so she isn't
starting blind each time:

    Around you right now:
    - Focused window: firefox - Hyprland Wiki
    - Playing: Daft Punk - Veridis Quo (playing)
    - Machine: CPU 18%, RAM 21.4 of 31.2 GB free, GPU 34% busy (VRAM 11.2/16 GB)
    - Running: minecraft, zork
    - Next reminder: tomorrow 09:00 - take the bins out (in 18 hours)
    - Calendar today: 15:00-16:00: dentist (Main St); 19:00: stream
    - In your hands: your morning coffee in your mug, 3 sips in

Every line is optional and each source is cheap; anything that can't be
read (no Hyprland, no playerctl, a Mac without /proc) is simply left
out rather than guessed. The whole block is cached for a few seconds,
because a turn builds its prompt more than once.

Never on a stream-chat turn: the focused window's title and what's
playing are his business. On someone else's turn (a housemate, a guest)
his window, his reminders and his calendar stay out; the rest is the room's.

    "situation": {
        "enabled": true,
        "window": true, "music": true, "machine": true,
        "plugins": true, "reminders": true, "calendar": true, "hands": true
    }

/set situation.enabled false turns it off; /situation shows what she'd
see this turn.
"""
import importlib
import os
import shutil
import subprocess
import sys
import time

import config
from core import logbook

CACHE_SECONDS = 8

_cache = {"at": 0.0, "found": []}     # [(source name, line)]

# Left out on someone else's turn (a housemate, a guest, a stranger): his
# screen and his reminders are his business. The music, the machine and
# what she's holding are the room's.
OWNER_ONLY = ("window", "reminders", "calendar", "network")


def enabled():
    return bool(getattr(config, "SITUATION_ENABLED", True))


def _part(name):
    return bool(getattr(config, "SITUATION_PARTS", {}).get(name, True))


# ---------------------------------------------------------------------------
# Sources - each returns a line, or "" when there's nothing honest to say
# ---------------------------------------------------------------------------
def _window():
    if sys.platform == "darwin":
        # lsappinfo needs no Accessibility permission, unlike System Events.
        if not shutil.which("lsappinfo"):
            return ""
        try:
            front = subprocess.run(["lsappinfo", "front"], capture_output=True,
                                   text=True, timeout=2).stdout.strip()
            out = subprocess.run(["lsappinfo", "info", "-only", "name", front],
                                 capture_output=True, text=True, timeout=2).stdout
            name = out.split("=", 1)[-1].strip().strip('"') if "=" in out else ""
            return f"Front app: {name}" if name else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    try:
        from senses import vision

        _geometry, described = vision._active_window()
    except Exception:
        return ""

    return f"Focused window: {described}" if described else ""


def _music():
    try:
        from life import music

        heard = music.describe()           # her own ears (music.url): style and tempo too
        if heard:
            return heard
    except Exception:
        pass
    try:
        from life import musicplayer

        mine = musicplayer.describe()      # her own player, the music tool
        if mine:
            return mine
    except Exception:
        pass
    try:
        from senses import desktop

        if not desktop.media_available():
            return ""

        playing = desktop.now_playing()
    except Exception:
        return ""

    if not playing or playing.startswith("Nothing") or "reports no track" in playing:
        return ""

    return f"Playing: {playing}"


def _machine():
    parts = []

    try:
        load = os.getloadavg()[0] / max(1, os.cpu_count() or 1)
        parts.append(f"CPU {min(100, round(load * 100))}%")
    except (OSError, AttributeError):
        pass

    try:
        from core import machine

        total, available = machine.memory()

        if total and available is not None:
            parts.append(f"RAM {available:.1f} of {total:.1f} GB free")

        gpus = machine.gpus()

        if gpus:
            g = gpus[0]
            bits = []

            if g.get("busy") is not None:
                bits.append(f"{g['busy']}% busy")

            if g.get("vram_used") is not None and g.get("vram_total"):
                bits.append(f"VRAM {g['vram_used']:.1f}/{g['vram_total']:.0f} GB")

            if bits:
                parts.append("GPU " + ", ".join(bits))
    except Exception:
        pass

    return ("Machine: " + ", ".join(parts)) if parts else ""


def _plugins():
    try:
        import plugins

        on = [n for n in plugins.names() if plugins.get(n) and plugins.get(n).running()]
    except Exception:
        return ""

    return ("Running: " + ", ".join(on)) if on else ""


def _reminders():
    try:
        from life import reminders

        upcoming = reminders.pending()
    except Exception:
        return ""

    if not upcoming:
        return ""

    line = f"Next reminder: {reminders.describe(upcoming[0])}"

    if len(upcoming) > 1:
        line += f" (+{len(upcoming) - 1} more)"

    return line


def _calendar():
    """Today's events still to come, or the next one (senses/calendars.py). Read
    from what's already fetched: a turn never waits on a calendar server."""
    from senses import calendars

    return calendars.situation_line()


def _hands():
    """What she has with her on her portrait, off her nightstand: her coffee (life/coffee.py),
    her book (life/reading.py), her plushie (life/plushie.py), her blanket and binky
    (life/nightstand.py), or that she's dozed off under her blanket (life/dozing.py)."""
    out = []
    for mod in ("coffee", "reading", "plushie", "nightstand", "dozing"):
        try:
            line = importlib.import_module("life." + mod).describe()
        except Exception:
            line = ""
        if line:
            out.append(line)
    return "; ".join(out)


def _clothes():
    """What she's wearing on her portrait, and which underwear set on a model
    with sets (life/clothes.py)."""
    try:
        from life import clothes

        return clothes.describe()
    except Exception:
        return ""


def _timers():
    """The kitchen timers running, and how long each has left (life/timers.py)."""
    from life import timers
    return timers.situation()


def _weather():
    """Today's weather where the user is (senses/weather.py), from the cache."""
    from senses import weather
    return weather.situation()


def _network():
    """Devices new on the network today (senses/netmap.py), until she's told what they are."""
    from senses import netmap
    return netmap.situation()


SOURCES = (("window", _window), ("music", _music), ("machine", _machine),
           ("plugins", _plugins), ("reminders", _reminders), ("calendar", _calendar), ("hands", _hands),
           ("clothes", _clothes), ("network", _network), ("weather", _weather), ("timers", _timers))


# ---------------------------------------------------------------------------
def lines(fresh=False, owner=True):
    """The block's lines, cached for a few seconds. owner=False leaves out
    the OWNER_ONLY ones."""
    if fresh or time.monotonic() - _cache["at"] >= CACHE_SECONDS:
        _cache.update(at=time.monotonic(), found=_read())
    return [line for name, line in _cache["found"] if owner or name not in OWNER_ONLY]


def _read():
    """Every source that's switched on, read now: [(name, line)]."""
    out = []

    for name, source in SOURCES:
        if not _part(name):
            continue

        try:
            line = source()
        except Exception as e:
            logbook.debug("situation", "%s failed: %s", name, e)
            line = ""

        if line:
            out.append((name, line[:1000 if name == "hands" else 400 if name == "calendar" else 200]))   # a book, with its note, needs the words

    return out


def block():
    """The prompt block, or "" when it's off or there's nothing to say."""
    if not enabled():
        return ""

    from senses import people

    found = lines(owner=not people.guest())

    if not found:
        return ""

    return ("Around you right now (live, refreshed every turn - use it when it's relevant, "
            "don't recite it):\n" + "\n".join(f"- {line}" for line in found) + "\n")
