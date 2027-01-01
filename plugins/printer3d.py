"""3D printers - what's printing, and word when a print finishes or fails.

    /printer3d on     starts watching, and her printer3d_status tool appears
    /printer3d off    stops
    /printer3d        every printer she watches, as it is now

It talks to the software that runs the printer, over the network:

    Klipper      through Moonraker (Mainsail, Fluidd): Voron, Sovol, Qidi,
                 Elegoo Neptune 4, rooted or newer Creality K1s, most DIY
                 printers. Usually no key needed from the home network
    OctoPrint    the add-on (OctoPi) that runs almost any USB printer:
                 needs an API key (OctoPrint's settings, API)
    PrusaLink    built into the MK4, MK3.9, MINI, XL and CORE One, and on a
                 Pi for the MK3: an API key (PrusaLink's settings) or its
                 username and password (on the printer's screen)

Bambu Lab, stock Creality and Elegoo Centauri printers speak their own
protocols and aren't covered.

    "printer3d": {
        "enabled": false,
        "printers": {},  # empty: Klipper printers looked for on the network map
        "every": 30      # seconds between looks
    }

printers, by the name she'll use for each:
    "voron": "http://192.168.0.40"
    "ender": {"url": "http://octopi.local", "key": "the OctoPrint API key"}
    "mk4":   {"url": "http://192.168.0.41", "key": "the PrusaLink API key"}
    "mk3":   {"url": "http://192.168.0.42", "user": "maker", "password": "..."}
    any of them: "camera": "http://192.168.0.43/snapshot.jpg", for a camera
    the printer's software doesn't know about

What she does with it:
    - a print finishing, failing, pausing, needing attention, or the printer
      going quiet mid-print: said in the chat and to Discord's owners, with a
      picture from its camera where there is one (the latest kept in
      printer3d/ in her folder), and spoken; a cancelled print is said, not
      spoken
    - while something prints, a line in her situation
    - printer3d_status: state, how far along, time left, temperatures, and
      (look) a picture from the camera for her to see

She only watches: she never starts, pauses or stops a print.
"""
import concurrent.futures as futures
import json
import os
import re
import socket
import threading
import time
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

import requests

import config
from core import logbook

NAME = "printer3d"
SUMMARY = "watch 3D printers (Klipper, OctoPrint, PrusaLink): time left, and word when a print finishes or fails"
TITLE = "3D printers"

TIMEOUT = 5
LOST_AFTER = 3                      # looks in a row that fail before "lost touch" is said
MAX_JSON = 2 * 1024 * 1024
MAX_PICTURE = 8 * 1024 * 1024
ACTIVE = {"printing", "paused", "attention"}
SPOKEN = {"done", "failed", "paused", "attention", "lost"}
PICTURED = {"done", "failed", "paused", "attention"}
MOONRAKER_PORT = 7125
FIND_AGAIN = 600                    # seconds between looks for Klipper printers switched on since (no printers set)
MAX_REMEMBERED = 200                # slicer estimates and file names kept before starting over

_running = False
_stop = threading.Event()
_thread = None
_lock = threading.Lock()
_looking = threading.Lock()         # one look at a time: the watcher and a status call would both say a change
_printers = []                      # [printer dict], see _printer
_state = {}                         # printer name -> its last reading
_misses = {}                        # printer name -> looks in a row it didn't answer
_estimates = {}                     # (printer name, file) -> the slicer's estimate in seconds, or None
_lost = set()                       # printers said to have gone quiet mid-print


class Cant(Exception):
    """A printer that didn't answer, in words she can pass on."""


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def settings():
    s = config.plugin_settings(NAME)
    raw = s.get("printers") or {}
    printers = []
    if isinstance(raw, dict):
        for name, entry in raw.items():
            p = _printer(name, entry)
            if p:
                printers.append(p)
            else:
                logbook.warn(NAME, "plugins.printer3d.printers: couldn't read %r", name)
    return {"printers": printers, "every": _every(s)}


