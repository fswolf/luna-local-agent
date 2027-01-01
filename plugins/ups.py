"""UPS monitoring - power cuts and low batteries, said as they happen.

    /ups on       starts watching, and her ups_status tool appears
    /ups off      stops
    /ups          every UPS she watches, as it is now

A UPS can only be watched through the machine its data cable (USB or
serial) goes into, and only if that machine shares it on the network:

    apcupsd  port 3551 (its "NIS" server). Unraid's own UPS settings run
             apcupsd; APC units on Linux usually do too
    NUT      port 3493 (upsd). Synology, QNAP, TrueNAS, Proxmox, Home
             Assistant and Linux boxes; one NUT server can report several

A UPS with no data cable, or one whose machine doesn't share it, can't be
seen by anything: there's nothing to ask.

    "ups": {
        "enabled": false,
        "servers": [],   # empty: looked for on this computer and the machines on the network map
        "every": 10      # seconds between looks
    }

servers, each one of:
    "192.168.0.98"                  both kinds tried on their usual ports
    "apcupsd://nas.local"           apcupsd, on 3551 unless a port is given
    "nut://192.168.0.5"             NUT: every UPS that server has
    "nut://192.168.0.5:3493/rack"   NUT: only the UPS called rack

What she does with it:
    - on battery, back on mains, battery low, a shutdown started, the battery
      wanting replacing, an overload, losing touch with the monitor: said in
      the chat and to Discord's owners; the power cut, low battery, shutdown
      and power back spoken too
    - while the power's out, a line in her situation, so she knows mid-talk
    - ups_status: charge, load, minutes left, on mains or not, and a warning
      when the shutdown point is more than the battery holds at this load

The clean shutdown itself stays the UPS software's job (apcupsd, upsmon):
they're built for that moment and work when Luna isn't running. She warns
and reports; she never powers anything off.
"""
import concurrent.futures as futures
import shlex
import socket
import struct
import threading
import time

import config
from core import logbook

NAME = "ups"
SUMMARY = "watch UPSes through apcupsd or NUT: power cuts and low batteries, said as they happen"
TITLE = "UPS"

PORTS = {"apcupsd": 3551, "nut": 3493}
TIMEOUT = 3
LOST_AFTER = 3                # looks in a row that fail before "lost touch" is said
SPOKEN = {"out", "low", "shutdown", "back"}

_running = False
_stop = threading.Event()
_thread = None
_lock = threading.Lock()
_looking = threading.Lock()   # one look at a time: the watcher and a ups_status call at once would both say a change
_servers = []                 # [(kind, host, port, only ups name or "")]
_state = {}                   # ups id -> its last reading (see _ups)
_misses = {}                  # server key -> looks in a row it didn't answer
_since = {}                   # ups id -> when it went onto battery


class Cant(Exception):
    """A monitor that didn't answer, in words she can pass on."""


def settings():
    s = config.plugin_settings(NAME)
    raw = s.get("servers") or []
    servers = [str(x).strip() for x in (raw if isinstance(raw, list) else [raw]) if str(x).strip()]
    try:
        every = max(5.0, float(s.get("every") or 10))
    except (TypeError, ValueError):
        every = 10.0
    return {"servers": servers, "every": every}


def parse_server(text):
    """[(kind, host, port, ups)] from one servers entry; [] for nonsense."""
    text = text.strip()
    kind = ""
    if "://" in text:
        kind, text = text.split("://", 1)
        kind = kind.lower()
        if kind not in PORTS:
            return []
    where, _, only = text.partition("/")
    host, port = where, 0
    if where.count(":") == 1:                             # host:port (an IPv6 address has more)
        host, p = where.split(":")
        if not p.isdigit():
            return []
        port = int(p)
    host = host.strip("[] ")
    if not host:
        return []
    kinds = [kind] if kind else list(PORTS)
    return [(k, host, port or PORTS[k], only.strip() if k == "nut" else "") for k in kinds]


# ---------------------------------------------------------------------------
# Talking to the monitors
# ---------------------------------------------------------------------------
def _recv_exact(s, n):
    out = b""
    while len(out) < n:
        part = s.recv(n - len(out))
        if not part:
            raise Cant("the monitor closed the connection")
        out += part
    return out


def apcupsd_status(host, port=3551):
    """{KEY: value} from apcupsd's network server: each message is a 2-byte length, then text."""
    with socket.create_connection((host, port), timeout=TIMEOUT) as s:
        s.settimeout(TIMEOUT)
        s.sendall(struct.pack(">H", 6) + b"status")
        lines = []
        while True:
            size = struct.unpack(">H", _recv_exact(s, 2))[0]
            if size == 0:
                break
            lines.append(_recv_exact(s, size).decode("utf-8", "replace"))
    out = {}
    for line in "".join(lines).splitlines():
        key, sep, value = line.partition(":")
        if sep:
            out[key.strip().upper()] = value.strip()
    if not out:
        raise Cant("apcupsd answered with nothing")
    return out


