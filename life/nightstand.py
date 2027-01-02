"""The nightstand: the things the model can have with it on the portrait.

What's on it is portrait/nightstand.json, its own file and not config.json: yours,
never pushed, made at the first start from the shipped portrait/nightstand.example.json
(core/config_file.py). A book, Mochi the plushie, a coffee cup, glow sticks, a blanket
and a binky as shipped, each with a switch, the words that mean it and its model. The model picks
them itself, the way it picks its clothes: in a conversation with the
use_nightstand tool (tools/nightstand.py), or in free time (mind/freetime.py).
Nothing here comes out by the clock or by the mood. Until 2026-12-28 it did, so
the coffee was only ever a morning one, and Mochi only came out on a sad mood,
which was never.

What's taken stays out until it's put back, over a restart too. The exceptions
are things that end by themselves: the book goes down when you talk to the model
(life/reading.py), and falling asleep puts back what's in the hands, less what it
keeps asleep (keeps_asleep: Mochi; life/dozing.py). Walking off puts down whatever
is in the portrait's hands.

Held things (hands: true) are one at a time; worn ones go with anything. The book,
Mochi and the cup have routines of their own: life/reading.py turns pages,
life/plushie.py squeezes, life/coffee.py sips. Anything else on the file is
simple: its prop shows while it's out (a .glb in portrait/props/, placed in the
pose studio), and that's all, so a new entry with a prop is a new thing to take.

The rave set (/rave, life/music.py) shows the same pacifier and glow sticks; the
portrait has one of each, whoever asked for it.

/nightstand shows what's out; /nightstand mochi takes him out, /nightstand off
mochi puts him back. /read, /plushie, /coffee and /blanket still work.
"""
import json
import os
import re
import threading
import time

import config
from core import config_file, logbook

FILE = os.path.join(config.BASE_DIR, "portrait", "nightstand.json")            # yours, never pushed
EXAMPLE = os.path.join(config.BASE_DIR, "portrait", "nightstand.example.json")  # shipped: yours is made from it
ROUTINES = ("book", "mochi", "cup")      # the ones with a routine of their own (_module)
_KEPT = "nightstand"            # what's out, in the notebook, for the next start
WATCH_EVERY = 15                # seconds between looks at the simple ones (tick)
NUMBERS = ("minutes", "sip_minutes", "wake")     # a thing's settings that are numbers (the cup's)
DEFAULTS = {"enabled": True, "minutes": 40, "sip_minutes": 4, "wake": 0.03}   # when the shipped file doesn't say

_file = {"stamp": None, "items": {}}
_out = {}                      # the simple ones: out or not
_own = set()                   # out, and on the nightstand when it was taken (switched_off)
_lock = threading.RLock()
_watching = {"thread": None}


def items():
    """What's on the file, in its order: {key: {"enabled", "name", "out", "short", "hands",
    "words", "prop", ...}}. Read again when the file changes; a broken one keeps what was
    read before, and says so in the log."""
    try:
        stamp = os.stat(_which()).st_mtime_ns
    except OSError:
        stamp = None
    if stamp != _file["stamp"]:
        _file["stamp"] = stamp
        got = _load()
        if got is not None:
            _file["items"] = got
    return _file["items"]


def _which():
    """Yours, or the shipped one until yours is made (core/config_file.py makes it at start)."""
    return FILE if os.path.exists(FILE) or not os.path.exists(EXAMPLE) else EXAMPLE


def _raw():
    """The file as it is, {...}. Raises OSError or ValueError."""
    with open(_which(), encoding="utf-8") as f:
        raw = json.load(f)
    if not isinstance(raw, dict):
        raise ValueError("it isn't a {...} of things")
    return raw


def _load():
    try:
        raw = _raw()
    except FileNotFoundError:
        logbook.warn("nightstand", "%s isn't there: nothing on the nightstand", FILE)
        return {}
    except (OSError, ValueError) as e:
        logbook.warn("nightstand", "%s can't be read (%s): what it said before stands", FILE, e)
        return None
    got = {}
    for key, entry in raw.items():
        if str(key).startswith("_"):
            continue
        if not isinstance(entry, dict) or not re.fullmatch(r"[a-z0-9_]+", str(key)):
            logbook.warn("nightstand", "%s: %r isn't a thing (a lower-case name with a {...}): left out", FILE, key)
            continue
        if key not in ROUTINES and not str(entry.get("prop") or "").strip():
            logbook.warn("nightstand", "%s: %s has no prop, so nothing to show: left out", FILE, key)
            continue
        spoken = key.replace("_", " ")
        on, why = config_file.stand_value("enabled", entry.get("enabled", True))
        if why:
            logbook.warn("nightstand", "%s: %s's enabled: %s, so it's on (true or false)", FILE, key, why)
            on = True
        name = str(entry.get("name") or f"your {spoken}")
        got[key] = {**entry, "enabled": on,
                    "hands": key in ROUTINES or entry.get("hands") is True,      # the routines hold theirs: always held
                    "keeps_asleep": entry.get("keeps_asleep") is True, "name": name,
                    "out": str(entry.get("out") or name), "short": str(entry.get("short") or f"the {spoken}"),
                    "prop": str(entry.get("prop") or "").strip(),
                    "words": _words(key, entry.get("words")) or (spoken,)}
    return got


