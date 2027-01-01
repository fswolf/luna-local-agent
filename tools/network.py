"""find_device and scan_network: machines on your own network, by name.

    > "Find the Unraid server."
    > "What's the address of my MewNix desktop?"
    > "What's on the network?"

Nothing here needs root, nmap or a new package. Addresses come from what
the computer already knows and a few quiet lookups:

1. The neighbor (ARP) table: `ip neigh`, or `arp -a` on macOS and Windows.
2. A wake-up pass over your own network (each interface's own netmask, up to
   a /20): one empty UDP packet to each address
   makes the kernel ask "who has this IP?", and every machine that's on
   answers that, even the ones that ignore ping. Nothing is port scanned.
3. Names: name.local (mDNS: Unraid, Macs, avahi desktops, printers), the
   router's DNS, and reverse lookups of what answered: the router's DNS, and
   each machine asked directly over mDNS what it calls itself (the router
   rarely knows "UnraidTower.local"; the tower does).

Remembering is long-term memory, not a list in config: when she finds
something she offers to save a fact like "Ryan's Unraid server has MAC
aa:bb:cc:dd:ee:ff", and next time that MAC is matched wherever DHCP has
moved it. MACs don't change; IPs do.

Only private addresses (192.168, 10, 172.16-31) are ever touched.
Device names are written by whoever set the device up, so they are
cleaned down to plain characters before the model sees them.
"""
import concurrent.futures as futures
import ipaddress
import random
import html
import re
import select
import socket
import struct
import subprocess
import sys
import time

from . import tool

_MAC = re.compile(r"\b([0-9a-f]{1,2}(?:[:-][0-9a-f]{1,2}){5})\b", re.I)
_IP = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")
_last = {"at": 0.0, "found": {}}     # one scan is reused for a minute


def _mac(text):
    """aa:bb:cc:dd:ee:ff, from any of the ways systems print one."""
    parts = re.split(r"[:-]", text.strip().lower())
    return ":".join(p.zfill(2) for p in parts) if len(parts) == 6 else ""


def _private(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False

    return a.version == 4 and a.is_private and not (a.is_loopback or a.is_link_local or a.is_multicast)


def _clean(name):
    """A device's own name, made safe to show the model. Entities decoded first: a TV's UPnP
    description says 43&quot; Crystal UHD, and stripping the & and ; left "43quot"."""
    name = re.sub(r"[^A-Za-z0-9._ -]", "", html.unescape(str(name or "")))
    return re.sub(r" {2,}", " ", name)[:48].strip(" .")


def _run(cmd):
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=5, creationflags=flags).stdout
    except Exception:
        return ""


def _neighbors():
    """{ip: mac} the computer already knows."""
    out = {}

    if sys.platform.startswith("linux"):
        text = _run(["ip", "-4", "neigh"])

        for line in text.splitlines():
            ip, mac = _IP.search(line), re.search(r"lladdr\s+(\S+)", line)

            if ip and mac and "FAILED" not in line and "INCOMPLETE" not in line:
                out[ip.group(1)] = _mac(mac.group(1))

        if not text:                                   # no iproute2: the kernel's own table
            try:
                with open("/proc/net/arp", encoding="utf-8") as f:
                    for line in f.read().splitlines()[1:]:
                        bits = line.split()
                        if len(bits) >= 4 and bits[3] != "00:00:00:00:00:00":
                            out[bits[0]] = _mac(bits[3])
            except OSError:
                pass
    else:                                              # macOS and Windows
        for line in _run(["arp", "-a"]).splitlines():
            ip, mac = _IP.search(line), _MAC.search(line)

            if ip and mac:
                out[ip.group(1)] = _mac(mac.group(1))

    return {ip: mac for ip, mac in out.items()
            if _private(ip) and mac and mac != "ff:ff:ff:ff:ff:ff" and not mac.startswith("01:00:5e")}