def _nut_ask(s, line, end):
    s.sendall(line.encode() + b"\n")
    buf = b""
    while True:
        part = s.recv(4096)
        if not part:
            raise Cant("the NUT server closed the connection")
        buf += part
        text = buf.decode("utf-8", "replace")
        if text.startswith("ERR"):
            raise Cant(f"the NUT server said {text.strip()}")
        if f"END {end}" in text:
            return text


def nut_status(host, port=3493, only=""):
    """{ups name: {var: value}} from a NUT server."""
    out = {}
    with socket.create_connection((host, port), timeout=TIMEOUT) as s:
        s.settimeout(TIMEOUT)
        names = []
        for line in _nut_ask(s, "LIST UPS", "LIST UPS").splitlines():
            parts = shlex.split(line) if line.startswith("UPS ") else []
            if len(parts) >= 2:
                names.append(parts[1])
        if only:
            names = [n for n in names if n.lower() == only.lower()]
            if not names:
                raise Cant(f"the NUT server has no UPS called {only}")
        for name in names:
            values = {}
            try:
                answer = _nut_ask(s, f"LIST VAR {name}", f"LIST VAR {name}")
            except Cant as e:
                if "DATA-STALE" not in str(e) and "DRIVER-NOT-CONNECTED" not in str(e):
                    raise
                out[name] = {"ups.status": "data stale"}      # the server's fine; its link to the UPS isn't
                continue
            for line in answer.splitlines():
                if line.startswith("VAR "):
                    try:
                        parts = shlex.split(line)
                    except ValueError:
                        continue
                    if len(parts) >= 4:
                        values[parts[2]] = parts[3]
            out[name] = values
        try:
            s.sendall(b"LOGOUT\n")
        except OSError:
            pass
    return out


def _num(text):
    try:
        return float(str(text).split()[0])
    except (ValueError, IndexError):
        return None


def from_apcupsd(v, host):
    status = v.get("STATUS", "").upper()
    minutes = _num(v.get("TIMELEFT"))
    return {"kind": "apcupsd", "host": host, "name": v.get("UPSNAME") or v.get("HOSTNAME") or host,
            "model": v.get("MODEL", "").strip(),
            "power": "battery" if "ONBATT" in status else "mains" if "ONLINE" in status else "?",
            "low": "LOWBATT" in status, "replace": "REPLACEBATT" in status, "overload": "OVERLOAD" in status,
            "shutdown": "SHUTTING DOWN" in status, "cut_off": "COMMLOST" in status,
            "charge": _num(v.get("BCHARGE")), "minutes": minutes, "load": _num(v.get("LOADPCT")),
            "watts": _num(v.get("NOMPOWER")), "stop_minutes": _num(v.get("MINTIMEL")),
            "stop_charge": _num(v.get("MBATTCHG"))}


def from_nut(name, v, host):
    flags = set(v.get("ups.status", "").upper().split())
    runtime, low_runtime = _num(v.get("battery.runtime")), _num(v.get("battery.runtime.low"))
    model = " ".join(x for x in (v.get("device.mfr") or v.get("ups.mfr") or "",
                                 v.get("device.model") or v.get("ups.model") or "") if x).strip()
    return {"kind": "nut", "host": host, "name": name, "model": model,
            "power": "battery" if "OB" in flags else "mains" if "OL" in flags else "?",
            "low": "LB" in flags, "replace": "RB" in flags, "overload": "OVER" in flags,
            "shutdown": "FSD" in flags, "cut_off": "data stale" in v.get("ups.status", "").lower(),
            "charge": _num(v.get("battery.charge")), "minutes": runtime / 60 if runtime is not None else None,
            "load": _num(v.get("ups.load")),
            "watts": _num(v.get("ups.realpower.nominal")),
            "stop_minutes": low_runtime / 60 if low_runtime is not None else None,
            "stop_charge": _num(v.get("battery.charge.low"))}


def read_server(kind, host, port, only=""):
    """[ups reading] from one monitor. Raises Cant or OSError when it doesn't answer."""
    if kind == "apcupsd":
        return [from_apcupsd(apcupsd_status(host, port), host)]
    return [from_nut(name, v, host) for name, v in nut_status(host, port, only).items()]


def _key(server):
    return f"{server[0]}://{server[1]}:{server[2]}" + (f"/{server[3]}" if server[3] else "")


def _uid(reading):
    return f"{reading['kind']}://{reading['host']}/{reading['name']}"