def _every(s=None):
    s = config.plugin_settings(NAME) if s is None else s
    try:
        return max(10.0, float(s.get("every") or 30))
    except (TypeError, ValueError):
        return 30.0


def _unique(printers):
    """Two printers with one name (MainsailOS's default hostname, say) get their address added."""
    seen = {}
    for p in printers:
        seen[p["name"]] = seen.get(p["name"], 0) + 1
    for p in printers:
        if seen[p["name"]] > 1:
            p["name"] = f"{p['name']} ({urlsplit(p['url']).hostname})"
    return printers


def _base(url):
    url = str(url or "").strip().rstrip("/")
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    return url


def _printer(name, entry):
    """{name, url, kind, key, user, password, camera} from one printers entry, or None."""
    if isinstance(entry, str):
        entry = {"url": entry}
    if not isinstance(entry, dict):
        return None
    url = _base(entry.get("url"))
    if not url or not urlsplit(url).hostname:
        return None
    kind = str(entry.get("kind") or "").strip().lower()
    if kind not in ("", "moonraker", "klipper", "octoprint", "prusalink"):
        return None
    return {"name": str(name).strip() or urlsplit(url).hostname,
            "url": url, "kind": "moonraker" if kind == "klipper" else kind,
            "key": str(entry.get("key") or "").strip(),
            "user": str(entry.get("user") or "").strip(),
            "password": str(entry.get("password") or ""),
            "camera": str(entry.get("camera") or "").strip()}


# ---------------------------------------------------------------------------
# Asking
# ---------------------------------------------------------------------------
_auth = {}                          # (host, user, password) -> its digest auth, which keeps the nonce between asks


def _ask(p, url):
    """One GET, following up to 3 redirects by hand: requests keeps a custom header
    like X-Api-Key on a redirect to another machine, and the key must never go there."""
    for _ in range(4):
        host = urlsplit(url).hostname
        own = host == urlsplit(p["url"]).hostname       # a camera elsewhere never gets the printer's key
        headers = {"User-Agent": "Luna"}
        if p["key"] and own:
            headers["X-Api-Key"] = p["key"]
        auth = None
        if p["user"] and p["password"] and own:
            auth = _auth.setdefault((host, p["user"], p["password"]),
                                    requests.auth.HTTPDigestAuth(p["user"], p["password"]))
        try:
            r = requests.get(url, headers=headers, auth=auth, timeout=TIMEOUT, stream=True, allow_redirects=False)
        except requests.RequestException as e:
            raise Cant(f"not answering at {urlsplit(url).netloc} ({_short(e)})") from e
        if not (r.is_redirect and r.headers.get("location")):
            return r, url
        r.close()
        url = urljoin(url, r.headers["location"])
    raise Cant(f"redirected too many times at {urlsplit(url).netloc}")


def _get(p, path, picture=False, base=None):
    """The JSON (or, picture, the bytes) at path on the printer."""
    r, url = _ask(p, path if "://" in path else (base or p["url"]) + path)
    with r:
        if r.status_code in (401, 403):
            if p["key"] or p["user"]:
                raise Cant(f"refused the {'API key' if p['key'] else 'username and password'} at {urlsplit(url).netloc}")
            raise Cant(f"wants an API key at {urlsplit(url).netloc} (plugins.printer3d.printers: \"key\", "
                       "or for PrusaLink \"user\" and \"password\")")
        if r.status_code != 200:
            raise Cant(f"answered {r.status_code} for {urlsplit(url).path}")
        limit = MAX_PICTURE if picture else MAX_JSON
        data = b""
        for part in r.iter_content(65536):
            data += part
            if len(data) > limit:
                raise Cant(f"sent more than {limit // 1048576} MB for {urlsplit(url).path}")
    if picture:
        return data
    try:
        return json.loads(data.decode("utf-8", "replace"))
    except ValueError as e:
        raise Cant(f"didn't answer in JSON at {urlsplit(url).path}") from e


