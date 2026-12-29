"""What she's wearing on her portrait, as the page reports it, and how the
conversation changes it.

In a conversation it's the model's own choice, made by calling
change_outfit (tools/wardrobe.py), which can do all of what it was asked,
some of it, or none. Nothing anyone says changes them by itself, unless
portrait.clothes is set to have plain words count as well. /outfit, the
pose studio and free time (mind/freetime.py) are the other ways. The page
does the dressing (portrait/viewer/outfits.js) and posts what's on and off
to /portrait/outfit after every change, so this side remembers it: for
/outfit with nothing after it, for one situation line (so she knows what
she has on), and for the tags she's offered.

portrait.clothes picks what the conversation can use:

  model     change_outfit alone (the default)
  both      change_outfit, and plain words: the user's ("take off your top")
            and actions in the reply (*slips her top off*), found by
            life/clothes_words.py
  tags      change_outfit, and tags she can write: [top_off], [undress],
            [dress]... offered beside the gesture tags, only the ones that
            fit what she has on now, cut out before anything is shown or spoken
  gestures  whatever portrait.gestures is: tags gets tags, off gets off,
            meaning and keywords get model
  off       nothing from the conversation; /outfit and the pose studio only

Only a model whose clothes are separate pieces reports anything; the robot
has none, and fully dressed is the normal state, so neither puts a line in
her prompt.
"""
import json
import os
import re
import threading
import time

import config

_lock = threading.Lock()
_state = {"wearing": "", "off": [], "pieces": [], "set": "", "sets": [], "at": 0.0,
          "outfit": "", "outfits": [], "not_tame": [], "outfit_pieces": {}, "colours": {}, "under": []}

WEARING = ("dressed", "underwear", "bare", "partly", "none")
# pieces that are underwear (outfits.js UNDER): "underwear" keeps them on, "bare" doesn't. The
# page says which of a model's pieces are (outfits.json can name others); this is for a record without.
UNDER = ("bra", "panties", "boxers", "briefs", "undershirt")


def kind(label):
    """A piece without its number: "top 2" is a top."""
    return re.sub(r" \d+$", "", str(label))


def _under(label):
    return kind(label) in UNDER or kind(label) in _state["under"]


MODES = ("model", "both", "tags", "gestures", "off")
_LABEL = re.compile(r"^[a-z][a-z0-9 _-]{0,23}$")
# tags she's offered at most, so clothes never crowd out the gestures
TAGS_OFFERED = 4


def _labels(items):
    out = [str(x).strip().lower() for x in (items or [])][:12]
    return [x for x in out if _LABEL.match(x)]


# A set sent to the page and not seen on her yet: {"set", "on", "at"}. Her
# free time can pick one while only the chat page is open (that's enough for
# it to be offered), and the event went nowhere: her journal said midnight,
# the portrait opened in sakura. Kept until a report shows it on, and sent
# again when a page reports something else (opening, reconnecting).
_wanted = {"set": "", "on": [], "at": 0.0}
RESEND_AFTER = 2.0       # seconds: a page still loading the pictures reports in between


def wear_set(name, put_on=False):
    """An underwear set on her portrait: its pictures on the bra and panties,
    and with put_on, those pieces back on where they're off (she picked what
    to have on). The pieces stay as they are otherwise (/outfit set)."""
    on = [p for p in known()["off"] if _under(p)] if put_on else []
    with _lock:
        _going["look"] = {}
        _wanted.update(set=str(name), on=on, at=time.time())
    _send(str(name), on, show=put_on)
    if not _open():
        got = known()
        off = [p for p in got["off"] if p not in on]
        _record_closed(set=str(name), colours={}, off=off,
                       wearing=_summary(got["pieces"], off, kept(got)) if on else got["wearing"])


