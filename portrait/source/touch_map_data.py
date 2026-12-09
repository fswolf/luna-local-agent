"""The data behind the touch map (docs/touch-map.html, and the copy on the
website): what each touch, mood and idle plays, read from portrait/touch.json
and portrait/gestures/. Run it after changing either:

    python portrait/source/touch_map_data.py docs/touch-map.html

It rewrites the `const D=` line in each file given, and prints the JSON
when given none (for the website's touch_map_data.js).
"""
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BANDS = ["grudge", "cool", "neutral", "warm", "loving", "aroused"]
LEGACY = {"lewd": "aroused", "teasing": "aroused", "frisky": "aroused", "heated": "very aroused"}


def _list(src, key):
    m = re.search(r"\b" + key + r":\s*(\[[^\]]*\]|true)", src)
    if not m:
        return None
    if m.group(1) == "true":
        return True
    return [LEGACY.get(x.lower(), x.lower()) for x in re.findall(r"['\"]([^'\"]+)['\"]", m.group(1))]


def gestures():
    out = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "portrait", "gestures", "*.js"))):
        name = os.path.basename(path)[:-3]
        if name.startswith("_") or name.endswith("_left"):
            continue
        src = open(path, encoding="utf-8").read()
        out[name] = {k: _list(src, k) for k in ("touch", "moods", "idle", "offer")}
        out[name]["lewd"] = bool(re.search(r"\blewd:\s*true", src))
        out[name]["full"] = bool(re.search(r"\bfull:\s*true", src))
    return out


def data():
    touch = json.load(open(os.path.join(ROOT, "portrait", "touch.json"), encoding="utf-8"))
    files = gestures()
    zones = {}
    for zone, table in touch["zones"].items():
        row = {}
        for band in BANDS:
            e = table.get(band) or {}
            want = {band, "very aroused"} if band == "aroused" else {band}
            tagged = sorted(n for n, g in files.items() if g["touch"] and zone in g["touch"]
                            and (not g["moods"] or want & set(g["moods"])))
            soft = sorted({n for s in (e.get("soft") or {}).values() for n in s.get("gestures", [])})
            row[band] = {"g": list(e.get("gestures") or []), "t": [n for n in tagged if n not in (e.get("gestures") or [])],
                         "s": soft, "build": bool(e.get("build")), "emote": e.get("emote"), "face": bool(e.get("face"))}
        zones[zone] = row
    idle, offer = {}, {}
    for name, g in files.items():
        for key, into in (("idle", idle), ("offer", offer)):
            if isinstance(g[key], list):
                for tag in g[key]:
                    into.setdefault(tag, []).append(name)
    return {"zones": zones, "idle": {k: sorted(v) for k, v in idle.items()},
            "offer": {k: sorted(v) for k, v in offer.items()},
            "lewd": sorted(n for n, g in files.items() if g["lewd"]),
            "full": sorted(n for n, g in files.items() if g["full"])}


def main(paths):
    text = json.dumps(data(), separators=(",", ":"))
    if not paths:
        print(text)
        return
    for path in paths:
        src = open(path, encoding="utf-8").read()
        new, n = re.subn(r"const D=\{.*?\};?\n", lambda m: "const D=" + text + ";\n", src, count=1, flags=re.S)
        if not n:
            sys.exit(f"{path}: no `const D=` line to replace")
        open(path, "w", encoding="utf-8").write(new)
        print(f"{path}: updated")


if __name__ == "__main__":
    main(sys.argv[1:])
