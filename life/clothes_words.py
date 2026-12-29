"""Clothes from plain words, for portrait.clothes "both" (life/clothes.py).

    from_user(text, source)   "take off your top", "put on your ocean bra", "get dressed"
    from_reply(text)          an action in the reply: *slips her top off*, *unhooks my bra*

The model's own choice, the change_outfit tool, works the same beside this.
Words are turned into what that tool takes ("ocean bra", "dress") and go
through the same code (tools/wardrobe.py change): one piece at a time, the
same names, the same rules for guests and tame mode, and one record of what's
on. So the tool never disagrees with what the words did a moment before.

The user's words count at once, before there's a reply to say no in. That is
what "both" means; "model" leaves the choice to the model alone.

Reading them: a verb and its direction ("take ... off", "put on ..."), then
the thing named. It only counts when the last word of it is something to wear:
"cherry bra" is, "cherry lipstick" and "white background" aren't.

Whose clothes: in the reply "my" and the agent's own pronoun are the avatar's
(agent.json "pronouns": *takes off his jacket* for he/him), and "your" or
another pronoun is somebody else's. A file that doesn't say reads as she/her.
"""
import re
from functools import lru_cache
from types import SimpleNamespace

from core import logbook

# whose words can change them: the user's own turns, and a touch's reply
SOURCES = ("typed", "voice", "discord", "station", "touch")

# chosen: change_outfit made a change this turn, so the reply is telling it, not
# doing it. put_on: the pieces words put on this turn. acts: actions already read.
_turn = {"chosen": False, "put_on": set(), "acts": set()}


def new_turn():
    _turn.update(chosen=False, put_on=set(), acts=set())


def chosen():
    _turn["chosen"] = True


_PLAIN = re.compile(r"\b(?:white|black|gr[ae]y|red|pink|orange|yellow|green|blue|purple|violet|brown|beige|gold|silver)\b", re.I)


def named_colour(set_):
    """Whether the user's own message names this set, or a plain colour the model found it for
    ("blue": ocean). Not the prompt: what's remembered in it names colours too."""
    from core import turnctx

    said = re.sub(r"[-_]", " ", turnctx.current().said)
    name = re.escape(re.sub(r"[-_]", " ", str(set_)))
    return bool(_PLAIN.search(said) or re.search(rf"\b{name}\b", said, re.I))


# -- the thing named -------------------------------------------------------
# a word people use -> the piece it is (a model's own label comes first)
_PIECE = {"top": "shirt blouse tshirt tee jacket vest sweater hoodie", "tie": "necktie collar",
          "bottoms": "shorts skirt pants trousers jeans", "shoes": "boots sneakers heels",
          "socks": "stockings tights", "bra": "bralette", "panties": "knickers thong briefs",
          "nightgown": "nightie nighty nightdress negligee"}
_PIECE = {w: piece for piece, words in _PIECE.items() for w in (piece, *words.split())}
_OUTER = ("dress", "sundress", "gown", "frock", "clothes", "outfit", "uniform")
_UNDER = ("underwear", "undies", "lingerie")
_SET = ("set", "one", "ones", "pair")
_BEFORE = re.compile(r"^(?:(?:a|an|the|that|this|those|these|some|your|ur|my|her|own|pair|of|both|just|only)\s+)+")
_AFTER = re.compile(r"(?:\s+(?:back|again|up|down|too|first|completely|slowly|already|instead|yourself|myself|(?:her|him|it|them)sel(?:f|ves)|"
                    r"(?:my\s+)?(?:love|dear|darling|babe|baby|honey|sweetie|sweetheart|kitty|kitten)))+$")
_STOP = re.compile(r"\s+(?:[-\u2013\u2014]+\s|(?:before|while|so|then|when|because|if|until|as|with|from|at|in|into|onto|to|for|now|please|"
                   r"over|around|leave|leaving|not|tonight|today|lets|let's|let\s+me|i|you|and\s+then|and\s+into)\b).*$")
_NOT_YOURS = re.compile(r"\b(?:my|his|her|their|our)\b")         # in the user's words: theirs or somebody else's


def _agent():
    """How the reply's own words read, for the pronouns the agent goes by."""
    import config

    return _agent_words(*(getattr(config, "AGENT_PRONOUNS", None) or ("she", "her", "her")))


