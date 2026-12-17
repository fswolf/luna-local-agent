"""The network map, as a page: every device on it, grouped by subnet.

At /network/ on the live monitor (her menu's Network, shown while
network_map.enabled is on). A picture of the map (this computer in the
middle, a hub per subnet, a dot per device) and a card per device: its
name, address, MAC, what answered on it, and when it was first and last
seen. "Look now" runs one look straight away (senses/netmap.py).
"""
import ipaddress
import json
import os
import secrets
import threading
import time

import config

NAME = "network"
KEY = secrets.token_urlsafe(24)       # this run's; a POST without it is refused
PORT_NAMES = {21: "ftp", 22: "ssh", 23: "telnet", 80: "http", 443: "https", 445: "smb", 554: "rtsp",
              3389: "rdp", 5060: "sip", 8080: "http", 8443: "https", 9100: "printer"}
_looking = {"on": False, "started": 0.0}


_nets_cache = {"at": 0.0, "nets": []}


def _nets():
    """[(network, label)]: this computer's own networks, then the others it looks at.
    Kept a minute: the page asks every 10 seconds, and each answer runs `ip`."""
    if time.monotonic() - _nets_cache["at"] < 60 and _nets_cache["nets"]:
        return _nets_cache["nets"]
    _nets_cache.update(at=time.monotonic(), nets=_read_nets())
    return _nets_cache["nets"]


def _read_nets():
    from senses import netmap
    from tools import network

    own = [n for _, n in network._local_nets(network._my_ip())]
    out = [(n, "your network") for n in own]
    try:
        out += [(n, "swept") for n in netmap._sweep_nets()]
    except Exception:
        pass
    return out


def listing():
    from senses import netmap
    from tools import network

    enabled = bool(getattr(config, "NETMAP_ENABLED", False))
    if not os.path.exists(netmap.DB_FILE):
        return {"enabled": enabled, "looking": _looking["on"], "me": "", "last_look": 0, "subnets": [], "devices": []}
    rows, last = netmap.devices()
    remembered = netmap._remembered()
    watching = {w["mac"]: w for w in netmap.watched()}
    nets = _nets()
    groups = {str(n): {"net": str(n), "label": label, "count": 0, "online": 0} for n, label in nets}
    devices = []
    for d in rows:
        try:
            ip = ipaddress.ip_address(d["ip"])
        except ValueError:
            continue
        net = next((str(n) for n, _ in nets if ip in n), None) or d.get("subnet") or str(ipaddress.ip_network(f"{ip}/24", strict=False))
        g = groups.setdefault(net, {"net": net, "label": "seen", "count": 0, "online": 0})
        online = netmap._online(d, last)
        g["count"] += 1
        g["online"] += int(online)
        ports = [int(p) for p in (d.get("ports") or "").split(",") if p.strip().isdigit()]
        devices.append({
            "mac": "" if d["mac"].startswith("ip:") else d["mac"], "ip": d["ip"], "name": d.get("name") or "",
            "remembered": remembered.get(d["mac"], ""), "net": net, "via": d.get("via") or "arp",
            "online": online, "new": bool(d.get("new")) and d["first_seen"] > time.time() - netmap.NEW_FOR,
            "first_seen": d["first_seen"], "last_seen": d["last_seen"], "seen": netmap._ago(d["last_seen"]),
            "ports": [{"port": p, "name": PORT_NAMES.get(p, str(p))} for p in ports], "said": d.get("said") or "",
            "key": d["mac"], "watched": d["mac"] in watching,
            "watch": ({"up": watching[d["mac"]]["up"], "label": watching[d["mac"]]["label"],
                       "since": netmap._ago(watching[d["mac"]]["changed"]) if watching[d["mac"]]["changed"] else ""}
                      if d["mac"] in watching else None),
        })
    devices.sort(key=lambda x: netmap._ip_key(x["ip"]))
    subnets = sorted((g for g in groups.values() if g["count"] or g["label"] == "your network"),
                     key=lambda g: (g["label"] != "your network", netmap._ip_key(g["net"].split("/")[0])))
    return {"enabled": enabled, "looking": _looking["on"], "me": network._my_ip() or "",
            "last_look": last, "last_seen": netmap._ago(last) if last else "never", "subnets": subnets, "devices": devices}


def _look():
    from senses import netmap
    try:
        netmap.look()
    finally:
        _looking["on"] = False


def _act(data):
    if data.get("do") == "forget":
        from senses import netmap
        key = str(data.get("key_of") or "")
        return (True, "forgotten: off the map until it's seen again") if key and netmap.forget(key) \
            else (False, "that device isn't on the map")
    if data.get("do") in ("watch", "unwatch"):
        from senses import netmap
        key = str(data.get("key_of") or "")
        if data["do"] == "unwatch":
            return (True, "stopped watching it") if key and netmap.unwatch(key) else (False, "it wasn't watched")
        if not key or not any(d["mac"] == key for d in netmap.devices()[0]):
            return False, "that device isn't on the map"
        if data["do"] == "watch":
            netmap.watch(key, str(data.get("label") or "")[:60])
            threading.Thread(target=netmap.check_watched, daemon=True, name="netmap-watch-now").start()
            return True, "watching it: checked every few minutes, and you're told when it goes down or comes back"
    if data.get("do") == "look":
        if not getattr(config, "NETMAP_ENABLED", False):
            return False, "the network map is off (network_map.enabled in settings)"
        if _looking["on"]:
            return True, "already looking"
        _looking.update(on=True, started=time.time())
        threading.Thread(target=_look, daemon=True, name="netmap-look-now").start()
        return True, "looking now: the page fills in as it finds things"
    return False, "unknown action"


def handle(method, sub, body):
    sub = sub or "/"
    if method == "GET" and sub == "/":
        return 200, "text/html; charset=utf-8", PAGE.replace("__KEY__", KEY)
    if method == "GET" and sub == "/api":
        return 200, "application/json", json.dumps(listing())
    if method == "POST" and sub == "/api":
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict) or not secrets.compare_digest(str(data.get("key", "")), KEY):
            return 403, "application/json", json.dumps({"ok": False, "message": "this page is out of date - reload it"})
        ok, message = _act(data)
        return 200, "application/json", json.dumps({"ok": bool(ok), "message": message})
    return 404, "text/plain; charset=utf-8", "not found"


def register():
    from web import livefeed

    livefeed.add_page(NAME, "network", lambda method, sub, body: handle(method, sub, body),
                      visible=lambda: bool(getattr(config, "NETMAP_ENABLED", False)))


def _web_page(name):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), encoding="utf-8") as f:
        return f.read()


PAGE = _web_page("network.html")
