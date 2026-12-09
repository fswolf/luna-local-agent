"""Looking past your own network: other subnets, by what answers.

Your own segment is seen through ARP (tools/network.py), MACs and all.
A subnet behind a router can't be: ARP stops at the router. So here a
machine is found by connecting to a few ports it might have open. A
refused connection counts too, since only a machine that's there can
refuse. Then each one that answered is asked what it is: a web page's
title and server header, an SSH banner, a SIP phone's User-Agent.

    sweep(hosts)            which of these addresses answer, on the usual ports
    hunt(nets, kind)        who answers on one kind of port, across whole subnets, fast
    identify(ip, ports)     what an answering machine says it is
    snmp_arp(host, community)   a router's or switch's ARP table over SNMP v2c

Only private addresses (192.168, 10, 172.16-31) are ever touched, and a
subnet wider than a /16 is refused. No root: plain TCP connects and one
UDP SIP OPTIONS.
"""
import ipaddress
import re
import select
import socket
import ssl
import time

# A machine answering on any of these is there. Chosen to catch what sits on
# business networks: web UIs, SSH, Windows, phones, cameras, printers.
SWEEP_PORTS = (80, 443, 22, 445, 3389, 5060, 554, 9100, 8080, 23)

# For hunt(): what she's looking for -> its ports.
KINDS = {
    "phone": (5060, 5061, 80, 443), "sip": (5060, 5061), "camera": (554, 80, 443, 8000, 37777),
    "printer": (9100, 631, 515, 80), "web": (80, 443, 8080, 8443), "ssh": (22,),
    "windows": (445, 3389, 135), "router": (80, 443, 22, 23, 161), "nas": (445, 5000, 5001, 2049, 80),
    "access control": (80, 443, 3001, 4070, 4050, 8080), "mqtt": (1883, 8883), "rdp": (3389,),
    "telnet": (23,), "database": (3306, 5432, 1433, 27017, 6379),
}
WIDEST = 16
CONNECT_TIMEOUT = 0.8
IN_FLIGHT = 256


def private_net(text):
    """An ip_network from '10.0.20.0/24' (or one address), or None when it
    isn't a private range or is wider than a /16."""
    try:
        net = ipaddress.ip_network(str(text).strip(), strict=False)
    except ValueError:
        return None
    if net.version != 4 or not net.is_private or net.is_loopback or net.is_link_local or net.prefixlen < WIDEST:
        return None
    return net


def hosts(net):
    return [str(h) for h in (net.hosts() if net.prefixlen < 31 else [net.network_address])]


# ---------------------------------------------------------------------------
# Many connects at once
# ---------------------------------------------------------------------------
def probe(targets, timeout=CONNECT_TIMEOUT, in_flight=IN_FLIGHT, stop=None):
    """targets: [(ip, port)]. Returns {(ip, port): "open" | "refused"} for
    the ones that answered; silence (filtered, nobody there) is left out."""
    answered = {}
    pending = list(targets)
    live = {}                                       # socket -> (target, started)
    try:
        while pending or live:
            if stop is not None and stop():
                break
            while pending and len(live) < in_flight:
                target = pending.pop()
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.setblocking(False)
                try:
                    code = s.connect_ex(target)
                except OSError:
                    s.close()
                    continue
                if code in (0,):
                    answered[target] = "open"
                    s.close()
                elif code in (111, 10061):          # ECONNREFUSED: there, and saying no
                    answered[target] = "refused"
                    s.close()
                else:
                    live[s] = (target, time.monotonic())
            if not live:
                continue
            _r, writable, _x = select.select([], list(live), [], 0.05)
            now = time.monotonic()
            for s in writable:
                target, _ = live.pop(s)
                err = s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                if err == 0:
                    answered[target] = "open"
                elif err in (111, 10061):
                    answered[target] = "refused"
                s.close()
            for s, (target, started) in list(live.items()):
                if now - started > timeout:
                    live.pop(s)
                    s.close()
    finally:
        for s in live:
            s.close()
    return answered


def sweep(addresses, ports=SWEEP_PORTS, stop=None):
    """{ip: [open ports]} for every address that answered at all ([] when
    it only refused)."""
    addresses = list(addresses)
    answers = probe([(ip, p) for ip in addresses for p in ports], stop=stop)
    out = {}
    for (ip, port), how in answers.items():
        out.setdefault(ip, [])
        if how == "open":
            out[ip].append(port)
    # A firewall that refuses for every address makes every address look
    # there. When nearly all of them only refused, refusals mean nothing.
    # A proxy that intercepts (some guest networks, captive portals) makes
    # every address open the same ports. Either way: when nearly every
    # address answered exactly alike, that answer is the network's, not theirs.
    out = {ip: tuple(sorted(ps)) for ip, ps in out.items()}
    if len(addresses) >= 16:
        from collections import Counter
        opened = Counter(ps for ps in out.values() if ps)
        same, n = (opened.most_common(1) or [((), 0)])[0]
        refused = sum(1 for ps in out.values() if not ps)
        if n + refused >= 0.9 * len(addresses):
            from core import logbook
            logbook.warn("netprobe", "nearly every address answered alike (%d open %s, %d refused of %d): "
                         "a firewall or proxy answering for them, ignored", n, list(same), refused, len(addresses))
            out = {ip: ps for ip, ps in out.items() if ps and ps != same}
    return {ip: list(ps) for ip, ps in out.items()}