def _send(name, on, show=False):
    """show: her own pick, so the portrait has her change on screen (change_set);
    /outfit set and the resends just swap."""
    try:
        from web import livefeed

        livefeed.emit("outfit", set=name, **({"on": list(on)} if on else {}), **({"show": True} if show else {}))
    except Exception:
        pass


def _follow_up(now_set, sets, off):
    """After a report: the set she was given, if the page doesn't show it yet."""
    with _lock:
        want = dict(_wanted, on=list(_wanted["on"]))
    if not want["set"]:
        return
    still_off = [p for p in want["on"] if p in off]
    if now_set == want["set"] and not still_off:
        with _lock:
            if _wanted["set"] == want["set"]:
                _wanted.update(set="", on=[], at=0.0)
        return
    if want["set"] not in sets:
        with _lock:
            _wanted.update(set="", on=[], at=0.0)     # another model: that set isn't one of its own
        return
    if time.time() - want["at"] >= RESEND_AFTER:
        with _lock:
            _wanted["at"] = time.time()
        _send(want["set"], still_off)


def wear_outfit(name):
    """A whole outfit on her portrait (outfits.json "outfits": the nightgown,
    or back into her everyday clothes), dressed in it. The open page has her
    change on screen; with none open the saved record says so for when it
    opens. The page's list (known()["outfits"]) says which there are."""
    name = str(name)
    _going["look"] = {}
    try:
        from web import livefeed

        livefeed.emit("outfit", outfit=name, show=True)
    except Exception:
        pass
    if not _open():
        _record_closed(outfit=name, off=[], wearing="dressed")


# A look on its way onto an open portrait. The change takes seconds on screen,
# reported piece by piece; until it's all on, this is what she has on, or a
# second call in between would go by clothes half off (current()).
_going = {"look": {}, "at": 0.0}
GOING = 30.0             # seconds: longer than taking off every piece, one after another


def wear_look(outfit, set_="", off=(), colours=None):
    """Everything she has on, at once: the outfit, the underwear set, the
    pieces in another set's colours ({"bra": "ocean"}), and the labels of
    what's off. change_outfit and her free time both dress her this way. An
    open portrait makes the change on screen (portrait.js changeLook); with
    none open the saved record says so for when it opens. colours None: as
    they are, or none with a new set."""
    got = known()
    outfit, set_ = str(outfit), str(set_ or "")
    off = [str(p) for p in off]
    if colours is None:                     # her free time: it doesn't pick socks, so they stay as they are
        colours = {} if set_ else got.get("colours") or {}
        off += [p for p in got["off"] if kind(p) in kept(got) and p not in off]
    set_ = set_ or got["set"]
    with _lock:
        _wanted.update(set="", on=[], at=0.0)          # an earlier pick still on its way: this one instead
    try:
        from web import livefeed

        livefeed.emit("outfit", look=True, outfit=outfit, set=set_, colours=dict(colours), off=off, show=True)
    except Exception:
        pass
    outer = (got.get("outfit_pieces") or {}).get(outfit) or []
    mine = [p for ps in (got.get("outfit_pieces") or {}).values() for p in ps]
    # the outfit's pieces only when the page has said which they are (an older record hasn't)
    pieces = list(outer) + [p for p in got["pieces"] if kind(p) not in mine] if outer else got["pieces"]
    look = {"outfit": outfit, "set": set_, "colours": dict(colours), "off": off, "pieces": pieces,
            "wearing": _summary(pieces, off, kept(got))}
    if _open():
        with _lock:
            _going.update(look=look, at=time.time())
    else:
        _record_closed(**look)


def wear_pieces(**ev):
    """/outfit and a [tag]: wear="dressed", off=["tie"], on=["top"]. A look still
    going on is no longer what she'll end up in, so the page's reports count again."""
    _going["look"] = {}
    try:
        from web import livefeed

        livefeed.emit("outfit", **ev)
    except Exception:
        pass