@lru_cache(maxsize=8)
def _agent_words(they, them, their):
    own = rf"(?:my|{their})"
    # him and his are somebody else's unless they're the agent's, and so on
    others = "|".join(w for w in ("his", "her", "their") if w != their)
    away = "|".join(["you", "your"] + ([] if they == "he" else ["him", "his"]) + ([] if they == "she" else ["her"]))
    return SimpleNamespace(
        own=own,
        theirs=re.compile(rf"\b(?:your|ur|{others})\b"),
        before=re.compile(rf"^(?:(?:{their})\s+)+"),
        verbs=_grammar("agent", own, away),
        down_to=re.compile(_UNDRESSED.replace("{OWN}", own)),
        not_done=re.compile(_NOT_DONE + rf"|\b(?:off|from|out\s+of)\s+(?:of\s+)?(?:{away})\b"),
        gone=re.compile(_GONE.replace("{OWN}", own)),
        mine=re.compile(rf"\b(?:{their}|my|the|this)\s+((?:[a-z-]+\s+)?[a-z-]+)"))


def _things(text, who, got, off=False, all_of_it=True, bare_set=True):
    """What's named in a piece of a sentence, as change_outfit takes it. all_of_it: "everything"
    counts. bare_set: a set's name alone does ("ocean", not only "the ocean set")."""
    import config
    from life.clothes import kind

    text = re.sub(rf"\b{re.escape(str(config.AGENT_NAME).lower())}\b", " ", text)
    labels = {kind(p) for p in got.get("pieces") or []}
    own = got.get("outfit_pieces") or {}
    every = labels | {kind(p) for ps in own.values() for p in ps}
    outfits, sets = list(got.get("outfits") or []), list(got.get("sets") or [])
    spaced = lambda name: re.sub(r"[-_]", " ", str(name).lower())
    out = []
    for item in re.split(r"\s*(?:[,&+/]|\band\b)\s*", _STOP.sub("", f" {text.strip()}").strip()):
        item = _AFTER.sub("", " ".join(item.replace("t-shirt", "tshirt").replace("night dress", "nightdress").split()))
        if (_NOT_YOURS if who == "you" else _agent().theirs).search(item) or " or " in item:    # "your dress or your bra": not for this to pick
            continue
        item = _BEFORE.sub("", item if who == "you" else _agent().before.sub("", item))
        item = re.sub(r"[-_]", " ", item)
        words = item.split()
        if not 0 < len(words) <= 5:
            continue
        head, rest = words[-1], " ".join(words[:-1])
        named = next((s for s in sets if bare_set and spaced(s) == item or head in _SET and spaced(s) in f" {rest} "), "")
        whole = next((n for n in sorted(every | set(outfits), key=len, reverse=True)
                      if f" {item}".endswith(f" {spaced(n)}")), "")
        piece = whole or _PIECE.get(head, "")
        if item in ("everything", "all", "it all"):
            out += ["everything" if off else "dressed"] if all_of_it else []
        elif named:
            out.append("underwear" if off else named)   # "the ocean set": all of it
        elif head in _UNDER:
            out.append(item)
        elif piece and piece in every | set(outfits):
            # "your top" in the nightgown: what's on over the underwear
            out.append("dress" if off and piece in ("top", "bottoms") and own and piece not in labels
                       else f"{rest} {piece}".strip() if not whole else item)
        elif head in _OUTER or piece in ("top", "bottoms"):
            out.append("dress" if head != "clothes" or off else "dressed")
    return out


# -- the verbs -------------------------------------------------------------
def _forms(words):
    """Each verb as it's written about someone: slip, slips, slipping."""
    out = []
    for w in words.split("|"):
        ing = w[:-1] + "ing" if w.endswith("e") else w + w[-1] + "ing" if re.search(r"[^aeiou][aeiou][dgpt]$", w) else w + "ing"
        out += [w, w[:-1] + "ies" if w.endswith("my") else w + "es" if w.endswith("h") else w + "s", ing]
    return "|".join(out)


_G = r"((?:(?!\b(?:{V})\b)[^.!?;:]){{1,70}})"                 # what follows, up to the next verb
_O = r"((?:(?!\b(?:{V})\b)[^.!?;:]){{1,50}}?)"                # what's between the verb and its "off"
_ON_WHAT = r"(?!\s+(?:the|a|an|that|this|your|my|her|his|their|its)\b)"        # "put your dress on the chair"


