"""What sets off the 3D portrait's gestures (portrait/viewer/gestures.js).

portrait.gestures picks how her own replies turn into movement:

  tags      she picks: one hidden tag like [hug] where it fits, cut out
            before anything is shown or spoken. She's offered a few names
            that fit her mood (each file's offer, portrait.gestures_offered),
            about 70 prompt tokens. Keywords as a fallback.
  meaning   the embedding model compares the exchange with a short
            description of each gesture after she answers. One embedding
            call, off the turn's path. Needs the embedding server;
            keywords as a fallback.
  keywords  only *hugs*, *waves*, 🤗 ... in what she writes (the page does it)
  off       none from the conversation (idle moves and chat still work)

Chat triggers (!hug, a viewer's hi) are separate: portrait.chat_gestures.
"""

import os
import re
import threading
import time

import config
from core import logbook

MODES = ("tags", "meaning", "keywords", "off")
# The built-in gestures are files in portrait/gestures/ (wave.js,
# hug.js...). Each says what it's for ("about"), whether it's private
# (never from stream chat), and so on; read from there, so a new file is a
# new gesture with nothing else to edit.
_GESTURE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "portrait", "gestures")
_files = {"at": 0.0, "found": {}}


_QUOTED = re.compile(r"""(["'])(.*?)\1""")


def _names_in(text, field):
    """A field's list of names, idle: ['warm', 'happy'] -> ["warm", "happy"];
    idle: true -> True; missing -> []."""
    m = re.search(rf"^\s*{field}:\s*(true\b|\[[^\]]*\])", text, re.M)
    if not m:
        return []
    if m.group(1) == "true":
        return True
    return [q.group(2).strip().lower() for q in _QUOTED.finditer(m.group(1)) if q.group(2).strip()]


def _own(about):
    """A gesture file's "about" in the avatar's own pronouns (agent.json "pronouns"). The files
    say "her", which is how it stays without any: "a hand on his chest", "tilts their head"."""
    they, them, their = getattr(config, "AGENT_PRONOUNS", None) or ("she", "her", "her")
    if (them, their) == ("her", "her"):
        return about
    about = re.sub(r"\bherself\b", {"him": "himself", "it": "itself", "them": "themselves"}.get(them, them + "self"), about)
    # "in front of her chest" is whose; "in front of her," and "behind her" are who
    return re.sub(r"\bher\b(?=( [a-z])?)", lambda m: their if m.group(1) else them, about)


