"""The settings page: every setting, in a browser.

    http://127.0.0.1:8792/settings/      (or /settings in the terminal)

The terminal's settings pane keeps the everyday ones; this page has all
of them, with switches, sliders, drop-downs, search and presets. Both
stand on the same three things, so they can't disagree: config/schema.py
says what a setting is, config.save_any() checks and saves it, and
ui.settings_pane._after() applies the ones that need more than a new
value (the mic mode, presence, the portrait's frame...).

Served by livefeed, so it inherits its guard: localhost only, and a
request whose Host or Origin isn't this server is refused. Changing a
setting also needs this session's key, which is only in the page itself:
another site open in your browser can send a request here, but can't
read the page to learn the key. The Browse button by a path setting (PICKERS)
lists folders on this PC, so it needs the key too, and only lists names. Passwords and tokens are never sent to
the page, only whether one is set.

"Who she is" at the top edits agent/agent.json itself, as text: her name,
personality, tone, traits, rules, who you are. No form, so a key added
later shows up without the page knowing about it. Save checks it first,
keeps the old file in agent/backups/, and she uses it from her next turn.
"""
import json
import os
import re
import secrets
import time

import config
from core import logbook

NAME = "settings"
KEY = secrets.token_urlsafe(24)       # this session's; a restart makes a new one


def _pane():
    from ui import settings_pane

    return settings_pane


# Sliders for the numbers people drag rather than type: (min, max, step).
RANGES = {
    "tts.speed": (0.5, 2, 0.05), "tts.volume": (0, 2, 0.05), "tts.pitch": (-6, 6, 0.5),
    "tts.elevenlabs.stability": (0, 1, 0.05), "tts.elevenlabs.similarity_boost": (0, 1, 0.05),
    "stt.sensitivity": (0.2, 3, 0.05), "stt.silence_seconds": (0.4, 4, 0.1),
    "stt.audio_max_seconds": (5, 120, 5),
    "alarms.volume": (0, 2, 0.05), "portrait.sound_volume": (0, 1, 0.05),
    "portrait.match_light": (0, 1, 0.05), "portrait.room_shadow_darkness": (0, 1, 0.05),
    "portrait.lights.brightness": (0, 2, 0.05),
    "camera.presence.fps": (1, 10, 0.5), "camera.presence.greet_after_minutes": (5, 240, 5),
    "camera.presence.quiet_after_minutes": (1, 60, 1),
    "plugins.lovense.max_strength": (0, 20, 1), "plugins.lovense.max_motion": (0, 20, 1),
    "plugins.buttplug.max_intensity": (0, 100, 1), "plugins.buttplug.max_motion": (0, 100, 1),
}


def _range(kind, line, path=""):
    """A slider's (min, max, step) for the numbers whose line gives a
    0-1 or 0..2 style range, or that RANGES names; None for a plain box."""
    if kind not in ("float", "int"):
        return None
    if path in RANGES:
        return RANGES[path]
    if re.search(r"\b0\s*-\s*1\b", line):
        return (0, 1, 0.01)
    m = re.search(r"\b0 [^,]*, 1 [^,]*, 2\b", line)       # "0 almost flat, 1 as designed, 2 very emotional"
    if m:
        return (0, 2, 0.05)
    return None


# Settings that are a path on this PC get a Browse button on the page, which
# opens a small file browser served from here (browse()): a native file
# dialog in a browser only ever gives the page a file's name, never where it
# is. A file one lists only folders and the kinds of file named (every file
# when none are); a folder one only folders. On a list setting the pick is
# added to the list ("Add..."). Add a setting here to give it the button.
PICKERS = {
    "wake_word.model": ("file", (".onnx",)),     # loaded with ONNX (voice/wakeword.py), so not .tflite
    "knowledge.folders": ("folder", ()),
    "music.folder": ("folder", ()),
    "files.job_write_dirs": ("folder", ()),
    "files.office_folder": ("folder", ()),
    "alarms.tone": ("file", (".wav",)),
    "plugins.adventure.interpreter": ("file", ()),
    "plugins.gameboy.rom": ("file", (".gb", ".gbc")),
    "plugins.gameboy.roms": ("folder", ()),
    "plugins.gameboy.saves": ("folder", ()),
    "plugins.realiti.path": ("folder", ()),
    "plugins.realiti.node": ("file", ()),
    "plugins.reader.library": ("folder", ()),
}
BROWSE_MAX = 1000       # entries shown from one folder