def _my_ip():
    """This computer's LAN address. Connecting a UDP socket sends nothing;
    it only asks the OS which interface it would use."""
    for probe in ("192.168.0.1", "10.0.0.1", "172.16.0.1"):
        try:
            # `with`: a connect that raised (no route) used to leave it open.
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((probe, 9))
                ip = s.getsockname()[0]

            if _private(ip):
                return ip
        except OSError:
            pass

    return ""


# Interfaces that aren't the network you're on: containers, VMs' bridges,
# VPN tunnels (no ARP across those).
_SKIP_IF = re.compile(r"^(lo|docker|br-|veth|virbr|vnet|tun|tap|wg|tailscale|zt|cni|flannel|podman|lxc|lxd|incus)")
_WIDEST = 20          # a bigger subnet is looked at as the /20 around this computer


def _local_nets(mine=""):
    """[(this computer's address, its network)] for each real interface, with
    its own netmask (Linux); elsewhere the /24 around mine."""
    out = []
    if sys.platform.startswith("linux"):
        for line in _run(["ip", "-4", "-o", "addr", "show"]).splitlines():
            m = re.search(r"^\d+:\s+(\S+)\s+inet\s+(\d+\.\d+\.\d+\.\d+)/(\d+)", line)
            if not m or _SKIP_IF.match(m.group(1)) or not _private(m.group(2)):
                continue
            ip, prefix = m.group(2), max(int(m.group(3)), _WIDEST)
            if prefix >= 31:
                continue
            net = ipaddress.ip_network(f"{ip}/{prefix}", strict=False)
            if all(net != n for _, n in out):
                out.append((ip, net))
    if not out and mine:
        out.append((mine, ipaddress.ip_network(mine + "/24", strict=False)))
    return out


def _wake(nets):
    """One empty UDP packet to every address on our own networks, so the
    kernel ARPs for each and the neighbor table fills in. Then a moment
    for the answers to arrive."""
    if isinstance(nets, str):                          # one address: its /24
        nets = [(nets, ipaddress.ip_network(nets + "/24", strict=False))]
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    try:
        for mine, net in nets:
            for host in net.hosts():
                if str(host) != mine:
                    try:
                        s.sendto(b"", (str(host), 9))      # 9 = discard
                    except OSError:
                        pass
    finally:
        s.close()

    time.sleep(2.0)


def _reverse(ips):
    """{ip: name} from reverse DNS, all at once, given three seconds."""
    names = {}
    pool = futures.ThreadPoolExecutor(max_workers=32)
    jobs = {pool.submit(socket.gethostbyaddr, ip): ip for ip in ips}

    try:
        for job in futures.as_completed(jobs, timeout=3):
            try:
                name = _clean(job.result()[0])
                if name and not _IP.fullmatch(name):
                    names[jobs[job]] = name
            except Exception:
                pass
    except futures.TimeoutError:
        pass

    pool.shutdown(wait=False, cancel_futures=True)
    return names


# ---------------------------------------------------------------------------
# mDNS: asking each machine its own name
# ---------------------------------------------------------------------------
def _read_name(packet, at, depth=0):
    """A DNS name from a packet, following compression pointers. (name, next offset)."""
    labels, end = [], None
    while at < len(packet) and depth < 20:
        n = packet[at]
        if n == 0:
            at += 1
            break
        if n & 0xC0 == 0xC0:                    # a pointer to a name earlier in the packet
            if at + 1 >= len(packet):
                return "", len(packet)
            if end is None:
                end = at + 2
            at = ((n & 0x3F) << 8) | packet[at + 1]
            depth += 1
            continue
        labels.append(packet[at + 1:at + 1 + n].decode("utf-8", "replace"))
        at += 1 + n
    return ".".join(labels), (end if end is not None else at)


def _ptr_query(ip, qid):
    """A PTR question for ip's reverse name, asking for a unicast answer (QU bit)."""
    name = b"".join(bytes([len(p)]) + p.encode() for p in (list(reversed(ip.split("."))) + ["in-addr", "arpa"]))
    return struct.pack(">HHHHHH", qid, 0, 1, 0, 0, 0) + name + b"\x00" + struct.pack(">HH", 12, 0x8001)