# ---------------------------------------------------------------------------
# What is it?
# ---------------------------------------------------------------------------
def _clean(text, n=60):
    return re.sub(r"\s+", " ", re.sub(r"[^\x20-\x7e]", "", str(text or ""))).strip()[:n]


def _http(ip, port, tls):
    try:
        raw = socket.create_connection((ip, port), timeout=2)
        if tls:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            raw = ctx.wrap_socket(raw, server_hostname=ip)
        with raw:
            raw.settimeout(2)
            raw.sendall(f"GET / HTTP/1.0\r\nHost: {ip}\r\nUser-Agent: Mozilla/5.0\r\n\r\n".encode())
            data = b""
            while len(data) < 16384:
                chunk = raw.recv(4096)
                if not chunk:
                    break
                data += chunk
    except (OSError, ssl.SSLError):
        return ""
    text = data.decode("latin-1", "replace")
    server = re.search(r"(?im)^server:\s*(.+)$", text)
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", text)
    bits = [_clean(title.group(1)) if title else "", _clean(server.group(1), 40) if server else ""]
    return " / ".join(b for b in bits if b)


def _banner(ip, port):
    try:
        with socket.create_connection((ip, port), timeout=2) as s:
            s.settimeout(2)
            return _clean(s.recv(256).decode("latin-1", "replace"))
    except OSError:
        return ""


def _sip(ip):
    """A SIP OPTIONS over UDP: phones and PBXs answer with who they are."""
    return sip_sweep([ip], wait=1.5).get(ip, "")


def _sip_message(ip, tag):
    return (f"OPTIONS sip:{ip} SIP/2.0\r\nVia: SIP/2.0/UDP 0.0.0.0:5060;branch=z9hG4bK{tag}\r\n"
            f"Max-Forwards: 70\r\nTo: <sip:{ip}>\r\nFrom: <sip:probe@0.0.0.0>;tag=luna\r\n"
            f"Call-ID: {tag}@luna\r\nCSeq: 1 OPTIONS\r\nContent-Length: 0\r\n\r\n").encode()


def sip_sweep(addresses, wait=2.0, stop=None):
    """{ip: "SIP: <who>"} for every address that answers a SIP OPTIONS on UDP,
    all sent from one socket, answers collected as they come."""
    out = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setblocking(False)
        for n, ip in enumerate(addresses):
            if stop is not None and stop():
                return out
            try:
                s.sendto(_sip_message(ip, n), (ip, 5060))
            except OSError:
                pass
            if n % 64 == 63:
                time.sleep(0.01)                     # not a flood
        end = time.monotonic() + wait
        while time.monotonic() < end:
            ready, _w, _x = select.select([s], [], [], 0.1)
            if not ready:
                continue
            try:
                data, (ip, _port) = s.recvfrom(4096)
            except OSError:
                continue
            text = data.decode("latin-1", "replace")
            if text.startswith("SIP/2.0"):
                agent = re.search(r"(?im)^(user-agent|server):\s*(.+)$", text)
                out[ip] = "SIP: " + (_clean(agent.group(2), 50) if agent else "answers")
    return out


def identify(ip, ports):
    """A short line on what it says it is, from the ports that were open."""
    found = []
    for port, tls in ((80, False), (443, True), (8080, False), (8443, True)):
        if port in ports:
            said = _http(ip, port, tls)
            if said:
                found.append(said)
                break
    if 22 in ports:
        b = _banner(ip, 22)
        if b:
            found.append(b)
    if 5060 in ports or 5061 in ports or not ports:
        sip = _sip(ip)
        if sip:
            found.append(sip)
    return " | ".join(found)[:160]


def identify_many(found):
    """{ip: what it says} for {ip: [open ports]}, a few at a time."""
    from concurrent.futures import ThreadPoolExecutor
    if not found:
        return {}
    with ThreadPoolExecutor(max_workers=min(16, len(found))) as pool:
        return dict(zip(found, pool.map(lambda ip: identify(ip, found[ip]), found)))