def _grammar(who, own="", away="you|your|him|his|me|my"):
    """The verbs for the user's words (who: you) or the reply's actions (who: agent). own: the
    words for the agent's own; away: whose it can't be off ("slips the tie off your neck")."""
    f = _forms if who == "agent" else (lambda w: w)
    off_whom = rf"(?!\s+(?:of\s+)?(?:{away})\b)"
    move, out_of = f("take|pull|slip|peel|get|kick|slide|tug|shrug|wriggle|throw"), f("slip|slide|get|step|wriggle|climb|shimmy" + ("|strip" if who == "agent" else ""))
    drop, put = f("remove|shed|unhook|unclasp|unfasten|unzip" + ("|lose|ditch|drop" if who == "you" else "")), f("put|pull|slip|get|throw|tug")
    change, wear = f("change|switch"), "wear" if who == "you" else "(?!)"
    v = "|".join([move, out_of, drop, put, change, "wear", f("let|drop")])
    # "remove everything" and "change to white" are as likely about a page or some code:
    # those two count only with a piece or "set" said
    fill = lambda p: re.compile(p.replace("{G}", _G.format(V=v)).replace("{O}", _O.format(V=v)))
    off = [rf"\b(?:{move})\s+(?:right\s+|back\s+)?of{{1,2}}\s+{{G}}", rf"\b(?:{move})\s+{{O}}\s+off\b{off_whom}",
           (rf"\b(?:{drop})\s+{{G}}", {"all_of_it": False}), rf"\b(?:{out_of})\s+(?:right\s+)?out\s+of\s+{{G}}"]
    on = [rf"\b(?:{put})\s+(?:back\s+)?on\s+{{G}}", rf"\b(?:{put})\s+{{O}}\s+(?:back\s+)?on\b{_ON_WHAT}",
          rf"\b(?:{change}|{out_of})\s+(?:back\s+)?into\s+{{G}}", (rf"\b(?:{change})\s+(?:back\s+)?to\s+{{G}}", {"bare_set": False}),
          rf"\b(?:{wear}|try\s+on|gets?\s+dressed\s+in)\s+{{G}}", r"\band\s+(?:back\s+)?into\s+{G}"]
    on += [rf"\b(?:{put})\s+{{O}}\s+back\s+(?:up|into\s+place)\b"]
    if who == "agent":
        off += [rf"\b(?:{f('pull|tug|slide|lift')})\s+{{O}}\s+(?:up\s+)?over\s+{own}\s+head",
                rf"\b(?:{f('pull|slip|slide|push')})\s+{{O}}\s+down\s+(?:(?:over|past|off)\s+)?{own}\s+shoulders",
                # down the hips or legs is off for what's worn there; a dress is only being smoothed down
                rf"\b(?:{f('pull|slip|slide|push')})\s+(?!(?:[a-z-]+\s+){{0,4}}(?:dress|\w*gown|nightie|nighty|top|shirt)\b){{O}}\s+down\s+"
                rf"(?:(?:over|past|off)\s+)?{own}\s+(?:hips|legs|thighs)",
                rf"\b(?:{f('drop')})\s+{{O}}\s+(?:to|on|onto|around)\s+(?:the\s+floor|{own}\s+(?:feet|ankles))",
                rf"\b(?:{f('let')})\s+{{O}}\s+(?:slide|slip|fall|drop)\b"]
    return [[(fill(p[0]), p[1]) if isinstance(p, tuple) else (fill(p), {}) for p in ps] for ps in (off, on)]


_VERBS = _grammar("you")            # the user's; the reply's are _agent().verbs

# all of them at once. "strip" alone only as something asked: not "the comic strip",
# "strip out the comments", "dresses the wound", "pull your dress up"
_OF_IT = r"(?!\s+(?:out|the|a|an|this|that|those|these|it|them|him|from)\b)"
_UNDRESSED = (r"\bstrips\b(?!\s+(?:of|out)\b)" + _OF_IT + r"|\bstrip(?:ping)?\s+(?:down|off)\b|\bundress(?:es|ing)?\b(?!\s+you\b)" + _OF_IT
              + r"|\bgets?\s+undressed\b|\bdown\s+to\s+{OWN}\s+(?:underwear|undies|bra|boxers|briefs)\b")