def _ptr_answer(packet, qid):
    """The name in a reply to our PTR question, or ''."""
    try:
        rid, _flags, qd, an = struct.unpack(">HHHH", packet[:8])
        if rid != qid or not an:
            return ""
        at = 12
        for _ in range(qd):
            _n, at = _read_name(packet, at)
            at += 4
        for _ in range(an):
            _n, at = _read_name(packet, at)
            rtype, _cls, _ttl, size = struct.unpack(">HHIH", packet[at:at + 10])
            at += 10
            if rtype == 12:
                return _read_name(packet, at)[0]
            at += size
    except (struct.error, IndexError):
        pass
    return ""


def _mdns_names(ips, wait=1.5):
    """{ip: name} from asking each machine directly, over mDNS, what it's called:
    one small question each to port 5353, answers collected for `wait` seconds.
    Unraid, Macs, Linux desktops running avahi and most printers answer."""
    names = {}
    if not ips:
        return names
    qid = random.randint(1, 0xFFFF)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return names
    try:
        s.setblocking(False)
        for ip in ips:
            try:
                s.sendto(_ptr_query(ip, qid), (ip, 5353))
            except OSError:
                pass
        end = time.monotonic() + wait
        while time.monotonic() < end and len(names) < len(ips):
            ready, _w, _x = select.select([s], [], [], max(0.0, end - time.monotonic()))
            if not ready:
                break
            try:
                packet, (ip, _port) = s.recvfrom(4096)
            except OSError:
                continue
            name = _clean(_ptr_answer(packet, qid))
            if ip in ips and name and not _IP.fullmatch(name):
                names[ip] = name
    finally:
        s.close()
    return names


def _nbstat_query(qid):
    """A NetBIOS node status request for "*": what a machine calls itself on SMB."""
    name = b"*" + b"\0" * 15
    enc = bytes(c for ch in name for c in (0x41 + (ch >> 4), 0x41 + (ch & 0x0F)))
    return struct.pack(">HHHHHH", qid, 0, 1, 0, 0, 0) + b"\x20" + enc + b"\0" + struct.pack(">HH", 0x21, 1)


def _nbstat_answer(packet, qid):
    """The machine's own name from a node status reply, or ""."""
    try:
        if len(packet) < 57 or struct.unpack(">H", packet[:2])[0] != qid:
            return ""
        count, at = packet[56], 57
        for _ in range(count):
            entry = packet[at:at + 18]
            at += 18
            if len(entry) < 18:
                break
            flags = struct.unpack(">H", entry[16:18])[0]
            if entry[15] == 0x00 and not flags & 0x8000:          # a workstation name, not a group
                return entry[:15].decode("ascii", "ignore").strip()
    except (struct.error, IndexError):
        pass
    return ""


def _netbios_names(ips, wait=1.2):
    """{ip: name} from NetBIOS (UDP 137): Windows machines, Samba shares and
    most NAS boxes answer with their own name."""
    names = {}
    if not ips:
        return names
    qid = random.randint(1, 0xFFFF)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return names
    try:
        s.setblocking(False)
        for ip in ips:
            try:
                s.sendto(_nbstat_query(qid), (ip, 137))
            except OSError:
                pass
        end = time.monotonic() + wait
        while time.monotonic() < end and len(names) < len(ips):
            ready, _w, _x = select.select([s], [], [], max(0.0, end - time.monotonic()))
            if not ready:
                break
            try:
                packet, (ip, _port) = s.recvfrom(4096)
            except OSError:
                continue
            name = _clean(_nbstat_answer(packet, qid))
            if ip in ips and name:
                names[ip] = name
    finally:
        s.close()
    return names


