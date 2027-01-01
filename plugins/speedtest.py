"""Internet speed test - download, upload and ping, from a word.

    /speedtest on      her speed_test tool appears
    /speedtest off     it goes
    /speedtest         the last few results

One tool while it's on:
    speed_test   about 20 seconds: ping and jitter, then download and upload
                 through Cloudflare's public speed endpoints (the ones behind
                 speed.cloudflare.com), the nearest of its servers

Nothing to install: plain HTTPS, four connections at once the way a browser
test does, so a fast line isn't measured as one slow stream. It uses real
data: 250 MB each way at most (a fast line just finishes sooner), less on a
slower line. Nothing at home; something on a metered or mobile connection.

The last 50 results are kept (agent/speedtests.json), so a result is said
against the usual one: "usually about 300 down: this is well below it". A
scheduled job testing every night is how that catches a connection going bad.

Nobody is asked: a test changes nothing. Your own conversation, a station,
Discord and scheduled jobs can all run one. Stream chat can't reach it
(core/chatroom.py's tool ceiling).
"""
import http.client
import json
import os
import statistics
import threading
import time
from concurrent import futures

import config
from core import logbook

NAME = "speedtest"
SUMMARY = "test the internet connection's download, upload and ping"
TITLE = "Speed test"

HOST = "speed.cloudflare.com"
STREAMS = 4                   # connections at once, each its own TCP window
SECONDS = 8                   # for the download, then again for the upload
PINGS = 8
CHUNK = 25_000_000            # bytes asked for per download request
UP_CHUNK = 1 << 20            # bytes sent per upload request: 1 MB is 8 s on a 1 Mbps uplink, so the deadline holds
MOST = 250_000_000            # bytes each way at most: a gigabit line would move ~1 GB in 8 s
KEEP = 50
TIMEOUT = 15

_running = False
_busy = threading.Lock()
_BLOCK = os.urandom(1 << 20)  # what's uploaded: random, so nothing on the way can squeeze it


class Cant(Exception):
    """Why the test couldn't run, in words she can pass on as they are."""


def _history_file():
    return os.path.join(config.AGENT_DIR, "speedtests.json")


def history():
    try:
        with open(_history_file(), encoding="utf-8") as f:
            data = json.load(f)
        return [r for r in data if isinstance(r, dict) and "down" in r] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _keep(result):
    rows = (history() + [result])[-KEEP:]
    path = _history_file()
    tmp = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=1)
        os.replace(tmp, path)
    except OSError as e:
        logbook.warn(NAME, "couldn't keep the result: %s", e)


# ---------------------------------------------------------------------------
# Measuring
# ---------------------------------------------------------------------------
def _conn():
    return http.client.HTTPSConnection(HOST, timeout=TIMEOUT)


HEADERS = {"User-Agent": "Luna speed test", "Accept-Encoding": "identity"}


def ping():
    """(median ms, jitter ms, where): tiny requests on one open connection, the first
    (which opens it) not counted."""
    c, times, where = _conn(), [], ""
    try:
        for i in range(PINGS + 1):
            start = time.perf_counter()
            c.request("GET", "/__down?bytes=0", headers=HEADERS)
            r = c.getresponse()
            r.read()
            took = (time.perf_counter() - start) * 1000
            where = where or r.getheader("cf-meta-city") or r.getheader("cf-meta-colo") or ""
            if i:
                times.append(took)
    finally:
        c.close()
    jitter = statistics.mean(abs(a - b) for a, b in zip(times, times[1:])) if len(times) > 1 else 0.0
    return statistics.median(times), jitter, where


class _Total:
    """Bytes moved by all the streams together, so they can stop at MOST between them."""

    def __init__(self):
        self.n, self.lock = 0, threading.Lock()

    def add(self, n):
        with self.lock:
            self.n += n
            return self.n < MOST


def _download_stream(deadline, total):
    c = _conn()
    try:
        going = True
        while going and time.perf_counter() < deadline:
            c.request("GET", f"/__down?bytes={CHUNK}", headers=HEADERS)
            r = c.getresponse()
            while going:
                if time.perf_counter() >= deadline:
                    going = False                        # out of time mid-request: stop, don't finish it
                    break
                part = r.read(65536)
                if not part:
                    break
                going = total.add(len(part))
    finally:
        c.close()