def _short(e):
    text = str(e)
    if "CERTIFICATE_VERIFY_FAILED" in text:
        return "its HTTPS certificate isn't trusted: use its http:// address"
    for plain in ("timed out", "Connection refused", "Name or service not known", "No route to host"):
        if plain.lower() in text.lower():
            return plain.lower()
    return text[:80]


def _with_port(url, port):
    parts = urlsplit(url)
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    return urlunsplit((parts.scheme, f"{host}:{port}", parts.path, "", ""))


def detect(p):
    """Which software it runs: ("moonraker" | "octoprint" | "prusalink", base url).
    Asked rather than guessed, so a wrong guess can't read another's answers."""
    tried = []
    bases = [p["url"]]
    if urlsplit(p["url"]).port is None:
        bases.append(_with_port(p["url"], MOONRAKER_PORT))    # Moonraker itself, when no web page passes it on
    for base in bases:
        try:
            info = _get(p, "/server/info", base=base)
            if isinstance(info, dict) and "result" in info:
                return "moonraker", base
        except Cant as e:
            tried.append(str(e))
    try:
        version = _get(p, "/api/version")
        text = str(version.get("text") or version.get("server") or "") if isinstance(version, dict) else ""
        if "moonraker" in text.lower():                   # Moonraker's OctoPrint stand-in
            return "moonraker", p["url"]
        if "prusa" in text.lower() or (isinstance(version, dict) and "nozzle_diameter" in version):
            return "prusalink", p["url"]
        if "octoprint" in text.lower() or (isinstance(version, dict) and "api" in version):
            return "octoprint", p["url"]
    except Cant as e:
        tried.append(str(e))
    wanted = next((t for t in tried if "key" in t or "refused the" in t), "")
    raise Cant(wanted or f"isn't Klipper, OctoPrint or PrusaLink, or isn't answering ({tried[-1] if tried else p['url']})")


def _kind(p):
    if not p["kind"]:
        p["kind"], p["url"] = detect(p)
    return p["kind"]


def _name_of(file):
    """parts/benchy_0.2mm_PLA.gcode -> benchy 0.2mm PLA: the path and G-code ending off, and
    underscores as spaces, since it's read aloud."""
    file = str(file or "").replace("\\", "/").rsplit("/", 1)[-1]
    return re.sub(r"\.(gcode|gco|g|bgcode)$", "", file, flags=re.I).replace("_", " ").strip()


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _reading(state, file="", progress=None, left=None, elapsed=None, nozzle=None, bed=None, message=""):
    return {"state": state, "file": _name_of(file), "progress": progress, "left": left,
            "elapsed": elapsed, "nozzle": nozzle, "bed": bed, "message": str(message or "").strip()}


def _temps(obj, now, target):
    if not isinstance(obj, dict):
        return None
    t = _num(obj.get(now))
    return (t, _num(obj.get(target)) or 0.0) if t is not None else None


_KLIPPER = {"standby": "idle", "printing": "printing", "paused": "paused", "complete": "done",
            "cancelled": "cancelled", "error": "failed"}