def builtin():
    """{name: {"about": str, "private": bool, "left": bool, "full": bool, "lewd": bool, "view": bool,
    "offer": [bands or moods], "idle": True or [bands or moods]}} for every gesture file."""
    if time.monotonic() - _files["at"] < 20:
        return _files["found"]
    found = {}
    try:
        names = sorted(f[:-3] for f in os.listdir(_GESTURE_DIR) if f.endswith(".js") and not f.startswith("_"))
    except OSError:
        names = []
    for name in names:
        try:
            with open(os.path.join(_GESTURE_DIR, name + ".js"), encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        about = re.search(r"""^\s*about:\s*(["'])(.*?)\1""", text, re.M)
        found[name] = {"about": _own(about.group(2)) if about else "",
                       "private": bool(re.search(r"^\s*private:\s*true", text, re.M)),
                       "left": bool(re.search(r"^\s*left:\s*true", text, re.M)),
                       "full": bool(re.search(r"^\s*full:\s*true", text, re.M)),
                       "lewd": bool(re.search(r"^\s*lewd:\s*true", text, re.M)),
                       "view": bool(re.search(r"^\s*view:\s*\d", text, re.M)),
                       "offer": _names_in(text, "offer") or [],
                       "idle": _names_in(text, "idle")}
    _files.update(at=time.monotonic(), found=found)
    return found


def _shown(g):
    """A gesture marked full: true only reads with all of her on screen (her
    legs), so it's offered only while the portrait is framed full body -
    otherwise it would be a tag that does nothing visible, and prompt
    tokens for nothing."""
    return not g.get("full") or str(getattr(config, "PORTRAIT_FRAME", "bust")) == "full"


def all_names():
    """Every built-in gesture, left-handed copies included."""
    out = []
    for name, g in builtin().items():
        out.append(name)
        if g["left"]:
            out.append(name + "_left")
    return out


_PARTIAL = re.compile(r"\[([a-z_]{0,24})$", re.IGNORECASE)
_clips = {"at": 0.0, "list": []}


def clips():
    """portrait/animations, re-read at most every 20 seconds, so a clip
    dropped in while she runs shows up without a restart."""
    if time.monotonic() - _clips["at"] > 20:
        try:
            from web import livefeed

            _clips["list"] = livefeed.portrait_clips()
        except Exception:
            _clips["list"] = []
        _clips["at"] = time.monotonic()
    return _clips["list"]


def names():
    """Every tag that means something: the built-ins, every clip, and her
    clothes tags (life/clothes.py), so any of them is cut from what she says."""
    from life import clothes

    return tuple(dict.fromkeys(tuple(n for n, g in builtin().items() if g["about"])
                               + tuple(c["name"] for c in clips())
                               + tuple(clothes.tag_names())))


_tag_cache = {}


def _tag():
    key = names()
    if key not in _tag_cache:
        _tag_cache.clear()
        _tag_cache[key] = re.compile(r"[ \t]*\[(" + "|".join(map(re.escape, key)) + r")\][ \t]?",
                                     re.IGNORECASE)
    return _tag_cache[key]

_turn = {"sent": set(), "asides": set(), "clothes": set()}   # gestures sent; asides already read


def mode():
    m = str(getattr(config, "PORTRAIT_GESTURES", "keywords") or "keywords").lower()
    return m if m in MODES else "keywords"


def _three_d():
    return str(getattr(config, "PORTRAIT_MODEL", "")).lower().endswith((".vrm", ".glb"))


# -- tags ----------------------------------------------------------------
# The short list she's offered in tags mode, fitting her mood. Offering all
# forty-odd gestures with descriptions cost hundreds of prompt tokens and
# read to a small model as an invitation to narrate a move in every line. A
# handful of names that fit the moment does the job. Every gesture still
# plays from an aside she writes, the keyword fallback and meaning mode.
#
# Which ones is each gesture's own: offer: ['warm', 'aroused'] in its file
# (the studio's Details tab); a clip's "offer" in clips.json the same. The
# words are the mood's own tags (mood.tags()): an arousal band (slightly
# aroused, aroused, very aroused, and the put off ones - each matches that
# band and stronger), a mood by name ('sad'), grudge, or a warmth band
# (cool neutral warm loving). Nothing here names a gesture.
BANDS = ("grudge", "cool", "neutral", "warm", "loving")


def as_names(v):
    """A gesture's or clip's offer/idle/moods as it's written: True, 'warm',
    ['warm', 'happy'] -> True or a lowercase list. Tags from before arousal
    was its own track (lewd, heated...) read as the arousal word they meant."""
    if v is True:
        return True
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, (list, tuple)):
        return []
    from mind.mood.files import LEGACY_TAGS
    out = []
    for n in v:
        n = str(n).strip().lower()
        n = LEGACY_TAGS.get(n, n)
        if n and n not in out:
            out.append(n)
    return out


def fits(names, tags):
    """How well a gesture's offer (or idle) list fits the mood's tags now
    (mood.tags(), most specific first): 2 an arousal word or the mood by
    name, 1 grudge or the warmth band, 0 not at all. True (or 'any') fits
    every mood."""
    names = as_names(names)
    if names is True or "any" in names:
        return 1
    hit = [t for t in tags if t in names]
    if not hit:
        return 0
    return 2 if any(t not in BANDS for t in hit) else 1


def idles_for(tag):
    """Gestures and clips whose idle names this mood or arousal word (idle:
    ['happy', 'aroused']): its own idle moves, alongside the "idle" in
    agent/moods.json. A band in the list (warm, cool) is the portrait's
    everyday idles instead, worked out on the page - and 'loving', both a
    band and a mood, is the band."""
    name = str(tag or "").strip().lower()
    if not name or name in BANDS:       # 'loving' is a band in these lists
        return []
    out = []
    for n, g in builtin().items():
        found = as_names(g.get("idle"))
        if isinstance(found, list) and name in found:
            out.append(n)
    for c in clips():
        found = as_names(c.get("idle"))
        if isinstance(found, list) and name in found and c["name"] not in out:
            out.append(c["name"])
    return out


def _tags():
    """The mood's tags now (mood.tags()), or neutral when there's no mood to ask."""
    try:
        from mind import mood

        return mood.tags()
    except Exception:
        return ["neutral"]


def _lewd_ok():
    """Gestures marked lewd may be offered (mood.lewd_allowed())."""
    try:
        from mind import mood

        return mood.lewd_allowed()
    except Exception:
        return False


