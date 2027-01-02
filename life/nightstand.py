"""The nightstand: the things the model can have with it on the portrait.

A book, Mochi the plushie, a coffee cup, a blanket and a binky. The model picks
them itself, the way it picks its clothes: in a conversation with the
use_nightstand tool (tools/nightstand.py), or in free time (mind/freetime.py).
Nothing here comes out by the clock or by the mood. Until 2026-12-28 it did, so
the coffee was only ever a morning one, and Mochi only came out on a sad mood,
which was never.

What's taken stays out until it's put back, over a restart too. The exceptions
are things that end by themselves: the book goes down when you talk to the model
(life/reading.py), and falling asleep puts the book and the cup away
(life/dozing.py). Walking off puts down whatever is in the portrait's hands.

The book, Mochi and the cup need both hands, so it's one of those at a time. The
blanket and the binky are worn, and go with anything. What each does while it's
out is its own module: life/reading.py turns pages, life/plushie.py squeezes,
life/coffee.py sips. The two worn ones have nothing to do, so they live here.

The glow sticks aren't on it: they belong to the rave set (/rave, life/music.py).

/nightstand shows what's out; /nightstand mochi takes him out, /nightstand off
mochi puts him back. /read, /plushie, /coffee and /blanket still work.
"""
import re
import threading

import config
from core import logbook

# item: what it's called, where it is once it's out, whether it needs the hands, and
# the words that mean it
ITEMS = {
    "book": {"name": "your book", "out": "your book in your hands", "hands": True,
             "words": ("book", "novel", "moonlit library")},
    "mochi": {"name": "Mochi, your moon-cat plushie", "out": "Mochi in your arms", "hands": True,
              "words": ("mochi", "plushie", "plush", "teddy bear", "teddy", "moon-cat", "stuffie", "stuffed animal", "stuffed cat")},
    "cup": {"name": "your coffee cup", "out": "your coffee cup in your hands", "hands": True,
            "words": ("cup", "mug", "coffee")},
    "blanket": {"name": "your blanket", "out": "your blanket round your shoulders", "hands": False,
                "words": ("blanket", "blankie")},
    "binky": {"name": "your binky", "out": "your binky in your mouth", "hands": False,
              "words": ("binky", "pacifier", "paci", "soother")},
}
_WORN_PROP = {"blanket": "blanket", "binky": "pacifier"}      # portrait/viewer/props.js
_KEPT = "nightstand"            # what's out, in the notebook, for the next start

_worn = {"blanket": False, "binky": False}
_own = set()                   # out, and on the nightstand when it was taken (switched_off)
_lock = threading.RLock()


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


_SWITCH = {"blanket": "PORTRAIT_BLANKET", "binky": "PORTRAIT_BINKY"}     # the worn ones' settings


def _enabled(item):
    """Is it on the nightstand (portrait.nightstand.<item>.enabled)? The book, Mochi and the
    cup ask their own module, which reads the same setting."""
    mod = _module(item)
    return mod.enabled() if mod else bool(getattr(config, _SWITCH[item], True))


def have():
    """What there is to take, out or not: all of it, less what's switched off
    (portrait.nightstand.<item>.enabled). [] on a portrait that can't show it."""
    if not shows():
        return []
    return [i for i in ITEMS if _enabled(i)]


def settle(item):
    """Just switched off in the settings: a worn one that's out goes back now. The book,
    Mochi and the cup go back on their own module's next tick (switched_off)."""
    if item in _SWITCH and switched_off(item):
        put_back(item)


def switched_off(item):
    """It's out, and has been switched off in the settings since (or the portrait swapped for one
    that can't hold it): it goes back. One you handed over with it switched off stays: /read and
    the rest work either way."""
    return item in _own and is_out(item) and item not in have()


def is_out(item):
    mod = _module(item)
    return mod.holding() if mod else _worn[item]


def out():
    """What's out now, what's in the hands first."""
    return [i for i in ITEMS if is_out(i)]


def _put_down(item):
    """What's in the hands, down. The book without the look up it gets when you interrupt."""
    return _module(item).finish(**({"look_up": False} if item == "book" else {}))