def browse(setting, at=""):
    """One folder's contents for the picker of `setting`: names and full
    paths, folders first. Only names are read, never a file's contents.
    Starts at `at` (or the nearest folder of it that exists), else home."""
    if setting not in PICKERS:
        return {"ok": False, "message": "that setting has no browser"}

    kind, ext = PICKERS[setting]
    home = os.path.expanduser("~")
    raw = str(at or "").strip()
    here = os.path.abspath(os.path.expanduser(raw)) if raw else home

    # a file, or a folder that's gone: the nearest folder above it that's there
    while not os.path.isdir(here):
        up = os.path.dirname(here)
        if up == here:
            here = home
            break
        here = up

    up = os.path.dirname(here)
    out = {"ok": True, "path": here, "parent": up if up != here else None, "home": home,
           "kind": kind, "ext": list(ext), "dirs": [], "files": [], "cut": False}

    try:
        names = sorted(os.listdir(here), key=str.lower)
    except OSError as e:
        out.update(ok=False, message=f"can't open {here}: {e.strerror or e}")
        return out

    for name in names:
        if name.startswith("."):
            continue                    # hidden: type the path in the box to go there
        full = os.path.join(here, name)
        try:
            folder = os.path.isdir(full)
        except OSError:
            continue
        if folder:
            out["dirs"].append({"name": name, "path": full})
        elif kind == "file" and (not ext or name.lower().endswith(ext)):
            out["files"].append({"name": name, "path": full})

    if len(out["dirs"]) + len(out["files"]) > BROWSE_MAX:
        out["cut"] = True
        out["dirs"] = out["dirs"][:BROWSE_MAX]
        out["files"] = out["files"][:max(0, BROWSE_MAX - len(out["dirs"]))]

    return out


def _unused(path):
    """Why a setting does nothing the way Luna is set up now ('' when it's
    used): the page greys it out and says so, rather than let it be changed
    for nothing."""
    if path == "llm.model" and getattr(config, "LLM_BACKEND", "") == "llama":
        return ("Not used with llama.cpp: llama-server runs the one model server/llama/start.sh loads "
                "(MODEL= in server/llama/server.env). This is for LM Studio and other servers holding "
                "several models.")
    return ""


def _in_use(path):
    """What an empty setting stands for right now, for its placeholder ('' when unknown)."""
    if path == "llm.model":
        try:
            from core import lmstudio
            return lmstudio.model or ""
        except Exception:
            return ""
    return ""


def entry(path):
    """One setting, as the page sees it."""
    pane = _pane()
    kind, line, choices = pane.describe(path)
    value, is_set = pane._value(path)
    group, title = pane._section(path)
    from config.schema import BASIC

    out = {"path": path, "name": pane._short(path, group), "group": group, "kind": kind,
           "help": line, "choices": list(choices), "set": is_set,
           "live": config.applies_now(path),
           "basic": path in BASIC, "range": _range(kind, line, path)}

    if path in PICKERS:
        out["pick"] = PICKERS[path][0]            # "file" or "folder": a Browse button

    why = _unused(path)
    if why:
        out["unused"] = why
    now = _in_use(path)
    if now:
        out["now"] = now

    if path == ASK_MODELS:
        # a box per provider, the shipped model as its placeholder: no logins in it
        out["kind"], out["value"], out["choices"] = "models", _ask_models(value), _ask_providers()
        return out

    if path == "portrait.background":
        # its own control on the page: default / see-through / a colour / a picture
        out["kind"], out["choices"] = "background", config.backgrounds()

    if kind == "secret":
        out["value"] = None
        out["has"] = bool(value)                  # never the secret itself
    elif kind == "dict":
        out["value"] = None                       # a nested block can hold logins (mcp.servers' headers)
        out["has"] = len(value) if isinstance(value, (dict, list)) else 0
    else:
        out["value"] = value

    rng = out["range"]
    if rng and isinstance(value, (int, float)) and not isinstance(value, bool):
        # a value set outside the usual range by hand: widen it rather than clamp
        out["range"] = (min(rng[0], value), max(rng[1], value), rng[2])

    return out