# ---------------------------------------------------------------------------
# Finding monitors when none are set
# ---------------------------------------------------------------------------
def _answers(host, port):
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def discover():
    """[(kind, host, port, "")] answering on this computer and the machines on the network map,
    checked by actually asking, so an open port that isn't a UPS monitor doesn't count."""
    hosts = ["127.0.0.1"]
    try:
        from senses import netmap
        rows, _ = netmap.devices()
        hosts += [r["ip"] for r in rows if r.get("ip")][:96]
    except Exception:
        pass
    found = []

    def check(host_kind):
        host, kind = host_kind
        if not _answers(host, PORTS[kind]):
            return None
        try:
            read_server(kind, host, PORTS[kind])
            return (kind, host, PORTS[kind], "")
        except (Cant, OSError):
            return None

    with futures.ThreadPoolExecutor(max_workers=32) as pool:
        for hit in pool.map(check, [(h, k) for h in dict.fromkeys(hosts) for k in PORTS]):
            if hit:
                found.append(hit)
    return found


def _servers_now():
    wanted = settings()["servers"]
    if not wanted:
        return discover()
    out = []
    for entry in wanted:
        parsed = parse_server(entry)
        if not parsed:
            logbook.warn(NAME, "plugins.ups.servers: couldn't read %r", entry)
        if len(parsed) == 2:                             # a bare host: whichever kind answers
            parsed = [p for p in parsed if _answers(p[1], p[2])] or parsed[:1]
        out += parsed
    return out


# ---------------------------------------------------------------------------
# What changed, in words
# ---------------------------------------------------------------------------
def _pct(n):
    return f"{n:.0f}%" if n is not None else "an unknown charge"


def _mins(n):
    if n is None:
        return "an unknown time"
    return f"about {n:.0f} minute{'s' if round(n) != 1 else ''}" if n >= 1 else "under a minute"


def _took(seconds):
    if seconds < 90:
        return f"{seconds:.0f} seconds"
    if seconds < 5400:
        return f"{seconds / 60:.0f} minutes"
    return f"{seconds / 3600:.1f} hours"


def changes(old, new, now=None):
    """[(what, text)] between two readings of one UPS. old None (the first look): compared
    with a UPS where all is well."""
    now = now or time.time()
    u, name = _uid(new), new["name"]
    out = []
    was = old or {"power": "mains", "low": False, "shutdown": False, "replace": False, "overload": False,
                  "cut_off": False}
    if new["power"] == "battery" and was["power"] != "battery":
        _since[u] = now
        out.append(("out", f"Power cut: {name}'s UPS is on battery, at {_pct(new['charge'])} "
                           f"with {_mins(new['minutes'])} left."))
    if new["power"] == "mains" and was["power"] == "battery":
        took = now - _since.pop(u, now)
        out.append(("back", f"Power's back: {name}'s UPS is on mains again"
                            + (f" after {_took(took)}." if took >= 1 else ".")))
    if new["low"] and not was["low"]:
        out.append(("low", f"{name}'s UPS battery is low: {_pct(new['charge'])}, {_mins(new['minutes'])} left. "
                           "Its machines will shut down soon."))
    if new["shutdown"] and not was["shutdown"]:
        out.append(("shutdown", f"{name}'s UPS monitor has started shutting its machines down."))
    if new["replace"] and not was["replace"]:
        out.append(("replace", f"{name}'s UPS says its battery needs replacing."))
    if new["overload"] and not was["overload"]:
        load = f": {new['load']:.0f}% load" if new["load"] is not None else ""
        out.append(("overload", f"{name}'s UPS is overloaded{load}. Unplug something from it."))
    if new["cut_off"] and not was["cut_off"]:
        out.append(("cut_off", f"{name}'s UPS monitor has lost its connection to the UPS itself "
                               "(a loose USB cable, often)."))
    return out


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
    """One look at every monitor; changes said. Returns {server key: [readings] or the error}."""
    with _looking:
        return _look(tell)


def _look(tell):
    seen = {}
    for server in list(_servers):
        key = _key(server)
        try:
            readings = read_server(*server)
        except (Cant, OSError) as e:
            seen[key] = str(e)
            with _lock:
                _misses[key] = _misses.get(key, 0) + 1
                lost_now = _misses[key] == LOST_AFTER
                theirs = [r for r in _state.values() if _key((r["kind"], r["host"], server[2], server[3])) == key]
            if lost_now and tell:
                name = theirs[0]["name"] if theirs else server[1]
                on_battery = any(r["power"] == "battery" for r in theirs)
                _tell("lost", f"Lost touch with {name}'s UPS monitor at {server[1]}"
                              + (": it was on battery, so it has probably shut down." if on_battery else "."))
            continue
        seen[key] = readings
        with _lock:
            came_back = _misses.get(key, 0) >= LOST_AFTER
            _misses[key] = 0
        if came_back and tell:
            _tell("found", f"Back in touch with {readings[0]['name'] if readings else server[1]}'s UPS monitor.")
        for r in readings:
            with _lock:
                old = _state.get(_uid(r))
                _state[_uid(r)] = r
            for what, text in changes(old, r):
                if tell:
                    _tell(what, text)
    return seen