def kept(got):
    """The pieces that only come off by name, like socks (outfits.json
    "keep"): neither underwear nor any outfit's own."""
    own = {kind(p) for ps in (got.get("outfit_pieces") or {}).values() for p in ps}
    return [kind(p) for p in got.get("pieces") or [] if kind(p) not in own and not _under(p)] if own else []


def _outfit_pieces(data):
    """{outfit: [labels]} as the page reports it, checked: names and labels only."""
    if not isinstance(data, dict):
        return {}
    out = {}
    for name, labels in list(data.items())[:8]:
        name = str(name).strip().lower()
        if _LABEL.match(name) and isinstance(labels, list):
            out[name] = _all_labels(labels, cap=16)
    return out


def _colours(data):
    """{piece: set} for the pieces in another set's colours, checked."""
    items = list(data.items())[:12] if isinstance(data, dict) else []
    pairs = ((str(k).strip().lower(), str(v).strip().lower()) for k, v in items)
    return {k: v for k, v in pairs if _LABEL.match(k) and _LABEL.match(v)}


def _file():
    return os.path.join(config.AGENT_DIR, "outfit.json")


def _model_ok(model):
    """A model file under portrait/, as the page names it (cfg.model)."""
    model = str(model or "")
    if not 0 < len(model) <= 200:
        return False
    root = os.path.realpath(os.path.join(config.BASE_DIR, "portrait"))
    full = os.path.realpath(os.path.join(root, model))
    return full.startswith(root + os.sep) and os.path.isfile(full)


def _all_labels(items, cap=64):
    """Every valid label, not cut to the prompt's 8: the saved state has to be complete."""
    out = [str(x).strip().lower() for x in (items or [])][:cap]
    return [x for x in out if _LABEL.match(x)]


def saved(model):
    """The last report for this model, kept in agent/outfit.json across restarts
    and shared by every page (PC and stations): {'wearing', 'off', 'set'} or None."""
    try:
        with open(_file(), encoding="utf-8") as f:
            got = json.load(f).get(str(model or ""))
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(got, dict) or got.get("wearing") not in WEARING:
        return None
    set_ = str(got.get("set") or "").strip().lower()
    outfit = str(got.get("outfit") or "").strip().lower()
    return {"wearing": got["wearing"], "off": _all_labels(got.get("off")),
            "pieces": _all_labels(got.get("pieces")), "set": set_ if _LABEL.match(set_) else "",
            "sets": _labels(got.get("sets")), "outfit": outfit if _LABEL.match(outfit) else "",
            "outfits": _labels(got.get("outfits")), "not_tame": _labels(got.get("not_tame")),
            "outfit_pieces": _outfit_pieces(got.get("outfit_pieces")),
            "colours": _colours(got.get("colours")), "under": _labels(got.get("under"))}


def _save(model, record):
    try:
        with open(_file(), encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data[model] = record
    tmp = _file() + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, _file())
    except OSError:
        pass


def restore():
    """At startup: the state from the last report for the current model."""
    got = saved(getattr(config, "PORTRAIT_MODEL", ""))
    if got:
        with _lock:
            _state.update(wearing=got["wearing"], off=got["off"][:8], pieces=got["pieces"],
                          set=got["set"], sets=got["sets"], outfit=got["outfit"], outfits=got["outfits"],
                          not_tame=got["not_tame"], outfit_pieces=got["outfit_pieces"],
                          colours=got["colours"], under=got["under"])


def report(data):
    """A portrait page's report as it's posted (portrait.js tell), the PC's or
    a station's: one reading for both. A station's left the outfit out, and
    the record then said "clothes" with the nightgown's pieces."""
    if not isinstance(data, dict):
        return False
    return note(data.get("wearing"), data.get("off") or [], data.get("pieces"), data.get("set"), data.get("sets"),
                model=data.get("model"), outfit=data.get("outfit"), outfits=data.get("outfits"),
                not_tame=data.get("not_tame"), outfit_pieces=data.get("outfit_pieces"),
                colours=data.get("colours"), under=data.get("under"))