def listing():
    """Every setting, grouped, plus the presets."""
    from config.presets import PRESETS

    pane = _pane()
    groups, where = [], {}

    for path in pane._all_paths():
        group, title = pane._section(path)

        if group not in where:
            where[group] = len(groups)
            groups.append({"key": group, "title": title, "settings": []})

        groups[where[group]]["settings"].append(entry(path))

    presets = [{"name": n, "kind": p.get("kind", "use"), "label": p["label"], "about": p["about"], "count": len(p["values"]),
                "values": p["values"],
                "active": all(pane._value(path)[0] == v for path, v in p["values"].items())}
               for n, p in PRESETS.items()]

    return {"groups": groups, "presets": presets, "station": _station_panel(), "scale": _scale(),
            "sampling": sampling_panel(), "permissions": permissions_panel(), "plugins": plugin_states()}


def plugin_states():
    """Each loaded plugin as it is right now, keyed by its config name, for
    its section's heading: the enabled switch only says what happens at the
    next start, and /<name> on|off connects without saving it.
    {key: {running, devices, error, connection}}; connection = it reports
    devices (the toys), so the page says "connected" rather than "running"."""
    import plugins

    out = {}
    for name in plugins.names():
        plugin = plugins.get(name)
        if plugin is None:
            continue
        extra, more = {}, getattr(plugin.module, "live_state", None)
        try:
            running = bool(plugin.running())
            if callable(more):
                extra = more() or {}
        except Exception as e:
            running, extra = False, {"error": str(e)}
        out[plugin.config] = {"running": running, "devices": [str(d) for d in extra.get("devices") or []],
                              "error": str(extra.get("error") or ""), "connection": callable(more)}
    return out


def permissions_panel():
    """What she may do to this machine: config.PERMISSIONS, the table the
    tools pane's Permissions group shows too. [{label, value, choices, note}]"""
    out = []
    for label, _path, values, _note in config.PERMISSIONS:
        value = config.permission(label)
        out.append({"label": label, "value": value, "choices": list(values), "note": config.permission_note(label, value)})
    return out


def permission_save(label, value):
    """One permission from the page, saved and applied. (ok, message)."""
    try:
        saved = config.set_permission(str(label or ""), value)
    except ValueError as e:
        return False, str(e)
    except OSError as e:
        return False, f"couldn't write config.json: {e}"
    logbook.info("settings", "web: permission %s set to %s", label, saved)
    return True, f"{label}: {saved}"


def sampling_panel():
    """The per-model sampling table (generation.sampling), the model loaded
    now and which entry it uses. Nothing secret in it, so the page gets it all."""
    from llm import prompts

    try:
        from core import lmstudio

        model = lmstudio.model or ""
    except Exception:
        model = ""
    table = (config.GENERATION or {}).get("sampling")
    table = table if isinstance(table, dict) else {}
    return {"table": table, "model": model, "uses": prompts.matching(model, table),
            "fields": list(prompts.SAMPLING)}


def sampling_save(table):
    """Save the sampling table from the page: checked, written to config.json,
    and used from her next reply. Returns (ok, message)."""
    from llm import prompts

    clean, problems = prompts.clean_sampling(table)
    if problems:
        return False, "; ".join(problems[:3]) + (f" (and {len(problems) - 3} more)" if len(problems) > 3 else "")
    try:
        config.save_any("generation.sampling", clean)
    except (ValueError, OSError) as e:
        return False, f"couldn't write config.json: {e}"
    if isinstance(config.GENERATION, dict):
        config.GENERATION["sampling"] = clean            # the same block llm.prompts reads: live from now
    logbook.info("settings", "web: generation.sampling changed (%d models)", len(clean))
    return True, "saved, used from the next reply"