def _ssdp_names(ips, wait=2.0):
    """{ip: name} from UPnP: one SSDP search, then each answering device's own
    description (its friendlyName). Smart TVs, Chromecasts, printers, NAS
    boxes and routers say what they are this way."""
    want = set(ips)
    places = {}
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return {}
    try:
        s.setblocking(False)
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
               "MX: 1\r\nST: upnp:rootdevice\r\n\r\n").encode()
        try:
            s.sendto(msg, ("239.255.255.250", 1900))
        except OSError:
            return {}
        end = time.monotonic() + wait
        while time.monotonic() < end:
            ready, _w, _x = select.select([s], [], [], max(0.0, end - time.monotonic()))
            if not ready:
                break
            try:
                packet, (ip, _port) = s.recvfrom(4096)
            except OSError:
                continue
            m = re.search(rb"(?im)^location:\s*(http://([\d.]+)(?::\d+)?/\S*)", packet)
            if ip in want and m and m.group(2).decode() == ip and ip not in places:
                places[ip] = m.group(1).decode()
    finally:
        s.close()

    def fetch(item):
        import urllib.request
        ip, url = item
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # on the LAN: never through a proxy
            with opener.open(url, timeout=1.5) as r:
                body = r.read(65536).decode("utf-8", "ignore")
        except Exception:
            return ip, ""
        m = re.search(r"<friendlyName>([^<]+)</friendlyName>", body)
        return ip, _clean(m.group(1)) if m else ""

    names = {}
    if places:
        with futures.ThreadPoolExecutor(max_workers=8) as pool:
            for ip, name in pool.map(fetch, list(places.items())[:40]):
                if name:
                    names[ip] = name
    return names


def _resolve(name):
    """name -> IPs, via the router's DNS and mDNS (.local)."""
    base = re.sub(r"[^a-z0-9.-]", "", name.lower().replace(" ", "-")).strip(".")
    tries = [base] if base.endswith(".local") else [base, base + ".local"]
    found = {}

    def look(host):
        try:
            return host, {a[4][0] for a in socket.getaddrinfo(host, None, socket.AF_INET)}
        except OSError:
            return host, set()

    if not base:
        return found

    pool = futures.ThreadPoolExecutor(max_workers=2)

    try:
        for job in futures.as_completed([pool.submit(look, h) for h in tries], timeout=4):
            host, ips = job.result()
            for ip in ips:
                if _private(ip):
                    found.setdefault(ip, host)
    except futures.TimeoutError:
        pass

    pool.shutdown(wait=False, cancel_futures=True)
    return found


def _scan(fresh=False):
    """{ip: {"mac", "name"}} for everything on the LAN."""
    if not fresh and time.monotonic() - _last["at"] < 60 and _last["found"]:
        return _last["found"]

    mine = _my_ip()
    nets = _local_nets(mine)

    if nets:
        _wake(nets)

    table = _neighbors()
    ips = list(table) + ([mine] if mine else [])
    lan = [ip for ip in table if _private(ip)]
    with futures.ThreadPoolExecutor(max_workers=4) as pool:
        dns, mdns = pool.submit(_reverse, ips), pool.submit(_mdns_names, lan)
        nb, upnp = pool.submit(_netbios_names, lan), pool.submit(_ssdp_names, lan)
        names = dns.result()
        for ip, name in mdns.result().items():
            if not names.get(ip) or names[ip] == "_gateway":
                names[ip] = name            # what it calls itself beats what the router guessed
            elif name.lower().split(".")[0] not in names[ip].lower():
                names[ip] = f"{names[ip]} / {name}"
        # still nothing: its SMB name, then what it calls itself over UPnP ("[TV] Samsung 5 Series")
        for found_names in (nb.result(), upnp.result()):
            for ip, name in found_names.items():
                if not names.get(ip):
                    names[ip] = name
                elif names[ip] == "_gateway":
                    names[ip] = f"_gateway / {name}"
    found = {ip: {"mac": mac, "name": names.get(ip, "")} for ip, mac in table.items()}

    if mine:
        found[mine] = {"mac": "", "name": (names.get(mine) or _clean(socket.gethostname())) + " (this computer)"}

    _last.update(at=time.monotonic(), found=found)
    return found


