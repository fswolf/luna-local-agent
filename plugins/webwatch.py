"""Website watch - uptime, the right answer, and the certificate, said as they change.

    /webwatch on      starts watching, and her webwatch_status tool appears
    /webwatch off     stops
    /webwatch         every site she watches, as it is now

Watches a small list of URLs on a timer and says when one stops answering
the way it should, when it comes back, when its certificate is about to
run out, and when an answer keeps arriving slowly. Nothing here writes to
or logs into anything: each look is one GET request, the same as a browser,
plus a read of the certificate.

Targets live outside the repo, in ~/.config/luna/webwatch.json:

    {"targets": [
        {"name": "client-store", "url": "https://store.example.com/", "expect": 200},
        {"name": "client-api", "url": "https://api.example.com/health", "expect": 200,
         "contains": "ok"},
        {"name": "client-home", "url": "https://www.example.com/", "expect": 200,
         "not_contains": "error", "max_ms": 3000}
    ]}

Each target:
    name          what she calls it, unique
    url           http(s) to GET
    expect        the HTTP status it should answer; 200 when left out
    contains      text the answer must contain; left out, not checked
    not_contains  text the answer must not contain; left out, not checked
    max_ms        slowest acceptable answer; two slow looks in a row are said

In config.json under plugins.webwatch:
    every       seconds between looks, 3600 by default
    fail_after  failed looks in a row before a site is said "down", 2 by default
    retry       seconds to look again after one failure, before "down", 60 by default
    cert_days   warn this many days before a certificate runs out, 14 by default
    timeout     seconds for one GET, 10 by default

A site is "down" only after fail_after failed looks in a row; one blip says
nothing. Down and back up are spoken; slow, certificate and the rest are
said in the chat and to Discord's owners. While a site is down there is a
line in the situation, so she knows mid-conversation. The certificate is
read without verifying it, so an expired or self-signed certificate is
still named; the GET itself stays verified.
"""
import json
import os
import socket
import ssl
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import requests

import config
from core import logbook

NAME = "webwatch"
SUMMARY = "watch websites: down, back up, wrong answer, slow, or a certificate about to run out"
TITLE = "Web watch"

TARGETS_FILE = config.user_file("webwatch.json")
UA = "Mozilla/5.0 (webwatch)"
SPOKEN = {"down", "back"}

_running = False
_stop = threading.Event()
_wake = threading.Event()
_thread = None
_lock = threading.Lock()
_looking = threading.Lock()   # one look at a time: the watcher and a webwatch_status call could race
_targets = {}                 # name -> {"name", "url", "expect", "contains", "not_contains", "max_ms"}
_state = {}                   # name -> the confirmed state (see _look)
_last_mtime = None


class Cant(Exception):
    """A target list that can't be read, in words she can pass on."""


def settings():
    s = config.plugin_settings(NAME)
    try:
        every = max(15.0, float(s.get("every") or 3600))
    except (TypeError, ValueError):
        every = 3600.0
    try:
        fail_after = max(2, int(s.get("fail_after") or 2))
    except (TypeError, ValueError):
        fail_after = 2
    try:
        retry = max(15.0, float(s.get("retry") or 60))
    except (TypeError, ValueError):
        retry = 60.0
    try:
        cert_days = float(s.get("cert_days") or 14)
    except (TypeError, ValueError):
        cert_days = 14.0
    try:
        timeout = max(1.0, float(s.get("timeout") or 10))
    except (TypeError, ValueError):
        timeout = 10.0
    return {"every": every, "fail_after": fail_after, "retry": retry,
            "cert_days": cert_days, "timeout": timeout}


