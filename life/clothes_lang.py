"""The words for the avatar's clothes, from two files anyone can edit.

portrait/clothes.json       what people say for each kind of piece, a list for each
                            pronoun: she/her, he/him, they/them (its "_about" says how)
<model>.outfits.json        that model's own: "pronouns", and "called", what a piece of
                            it is: {"top": ["dress", "sundress"]}

A piece keeps its label in the code, on the page and in what's saved ("top"). The words
are only how it's said and heard. 2026-12-29: Sora's dress is the piece "top". Told "take
off your dress", the model read "you have on: your clothes", took off a nightgown that
wasn't on, and was told "It's already like that. You have on: top, socks."
"""
import json
import os
import re
from types import SimpleNamespace

import config
from core import logbook

_SAID = re.compile(r"^[a-z][a-z0-9' -]{0,23}$")
_read_files = {}            # path -> (stamp, what's in it)


def _file():
    return os.path.join(config.BASE_DIR, "portrait", "clothes.json")


def _read(path):
    """The file as a dict, read again when it changes. One that can't be read keeps what it
    last held, and the log says so once."""
    try:
        st = os.stat(path)
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    had = _read_files.get(path)
    if had and had[0] == stamp:
        return had[1]
    data = had[1] if had else {}
    try:
        with open(path, encoding="utf-8") as f:
            got = json.load(f)
        if not isinstance(got, dict):
            raise ValueError("not a {...}")
        data = got
    except (OSError, ValueError) as e:
        logbook.warn("clothes", "%s can't be read (%s): %s", os.path.basename(path), e,
                     "the last good one stays" if had else "pieces go by their own names")
    _read_files[path] = (stamp, data)
    return data


def _said(items):
    items = [items] if isinstance(items, str) else items if isinstance(items, list) else []
    items = (" ".join(re.sub(r"[-_]", " ", str(x)).lower().split()) for x in items[:40])
    return [x for x in items if _SAID.match(x)]


def _model_file(model=None):
    from life import clothes

    model = str(model or getattr(config, "PORTRAIT_MODEL", "") or "")
    if not clothes._model_ok(model):
        return {}
    return _read(os.path.join(config.BASE_DIR, "portrait", os.path.splitext(model)[0] + ".outfits.json"))


def pronouns(model=None):
    """(they, them, their) for the avatar: the agent's own (agent.json), else the model's, else she/her.
    model: another one than the portrait's (the page's preview)."""
    from config.base import _three

    return getattr(config, "AGENT_PRONOUNS", None) or _three(_model_file(model).get("pronouns")) or ("she", "her", "her")


def words():
    """The words as this avatar's pronouns read them: .pieces {word: [labels]}, .outfit and
    .underwear [words]. For the pieces its own list comes first and the others stand behind it:
    "briefs" are his boxers and her panties, and a skirt on him is still a skirt. The words for
    all of it are its own list's alone: a "suit" isn't her dress."""
    lists = {k: v for k, v in _read(_file()).items() if isinstance(v, dict)}
    they, them, _their = pronouns()
    pieces, outfit, underwear = {}, [], []
    for name in dict.fromkeys(k for k in (f"{they}/{them}", "they/them", *lists) if k in lists):
        got = lists[name]
        for label, said in (got.get("pieces") if isinstance(got.get("pieces"), dict) else {}).items():
            for word in _said(said):
                labels = pieces.setdefault(word, [])
                labels += [x for x in [str(label).lower()] if x not in labels]
        outfit, underwear = outfit or _said(got.get("outfit")), underwear or _said(got.get("underwear"))
    return SimpleNamespace(pieces=pieces, outfit=outfit or ["clothes", "outfit", "dress"], underwear=underwear or ["underwear"])


def names():
    """{label: [what it's called, other words for it]} for this model's own pieces. A name that is
    another piece's label there is left out: with a "jacket" of its own, the top can't be "jacket"."""
    from life.clothes import kind

    file = _model_file()
    got, pieces = file.get("called"), file.get("pieces")
    got = {str(k).strip().lower(): _said(v) for k, v in got.items()} if isinstance(got, dict) else {}
    if not got:
        return {}
    labels = {kind(str(p).lower()) for p in pieces.values()} if isinstance(pieces, dict) else set()
    labels |= set(got) | {kind(p) for p in _worn()}
    got = {k: [w for w in v if w == k or w not in labels] for k, v in got.items()}
    return {k: v for k, v in got.items() if v}


def _worn():
    from life import clothes

    return list(clothes._state["pieces"])


def called(label):
    """What a piece goes by: "dress" for Sora's "top". Its label when nobody named it."""
    from life.clothes import kind

    label = str(label)
    own = names().get(kind(label))
    return own[0] + label[len(kind(label)):] if own else label


def outfit_called(outfit, pieces):
    """An outfit's name. One made of a single piece that has a name of its own goes by that:
    Sora's "clothes" are the dress."""
    from life.clothes import kind

    own = list(dict.fromkeys(map(kind, pieces or ())))
    return names()[own[0]][0] if len(own) == 1 and own[0] in names() else outfit


def piece_for(item, have):
    """(the piece, the words before it) for "white tank top", by the last words of it: this model's
    own names first, then the list's. ("", item) when it isn't one it has."""
    own = [(w, [label]) for label, said in names().items() for w in said]
    for some in (own, words().pieces.items()):
        for word, labels in sorted(some, key=lambda x: -len(x[0])):
            if f" {item}".endswith(f" {word}"):
                label = next((x for x in labels if x in have), "")
                if label:
                    return label, item[:len(item) - len(word)].strip()
    return "", item


def to_labels(text, on=None):
    """What was asked, with this model's own names as its labels: "white dress" -> "white top".
    on: the pieces of the outfit that's on, when something comes off. In the nightgown "your
    dress" is the nightgown, so a word for the whole outfit stays as it is there."""
    text = re.sub(r"\bnight dress\b", "nightdress", str(text))
    whole = words().outfit
    for word, label in sorted(((w, k) for k, said in names().items() for w in said), key=lambda x: -len(x[0])):
        if on is not None and label not in on and word in whole:
            continue
        text = re.sub(_word(word), label, text)
    return text


def _word(word):
    """A word where it's clothes: not the verb in "dress up", "to dress in something cozy"."""
    verb = r"(?<!\bto )", r"(?!\s+(?:up|in|myself|me)\b)"
    before, after = verb if word == "dress" else ("", "")
    return rf"{before}\b{re.escape(word).replace(chr(92) + ' ', '[ _-]')}\b{after}"


def heard(text, got):
    """The pieces /outfit off or on means, as labels: one by its label, its name or a word for it,
    or everything over the underwear for "dress" in the nightgown."""
    from life.clothes import _under, kind

    here = list(dict.fromkeys(kind(p) for p in got.get("pieces") or []))
    text = to_labels(" ".join(str(text).lower().split()), here)
    if text in here or not here:
        return [text]
    piece = next((p for p in here if f" {text}".endswith(f" {p}")), "") or piece_for(text, here)[0]      # "white dress"
    if piece:
        return [piece]
    outer = [kind(p) for p in (got.get("outfit_pieces") or {}).get(got.get("outfit") or "", ())]
    keep = [p for p in here if not _under(p)]
    return outer or keep if text in words().outfit else [text]
