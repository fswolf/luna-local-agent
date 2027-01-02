"""What the model has with it from its nightstand, by its own choice (life/nightstand.py).

What's on it is portrait/nightstand.json, and what this tool says is built from it each
turn (_own_things): only what's switched on is named. In a
conversation this tool is what takes one or puts it back, the way change_outfit is
what changes the clothes (tools/wardrobe.py): the model calls it, or writes that it
hugs him and nothing on screen changes. In free time it's asked, and says in its
own words what it wants to have with it (pick, listing)."""
import json
import random
import re

from . import routing, tool
from .wardrobe import _EXCEPT


def _told(mine):
    """What the tool says, for what's on the nightstand. With all of it on: "Take something from
    your nightstand to have with you in your portrait, or put it back: your book, Mochi (your
    moon-cat plushie), your coffee cup, your glow sticks, your blanket or your binky. They're
    yours to use ... Your hands hold one thing at a time (the book, Mochi, the coffee cup or the
    glow sticks); the blanket and the binky go with anything." Less what's switched off.
    """
    from life import nightstand

    moves = ([f"hug {nightstand.short(['mochi'])}"] if "mochi" in mine else []) + (["put your book down"] if "book" in mine else [])
    moves = " or ".join(moves) or "pick one up or put it down"
    text = ("Take something from your nightstand to have with you in your portrait, or put it back: "
            f"{nightstand._or(nightstand.called(i) if i != 'book' else nightstand._entry(i)['name'] for i in mine)}. "
            "They're yours to use whenever you feel like it, for as long as you like. You only have one with you when you "
            f"call this: writing that you {moves} changes nothing.")
    hands = nightstand.hands_line(mine)
    return f"{text} {hands}" if hands else text


def _also():
    """For matching what's said to this tool (tools/routing.py): the things added to the file,
    which its words don't know ("your paper fan, fan")."""
    from life import nightstand

    new = [i for i in nightstand.have() if i not in _SHIPPED]
    return "Also: " + "; ".join(f"{nightstand._entry(i)['name']}, {', '.join(nightstand._entry(i)['words'])}"
                                for i in new) + "." if new else ""


_SHIPPED = ("book", "mochi", "cup", "glowsticks", "blanket", "binky")     # routing.ABOUT["Nightstand"] names these
routing.ABOUT_NOW["Nightstand"] = _also


def _own_things(spec):
    """use_nightstand naming only what's on it this turn (switched off: not a word of it)."""
    from life import nightstand

    mine = nightstand.have()
    if not mine:
        return spec
    spec = json.loads(json.dumps(spec))
    spec["function"]["description"] = _told(mine)
    return spec


def _there():
    """Something on it, on a portrait that can show it, once one has been open: a session
    that's never had one has no use for it."""
    try:
        from life import clothes, nightstand
        from web import livefeed

        return bool(nightstand.have()) and (livefeed.portrait_open() or bool(nightstand.out())
                                            or bool(clothes.known().get("wearing")))
    except Exception:
        return False