def _int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def targets():
    """The watched sites, or Cant with the path and what is wrong."""
    path = os.path.expanduser(TARGETS_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise Cant(
            f"No webwatch targets file: {path}. Make one with: "
            '{"targets": [{"name": "my-site", "url": "https://example.com/"}]}'
        )
    except ValueError as e:
        raise Cant(f"{path} isn't valid JSON: {e}")
    except OSError as e:
        raise Cant(f"Can't read {path}: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("targets"), list):
        raise Cant(f'{path}: expected an object with a "targets" list')
    out = {}
    for raw in data["targets"]:
        if not isinstance(raw, dict):
            raise Cant(f'{path}: a target must be an object')
        name = str(raw.get("name") or "").strip()
        url = str(raw.get("url") or "").strip()
        if not name:
            raise Cant(f'{path}: a target needs a "name"')
        if not url.startswith(("http://", "https://")):
            raise Cant(f'{path}: target "{name}" needs an http(s) url')
        if name in out:
            raise Cant(f'{path}: two targets called "{name}"')
        out[name] = {
            "name": name,
            "url": url,
            "expect": _int(raw.get("expect"), 200),
            "contains": str(raw.get("contains") or "").strip() or None,
            "not_contains": str(raw.get("not_contains") or "").strip() or None,
            "max_ms": _int(raw.get("max_ms"), 0) or None,
        }
    return out


def _state_file():
    return os.path.join(config.AGENT_DIR, "webwatch-state.json")


def _load_state():
    try:
        with open(_state_file(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _save_state():
    with _lock:
        data = dict(_state)
    path = _state_file()
    tmp = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except OSError as e:
        logbook.warn(NAME, "couldn't save webwatch state: %s", e)


def _reload_targets():
    global _targets, _last_mtime
    try:
        mtime = os.path.getmtime(TARGETS_FILE)
    except OSError:
        return
    if _last_mtime is not None and mtime == _last_mtime:
        return
    _last_mtime = mtime
    try:
        _targets = targets()
    except Cant:
        pass    # a broken file is said by /webwatch, not silently cleared


def _cert_days(host, port, timeout):
    """Days until the peer certificate runs out, or None when it can't be read.
    Read without verifying, so an expired or self-signed certificate still gives
    its notAfter; the GET itself is the thing that stays verified."""
    try:
        ctx = ssl._create_unverified_context()
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ss:
                cert = ss.getpeercert()
    except (OSError, ssl.SSLError, ValueError):
        return None
    if not cert or not cert.get("notAfter"):
        return None
    try:
        end = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        return (end - datetime.now(timezone.utc)).total_seconds() / 86400.0
    except ValueError:
        return None


def _cert_days_for(url, timeout):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        return None
    return _cert_days(parts.hostname, parts.port or 443, timeout)


def _http_error(error):
    name = type(error).__name__
    if name == "Timeout":
        return "timed out"
    if name == "SSLError":
        return "certificate problem"
    if name == "ConnectionError":
        return "couldn't connect"
    return str(error)[:200] or name


def _check(target, timeout):
    """One GET plus the certificate. Returns the raw reading for one target."""
    start = time.monotonic()
    try:
        response = requests.get(target["url"], timeout=timeout, headers={"User-Agent": UA})
        ms = (time.monotonic() - start) * 1000.0
        status, body = response.status_code, response.text
    except Exception as error:
        return {
            "ok": False, "reason": _http_error(error),
            "status": None, "ms": None, "cert_days": _cert_days_for(target["url"], timeout),
        }

    problem = ""
    if status != target["expect"]:
        problem = f"answered HTTP {status} instead of {target['expect']}"
    elif target["contains"] and target["contains"] not in body:
        problem = f"missing {target['contains']!r}"
    elif target["not_contains"] and target["not_contains"] in body:
        problem = f"unexpectedly contains {target['not_contains']!r}"

    return {
        "ok": not problem, "reason": problem,
        "status": status, "ms": ms, "cert_days": _cert_days_for(target["url"], timeout),
    }


def _back_text(name, reading):
    parts = [f"HTTP {reading['status']}"]
    if reading["ms"] is not None:
        parts.append(f"{reading['ms']:.0f} ms")
    return f"{name} is back up: " + ", ".join(parts) + "."


def _cert_text(name, days):
    if days < 0:
        return f"{name}'s certificate expired {-days:.0f} days ago."
    return f"{name}'s certificate expires in {days:.0f} days."


def _tell(what, text):
    logbook.info(NAME, text)
    try:
        import ui
        ui.add_message("system", text)
    except Exception:
        pass
    try:
        from plugins import discord
        discord.tell_owners(text)
    except Exception:
        pass
    if what in SPOKEN:
        try:
            from voice.speech import speak
            speak(text)
        except Exception:
            pass


def look(tell=True):
    """One look at every site; changes said. Returns {name: confirmed state}."""
    with _looking:
        return _look(tell)


def _look(tell):
    _reload_targets()
    cfg = settings()
    now = time.time()
    seen = {}
    for name, target in list(_targets.items()):
        try:
            raw = _check(target, cfg["timeout"])
        except Exception as error:
            raw = {"ok": False, "reason": f"check failed: {error}", "status": None, "ms": None, "cert_days": None}

        with _lock:
            prev = _state.get(name) or {"down": False, "misses": 0, "slow": 0, "cert_alerted": False}

        if raw["ok"]:
            slow_now = bool(target["max_ms"] and raw["ms"] is not None and raw["ms"] > target["max_ms"])
            misses = 0
            slow = (prev["slow"] + 1) if slow_now else 0
            if prev["down"]:
                if tell:
                    _tell("back", _back_text(name, raw))
            elif slow == 2 and prev["slow"] < 2:
                if tell:
                    _tell("slow", f"{name} is slow: {raw['ms']:.0f} ms.")
            if prev["slow"] >= 2 and slow == 0:
                if tell:
                    _tell("speed", f"{name} is back to normal speed.")
            down = False
        else:
            misses = prev["misses"] + 1
            slow = 0
            if misses == cfg["fail_after"] and not prev["down"]:
                if tell:
                    _tell("down", f"{name} is down: {raw['reason']}.")
            down = misses >= cfg["fail_after"]

        days = raw["cert_days"]
        cert_alerted = bool(prev["cert_alerted"])
        if days is not None and days < cfg["cert_days"] and not cert_alerted:
            if tell:
                _tell("cert", _cert_text(name, days))
            cert_alerted = True
        elif days is not None and days >= cfg["cert_days"]:
            cert_alerted = False

        snap = {"name": name, "down": down, "misses": misses, "slow": slow,
                "status": raw["status"], "ms": raw["ms"], "reason": raw["reason"],
                "cert_days": days, "cert_alerted": cert_alerted, "at": now}
        with _lock:
            _state[name] = snap
        seen[name] = snap
    _save_state()
    return seen


def _took(seconds):
    if seconds < 90:
        return f"{seconds:.0f} seconds"
    if seconds < 5400:
        return f"{seconds / 60:.0f} minutes"
    return f"{seconds / 3600:.1f} hours"


def describe(name, target, snap, now):
    if snap["down"]:
        return f"{name}: down ({snap['reason']})."
    parts = [f"HTTP {snap['status']}"]
    if snap["ms"] is not None:
        parts.append(f"{snap['ms']:.0f} ms")
    days = snap["cert_days"]
    if days is not None:
        parts.append(f"certificate expired {-days:.0f} days ago" if days < 0 else f"certificate {days:.0f} days left")
    if snap["slow"] >= 1:
        parts.append("slow")
    parts.append(f"looked {_took(now - snap['at'])} ago")
    return f"{name}: " + ", ".join(parts) + "."


# ---------------------------------------------------------------------------
# The tool, the situation line, the watcher
# ---------------------------------------------------------------------------
def _webwatch_status():
    try:
        all_targets = targets()
    except Cant as error:
        return str(error)
    if not all_targets:
        return (f"No sites to watch. Make {TARGETS_FILE} with: "
                '{"targets": [{"name": "my-site", "url": "https://example.com/"}]}')
    with _lock:
        snaps = dict(_state)
    now = time.time()
    lines = []
    for name in all_targets:
        snap = snaps.get(name)
        if snap is None:
            lines.append(f"{name}: no data yet (the first look has not finished).")
        else:
            lines.append(describe(name, all_targets[name], snap, now))
    if snaps and max((s.get("at") or 0) for s in snaps.values()) < now - settings()["every"]:
        _wake.set()   # ask the watcher to refresh; this tool never blocks on a look
    return "\n".join(lines)


def prompt_line(private=True):
    """While a site is down, so she knows mid-conversation. Nothing otherwise."""
    with _lock:
        down = [reading["name"] for reading in _state.values() if reading.get("down")]
    if not down:
        return ""
    return "Websites down: " + ", ".join(sorted(down)) + ".\n"


def _next_wait():
    with _lock:
        pending = any(s.get("misses") == 1 for s in _state.values())
    return settings()["retry"] if pending else settings()["every"]


def _loop():
    while not _stop.is_set():
        try:
            look()
        except Exception:
            logbook.exception(NAME, "looking at the sites failed")
        _wake.clear()
        _wake.wait(_next_wait())


def _register_tools():
    import tools

    tools.register_external(
        "webwatch_status",
        "The websites the user watches: up or down, the HTTP status, how long the answer took, and how "
        "many days the certificate has left. For \"is my site up?\" or \"any sites down?\".",
        {}, run=_webwatch_status, group="Web watch",
        available=running, why=lambda: "webwatch is off - /webwatch on",
        outside=True,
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
    global _running, _thread, _targets, _last_mtime
    try:
        _targets = targets()
        _last_mtime = os.path.getmtime(TARGETS_FILE)
    except Cant as error:
        return False, str(error)
    with _lock:
        _state.clear()
        _state.update(_load_state())
    _stop.clear()
    _running = True
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, daemon=True, name="webwatch")
        _thread.start()
    if not _targets:
        return True, f"webwatch is on, but no sites: {TARGETS_FILE}"
    return True, f"watching {', '.join(sorted(_targets))}"


def stop():
    global _running
    _running = False
    _stop.set()
    return True, "webwatch is off"


def status():
    lines = [f"webwatch: {'on' if _running else 'off'}"]
    try:
        all_targets = targets()
    except Cant as error:
        return "\n".join(lines + [f"  {error}"])
    if not all_targets:
        return "\n".join(lines + [f"  no sites: {TARGETS_FILE}"])
    for name in sorted(all_targets):
        target = all_targets[name]
        extra = []
        if target["contains"]:
            extra.append(f"contains {target['contains']!r}")
        if target["not_contains"]:
            extra.append(f"not {target['not_contains']!r}")
        if target["max_ms"]:
            extra.append(f"under {target['max_ms']} ms")
        lines.append(f"  {name}  {target['url']}" + (f"  ({', '.join(extra)})" if extra else ""))
    return "\n".join(lines)


_register_tools()
