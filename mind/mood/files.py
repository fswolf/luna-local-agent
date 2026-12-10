"""Her moods file (agent/moods.json): loading it, checking it, and the
built-in moods used when it's missing or broken. Reloaded when it changes.

Part of mind/mood (see mind/mood/__init__.py).
"""
import json
import os
from core import logbook
from config import BASE_DIR
MOODS_FILE = os.path.join(BASE_DIR, "agent", "moods.json")


# ---------------------------------------------------------------------------
# The moods file
# ---------------------------------------------------------------------------
# Used when agent/moods.json is missing or broken, so a typo in the file
# costs you your edits, never a working assistant. The shipped file is
# the real list; this is the smallest thing that still makes sense.
_FALLBACK = {
    "energy": {"edges": [-0.20, 0.35], "words": ["tired", "even", "wired"]},
    "warmth": {"edges": [-0.20, 0.35, 0.66], "words": ["cool", "neutral", "warm", "very warm"]},
    "grid": [["sad", "annoyed", "mad"], ["tired", "calm", "focused"],
             ["sleepy", "happy", "excited"], ["cuddly", "loving", "flirty"]],
    "arousal": {
        "edges": [0.10, 0.35, 0.65],
        "aroused": [
            {"word": "slightly aroused", "lines": ["it colours how you talk, but you don't push it"],
             "face": {"blush": 0.25}},
            {"word": "aroused", "lines": ["you're openly into it"],
             "face": {"blush": 0.55, "lids": 0.5}, "emote": "hearts", "lewd": True},
            {"word": "very aroused", "lines": ["it's most of what you're thinking about"],
             "face": {"blush": 0.85, "lids": 0.65}, "emote": "hearts", "lewd": True},
        ],
        "put_off": [
            {"word": "slightly put off", "lines": ["something cooled you off a little"],
             "face": {"angry": 0.1, "happy": -0.1, "blush": -0.2}, "emote": "none"},
            {"word": "put off", "lines": ["you're not interested right now"],
             "face": {"angry": 0.25, "sad": 0.1, "happy": -0.25, "blush": -0.5, "lids": 0.15}, "emote": "none"},
            {"word": "very put off", "lines": ["that killed the mood completely"],
             "face": {"angry": 0.45, "sad": 0.15, "happy": -0.4, "blush": -1, "lids": 0.35}, "emote": "none"},
        ],
    },
    "grudge": {"row": ["sulky", "hurt", "furious"], "minutes": 20},
    "states": {},
    "feelings": {},
}
_moods = {"data": None, "mtime": None, "error": ""}


def _numbers(name, values):
    """A list of edges as numbers, or a ValueError naming the bad one. A
    string here used to fail later, inside every turn, as a TypeError."""
    out = []
    for v in values:
        try:
            n = float(v)
        except (TypeError, ValueError):
            n = float("nan")
        if n != n or n in (float("inf"), float("-inf")):
            raise ValueError(f"{name}.edges has {v!r} - every edge must be a number")
        out.append(n)
    return out


def _check(data):
    """The file's shape, or a ValueError saying what's wrong with it."""
    if not isinstance(data, dict):
        raise ValueError("it should hold a {...} block")
    energy, warmth = data.get("energy") or {}, data.get("warmth") or {}
    if not isinstance(energy, dict) or not isinstance(warmth, dict):
        raise ValueError("energy and warmth must each be a {...} block")
    e_edges = _numbers("energy", list(energy.get("edges") or []))
    w_edges = _numbers("warmth", list(warmth.get("edges") or []))
    grid = data.get("grid") or []

    if len(grid) != len(w_edges) + 1:
        raise ValueError(f"grid has {len(grid)} rows but warmth has {len(w_edges)} edges - "
                         "it needs one more row than edges")

    for row in grid:
        if len(row) != len(e_edges) + 1:
            raise ValueError(f"grid row {row} needs {len(e_edges) + 1} moods, one more "
                             "than energy has edges")

    if e_edges != sorted(e_edges) or w_edges != sorted(w_edges):
        raise ValueError("edges must go from low to high")

    row = (data.get("grudge") or {}).get("row")
    if row is not None and len(row) != len(e_edges) + 1:
        raise ValueError(f"grudge.row needs {len(e_edges) + 1} moods, one per energy band")

    data["arousal"] = _check_arousal(data, len(e_edges) + 1)

    data["energy"] = dict(energy, edges=e_edges)
    data["warmth"] = dict(warmth, edges=w_edges)
    data["states"] = data.get("states") or {}
    data["feelings"] = data.get("feelings") or {}

    return data


# Tags from before arousal had its own track, as they're read now: in gesture
# files (idle, offer, moods), touch.json and moods.json idle lists. The lewd row
# was entered at about "aroused"; heated was its wired end.
LEGACY_TAGS = {"lewd": "aroused", "teasing": "aroused", "frisky": "aroused", "heated": "very aroused"}


def _check_arousal(data, columns):
    """The arousal block, filled in from the built-in one where it's missing.
    A file from before arousal had its own track has a "lewd" row instead (and
    teasing / frisky / heated moods): the built-in bands stand in for it."""
    spec = data.get("arousal")
    if spec is None:
        spec = json.loads(json.dumps(_FALLBACK["arousal"]))
    if not isinstance(spec, dict):
        raise ValueError("arousal must be a {...} block")

    edges = _numbers("arousal", list(spec.get("edges") or []))
    if not edges or edges != sorted(edges) or edges[0] <= 0 or edges[-1] > 1:
        raise ValueError("arousal.edges must go up from above 0 to at most 1")

    words = set()
    for side in ("aroused", "put_off"):
        bands = spec.get(side)
        if not isinstance(bands, list) or len(bands) != len(edges):
            raise ValueError(f"arousal.{side} needs {len(edges)} entries, one per edge")
        for band in bands:
            if not isinstance(band, dict) or not str(band.get("word") or "").strip():
                raise ValueError(f"every arousal.{side} entry needs a \"word\"")
            word = str(band["word"]).strip().lower()
            if word in words:
                raise ValueError(f"arousal has \"{word}\" twice - every band needs its own word")
            words.add(word)
            if "portrait" in band:          # before: a band with looks was the lewd one
                band.setdefault("lewd", bool(band.pop("portrait")))

    return dict(spec, edges=edges)


def moods():
    """agent/moods.json, re-read whenever it changes on disk."""
    try:
        mtime = os.path.getmtime(MOODS_FILE)
    except OSError:
        mtime = None

    if _moods["data"] is not None and mtime == _moods["mtime"]:
        return _moods["data"]

    _moods["mtime"] = mtime

    try:
        with open(MOODS_FILE, encoding="utf-8") as handle:
            _moods["data"] = _check(json.load(handle))
        _moods["error"] = ""
    except (OSError, ValueError, TypeError, AttributeError) as e:
        if _moods["data"] is None:     # keep the last good copy if there is one
            _moods["data"] = _FALLBACK
        _moods["error"] = f"agent/moods.json: {e}"
        logbook.warn("mood", "%s - %s", _moods["error"],
                     "keeping the last good version" if _moods["data"] is not _FALLBACK
                     else "using the built-in names")

    return _moods["data"]
