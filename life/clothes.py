"""What she's wearing on her portrait, as the page reports it, and how the
conversation changes it.

The portrait does the dressing and undressing (portrait/viewer/outfits.js,
clothes_talk.js): /outfit, a plain request from you, her own *slips her
top off*, or a clothes tag she writes. After every change the page posts
what's on and off to /portrait/outfit, so this side remembers it: for
/outfit with nothing after it, for one situation line (so she knows what
she has on), and for the tags she's offered.

portrait.clothes picks how the conversation changes her clothes, the way
portrait.gestures does for moves:

  gestures  whatever portrait.gestures is: tags gets tags, meaning and
            keywords get keywords, off gets off (the default)
  tags      she picks: [top_off], [undress], [dress]... offered beside the
            gesture tags, only the ones that fit what she has on now, cut
            out before anything is shown or spoken. Keywords as a fallback.
  keywords  only your plain words ("take off your top") and her written
            actions (*slips her top off*), read on the page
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
          "outfit": "", "outfits": [], "not_tame": [], "outfit_pieces": {}}

WEARING = ("dressed", "underwear", "bare", "partly", "none")
# pieces that are underwear (outfits.js UNDER): "underwear" keeps them on, "bare" doesn't
UNDER = ("bra", "panties")


def _under(label):
    return re.sub(r" \d+$", "", str(label)) in UNDER
MODES = ("gestures", "tags", "keywords", "off")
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
        _wanted.update(set=str(name), on=on, at=time.time())
    _send(str(name), on, show=put_on)
    if not _open():
        got = known()
        off = [p for p in got["off"] if p not in on]
        _record_closed(set=str(name), off=off, wearing=_summary(got["pieces"], off) if on else got["wearing"])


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
    try:
        from web import livefeed

        livefeed.emit("outfit", outfit=name, show=True)
    except Exception:
        pass
    if not _open():
        _record_closed(outfit=name, off=[], wearing="dressed")


def wear_look(outfit, set_="", off=()):
    """A whole look on her portrait at once, her free time's pick: the outfit,
    the underwear set under it, and the labels left off of it (the nightgown
    with nothing under, or just her underwear). One change on the open page
    (portrait.js changeLook); with none open, the saved record says so, the
    way wear_set and wear_outfit keep it."""
    outfit, off = str(outfit), [str(p) for p in off]
    try:
        from web import livefeed

        livefeed.emit("outfit", look=True, outfit=outfit, set=str(set_ or ""), off=off, show=True)
    except Exception:
        pass
    if not _open():
        got = known()
        outer = set((got.get("outfit_pieces") or {}).get(outfit) or [])
        mine = [p for ps in (got.get("outfit_pieces") or {}).values() for p in ps]
        shared = [p for p in got["pieces"] if p not in mine]          # underwear and kept pieces
        wearing = "dressed" if not off else "underwear" if outer and set(off) == outer else "partly"
        # the outfit's pieces only when the page has said which they are (an older record
        # hasn't): a guess would list her everyday clothes as the nightgown's
        change = {"pieces": sorted(outer) + shared} if outer else {}
        _record_closed(outfit=outfit, set=str(set_ or got["set"]), off=off, wearing=wearing, **change)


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
            "outfit_pieces": _outfit_pieces(got.get("outfit_pieces"))}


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
                          not_tame=got["not_tame"], outfit_pieces=got["outfit_pieces"])


def note(wearing, off=(), pieces=None, set_=None, sets=None, model=None, outfit=None, outfits=None,
         not_tame=None, outfit_pieces=None):
    """The page's report. wearing: dressed, underwear, bare (underwear off too,
    on a model whose underwear is its own pieces), partly, or none (a model
    without separate clothes). off: the labels of the pieces off.
    pieces: every piece's label (older pages don't send it). set_, sets: the
    underwear set she's in and the ones the model has (outfits.json "sets").
    outfit, outfits, not_tame: the whole outfit she's in, the ones the model
    has (the everyday one first) and the ones not for tame mode (outfits.json
    "outfits"; older pages send none, which leaves them as they were).
    outfit_pieces: each outfit's own labels, {outfit: [labels]}."""
    wearing = str(wearing or "").strip().lower()
    if wearing not in WEARING:
        return False
    all_off = _all_labels(off)
    off = _labels(off)[:8]
    allp = _labels(pieces) if pieces is not None else list(dict.fromkeys(off))
    with _lock:
        _state.update(wearing=wearing, off=off, pieces=allp, at=time.time())
        if sets is not None:                 # a page that doesn't send them leaves them as they were
            now = str(set_ or "").strip().lower()
            _state.update(set=now if _LABEL.match(now) else "", sets=_labels(sets))
        if outfits is not None:
            now = str(outfit or "").strip().lower()
            _state.update(outfit=now if _LABEL.match(now) else "", outfits=_labels(outfits),
                          not_tame=_labels(not_tame), outfit_pieces=_outfit_pieces(outfit_pieces))
        now_set, now_sets = _state["set"], list(_state["sets"])
    if _model_ok(model):
        with _lock:
            _save(str(model), {"wearing": wearing, "off": all_off,
                               "pieces": _all_labels(pieces) if pieces is not None else list(_state["pieces"]),
                               "set": _state["set"], "sets": list(_state["sets"]),
                               "outfit": _state["outfit"], "outfits": list(_state["outfits"]),
                               "not_tame": list(_state["not_tame"]),
                               "outfit_pieces": {k: list(v) for k, v in _state["outfit_pieces"].items()}})
    if sets is not None:
        _follow_up(now_set, now_sets, off)
    return True