def read_moonraker(p):
    try:
        got = _get(p, "/printer/objects/query?webhooks&print_stats&virtual_sdcard&display_status&extruder&heater_bed")
    except Cant as e:
        if "answered 503" in str(e) or "answered 400" in str(e):
            return _reading("off", message="Klipper isn't connected to Moonraker")
        raise
    s = ((got or {}).get("result") or {}).get("status") or {}
    hooks = s.get("webhooks") or {}
    stats = s.get("print_stats") or {}
    if hooks.get("state") in ("shutdown", "error"):
        state, message = "failed", hooks.get("state_message") or f"Klipper {hooks.get('state')}"
    elif hooks.get("state") == "startup":               # a restart mid-print ends the print
        state, message = "off", "Klipper is restarting"
    else:
        state, message = _KLIPPER.get(stats.get("state"), "idle"), stats.get("message") or ""
    frac = _num((s.get("display_status") or {}).get("progress"))
    if not frac:
        frac = _num((s.get("virtual_sdcard") or {}).get("progress"))
    file = stats.get("filename") or ""
    done_for = _num(stats.get("print_duration")) or 0.0
    left = None
    if state in ACTIVE and file:
        left = _moonraker_left(p, file, frac, done_for)
    return _reading(state, file, round(frac * 100, 1) if frac is not None else None, left, done_for or None,
                    _temps(s.get("extruder"), "temperature", "target"),
                    _temps(s.get("heater_bed"), "temperature", "target"), message)


def _moonraker_left(p, file, frac, done_for):
    """Seconds left: from how far through the file it is once that's settled (the way
    Mainsail does it), before then from the slicer's own estimate."""
    key = (p["name"], file)
    if len(_estimates) > MAX_REMEMBERED:
        _estimates.clear()
    if key not in _estimates:
        try:
            meta = _get(p, "/server/files/metadata?filename=" + quote(file))
            _estimates[key] = _num(((meta or {}).get("result") or {}).get("estimated_time"))
        except Cant:
            _estimates[key] = None
    slicer = _estimates[key]
    if frac and frac >= 0.1 and done_for > 0:
        return max(0.0, done_for / frac - done_for)
    if slicer:
        return max(0.0, slicer - done_for)
    if frac and done_for > 0:
        return max(0.0, done_for / frac - done_for)
    return None


def read_octoprint(p, full=False):
    job = _get(p, "/api/job")
    text = str(job.get("state") or "")
    low = text.lower()
    if low.startswith(("printing", "finishing", "starting", "resuming")):
        state = "printing"
    elif low.startswith(("transferring", "sending")):    # a file copied to its SD card: not a print
        state = "busy"
    elif low.startswith(("paused", "pausing")):
        state = "paused"
    elif low.startswith("cancelling"):
        state = "cancelled"
    elif low.startswith("error") or "after error" in low:
        state = "failed"
    elif low.startswith(("operational", "ready")):
        state = "idle"
    else:                                            # offline, closed, connecting, detecting
        state = "off"
    progress = job.get("progress") or {}
    info = job.get("job") or {}
    file = (info.get("file") or {}).get("display") or (info.get("file") or {}).get("name") or ""
    nozzle = bed = None
    if full and state not in ("off", "failed"):
        try:
            temps = (_get(p, "/api/printer?exclude=sd,state") or {}).get("temperature") or {}
            nozzle = _temps(temps.get("tool0"), "actual", "target")
            bed = _temps(temps.get("bed"), "actual", "target")
        except Cant:
            pass
    return _reading(state, file, _num(progress.get("completion")), _num(progress.get("printTimeLeft")),
                    _num(progress.get("printTime")), nozzle, bed,
                    text if state in ("failed", "off") else job.get("error") or "")


_PRUSA = {"IDLE": "idle", "READY": "idle", "BUSY": "busy", "PRINTING": "printing", "PAUSED": "paused",
          "FINISHED": "done", "STOPPED": "cancelled", "ERROR": "failed", "ATTENTION": "attention"}


def read_prusalink(p):
    got = _get(p, "/api/v1/status")
    printer = got.get("printer") or {}
    job = got.get("job") or {}
    state = _PRUSA.get(str(printer.get("state") or "").upper(), "idle")
    file = ""
    if job.get("id") is not None:
        key = (p["name"], "job", job.get("id"))
        if len(_estimates) > MAX_REMEMBERED:
            _estimates.clear()
        if key not in _estimates:
            try:
                f = (_get(p, "/api/v1/job") or {}).get("file") or {}
                _estimates[key] = f.get("display_name") or f.get("name") or ""
            except Cant:
                _estimates[key] = ""
        file = _estimates[key]
    status = printer.get("status_printer") or {}
    return _reading(state, file, _num(job.get("progress")), _num(job.get("time_remaining")),
                    _num(job.get("time_printing")),
                    _temps(printer, "temp_nozzle", "target_nozzle"), _temps(printer, "temp_bed", "target_bed"),
                    status.get("message") if isinstance(status, dict) else "")