def offered(private=True, limit=None):
    """The gesture names she's offered right now, at most limit
    (portrait.gestures_offered), fitting her mood. Gestures marked lewd only
    while arousal is in a lewd band (mood.lewd_allowed(): never while tame)."""
    lewd = _lewd_ok()
    ok = {n for n, g in builtin().items()
          if g["about"] and (private or not g["private"]) and (lewd or not g.get("lewd")) and _shown(g)}
    ok |= {c["name"] for c in clips() if c.get("about") and (private or not c.get("private"))}
    if limit is None:
        try:
            limit = int(getattr(config, "PORTRAIT_GESTURES_OFFERED", 8))
        except (TypeError, ValueError):
            limit = 8
    limit = max(0, limit)
    tags = _tags()
    offer = {n: as_names(g.get("offer")) for n, g in builtin().items()}
    offer.update({c["name"]: as_names(c.get("offer")) for c in clips()})
    # arousal or her mood by name first (sad: cry), then her band; within
    # each, the one matching the most specific tag first (very aroused before
    # aroused), then the ones offered in fewest moods - the most this mood's own
    spread = lambda n: len(offer[n]) if isinstance(offer[n], list) else len(BANDS)
    first = lambda n: min((i for i, t in enumerate(tags) if isinstance(offer[n], list) and t in offer[n]), default=len(tags))
    ranked = sorted((n for n in ok if fits(offer.get(n), tags)),
                    key=lambda n: (-fits(offer[n], tags), first(n), spread(n), n))
    out = ranked[:]
    # a mood with too few: gestures nobody has sorted yet (no offer) fill the
    # gap - never a sorted one outside its moods
    out += sorted(n for n in ok if n not in out and not offer.get(n))
    return out[:limit]


def prompt_line(private=True):
    """The system prompt's line about her body, for a 3D model: in tags
    mode a few gesture names that fit her mood (offered()), and in clothes
    tags mode (life/clothes.py) the clothes tags that fit what she has on,
    in the same line. Empty otherwise, so it costs nothing when it can't
    be used."""
    from life import clothes

    if not _three_d():
        return ""
    names = (offered(private) if mode() == "tags" else []) + clothes.offered(private)
    if not names:
        return ""
    # names only: with "(what it's for)" beside each, small models copied
    # the descriptions into the reply as stage directions
    # no advice about how to write: every rule added here changed how a
    # small model talked, which is why keywords mode is the default
    return (f"You can move on screen: put one of these where it fits: {' '.join(f'[{n}]' for n in names)}. "
            "Most replies need none.\n")


# Her own [blushing] or [gets into position]: an action in tag brackets that
# isn't a tag. Tags taught her that brackets mean "something I do", so she
# writes actions in them too, made-up tags included ([slowly_unfastens]).
# Shown as the action it is, *blushing*, *slowly unfastens*: never a
# timestamp [01:23], a number [1], a link [text](url), an index (arr[i]), or
# anything inside code she wrote (``` blocks and `inline`).
_BRACKET_ACTION = re.compile(r"(?<![\w\])\[])\[([A-Za-z][A-Za-z' ,_-]{1,118}[A-Za-z])\](?![(\[\]])")
_CODE = re.compile(r"```.*?(?:```|$)|`[^`\n]*`", re.DOTALL)


def _as_actions(text):
    if "[" not in text:
        return text
    out, at = [], 0
    act = lambda m: f"*{m.group(1).replace('_', ' ')}*"
    for code in _CODE.finditer(text):           # an unclosed ``` runs to the end (still streaming)
        out.append(_BRACKET_ACTION.sub(act, text[at:code.start()]))
        out.append(code.group(0))
        at = code.end()
    out.append(_BRACKET_ACTION.sub(act, text[at:]))
    return "".join(out)


def strip(text):
    """Text with gesture tags cut, her other bracketed actions shown as
    *actions*, and a half-written tag held back."""
    if "[" in text:
        # a space where it sat between words, nothing before punctuation
        text = _tag().sub("\0", text)
        # a tag on a line of its own goes with its line, not leaving a gap
        text = re.sub(r"\n+[ \t]*\0[ \t]*\n+", "\n\n", text)
        text = re.sub(r"^[ \t]*\0[ \t]*\n+", "", text)
        text = re.sub(r"(?<=\S)\0(?=\w)", " ", text).replace("\0", "")
        text = _as_actions(text)
    partial = _PARTIAL.search(text)

    if partial and any(n.startswith(partial.group(1).lower()) for n in names()):
        text = text[:partial.start()]

    return text


