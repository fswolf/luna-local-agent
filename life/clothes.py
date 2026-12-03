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
import re
import threading
import time

import config

_lock = threading.Lock()
_state = {"wearing": "", "off": [], "pieces": [], "set": "", "sets": [], "at": 0.0}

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
    on = [p for p in current()["off"] if _under(p)] if put_on else []
    with _lock:
        _wanted.update(set=str(name), on=on, at=time.time())
    _send(str(name), on)


def _send(name, on):
    try:
        from web import livefeed

        livefeed.emit("outfit", set=name, **({"on": list(on)} if on else {}))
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


def note(wearing, off=(), pieces=None, set_=None, sets=None):
    """The page's report. wearing: dressed, underwear, bare (underwear off too,
    on a model whose underwear is its own pieces), partly, or none (a model
    without separate clothes). off: the labels of the pieces off.
    pieces: every piece's label (older pages don't send it). set_, sets: the
    underwear set she's in and the ones the model has (outfits.json "sets")."""
    wearing = str(wearing or "").strip().lower()
    if wearing not in WEARING:
        return False
    off = _labels(off)[:8]
    allp = _labels(pieces) if pieces is not None else list(dict.fromkeys(off))
    with _lock:
        _state.update(wearing=wearing, off=off, pieces=allp, at=time.time())
        if sets is not None:                 # a page that doesn't send them leaves them as they were
            now = str(set_ or "").strip().lower()
            _state.update(set=now if _LABEL.match(now) else "", sets=_labels(sets))
        now_set, now_sets = _state["set"], list(_state["sets"])
    if sets is not None:
        _follow_up(now_set, now_sets, off)
    return True


def current():
    """{'wearing', 'off', 'pieces', 'at'}; wearing is '' before any report."""
    with _lock:
        return dict(_state, off=list(_state["off"]), pieces=list(_state["pieces"]), sets=list(_state["sets"]))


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
    if s["wearing"] == "underwear":
        which = f" (the {s['set']} set)" if has_sets else ""
        return f"Wearing: just your underwear{which}, your clothes are off"
    if s["wearing"] == "bare":
        return "Wearing: nothing, your clothes and underwear are off"
    # dressed or partly: the set, unless a piece of it is off
    which = f" (underwear: the {s['set']} set)" if has_sets and not any(_under(p) for p in s["off"]) else ""
    if s["wearing"] == "partly" and s["off"]:
        return "Wearing: your clothes, without your " + _join(s["off"]) + which
    # fully dressed, the set is only worth saying off camera: in tame mode
    # (streaming) a line about her underwear every turn invites her to bring it up
    if s["wearing"] == "dressed" and which and not _tame():
        return "Wearing: your clothes" + which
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
    """Her mood is in the lewd row (teasing, frisky, heated): the same rule
    the lewd gestures follow (life/gestures.py _band). Outside it the
    taking-off tags aren't on her menu, so a small model doesn't read the
    list as something to do ("we're testing" and she strips). His own
    words and a tag she writes anyway still work: this only trims what's
    offered. With mood switched off there's no mood to go by: offered, as
    before."""
    try:
        import config
        from life import gestures

        return not config.MOOD_ENABLED or gestures._band()[0] == "lewd"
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