def _note(mac):
    """Phones and laptops on Wi-Fi often use a made-up MAC per network."""
    try:
        return " (private Wi-Fi address, may change)" if int(mac.split(":")[0], 16) & 2 else ""
    except (ValueError, IndexError):
        return ""


def _remembered(words):
    """MACs and IPs from long-term memory facts that mention these words."""
    try:
        from mind import longterm

        facts = longterm.get_facts()
    except Exception:
        return []

    hits = []

    for fact in facts:
        low = fact.lower()

        if words and all(w in low for w in words):
            for m in _MAC.findall(fact):
                hits.append(("mac", _mac(m), fact))
            for ip in _IP.findall(fact):
                if _private(ip):
                    hits.append(("ip", ip, fact))

    return hits


def _owner():
    """'Shannon's' for the example fact, or 'The user's'."""
    try:
        import config

        return f"{config.USER_NAME}'s" if config.USER_NAME else "The user's"
    except Exception:
        return "The user's"


def _row(ip, info):
    name = info.get("name") or "no name"
    mac = info.get("mac") or ""
    return f"- {ip}  {name}" + (f"  [{mac}]{_note(mac)}" if mac else "")


@tool(
    "find_device",
    "Find a machine on the user's home network and give its IP address: by name ('unraid', "
    "'my desktop', 'the printer') or by MAC address. Checks what has been remembered first, then "
    "the network's own names (.local, the router), then looks around the local network.",
    {
        "name": {"type": "string", "description": "What the user calls it, a hostname, or a MAC address."},
    },
    required=("name",),
)
def _find_device(name):
    name = str(name or "").strip()
    asked_mac = _MAC.search(name)
    # "local", "lan" and "home" are the end of a hostname, not part of what it's called:
    # unraid.local is found as UnraidTower.local, by "unraid"
    words = [w for w in re.findall(r"[a-z0-9]+", name.lower())
             if w not in {"my", "the", "a", "server", "pc", "computer", "box", "machine", "local", "lan", "home"}] or \
        re.findall(r"[a-z0-9]+", name.lower())

    lines = []
    want_macs = {_mac(asked_mac.group(1))} if asked_mac else set()

    # 1. Long-term memory: a remembered MAC finds it wherever it has moved.
    for kind, value, fact in ([] if asked_mac else _remembered(words)):
        if kind == "mac":
            want_macs.add(value)
        else:
            lines.append(f"- {value}  remembered: {fact!r} (not checked)")

    # 2. Its own name on the network: as given when it's a hostname (unraidtower.local),
    #    then the words together, then each word ("mewnix desktop" -> mewnix).
    if not asked_mac:
        host = [name] if re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", name) else []
        for guess in dict.fromkeys(host + [" ".join(words) or name] + [w for w in words if len(w) > 2]):
            for ip, host in _resolve(guess).items():
                if not any(l.startswith(f"- {ip} ") for l in lines):
                    lines.append(f"- {ip}  {host}  (answers to that name)")

    # 3. Look around.
    found = _scan(fresh=bool(want_macs) and not lines)

    for ip, info in sorted(found.items(), key=lambda kv: tuple(int(p) for p in kv[0].split("."))):
        by_mac = info["mac"] in want_macs
        by_name = words and all(w in info["name"].lower().replace("-", "") or w in info["name"].lower()
                                for w in words)

        if by_mac or (by_name and not asked_mac):
            row = _row(ip, info) + ("  (remembered MAC)" if by_mac and not asked_mac else "")
            if not any(l.startswith(f"- {ip} ") for l in lines):
                lines.append(row)

    # 4. The network map (senses/netmap.py), for what's off right now.
    try:
        from senses import netmap
        for d in netmap.last_seen(want_macs, [] if asked_mac else words):
            if not d["online"] and not any(l.startswith(f"- {d['ip']} ") for l in lines):
                lines.append(f"- {d['ip']}  {d['name'] or 'no name'}  [{d['mac']}]  (not answering now; on the "
                             f"network map, last seen {netmap._ago(d['last_seen'])} at that address)")
    except Exception:
        pass

    if not lines:
        if want_macs:
            return (f"Remembered MAC {', '.join(sorted(want_macs))} for {name!r}, but nothing with that MAC "
                    "answered just now. It may be off or asleep.")

        return (f"Nothing on the network calls itself {name!r}. If that's a program (Jellyfin, Plex, "
                "Home Assistant) rather than a machine, it runs on one, often the home server: look for "
                "that instead. Otherwise run scan_network to see everything that's on, and ask the user "
                "which one it is.")

    remember = "" if want_macs else (
        " If the user confirms which one it is, offer to remember it with remember_fact, including its "
        f"MAC address (e.g. \"{_owner()} Unraid server has MAC aa:bb:cc:dd:ee:ff\"), so it's found even after "
        "its IP changes.")

    return "\n".join(lines) + ("\n" + remember.strip() if remember else "")