def new_turn():
    _turn["sent"] = set()
    _turn["asides"] = set()
    _turn["clothes"] = set()
    from life import clothes_words

    clothes_words.new_turn()


def from_tags(answer_text):
    """Send any tag she's written so far, once each per turn. Runs in
    every mode, so a tag never does nothing - but only tags mode asks for
    them. A move she described instead, "(beckons you over and blows a
    kiss)", plays too (from_asides)."""
    from life import clothes, clothes_words

    moves = mode() != "off"
    if "(" in answer_text or "*" in answer_text or "[" in answer_text:
        actions = _as_actions(answer_text)
        clothes_words.from_reply(actions)       # portrait.clothes "both"
        if moves:
            from_asides(actions)
    if "[" not in answer_text:
        return

    for m in _tag().finditer(answer_text):
        # the name as the file spells it (sultryBeckon), whatever case she wrote
        name = next((n for n in names() if n.lower() == m.group(1).lower()), m.group(1))

        # a clothes tag goes to the page as an outfit change; kept apart from
        # "sent" so meaning mode still reads the reply for a move
        if name.lower() in clothes.tag_names():
            if name.lower() not in _turn["clothes"]:
                _turn["clothes"].add(name.lower())
                clothes.from_tag(name)
        elif moves and name.lower() not in _turn["sent"]:
            _turn["sent"].add(name.lower())
            _emit(name, "tag")


# -- described moves -------------------------------------------------------
# Small models often narrate a move, "(bends forward, looking back over her
# shoulder)", rather than tagging it. An aside that clearly describes one
# gesture plays it; the words stay as she wrote them.
_ASIDE = re.compile(r"(?<![\w*])\*(?=[^\s*])([^*\n]*[^\s*])\*(?![\w*])|\(([^()*\n]+)\)")
_STOP = frozenset("a an and the you your her his him she he it its to of over at in on with "
                  "then what is are for from up as".split()) - {"over"}
ASIDE_MIN_WORDS = 2        # words an aside must share with a gesture's description
ASIDE_MIN_SHARE = 0.5      # and the share of the aside's own words they make up


def actions(text):
    """The finished *actions* and (asides) in a reply so far, in order. The star that
    opens one has the word right after it and none before, so a stray star ("~gasp*
    Hello") never turns what's said between two actions into one, and there's no limit
    on length: with one, the closing star of a long action opened the speech after it.
    portrait/viewer/acts.js reads them the same way on the page."""
    text = re.sub(r"\*\*|```.*?(?:```|$)", "", text, flags=re.S)
    return [(m.group(1) or m.group(2)).strip() for m in _ASIDE.finditer(text)]


def _stems(text):
    out = set()
    for w in re.findall(r"[a-z]+", text.lower().replace("_", " ")):
        if w in _STOP or len(w) < 3:
            continue
        if w.endswith("ing") and len(w) > 5:
            w = w[:-3]                       # looking -> look
        elif w.endswith("sses"):
            w = w[:-2]                       # kisses -> kiss
        elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
            w = w[:-1]                       # waves -> wave, blows -> blow
        out.add(w)
    return out


def _offered_now():
    """{name: description} she could be offered on this turn: private ones
    only in private turns, lewd ones only while aroused (mood.lewd()),
    full-body ones only when she's framed full."""
    try:
        from core import turnctx

        private = turnctx.current().private
    except Exception:
        private = True
    lewd = _lewd_ok()
    found = {n: g["about"] for n, g in builtin().items()
             if g["about"] and (private or not g["private"]) and (lewd or not g.get("lewd")) and _shown(g)}
    for c in clips():
        if c.get("about") and (private or not c.get("private")):
            found[c["name"]] = str(c["about"])
    return found


def match_aside(aside, offered=None):
    """The gesture an aside describes, or None."""
    words = _stems(aside)
    if len(words) < ASIDE_MIN_WORDS:
        return None
    best, best_score = None, (0.0, 0.0)
    for name, about in (offered if offered is not None else _offered_now()).items():
        theirs = _stems(about) | _stems(name)
        shared = len(words & theirs)
        # how much of the aside it explains, then (a tie) how much of the
        # gesture the aside covers: "blows you a kiss" is blow_kiss, not
        # the beckon that ends in one
        score = (shared / len(words), shared / len(theirs))
        if shared >= ASIDE_MIN_WORDS and score[0] >= ASIDE_MIN_SHARE and score > best_score:
            best, best_score = name, score
    return best