def read(p, full=False):
    kind = _kind(p)
    if kind == "moonraker":
        return read_moonraker(p)
    if kind == "octoprint":
        return read_octoprint(p, full)
    return read_prusalink(p)


# ---------------------------------------------------------------------------
# The camera
# ---------------------------------------------------------------------------
def _local_to_printer(url, p):
    """A camera address the printer's software uses for itself (localhost:8080) is
    the printer's own machine from here."""
    parts = urlsplit(url)
    if parts.hostname in ("localhost", "127.0.0.1", "::1"):
        host = urlsplit(p["url"]).hostname
        host = f"[{host}]" if ":" in host else host
        netloc = host + (f":{parts.port}" if parts.port else "")
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, ""))
    return url


def _join(url, p):
    if not url:
        return ""
    if "://" not in url:
        parts = urlsplit(p["url"])
        netloc = parts.netloc
        if parts.port == MOONRAKER_PORT:             # talking to Moonraker itself: the camera is on the web page's port
            netloc = netloc.rsplit(":", 1)[0]
        url = urlunsplit((parts.scheme, netloc, "", "", "")) + "/" + url.lstrip("/")
    return _local_to_printer(url, p)


def camera_url(p):
    """Where its snapshot comes from, "" when it has no camera it knows of."""
    if p["camera"]:
        return p["camera"]
    if "snapshot" in p:
        return p["snapshot"]
    url = ""
    try:
        kind = _kind(p)
        if kind == "moonraker":
            cams = ((_get(p, "/server/webcams/list") or {}).get("result") or {}).get("webcams") or []
            cam = next((c for c in cams if c.get("enabled", True) and c.get("snapshot_url")), None)
            url = _join(cam["snapshot_url"], p) if cam else ""
        elif kind == "octoprint":
            s = _get(p, "/api/settings") or {}
            web = s.get("webcam") or {}
            classic = (s.get("plugins") or {}).get("classicwebcam") or {}
            url = _join(web.get("snapshotUrl") or web.get("snapshot") or classic.get("snapshot") or "", p)
        else:
            url = p["url"] + "/api/v1/cameras/snap"
    except (Cant, KeyError, AttributeError):
        return ""
    p["snapshot"] = url
    return url


def snapshot(p):
    """(bytes, "jpg" | "png") from its camera, or (None, why)."""
    url = camera_url(p)
    if not url:
        return None, "it has no camera set up"
    try:
        data = _get(p, url, picture=True)
    except Cant as e:
        if url.endswith("/api/v1/cameras/snap") and ("answered 404" in str(e) or "answered 204" in str(e)):
            return None, "it has no camera set up"           # PrusaLink with no camera linked
        return None, f"its camera {e}"
    if data[:3] == b"\xff\xd8\xff":
        return data, "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return data, "png"
    return None, "its camera didn't send a picture"


def _keep(p, data, ext):
    """The latest picture from each printer, in her folder: where the chat can point."""
    folder = os.path.join(config.AGENT_DIR, "printer3d")
    os.makedirs(folder, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", p["name"]).strip("_") or "printer"
    path = os.path.join(folder, f"{safe}.{ext}")
    with open(path, "wb") as f:
        f.write(data)
    return path


# ---------------------------------------------------------------------------
# What changed, in words
# ---------------------------------------------------------------------------
def _pct(n):
    return f"{n:.0f}%" if n is not None else "an unknown point"


def _took(seconds):
    if seconds is None:
        return ""
    minutes = int(round(seconds / 60))
    if minutes < 1:
        return "under a minute"
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60:02d} min"