def _words(key, words):
    """A thing's words, the ones that can be matched: letters and digits in any script, with
    spaces, hyphens and apostrophes ("moon-cat", "o'clock"). A word with other symbols in it
    ("c++", "(fan)") would be matched without them, as something else, so it's left out and
    said in the log."""
    kept = []
    for word in words if isinstance(words, list) else []:
        word = " ".join(str(word).lower().split())
        if not word:
            continue
        if not re.fullmatch(r"[\w\s'\-]+", word) or not _plain(word):
            logbook.warn("nightstand", "%s: %s's word %r has symbols in it and can't be matched: left out", FILE, key, word)
            continue
        kept.append(word)
    return tuple(kept)


def number(item, key, default):
    """One of a thing's numbers (the cup's minutes), or the default when it isn't one."""
    value = items().get(item, {}).get(key, default)
    try:
        value = float(value)
    except (TypeError, ValueError):
        return default
    return value if value == value and 0 <= value < 1e12 else default


# -- the settings page's Nightstand section (ui/settings_pane.py) -------------
def setting_paths():
    """nightstand.<thing>.enabled for each, and the cup's numbers: what the settings page shows."""
    paths = []
    for item, entry in items().items():
        paths.append(f"nightstand.{item}.enabled")
        paths += [f"nightstand.{item}.{k}" for k in NUMBERS if k in entry]
    return paths


def setting(path):
    """A nightstand.<thing>.<key> as it is in the file, or None."""
    parts = path.split(".")
    if len(parts) != 3 or parts[0] != "nightstand":
        return None
    return items().get(parts[1], {}).get(parts[2])


def shipped(path):
    """What the shipped file (nightstand.example.json) has for a nightstand.<thing>.<key>:
    what a reset puts back. DEFAULTS when it doesn't say; None for a thing it doesn't have."""
    parts = path.split(".")
    try:
        with open(EXAMPLE, encoding="utf-8") as f:
            entry = json.load(f).get(parts[1])
    except (OSError, ValueError, IndexError, AttributeError):
        entry = None
    if not isinstance(entry, dict):
        return DEFAULTS.get(parts[-1]) if parts[-1] == "enabled" else None
    return entry.get(parts[-1], DEFAULTS.get(parts[-1]))


def _readable():
    """The file for a save, or a ValueError that names it and says what's wrong with it: the
    settings page, /set and the TUI show that, not json's own words."""
    where = os.path.relpath(_which(), config.BASE_DIR)
    try:
        return _raw()
    except FileNotFoundError:
        raise ValueError(f"{where} isn't there, and neither is portrait/nightstand.example.json to make it from: "
                         "nothing to save to") from None
    except json.JSONDecodeError as e:
        raise ValueError(f"{where} can't be read (line {e.lineno}, column {e.colno}: {e.msg}): "
                         "fix it by hand, then save again") from None
    except ValueError as e:
        raise ValueError(f"{where} can't be read ({e}): fix it by hand, then save again") from None
    except OSError as e:
        raise ValueError(f"{where} can't be read ({e.strerror or e})") from None


def save_setting(path, raw):
    """Set a nightstand.<thing>.enabled or one of its numbers in the file, the rest of the
    file as it is. Returns the value. ValueError for one that isn't there or a value that
    doesn't fit, or a file that can't be read (_readable); OSError when it can't be written."""
    parts = path.split(".")
    if len(parts) != 3 or parts[0] != "nightstand" or parts[2] not in ("enabled",) + NUMBERS:
        raise ValueError(f"{path}: the nightstand's settings are nightstand.<thing>.enabled and the cup's numbers")
    with _lock:
        data = _readable()
        entry = data.get(parts[1])
        if not isinstance(entry, dict):
            raise ValueError(f"{parts[1]} isn't on the nightstand ({FILE})")
        if parts[2] != "enabled" and parts[2] not in entry:
            raise ValueError(f"{parts[1]} has no {parts[2]}: that's the cup's")
        text = str(raw).strip().lower()
        if parts[2] == "enabled":
            if isinstance(raw, bool):
                value = raw
            elif text in ("true", "on", "yes", "1"):
                value = True
            elif text in ("false", "off", "no", "0"):
                value = False
            else:
                raise ValueError(f"{path} is on/off - say true or false, not {raw!r}")
        else:
            try:
                value = float(raw)
            except (TypeError, ValueError):
                raise ValueError(f"{path} is a number, not {raw!r}") from None
            if value != value or abs(value) > 1e12 or value < 0:
                raise ValueError(f"{path} needs an ordinary number of 0 or more, not {raw!r}")
            if value == int(value) and isinstance(entry.get(parts[2], 0), int):
                value = int(value)
        entry[parts[2]] = value
        write(data)
    return value