def from_asides(answer_text):
    """Play each gesture her (asides) and *asides* describe, once per turn."""
    if not _three_d():
        return
    offered = None
    for aside in actions(answer_text):
        key = aside.lower()
        if key in _turn["asides"]:
            continue
        # apart from "sent": an aside that matched nothing mustn't make
        # meaning mode think a gesture already played
        _turn["asides"].add(key)
        offered = _offered_now() if offered is None else offered
        name = match_aside(aside, offered)
        if name and name.lower() not in _turn["sent"]:
            _turn["sent"].add(name.lower())
            _emit(name, "aside")


def _emit(name, src):
    try:
        from web import livefeed

        livefeed.emit("gesture", name=name, src=src)
    except Exception:
        pass


# -- meaning -------------------------------------------------------------
# What each gesture is for, as the embedding model will see it. "none"
# rows soak up ordinary answers, so a gesture has to beat them, not just
# score high: replies about files, weather and code look alike to an
# embedding model no matter what.
PROTOTYPES = {
    "wave": ["Greeting someone who just arrived: hello, hi, welcome back, good morning.",
             "Saying goodbye: see you later, good night, bye for now."],
    "hug": ["A warm, affectionate moment: I missed you, I love you, you mean a lot to me.",
            "Comforting someone who is sad, hurt or had a rough day."],
    "jump": ["Huge excitement and celebration: we did it, amazing news, that's incredible!"],
    "bounce": ["Playful, giggly, happy and teasing banter; something cute or funny."],
    "shrug": ["Not knowing or not being able to help: I'm not sure, no idea, oh well, it failed."],
    "stretch": ["Feeling sleepy or tired, yawning, just woke up, a long day."],
    "none": ["A factual answer with information, numbers or instructions.",
             "Reporting the result of a task: the file is saved, the command ran, here is the list.",
             "Thinking through a question calmly and explaining something.",
             "A neutral reply in an ordinary conversation."],
}
_INSTRUCT = ("Instruct: Given a moment in a conversation, retrieve the body language "
             "that fits it\nQuery: ")


def _prototypes(private=True):
    """The built-in descriptions above, plus one for every gesture file and
    clip with an "about" line that isn't described already - so a gesture
    you write is matched by meaning too. Private ones only in private turns."""
    protos = {k: list(v) for k, v in PROTOTYPES.items()}
    # turns are asked for, not guessed from the mood of the talk: never by meaning
    found = [(n, g["about"], g["private"]) for n, g in builtin().items() if _shown(g) and not g.get("view")]
    found += [(c["name"], str(c.get("about") or ""), bool(c.get("private"))) for c in clips()]
    for name, about, is_private in found:
        if not about or name in protos or (is_private and not private):
            continue
        protos[name] = [f"A moment for the gesture {name.replace('_', ' ')}: {about}."]
    if not private:
        for name in [n for n, g in builtin().items() if g["private"]]:
            protos.pop(name, None)
    return protos


def _scores(text, private=True):
    from mind import embedmem

    if not embedmem.available():
        return None

    protos = _prototypes(private)
    docs = [d for ds in protos.values() for d in ds]
    vecs = embedmem.vectors(docs)

    if not vecs:
        return None

    q = embedmem._embed([_INSTRUCT + text[:600]])[0]

    return {name: max(embedmem.cosine(q, vecs[d]) for d in ds)
            for name, ds in protos.items()}


def classify(text, private=True):
    """(gesture or None, scores). A gesture must beat the best "none" row
    by portrait.meaning_margin."""
    scores = _scores(text, private)

    if not scores:
        return None, None

    margin = float(getattr(config, "PORTRAIT_MEANING_MARGIN", 0.04))
    best = max((n for n in scores if n != "none"), key=scores.get)

    return (best if scores[best] - scores["none"] >= margin else None), scores


def after_reply(said, answer, private=True):
    """In meaning mode: what she just said (and what to), off the turn's
    path. Skipped if she already tagged one."""
    if mode() != "meaning" or not _three_d() or not answer or _turn["sent"]:
        return

    def run():
        try:
            pick, scores = classify(f"They said: {said[:200]}\n{config.AGENT_NAME} answered: {answer[:500]}", private)

            if scores:
                logbook.info("gestures", "%s  %s", pick or "-",
                             " ".join(f"{k} {v:.2f}" for k, v in sorted(scores.items(), key=lambda kv: -kv[1])))
            if pick:
                _emit(pick, "meaning")
        except Exception as e:
            logbook.warn("gestures", "meaning check failed: %s", e)

    threading.Thread(target=run, daemon=True).start()
