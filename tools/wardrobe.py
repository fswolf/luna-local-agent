"""What she has on, piece by piece, by her own choice (life/clothes.py).

In a conversation this tool is what changes her clothes. The portrait page used
to do it from the user's words the moment they were sent: told "I'm not feeling
it right now", he got the shirt off anyway (2026-11-28). So she calls this, for
all of what she was asked or some of it, or she says no and doesn't. A change
she only describes doesn't happen, and it's a missed call: thumbs down, and the
patch learns from it. With portrait.clothes on "both", plain words count as well
(life/clothes_words.py), through change() here: one way to dress her, not two.

Everything on is in one set: naming one changes all of it, unless the user asked
for a piece in a colour of its own. The page reports what there is (outfits.json)."""
import json
import random
import re

from life import clothes_lang

from . import routing, tool


def _now():
    from life import clothes

    return clothes.known()


def _has_clothes():
    """A portrait model with something to change, unless the conversation
    isn't to change it (portrait.clothes off)."""
    try:
        from life import clothes

        got = _now()
        return clothes.mode() != "off" and got.get("wearing") != "none" and bool(
            got.get("pieces") or len(got.get("sets") or []) > 1 or len(got.get("outfits") or []) > 1)
    except Exception:
        return False


def _and(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _spaced(text):
    """ words with single spaces, padded: "night-sky" and "Night sky" meet """
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", str(text).lower()).split()) + " "


def _named(item, names):
    """The names in what was asked, longest first and each word once, so
    "light blue" isn't taken for "blue". The same length: the one said first
    (white or ocean was a coin toss each start, 2026-12-28)."""
    spoken, found = _spaced(item), []
    for name in sorted({str(n) for n in names}, key=lambda n: (-len(n), spoken.find(_spaced(n)), n)):
        if _spaced(name) in spoken:
            found.append(name)
            spoken = spoken.replace(_spaced(name), " ", 1)
    return found


_EXCEPT = re.compile(r"\b(?:but|except(?:\s+for)?|apart\s+from|other\s+than)\b", re.I)


def _items(text):
    return [x for x in re.split(r"\s*(?:[,;&+/]|\band\b)\s*", str(text or "").strip().lower()) if x.strip(" .!'\"")]


_SET_WORDS = {"the", "my", "a", "an", "in", "one", "matching", "colour", "color"}


def _only_a_set(item, look):
    """"lavender", "the lavender set": a set and nothing else. A "white shirt" is some shirt, not the white set."""
    spoken = _spaced(item)
    for name in _named(item, look.sets):
        spoken = spoken.replace(_spaced(name), " ", 1)
    return bool(_named(item, look.sets)) and ("set" in spoken.split() or not set(spoken.split()) - _SET_WORDS - set(clothes_lang.words().underwear))


def _apart(items, look):
    """"top with the lavender set": the top, and the set. Left as one it read as a lavender top,
    which isn't a thing, and the set was dropped (2026-12-28). Only when each part names
    something; a "white shirt" beside a set is a shirt it hasn't got, and says nothing about the set."""
    things, out = look.every_piece() + look.outfits, []
    for item in items:
        parts = [x.strip() for x in re.split(r"\b(?:with|over|under)\b", item)]
        known = [x for x in parts if _named(x, things) or _only_a_set(x, look)]
        out += known if len(parts) > 1 and known and all(_named(x, things + look.sets) for x in parts) else [item]
    return out


_ALL = ("everything", "all", "naked", "nude")


def _says(spoken, words):
    return any(f" {w} " in spoken for w in words)


def _underwear(spoken):
    """Whether a word for all of the underwear is in it (portrait/clothes.json)."""
    return _says(spoken, clothes_lang.words().underwear)


def _outfit(spoken):
    """Whether a word for the whole outfit is in it: dress, clothes, outfit..."""
    return _says(spoken, clothes_lang.words().outfit)


def _in_labels(items, look, on=None):
    """What was asked for, by the pieces' labels: this model's own names for them ("dress" is
    Sora's top), then, where nothing in it is one it has, the words people use ("nightie")."""
    known = look.every_piece() + look.outfits + look.sets
    out = []
    for item in items:
        item = clothes_lang.to_labels(item, on)
        if not _named(item, known) and not _underwear(_spaced(item)) and not _outfit(_spaced(item)):
            piece, rest = clothes_lang.piece_for(" ".join(re.sub(r"[-_]", " ", item).split()), look.every_piece() + look.outfits)
            item = f"{rest} {piece}".strip() if piece else item
        out.append(item)
    return out


class _Look:
    """What she has on, while a call changes it."""

    def __init__(self, got):
        from life.clothes import kept, kind, _under

        self.kind, self.got = kind, got
        self.per_outfit = {o: [str(p) for p in ps] for o, ps in (got.get("outfit_pieces") or {}).items()}
        self.pieces = [kind(p) for p in got.get("pieces") or []]
        self.under = list(dict.fromkeys(p for p in self.pieces if _under(p)))
        self.keep = kept(got)
        self.outfits = list(got.get("outfits") or [])
        self.everyday = self.outfits[0] if self.outfits else ""
        self.sets = list(got.get("sets") or []) if len(got.get("sets") or []) > 1 else []
        self.outfit = got.get("outfit") or self.everyday
        self.set, self.colours = got.get("set") or "", dict(got.get("colours") or {})
        self.off = {kind(p) for p in got.get("off") or []}
        # goes with every outfit: the underwear, and kept pieces like socks
        self.shared = [p for p in dict.fromkeys(self.pieces) if p in self.under or p in self.keep]

    def outer(self, outfit=None):
        """An outfit's own pieces, over the underwear."""
        outfit = self.outfit if outfit is None else outfit
        return self.per_outfit.get(outfit) or [p for p in dict.fromkeys(self.pieces) if p not in self.shared]

    def name(self, outfit):
        """An outfit as it's said: Sora's "clothes" are the dress."""
        return clothes_lang.outfit_called(outfit, self.per_outfit.get(outfit))

    def every_piece(self):
        return list(dict.fromkeys([p for ps in self.per_outfit.values() for p in ps] + self.pieces))

    def on(self):
        """[pieces on, outer ones first]"""
        return [p for p in dict.fromkeys(self.outer() + self.shared) if p not in self.off]

    def state(self):
        return self.outfit, self.set, self.colours, self.off

    def change_into(self, outfit, only=None):
        """Into another outfit; the underwear and socks stay as they are. only: just these pieces of it."""
        if outfit != self.outfit:
            self.off -= set(self.outer())
            self.outfit = outfit
            self.off |= set(self.outer()) - set(only) if only else set()

    def says(self):
        """What she has on now, in words she can go by; "" on a model that doesn't say."""
        if not self.every_piece():                  # outfits or sets, and no word on the pieces: not "nothing on"
            what = self.name(self.outfit) or (f"the {self.set} set" if self.sets and self.set else "")
            return f"You have on: {what}." if what else ""
        def named(p):
            colour = self.colours.get(p) or (self.set if p in self.under and self.sets else "")
            return f"{colour} {clothes_lang.called(p)}".strip()
        on = self.on()
        return ("You have on: " + ", ".join(map(named, on)) + "." if on else "You have nothing on.")


def _nothing_called(items, look):
    # The names are whoever made them (ocean, sakura), not what you'd call them:
    # the model picks the close one, and is told the names to pick from
    have = [f"Your pieces: {', '.join(map(clothes_lang.called, look.every_piece()))}."] if look.every_piece() else []
    if len(look.outfits) > 1:
        have.insert(0, f"Your outfits: {', '.join(map(look.name, look.outfits))}.")
    if look.sets:
        have.append(f"Your underwear sets: {', '.join(look.sets)}.")
    what = f"There's nothing called {_and([repr(x) for x in items])}. " if items else ""
    return what + " ".join(have)


def _put_on(items, look):
    """Outfits and "dressed" first, single pieces and sets after, so a piece
    named beside an outfit goes on with it. What it didn't know."""
    unknown, later, set_ = [], [], ""
    for item in _apart(items, look):
        sets, spoken = _named(item, look.sets), _spaced(item)
        pieces = _named(item, look.every_piece())
        outfits = [o for o in _named(item, look.outfits) if o != look.everyday or not (pieces or sets)]
        if _underwear(spoken):
            pieces += [p for p in look.under if p not in pieces]
        if outfits:
            if outfits[0] == look.everyday:
                look.change_into(look.everyday)
                look.off -= set(look.pieces) | set(look.outer())
            else:
                look.change_into(outfits[0])
                look.off -= set(look.outer())
        elif " dressed " in spoken or (" clothes " in spoken and not pieces):
            look.change_into(look.everyday)
            look.off -= set(look.pieces) | set(look.outer())
        elif not pieces and not sets and _outfit(spoken):
            look.change_into(look.everyday)
            look.off -= set(look.outer())
        elif not pieces and not sets:
            unknown.append(item)
        if pieces or sets:
            # "ocean bra and panties": both of them ocean
            set_ = sets[0] if sets else set_ if all(p in look.under for p in pieces) else ""
            later.append((pieces, set_))
    return unknown, later


def _put_on_pieces(later, look):
    """The pieces on, and what they're in: one set for everything on. Only a piece the user
    asked for in a colour of its own is in another (2026-12-26: it isn't left to the model to
    match its clothes). A set for the outfit itself ("cherry nightgown") is the set for all of it."""
    from life import clothes_words

    everyday, mains, own = look.outer(look.everyday), [], {}
    for pieces, set_ in later:
        for p in pieces or look.under:
            other = next((o for o in look.outfits if o != look.outfit and p in look.per_outfit.get(o, ())), None)
            if other and p not in look.outer() and p not in look.shared:
                look.change_into(other, only=[p])             # a piece of another outfit: that one on its own
            look.off.discard(p)
        tinted = [p for p in pieces if p not in everyday]     # a "white shirt" isn't in the white set
        if not set_ or pieces and not tinted:
            continue
        if tinted and all(p in look.shared for p in tinted) and clothes_words.named_colour(set_):
            own.update({p: set_ for p in tinted})
        else:
            mains.append((any(p in look.shared for p in tinted), set_))        # the outfit's, or a whole set, first
    main = min(mains, key=lambda m: m[0])[1] if mains else ""
    under = {{**look.colours, **own}.get(p) for p in look.under}
    if not main and own and len(under) == 1 and None not in under:
        main, own = under.pop(), {}                           # all of the underwear in one, even piece by piece: that's the set
    if main:
        look.set, look.colours = main, {}
    look.colours = {p: c for p, c in {**look.colours, **own}.items() if c != look.set}


def _take_off(items, look, start):
    unknown = []
    for item in items:
        spoken = _spaced(item)
        pieces = _named(item, look.every_piece())
        if _says(spoken, _ALL):
            pieces = [p for p in look.outer(start) + look.shared if p not in look.keep]
        elif _underwear(spoken):
            pieces += look.under
        elif not pieces and (_outfit(spoken) or _named(item, look.outfits)):
            pieces = look.outer(start)
        if not pieces:
            unknown.append(item)
        look.off |= {p for p in pieces if p in look.outer() or p in look.shared}
    return unknown


def _not_on(items, start):
    """The pieces asked off that belong to another outfit than the one on: the nightgown, in its dress."""
    return [p for item in items for p in _named(item, start.every_piece()) if p not in start.outer() and p not in start.shared]


def _has_to_wear():
    """"You have: bra, dress, nightgown, panties, socks." by what they're called; "" when it isn't known."""
    from life import clothes

    got = clothes.known()
    pieces = {clothes.kind(p) for ps in (got.get("pieces") or [], *(got.get("outfit_pieces") or {}).values()) for p in ps}
    names = sorted(map(clothes_lang.called, pieces)) + sorted(set(got.get("outfits") or []) - pieces - {"clothes"})
    return f"You have: {', '.join(names)}." if names else ""


def _what_there_is():
    """What this portrait has to wear, for matching what's said to this tool (tools/routing.py ABOUT_NOW):
    "take off your bra" matches a wardrobe that says it holds one."""
    from life import clothes

    got = clothes.current()
    sets = sorted(got.get("sets") or []) if any(clothes._under(p) for p in got.get("pieces") or []) else []
    return (_has_to_wear() + (f" Underwear sets: {', '.join(sets)}." if sets else "")).strip()


routing.ABOUT_NOW["Wardrobe"] = _what_there_is


def _own_examples(spec):
    """change_outfit with what this avatar has, by name, and examples from it: "bra, panties" means
    nothing on one in a shirt and boxers. One that has those keeps the examples as they are."""
    from life import clothes

    pieces = list(dict.fromkeys(clothes.kind(p) for p in clothes.known().get("pieces") or []))
    if not pieces:
        return spec
    spec = json.loads(json.dumps(spec))
    spec["function"]["description"] += " " + _has_to_wear()
    if {"bra", "panties"} <= set(pieces):
        return spec
    pieces.sort(key=lambda p: not clothes._under(p))                 # underwear first, as in the words it stands for
    pieces = [clothes_lang.called(p) for p in pieces]
    one, two, some = pieces[0], ", ".join(pieces[:2]), ", ".join(pieces[:3])
    text = json.dumps(spec)
    for was, own in (("'bra, panties, nightgown'", some), ("'bra, panties'", two), ("everything but bra", f"everything but {one}"), ("'bra'", one)):
        text = text.replace(was, own if was.startswith("every") else f"'{own}'")
    return json.loads(text)


@tool(
    "change_outfit",
    "Change what you have on in your portrait, one piece or several at once. Your clothes only change when you "
    "call this: writing that you put something on or took it off changes nothing. It's your choice: do all of "
    "what the user asks, only part of it, or say no and don't call it.",
    {
        "wear": {
            "type": "string",
            "description": "What to put on, with commas between: a piece ('bra'), several ('bra, panties, nightgown'), "
                           "an underwear set by its name for all of it, the set's name and a piece only when the user asks "
                           "for that piece in it, "
                           "'dressed' for your everyday clothes, or 'list' for what you have.",
        },
        "take_off": {
            "type": "string",
            "description": "What to take off, with commas between: 'bra', 'bra, panties', 'everything', or 'everything but bra'.",
        },
    },
    available=_has_clothes,
    now=_own_examples,
)
def _change_outfit(wear="", take_off=""):
    from life import clothes_words

    said = change(wear, take_off)
    if said.startswith(("Done.", "It's already")):          # it chose: the reply only tells it
        clothes_words.chosen()
    return said


def change(wear="", take_off=""):
    """What change_outfit does, and says. Plain words come here too (life/clothes_words.py)."""
    from core import turnctx
    from life import clothes, clothes_words

    wear, (take_off, *leave) = _items(wear), _EXCEPT.split(str(take_off or ""), maxsplit=1)
    take_off, leave = _items(take_off), _items(leave[0]) if leave else []        # "everything but the bra"
    start, look = _Look(_now()), _Look(_now())
    here = start.outer() + start.shared
    wear, take_off, leave = _in_labels(wear, look), _in_labels(take_off, look, here), _in_labels(leave, look, here)

    if not take_off and (not wear or wear[0] in ("list", "sets", "which", "outfits")):
        return (f"{_nothing_called([], look)} {look.says()} Nothing has changed. If you want to put one of these "
                "on, call change_outfit again now with its name.")

    unknown, later = _put_on(wear, look)
    was_off = set(look.off)
    unknown += _take_off(take_off, look, start.outfit)
    left = _Look(_now())
    unknown += _take_off(leave, left, start.outfit) if leave else []
    look.off -= (left.off - start.off) - was_off
    _put_on_pieces(later, look)

    # Undressing is for the user alone, and never while tame mode is on (streaming)
    bared = [p for p in start.on() if p in look.off]
    if clothes._tame() and (bared or look.outfit in (look.got.get("not_tame") or [])
                            or (look.set, look.colours) != (start.set, start.colours)):
        return ("Not while tame mode is on (streaming): only everyday clothes, and nothing comes off. "
                "Nothing has changed. Tell the user you'll change later.")
    turn = turnctx.current()
    if bared and (turn.speaker or not turn.private):
        return "Nothing has changed: you don't take clothes off when anyone but the user is there."

    again = (f" {_nothing_called(unknown, look)} If one of these clearly fits what they asked for (a colour, or "
             "another word for it), call change_outfit again with that name now. If none fits, ask which they mean."
             if unknown else "")
    if look.state() == start.state():
        other = [] if wear or clothes_words._turn["put_on"] else _not_on(take_off, start)
        if other:
            # 2026-12-29: "take off your dress" was sent as the nightgown, which wasn't on, and "It's
            # already like that" read as done: it said the dress was off, still in it
            return (f"Nothing has changed: you're not wearing the {_and(map(clothes_lang.called, other))}. {look.says()} "
                    f"If they meant something you have on, call change_outfit again with its name now.{again}")
        # it may be what the user's words just did ("both"): done, not refused
        return f"Nothing has changed. {look.says()}{again}" if unknown else f"It's already like that. {look.says()}"

    _dress(look)
    return f"Done. {look.says()}{again}"


def _dress(look):
    from life import clothes

    # back to the page's own labels: "top" is "top 1" and "top 2" both
    labels = list(dict.fromkeys([p for p in look.got.get("pieces") or [] if look.kind(p) in look.outer() + look.shared]
                                + look.outer() + look.shared))
    numbered = {look.kind(p) for p in labels if p != look.kind(p)}
    off = [p for p in labels if look.kind(p) in look.off and not (p in numbered)]
    clothes.wear_look(look.outfit, look.set, off, look.colours)


# -- its own free time (mind/freetime.py) ------------------------------------
# There it says what it wants to have on, in its own words, and that's what goes on:
# not a change to what's on now, and not a pick from a list someone else made.
# 2026-12-25: seven free times running it wanted "the matching nightie" and got its
# everyday clothes, because "nightie" matched nothing
_WHY = re.compile(r"\s[-\u2013\u2014]+\s|\b(?:because|since|cause)\b|(?<=\w)[.!?](?:\s|$)", re.I)
_NOTHING_UNDER = re.compile(r"\b(?:and |with )?nothing (?:else|under(?:neath)?|beneath)\b(?: (?:it|them))?", re.I)
_NOTHING_BUT = re.compile(r"\bnothing (?:but|except)\b", re.I)
_LEAVING = re.compile(r"\bfrom (?:my |the )?[\w-]+ (?=(?:in)?to\b)|"
                      r"\b(?:without|no|not|minus|except(?: for)?|skip(?:ping)?|instead of|rather than|out of|tired of|done with)\b"
                      r".*?(?=[,;.]|\bbut\b|\b(?:and )?(?:in|back )?to\b|\bwith\b|$)", re.I)
# the whole answer, never a word in passing: "nothing says holiday cheer like something sparkling"
_BARE = re.compile(r"\W*(?:(?:i'm|i'll|be|go|going|wear|wearing|just|absolutely|completely|stay|staying)\W+)*"
                   r"(?:nothing(?: at all| on)?|naked|nude|bare)\W*", re.I)
_SAME = re.compile(r"\b(?:same|stay|staying|keep|keeping|leave it|no change|as (?:i am|is))\b", re.I)


def choose(text):
    """What it says it wants to have on, as a _Look to dress it in, or None when
    nothing in it means anything here. An outfit comes with its underwear unless it
    says otherwise; pieces are those pieces alone. The one rule: whatever is on is
    all in one set."""
    look = _Look(_now())
    line = next((x for x in str(text or "").splitlines() if x.strip()), "")
    line = re.sub(r"^\W*(?:because|since)\b", "", line.strip(" .!-"), flags=re.I)
    line = re.sub(r"[*`\"\u201c\u201d]", "", _WHY.split(line, maxsplit=1)[0]).lower()
    for a, means in [*clothes_lang.words().pieces.items(), *((f"{o}s", [o]) for o in look.outfits if o != look.everyday)]:
        b = next((o for o in means if o in look.outfits), "")
        line = re.sub(rf"\b{re.escape(a)}\b", b, line) if b else line
    same = _SAME.search(line)
    alone = bool(_NOTHING_UNDER.search(line) or _NOTHING_BUT.search(line))
    line = _NOTHING_BUT.sub(" ", _NOTHING_UNDER.sub(" ", line))
    leaving = " ".join(_LEAVING.findall(line))
    line = _LEAVING.sub(" ", line)
    if look.name(look.everyday) != look.everyday:               # a dress is an outfit here, like the nightgown: the underwear goes with it
        colour = "|".join(re.escape(s) for s in look.sets) or "(?!)"                # "white dress" is what it looks like, not the white set
        for a in clothes_lang.names()[look.kind(look.outer(look.everyday)[0])]:
            line = re.sub(rf"(?:\b(?:{colour})\s+)?{clothes_lang._word(a)}", look.everyday, line)
    line, leaving = clothes_lang.to_labels(line), clothes_lang.to_labels(leaving)
    without = set(_named(leaving, look.every_piece())) | (
        set(look.under) if _underwear(_spaced(leaving)) else set())

    outfit, set_, pieces, colours, last, under_it = "", "", [], {}, "", False
    for item in _items(re.sub(r"\b(?:with|over|under)\b", ",", line)):
        sets, spoken = _named(item, look.sets), _spaced(item)
        named = _named(item, look.every_piece())
        other = next((o for o in _named(item, look.outfits) if o != look.everyday), "")
        if other:
            named = [p for p in named if p not in look.outer(other)]
        elif not named and any(f" {w} " in spoken for w in ("clothes", "dressed", "everyday")):
            other = look.everyday or "clothes"
        if _underwear(spoken):
            named += [p for p in look.under if p not in named]
        last = sets[0] if sets else last if named and set(named) <= set(look.under) else ""
        outfit = outfit or other
        pieces += [p for p in named if p not in pieces]
        if named and last:
            colours.update({p: last for p in named})
        if last and (other or not named):
            set_ = set_ or last
            under_it = under_it or _only_a_set(item, look)

    here = set(look.on())
    if not set_ and same and outfit in ("", look.outfit) and set(pieces) <= here:
        return look
    under = [p for p in pieces if p in look.under]
    if outfit:
        outfit = outfit if outfit in look.outfits else look.outfit
        on = set(look.outer(outfit)) | set(under or ([] if alone else look.under))
    elif pieces:
        outfit = next((o for p in pieces if p not in look.shared for o in look.outfits
                       if p in look.per_outfit.get(o, ())), look.outfit)
        # a set of its own beside a piece that comes in none: its underwear goes on under it
        # (2026-12-28: "top, lavender set" was the top and nothing under it)
        on = set(pieces) | (set(look.under) if under_it and not under and not alone and outfit == look.everyday else set())
    elif set_:
        # only a set: what's on now, in that one. Undressed, or half in its underwear: all of it on
        half = here & set(look.under) or not here - set(look.keep)
        outfit, on = look.outfit, here | (set(look.under) if half else set())
    elif _BARE.fullmatch(line):                                     # first: "nothing, no socks" is both
        outfit, on = look.outfit, set()
    elif without:
        outfit, on = look.outfit, here
    else:
        return None
    on -= without
    on |= {p for p in look.keep if p in pieces or p not in look.off and p not in without}
    look.outfit = outfit
    look.off = {p for p in look.outer() + look.shared if p not in on}
    if look.sets:
        _colour(look, set_, colours)
    return look


def _colour(look, set_, colours):
    """One set for everything on: the one it named, the first of them if it named more, or the one it's in."""
    own = look.under + ([] if look.outfit == look.everyday else look.outer())           # the pieces that come in sets
    look.set = set_ or next((s for p, s in colours.items() if p in own), look.set)
    look.colours = {}


def wearing(look):
    """A look in a few words: "nightgown, cherry", "bra (ocean), panties, white"."""
    on = [p for p in look.on() if p not in look.keep]
    outer, under = [p for p in look.outer() if p in on], [p for p in look.under if p in on]
    if not on:
        return "nothing"
    if outer and len(outer) == len(look.outer()):
        what = look.name(look.outfit) or "clothes"
        if look.under and not under:
            what += " with nothing under it"
        elif len(under) < len(look.under):
            what += " without the " + _and([clothes_lang.called(p) for p in look.under if p not in under])
    elif not outer and len(under) == len(look.under):
        what = "just underwear"
    else:
        what = "just " + _and(map(clothes_lang.called, on))
    seen = under + (outer if look.outfit != look.everyday else [])
    if not look.sets or not seen:
        return what
    mixed = [f"{look.colours[p]} {clothes_lang.called(p)}" for p in seen if p in look.colours]
    return f"{what}, " + (", ".join(([look.set] if len(mixed) < len(seen) else []) + mixed))


def pick(text):
    """Dress it in what it says it wants to have on. (the look in words, whether
    anything changed), or None when that can't be read, or isn't for a stream."""
    from life import clothes

    start, look = _Look(_now()), choose(text)
    if look is None:
        return None
    if look.state() == start.state():
        return wearing(look), False
    if clothes._tame() and (look.outfit in (look.got.get("not_tame") or []) or look.off - set(look.keep)):
        return None                     # streaming: everyday clothes, all of them
    _dress(look)
    return wearing(look), True


def on_now():
    """What it has on, as a line of its own: "You have on: nightgown, socks, cherry bra, cherry panties." """
    return _Look(_now()).says()


def wardrobe():
    """Everything it can have on, in lines for it to choose from; in tame mode, what's for a stream."""
    from life import clothes

    look = _Look(_now())
    lines, tame = [], clothes._tame()
    if tame:
        lines.append("You're on a stream: your everyday clothes, with nothing left off.")
    else:
        outfits = [o for o in look.outfits] or ([look.everyday or "clothes"] if look.outer() else [])
        random.shuffle(outfits)
        for o in outfits:
            own, name = [clothes_lang.called(p) for p in look.outer(o)], look.name(o)
            lines.append(f"- {name}" + (f": {', '.join(own)}" if own != [name] else ""))
        lines += [f"- {clothes_lang.called(p)}" for p in random.sample(look.shared, len(look.shared))]
    if look.sets:
        lines.append("Your underwear sets: " + ", ".join(random.sample(look.sets, len(look.sets))) + ".")
    lines += [look.says()] if look.says() else []
    if not tame:
        lines.append("Wear any of it, all of it, none of it, or stay as you are. An outfit goes on with your underwear "
                     "under it unless you say nothing under it; name pieces instead and it's just those."
                     + (" All of it is in one set." if look.sets else ""))
    return "\n".join(lines)