@tool(
    "scan_network",
    "List the machines on the user's home network right now: IP address, name if it has one, MAC. "
    "Takes a few seconds. Use find_device instead when looking for one machine by name.",
    {},
)
def _scan_network():
    found = _scan(fresh=True)

    if not found:
        return "Couldn't see the local network from here (no LAN address, or the neighbor table is empty)."

    rows = [_row(ip, info) for ip, info in
            sorted(found.items(), key=lambda kv: tuple(int(p) for p in kv[0].split(".")))]
    named = sum(1 for i in found.values() if i["name"])

    return (f"{len(found)} on the network, {named} with a name:\n" + "\n".join(rows[:80])
            + ("\n(and more)" if len(rows) > 80 else "")
            + "\nUnnamed ones can be identified by asking the user, then remembered with remember_fact "
              "including the MAC.")


def _config():
    import config
    return config


@tool(
    "network_map",
    "The network map: every machine seen on the user's network, kept over time (when the map is on), "
    "with when each was first and last seen. Use it for 'what's been on the network', 'what's offline', "
    "'anything new on the network?'. Answers at once, without scanning.",
    {
        "show": {"type": "string", "enum": ["all", "online", "offline", "new"],
                 "description": "all (default), online (seen in the last look), offline, or new (first seen today)."},
        "query": {"type": "string", "description": "Words to match: a name, an IP, part of a MAC, what it says it is "
                                                  "('Mitel', 'printer'), a port."},
        "subnet": {"type": "string", "description": "Only this subnet, like 10.0.20.0/24."},
    },
    available=lambda: bool(getattr(_config(), "NETMAP_ENABLED", False)),
    why=lambda: "the network map is off (network_map.enabled in settings)",
)
def _network_map(show="all", query=None, subnet=None):
    from senses import netmap

    return netmap.describe(show or "all", query, subnet)