def write(data):
    """The file, one line for each thing (core/config_file.py write_stand)."""
    config_file.write_stand(data, FILE)
    _file["stamp"] = None                                  # read again at once: the same second's stamp may not move


def _module(item):
    from life import coffee, plushie, reading

    return {"book": reading, "mochi": plushie, "cup": coffee}.get(item)


def _emit(kind, /, **data):
    try:
        from web import livefeed

        livefeed.emit(kind, **data)
    except Exception:
        pass


def shows():
    """Can the portrait show these? A 3D model can; a Live2D one or a line face has no hands."""
    return str(getattr(config, "PORTRAIT_MODEL", "")).lower().endswith((".vrm", ".glb"))


def enabled(item):
    """Is it on the nightstand (its "enabled" in the file)?"""
    return bool(items().get(item, {}).get("enabled"))


def have():
    """What there is to take, out or not: all of it, less what's switched off. [] on a
    portrait that can't show it."""
    if not shows():
        return []
    return [i for i, e in items().items() if e["enabled"]]


def held(item):
    """Does it take the hands (one at a time)?"""
    return bool(items().get(item, {}).get("hands"))


def settle(item):
    """Just switched off in the settings: a simple one that's out goes back now. The book,
    Mochi and the cup go back on their own module's next tick (switched_off)."""
    if item not in ROUTINES and switched_off(item):
        put_back(item)


def switched_off(item):
    """It's out, and has been switched off since (or taken off the file, or the portrait swapped
    for one that can't hold it): it goes back. One you handed over with it switched off stays:
    /read and the rest work either way."""
    return item in _own and is_out(item) and item not in have()


def is_out(item):
    mod = _module(item)
    return mod.holding() if mod else bool(_out.get(item))


def out():
    """What's out now, what's in the hands first."""
    now = [i for i in dict.fromkeys(list(items()) + list(ROUTINES) + list(_out)) if is_out(i)]
    return sorted(now, key=lambda i: not held(i))


def _put_down(item):
    """What's in the hands, down. The book without the look up it gets when you interrupt."""
    mod = _module(item)
    if mod is None:
        return put_back(item)
    return mod.finish(**({"look_up": False} if item == "book" else {}))


def take(item):
    """Take it out. What's in the hands goes back first when this needs them. False if
    it's out already or isn't on the file (an empty cup is a fresh one: life/coffee.py)."""
    with _lock:
        entry = items().get(item)
        if entry is None:
            return False
        mod = _module(item)
        if is_out(item) and mod is None:
            return False
        if entry["hands"]:
            for other in out():
                if other != item and held(other):
                    _put_down(other)
            from life import dozing

            if not entry["keeps_asleep"] and dozing.asleep():
                dozing.wake(startle=False)                     # nobody reads or drinks asleep: being handed one wakes it
        if mod is None:
            _show(item, True)
        elif not mod.begin():
            return False
        (_own.add if item in have() else _own.discard)(item)
        changed()
        return True


def put_back(item):
    """Back on the nightstand. False if it wasn't out."""
    with _lock:
        mod = _module(item)
        if mod is None:
            if not _out.get(item):
                return False
            _show(item, False)
        elif not _put_down(item):
            return False
        changed()
        return True


def falling_asleep():
    """Dozing off: what's in the hands goes back, less what it keeps asleep (Mochi)."""
    for item in out():
        if held(item) and not items().get(item, {}).get("keeps_asleep"):
            put_back(item)


def fits(wanted):
    """These, less what the hands have no room for: one thing at a time, the first of them."""
    want, hands = [], False
    for i in wanted:
        if i in want or held(i) and hands:
            continue
        hands = hands or held(i)
        want.append(i)
    return want


def have_out(wanted):
    """Exactly these out: the rest goes back, the new ones come out. What changed, as
    (taken, put back). Two that need the hands: the first of them."""
    want = fits(wanted)
    with _lock:
        before = out()
        back = [i for i in before if i not in want]
        for i in back:
            put_back(i)
        taken = [i for i in want if i not in before or i == "cup" and _module("cup").empty()]     # an empty one: a fresh cup
        for i in taken:
            take(i)
        return taken, back


def _prop(item):
    return items().get(item, {}).get("prop") or item


def _show(item, on):
    _out[item] = on
    _emit("prop", name=_prop(item), on=on)
    logbook.info("nightstand", "%s %s", item, "out" if on else "back")