def _file(r):
    return r["file"] or "its print"


def changes(name, old, new):
    """[(event, text)] between two readings of one printer."""
    if not old:
        return []
    o, n = old["state"], new["state"]
    file = _file(new) if new["file"] else _file(old)
    if o not in ACTIVE:
        return []
    if n == "done" or (n == "idle" and (new["progress"] or old["progress"] or 0) >= 99.5):
        took = _took(new["elapsed"] or old["elapsed"])
        return [("done", f"{name} finished printing {file}" + (f", after {took}." if took else "."))]
    if n in ("cancelled", "idle"):
        return [("cancelled", f"{name}'s print of {file} was stopped at {_pct(old['progress'])}.")]
    if n in ("failed", "off"):
        why = new["message"] or ("the printer stopped answering" if n == "off" else "")
        return [("failed", f"{name} stopped printing {file} with an error at {_pct(old['progress'])}"
                           + (f": {why}" if why else "") + ".")]
    if n == "paused" and o != "paused":
        return [("paused", f"{name} paused {file} at {_pct(new['progress'] or old['progress'])}"
                           + (f": {new['message']}" if new["message"] else "") + ".")]
    if n == "attention" and o != "attention":
        return [("attention", f"{name} needs attention, {file} at {_pct(new['progress'] or old['progress'])}"
                              + (f": {new['message']}" if new["message"] else "") + ".")]
    return []


def _tell(what, text, p=None):
    picture = None
    text_chat = text
    if p is not None and what in PICTURED:
        data, ext = snapshot(p)
        if data:
            try:
                path = _keep(p, data, ext)
                picture = (data, os.path.basename(path))
                text_chat = f"{text} (picture: {path})"
            except OSError as e:
                logbook.warn(NAME, "couldn't keep %s's picture: %s", p["name"], e)
    logbook.info(NAME, text)
    try:
        import ui
        ui.add_message("system", text_chat)
    except Exception:
        pass
    try:
        from plugins import discord
        discord.tell_owners(text, file=picture)
    except Exception:
        pass
    if what in SPOKEN:
        try:
            from voice.speech import speak
            speak(text)
        except Exception:
            pass


def look(tell=True, full=False, which=None):
    """{name: reading, or the reason it couldn't be read}, saying what changed.
    which: only these printers (a status call about one)."""
    which = list(_printers if which is None else which)
    if not which:
        return {}
    with _looking:
        got, said = _look(tell, full, which)
    for what, text, p in said:
        _tell(what, text, p)
    return got


def _look(tell, full, which):
    with futures.ThreadPoolExecutor(max_workers=min(8, len(which))) as pool:
        got = dict(zip([p["name"] for p in which], pool.map(lambda p: _try(p, full), which)))
    said = []
    for p in which:
        name, now = p["name"], got[p["name"]]
        with _lock:
            old = _state.get(name)
            if not isinstance(now, str) and now["state"] == "busy" and old and old["state"] in ACTIVE:
                now = got[name] = dict(now, state=old["state"])    # PrusaLink busy for a moment mid-print: still that print
            if isinstance(now, str):
                _misses[name] = _misses.get(name, 0) + 1
                lost = _misses[name] == LOST_AFTER and old and old["state"] in ACTIVE
                if lost:
                    _lost.add(name)
            else:
                back = name in _lost                 # only after "lost touch" was said: not every morning it's switched on
                _lost.discard(name)
                _misses[name] = 0
                _state[name] = now
        if isinstance(now, str):
            if tell and lost:
                said.append(("lost", f"Lost touch with {name} while it was printing {_file(old)} "
                                     f"({_pct(old['progress'])}): {now}.", None))
            continue
        if tell and back:
            said.append(("found", f"Back in touch with {name}: {describe(name, now)}", None))
        if tell:
            said += [(what, text, p) for what, text in changes(name, old, now)]
    return got, said


