"""config.json, complete: every setting written out with its value.

Run once at startup by main.py, before config is imported (only the
standard library here, for that reason).

    1. No config.json: it's made from config.example.json, which holds
       every setting at its shipped default.
    2. A config.json without some of them (an older install, a setting
       added by an update) gets them, at their defaults. A value that's
       there is never changed by this. Blocks keep config.example.json's
       order, with anything of your own after it.
    3. Changed defaults: when an update changes a default that has to
       reach everyone, it's listed in CHANGED below. On the first start
       after that update, the setting is set to the new default: only if
       it's still at the old one (you never changed it), or whatever it
       is when the entry says force. Each runs once (agent/config_updates.json
       remembers which have) and says what it changed.

A few settings are left out on purpose, because leaving them out means
something: "name" lives in agent.json; tools.disabled missing is what
makes the first start pick the starter set of tools; the ElevenLabs
voice settings and portrait.fan.gain missing mean "the voice's own" and
"the fan's own"; tts.api_key is kept in ~/.config/luna/tts.json instead.
"""
import json
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config.json")
EXAMPLE = os.path.join(ROOT, "config.example.json")
STAND = os.path.join(ROOT, "portrait", "nightstand.json")      # the nightstand's own file: yours (life/nightstand.py)
STAND_EXAMPLE = os.path.join(ROOT, "portrait", "nightstand.example.json")      # its shipped defaults
# her folder (config.AGENT_DIR, the same rule: this module doesn't import config)
STATE = os.path.join(os.path.abspath(os.path.expanduser(os.environ.get("LUNA_AGENT_DIR") or os.path.join(ROOT, "agent"))),
                     "config_updates.json")

# The user's own config folder, mirrored here (this module runs before config is
# imported, so it can't import config.USER_DIR): ~/.config/luna on Linux/macOS,
# %APPDATA%\luna on Windows, and the old name it moved from.
if os.name == "nt":
    USER_DIR = os.path.abspath(os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "luna"))
    LEGACY_DIR = os.path.abspath(os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "ai-voice"))
else:
    USER_DIR = os.path.abspath(os.path.expanduser("~/.config/luna"))
    LEGACY_DIR = os.path.abspath(os.path.expanduser("~/.config/ai-voice"))

# Settings whose value is a whole {...} of its own: taken as they are,
# never filled in key by key (config/schema.py marks them "dict").
WHOLE = {"generation.sampling", "mcp.servers", "plugins.ask.models", "plugins.jellyfin.players", "portrait.live2d",
         "station.satellites", "plugins.wol.devices", "plugins.printer3d.printers",
         "plugins.labels.printers"}

# Not filled in while the old blocks are there: plugins/adventure.py
# carries settings from the old /zork and /starcross plugins over once,
# and only while there's no adventure block yet.
WAIT_FOR = {"plugins.adventure": ("plugins.zork", "plugins.starcross")}

# Defaults an update changed that have to reach everyone, oldest first:
#   ("2027-01-15 settle", "mood.settle_minutes", 45, 30, False)
#   (id, setting, old default, new default, force)
# force False: changed only where it's still the old default. True: changed
# whatever it is - for a default that was wrong or unsafe, not for tuning.
CHANGED = [
    # resting in the happy row, she never drifted back to tired / calm / focused
    ("2026-12-24 warmth", "mood.warmth", 0.45, 0.2, False),
    # Claude thinks out of this too: at 600 a question worth asking came back empty, or a script cut off
    ("2026-12-27 ask room", "plugins.ask.max_tokens", 600, 8192, False),
    # what it has on its nightstand is its own to pick (life/nightstand.py)
    ("2026-12-28 nightstand", "self.free_time_choices", "read, look_up, library, make, journal, wear, dress, rest",
     "read, look_up, library, make, journal, wear, dress, nightstand, rest", False),
]

