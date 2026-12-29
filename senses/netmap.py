"""The network map: every machine seen on your network, kept.

scan_network looks once and forgets. With network_map.enabled on, Luna
runs the same quiet look (tools/network.py: a wake-up pass over your own
/24, the neighbor table, names over DNS and mDNS) in her idle time and
keeps what she finds in agent/netmap.db: IP, MAC, name, first seen, last
seen. Nothing is port scanned and nothing needs root.

That gives:
  * network_map - what's on the network and what was, without waiting
    for a scan: "what's been on the network today?", "what's offline?"
  * find_device answering for machines that are off right now ("last
    seen at 192.168.0.40, 3 days ago")
  * new-device notices: a MAC she has never seen gets a line in the
    conversation, and a line in her situation for a day, so she can
    mention it. The first map is the baseline: nothing on it is "new".

Names come from the network and from what she remembers: a long-term
fact that mentions a MAC ("the kids' tablet has MAC ...") names that
device on the map.

    "network_map": {
        "enabled": false,       # keep a map of your network
        "every": 60,            # minutes between looks
        "idle_minutes": 10,     # only look after this long with nothing said (or when four looks overdue)
        "alert": true,          # say when a device she's never seen joins
        "keep_days": 365        # forget a device not seen for this long (0 = never)
    }
"""
import ipaddress
import contextlib
import os
import re
import sqlite3
import sys
import threading
import time

import config
from core import logbook

DB_FILE = os.path.join(config.AGENT_DIR, "netmap.db")
NEW_FOR = 24 * 3600                  # a new device stays in her situation this long
_lock = threading.RLock()
_state = {"thread": None, "last": 0.0, "running": False}


def _connect():
    os.makedirs(os.path.dirname(DB_FILE), exist_ok=True)
    c = sqlite3.connect(DB_FILE, timeout=10)
    c.execute("""CREATE TABLE IF NOT EXISTS devices (
        mac TEXT PRIMARY KEY, ip TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
        first_seen REAL NOT NULL, last_seen REAL NOT NULL, times INTEGER NOT NULL DEFAULT 1,
        new INTEGER NOT NULL DEFAULT 0)""")
    have = {r[1] for r in c.execute("PRAGMA table_info(devices)")}
    for col, kind in (("via", "TEXT NOT NULL DEFAULT 'arp'"), ("subnet", "TEXT NOT NULL DEFAULT ''"),
                      ("ports", "TEXT NOT NULL DEFAULT ''"), ("said", "TEXT NOT NULL DEFAULT ''"),
                      ("said_at", "REAL NOT NULL DEFAULT 0")):
        if col not in have:
            c.execute(f"ALTER TABLE devices ADD COLUMN {col} {kind}")
    c.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    # devices to keep an eye on: checked every few minutes, told when one goes down or comes back
    c.execute("""CREATE TABLE IF NOT EXISTS watch (
        mac TEXT PRIMARY KEY, label TEXT NOT NULL DEFAULT '', added REAL NOT NULL,
        up INTEGER NOT NULL DEFAULT -1, misses INTEGER NOT NULL DEFAULT 0,
        changed REAL NOT NULL DEFAULT 0, checked REAL NOT NULL DEFAULT 0)""")
    return c


@contextlib.contextmanager
def _db():
    """A connection for one job: committed (or rolled back) and closed after."""
    c = _connect()
    try:
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()


def _meta(c, key, value=None):
    if value is None:
        row = c.execute("SELECT v FROM meta WHERE k = ?", (key,)).fetchone()
        return row[0] if row else None
    c.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (key, str(value)))


def _setting(name, default):
    return getattr(config, name, default)