_WHOLE = {
    "you": ((re.compile(r"\b(?:get|go|be|strip)\s+(?:completely\s+|totally\s+|all\s+the\s+way\s+)?(?:naked|nude|bare)\b|\b(?:naked|nude)\s+for\s+me\b"), "", "everything"),
            (re.compile(r"(?:^|,\s*|\b(?:you|please|now|and|then|gonna|wanna|go|to)\s+)strip(?:\s+(?:down|off))?\b(?!\s*(?:tease|club|mall|steak|light|search))" + _OF_IT +
                        r"|\bundress\b" + _OF_IT + r"|\bget\s+undressed\b|\bdown\s+to\s+(?:your|ur)\s+(?:underwear|undies|bra|panties|boxers|briefs)\b"), "", "dress"),
            (re.compile(r"\bget\s+dressed\b(?!\s+in\b)|(?<!your )(?<!ur )(?<!the )(?<!that )(?<!a )(?<!my )\bdress\s+(?:back\s+)?up\b(?!\s+(?:as|like)\b)|\bclothes\s+back\s+on\b|\bcover\s+up\b"), "dressed", "")),
    "agent": ((re.compile(r"\b(?:get|strip)s?\s+(?:completely\s+|all\s+the\s+way\s+)?(?:naked|nude|bare)\b"), "", "everything"),
            (None, "", "dress"),                           # _UNDRESSED, in the agent's own words
            (re.compile(r"\bgets?\s+dressed\b(?!\s+in\b)|(?<!the )(?<!my )(?<!of )\bdresses\b(?!\s+you\b)" + _OF_IT), "dressed", "")),
}

# Not asked: told not to, or about something else than now
_NOT_ASKED = re.compile(r"\b(?:don'?t|do\s+not|never|keep|without)\b|\bstop\s+\w+ing\b"
                        r"|\b(?:did|do|are|is|was|were|have|had|has|when|whenever|if|should|shall|may)\s+(?:i|you|she|he|we|they)\b"
                        r"|\b(?:can|could)\s+(?:i|we|he|she|they)\b")
_ASKING = re.compile(r"\b(?:can|could|will|would)\s+you\b|\bplease\b|\bhow\s+about\b")
_ING = {"taking": "take", "putting": "put", "wearing": "wear", "removing": "remove", "changing": "change", "slipping": "slip"}
# Not done: not yet, not at all, or to the user
_NOT_DONE = (r"\b(?:doesn'?t|does\s+not|don'?t|do\s+not|won'?t|will\s+not|not\s+yet|keeps?|refuses?|teases?|pretends?|almost|"
             r"starts?\s+to|starting\s+to|about\s+to|going\s+to|gonna|wants?\s+to|(?:think|talk)(?:s|ed|ing)?\s+about|imagin(?:e|es|ing))\b"
             r"|\byou\s+(?:undress|get\s+undressed|strip|get\s+naked)\b")
# "the dress slips to the floor", "pulls it over my head": the piece was named before
_GONE = (r"\b(?:slip|slide|fall|drop|pool|crumple)s?\s+(?:down\s+)?(?:to|onto|on|around|at)\s+(?:the\s+floor|{OWN}\s+(?:feet|ankles))\b"
         r"|\bpull(?:s|ing)?\s+(?:it|them)\s+(?:off|up\s+over\s+{OWN}\s+head|over\s+{OWN}\s+head|down\s+(?:over|past|off)\s+{OWN}\s+(?:shoulders|hips))"
         r"|\blet(?:s|ting)?\s+(?:it|them)\s+(?:slide|slip|fall|drop)\b|\bstep(?:s|ping)?\s+out\s+of\s+it\b")