def _upload_stream(deadline, total):
    c = _conn()
    body = _BLOCK * (UP_CHUNK // len(_BLOCK))
    try:
        while time.perf_counter() < deadline:
            c.request("POST", "/__up", body=body, headers={**HEADERS, "Content-Type": "application/octet-stream"})
            c.getresponse().read()
            if not total.add(len(body)):
                break
    finally:
        c.close()


def _rate(stream):
    """Mbps from STREAMS connections at once, for SECONDS or until MOST bytes, over the time it really took."""
    start, total = time.perf_counter(), _Total()
    deadline = start + SECONDS
    failed = []
    with futures.ThreadPoolExecutor(max_workers=STREAMS) as pool:
        for f in [pool.submit(stream, deadline, total) for _ in range(STREAMS)]:
            try:
                f.result()
            except (OSError, http.client.HTTPException) as e:
                failed.append(e)             # one connection dropping: the others' bytes still count
    if failed and total.n == 0:
        raise failed[0]
    took = max(time.perf_counter() - start, 0.001)
    return total.n * 8 / took / 1_000_000


def measure():
    """{"at", "down", "up", "ping", "jitter", "where"}. Raises Cant when the server can't be reached."""
    try:
        latency, jitter, where = ping()
    except (OSError, http.client.HTTPException) as e:
        raise Cant(f"Couldn't reach the speed test server ({HOST}): {e}.") from None
    result = {"at": time.strftime("%Y-%m-%d %H:%M"), "ping": round(latency, 1), "jitter": round(jitter, 1),
              "where": where, "down": None, "up": None}
    for key, stream in (("down", _download_stream), ("up", _upload_stream)):
        try:
            result[key] = round(_rate(stream), 1)
        except (OSError, http.client.HTTPException) as e:
            logbook.warn(NAME, "%s test failed: %s", key, e)
    if result["down"] is None and result["up"] is None:
        raise Cant(f"The speed test server ({HOST}) answered the pings but not the test itself.")
    return result


# ---------------------------------------------------------------------------
# Saying it
# ---------------------------------------------------------------------------
def _mbps(n):
    return f"{n:.0f} Mbps" if n >= 10 else f"{n:.1f} Mbps"


def against_usual(down, earlier):
    """'' with fewer than three earlier results; else how this download compares with the usual one."""
    past = [r["down"] for r in earlier if isinstance(r.get("down"), (int, float))]
    if len(past) < 3 or down is None:
        return ""
    usual = statistics.median(past)
    if down < usual * 0.6:
        how = "this is well below it"
    elif down > usual * 1.4:
        how = "this is well above it"
    else:
        how = "this is normal"
    return f" (usually about {usual:.0f} down: {how})"


def say(result, earlier):
    parts = []
    parts.append(f"Download {_mbps(result['down'])}" if result["down"] is not None else "Download didn't work")
    parts.append(f"upload {_mbps(result['up'])}" if result["up"] is not None else "upload didn't work")
    parts.append(f"ping {result['ping']:.0f} ms (jitter {result['jitter']:.0f} ms)")
    where = f", through Cloudflare's server in {result['where']}" if result.get("where") else ""
    return ", ".join(parts) + where + "." + against_usual(result["down"], earlier)


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def _speed_test():
    if not _busy.acquire(blocking=False):
        return "A speed test is already running. Wait for that one."
    try:
        earlier = history()
        try:
            result = measure()
        except Cant as e:
            return str(e)
        _keep(result)
        logbook.info(NAME, "down %s, up %s, ping %s ms, jitter %s ms, %s", result["down"], result["up"],
                     result["ping"], result["jitter"], result["where"] or "?")
        return say(result, earlier)
    finally:
        _busy.release()


def _register_tools():
    import tools

    tools.register_external(
        "speed_test",
        "Test the internet connection's speed: download, upload and ping. It takes about 20 seconds "
        "and uses up to about 500 MB of data, less on a slower line.",
        {}, run=_speed_test, group="Speed test",
        available=running, why=lambda: "the speed test is off - /speedtest on",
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
    return True, "the speed test is on (speed_test, about 20 seconds a test)"


def stop():
    global _running
    _running = False
    return True, "the speed test is off"


def status():
    lines = [f"speedtest: {'on' if _running else 'off'}"]
    rows = history()[-5:]
    for r in reversed(rows):
        down = _mbps(r["down"]) if r.get("down") is not None else "-"
        up = _mbps(r["up"]) if r.get("up") is not None else "-"
        lines.append(f"  {r.get('at', '?')}  down {down}, up {up}, ping {r.get('ping', '?')} ms"
                     + (f"  ({r['where']})" if r.get("where") else ""))
    if not rows:
        lines.append("  no tests yet")
    return "\n".join(lines)


_register_tools()