def take(item):
    """Take it out. What's in the hands goes back first when this needs them. False if
    it's out already (an empty cup is a fresh one: life/coffee.py)."""
    with _lock:
        mod = _module(item)
        if mod is None:
            if _worn[item]:
                return False
            _wear(item, True)
        else:
            for other in ITEMS:
                if other != item and ITEMS[other]["hands"] and is_out(other):
                    _put_down(other)
            from life import dozing

            if ITEMS[item]["hands"] and item != "mochi" and dozing.asleep():
                dozing.wake(startle=False)                     # nobody reads or drinks asleep: being handed one wakes it
            if not mod.begin():
                return False
        (_own.add if item in have() else _own.discard)(item)
        changed()
        return True


def put_back(item):
    """Back on the nightstand. False if it wasn't out."""
    with _lock:
        mod = _module(item)
        if mod is None:
            if not _worn[item]:
                return False
            _wear(item, False)
        elif not _put_down(item):
            return False
        changed()
        return True


def fits(items):
    """These, less what the hands have no room for: one thing at a time, the first of them."""
    want, hands = [], False
    for i in items:
        if i in want or ITEMS[i]["hands"] and hands:
            continue
        hands = hands or ITEMS[i]["hands"]
        want.append(i)
    return want


def have_out(items):
    """Exactly these out: the rest goes back, the new ones come out. What changed, as
    (taken, put back). Two that need the hands: the first of them."""
    want = fits(items)
    with _lock:
        before = out()
        back = [i for i in before if i not in want]
        for i in back:
            put_back(i)
        taken = [i for i in want if i not in before or i == "cup" and _module("cup").empty()]     # an empty one: a fresh cup
        for i in taken:
            take(i)
        return taken, back


def _wear(item, on):
    _worn[item] = on
    _emit("prop", name=_WORN_PROP[item], on=on)
    logbook.info("nightstand", "%s %s", item, "on" if on else "back")


def changed():
    """What's out is kept for the next start. Called for every change, the ones the
    routines make themselves too (falling asleep over the book)."""
    try:
        from mind import notebook

        now = out()
        if (notebook.get(_KEPT) or []) != now:
            notebook.put(_KEPT, now)
    except Exception as e:
        logbook.warn("nightstand", "couldn't keep what's out: %s", e)


def restore():
    """At startup, once each routine has told an open portrait it's holding nothing: what
    was out comes out again. Not the book: that one goes down whenever you're back."""
    try:
        from mind import notebook

        kept = notebook.get(_KEPT) or []
    except Exception:
        kept = []
    _emit("prop", name=_WORN_PROP["binky"], on=False)
    mine = have()
    for item in kept if isinstance(kept, list) else ():
        if item in mine and item != "book":
            take(item)
    changed()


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
        return f"your book ({storybook.TITLE}, next: {c['label']})" if c else ITEMS[item]["name"]
    return ITEMS[item]["name"]


def _where(item):
    if item == "cup" and _module("cup").empty():
        return "your coffee cup in your hands, empty now"
    return ITEMS[item]["out"]


def on_now():
    """What's out, as a line of its own."""
    now = out()
    return ("You have with you: " + _and(map(_where, now)) + ".") if now else "It's all on your nightstand, nothing's out."


def short(items):
    """"Mochi and the blanket", for the free time log."""
    names = {"mochi": "Mochi", "book": "the book", "cup": "the coffee cup", "blanket": "the blanket", "binky": "the binky"}
    return _and(names[i] for i in items) if items else "nothing"


def named(text):
    """The items something said names, in the order they're said."""
    said = " " + " ".join(re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split()) + " "
    found = {}
    for item, info in ITEMS.items():
        for word in info["words"]:
            at = re.search(rf" {word.replace('-', ' ')}s? ", said)
            if at:
                found[item] = min(found.get(item, at.start()), at.start())
    return sorted(found, key=found.get)


def describe():
    """A line for the prompt (mind/situation.py) about the two that are worn; the book, Mochi and
    the cup have lines of their own."""
    worn = [ITEMS[i]["out"] for i in ("blanket", "binky") if _worn[i] and shows()]
    return f"From your nightstand: {_and(worn)}" if worn else ""