def note(wearing, off=(), pieces=None, set_=None, sets=None, model=None, outfit=None, outfits=None,
         not_tame=None, outfit_pieces=None, colours=None, under=None):
    """The page's report. wearing: dressed, underwear, bare (underwear off too,
    on a model whose underwear is its own pieces), partly, or none (a model
    without separate clothes). off: the labels of the pieces off.
    pieces: every piece's label (older pages don't send it). set_, sets: the
    underwear set she's in and the ones the model has (outfits.json "sets").
    outfit, outfits, not_tame: the whole outfit she's in, the ones the model
    has (the everyday one first) and the ones not for tame mode (outfits.json
    "outfits"; older pages send none, which leaves them as they were).
    outfit_pieces: each outfit's own labels, {outfit: [labels]}. colours: the
    pieces in another set's colours, {label: set}. under: the pieces that are underwear."""
    wearing = str(wearing or "").strip().lower()
    if wearing not in WEARING:
        return False
    all_off = _all_labels(off)
    off = _labels(off)[:8]
    allp = _labels(pieces) if pieces is not None else list(dict.fromkeys(off))
    with _lock:
        _state.update(wearing=wearing, off=off, pieces=allp, at=time.time(),
                      under=list(dict.fromkeys(kind(p) for p in _labels(under))))
        if sets is not None:                 # a page that doesn't send them leaves them as they were
            now = str(set_ or "").strip().lower()
            _state.update(set=now if _LABEL.match(now) else "", sets=_labels(sets))
        if outfits is not None:
            now = str(outfit or "").strip().lower()
            _state.update(outfit=now if _LABEL.match(now) else "", outfits=_labels(outfits),
                          not_tame=_labels(not_tame), outfit_pieces=_outfit_pieces(outfit_pieces),
                          colours=_colours(colours))
        now_set, now_sets = _state["set"], list(_state["sets"])
        look = _going["look"]
        if look and (look["outfit"], look["set"], look["colours"]) == (_state["outfit"], now_set, _state["colours"]) \
                and {kind(p) for p in look["off"]} == {kind(p) for p in off}:
            _going["look"] = {}                          # it's all on
    if _model_ok(model):
        with _lock:
            _save(str(model), {"wearing": wearing, "off": all_off,
                               "pieces": _all_labels(pieces) if pieces is not None else list(_state["pieces"]),
                               "set": _state["set"], "sets": list(_state["sets"]),
                               "outfit": _state["outfit"], "outfits": list(_state["outfits"]),
                               "not_tame": list(_state["not_tame"]),
                               "outfit_pieces": {k: list(v) for k, v in _state["outfit_pieces"].items()},
                               "colours": dict(_state["colours"]), "under": list(_state["under"])})
    if sets is not None:
        _follow_up(now_set, now_sets, off)
    return True


def current():
    """{'wearing', 'off', 'pieces', 'at'}; wearing is '' before any report.
    While a look she chose is still going on, that look (_going)."""
    with _lock:
        going = _going["look"] if time.time() - _going["at"] < GOING else {}
        now = dict(_state, off=list(_state["off"]), pieces=list(_state["pieces"]), sets=list(_state["sets"]),
                    outfits=list(_state["outfits"]), not_tame=list(_state["not_tame"]),
                    outfit_pieces={k: list(v) for k, v in _state["outfit_pieces"].items()},
                    colours=dict(_state["colours"]))
        now.update({k: v.copy() if isinstance(v, (list, dict)) else v for k, v in going.items()})
        return now


def _summary(pieces, off, keep=()):
    """dressed / underwear / bare / partly, the way the page sums it up: kept
    pieces (socks) don't count."""
    pieces = [p for p in pieces if kind(p) not in keep]
    off = {p for p in off if kind(p) not in keep}
    if not off:
        return "dressed"
    if pieces and off >= set(pieces):
        return "bare" if any(_under(p) for p in pieces) else "underwear"
    if pieces and off == {p for p in pieces if not _under(p)}:
        return "underwear"
    return "partly"