def read(text, who, got):
    """([to put on], [to take off]) in change_outfit's words, from what the
    user said (who: you) or one action in the reply (who: agent)."""
    from tools.wardrobe import _EXCEPT

    agent = who == "agent" and _agent()

    t = re.sub(r"[’`]", "'", str(text or "").lower())
    if who == "you":
        t = re.sub(r"\bwhy\s+don'?t\s+you\b", "would you", t)
        t = re.sub(rf"\b(would\s+you\s+mind|how\s+about)\s+({'|'.join(_ING)})\b", lambda m: f"{m[1]} {_ING[m[2]]}", t)
        t = re.sub(r"\bwear\s+nothing\s+(?:but|except)\s", "take everything off and put on ", t)
    on, off = [], []
    t = re.sub(r"(?<!everything)(?<!clothes)(?<!all),?\s+but\s+", ". ", t)
    for said in re.findall(r"[^.!?;\n]+[.!?;]*", t):
        if agent and agent.not_done.search(said) or who == "you" and (
                _NOT_ASKED.search(said) or "?" in said and not _ASKING.search(said)):
            continue
        said = said.strip(" .!?;")
        whole = next(((w, x) for rx, w, x in _WHOLE[who] if (rx or agent.down_to).search(said)), None)
        if whole:
            on += [whole[0]] if whole[0] else []
            off += [whole[1]] if whole[1] else []
            continue
        said, *leave = _EXCEPT.split(said, maxsplit=1)
        took = []
        verbs = agent.verbs if agent else _VERBS
        for rx, how in verbs[0]:
            for m in rx.finditer(said):
                took += _things(m.group(1), who, got, off=True, **how)
        if took and leave:                              # "everything but your bra"
            but = _things(leave[0], who, got, off=True)
            took[-1] += " but " + " and ".join(but) if but else ""
        off += took
        for rx, how in verbs[1]:
            for m in rx.finditer(said):
                on += _things(m.group(1), who, got, **how)
    if agent and not on and not off and agent.gone.search(t) and not agent.not_done.search(t):
        off = next((x for x in ([*_things(m.group(1), who, got, off=True)] or [*_things(m.group(1).split()[0], who, got, off=True)]
                                for m in agent.mine.finditer(t)) if x), [])
    return list(dict.fromkeys(on)), list(dict.fromkeys(off))


# -- what it does ----------------------------------------------------------
def _counts(source):
    from core import turnctx
    from life import clothes
    from tools import wardrobe

    turn = turnctx.current()
    return (clothes.mode() == "both" and (source or turn.source) in SOURCES and not turn.speaker and not turn.job
            and wardrobe._has_clothes())


def _in_no_mood():
    """Cool, holding a grudge or walked off: nothing comes off on the user's word."""
    try:
        from mind import mood

        now = mood.portrait_state()
        return bool(now.get("hold") or {"grudge", "cool"} & set(now.get("tags") or []))
    except Exception:
        return False


def _change(on, off, who, text):
    from life import clothes
    from tools import wardrobe

    if on or off:
        before = set(wardrobe._Look(clothes.known()).on())
        said = wardrobe.change(", ".join(on), ", ".join(off))
        _turn["put_on"] |= set(wardrobe._Look(clothes.known()).on()) - before
        logbook.info("clothes", "%s: %r -> wear %s, take off %s: %s", "the user's words" if who == "you" else "the reply's action",
                     text[:120], on, off, said[:120])


def from_user(text, source=""):
    """The user's message, as its turn starts."""
    from core import turnctx
    from life import clothes

    if (source or turnctx.current().source) in SOURCES:
        turnctx.current().said = str(text or "")
    if not _counts(source):
        return
    try:
        on, off = read(text, "you", clothes.known())
        _change(on, [] if off and _in_no_mood() else off, "you", str(text))
    except Exception:
        logbook.exception("clothes", "reading the user's words for clothes failed")


def _telling(item, got):
    """Taking off what words put on this turn: that's the reply telling how it went
    on. Asked for the bra, it wrote *pulls the bra over my head* (#992); asked for
    the nightgown, *slips out of my dress*."""
    from tools import wardrobe

    look = wardrobe._Look(got)
    on = set(look.on())
    wardrobe._take_off([item], look, look.outfit)
    return bool(_turn["put_on"] & (on - set(look.on())))


def from_reply(text):
    """The reply as it's written: each finished action, once a turn."""
    from life import clothes, gestures

    if _turn["chosen"] or not _counts(""):
        return
    try:
        for act in gestures.actions(text):
            if len(act) < 3 or act in _turn["acts"]:
                continue
            _turn["acts"].add(act)
            got = clothes.known()
            on, off = read(act, "agent", got)
            _change(on, [x for x in off if not _telling(x, got)], "agent", act)
    except Exception:
        logbook.exception("clothes", "reading the reply's actions for clothes failed")