def _scale(fresh=False):
    """How much history she keeps and why (core/history.py explain())."""
    try:
        from core import history

        return history.explain(fresh)
    except Exception as e:
        return {"error": f"history sizing: {e}"}


def _context():
    """How full her last prompt was: the live view's context meter
    (llm/turns.py sends it each turn). {} before her first turn."""
    try:
        from web import livefeed

        ev = livefeed.last("context")
    except Exception:
        return {}
    return {k: ev[k] for k in ("used", "window", "at") if k in ev}


def _station_panel():
    try:
        from web import station

        return station.panel()
    except Exception as e:
        return {"error": f"relay stations: {e}"}


def _raw(value):
    """What the page sent -> the text config's checks expect."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return ", ".join(map(str, value))
    if value is None:
        return ""
    return str(value)


ASK_MODELS = "plugins.ask.models"
MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,99}$")


def _ask_providers():
    """[[key, label, shipped model]] for plugins.ask.models' boxes."""
    try:
        from plugins import ask

        return [[k, v["label"], v["model"]] for k, v in ask.PROVIDERS.items()]
    except Exception:
        return []


def _ask_models(value):
    """{provider: model you set, "" for the shipped one}."""
    value = value if isinstance(value, dict) else {}
    return {k: str(value.get(k) or "") for k, _label, _model in _ask_providers()}


def _ask_models_clean(value):
    """The page's boxes -> the block to save. Empty means the shipped model, so it's left out."""
    if not isinstance(value, dict):
        raise ValueError("models needs a model name for each provider")
    known = {k for k, _label, _model in _ask_providers()}
    clean = {}
    for k, v in value.items():
        v = str(v or "").strip()
        if k not in known:
            raise ValueError(f"no provider called {k!r}")
        if v and not MODEL_ID.match(v):
            raise ValueError(f"{v!r} doesn't look like a model name (letters, digits, . - _ : / @)")
        if v:
            clean[k] = v
    return clean


def change(path, value):
    """Save one setting and apply it. Returns (ok, message, entry or None)."""
    if not isinstance(path, str) or not path or len(path) > 120:
        return False, "no such setting", None
    if path not in _pane()._all_paths():
        return False, f"unknown setting {path!r}", None
    if path == ASK_MODELS:
        try:
            value = _ask_models_clean(value)
        except ValueError as e:
            return False, str(e), None

    try:
        saved, live = config.save_any(path, value if path == ASK_MODELS else _raw(value))
    except ValueError as e:
        return False, str(e), None
    except OSError as e:
        return False, f"couldn't write {config.file_of(path)}: {e}", None

    _pane()._after(path, saved)
    logbook.info("settings", "web: %s changed", path)
    return True, "saved" + ("" if live else ", applies after a restart"), entry(path)


def reset(path):
    if path not in _pane()._all_paths():
        return False, f"unknown setting {path!r}", None
    try:
        removed = config.reset_setting(path)
    except ValueError as e:
        return False, str(e), None                       # says which file and what's wrong with it
    except OSError as e:
        return False, f"couldn't write {config.file_of(path)}: {e}", None
    if path == "generation.sampling" and isinstance(config.GENERATION, dict):
        config.GENERATION.pop("sampling", None)          # no table: every model back to its server's, now
        return True, "cleared: every model gets its server's own settings", entry(path)
    return True, ("back to the default after a restart" if removed else "already the default"), entry(path)


def preset(name):
    from config import presets

    try:
        done = presets.apply(name)
    except KeyError:
        return False, f"no preset {name!r}", None
    except (ValueError, OSError) as e:
        return False, str(e), None

    for path, value, _live in done:
        _pane()._after(path, value)

    later = sum(1 for _p, _v, live in done if not live)
    label = presets.PRESETS[name]["label"]
    logbook.info("settings", "web: preset %s", name)
    return True, (f"{label}: {len(done)} settings changed"
                  + (f", {later} after a restart" if later else "")), None