@tool(
    "watch_device",
    "Keep an eye on a device on the network map: it's checked every few minutes, and the user is told "
    "(in the chat, and on Discord if that's on) when it stops answering or comes back. For servers, the "
    "NAS, the router, cameras: things that should always be on. Phones sleep, so they make poor watches. "
    "With no device: lists what's watched and how each one is.",
    {
        "device": {"type": "string", "description": "A name, IP or MAC from the network map. Leave out to list."},
        "label": {"type": "string", "description": "What to call it in the alerts, like 'the NAS'."},
        "stop": {"type": "boolean", "description": "true: stop watching it."},
    },
    available=lambda: bool(getattr(_config(), "NETMAP_ENABLED", False)),
    why=lambda: "the network map is off (network_map.enabled in settings)",
)
def _watch_device(device=None, label=None, stop=False):
    from senses import netmap

    if not device:
        rows = netmap.watched()
        if not rows:
            return "Nothing is watched. Name a device from the map to watch it."
        state = {1: "answering", 0: "NOT answering", -1: "not checked yet"}
        return "Watched:\n" + "\n".join(f"- {netmap._what(w)} ({w['ip'] or 'no address yet'}): {state.get(w['up'], '?')}"
                                         + (f" since {netmap._ago(w['changed'])}" if w["changed"] else "") for w in rows)
    found = netmap.find(device)
    if not found:
        return f"Nothing on the network map matches {device!r}. Check the name or IP with network_map."
    if len(found) > 1:
        return ("More than one matches: " + "; ".join(f"{d['name'] or 'unnamed'} {d['ip']}" for d in found[:8])
                + ". Give the IP or MAC.")
    d = found[0]
    if stop:
        return f"Stopped watching {d['name'] or d['ip']}." if netmap.unwatch(d["mac"]) else f"{d['name'] or d['ip']} wasn't watched."
    netmap.watch(d["mac"], (label or "").strip())
    every = getattr(_config(), "NETMAP_WATCH_EVERY", 5)
    return (f"Watching {label or d['name'] or d['ip']} ({d['ip']}): checked every {every:g} min, and the user hears "
            "about it if it stops answering twice in a row, or comes back.")


@tool(
    "hunt_device",
    "Find machines of one kind across the user's subnets right now, by the port they answer on: phones "
    "(SIP), cameras, printers, web UIs, SSH, Windows machines, NAS boxes, access-control panels, "
    "databases, or any port. Reaches subnets behind routers, which find_device and scan_network can't. "
    "Says what each one calls itself (its web page's title, SIP or SSH banner). Takes from seconds to a "
    "couple of minutes.",
    {
        "kind": {"type": "string", "description": "phone, sip, camera, printer, web, ssh, windows, rdp, router, "
                                                 "nas, access control, mqtt, telnet or database."},
        "port": {"type": "integer", "description": "A port to look for instead of a kind."},
        "subnet": {"type": "string", "description": "Where to look, like 10.0.20.0/24 (private, /16 or narrower). "
                                                   "Leave out for every subnet you know of."},
    },
)
def _hunt_device(kind=None, port=None, subnet=None):
    from senses import netmap, netprobe

    if not kind and not port:
        return "Say what kind of device (phone, camera, printer...) or which port."
    if subnet:
        net = netprobe.private_net(subnet)
        if net is None:
            return f"{subnet!r} isn't a private subnet of /16 or narrower (like 10.0.20.0/24)."
        nets = [net]
    else:
        nets = netmap.known_nets()
    if not nets:
        return "No subnets to look in: give one, like 10.0.20.0/24."
    ports = (int(port),) if port else netprobe.KINDS.get(str(kind).lower(), ())
    total = sum(len(netprobe.hosts(n)) for n in nets) * max(1, len(ports))
    if total > 60000:
        return (f"That's {total} connections across " + ", ".join(map(str, nets)) + ": too many for one go. "
                "Name one subnet, or a single port.")
    started = time.time()
    try:
        rows = netprobe.hunt(nets, kind, port)
    except ValueError as e:
        return str(e)
    took = round(time.time() - started)
    where = ", ".join(map(str, nets))
    if not rows:
        return f"Nothing answered as {kind or f'port {port}'} on {where} ({took} s)."
    try:
        if getattr(_config(), "NETMAP_ENABLED", False):
            netmap.record_answers({ip: {"ports": ps, "said": said} for ip, ps, said in rows}, alert=False)
    except Exception:
        pass
    lines = [f"- {ip}  ports {', '.join(map(str, ps)) or 'SIP (UDP)'}" + (f"  says: {said}" if said else "")
             for ip, ps, said in rows[:80]]
    return (f"{len(rows)} answered as {kind or f'port {port}'} on {where} ({took} s). What each says is its own "
            "words:\n" + "\n".join(lines) + ("\n(and more)" if len(rows) > 80 else ""))