# Settings an update did away with: nothing reads them any more, so they're taken
# out, or they'd sit there looking like they do something.
RETIRED = (
    # the coffee, book and plushie came out by the clock or the mood (2026-12-28)
    "portrait.coffee.from", "portrait.coffee.to", "portrait.reading.after", "portrait.reading.minutes",
    "portrait.plushie.moods", "portrait.plushie.after", "portrait.plushie.minutes",
)

# The nightstand went to its own file, portrait/nightstand.json (2027-01-02): these
# blocks in config.json go there, one thing each, with your values, and come out of
# config.json. Later ones win: portrait.nightstand (what it was for a day) over the
# older blocks it replaced. Before the fill-in, so nothing is written back.
MOVED = (
    ("portrait.reading", "book"),
    ("portrait.plushie", "mochi"),
    ("portrait.coffee", "cup"),
    ("portrait.nightstand", None),      # {thing: {...}}
)

NOTES = []          # what this start changed, for the screen once it's up (main.py)


def _read(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("it should hold a {...} block")
    return data


def _write(path, data):
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
        f.write("\n")
    os.replace(temp, path)


def _short(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home) else path


def _merge_dir(src, dst):
    """Copy files from src into dst that aren't already there, keeping their
    permissions. Never overwrites. Returns the dst paths copied."""
    copied = []
    if not os.path.isdir(src):
        return copied
    for name in sorted(os.listdir(src)):
        s, d = os.path.join(src, name), os.path.join(dst, name)
        if os.path.isdir(s):
            os.makedirs(d, exist_ok=True)
            copied += _merge_dir(s, d)
        elif not os.path.exists(d):
            shutil.copy2(s, d)
            copied.append(d)
    return copied


def _migrate_user_dir():
    """The user config folder moved from ~/.config/ai-voice to ~/.config/luna.
    Move the old one over once, or copy in what a newer folder is missing.
    Never overwrites a file already in USER_DIR. Returns the notes to show."""
    if not os.path.isdir(LEGACY_DIR):
        return []
    if os.path.isdir(USER_DIR):
        copied = _merge_dir(LEGACY_DIR, USER_DIR)
        if not copied:
            return [f"{_short(LEGACY_DIR)} was left alone: {_short(USER_DIR)} already has everything."]
        n = len(copied)
        return [f"Copied {n} file{'s' if n != 1 else ''} from {_short(LEGACY_DIR)} into {_short(USER_DIR)} "
                "that weren't there."]
    os.makedirs(USER_DIR, exist_ok=True)
    for name in sorted(os.listdir(LEGACY_DIR)):
        shutil.move(os.path.join(LEGACY_DIR, name), os.path.join(USER_DIR, name))
    try:
        os.rmdir(LEGACY_DIR)
    except OSError:
        pass
    return [f"Moved {_short(LEGACY_DIR)} to {_short(USER_DIR)}."]


def migrate_user_dir():
    """Move the config folder once, for main.py before config is imported."""
    NOTES.extend(_migrate_user_dir())


def _get(tree, path):
    node = tree
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None, False
        node = node[part]
    return node, True


def complete(mine, example, prefix="", root=None):
    """mine with every setting example has, in example's order; mine's own
    values kept, mine's extra keys after. Returns (block, settings added)."""
    root = mine if root is None else root
    out, added = {}, 0
    for key, default in example.items():
        path = f"{prefix}.{key}" if prefix else key
        if any(_get(root, w)[1] for w in WAIT_FOR.get(path, ())) and key not in mine:
            continue
        if key not in mine:
            out[key] = json.loads(json.dumps(default))      # a copy, not the example's own lists
            added += _count(default, path)
        elif isinstance(default, dict) and isinstance(mine[key], dict) and path not in WHOLE:
            out[key], n = complete(mine[key], default, path, root)
            added += n
        else:
            out[key] = mine[key]        # yours, as it is (a block hand-set to something else included)
    for key, value in mine.items():
        if key not in out:
            out[key] = value
    return out, added


def _count(value, path):
    if isinstance(value, dict) and path not in WHOLE and value:
        return sum(_count(v, f"{path}.{k}") for k, v in value.items())
    return 1


def _set(tree, path, value):
    node = tree
    parts = path.split(".")
    for part in parts[:-1]:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[parts[-1]] = value


def _changed(data, applied, fresh):
    """Apply CHANGED entries not applied yet. Returns the notes."""
    notes = []
    for entry_id, path, old, new, force in CHANGED:
        if entry_id in applied:
            continue
        applied.append(entry_id)
        if fresh:
            continue                    # a new config.json already has the new default
        now, there = _get(data, path)
        if there and now == new:
            continue
        if force or not there or now == old:
            _set(data, path, new)
            notes.append(f"Updated {path}: {json.dumps(now) if there else 'unset'} -> {json.dumps(new)} "
                         f"(a changed default). /set {path} puts yours back.")
    return notes


def _retire(data):
    """RETIRED settings out. Returns how many there were."""
    gone = 0
    for path in RETIRED:
        *parents, last = path.split(".")
        node = _get(data, ".".join(parents))[0]
        if isinstance(node, dict) and last in node:
            del node[last]
            gone += 1
    return gone


def write_stand(data, path=None):
    """The nightstand's file, one line for each thing, as it's shipped: a save changes only
    its own line. Here, with only the standard library, so this can write it before config
    is imported; life/nightstand.py writes it the same way."""
    path = path or STAND
    keys = list(data)
    text = ""
    for n, key in enumerate(keys):
        last = n == len(keys) - 1
        text += f"  {json.dumps(key, ensure_ascii=False)}: {json.dumps(data[key], ensure_ascii=False)}{'' if last else ','}\n"
        if key == "_about" and not last:
            text += "\n"                              # a blank line between the note and the things
    text = "{\n" + text + "}\n"
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(temp, path)


def _stand():
    """portrait/nightstand.json made from the shipped example on the first start, and what an
    update adds to the example added to yours once. What has been is listed in yours, under
    "_added", so a thing you take out stays out: not in agent/config_updates.json, which is in
    git. Its note (_about) follows the example's. Returns the notes."""
    try:
        example = _read(STAND_EXAMPLE)
    except (OSError, ValueError):
        return []
    things = [k for k in example if not k.startswith("_")]
    try:
        if not os.path.exists(STAND):
            write_stand({**example, "_added": things})
            return ["Made portrait/nightstand.json from portrait/nightstand.example.json: the nightstand, yours to change."]
        mine = _read(STAND)
        added = mine.get("_added")
        added = [k for k in added if isinstance(k, str)] if isinstance(added, list) else [k for k in mine if not k.startswith("_")]
        new = [k for k in things if k not in added and k not in mine]
        about = example.get("_about")
        now = {**({"_about": about} if about is not None else {}),
               **{k: v for k, v in mine.items() if k not in ("_about", "_added")},
               **{k: example[k] for k in new}, "_added": list(dict.fromkeys(added + things))}
        if now != mine or list(now) != list(mine):
            write_stand(now)
        return [f"portrait/nightstand.json: new on the nightstand, added: {', '.join(new)}."] if new else []
    except (OSError, ValueError) as e:
        return [f"portrait/nightstand.json couldn't be brought up to date ({e}); it's left as it is."]


def stand_value(key, value):
    """A nightstand value as the nightstand reads it: on the way out of config.json here, and
    in its own file (life/nightstand.py). A switch is true or false, the cup's numbers are
    numbers of 0 or more. (value, why not): why
    not is "" when it can be read. Anything else goes as it is."""
    if key == "enabled":
        if isinstance(value, bool):
            return value, ""
        text = str(value).strip().lower()
        if text in ("true", "on", "yes", "1"):
            return True, ""
        if text in ("false", "off", "no", "0"):
            return False, ""
        return None, f"{json.dumps(value)} isn't on or off"
    if key in ("minutes", "sip_minutes", "wake"):
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = None
        if isinstance(value, bool) or number is None or number != number or not 0 <= number < 1e12:
            return None, f"{json.dumps(value)} isn't a number of 0 or more"
        return (int(number) if number == int(number) and "." not in str(value) else number), ""
    return value, ""


def _move(data):
    """MOVED blocks out of config.json and into the nightstand's file. Returns (settings moved,
    RETIRED ones dropped on the way, notes, whether config.json changed). A block that isn't a
    {...} is left as it is: nothing this can read. Nothing comes out of config.json unless the
    file took it. What can't go (a thing the file doesn't have, a value it can't read) is named
    in a note, and taken out with the rest."""
    found, dropped, moved, lost = [], 0, {}, []
    for old, item in MOVED:
        *parents, last = old.split(".")
        parent = _get(data, ".".join(parents))[0]
        block = parent.get(last) if isinstance(parent, dict) else None
        if not isinstance(block, dict):
            continue
        found.append((parent, last))
        for thing, values in (block.items() if item is None else [(item, block)]):
            where = old if item is not None else f"{old}.{thing}"
            if not isinstance(values, dict):
                lost.append(f"{where} (not a {{...}} of settings)")
                continue
            for key, value in values.items():
                if item is not None and f"{old}.{key}" in RETIRED:
                    dropped += 1                    # did nothing already: not carried over
                    continue
                value, why = stand_value(key, value)
                if why:
                    lost.append(f"{where}.{key} ({why})")
                    continue
                moved.setdefault(thing, {})[key] = (where, value)
    if not found:
        return 0, 0, [], False
    count = 0
    if moved:
        try:
            stand = _read(STAND)
            for thing, values in moved.items():
                entry = stand.get(thing)
                if not isinstance(entry, dict):
                    lost.append(f"{next(iter(values.values()))[0]} (the nightstand has no {thing})")
                    continue
                entry.update({key: value for key, (_, value) in values.items()})
                count += len(values)
            write_stand(stand)
        except (OSError, ValueError) as e:
            return 0, 0, [f"config.json's nightstand settings couldn't go to portrait/nightstand.json ({e}), "
                          "so they were left where they are; they do nothing there."], False
    for parent, last in found:
        del parent[last]
    notes = [f"config.json: nightstand settings that couldn't move, taken out: {', '.join(lost)}."] if lost else []
    return count, dropped, notes, True


def update():
    """config.json complete and its changed defaults applied. Returns the
    lines to show; never raises (a config.json that can't be read is left
    alone and said)."""
    NOTES.clear()
    try:
        example = _read(EXAMPLE)
    except (OSError, ValueError):
        return NOTES                    # nothing to fill from: the code's own defaults stand
    fresh = not os.path.exists(CONFIG)
    try:
        mine = {} if fresh else _read(CONFIG)
    except (OSError, ValueError) as e:
        NOTES.append(f"config.json can't be read ({e}), so it was left as it is. Fix it and restart.")
        return NOTES
    try:
        state = _read(STATE)
    except (OSError, ValueError):
        state = {}
    applied = list(state.get("applied") or [])
    NOTES.extend(_stand())                            # before the move: that writes into it

    moved, dropped, stuck, took = _move(mine)
    NOTES.extend(stuck)
    data, added = complete(mine, example)
    changed = _changed(data, applied, fresh)
    NOTES.extend(changed)
    retired = _retire(data) + dropped
    try:
        if fresh or added or changed or retired or took:
            _write(CONFIG, data)
        if applied != list(state.get("applied") or []):
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            _write(STATE, dict(state, applied=applied))
    except OSError as e:
        NOTES.append(f"config.json couldn't be written ({e}); the defaults still apply.")
        return NOTES
    if fresh:
        NOTES.append("Made config.json with every setting at its default.")
    elif added:
        NOTES.append(f"config.json: {added} setting{'s' if added != 1 else ''} it didn't have yet "
                     "written in at their defaults.")
    if moved:
        NOTES.append(f"config.json: {moved} nightstand setting{'s' if moved != 1 else ''} moved to portrait/nightstand.json, "
                     "with your values.")
    if retired:
        NOTES.append(f"config.json: {retired} setting{'s' if retired != 1 else ''} that no longer "
                     f"do{'es' if retired == 1 else ''} anything taken out.")
    return NOTES
