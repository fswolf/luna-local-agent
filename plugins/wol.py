"""Wake-on-LAN - switch on a computer on your network from a word.

    /wol on       her wake_device tool appears
    /wol off      it goes
    /wol          what she can wake

One tool while it's on:
    wake_device   sends the wake-up ("magic packet") to a computer by its
                  name, IP or MAC address, then watches for it to answer

Where the MAC comes from, first found wins:
    1. a MAC in what was asked ("wake aa:bb:cc:dd:ee:ff")
    2. plugins.wol.devices, your own names: {"tower": "aa:bb:cc:dd:ee:ff"}
    3. the network map (senses/netmap.py), which keeps the MAC of every
       machine it has seen while it was on
    4. a long-term fact with a MAC in it ("the NAS has MAC ...")

The machine has to be plugged in by cable, with Wake-on-LAN turned on in
its own settings (BIOS, network card). Almost nothing wakes over Wi-Fi.

Waking a machine changes nothing on it, so nobody is asked: your own
conversation, a station, Discord and scheduled jobs ("wake the NAS at 2
for the backup"; it's in the scheduler's default job_tools) all just send it. Stream chat can't reach it
(core/chatroom.py's tool ceiling). The packet only goes to private
network addresses.

    "wol": {
        "enabled": false,
        "devices": {}        # "name": "MAC", for machines the map hasn't seen
    }
"""
import ipaddress
import re
import socket
import time

import config
from core import logbook, turnctx

NAME = "wol"
SUMMARY = "wake computers on your network (Wake-on-LAN)"
TITLE = "Wake-on-LAN"

PORT = 9                      # the usual Wake-on-LAN port ("discard")
WAIT_SECONDS = 30             # how long to watch for it to answer
CHECK_EVERY = 3
_MAC = re.compile(r"\b([0-9a-f]{2}(?:[:-][0-9a-f]{2}){5})\b", re.I)
# said around a name, not part of one: "the unraid box" is the map's "unraid-tower" once they're gone
# the MAC prefixes virtual machines get: a magic packet can't start one
_VMS = {"52:54:00": "QEMU/KVM", "08:00:27": "VirtualBox", "00:0c:29": "VMware", "00:50:56": "VMware",
        "00:05:69": "VMware", "00:16:3e": "Xen", "00:15:5d": "Hyper-V"}
_FILLER = {"the", "my", "our", "a", "box", "machine", "computer", "pc", "please"}

_running = False


class Cant(Exception):
    """Why it can't wake it, in words she can pass on as they are."""


def settings():
    raw = config.plugin_settings(NAME).get("devices") or {}
    devices = {}
    if isinstance(raw, dict):
        for name, mac in raw.items():
            m = _MAC.search(str(mac or ""))
            if m:
                devices[str(name).strip()] = _norm(m.group(1))
    return {"devices": devices}


def _norm(mac):
    return mac.lower().replace("-", ":")


def packet(mac):
    """The magic packet: six bytes of FF, then the MAC sixteen times."""
    return b"\xff" * 6 + bytes.fromhex(_norm(mac).replace(":", "")) * 16


def _broadcasts(ip):
    """Where to send it: everyone on the network, and the device's own /24's broadcast
    (some routers pass only that one)."""
    out = ["255.255.255.255"]
    try:
        if ip and ipaddress.ip_address(ip).is_private:
            out.append(str(ipaddress.ip_network(f"{ip}/24", strict=False).broadcast_address))
    except ValueError:
        pass
    return out


def send(mac, ip=""):
    """Sent to each address; only if none of them took it is that an error (one network
    unreachable shouldn't stop the other)."""
    data, failed, sent = packet(mac), None, 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for where in _broadcasts(ip):
            try:
                s.sendto(data, (where, PORT))
                sent += 1
            except OSError as e:
                failed = e
    if not sent and failed:
        raise failed


# ---------------------------------------------------------------------------
# Which device
# ---------------------------------------------------------------------------
def _vm(mac):
    return _VMS.get(_norm(mac)[:8], "")


def _ask_them():
    """What to do about a machine she has no MAC for. Not a search: it's off, so nothing answers one
    (2026-12-31: "wake the Xbox" ran three network hunts and used up her rounds)."""
    user = getattr(config, "USER_NAME", "") or "the user"
    return ("A machine that's switched off can't be found by searching the network, so don't search for it: "
            f"ask {user} for its MAC address, or to add it to plugins.wol.devices.")


def _map():
    try:
        from senses import netmap
        rows, _ = netmap.devices()
        return [r for r in rows if r.get("mac")], netmap
    except Exception:
        return [], None


def _ip_of(mac, rows):
    return next((r["ip"] for r in rows if r.get("mac") == mac and r.get("ip")), "")