@tool(
    "use_nightstand",      # not "nightstand": its thinking says that word without meaning the tool (thoughtlog.decided)
    "Take something from your nightstand to have with you in your portrait, or put it back. They're yours to use "
    "whenever you feel like it, for as long as you like.",          # what's on it is said each turn: _own_things
    {
        "take": {
            "type": "string",
            "description": "What to take, with commas between for more than one, or 'list' for what's there and what you have.",
        },
        "put_back": {
            "type": "string",
            "description": "What to put back, with commas between for more than one, or 'everything'.",
        },
    },
    available=_there,
    now=_own_things,
)
def _use_nightstand(take="", put_back=""):
    from life import nightstand

    take, put_back = str(take or ""), str(put_back or "")
    mine, before = nightstand.have(), nightstand.out()
    wanted = nightstand.named(take)
    back, *leave = _EXCEPT.split(put_back, maxsplit=1)               # "everything but Mochi"
    leave = nightstand.named(leave[0]) if leave else []
    back = [i for i in (before if _ALL.search(back) else nightstand.named(back)) if i not in leave]

    if not wanted and not back:
        asked = " ".join(x for x in (take, put_back) if x.strip().lower() not in ("", "list"))
        what = f"There's nothing called {asked!r} on it. " if asked and not _ALL.search(asked) else ""
        return (f"Nothing has changed. {what}{_whats_there(mine)} {nightstand.on_now()} To take one, call "
                "use_nightstand again with its name.")

    missing = [i for i in wanted if i not in mine]
    wanted = [i for i in wanted if i in mine]
    room = nightstand.fits(wanted)                                  # one thing in the hands: the first it named
    wanted, no_room = room, [i for i in wanted if i not in room]

    did = [i for i in back if i not in wanted and nightstand.put_back(i)]
    took = [i for i in wanted if nightstand.take(i)]
    gone = [i for i in before if i not in nightstand.out() and i not in did]
    notes = []
    if missing:
        notes.append(f"{_names(missing)} {"aren't" if missing[1:] else "isn't"} on your nightstand.")
    if gone:
        notes.append(f"{_names(gone)} went back: your hands hold one thing at a time.")
    if no_room:
        notes.append(f"You couldn't take {nightstand.short(no_room)} as well: your hands hold one thing at a time.")
    if "book" in took:
        from life import storybook

        c = storybook.coming()
        notes.append((f"It's open at {storybook.name(c)}; you'll read it once it's quiet. " if c else "")
                     + "You'll look up and put the book down when someone talks to you next.")
    said = "Done." if did or took else "Nothing has changed: it's already like that."
    return " ".join([said, nightstand.on_now(), *notes])


_ALL = re.compile(r"\b(?:everything|all(?: of (?:it|them))?|it all)\b", re.I)


def _names(items):
    from life import nightstand

    said = nightstand.short(items)
    return said[:1].upper() + said[1:]


def _whats_there(mine):
    from life import nightstand

    return "On your nightstand: " + nightstand._and(nightstand.called(i) for i in mine) + "."


# -- its own free time (mind/freetime.py) ------------------------------------
_PART = r"(?:(?!\b(?:and|but|then)\b)[^,;.])*"          # up to the next part of what's said
# moves: the rest of what it has stays ("put the book back and take Mochi", "swap Mochi for the book")
_MOVES = [re.compile(p, re.I) for p in (
    r"\bput(?:ting)?\b" + _PART + r"\b(?:back|away|down)\b",
    r"\b(?:put(?:ting)? (?:back|away|down)|(?:back|away|down) goes?|return(?:ing)?|done with|tired of|tak(?:e|ing) off|"
    r"drop(?:ping)?|let(?:ting)? go of|set(?:ting)? (?:down|aside)|get(?:ting)? rid of)\b" + _PART,
    r"\b(?:swap(?:ping)?|trad(?:e|ing)|exchang(?:e|ing)|switch(?:ing)?|replac(?:e|ing))\b" + _PART + r"\b(?:for|with)\b")]
# left out of what it wants: "Mochi, not the book"
_WITHOUT = re.compile(r"\b(?:without|no|not|minus|except(?: for)?|instead of|rather than)\b" + _PART, re.I)
_BUT = r"(?: else)?\s+(?:but|except(?: for)?|apart from|other than)\b(.*)"
_NOTHING_BUT = re.compile(r"\b(?:nothing|none(?: of (?:it|them))?)" + _BUT, re.I)
_ALL_BUT = re.compile(r"\b(put(?:ting)? )?(?:everything|(?:it )?all(?: of (?:it|them))?)(?: (?:back|away|down))?" + _BUT, re.I)
_NOTHING = re.compile(r"\W*(?:(?:i'm|i'll|just|absolutely|having|have|with|i)\W+)*(?:nothing(?: at all| out)?|none(?: of (?:it|them))?|"
                      r"(?:don't|do not) (?:want|need|feel like)(?: having)? (?:anything|any of (?:it|them))|"
                      r"put (?:it|them|everything|it all) (?:all )?(?:back|away))"
                      r"(?:\W+(?:right now|for now|now|today|tonight|this time|with me|thanks|thank you))*\W*", re.I)