# ---------------------------------------------------------------------------
# Recording a look
# ---------------------------------------------------------------------------
def record(found, now=None):
    """Store one look ({ip: {"mac", "name"}}, as tools.network._scan gives).
    Returns the devices seen for the first time, [] on the first map."""
    now = now or time.time()
    new = []
    with _lock, _db() as c:
        baseline = _meta(c, "mapped") is None
        for ip, info in found.items():
            mac = (info.get("mac") or "").lower()
            if not mac:                      # this computer: no MAC of its own in the table
                continue
            name = info.get("name") or ""
            row = c.execute("SELECT name FROM devices WHERE mac = ?", (mac,)).fetchone()
            if row is None:
                c.execute("INSERT INTO devices (mac, ip, name, first_seen, last_seen, new) VALUES (?, ?, ?, ?, ?, ?)",
                          (mac, ip, name, now, now, 0 if baseline else 1))
                if not baseline:
                    new.append({"mac": mac, "ip": ip, "name": name})
            else:
                c.execute("UPDATE devices SET ip = ?, name = ?, last_seen = ?, times = times + 1, via = 'arp'"
                          " WHERE mac = ?", (ip, name or row[0], now, mac))
        _meta(c, "mapped", now)
        _meta(c, "last_look", now)
        _meta(c, "last_count", len([1 for i in found.values() if i.get("mac")]))
        days = int(_setting("NETMAP_KEEP_DAYS", 365) or 0)
        if days > 0:
            c.execute("DELETE FROM devices WHERE last_seen < ?", (now - days * 86400,))
    return new


def record_snmp(table, now=None):
    """A router's ARP table ({ip: mac}): MACs for machines on other subnets.
    A row kept by IP alone until now becomes that MAC's."""
    now = now or time.time()
    new = []
    with _lock, _db() as c:
        baseline = _meta(c, "snmp_mapped") is None
        for ip, mac in table.items():
            mac = mac.lower()
            old = c.execute("SELECT ports, said, said_at, first_seen FROM devices WHERE mac = ?", (f"ip:{ip}",)).fetchone()
            if old:
                c.execute("DELETE FROM devices WHERE mac = ?", (f"ip:{ip}",))
            row = c.execute("SELECT 1 FROM devices WHERE mac = ?", (mac,)).fetchone()
            if row:
                c.execute("UPDATE devices SET ip = ?, last_seen = ?, times = times + 1 WHERE mac = ?", (ip, now, mac))
            else:
                c.execute("INSERT INTO devices (mac, ip, first_seen, last_seen, new, via, subnet, ports, said, said_at)"
                          " VALUES (?, ?, ?, ?, ?, 'snmp', ?, ?, ?, ?)",
                          (mac, ip, old[3] if old else now, now, 0 if (baseline or old) else 1, "",
                           old[0] if old else "", old[1] if old else "", old[2] if old else 0))
                if not baseline and not old:
                    new.append({"mac": mac, "ip": ip, "name": ""})
        _meta(c, "snmp_mapped", now)
    return new


def record_answers(answers, now=None, alert=True, subnet=""):
    """Machines found by what answered ({ip: {"ports": [...], "said": "..."}}),
    on subnets ARP can't see. A machine the map already knows by MAC at that
    address is updated; anything else is kept by its IP."""
    now = now or time.time()
    new = []
    with _lock, _db() as c:
        for ip, info in answers.items():
            ports = ",".join(str(p) for p in info.get("ports") or [])
            said = info.get("said")
            row = c.execute("SELECT mac FROM devices WHERE ip = ? AND mac NOT LIKE 'ip:%' ORDER BY last_seen DESC",
                            (ip,)).fetchone() or c.execute("SELECT mac FROM devices WHERE mac = ?", (f"ip:{ip}",)).fetchone()
            if row:
                c.execute("UPDATE devices SET last_seen = ?, times = times + 1, ports = ? WHERE mac = ?",
                          (now, ports, row[0]))
                if said is not None:
                    c.execute("UPDATE devices SET said = ?, said_at = ? WHERE mac = ?", (said, now, row[0]))
                continue
            c.execute("INSERT INTO devices (mac, ip, first_seen, last_seen, new, via, subnet, ports, said, said_at)"
                      " VALUES (?, ?, ?, ?, ?, 'sweep', ?, ?, ?, ?)",
                      (f"ip:{ip}", ip, now, now, int(alert), subnet, ports, said or "", now if said else 0))
            if alert:
                new.append({"mac": f"ip:{ip}", "ip": ip, "name": said or ""})
    return new


def _needs_said(ip, now):
    with _lock, _db() as c:
        row = c.execute("SELECT said_at FROM devices WHERE ip = ? ORDER BY last_seen DESC", (ip,)).fetchone()
    return not row or now - (row[0] or 0) > 7 * 86400


