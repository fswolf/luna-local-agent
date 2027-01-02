"""Website watch - uptime, the right answer, and the certificate, said as they change.

    /webwatch on      starts watching, and her webwatch_status tool appears
    /webwatch off     stops
    /webwatch         every site she watches, as it is now

Watches a small list of URLs on a timer and says when one stops answering
the way it should, when it comes back, and when its certificate is about
to run out. Nothing here writes to or logs into anything: each look is one
GET request, the same as a browser, plus a look at the certificate.

Targets live outside the repo, in ~/.config/ai-voice/webwatch.json:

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
    max_ms        slowest acceptable answer; slower is noted, not a failure

In config.json under plugins.webwatch:
    every      seconds between looks, 3600 by default
    cert_days  warn this many days before a certificate runs out, 14 by default
    timeout    seconds for one GET, 10 by default

Down, back, and the certificate are said in the chat and to Discord's
owners; down and back are spoken too. While a site is down there is a line
in her situation, so she knows mid-conversation.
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

TARGETS_FILE = os.path.expanduser("~/.config/ai-voice/webwatch.json")
UA = "Mozilla/5.0 (webwatch)"
SPOKEN = {"down", "back"}

_running = False
_stop = threading.Event()
_thread = None
_lock = threading.Lock()
_looking = threading.Lock()   # one look at a time: the watcher and a webwatch_status call could race
_targets = {}                 # name -> {"name", "url", "expect", "contains", "not_contains", "max_ms"}
_state = {}                   # name -> the last reading plus cert_alerted


class Cant(Exception):
    """A target list that can't be read, in words she can pass on."""


def settings():
    s = config.plugin_settings(NAME)
    try:
        every = max(15.0, float(s.get("every") or 3600))
    except (TypeError, ValueError):
        every = 3600.0
    try:
        cert_days = float(s.get("cert_days") or 14)
    except (TypeError, ValueError):
        cert_days = 14.0
    try:
        timeout = max(1.0, float(s.get("timeout") or 10))
    except (TypeError, ValueError):
        timeout = 10.0
    return {"every": every, "cert_days": cert_days, "timeout": timeout}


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


def _cert_days(host, port, timeout):
    """Days until the peer certificate runs out, or None when it can't be read."""
    try:
        ctx = ssl.create_default_context()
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
    """One GET plus the certificate. Returns the reading for one target."""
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


def changes(old, new, name, threshold):
    """[(what, text)] between two readings of one site. old None (the first look): compared
    with a site where all is well."""
    old = old or {"ok": True, "cert_alerted": False}
    out = []
    if new["ok"] and not old["ok"]:
        out.append(("back", _back_text(name, new)))
    if not new["ok"] and old["ok"]:
        out.append(("down", f"{name} is down: {new['reason']}."))
    days = new["cert_days"]
    if days is not None and days < threshold and not old.get("cert_alerted"):
        out.append(("cert", _cert_text(name, days)))
    return out


def _with_alert(new, old, threshold):
    days = new["cert_days"]
    alerted = bool(old.get("cert_alerted")) if old else False
    if days is not None and days < threshold:
        alerted = True
    elif days is not None and days >= threshold:
        alerted = False
    return {**new, "cert_alerted": alerted}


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
    """One look at every site; changes said. Returns {name: reading}."""
    with _looking:
        return _look(tell)


def _look(tell):
    threshold = settings()["cert_days"]
    timeout = settings()["timeout"]
    seen = {}
    for name, target in list(_targets.items()):
        try:
            new = _check(target, timeout)
        except Exception as error:
            new = {"ok": False, "reason": f"check failed: {error}", "status": None, "ms": None, "cert_days": None}
        with _lock:
            old = _state.get(name)
        for what, text in changes(old, new, name, threshold):
            if tell:
                _tell(what, text)
        with _lock:
            _state[name] = _with_alert(new, old, threshold)
        seen[name] = new
    return seen


def describe(name, target, reading):
    if not reading["ok"]:
        return f"{name}: down ({reading['reason']})."
    parts = [f"HTTP {reading['status']}"]
    if reading["ms"] is not None:
        parts.append(f"{reading['ms']:.0f} ms")
    days = reading["cert_days"]
    if days is not None:
        parts.append(f"certificate expired {-days:.0f} days ago" if days < 0 else f"certificate {days:.0f} days left")
    if target["max_ms"] and reading["ms"] is not None and reading["ms"] > target["max_ms"]:
        parts.append("slow")
    return f"{name}: " + ", ".join(parts) + "."


# ---------------------------------------------------------------------------
# The tool, the situation line, the watcher
# ---------------------------------------------------------------------------
def _webwatch_status():
    if not _targets:
        return (f"No sites to watch. Make {TARGETS_FILE} with: "
                '{"targets": [{"name": "my-site", "url": "https://example.com/"}]}')
    seen = look()
    return "\n".join(describe(name, _targets[name], reading) for name, reading in seen.items())


def prompt_line(private=True):
    """While a site is down, so she knows mid-conversation. Nothing otherwise."""
    with _lock:
        down = [reading["name"] for reading in _state.values() if not reading["ok"]]
    if not down:
        return ""
    return "Websites down: " + ", ".join(sorted(down)) + ".\n"


def _loop():
    while not _stop.is_set():
        try:
            look()
        except Exception:
            logbook.exception(NAME, "looking at the sites failed")
        _stop.wait(settings()["every"])


def _register_tools():
    import tools

    tools.register_external(
        "webwatch_status",
        "The websites the user watches: up or down, the HTTP status, how long the answer took, and how "
        "many days the certificate has left. For \"is my site up?\" or \"any sites down?\".",
        {}, run=_webwatch_status, group="Web watch",
        available=running, why=lambda: "webwatch is off - /webwatch on",
        looks=True,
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
    global _running, _thread, _targets
    try:
        _targets = targets()
    except Cant as error:
        return True, str(error)
    with _lock:
        _state.clear()
    if _targets:
        look()   # a site already down, or a certificate already short, is worth saying
    _stop.clear()
    _running = True
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, daemon=True, name="webwatch")
        _thread.start()
    if not _targets:
        return True, f"webwatch is on, but no sites yet: {TARGETS_FILE}"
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