def find(query):
    """(label, mac, last ip or ''). Raises Cant when it's unknown or could be more than one."""
    q = str(query or "").strip()
    if not q:
        raise Cant("Say which device: its name, IP or MAC address.")
    rows, netmap = _map()
    m = _MAC.search(q)
    if m:
        mac = _norm(m.group(1))
        return mac, mac, _ip_of(mac, rows)
    low = q.lower()
    own = settings()["devices"]
    exact = [n for n in own if n.lower() == low]
    part = [n for n in own if low in n.lower()]
    if exact or len(part) == 1:
        name = (exact or part)[0]
        return name, own[name], _ip_of(own[name], rows)
    if len(part) > 1:
        raise Cant(f'"{q}" could be more than one device: {", ".join(part)}. Say which.')
    hits = [r for r in (netmap.find(q) if netmap else []) if r.get("mac")]
    bare = " ".join(w for w in low.split() if w not in _FILLER)
    if not hits and netmap and bare and bare != low:
        hits = [r for r in netmap.find(bare) if r.get("mac")]
        low = bare
    if not hits and netmap:                              # a fact that names it: "the NAS has MAC ..."
        facts = netmap._remembered()
        macs = [mac for mac, fact in facts.items() if all(w in fact.lower() for w in low.split())]
        hits = [r for r in rows if r["mac"] in macs] or [{"mac": mac, "ip": "", "name": ""} for mac in macs]
    if len(hits) == 1:
        h = hits[0]
        return (h.get("name") or h["mac"]), h["mac"], h.get("ip") or ""
    if len(hits) > 1:
        names = [h.get("name") or h["mac"] for h in hits]
        raise Cant(f'"{q}" could be more than one device: {", ".join(names)}. Say which.')
    try:
        ipaddress.ip_address(q)
        raise Cant(f"I don't know the MAC address of {q}. " + _ask_them())
    except ValueError:
        pass
    raise Cant(f'No device called "{q}" that I know the MAC address of. ' + _ask_them())


def _up(ip):
    try:
        from senses import netmap
        return bool(ip) and netmap._alive(ip)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def _wake_device(device):
    try:
        label, mac, ip = find(device)
    except Cant as e:
        return str(e)
    from tools import network

    if _vm(mac):
        return (f"{label} is a virtual machine: Wake-on-LAN can't start it. "
                "Start it from the machine it runs on (Unraid's VMs page, or virsh start).")
    wifi = " (a private Wi-Fi address: Wake-on-LAN almost never works over Wi-Fi)" if network._note(mac) else ""
    if ip and _up(ip):
        logbook.info(NAME, "%s is already on at %s: nothing sent", label, ip)
        return f"{label} is already on: it's answering at {ip}."
    try:
        send(mac, ip)
    except OSError as e:
        logbook.warn(NAME, "sending the wake-up to %s failed: %s", mac, e)
        return f"Couldn't send the wake-up: {e}"
    turn = turnctx.current()
    logbook.info(NAME, "%swake-up sent to %s (%s)%s", f"job {turn.job}: " if turn.job else "", label, mac,
                 f", watching {ip}" if ip else "")
    sent = f"Sent the wake-up to {label}" + (f" ({mac})" if label != mac else "") + wifi
    if not ip:
        return f"{sent}. I don't know its address, so I can't tell whether it came on."
    started = time.monotonic()
    for _ in range(WAIT_SECONDS // CHECK_EVERY):        # a deadline, and a count: each check can take a second or two
        if time.monotonic() - started >= WAIT_SECONDS:
            break
        time.sleep(CHECK_EVERY)
        if _up(ip):
            return f"{sent}. It's up: answering at {ip} after {time.monotonic() - started:.0f} s."
    return (f"{sent}. It hasn't answered in {WAIT_SECONDS} s: it may still be starting up, "
            "or Wake-on-LAN may be off on it.")


def _register_tools():
    import tools

    tools.register_external(
        "wake_device",
        "Wake a computer on the home network (Wake-on-LAN), by its name, IP or MAC address. "
        "It has to be plugged in, with Wake-on-LAN turned on in its own settings.",
        {"device": {"type": "string",
                    "description": 'The device\'s name, IP or MAC address, like "unraid tower" or 192.168.0.20.'}},
        required=("device",), run=_wake_device, group="Wake-on-LAN",
        available=running, why=lambda: "Wake-on-LAN is off - /wol on",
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
    global _running
    _running = True
    own, (rows, _) = settings()["devices"], _map()
    return True, f"Wake-on-LAN is on: {len(own)} named here, {len(rows)} on the network map with a MAC"


def stop():
    global _running
    _running = False
    return True, "Wake-on-LAN is off"


def status():
    lines = [f"wol: {'on' if _running else 'off'}"]
    own = settings()["devices"]
    rows, _ = _map()
    for name, mac in own.items():
        lines.append(f"  {name}  {mac}  (plugins.wol.devices)" + ("  (a virtual machine: can't be woken)" if _vm(mac) else ""))
    seen = set(own.values())
    for r in sorted(rows, key=lambda r: (r.get("name") or "~", r["mac"])):
        if r["mac"] not in seen:
            lines.append(f"  {r.get('name') or 'no name'}  {r['mac']}  last at {r.get('ip') or '?'}"
                         + ("  (a virtual machine: can't be woken)" if _vm(r["mac"]) else ""))
    if len(lines) == 1:
        lines.append("  nothing yet: turn on the network map (network_map.enabled), or add plugins.wol.devices")
    return "\n".join(lines)


_register_tools()