# ---------------------------------------------------------------------------
# Who she is: agent/agent.json, as text
# ---------------------------------------------------------------------------
AGENT_MAX = 50_000                     # characters: the page's requests stop at 64 KB; hers is a few hundred
AGENT_BACKUPS = 20                     # the newest are kept in agent/backups/
_TEXT_KEYS = ("name", "personality", "tone")
_LIST_KEYS = ("traits", "rules")


def _stamp(path):
    try:
        return str(os.stat(path).st_mtime_ns)
    except OSError:
        return ""


def agent_text():
    """agent.json exactly as it is on disk, and a stamp of the version, so a
    save can tell when the file was changed by hand in the meantime."""
    path = config.AGENT_FILE
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        text = ""
    except OSError as e:
        return {"ok": False, "message": f"couldn't read agent.json: {e}", "text": "", "stamp": ""}
    return {"ok": True, "text": text, "stamp": _stamp(path), "file": os.path.relpath(path, config.BASE_DIR)}


def check_agent(text):
    """The parsed file, or ValueError saying what's wrong and where. Valid
    JSON isn't enough: a file without her personality would leave her
    blank, and a list of traits written as one string would be spelled
    out letter by letter in her prompt."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"line {e.lineno}, column {e.colno}: {e.msg}") from None
    if not isinstance(data, dict):
        raise ValueError("it should be one {...} block")
    personality = data.get("personality")
    if not isinstance(personality, str) or not personality.strip():
        raise ValueError('"personality" is missing or empty: the persona needs one')
    for key in _TEXT_KEYS:
        if key in data and not isinstance(data[key], str):
            raise ValueError(f'"{key}" should be text, in quotes')
    for key in _LIST_KEYS:
        if key in data and not (isinstance(data[key], list) and all(isinstance(x, str) for x in data[key])):
            raise ValueError(f'"{key}" should be a list of text: ["...", "..."]')
    for key, kind, word in (("user", dict, "a {...} block"), ("pronounce", dict, "a {...} block"),
                            ("people", list, "a list [...]"), ("user_preferences", dict, "a {...} block")):
        if key in data and not isinstance(data[key], kind):
            raise ValueError(f'"{key}" should be {word}')
    return data


def _backup(path):
    """The file as it was, into agent/backups/ (gitignored), under a name no
    other save takes even in the same second; only the newest few are kept."""
    import shutil

    folder = os.path.join(os.path.dirname(path), "backups")
    os.makedirs(folder, exist_ok=True)
    base = f"agent.{time.strftime('%Y%m%d-%H%M%S')}"
    dest, n = os.path.join(folder, base + ".json"), 1
    while os.path.exists(dest):
        n += 1
        dest = os.path.join(folder, f"{base}-{n}.json")
    shutil.copy2(path, dest)
    mine = sorted((f for f in os.listdir(folder) if f.startswith("agent.") and f.endswith(".json")),
                  key=lambda f: os.path.getmtime(os.path.join(folder, f)))
    for old in mine[:-AGENT_BACKUPS]:
        try:
            os.remove(os.path.join(folder, old))
        except OSError:
            pass


def agent_save(text, stamp=""):
    """Check, back up, save and apply. Returns (ok, message)."""
    if not isinstance(text, str):
        return False, "nothing to save"
    if len(text) > AGENT_MAX:
        return False, "that's far too long for agent.json"
    try:
        data = check_agent(text)
    except ValueError as e:
        return False, f"not saved - {e}"

    path = config.AGENT_FILE
    if stamp and _stamp(path) and stamp != _stamp(path):
        return False, "agent.json was changed outside this page since you opened it - Reload to see it first"

    try:
        mode = None
        if os.path.exists(path):
            mode = os.stat(path).st_mode & 0o777
            _backup(path)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write(text if text.endswith("\n") else text + "\n")
        if mode is not None:
            os.chmod(path + ".tmp", mode)         # a file you made private stays private
        os.replace(path + ".tmp", path)
    except OSError as e:
        return False, f"couldn't save agent.json: {e}"

    config.apply_agent(data)
    logbook.info("settings", "web: agent.json saved (old one in agent/backups/)")
    return True, f"saved - {config.AGENT_NAME} uses it from the next turn"


# ---------------------------------------------------------------------------
# The page (livefeed.add_page)
# ---------------------------------------------------------------------------
def handle(method, sub, body, key=None):
    """(status, content type, body) for /settings/<sub>."""
    sub = sub or "/"

    if method == "GET" and sub == "/":
        return 200, "text/html; charset=utf-8", PAGE.replace("__KEY__", KEY)

    if method == "GET" and sub == "/api":
        return 200, "application/json", json.dumps(listing())

    if method == "GET" and sub == "/api/scale":
        return 200, "application/json", json.dumps(_scale(fresh=True))

    if method == "GET" and sub == "/api/context":
        return 200, "application/json", json.dumps(_context())

    if method == "GET" and sub == "/api/plugins":
        return 200, "application/json", json.dumps(plugin_states())

    if method == "GET" and sub == "/api/agent":
        return 200, "application/json", json.dumps(agent_text())

    if method == "POST" and sub == "/api":
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict) or not secrets.compare_digest(str(data.get("key", "")), KEY):
            return 403, "application/json", json.dumps({"ok": False, "message": "this page is out of date - reload it"})

        action = data.get("action")
        if action == "set":
            ok, message, item = change(data.get("path"), data.get("value"))
        elif action == "reset":
            ok, message, item = reset(data.get("path"))
        elif action == "preset":
            ok, message, item = preset(str(data.get("name", "")))
        elif action == "browse":
            return 200, "application/json", json.dumps(browse(str(data.get("setting", "")), data.get("at")))
        elif action == "permission":
            ok, message = permission_save(data.get("label"), data.get("value"))
            return (200 if ok else 400), "application/json", json.dumps(
                {"ok": ok, "message": message, "permissions": permissions_panel()})
        elif action == "sampling_save":
            ok, message = sampling_save(data.get("table"))
            return (200 if ok else 400), "application/json", json.dumps(
                {"ok": ok, "message": message, "sampling": sampling_panel()})
        elif action in ("station_pair", "station_forget"):
            return 200, "application/json", json.dumps(_station_action(action, data))
        elif action == "agent_save":
            ok, message = agent_save(data.get("text"), str(data.get("stamp") or ""))
            out = {"ok": ok, "message": message}
            if ok:
                out.update(agent_text())
                out["message"] = message
            return (200 if ok else 400), "application/json", json.dumps(out)
        else:
            ok, message, item = False, "unknown action", None

        return (200 if ok else 400), "application/json", json.dumps({"ok": ok, "message": message, "entry": item})

    return 404, "text/plain; charset=utf-8", "not found"


def _station_action(action, data):
    """Pair a phone or tablet (a one-time code and its QR), or unpair one."""
    from web import station

    if action == "station_forget":
        ok = station.forget(str(data.get("device", "")))
        return {"ok": ok, "message": "unpaired" if ok else "no such device", "station": station.panel()}
    if not station.running():
        return {"ok": False, "message": "switch relay stations on first" if not getattr(config, "STATION_ENABLED", False)
                else (station.panel().get("error") or "the stations aren't running")}
    code, url = station.new_pairing(data.get("name") or "station")
    return {"ok": True, "message": f"scan it within {station.PAIR_MINUTES} minutes", "url": url,
            "qr": station.qr_svg(url), "station": station.panel()}


def register():
    from web import livefeed

    livefeed.add_page(NAME, "settings", lambda method, sub, body: handle(method, sub, body))


def url():
    from web import livefeed

    return livefeed.url() + "/settings/"


def _web_page(name):
    """A page's HTML from web/ (kept out of the code so each side reads as what it is)."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), encoding="utf-8") as f:
        return f.read()


PAGE = _web_page("settings.html")   # the page itself: web/settings.html
