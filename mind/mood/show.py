"""Reading her mood back: the emotion's label (sticky, so it doesn't flicker),
arousal's band, the lines in her prompt (the emotion, then arousal), her voice,
face, idles and emotes, the tags gestures and touches match on, what the
portrait is sent, and the tame mode that shows arousal as none while a stream
is live.

Part of mind/mood (see mind/mood/__init__.py).
"""
import config
from core import safe
from mind.mood.core import S, _arousal_spec, _extra, _grudging, _intensity, _lock, _row_of, _state, _walk
from mind.mood.files import moods
from mind.mood import walkaway


def preview_list():
    """Every mood, top to bottom (very warm ... cool, grudge), then every
    arousal band, each as the portrait would get it - dials in the middle of
    its cell, face, idle moves, emote, tags: for the debug viewer's menu."""
    m = moods()
    grid = m.get("grid") or []
    words = (m.get("warmth") or {}).get("words") or []

    def middle(edges, i, n):
        lo = edges[i - 1] if i > 0 else -1.0
        hi = edges[i] if i < len(edges) else 1.0
        if i == 0:
            lo = max(-1.0, hi - 0.6)
        if i == n - 1:
            hi = min(1.0, lo + 0.6)
        return round((lo + hi) / 2, 2)

    e_edges = (m.get("energy") or {}).get("edges") or [-0.2, 0.35]
    w_edges = (m.get("warmth") or {}).get("edges") or [-0.2, 0.35, 0.66]
    energies = [middle(e_edges, j, len(e_edges) + 1) for j in range(len(e_edges) + 1)]
    rows = []
    for i in range(len(grid) - 1, -1, -1):
        rows.append((words[i] if i < len(words) else f"row {i}", grid[i], middle(w_edges, i, len(grid)), ""))
    rows.append(("grudge", _extra("grudge")["row"], -0.6, "grudge"))

    out = []
    for group, names, warmth, row in rows:
        for j, name in enumerate(names):
            spec = _state(name)
            out.append({"name": name, "group": group, "row": row, "warmth": warmth,
                        "energy": energies[min(j, len(energies) - 1)], "energy_step": j,
                        "face": dict(spec.get("face") or {}), "idle": _idles(name, spec),
                        "emote": str(spec.get("emote") or ""),
                        "arousal": 0.0, "arousal_band": "", "lewd": False,
                        "tags": [name] + (["grudge"] if row else [_warmth_tag(warmth)])})

    # Arousal's bands, shown over the middle of the grid (happy, warm)
    spec = _arousal_spec()
    edges = spec["edges"] + [1.0]
    middle_mood = str(grid[len(grid) // 2][len(grid[0]) // 2]) if grid else ""
    base = _state(middle_mood)
    for sign, side in ((1, "aroused"), (-1, "put_off")):
        for i, band in enumerate(spec[side]):
            word = str(band["word"])
            value = sign * round((edges[i] + edges[i + 1]) / 2, 2)
            face = _layer(base.get("face"), band.get("face"))
            chain = _chain(sign * (i + 1))
            out.append({"name": word, "label": middle_mood, "group": "arousal", "row": "", "warmth": 0.5,
                        "energy": 0.0, "energy_step": 1, "face": face,
                        "idle": _arousal_idles(chain), "emote": str(band.get("emote") or ""),
                        "arousal": value, "arousal_band": word, "lewd": bool(band.get("lewd")) and sign > 0,
                        "tags": [t for t in chain + [middle_mood.lower(), _warmth_tag(0.5)] if t]})
    return out


def _warmth_tag(value):
    """The warmth band as gestures and touches name it: cool, neutral, warm,
    loving (very warm)."""
    tags = ("cool", "neutral", "warm", "loving")
    return tags[min(_band(value, moods()["warmth"]["edges"]), len(tags) - 1)]


def _emote(name, sulking=False):
    """An emote name the portrait may show, or "" when emotes are off.
    While she's walked away only the sulk's own (walk_away.emote) shows:
    no hearts or question marks mid-sulk."""
    if not (config.MOOD_ENABLED and getattr(config, "MOOD_EMOTES", True)) or _intensity() <= 0:
        return ""

    if walkaway.away() and not sulking:
        return ""

    return str(name or "")


# ---------------------------------------------------------------------------
# Reading it back
# ---------------------------------------------------------------------------
# Hysteresis: a value has to clear the boundary by this much to change
# the band it's in. Without it the resting warmth sat a whisker above an
# edge and the header flickered between two labels every single turn.
_STICK = 0.07


def _band(value, edges, current=None):
    edges = list(edges)

    if current is not None:
        # Widen whichever band we are already in, so leaving one costs
        # more than staying in it. Band `current` sits between edge
        # `current - 1` below and edge `current` above: push every edge
        # at or above us up, and every edge below us down.
        for i, edge in enumerate(edges):
            edges[i] = edge + (_STICK if i >= current else -_STICK)

    for i, edge in enumerate(edges):
        if value < edge:
            return i

    return len(edges)


def _cell():
    """(emotion, phrasing) for where the dials are, sticky about changing:
    the grid, or the grudge row. Arousal is its own track (_arousal)."""

    data = moods()
    grid = data["grid"]
    current_row = next((i for i, row in enumerate(grid) if S.label in row), None)

    grudge = _extra("grudge")
    if S.label in grudge["row"]:
        current_row = 0

    warmth_band = _band(S.warmth, data["warmth"]["edges"], current_row)
    row = list(grudge["row"]) if _grudging() else grid[warmth_band]

    energy_band = _band(S.energy, data["energy"]["edges"],
                        row.index(S.label) if S.label in row else None)
    name = row[energy_band]

    if name != S.label:
        # Rotate on arrival, so a mood she returns to doesn't sound the
        # same twice running. A random pick would have been simpler and
        # is worse: it can hand you the same sentence five times, which
        # is exactly the staleness the phrasings exist to avoid.
        S.label = name
        S.phrasing[name] = S.phrasing.get(name, -1) + 1

    return name, _phrase(name, _state(name).get("lines"))


def _named(text):
    """A line from moods.json with who you are in it: "furious with {user}"."""
    return str(text).replace("{user}", getattr(config, "USER", "the user"))


def _phrase(name, lines):
    phrases = [_named(p) for p in lines or [] if str(p).strip()] or [name]
    return phrases[S.phrasing.get(name, 0) % len(phrases)]


# ---------------------------------------------------------------------------
# Arousal: its own track, -1 very put off .. 0 neither .. +1 very aroused
# ---------------------------------------------------------------------------
def _arousal_band():
    """The band arousal is showing, signed: 1..3 aroused, -1..-3 put off, 0
    neither. Sticky like the label. Caller holds _lock."""
    spec = _arousal_spec()
    value, before = S.arousal, S.arousal_band
    sign = 1 if value > 0 else -1 if value < 0 else 0
    current = abs(before) if before == 0 or (before > 0) == (sign > 0) else 0
    band = sign * _band(abs(value), spec["edges"], current)

    if band != S.arousal_band:
        S.arousal_band = band
        word = _arousal_entry(band).get("word") if band else ""
        if word:
            S.phrasing[word] = S.phrasing.get(word, -1) + 1
    return band


def _arousal_entry(band):
    """moods.json's entry for a signed band, or {} for 0."""
    if not band:
        return {}
    spec = _arousal_spec()
    side = spec["aroused"] if band > 0 else spec["put_off"]
    return side[min(abs(band), len(side)) - 1]


def _arousal():
    """(signed band, its moods.json entry) as she shows it: none while a
    stream with lewd off is live, and aroused shows as none while she's cool
    with you (put off still shows). The value underneath is kept. Caller
    holds _lock."""
    band = _arousal_band()
    if S.tamed_by or (band > 0 and S.warmth < moods()["warmth"]["edges"][0]):
        return 0, {}
    return band, _arousal_entry(band)


# Plugins live somewhere lewd isn't allowed (twitch, youtube with
# "lewd": false). While any is, arousal shows as none - no line about it,
# no aroused look on the portrait, no lewd gestures. The track keeps going
# underneath, so she's back where she was when the stream ends.


def set_tame(source, on):
    """A plugin saying lewd is (not) allowed where it's live."""
    with _lock:
        (S.tamed_by.add if on else S.tamed_by.discard)(source)

    _announce()


def tame():
    """The plugins holding arousal back right now, or an empty list."""
    return sorted(S.tamed_by)


def _view():
    """(the emotion, its phrasing). Caller holds _lock."""
    return _cell()


def _chain(band):
    """An arousal band's words as tags, strongest first: very aroused is also
    aroused and slightly aroused, so a gesture or touch tagged "aroused"
    answers at very aroused too. The same on the put off side."""
    if not band:
        return []
    spec = _arousal_spec()
    side = spec["aroused"] if band > 0 else spec["put_off"]
    return [str(side[i - 1]["word"]).lower() for i in range(min(abs(band), len(side)), 0, -1)]


def lewd():
    """Arousal is in a band marked "lewd" in moods.json (aroused and up as
    shipped), not tame, not walked away: gestures and touch reactions marked
    lewd may play, clothes may come off, and nothing private leaves the
    machine (plugins/ask)."""
    if not config.MOOD_ENABLED or walkaway.away():
        return False
    with _lock:
        band, entry = _arousal()
        return band > 0 and bool(entry.get("lewd"))


def lewd_allowed():
    """May something lewd play or be offered: lewd() - or, with moods
    switched off, there's no arousal to go by, so yes - and never while a
    stream with lewd off is live. Whether she IS lewd (the hearts, the pink
    lights, the privacy rule) is lewd()."""
    if S.tamed_by:
        return False
    return lewd() if config.MOOD_ENABLED else True


def tags():
    """What gestures, idles and touch reactions match on right now, most
    specific first: arousal's words (very aroused, aroused...), the emotion
    (loving), grudge while one is held, then the warmth band (loving, warm,
    neutral, cool). The same list the portrait gets (portrait_state)."""
    with _lock:
        band, _entry = _arousal()
        name = _cell()[0]
        out = _chain(band) + [name.lower()]
        out.append("grudge" if _grudging() else _warmth_tag(S.warmth))
    seen = set()
    return [t for t in out if not (t in seen or seen.add(t))]


def arousal():
    """(value -1..1, band word or "") as she shows it: (0.0, "") while it's
    hidden (tame, or aroused while she's cool). layers() has the real value."""
    with _lock:
        band, entry = _arousal()
        if not band and (S.tamed_by or _arousal_band()):
            return 0.0, ""                  # there, but hidden
        return round(S.arousal, 2), str(entry.get("word") or "") if band else ""


def label():
    """One word for the header: 'happy', 'mad'."""
    if not config.MOOD_ENABLED:
        return ""

    if walkaway.away():
        return str(_walk().get("label") or "withdrawn")

    with _lock:
        return _view()[0]


def header():
    """The status row's word: the emotion alone. Arousal stays off it: the
    header is on every page and in the terminal, where anyone at the screen
    reads it. /mood and the live monitor show it."""
    if not config.MOOD_ENABLED:
        return ""

    if walkaway.away():
        return str(_walk().get("label") or "withdrawn")

    with _lock:
        return _cell()[0]


def _public(name):
    """A mood marked private never colours a stream or Discord turn: the
    nearest one in the same row that isn't, or the middle of the grid."""
    if not _state(name).get("private"):
        return name

    grid = moods()["grid"]

    for row in grid:
        if name in row:
            at = row.index(name)
            for other in sorted(row, key=lambda n: abs(row.index(n) - at)):
                if not _state(other).get("private"):
                    return other

    middle = grid[len(grid) // 2]
    return middle[len(middle) // 2]


def line(private=True):
    """The line that goes into the system prompt, or "" when off.

    Phrased as a state of affairs rather than an instruction. "You are
    tired, act tired" produces a model narrating its own tiredness;
    "right now you feel tired, but content" colours the
    voice and then gets out of the way.
    """
    if not (config.MOOD_ENABLED and getattr(config, "MOOD_PROMPT", True)):
        return ""

    # Walked away: the only turns that get here are the ones that ring on
    # their own - an alarm, a reminder. She delivers them, in character.
    if walkaway.away():
        said = _named(_walk().get("prompt") or "").strip()

        if said:
            return f"\n{said}\n"

    with _lock:
        name, described = _cell()
        band, entry = _arousal()
        arousal_line = _phrase(str(entry.get("word") or ""), entry.get("lines")) if band else ""
        flirted = _flirted_lately()

    if not private and _public(name) != name:
        lines = _state(_public(name)).get("lines") or [_public(name)]
        described = _named(lines[0])

    user = getattr(config, "USER", "the user")

    if _row_of(name) == "grudge":
        return (
            f"\nRight now you feel {described}: {user} was hostile and hasn't made up, and you're "
            "holding a grudge. Let it show - short, prickly, not warm. Grumble at requests; you "
            "may refuse what isn't urgent until you get an apology, but alarms, reminders, safety "
            "and anything urgent always get done. A real apology ends it: let it go.\n"
        )

    feel = (
        f"\nRight now you feel {described}. Let that colour how you "
        "sound - length, warmth, how playful you are - and nothing "
        f"else. Don't announce it or explain it unasked; if {user} asks how "
        "you are, answer honestly and briefly. Never let it make you "
        "less helpful or less careful.\n"
    )

    # Tame (a stream with lewd off): nothing about arousal at all
    if S.tamed_by:
        return feel

    word = str(entry.get("word") or "")
    if band > 0:
        said = (f"You're {word}: {arousal_line}. Let that colour how you sound. "
                "Don't announce it unasked. Practical requests still get done.")
    elif band < 0:
        said = (f"You're {word}: {arousal_line}. Pushed for sex or intimate roleplay now, you're "
                "not interested: say so your own way. No lecture.")
    elif flirted:
        # Neither, with flirting lately: only then is it worth a line. On
        # every turn it put sex in front of the model while it fixed a script.
        said = ("You're not aroused right now. Pushed straight into sex, you'd slow it down your own way. "
                "No lecture.")
    else:
        return feel

    return f"{feel}{said}\n"


def _flirted_lately():
    """A flirty message in the last RECENT_FLIRT seconds. Caller holds _lock."""
    import time
    from mind.mood.exchange import RECENT_FLIRT
    return bool(S.flirted_at) and time.monotonic() - S.flirted_at < RECENT_FLIRT


def voice_tint():
    """(speed multiplier, pitch shift in semitones) for the TTS.

    Small on purpose. The point is that a sleepy Luna sounds a little
    slower, not that the voice audibly breaks - anything past a few
    percent reads as a misconfigured setting rather than a mood.
    """
    if not (config.MOOD_ENABLED and config.MOOD_VOICE):
        return 1.0, 0.0

    with _lock:
        energy = S.energy
        name = _view()[0]
        band, entry = _arousal()

    # Arousal's tint if its band has one, else the mood's own from
    # moods.json, else a little slower when tired and quicker when wired,
    # straight off the dial.
    voice = (entry.get("voice") if band else None) or _state(name).get("voice") or {}
    speed = safe.number(voice.get("speed"), 1.0 + 0.07 * energy) - 1.0
    pitch = safe.number(voice.get("pitch"), 0.45 * energy)
    k = _intensity()

    return 1.0 + max(-0.07, min(0.07, speed * k)), max(-0.45, min(0.45, pitch * k))


def face():
    """What the portrait shows for the current mood, scaled by intensity."""
    if not (config.MOOD_ENABLED and getattr(config, "MOOD_FACE", True)):
        return {}

    with _lock:
        name = _view()[0]
        band, entry = _arousal()

    k = min(1.0, _intensity())
    out = _layer(_state(name).get("face"), entry.get("face") if band else None)
    return {f: round(v * k, 3) for f, v in out.items()}


def _layer(face, over):
    """A mood's face with arousal's laid over it (moods.json arousal "face"):
    for each part the stronger of the two, and a negative number takes that
    much off the mood's own (put off: less happy, no blush)."""
    out = {f: safe.number(v, 0) for f, v in (face or {}).items()}
    for f, v in (over or {}).items():
        v = safe.number(v, 0)
        out[f] = max(0.0, out.get(f, 0.0) + v) if v < 0 else max(out.get(f, 0.0), v)
    return {f: v for f, v in out.items() if v > 0}


def idle():
    """Gestures she drifts into now and then: the emotion's own, and
    arousal's (gesture files whose idle names an arousal word, and the band's
    "idle" in moods.json)."""
    if not (config.MOOD_ENABLED and getattr(config, "MOOD_GESTURES", True)) or _intensity() <= 0:
        return []

    with _lock:
        name = _view()[0]
        band, entry = _arousal()
        chain = _chain(band)

    out = _arousal_idles(chain, entry)
    out += [g for g in _idles(name, _state(name)) if g not in out]
    return out


def _arousal_idles(chain, entry=None):
    """Idle moves for arousal: the band's own "idle" list, and every gesture
    file or clip whose idle names one of its words."""
    out = [str(g) for g in (entry or {}).get("idle") or []]
    try:
        from life import gestures

        for word in chain:
            out += [g for g in gestures.idles_for(word) if g not in out]
    except Exception:
        pass
    return out


def _idles(name, spec):
    """A mood's idle moves: its own "idle" in moods.json, and every gesture
    file (or clip) whose idle names it - the studio's Details tab."""
    out = [str(g) for g in spec.get("idle") or []]
    try:
        from life import gestures

        out += [g for g in gestures.idles_for(name) if g not in out]
    except Exception:
        pass  # no portrait files to read: the moods.json list stands
    return out


def emote():
    """An emote this mood shows now and then: arousal's if its band says
    (hearts; "none" for none), else the emotion's (loving: hearts, annoyed:
    anger)."""
    with _lock:
        name = _view()[0]
        band, entry = _arousal()

    if band and "emote" in entry:           # the band's own, "none" for none (put off: no hearts)
        own = str(entry.get("emote") or "")
        return _emote("" if own.lower() == "none" else own)
    return _emote(_state(name).get("emote"))


def state():
    """(label, energy, warmth, [recent reasons]) for /mood."""
    with _lock:
        return (
            _view()[0],
            round(S.energy, 2),
            round(S.warmth, 2),
            [why for why, _when in S.recent[-4:]],
        )


def layers():
    """{"arousal": -1..1, "arousal_band": word, "held": seconds the scene still
    holds it, "grudge": seconds left} for /mood and tests. The real value,
    tame or not."""
    import time
    with _lock:
        band = _arousal_band()
        return {"arousal": round(S.arousal, 2),
                "arousal_band": str(_arousal_entry(band).get("word") or "") if band else "",
                "held": round(max(0.0, S.intimate_until - time.monotonic())) if S.intimate_until else 0,
                "grudge": round(_grudging())}


def last_rating():
    """What the last message you sent scored, 0-3, or None.

    So "is the warmth sensing even firing?" is something you can look
    at rather than infer from a dial that barely moved.
    """
    with _lock:
        return S.last_rating


def bands():
    """(energy word, warmth word) - which band each dial is sitting in.

    /mood printed bare numbers, which is no help: '+0.66' does not tell
    you whether being nice to her is landing. Knowing it reads as 'fond,
    one band short of the top' does.
    """
    data = moods()

    def word(dial, value):
        words = list(data[dial].get("words") or [])
        band = _band(value, data[dial]["edges"])
        return words[band] if band < len(words) else f"band {band + 1}"

    with _lock:
        row = _row_of(_cell()[0])
        return word("energy", S.energy), row or word("warmth", S.warmth)


def energy_step(name=None):
    """Her energy as a step, 0 (tired) .. 2 (wired): where her mood sits in its row
    (the grudge, the grid), so it agrees with the name she's showing even while
    the dial hovers near an edge; the dial's own band for anything not in a row."""
    data = moods()
    name = S.label if name is None else name
    for row in [(data.get("grudge") or {}).get("row"), *data.get("grid", [])]:
        if row and name in row:
            return row.index(name)
    return _band(S.energy, data["energy"]["edges"])


def portrait_state():
    """What the live monitor and the portrait get: the mood, the dials,
    its face and idle moves. With mood.face off she shows nothing - the
    dials go out as neutral so nothing else reads a mood off them."""
    name, energy, warmth, _why = state()
    show = config.MOOD_ENABLED and getattr(config, "MOOD_FACE", True) and _intensity() > 0

    if walkaway.away():
        spec = _walk()
        moves = config.MOOD_GESTURES and _intensity() > 0
        return {"label": str(spec.get("label") or "withdrawn"), "row": "", "energy": energy if show else 0.0,
                "warmth": warmth if show else 0.0,
                "face": dict(spec.get("face") or {}) if show else {}, "idle": [],
                "hold": str(spec.get("hold") or "") if moves else "",
                "emote": _emote(spec.get("emote"), sulking=True), "energy_step": energy_step(""),
                "tame": bool(S.tamed_by), "arousal": 0.0, "arousal_band": "", "lewd": False, "lewd_ok": False,
                "tags": tags()}

    value, word = arousal()
    return {"label": name, "row": _row_of(name), "energy": energy if show else 0.0,
            "warmth": warmth if show else 0.0, "face": face() if show else {}, "idle": idle(),
            "hold": "", "emote": emote(), "tame": bool(S.tamed_by), "energy_step": energy_step(name),
            "arousal": value if show else 0.0, "arousal_band": word, "lewd": lewd(), "lewd_ok": lewd_allowed(),
            "tags": tags()}


def _announce():
    try:
        import ui

        ui.set_mood(header())
    except Exception:
        pass  # headless, or the UI isn't up yet

    try:
        from web import livefeed

        livefeed.emit("mood", **portrait_state())
    except Exception:
        pass