def changed():
    """What's out is kept for the next start. Called for every change, the ones the
    routines make themselves too (falling asleep over the book). What went back leaves _own."""
    _own.intersection_update(out())
    try:
        from mind import notebook

        now = out()
        if (notebook.get(_KEPT) or []) != now:
            notebook.put(_KEPT, now)
    except Exception as e:
        logbook.warn("nightstand", "couldn't keep what's out: %s", e)


def restore():
    """At startup, once each routine has told an open portrait it's holding nothing: the simple
    ones are told to an open portrait as put away, then what was out comes out again. Not the
    book: that one goes down whenever you're back."""
    try:
        from mind import notebook

        kept = notebook.get(_KEPT) or []
    except Exception:
        kept = []
    for item in items():
        if item not in ROUTINES:
            _emit("prop", name=_prop(item), on=False)
    mine = have()
    for item in kept if isinstance(kept, list) else ():
        if item in mine and item != "book":
            take(item)
    changed()


def start():
    """The simple ones watched (tick), from main.py after restore."""
    if _watching["thread"] is None:
        _watching["thread"] = threading.Thread(target=_loop, daemon=True, name="nightstand")
        _watching["thread"].start()


def _walked_away():
    try:
        from mind import mood

        return bool(mood.away())
    except Exception:
        return False


def tick():
    """The simple ones' routine: switched off, or held and walked away from, it goes back."""
    gone = _walked_away()
    for item in out():
        if item not in ROUTINES and (switched_off(item) or gone and held(item)):
            put_back(item)


def _loop():
    while True:
        time.sleep(WATCH_EVERY)
        try:
            tick()
        except Exception as e:
            logbook.warn("nightstand", "watching the simple ones: %s", e)


# ---------------------------------------------------------------------------
# In words
# ---------------------------------------------------------------------------
def _and(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def called(item):
    """What it's called on a list of what's there: the book with where the bookmark is."""
    if item == "book":
        from life import storybook

        c = storybook.coming()
        return f"your book ({storybook.TITLE}, next: {c['label']})" if c else _entry(item)["name"]
    return _entry(item)["name"]


def _entry(item):
    """A thing's entry; one taken off the file while out still has words for it."""
    spoken = item.replace("_", " ")
    return items().get(item) or {"name": f"your {spoken}", "out": f"your {spoken}", "short": f"the {spoken}"}


def _where(item):
    if item == "cup" and _module("cup").empty():
        return "your coffee cup in your hands, empty now"
    return _entry(item)["out"]


def on_now():
    """What's out, as a line of its own."""
    now = out()
    return ("You have with you: " + _and(map(_where, now)) + ".") if now else "It's all on your nightstand, nothing's out."


def short(things):
    """"Mochi and the blanket", for the free time log."""
    return _and(_entry(i)["short"] for i in things) if things else "nothing"


_UNSPACED = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")   # kana, CJK: no spaces between words


def _plain(text):
    """Lower case, words only, one space between: "Moon-Cat!" is "moon cat". Letters of any script."""
    return " ".join(re.sub(r"[\W_]+", " ", str(text or "").lower()).split())


def named(text):
    """The items something said names, in the order they're said. A word in Japanese or Chinese,
    written without spaces, is found inside what's said ("ミルクをください" names ミルク)."""
    said = f" {_plain(text)} "
    found = {}
    for item, info in items().items():
        for word in info["words"]:
            word = _plain(word)
            if not word:
                continue
            at = (re.search(re.escape(word), said) if _UNSPACED.search(word)
                  else re.search(rf" {re.escape(word)}s? ", said))
            if at:
                found[item] = min(found.get(item, at.start()), at.start())
    return sorted(found, key=found.get)


def describe():
    """A line for the prompt (mind/situation.py) about the simple ones that are out; the book,
    Mochi and the cup have lines of their own."""
    simple = [_entry(i)["out"] for i in out() if i not in ROUTINES] if shows() else []
    return f"From your nightstand: {_and(simple)}" if simple else ""


def _or(things):
    things = list(things)
    return things[0] if len(things) == 1 else ", ".join(things[:-1]) + " or " + things[-1]


def hands_line(mine):
    """What the hands can have at once, for what's on it: "Your hands hold one thing at a time
    (the book, Mochi or the coffee cup); the blanket and the binky go with anything." Empty
    when there's nothing to say (one held thing and nothing worn)."""
    hold = [_entry(i)["short"] for i in mine if held(i)]
    worn = [_entry(i)["short"] for i in mine if not held(i)]
    parts = []
    if len(hold) > 1:
        parts.append(f"Your hands hold one thing at a time ({_or(hold)})")
    if worn and hold:
        parts.append(f"{_and(worn)} {'goes' if len(worn) == 1 else 'go'} with anything")
    if not parts:
        return ""
    line = "; ".join(parts) + "."
    return line[:1].upper() + line[1:]