def known():
    """What's on and off for free time to go by, page open or not: the last
    report (restored from agent/outfit.json at startup and kept in step
    with it), or before any, the saved record for the current model, which
    is what the portrait opens in. Left undressed with the portrait closed
    is still undressed (2026-12-15: four days without "dress" offered once)."""
    now = current()
    if now["wearing"]:
        return now
    return saved(getattr(config, "PORTRAIT_MODEL", "")) or now


def _record_closed(**changes):
    """A change made with no page open, kept in the saved record so the
    portrait opens with it (and in this side's state)."""
    model = str(getattr(config, "PORTRAIT_MODEL", "") or "")
    got = saved(model)
    if not got or not _model_ok(model):
        return False
    got.update(changes)
    with _lock:
        _save(model, got)
        _state.update(wearing=got["wearing"], off=got["off"][:8], pieces=got["pieces"],
                      set=got["set"], sets=got["sets"], outfit=got["outfit"], outfits=got["outfits"],
                      not_tame=got["not_tame"], outfit_pieces=got["outfit_pieces"],
                      colours=got["colours"])
    return True


def dress_up():
    """Everything back on: the open page dresses, and the saved record says
    dressed for when the portrait next opens."""
    wear_pieces(wear="dressed")
    if not _open():
        _record_closed(wearing="dressed", off=[])


def _open():
    """A report only counts while a portrait is listening: closed, it's stale."""
    try:
        from web import livefeed

        return livefeed.portrait_open()
    except Exception:
        return False


def _tame():
    """Tame mode is on (mind/mood.py: streaming, nothing lewd)."""
    try:
        from mind import mood

        return bool(mood.tame())
    except Exception:
        return False


def off_said(s):
    """What's off, as it's called: "your bra and panties"."""
    from life import clothes_lang

    return "your " + _join([clothes_lang.called(p) for p in s["off"]])


def describe():
    """Her situation line, or "" when there's nothing to say (dressed on a
    model without underwear sets, a model without separate clothes, or no
    portrait open). On a model with sets she always knows which one she has
    on: "what underwear are you wearing?" got a dodge while she was dressed."""
    s = current()
    if not _open():
        return ""
    has_sets = bool(s.get("set")) and len(s.get("sets") or []) > 1
    # a whole outfit that isn't her everyday one (the nightgown): "your nightgown", not "your clothes"
    outfits = s.get("outfits") or []
    other = s.get("outfit") if outfits and s.get("outfit") and s.get("outfit") != outfits[0] else ""
    # and everyday clothes that are one piece with a name go by it: "your dress" (2026-12-29: told
    # "your clothes", the model took the dress it was asked about for the nightgown)
    from life import clothes_lang

    everyday = clothes_lang.outfit_called("clothes", (s.get("outfit_pieces") or {}).get(outfits[0]) if outfits else ())
    clothes = f"your {other or everyday}"
    one = other or everyday != "clothes"
    mixed = "".join(f", {c} {clothes_lang.called(p)}" for p, c in s["colours"].items() if p not in {kind(x) for x in s["off"]})
    if s["wearing"] == "underwear":
        which = f" (the {s['set']} set{mixed})" if has_sets else ""
        return f"Wearing: just your underwear{which}, {clothes} {'is' if one else 'are'} off"
    if s["wearing"] == "bare":
        return f"Wearing: nothing, {clothes} and underwear are off"
    # dressed or partly: the set, unless a piece of it is off
    which = f" (underwear: the {s['set']} set{mixed})" if has_sets and not any(_under(p) for p in s["off"]) else ""
    if s["wearing"] == "partly" and s["off"]:
        off = set(s["off"])
        outer = [p for p in s["pieces"] if not _under(p) and kind(p) not in kept(s)]
        if outer and off >= set(outer) and off < set(s["pieces"]) and any(map(_under, off)):       # not "your dress, without your dress and bra"
            on = [clothes_lang.called(p) for p in s["pieces"] if p not in off]
            return f"Wearing: just your {_join(on)}, {off_said(s)} are off"
        return f"Wearing: {clothes}, without " + off_said(s) + which
    # fully dressed, the set is only worth saying off camera: in tame mode
    # (streaming) a line about her underwear every turn invites her to bring it up
    if s["wearing"] == "dressed" and which and not _tame():
        return f"Wearing: {clothes}" + which
    if s["wearing"] == "dressed" and other:
        return f"Wearing: {clothes}"
    return ""