def _try(p, full):
    try:
        return read(p, full)
    except Cant as e:
        return str(e)
    except Exception as e:                           # a printer answering nonsense can't stop the others
        logbook.warn(NAME, "reading %s failed: %s", p["name"], e)
        return f"answered something unexpected ({e.__class__.__name__})"


def describe(name, r, with_temps=True):
    state = {"idle": "idle", "busy": "busy", "off": "not connected", "done": "finished",
             "cancelled": "stopped", "failed": "in error"}.get(r["state"], r["state"])
    if r["state"] in ACTIVE:
        text = f"{name}: {state} {_file(r)}, {_pct(r['progress'])}"
        if r["left"] is not None and r["state"] == "printing":
            left = _took(r["left"])
            text += f", {left} left" if left == "under a minute" else f", about {left} left"
        if r["elapsed"]:
            text += f" ({_took(r['elapsed'])} in)"
    elif r["state"] in ("done", "cancelled") and r["file"]:
        text = f"{name}: {state} ({r['file']})"
    else:
        text = f"{name}: {state}"
    if r["message"] and r["state"] in ("failed", "off", "attention", "paused"):
        text += f" - {r['message']}"
    temps = []
    for label, t in ((("nozzle", r["nozzle"]), ("bed", r["bed"])) if with_temps else ()):
        if t:
            temps.append(f"{label} {t[0]:.0f}°C" + (f" of {t[1]:.0f}" if t[1] else ""))
    if temps:
        text += "; " + ", ".join(temps)
    return text + "."


def _status(printer="", look=False):
    if not _printers:
        return ("No 3D printer is set up, and none running Klipper was found on the network. "
                "Tell the user: plugins.printer3d.printers takes each printer's address.")
    want = " ".join(str(printer or "").lower().split())
    chosen = [p for p in _printers if not want or want in p["name"].lower()]
    if not chosen:
        return f"No printer called {printer!r}. Printers: {', '.join(p['name'] for p in _printers)}."
    got = _fresh(chosen)
    lines = [describe(p["name"], got[p["name"]]) if not isinstance(got[p["name"]], str)
             else f"{p['name']}: couldn't be read - {got[p['name']]}." for p in chosen]
    if look:
        lines.append(_show(chosen))
    return "\n".join(lines)


def _fresh(chosen):
    """A fresh reading of just these, with temperatures, through the same watch
    (so a change seen here is said once, not again by the watcher)."""
    return look(tell=True, full=True, which=chosen)


def _show(chosen):
    from senses import vision

    if vision._model_is_blind():
        return "(No picture: this model can't see images.)"
    with _lock:
        p = next((p for p in chosen if (_state.get(p["name"]) or {}).get("state") in ACTIVE), chosen[0])
    data, ext = snapshot(p)
    if data is None:
        return f"(No picture from {p['name']}: {ext}.)"
    import base64

    mime = "image/png" if ext == "png" else "image/jpeg"
    vision.stash(f"data:{mime};base64," + base64.b64encode(data).decode(), f"the picture from {p['name']}'s camera")
    return (f"A picture from {p['name']}'s camera is attached to the next message. "
            "Describe what you actually see; if it's dark or blurry, say so.")


def prompt_line(private=True):
    """While something prints, so she knows mid-conversation. Nothing otherwise."""
    with _lock:
        busy = [(name, r) for name, r in _state.items() if r["state"] in ACTIVE]
    if not busy:
        return ""
    return "3D printing: " + " ".join(describe(name, r, with_temps=False) for name, r in busy) + "\n"


