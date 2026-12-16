"""A page in a window of the Luna desktop app (client/, Electron) instead of
a browser: what web/portrait_window.command() hands back when Luna runs
inside the app (it sets LUNA_SHELL and LUNA_SHELL_TOKEN).

    python web/shell_window.py <url> <width> <height> <profile>

It asks the app to open the window (or bring it to the front), then waits
until the window closes, so to whoever started it, this process is the
window, like a browser's: still running while it's open, gone once it's
closed, and stopping it closes the window.

Standard library only: app/bootstrap.py runs it before Luna's packages exist.
"""
import json
import os
import signal
import sys
import time
import urllib.request


def _call(path, body=None, timeout=10):
    req = urllib.request.Request(os.environ["LUNA_SHELL"].rstrip("/") + path,
                                 data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "X-Luna-Shell": os.environ.get("LUNA_SHELL_TOKEN", "")})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def tell_quitting():
    """Luna is quitting: the app closes its windows straight away instead of
    noticing a few seconds later that Luna's gone. Nothing outside the app."""
    if not os.environ.get("LUNA_SHELL"):
        return
    try:
        _call("/quit", timeout=1)
    except Exception:
        pass                             # the app's gone already, or going


def main(argv):
    if len(argv) < 5 or not os.environ.get("LUNA_SHELL"):
        print(__doc__.strip().split("\n\n")[1], file=sys.stderr)
        return 2
    url, w, h, profile = argv[1], int(argv[2]), int(argv[3]), argv[4]
    try:
        wid = _call("/open", {"url": url, "width": w, "height": h, "profile": profile}).get("id")
    except Exception as e:
        print(f"the Luna app didn't answer: {e}", file=sys.stderr)
        return 1
    if not wid:
        return 1

    def close(*_):
        try:
            _call("/close", {"id": wid}, timeout=3)
        except Exception:
            pass
        sys.exit(0)

    signal.signal(signal.SIGTERM, close)
    if hasattr(signal, "SIGINT"):
        signal.signal(signal.SIGINT, close)
    while True:                         # until the window is closed (or the app is gone)
        try:
            if not _call("/wait", {"id": wid}, timeout=70).get("open"):
                return 0
        except Exception:
            time.sleep(2)
            try:
                _call("/ping", timeout=3)
            except Exception:
                return 0                # the app quit: so did its windows


if __name__ == "__main__":
    sys.exit(main(sys.argv))