def _join(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# -- how the conversation changes them -----------------------------------
def mode():
    """model, both, tags or off: portrait.clothes, with "gestures" resolved."""
    m = str(getattr(config, "PORTRAIT_CLOTHES", "model") or "model").lower()
    if m == "gestures":
        from life import gestures

        m = {"tags": "tags", "off": "off"}.get(gestures.mode(), "model")
    return m if m in MODES else "model"


def _slug(label):
    return re.sub(r"[^a-z0-9]+", "_", label).strip("_")


def tag_names():
    """Every clothes tag that means something for the pieces she has, so
    one is cut from her reply even if it wasn't offered this turn."""
    s = current()
    names = ["dress", "undress"]
    for p in s["pieces"] or ["top", "tie", "bottoms", "shoes", "socks"]:
        names += [x + way for x in dict.fromkeys((_slug(p), _tag(p))) for way in ("_off", "_on")]
    return names


def _tag(piece):
    """A piece in a tag, as it's called: [dress_off] for Sora's top."""
    from life import clothes_lang

    return _slug(clothes_lang.called(piece))


def _in_the_mood():
    """Arousal is in a lewd band (mood.lewd(): aroused and up, as shipped):
    the same rule the lewd gestures follow. Outside it the
    taking-off tags aren't on her menu, so a small model doesn't read the
    list as something to do ("we're testing" and she strips). His own
    words and a tag she writes anyway still work: this only trims what's
    offered. With mood switched off there's no mood to go by: offered, as
    before."""
    try:
        from mind import mood

        return mood.lewd_allowed()
    except Exception:
        return False


def offered(private=True):
    """The clothes tags that fit right now, at most TAGS_OFFERED: off for
    what she has on, on for what's off. Taking things off only in a private
    turn, never in tame mode (the page checks again) and only while she's
    in the mood (_in_the_mood)."""
    if mode() != "tags" or not _open():
        return []
    s = current()
    if s["wearing"] not in ("dressed", "partly", "underwear", "bare") or not s["pieces"]:
        return []
    tame = _tame()
    off = (set(s["off"]) if s["wearing"] == "partly" else set(s["pieces"]) if s["wearing"] == "bare"
           else {p for p in s["pieces"] if not _under(p)} if s["wearing"] == "underwear" else set())
    out = []
    if off:
        out.append("dress")
    if private and not tame and _in_the_mood():
        if s["wearing"] not in ("underwear", "bare"):
            out.append("undress")
        out += [_tag(p) + "_off" for p in s["pieces"] if p not in off]
    out += [_tag(p) + "_on" for p in s["pieces"] if p in off]
    return out[:TAGS_OFFERED]


def from_tag(name):
    """A clothes tag she wrote -> the page (who: her). False if it isn't one."""
    name = name.lower()
    if name not in tag_names() or mode() == "off":
        return False
    if name in ("dress", "undress"):
        ev = {"wear": "dressed" if name == "dress" else "underwear"}
    else:
        slug, way = name.rsplit("_", 1)
        label = next((p for p in current()["pieces"] if slug in (_slug(p), _tag(p))), slug.replace("_", " "))
        ev = {way: [label]}
    wear_pieces(src="tag", **ev)
    return True