def current():
    """{'wearing', 'off', 'pieces', 'at'}; wearing is '' before any report."""
    with _lock:
        return dict(_state, off=list(_state["off"]), pieces=list(_state["pieces"]), sets=list(_state["sets"]),
                    outfits=list(_state["outfits"]), not_tame=list(_state["not_tame"]),
                    outfit_pieces={k: list(v) for k, v in _state["outfit_pieces"].items()})


def _summary(pieces, off):
    """dressed / underwear / bare / partly, the way the page sums it up."""
    off = set(off)
    if not off:
        return "dressed"
    if pieces and off >= set(pieces):
        return "bare"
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
                      not_tame=got["not_tame"], outfit_pieces=got["outfit_pieces"])
    return True


def dress_up():
    """Everything back on: the open page dresses, and the saved record says
    dressed for when the portrait next opens."""
    try:
        from web import livefeed

        livefeed.emit("outfit", wear="dressed")
    except Exception:
        pass
    if not _open():
        _record_closed(wearing="dressed", off=[])


def _open():
    """A report only counts while a page is listening: closed, it's stale."""
    try:
        from web import livefeed

        return livefeed.watching()
    except Exception:
        return False


def _tame():
    """Tame mode is on (mind/mood.py: streaming, nothing lewd)."""
    try:
        from mind import mood

        return bool(mood.tame())
    except Exception:
        return False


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
    clothes = f"your {other}" if other else "your clothes"
    if s["wearing"] == "underwear":
        which = f" (the {s['set']} set)" if has_sets else ""
        return f"Wearing: just your underwear{which}, {clothes} {'is' if other else 'are'} off"
    if s["wearing"] == "bare":
        return f"Wearing: nothing, {clothes} and underwear are off"
    # dressed or partly: the set, unless a piece of it is off
    which = f" (underwear: the {s['set']} set)" if has_sets and not any(_under(p) for p in s["off"]) else ""
    if s["wearing"] == "partly" and s["off"]:
        return f"Wearing: {clothes}, without your " + _join(s["off"]) + which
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
    """tags, keywords or off: portrait.clothes, with "gestures" resolved."""
    m = str(getattr(config, "PORTRAIT_CLOTHES", "gestures") or "gestures").lower()
    if m not in MODES:
        m = "gestures"
    if m == "gestures":
        from life import gestures

        m = {"tags": "tags", "off": "off"}.get(gestures.mode(), "keywords")
    return m


def _slug(label):
    return re.sub(r"[^a-z0-9]+", "_", label).strip("_")


def tag_names():
    """Every clothes tag that means something for the pieces she has, so
    one is cut from her reply even if it wasn't offered this turn."""
    s = current()
    names = ["dress", "undress"]
    for p in s["pieces"] or ["top", "tie", "bottoms", "shoes", "socks"]:
        names += [_slug(p) + "_off", _slug(p) + "_on"]
    return names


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
        out += [_slug(p) + "_off" for p in s["pieces"] if p not in off]
    out += [_slug(p) + "_on" for p in s["pieces"] if p in off]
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
        label = next((p for p in current()["pieces"] if _slug(p) == slug), slug.replace("_", " "))
        ev = {way: [label]}
    try:
        from web import livefeed

        livefeed.emit("outfit", src="tag", **ev)
    except Exception:
        pass
    return True