def hunt(nets, kind=None, port=None, stop=None):
    """[(ip, [open ports], what it says)] of machines answering on one kind's
    ports across whole subnets. Only open ports count here: a refusal says
    something is there, not that it's what you're looking for."""
    ports = (int(port),) if port else KINDS.get(str(kind or "").lower(), ())
    if not ports:
        raise ValueError(f"no such kind: {kind}. Kinds: {', '.join(sorted(KINDS))}, or give a port.")
    addresses = [ip for net in nets for ip in hosts(net)]
    answers = probe([(ip, p) for ip in addresses for p in ports], stop=stop)
    found = {}
    for (ip, p), how in answers.items():
        if how == "open":
            found.setdefault(ip, []).append(p)
    if len(addresses) >= 16 and len(found) >= 0.9 * len(addresses):
        raise ValueError(f"{len(found)} of {len(addresses)} addresses answered: a proxy or firewall is answering "
                         "for them, so this port can't tell machines apart from here. Try another kind or port.")
    sip = {}
    if str(kind or "").lower() in ("phone", "sip") and not port:   # many phones answer SIP on UDP only
        sip = sip_sweep([ip for net in nets for ip in hosts(net)], stop=stop)
        for ip in sip:
            found.setdefault(ip, [])
    rows = []
    said_by = identify_many({ip: ps for ip, ps in found.items() if ps})
    for ip in sorted(found, key=lambda a: tuple(int(x) for x in a.split("."))):
        said = said_by.get(ip, "")
        if ip in sip and "SIP:" not in said:
            said = " | ".join(x for x in (said, sip[ip]) if x)
        rows.append((ip, sorted(found[ip]), said))
    return rows


# ---------------------------------------------------------------------------
# SNMP v2c: a router's or switch's ARP table (ipNetToMediaPhysAddress)
# ---------------------------------------------------------------------------
ARP_OID = (1, 3, 6, 1, 2, 1, 4, 22, 1, 2)


def _len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def _tlv(tag, body):
    return bytes([tag]) + _len(len(body)) + body


def _int(n):
    b = n.to_bytes(max(1, (n.bit_length() + 8) // 8), "big", signed=True)
    return _tlv(0x02, b)


def _oid(parts):
    body = bytes([40 * parts[0] + parts[1]])
    for p in parts[2:]:
        chunk = [p & 0x7F]
        p >>= 7
        while p:
            chunk.append(0x80 | (p & 0x7F))
            p >>= 7
        body += bytes(reversed(chunk))
    return _tlv(0x06, body)


def _get_next(community, oid, rid):
    varbind = _tlv(0x30, _oid(oid) + b"\x05\x00")
    pdu = _tlv(0xA1, _int(rid) + _int(0) + _int(0) + _tlv(0x30, varbind))
    return _tlv(0x30, _int(1) + _tlv(0x04, community.encode()) + pdu)


def _read(data, i):
    tag = data[i]
    n = data[i + 1]
    i += 2
    if n & 0x80:
        k = n & 0x7F
        n = int.from_bytes(data[i:i + k], "big")
        i += k
    return tag, data[i:i + n], i + n


def _parse_oid(body):
    parts = [body[0] // 40, body[0] % 40]
    n = 0
    for b in body[1:]:
        n = (n << 7) | (b & 0x7F)
        if not b & 0x80:
            parts.append(n)
            n = 0
    return tuple(parts)


def _response(data):
    """(oid, value bytes, value tag) from a GetResponse."""
    _t, msg, _ = _read(data, 0)
    i = 0
    _t, _v, i = _read(msg, i)               # version
    _t, _c, i = _read(msg, i)               # community
    _t, pdu, _ = _read(msg, i)
    j = 0
    _t, _rid, j = _read(pdu, j)
    _t, err, j = _read(pdu, j)
    if int.from_bytes(err, "big"):
        return None
    _t, _idx, j = _read(pdu, j)
    _t, binds, _ = _read(pdu, j)
    _t, bind, _ = _read(binds, 0)
    _t, oid, k = _read(bind, 0)
    tag, value, _ = _read(bind, k)
    return _parse_oid(oid), value, tag


def snmp_arp(host, community="public", timeout=2.0, limit=4096, port=161):
    """{ip: mac} from a router or switch's ARP table, every VLAN it routes."""
    out = {}
    oid = ARP_OID
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        for rid in range(1, limit + 1):
            s.sendto(_get_next(community, oid, rid), (host, port))
            got = _response(s.recv(65535))
            if not got:
                break
            oid, value, tag = got
            if oid[:len(ARP_OID)] != ARP_OID or tag in (0x80, 0x81, 0x82):   # walked past the table
                break
            ip = ".".join(str(x) for x in oid[-4:])
            if len(value) == 6:
                out[ip] = ":".join(f"{b:02x}" for b in value)
    return out