# ---------------------------------------------------------------------------
# Other subnets
# ---------------------------------------------------------------------------
CREDENTIALS_FILE = os.path.expanduser("~/.config/ai-voice/netmap.json")


def _snmp_hosts():
    """[(host, community)] from ~/.config/ai-voice/netmap.json:
    {"snmp": [{"host": "10.0.0.1", "community": "public"}]}"""
    import json
    try:
        with open(CREDENTIALS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for e in data.get("snmp") or []:
        if isinstance(e, dict) and e.get("host"):
            out.append((str(e["host"]), str(e.get("community") or "public")))
    return out


def _routed():
    """Private subnets the routing table sends through a gateway (Linux)."""
    from tools import network
    from senses import netprobe
    out = []
    if sys.platform.startswith("linux"):
        for line in network._run(["ip", "-4", "route"]).splitlines():
            bits = line.split()
            if bits and bits[0] != "default" and " via " in f" {line} ":
                net = netprobe.private_net(bits[0])
                if net is not None:
                    out.append(net)
    return out


def _sweep_nets():
    """The subnets to look at beyond your own: listed in settings, and routed
    ones. Your own (ARP sees those) are left out."""
    from senses import netprobe
    from tools import network
    nets = []
    for text in getattr(config, "NETMAP_SUBNETS", []) or []:
        net = netprobe.private_net(text)
        if net is None:
            logbook.warn("netmap", "network_map.subnets: %r isn't a private subnet of /16 or narrower", text)
        elif net not in nets:
            nets.append(net)
    for net in _routed():
        if net not in nets:
            nets.append(net)
    own = [n for _, n in network._local_nets(network._my_ip())]
    return [n for n in nets if not any(n.overlaps(o) for o in own)]


def known_nets():
    """Every subnet worth hunting in: your own, the swept ones, and any the
    map has seen machines on."""
    from tools import network
    nets = [n for _, n in network._local_nets(network._my_ip())] + _sweep_nets()
    return list(dict.fromkeys(nets))


def _sweep_step(now):
    """The next stretch of addresses on the other subnets, at a gentle pace:
    a cursor carries on from look to look. A subnet's first full pass is its
    baseline: after that, anything new on it is news."""
    from senses import netprobe
    if not _setting("NETMAP_SWEEP", True):
        return []
    nets = _sweep_nets()
    if not nets:
        return []
    addresses = [(str(net), ip) for net in nets for ip in netprobe.hosts(net)]
    per = max(16, int(_setting("NETMAP_SWEEP_PER_LOOK", 1024) or 1024))
    with _lock, _db() as c:
        at = int(_meta(c, "sweep_at") or 0) % len(addresses)
        swept = {str(net): _meta(c, f"swept:{net}") is not None for net in nets}
    chunk = (addresses + addresses)[at:at + min(per, len(addresses))]
    answers = netprobe.sweep([ip for _, ip in chunk])
    found, new = {}, []
    ask = [ip for ip in answers if _needs_said(ip, now)]
    said = netprobe.identify_many({ip: answers[ip] for ip in ask})
    for ip, ports in answers.items():
        found[ip] = {"ports": ports, "said": said.get(ip) if ip in ask else None}
    by_net = {}
    for net, ip in chunk:
        by_net.setdefault(net, {})
        if ip in found:
            by_net[net][ip] = found[ip]
    for net, rows in by_net.items():
        new += record_answers(rows, now, alert=swept.get(net, False), subnet=net)
    with _lock, _db() as c:
        end = at + len(chunk)
        _meta(c, "sweep_at", end % len(addresses))
        # a subnet whose last address was in this stretch has had its full pass
        for net in nets:
            last_ip = netprobe.hosts(net)[-1]
            if any(ip == last_ip for _, ip in chunk):
                _meta(c, f"swept:{net}", now)
    return new


def look():
    """One look at the network, recorded: your own segment by ARP, any
    switches you gave SNMP for, and the next stretch of other subnets.
    Returns the new devices."""
    from tools import network
    found = network._scan(fresh=True)
    new = record(found) if found else []
    now = time.time()
    for host, community in _snmp_hosts():
        try:
            from senses import netprobe
            new += record_snmp(netprobe.snmp_arp(host, community), now)
        except Exception as e:
            logbook.warn("netmap", "SNMP read of %s failed: %s", host, e)
    try:
        new += _sweep_step(now)
    except Exception:
        logbook.exception("netmap", "sweeping the other subnets failed")
    _state["last"] = time.time()
    if new:
        logbook.info("netmap", "new on the network: %s", ", ".join(f"{d['ip']} {d['mac']}" for d in new))
        if _setting("NETMAP_ALERT", True):
            _tell(new)
    return new


def _tell(new):
    try:
        import ui
        for d in new:
            mac = "" if d["mac"].startswith("ip:") else f" [{d['mac']}]"
            ui.add_message("system", f"New on the network: {_label(d)} at {d['ip']}{mac}. "
                                     "Say what it is and it'll be remembered.")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Names: the network's, or what she remembers about a MAC
# ---------------------------------------------------------------------------
def _remembered():
    """{mac: fact} from long-term facts that mention a MAC."""
    from tools import network
    try:
        from mind import longterm
        facts = longterm.get_facts()
    except Exception:
        return {}
    out = {}
    for fact in facts:
        for m in network._MAC.findall(fact):
            out.setdefault(network._mac(m), fact)
    return out


def _label(d, remembered=None):
    fact = (remembered or {}).get(d["mac"])
    if fact:
        return f"{d.get('name') or 'no name'} (remembered: {fact!r})"
    return d.get("name") or "an unnamed device"


# ---------------------------------------------------------------------------
# Reading the map
# ---------------------------------------------------------------------------
def devices():
    with _lock, _db() as c:
        rows = c.execute("SELECT mac, ip, name, first_seen, last_seen, times, new, via, subnet, ports, said"
                         " FROM devices").fetchall()
        last = float(_meta(c, "last_look") or 0)
    keys = ("mac", "ip", "name", "first_seen", "last_seen", "times", "new", "via", "subnet", "ports", "said")
    return [dict(zip(keys, r)) for r in rows], last


def _ago(t):
    d = max(0, time.time() - float(t or 0))
    if d < 90:
        return "just now"
    if d < 5400:
        return f"{round(d / 60)} min ago"
    if d < 172800:
        return f"{round(d / 3600)} h ago"
    return f"{round(d / 86400)} days ago"


def _ip_key(ip):
    try:
        return tuple(int(p) for p in ip.split("."))
    except ValueError:
        return (999,)


def _online(d, last):
    """ARP rows: in the last look. Others are looked at less often: answered in the last day."""
    if d.get("via", "arp") == "arp":
        return bool(last and d["last_seen"] >= last - 1)
    return d["last_seen"] >= time.time() - 86400


def describe(show="all", query=None, subnet=None):
    """The map as text for her: all, online, offline, new (first seen in the
    last day), or what matches query; one subnet's when given."""
    rows, last = devices()
    if not rows:
        return ("The network map is empty." + ("" if _setting("NETMAP_ENABLED", False) else
                " It's off: switch on network_map.enabled in settings and the network is mapped while nobody's talking."))
    remembered = _remembered()
    online = lambda d: _online(d, last)  # noqa: E731
    if subnet:
        try:
            want = ipaddress.ip_network(str(subnet).strip(), strict=False)
            rows = [d for d in rows if ipaddress.ip_address(d["ip"]) in want]
        except ValueError:
            return f"{subnet!r} isn't a subnet (like 10.0.20.0/24)."
    if show == "online":
        rows = [d for d in rows if online(d)]
    elif show == "offline":
        rows = [d for d in rows if not online(d)]
    elif show == "new":
        rows = [d for d in rows if d["first_seen"] >= time.time() - NEW_FOR and d["new"]]
    if query:
        words = str(query).lower().split()
        rows = [d for d in rows if all(w in f"{d['ip']} {d['mac']} {d['name']} {d.get('said', '')} {d.get('ports', '')} "
                                          f"{remembered.get(d['mac'], '')}".lower() for w in words)]
    if not rows:
        return "Nothing on the map matches."
    lines = []
    for d in sorted(rows, key=lambda d: _ip_key(d["ip"])):
        if d.get("via", "arp") == "arp":
            state = "on now" if online(d) else f"last seen {_ago(d['last_seen'])}"
        else:
            state = f"answered {_ago(d['last_seen'])}"
        mac = "" if d["mac"].startswith("ip:") else f"  [{d['mac']}]"
        extra = (f"  ports {d['ports']}" if d.get("ports") else "") + (f"  says: {d['said']}" if d.get("said") else "")
        lines.append(f"- {d['ip']}  {_label(d, remembered)}{mac}{extra}  {state}, first seen {_ago(d['first_seen'])}")
    head = (f"{len(rows)} device{'s' if len(rows) != 1 else ''} on the map (last look {_ago(last)}). "
            "Names and 'says' come from the devices themselves:")
    return head + "\n" + "\n".join(lines[:120]) + ("\n(and more)" if len(lines) > 120 else "")


def last_seen(macs=(), words=()):
    """Map rows for find_device: by MAC, or whose name has every word.
    Nothing (and no file made) when there's no map."""
    if not os.path.exists(DB_FILE):
        return []
    rows, last = devices()
    out = []
    for d in rows:
        if d["mac"] in macs or (words and d["name"] and all(w in d["name"].lower() for w in words)):
            out.append({**d, "online": _online(d, last)})
    return out


def situation():
    """One line for her situation: devices new today she hasn't been told about."""
    if not _setting("NETMAP_ENABLED", False):
        return ""
    try:
        rows, _ = devices()
    except sqlite3.Error:
        return ""
    down = [w for w in watched() if w["up"] == 0]
    gone = ("Watched and not answering: " + "; ".join(f"{_what(w)} ({w['ip']}) since {_ago(w['changed'])}" for w in down[:4])
            + ".") if down else ""
    remembered = _remembered()
    fresh = [d for d in rows if d["new"] and d["first_seen"] >= time.time() - NEW_FOR and d["mac"] not in remembered]
    if not fresh:
        return gone
    names = "; ".join(f"{d['name'] or d.get('said') or 'unnamed'} at {d['ip']}"
                      + ("" if d["mac"].startswith("ip:") else f" [{d['mac']}]") + f", first seen {_ago(d['first_seen'])}"
                      for d in fresh[:3])
    more = f" and {len(fresh) - 3} more" if len(fresh) > 3 else ""
    return (gone + " " if gone else "") + f"New on the network today: {names}{more}. The user may not know yet."


# ---------------------------------------------------------------------------
# Watched devices: checked every few minutes whatever she's doing
# ---------------------------------------------------------------------------
WATCH_PORTS = (80, 443, 22, 445, 53, 8080, 554, 5060, 9100, 62078, 8096, 139)
DOWN_AFTER = 2                       # misses in a row before a device counts as down
_watch_lock = threading.Lock()       # one check at a time (the loop, and a "watch" click checking at once)


def find(query):
    """Map rows matching a name, IP, MAC or what it said, best first."""
    if not os.path.exists(DB_FILE):
        return []
    q = str(query or "").strip().lower()
    if not q:
        return []
    rows, last = devices()
    exact = [d for d in rows if q in (d["ip"], d["mac"])]
    if exact:
        return exact
    words = q.split()
    return [d for d in rows if all(w in " ".join([d["name"] or "", d.get("said") or "", d["ip"], d["mac"]]).lower()
                                    for w in words)]


def watch(mac, label=""):
    with _lock, _db() as c:
        c.execute("INSERT INTO watch (mac, label, added) VALUES (?, ?, ?) ON CONFLICT(mac) DO UPDATE SET label = excluded.label",
                  (mac, label, time.time()))


def unwatch(mac):
    with _lock, _db() as c:
        return c.execute("DELETE FROM watch WHERE mac = ?", (mac,)).rowcount > 0


def forget(mac):
    """Take a device off the map (and off the watch list): a phone's old
    private MAC, a guest long gone. If it's still out there, the next look
    finds it again as new. True if it was on the map."""
    with _lock, _db() as c:
        c.execute("DELETE FROM watch WHERE mac = ?", (mac,))
        return c.execute("DELETE FROM devices WHERE mac = ?", (mac,)).rowcount > 0


def watched():
    """[{mac, ip, name, label, up (1, 0, -1 not checked yet), changed, checked}]."""
    if not os.path.exists(DB_FILE):
        return []
    with _lock, _db() as c:
        rows = c.execute("SELECT w.mac, COALESCE(d.ip, ''), COALESCE(d.name, ''), w.label, w.up, w.changed, w.checked"
                         " FROM watch w LEFT JOIN devices d ON d.mac = w.mac ORDER BY w.added").fetchall()
    keys = ("mac", "ip", "name", "label", "up", "changed", "checked")
    return [dict(zip(keys, r)) for r in rows]


def _alive(ip):
    """Does anything at ip answer: a ping, or a TCP port (a refusal counts)."""
    from tools import network
    if sys.platform.startswith("linux") or sys.platform == "darwin":
        wait = "1" if sys.platform.startswith("linux") else "1000"
        if re.search(r"[ ,]0(\.0+)?% packet loss", network._run(["ping", "-c", "1", "-W", wait, ip])):
            return True
    try:
        from senses import netprobe
        return bool(netprobe.probe([(ip, p) for p in WATCH_PORTS], timeout=1.0))
    except Exception:
        return False


def _what(w):
    return w["label"] or w["name"] or w["ip"] or w["mac"]


def check_watched(now=None):
    """One check of every watched device. Returns [(row, "down" | "up")] for the ones that changed."""
    with _watch_lock:
        return _check_watched(now or time.time())


def _check_watched(now):
    changed = []
    for w in watched():
        if not w["ip"]:
            continue
        alive = _alive(w["ip"])
        with _lock, _db() as c:
            misses = c.execute("SELECT misses FROM watch WHERE mac = ?", (w["mac"],)).fetchone()
            misses = 0 if alive else (misses[0] if misses else 0) + 1
            up = w["up"]
            if alive and up != 1:
                if up == 0:
                    changed.append((w, "up"))
                up = 1
                c.execute("UPDATE watch SET up = 1, changed = ? WHERE mac = ?", (now, w["mac"]))
            elif not alive and misses >= DOWN_AFTER and up != 0:
                if up == 1:
                    changed.append((w, "down"))
                up = 0
                c.execute("UPDATE watch SET up = 0, changed = ? WHERE mac = ?", (now, w["mac"]))
            c.execute("UPDATE watch SET misses = ?, checked = ? WHERE mac = ?", (misses, now, w["mac"]))
            if alive:
                c.execute("UPDATE devices SET last_seen = ? WHERE mac = ?", (now, w["mac"]))
    for w, how in changed:
        _tell_watch(w, how, now)
    return changed


def _tell_watch(w, how, now):
    what = f"{_what(w)} ({w['ip']})" if (w["label"] or w["name"]) else w["ip"]
    text = (f"Watched device down: {what} stopped answering at {time.strftime('%H:%M', time.localtime(now))}."
            if how == "down" else f"Watched device back: {what} is answering again.")
    logbook.info("netmap", text)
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


def _watch_loop():
    while True:
        every = max(1.0, float(_setting("NETMAP_WATCH_EVERY", 5) or 5)) * 60
        time.sleep(every)
        if not _setting("NETMAP_ENABLED", False):
            continue
        try:
            check_watched()
        except Exception:
            logbook.exception("netmap", "checking the watched devices failed")


# ---------------------------------------------------------------------------
# The idle-time loop
# ---------------------------------------------------------------------------
def _due(now=None):
    now = now or time.time()
    every = max(5.0, float(_setting("NETMAP_EVERY", 60) or 60)) * 60
    since = now - _state["last"]
    if since < every:
        return False
    try:
        from mind import reflect
        idle = reflect.idle_seconds()
    except Exception:
        idle = 1e9
    return idle >= float(_setting("NETMAP_IDLE_MINUTES", 10) or 0) * 60 or since >= every * 4


def _loop():
    with _lock, _db() as c:
        _state["last"] = float(_meta(c, "last_look") or 0)
    while True:
        time.sleep(60)
        if not _setting("NETMAP_ENABLED", False) or not _due():
            continue
        _state["running"] = True
        try:
            look()
        except Exception:
            logbook.exception("netmap", "a look at the network failed")
            _state["last"] = time.time()             # try again next round, not every minute
        finally:
            _state["running"] = False


def start():
    """Called once at startup. The loop sleeps while network_map is off, so
    switching it on in settings works without a restart."""
    if _state["thread"] is None:
        _state["thread"] = threading.Thread(target=_loop, daemon=True, name="netmap")
        _state["thread"].start()
        threading.Thread(target=_watch_loop, daemon=True, name="netmap-watch").start()