# ---------------------------------------------------------------------------
# Finding Klipper printers
# ---------------------------------------------------------------------------
def discover():
    """Moonraker answering on the network map's machines. Only Klipper can be found:
    OctoPrint and PrusaLink need a key before they say anything."""
    hosts = []
    try:
        from senses import netmap
        rows, _ = netmap.devices()
        hosts = [r["ip"] for r in rows if r.get("ip")][:96]
    except Exception:
        pass

    def check(host):
        try:
            with socket.create_connection((host, MOONRAKER_PORT), timeout=0.5):
                pass
        except OSError:
            return None
        p = _printer(host, f"http://{host}:{MOONRAKER_PORT}")
        p["kind"] = "moonraker"
        try:
            info = _get(p, "/printer/info")
            p["name"] = str(((info or {}).get("result") or {}).get("hostname") or host)
            return p
        except Cant:
            return None

    with futures.ThreadPoolExecutor(max_workers=32) as pool:
        return [p for p in pool.map(check, dict.fromkeys(hosts)) if p]


def _printers_now():
    wanted = settings()["printers"]
    return _unique(wanted if wanted else discover())


def _find_more():
    """Klipper printers switched on since the last look, added to the watch."""
    global _printers
    known = {urlsplit(p["url"]).hostname for p in _printers}
    new = [p for p in discover() if urlsplit(p["url"]).hostname not in known]
    if new:
        _printers = _unique(_printers + new)
        logbook.info(NAME, "found %s", ", ".join(p["name"] for p in new))


def _loop():
    next_find = time.time() + FIND_AGAIN
    while not _stop.is_set():
        try:
            if time.time() >= next_find and not settings()["printers"]:
                next_find = time.time() + FIND_AGAIN
                _find_more()
            look()
        except Exception:
            logbook.exception(NAME, "looking at the 3D printers failed")
        _stop.wait(_every())


def _register_tools():
    import tools

    tools.register_external(
        "printer3d_status",
        "The user's 3D printers: what's printing, how far along, time left and temperatures. "
        "look: true also shows you a picture from the printer's camera, for \"how's the print looking?\".",
        {"printer": {"type": "string", "description": "Which printer, by name. Leave it out for all of them."},
         "look": {"type": "boolean", "description": "Also see a picture from its camera."}},
        run=_status, group="3D printer",
        available=running, why=lambda: "3D printer watching is off - /printer3d on",
    )


# ---------------------------------------------------------------------------
# Plugin interface
# ---------------------------------------------------------------------------
def available():
    return True


def why_unavailable():
    return ""


def running():
    return _running


def start(model=None):
    global _running, _thread, _printers
    with _lock:
        _state.clear()
        _misses.clear()
        _estimates.clear()
        _lost.clear()
    _printers = _printers_now()
    got = look(tell=False) if _printers else {}
    _stop.clear()
    _running = True
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, daemon=True, name="printer3d-watch")
        _thread.start()
    if not _printers:
        return True, ("3D printer watching is on, but no printer was found yet: Klipper printers switched on later "
                      "are found within 10 minutes. OctoPrint and PrusaLink need plugins.printer3d.printers")
    found = "" if settings()["printers"] else " (found on the network: set plugins.printer3d.printers to keep it fixed)"
    parts = [f"{name} ({p['kind'] or '?'})" if not isinstance(got.get(name), str) else f"{name}: {got[name]}"
             for p in _printers for name in [p["name"]]]
    return True, f"watching {', '.join(parts)}{found}"


def stop():
    global _running
    _running = False
    _stop.set()
    return True, "3D printer watching is off"


def status():
    lines = [f"printer3d: {'on' if _running else 'off'}"]
    with _lock:
        readings = dict(_state)
        misses = dict(_misses)
    for p in _printers:
        r = readings.get(p["name"])
        if misses.get(p["name"], 0) >= LOST_AFTER or r is None:
            lines.append(f"  {p['name']}: not answering ({p['url']})")
        else:
            lines.append(f"  {describe(p['name'], r)} [{p['kind']}]")
    if len(lines) == 1:
        lines.append("  nothing watched: no printer set up or found (plugins.printer3d.printers)")
    return "\n".join(lines)


_register_tools()