def describe(r):
    parts = [f"on {r['power']}" if r["power"] != "?" else "power state unknown"]
    if r["charge"] is not None:
        parts.append(f"battery {_pct(r['charge'])}")
    if r["load"] is not None:
        watts = f" (about {r['watts'] * r['load'] / 100:.0f} W of {r['watts']:.0f} W)" if r.get("watts") else ""
        parts.append(f"load {r['load']:.0f}%{watts}")
    if r["minutes"] is not None:
        parts.append(f"{_mins(r['minutes'])} on battery")
    flags = [words for key, words in (("low", "battery low"), ("replace", "battery needs replacing"),
                                      ("overload", "overloaded"), ("shutdown", "shutting its machines down"),
                                      ("cut_off", "lost its connection to the UPS")) if r.get(key)]
    model = f", {r['model']}" if r.get("model") else ""
    line = f"{r['name']}{model} (at {r['host']}): " + ", ".join(parts + flags) + "."
    if r.get("stop_minutes") and r["minutes"] is not None and r["power"] == "mains" and r["minutes"] <= r["stop_minutes"]:
        line += (f" Its shutdown is set for when {r['stop_minutes']:.0f} minutes are left, more than this battery "
                 "holds at this load: a power cut would start a shutdown straight away.")
    return line


# ---------------------------------------------------------------------------
# The tool, the situation line, the watcher
# ---------------------------------------------------------------------------
def _ups_status():
    if not _servers:
        return ("No UPS monitor found. A UPS can only be watched through the machine its data cable goes "
                "into, sharing it with apcupsd (port 3551) or NUT (port 3493): set plugins.ups.servers. "
                "A UPS with no data cable can't be watched at all.")
    seen = look()
    lines = []
    for key, got in seen.items():
        if isinstance(got, str):
            lines.append(f"{key}: didn't answer ({got}).")
        else:
            lines += [describe(r) for r in got] or [f"{key}: answered, with no UPS on it."]
    return "\n".join(lines)


def prompt_line(private=True):
    """While the power's out, so she knows mid-conversation. Nothing otherwise."""
    with _lock:
        out = [r for r in _state.values() if r["power"] == "battery"]
    if not out:
        return ""
    return "Power: cut. " + " ".join(
        f"{r['name']}'s UPS is on battery: {_pct(r['charge'])}, {_mins(r['minutes'])} left"
        + (" (low)" if r["low"] else "") + "." for r in out) + "\n"


def _loop():
    while not _stop.is_set():
        try:
            look()
        except Exception:
            logbook.exception(NAME, "looking at the UPSes failed")
        _stop.wait(settings()["every"])


def _register_tools():
    import tools

    tools.register_external(
        "ups_status",
        "The UPS (battery backup) for the user's machines: on mains or battery, charge, load and minutes "
        "left. For \"how's the UPS?\" or \"is the power back?\".",
        {}, run=_ups_status, group="UPS",
        available=running, why=lambda: "UPS monitoring is off - /ups on",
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
    global _running, _thread, _servers
    _servers = _servers_now()
    with _lock:
        _state.clear()
        _misses.clear()
        _since.clear()
    seen = look(tell=False) if _servers else {}
    # already on battery when it starts: that's worth saying
    with _lock:
        now_out = [r for r in _state.values() if r["power"] == "battery"]
    for r in now_out:
        _since[_uid(r)] = time.time()
        _tell("out", f"Power cut: {r['name']}'s UPS is on battery, at {_pct(r['charge'])} with {_mins(r['minutes'])} left.")
    _stop.clear()
    _running = True
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, daemon=True, name="ups-watch")
        _thread.start()
    names = sorted({r["name"] for got in seen.values() if not isinstance(got, str) for r in got})
    if not _servers:
        return True, ("UPS monitoring is on, but no monitor was found: set plugins.ups.servers "
                      "(apcupsd on 3551 or NUT on 3493)")
    found = "" if settings()["servers"] else " (found on the network: set plugins.ups.servers to keep it fixed)"
    return True, f"watching {', '.join(names) or 'nothing answering yet'}{found}"


def stop():
    global _running
    _running = False
    _stop.set()
    return True, "UPS monitoring is off"


def status():
    lines = [f"ups: {'on' if _running else 'off'}"]
    with _lock:
        readings = list(_state.values())
        misses = dict(_misses)
    for server in _servers:
        key = _key(server)
        if misses.get(key, 0) >= LOST_AFTER:
            lines.append(f"  {key}: not answering")
    lines += [f"  {describe(r)}" for r in readings]
    if len(lines) == 1:
        lines.append("  nothing watched: no monitor found (plugins.ups.servers)")
    return "\n".join(lines)


_register_tools()