_SAME = re.compile(r"\b(?:same|stay|staying|keep|keeping|leave it|no change|as (?:it|they|i) (?:is|are|am))\b", re.I)
_MORE = re.compile(r"\b(?:add|adding|also|too|as well)\b", re.I)


def _said(text):
    """Its answer as one line: the first, and the rest of a list when it's written as one
    ("- Mochi", "- your blanket")."""
    lines = [re.sub(r"[*`\"\u201c\u201d]", "", x).strip() for x in str(text or "").splitlines()]
    lines = [x for x in lines if x]
    if not lines:
        return ""
    from life import nightstand

    items = []
    for x in lines:
        if not nightstand.named(x) or not (re.match(r"(?:[-\u2022]|\d+[.)])\s", x) or len(x.split()) <= 4):
            break
        items.append(re.sub(r"^(?:[-\u2022]|\d+[.)])\s*", "", x).rstrip(",.;"))
    line = ", ".join(items) if len(items) > 1 else lines[0]
    return re.split(r"\s[-\u2013\u2014]+\s|\b(?:because|since)\b", line, maxsplit=1)[0]          # its reason isn't part of it


def choose(text):
    """What it says it wants to have with it, as items, or None when nothing in it means
    anything here. What it doesn't name goes back, unless it only says what changes ("put
    the book back")."""
    from life import nightstand

    line, named = _said(text), nightstand.named
    now, mine = nightstand.out(), nightstand.have()
    but = _NOTHING_BUT.search(line)
    if but and named(but.group(1)):
        return [i for i in named(but.group(1)) if i in mine]
    but = _ALL_BUT.search(line)
    if but and named(but.group(2)):
        left = named(but.group(2))
        return [i for i in now if i in left] if but.group(1) else [i for i in now + mine if i in mine and i not in left]

    back, kept = [], line
    for p in _MOVES:
        back += named(" ".join(m.group(0) for m in p.finditer(kept)))
        kept = p.sub(" ", kept)
    moves = bool(back)
    back += named(" ".join(m.group(0) for m in _WITHOUT.finditer(kept)))
    wanted = [i for i in named(_WITHOUT.sub(" ", kept)) if i in mine]
    if wanted:
        keeping = now if moves or _SAME.search(kept) or _MORE.search(kept) else []        # "keep Mochi, and the blanket too"
        return [i for i in dict.fromkeys(wanted + keeping) if i not in back or i in wanted and moves]
    if back:
        return [i for i in now if i not in back]
    if _NOTHING.fullmatch(line):
        return []
    if _SAME.search(line):
        return now
    return list(dict.fromkeys(now + mine)) if _ALL.search(line) and not re.search(r"\bput", line, re.I) else None


def pick(text):
    """Have out what the model says it wants. (taken, put back, what's out now), or None
    when that can't be read."""
    from life import nightstand

    items = choose(text)
    if items is None:
        return None
    taken, back = nightstand.have_out(items)
    return taken, back, nightstand.out()


def listing():
    """What's on it and what's out, in lines to choose from. In no order: the
    first one said is the one a small model takes."""
    from life import nightstand

    mine = nightstand.have()
    hands = nightstand.hands_line(mine)
    return "\n".join([f"- {nightstand.called(i)}" for i in random.sample(mine, len(mine))]
                     + [nightstand.on_now(),
                        "Have any of it with you, or none, or stay as you are; what you don't name goes back."
                        + (f" {hands}" if hands else "")])
