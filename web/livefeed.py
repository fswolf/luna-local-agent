"""The live monitor: what she's doing, as she does it.

    http://127.0.0.1:8792      (link in the thought viewer, or /monitor)

The thought log is the record, written when a turn ends. This is the
same turn while it happens: which stage it's at, her thinking and her
reply arriving token by token - coloured by how sure she was, on
llama-server - each tool call with its arguments, her mood, and how
full the context is.

It is served by the assistant itself rather than the viewer, because
this is the process the events happen in; a second process would need
a pipe between the two for no gain. Nothing is stored. With no page
open, emit() returns at its first line.

Localhost only, and stricter than that: a request whose Host or Origin
isn't this server is refused. The stream carries what you say and what
she thinks, and a page on any other site must not be able to read it -
including through a DNS name pointed at 127.0.0.1.

This file is the server and the event stream (emit, the request handler,
the page registry). It re-exports the rest, so `livefeed.X` still works:

    web/portrait_config.py   what the portrait page is told when it loads
    web/gesture_files.py     reading gesture and prop files for the pages
    web/gaze.py              where her eyes follow on screen
    web/portrait_serve.py    the portrait's files, and its part of the stream
                             (the relay stations show her portrait too)
"""
import importlib.util
import json
import os
import queue
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import config
from web import holofan
from core import logbook
from web.gaze import _gaze_loop
from web.gesture_files import gesture_file, prop_entry, props_list  # noqa: F401  props_list re-exported
from web.portrait_config import portrait_config, portrait_models  # noqa: F401  re-exported
from web.portrait_serve import SOUNDS, TYPES, portrait_file
from web.gesture_files import (  # noqa: F401  re-exported: livefeed.X keeps working
    _BONE,
    _GNAME,
    _IDLE_BANDS,
    _WORD,
    _ZONES,
    _num,
    _text,
    _words,
)
from web.portrait_config import (  # noqa: F401  re-exported: livefeed.X keeps working
    _gesture_mode,
    _model_sidecar,
    _mood_list,
    gesture_mode_changed,
    lights_changed,
    lights_config,
    sounds_changed,
    portrait_clips,
    portrait_url,
)
from web.gaze import (  # noqa: F401  re-exported: livefeed.X keeps working
    _GAZE_REACH,
    _own_pids,
    gaze_target,
)

_subs = set()
_filtered = {}       # queue -> filter: a stream that gets only part of each event (a station's portrait)
_lock = threading.Lock()

# The last of each of these, replayed to a page that opens mid-session,
# so it shows where things stand instead of a blank screen until the
# next turn.
_SNAPSHOT_KINDS = ("stage", "mood", "context", "server", "turn", "gaze", "holo", "prop", "doze", "music")
_snapshot = {}


def port():
    return int(getattr(config, "MONITOR_PORT", 8792))


def url():
    return f"http://127.0.0.1:{port()}"


def watching():
    return bool(_subs or _filtered)


def last(kind):
    """The last event of a kind the pages are sent on opening ("context",
    "mood", ...), as a copy; {} before the first one."""
    return dict(_snapshot.get(kind) or {})


def subscribe(only):
    """A queue of stream lines for a page outside this server - a relay
    station's portrait (web/station.py) - with each event passed through
    only(event) first: what it returns is sent, None leaves the event out.
    Starts with the snapshot, like a page that opens here. unsubscribe()
    when the page goes."""
    q = queue.Queue(maxsize=5000)
    for event in list(_snapshot.values()):
        _put_filtered(q, only, event)
    with _lock:
        _filtered[q] = only
    return q


def unsubscribe(q):
    with _lock:
        _filtered.pop(q, None)


def _put_filtered(q, only, event):
    try:
        cut = only(event)
        if cut is not None:
            q.put_nowait(_line(cut))
    except queue.Full:
        pass
    except Exception as e:
        # a filter that trips over one event loses that event, never the stream
        logbook.debug("monitor", "a filtered stream skipped a %s event: %s", event.get("t"), e)


def emit(kind, /, **data):
    """One event to every open page. Safe from any thread; never raises.
    kind is positional-only, so an event can carry a field called "kind"
    of its own (music's: music, speech or mixed); before, that was a
    TypeError in the caller, and the music event never left life/music.py."""
    event = dict(data, t=kind, at=round(time.time(), 3))

    if kind not in _SNAPSHOT_KINDS and not _subs and not _filtered:
        return

    # Made into its line once, here. An event that can't be (a value JSON has
    # no word for, even as text) is a log line, not a failure in every page's
    # stream - and never kept for replay, or each page that reconnects would
    # fail on it again.
    try:
        line = _line(event)
    except (TypeError, ValueError, OverflowError) as e:
        logbook.warn("monitor", "dropped a %s event the pages can't be sent: %s", kind, e)
        return

    if kind in _SNAPSHOT_KINDS:
        # one prop event kept per prop (her mug, her book), so a page that
        # connects later puts each one where it should be
        _snapshot[f"prop:{data.get('name')}" if kind == "prop" else kind] = event

        if kind == "turn":
            # A new turn makes the old one's tail meaningless.
            _snapshot.pop("done", None)

    if not _subs and not _filtered:
        return

    with _lock:
        for q in list(_subs):
            try:
                q.put_nowait(line)
            except queue.Full:
                pass  # a page that stopped reading loses events, not the turn
        for q, only in list(_filtered.items()):
            _put_filtered(q, only, event)


def _line(event):
    """One server-sent event. default=str: a stray number type or a path
    goes as text rather than not at all."""
    return b"data: " + json.dumps(event, ensure_ascii=False, default=str).encode() + b"\n\n"


class _Server(ThreadingHTTPServer):
    """A request that fails goes to the log, never over the terminal: the
    default prints a traceback to stderr for each one, and a page that
    keeps reconnecting (the portrait, a tab left open) would repeat it
    forever. A page hanging up is ordinary and noted quietly; anything
    else is a bug, logged with its traceback."""
    daemon_threads = True

    def handle_error(self, request, client_address):
        import sys

        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionError, TimeoutError)):
            logbook.debug("monitor", "a page hung up: %s", error)
        else:
            logbook.exception("monitor", "a request failed: %s", error)


class _Handler(BaseHTTPRequestHandler):
    timeout = 60          # a connection that sends nothing doesn't hold a thread forever

    def log_message(self, *args):
        pass

    def _allowed(self):
        here = {f"127.0.0.1:{port()}", f"localhost:{port()}"}
        origin = self.headers.get("Origin")

        if self.headers.get("Host") not in here:
            return False

        return origin is None or origin.split("://", 1)[-1] in here

    def do_GET(self):
        if not self._allowed():
            self.send_response(403)
            self.end_headers()
            return

        if self.path == "/":
            body = with_switcher(PAGE, "live").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif self.path.split("?")[0] in ("/events", "/portrait/events"):
            # the portrait opens events relative to its own page, so the same
            # file finds this stream here and a station's cut-down one there
            self._stream()
        elif self._page("GET"):
            pass
        elif self._mounted("GET"):
            pass
        elif self.path.split("?")[0] == "/portrait":
            self.send_response(301)
            self.send_header("Location", "/portrait/" + self.path[len("/portrait"):])
            self.end_headers()
        elif self.path.split("?")[0] == "/portrait/fan/status":
            self._json(200, holofan.status())
        elif self.path.startswith("/portrait/"):
            self._portrait(self.path.split("?", 1)[0][len("/portrait/"):])
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if not self._allowed():
            self.send_response(403)
            self.end_headers()
        elif self.path == "/portrait/touch":
            self._touch()
        elif self.path == "/portrait/outfit":
            self._outfit()
        elif self.path == "/portrait/gestures/save":
            self._save_gesture()
        elif self.path == "/portrait/props/save":
            self._save_prop()
        elif self.path in ("/portrait/cards/save", "/portrait/cards/import", "/portrait/cards/load", "/portrait/cards/delete"):
            self._card(self.path.rsplit("/", 1)[1])
        elif self.path == "/portrait/fan/frame":
            self._fan_frame()
        elif not self._page("POST") and not self._mounted("POST"):
            self.send_response(404)
            self.end_headers()

    def _page(self, method):
        """A plugin's page (add_page): /<name>/... handed to its handler.
        Returns False when the path isn't one of theirs."""
        path = self.path.split("?", 1)[0]
        for name, (_label, handler, _visible) in list(PAGES.items()):
            prefix = "/" + name
            if path == prefix:
                self.send_response(301)
                self.send_header("Location", prefix + "/")
                self.end_headers()
                return True
            if not path.startswith(prefix + "/"):
                continue
            opts = PAGE_OPTS.get(name, {})
            cap = opts.get("max_body", 65536)
            body = b""
            if method == "POST":
                if self._length(cap + 1) > cap:
                    # cut short it would be a broken form: say so instead (and
                    # hang up after, since the unread body is still coming)
                    self.close_connection = True
                    self._json(413, {"error": "that's too big to send", "code": "too_big"})
                    return True
                try:
                    body = self.rfile.read(self._length(cap))
                except OSError:
                    body = b""
            try:
                if opts.get("request"):
                    request = {"query": self.path.split("?", 1)[1] if "?" in self.path else "",
                               "headers": self.headers}
                    code, kind, out = handler(method, path[len(prefix):], body, request)
                else:
                    code, kind, out = handler(method, path[len(prefix):], body)
            except Exception as e:
                logbook.exception("monitor", "the %s page failed: %s", name, e)
                code, kind, out = 500, "text/plain; charset=utf-8", f"the {name} page failed: {e}"
            if isinstance(out, str):
                out = (with_switcher(out, name) if kind.startswith("text/html") else out).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(out)))
            self.send_header("Cache-Control", "max-age=3600" if kind.startswith("image/") else "no-store")
            # no other site may frame these pages and trick clicks through them
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Content-Security-Policy", "frame-ancestors 'self'")
            self.end_headers()
            self.wfile.write(out)
            return True
        return False

    def _touch(self):
        """The portrait was clicked (touch.js): she may answer it out loud
        (life/touches.py). JSON only - a plain form on some other page can't
        send that - and the zone must be one she knows."""
        kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        try:
            length = self._length(1024)
            zone = str(json.loads(self.rfile.read(length) or b"{}").get("zone", "")) if kind == "application/json" else ""
        except (ValueError, AttributeError):
            zone = ""
        if not zone:
            self.send_response(400)
            self.end_headers()
            return
        try:
            from life import touches

            touches.note(zone)
        except Exception:
            pass
        self.send_response(204)
        self.end_headers()

    def _outfit(self):
        """What she's wearing now (outfits.js reports after every change), for
        /outfit and her situation line (life/clothes.py). JSON only."""
        kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        try:
            length = self._length(2048)
            data = json.loads(self.rfile.read(length) or b"{}") if kind == "application/json" else {}
        except (ValueError, AttributeError):
            data = {}
        ok = False
        try:
            from life import clothes

            ok = isinstance(data, dict) and clothes.note(data.get("wearing"), data.get("off") or [],
                                                         data.get("pieces"), data.get("set"), data.get("sets"),
                                                         model=data.get("model"), outfit=data.get("outfit"),
                                                         outfits=data.get("outfits"), not_tame=data.get("not_tame"),
                                                         outfit_pieces=data.get("outfit_pieces"))
        except Exception:
            ok = False
        self.send_response(204 if ok else 400)
        self.end_headers()

    def _save_gesture(self):
        """The pose studio's Save (studio.js): JSON in - never code - checked
        field by field, written as portrait/gestures/<name>.js. A gesture that's
        already there is only replaced with "overwrite": true, and the old file
        goes to portrait/gestures/backup/ first."""
        kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        try:
            length = self._length(512 * 1024)
            data = json.loads(self.rfile.read(length) or b"{}") if kind == "application/json" else None
            name, text = gesture_file(data)
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            return self._json(400, {"ok": False, "error": str(e)[:200]})
        gdir = os.path.join(config.BASE_DIR, "portrait", "gestures")
        path = os.path.join(gdir, name + ".js")
        try:
            if os.path.exists(path):
                if not data.get("overwrite"):
                    return self._json(409, {"ok": False, "error": f"{name} already exists", "exists": True})
                bdir = os.path.join(gdir, "backup")
                os.makedirs(bdir, exist_ok=True)
                import shutil
                shutil.copy2(path, os.path.join(bdir, f"{name}.{time.strftime('%Y%m%d-%H%M%S')}.js"))
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(path + ".tmp", path)
        except OSError as e:
            # a full disk or a read-only folder: the studio says so, not a dropped request
            logbook.warn("portrait", "couldn't save gestures/%s.js: %s", name, e)
            return self._json(500, {"ok": False, "error": f"couldn't save it: {e}"[:200]})
        logbook.info("portrait", "pose studio saved gestures/%s.js", name)
        from web.gesture_files import dropped_moods

        return self._json(200, {"ok": True, "name": name, "dropped": dropped_moods(data)})

    def _card(self, what):
        """The pose studio's Cards tab (web/cards.py): save one from what she
        looks like now, take in one dropped on the studio, or put one on (the
        page reloads after, from the settings the card wrote)."""
        from web import cards
        import base64

        kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = 0
        limit = cards.MAX_CARD if what == "import" else 16 * 1024 * 1024
        if length <= 0 or length > limit:
            return self._json(413 if length > limit else 400, {"ok": False, "error": "too big, or empty"})
        body = self.rfile.read(length)
        try:
            if what == "import":
                if kind != "image/png":
                    raise ValueError("a card is a PNG")
                from urllib.parse import unquote
                name = unquote(self.headers.get("X-Card-Name") or "") or None    # sent encoded: a header can't carry every letter
                return self._json(200, {"ok": True, "card": cards.add(body, name)})
            if kind != "application/json":
                raise ValueError("JSON only")
            data = json.loads(body or b"{}")
            if not isinstance(data, dict):
                raise ValueError("expected a JSON object")
            if what == "save":
                image = str(data.get("image") or "")
                if not image.startswith("data:image/png;base64,"):
                    raise ValueError("the picture has to be a PNG")
                out = cards.pack(data.get("name"), base64.b64decode(image.split(",", 1)[1]),
                                 data.get("carry") or {}, data.get("gestures") or [],
                                 model=str(data.get("model") or "") or None)
                logbook.info("portrait", "card saved: %s (%s)", out["name"], ", ".join(out["carries"]))
                return self._json(200, dict(out, ok=True))
            if what == "delete":
                cards.remove(data.get("name"))
                logbook.info("portrait", "card deleted: %s", data.get("name"))
                return self._json(200, {"ok": True})
            out = cards.apply(data.get("name"))
            logbook.info("portrait", "card put on: %s", data.get("name"))
            emit("reload", model=out.get("model") or "")
            return self._json(200, dict(out, ok=True))
        except (ValueError, TypeError, OSError, KeyError, AttributeError, zipfile.BadZipFile) as e:
            # KeyError and BadZipFile: a card whose zip is missing a part or broken
            return self._json(400, {"ok": False, "error": str(e)[:200]})

    def _save_prop(self):
        """The pose studio's prop tab: where a prop sits in her hand, kept in
        portrait/props/props.json (JSON in, checked, numbers out)."""
        kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        try:
            length = self._length(4096)
            data = json.loads(self.rfile.read(length) or b"{}") if kind == "application/json" else None
            name, entry = prop_entry(data)
        except (ValueError, TypeError, AttributeError) as e:
            return self._json(400, {"ok": False, "error": str(e)[:200]})
        path = os.path.join(config.BASE_DIR, "portrait", "props", "props.json")
        try:
            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
        except FileNotFoundError:
            saved = {}
        except (OSError, ValueError) as e:
            # Starting from nothing would throw away every other prop's place.
            return self._json(409, {"ok": False, "error": f"portrait/props/props.json can't be read ({e}); "
                                                          "fix or remove it first"[:200]})
        if not isinstance(saved, dict):
            return self._json(409, {"ok": False, "error": "portrait/props/props.json isn't a JSON object; "
                                                          "fix or remove it first"})
        saved[name] = entry
        try:
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(saved, f, indent=2)
                f.write("\n")
            os.replace(path + ".tmp", path)
        except OSError as e:
            logbook.warn("portrait", "couldn't save props.json: %s", e)
            return self._json(500, {"ok": False, "error": f"couldn't save it: {e}"[:200]})
        logbook.info("portrait", "pose studio placed the %s prop", name)
        return self._json(200, {"ok": True, "name": name, **entry})

    def _fan_frame(self):
        """A frame for the hologram fan, already in its layout (fan.js)."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._json(400, {"ok": False, "error": "no length"})
        if not holofan.enabled():
            self.rfile.read(min(max(n, 0), holofan.PACKET))     # never read(-1): that waits for the page to hang up
            return self._json(409, {"ok": False, "error": "portrait.fan.cast is off"})
        if n <= 0 or n > holofan.MAX_JPEG:
            self.rfile.read(min(max(n, 0), 1 << 20))
            return self._json(413, {"ok": False, "error": f"a frame is at most {holofan.MAX_JPEG} bytes"})
        holofan.start()
        ok, active = holofan.push(self.rfile.read(n), str(self.headers.get("X-Fan-Sender", ""))[:40])
        # active False: another page has the fan, or none is connected - this one can rest
        self._json(200 if ok else 400, {"ok": ok, "active": active})

    def _length(self, cap):
        """The body's Content-Length, from 0 to cap. A missing, broken or
        negative one is 0: read(-1) would wait until the page hung up."""
        try:
            return max(0, min(int(self.headers.get("Content-Length") or 0), cap))
        except ValueError:
            return 0

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _mounted(self, method):
        """The thought viewer and the memory manager, served from here at
        /thoughts/ and /memory/ - their own handler code, run against this
        request. Returns False when the path isn't one of theirs."""
        for name in MOUNTS:
            prefix = "/" + name
            if self.path == prefix or self.path.startswith(prefix + "?"):
                self.send_response(301)
                self.send_header("Location", prefix + "/" + self.path[len(prefix):])
                self.end_headers()
                return True
            if not self.path.startswith(prefix + "/"):
                continue
            try:
                cls = _mount_class(name)
            except Exception as e:
                logbook.warn("monitor", "couldn't load %s: %s", name, e)
                body = f"couldn't load the {name} page: {e}".encode()
                self.send_response(500)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return True
            original_path, original_cls = self.path, self.__class__
            self._checked_by_monitor = True   # Host and Origin, just above
            self.path = self.path[len(prefix):] or "/"
            self.__class__ = cls
            try:
                (self.do_POST if method == "POST" else self.do_GET)()
            finally:
                self.path, self.__class__ = original_path, original_cls
            return True
        return False

    _TYPES = TYPES          # kept for anything that still looks here
    _SOUNDS = SOUNDS

    def _portrait(self, rel):
        """The portrait page and its files (web/portrait_serve.py), which a
        relay station serves too."""
        from urllib.parse import urlsplit

        code, kind, body, cache = portrait_file(rel, urlsplit(self.path).query)
        if code != 200:
            self.send_response(code)
            self.end_headers()
            return
        self._body(body, kind, cache=cache)

    def _body(self, body, kind, cache=False):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=60" if cache else "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        q = queue.Queue(maxsize=5000)

        try:
            for event in list(_snapshot.values()):
                try:
                    self._send(_line(event))
                except (TypeError, ValueError, OverflowError):
                    pass        # emit() checked it; one odd value isn't worth the stream

            with _lock:
                _subs.add(q)

            quiet = 0
            while True:
                try:
                    self._send(q.get(timeout=1))
                    quiet = 0
                except queue.Empty:
                    if self._gone():
                        break
                    quiet += 1
                    if quiet >= 15:
                        quiet = 0
                        self.wfile.write(b": ping\n\n")  # keeps proxies and the tab awake
                        self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with _lock:
                _subs.discard(q)

    def _gone(self):
        """The page closed its end (a closed tab or window): known within a
        second, instead of at the next write, so watching() is up to date."""
        import select
        import socket

        # poll, not select: select refuses a socket numbered 1024 or more,
        # which a long run with many files open reaches, and every page
        # would then look closed and reconnect in a loop. (Windows has no
        # poll; its select has no such limit on the number.)
        try:
            fd = self.connection.fileno()
            if hasattr(select, "poll"):
                p = select.poll()
                p.register(fd, select.POLLIN)
                ready = bool(p.poll(0))
            else:
                ready = bool(select.select([fd], [], [], 0)[0])
        except (OSError, ValueError):                # closed under us
            return True
        if not ready:
            return False
        try:
            return self.connection.recv(1, socket.MSG_PEEK) == b""
        except ValueError:                           # a socket that can't peek (TLS): the next write tells
            return False
        except OSError:
            return True

    def _send(self, line):
        """One event, already made into its line by emit()."""
        self.wfile.write(line)
        self.wfile.flush()


# ---------------------------------------------------------------------------
# The other pages, under one roof
#
# The thought viewer and the memory manager stay their own programs in
# their own folders - each still runs on its own with its own start.sh.
# When this server is up (Luna running, or `python -m web.livefeed`), it
# serves them too, so one port and one process covers the monitor, the
# portrait, her thoughts and her memory, with a small switcher on each.
# ---------------------------------------------------------------------------
# Pages a plugin serves while it's on (the chess board): name -> (label,
# handler, visible). handler(method, path, body) -> (status, content type,
# body); path is what follows /<name>. visible() decides whether the
# switcher links it.
PAGES = {}
PAGE_OPTS = {}      # name -> {"max_body": bytes, "request": True}


def add_page(name, label, handler, visible=lambda: True, max_body=65536, request=False):
    """request=True: the handler is also given {"query", "headers"} - the
    query string and the request's headers (a file upload's boundary)."""
    PAGES[name] = (label, handler, visible)
    PAGE_OPTS[name] = {"max_body": max_body, "request": request}


MOUNTS = {"thoughts": ("thought-viewer", "viewer.py", "thoughts"),
          "memory": ("memory-manager", "manager.py", "memory")}
_mount_classes = {}


def _mount_class(name):
    """The app's own request handler, with the page switcher slipped into
    every HTML page it sends."""
    if name not in _mount_classes:
        folder, file, _label = MOUNTS[name]
        spec = importlib.util.spec_from_file_location(f"luna_{name}_page",
                                                      os.path.join(config.BASE_DIR, folder, file))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        base = mod.Handler

        def _send(self, code, body, content_type="application/json", *rest):
            if content_type.startswith("text/html") and isinstance(body, str):
                body = with_switcher(body, name)
            return base._send(self, code, body, content_type, *rest)

        _mount_classes[name] = type(f"Mounted_{name}", (base,), {"_send": _send})
    return _mount_classes[name]


_SWITCHER_ORDER = ("examples", "eval", "settings", "help")


def with_switcher(html, here):
    """Her header at the top of every page this server serves (web/head.js,
    from the chat page's module: her logo and every page, her name and mood,
    what she's doing, Online). Without the chat page, a small pill
    bottom-right linking the pages instead."""
    if "chat" in PAGES:
        i = html.find("<body")
        if i < 0:
            return html
        j = html.find(">", i)
        return html[:j + 1] + '<script src="/chat/head.js"></script>' + html[j + 1:]
    links = [("portrait/", "portrait"), ("", "live"), ("thoughts/", "thoughts"), ("memory/", "memory")]
    if "chat" in PAGES:
        links.insert(0, ("chat/", "chat"))
    extra = []
    for name, (label, _handler, visible) in list(PAGES.items()):
        try:
            if name != "chat" and visible():
                extra.append((name + "/", label))
        except Exception:
            pass
    # examples, eval, settings, help in that order; a plugin's page (chess) after them
    first = {name: i for i, name in enumerate(_SWITCHER_ORDER)}
    extra.sort(key=lambda link: first.get(link[1], len(first)))
    links += extra
    items = "".join(
        f'<a href="/{href}"{" class=on" if (href.rstrip("/") or "live") == here else ""}>{label}</a>'
        for href, label in links)
    nav = ("<style>#luna-nav{position:fixed;right:12px;bottom:10px;z-index:9999;display:flex;gap:2px;"
           "background:#120d1ccc;border:1px solid #3a2d55;border-radius:999px;padding:3px;"
           "font:12px system-ui,sans-serif;backdrop-filter:blur(6px)}"
           "#luna-nav a{color:#a99cc8;text-decoration:none;padding:3px 10px;border-radius:999px}"
           "#luna-nav a:hover{color:#e6dcff;background:#2a2040}"
           "#luna-nav a.on{color:#14081c;background:#c49dff}"
           f"@media print{{#luna-nav{{display:none}}}}</style><nav id=luna-nav>{items}</nav>")
    i = html.find("<body")
    if i < 0:
        return html
    j = html.find(">", i)
    return html[:j + 1] + nav + html[j + 1:]


def start():
    """Serve the page, if monitor.enabled. A port already in use is a
    line in the log, not a failed startup."""
    if not getattr(config, "MONITOR_ENABLED", True):
        return False

    try:
        server = _Server(("127.0.0.1", port()), _Handler)
    except OSError as e:
        logbook.warn("monitor", "live monitor not started on :%s: %s", port(), e)
        return False

    server.daemon_threads = True

    try:
        from web import settings_web

        settings_web.register()          # /settings/: every setting, in a browser
    except Exception as e:
        logbook.warn("monitor", "settings page unavailable: %s", e)

    try:
        from web import chat_web

        chat_web.register()              # /chat/: talk to her in a browser, the same conversation
    except Exception as e:
        logbook.warn("monitor", "chat page unavailable: %s", e)

    try:
        from web import help_web

        help_web.register()              # /help/: every command and key
    except Exception as e:
        logbook.warn("monitor", "help page unavailable: %s", e)

    try:
        from web import connections_web

        connections_web.register()       # /connections/: her plugins and MCP servers, each with a switch
    except Exception as e:
        logbook.warn("monitor", "connections page unavailable: %s", e)

    try:
        from web import projects_web

        projects_web.register()          # /projects/: projects, their logs and their background work
    except Exception as e:
        logbook.warn("monitor", "projects page unavailable: %s", e)

    try:
        from web import network_web

        network_web.register()           # /network/: the network map (while network_map.enabled is on)
    except Exception as e:
        logbook.warn("monitor", "network page unavailable: %s", e)

    try:
        from web import dataset_web

        dataset_web.register()           # /examples/: examples for her patches
    except Exception as e:
        logbook.warn("monitor", "examples page unavailable: %s", e)

    try:
        from web import eval_web

        eval_web.register()              # /eval/: the eval set and its runs
    except Exception as e:
        logbook.warn("monitor", "eval page unavailable: %s", e)

    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=_gaze_loop, daemon=True, name="portrait-gaze").start()
    holofan.start()          # only does anything with portrait.fan.cast on
    logbook.info("monitor", "live monitor on %s", url())

    return True


def _web_page(name):
    """A page's HTML from web/ (kept out of the code so each side reads as what it is)."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), encoding="utf-8") as f:
        return f.read()


PAGE = _web_page("live.html")   # the page itself: web/live.html


def main():
    """`python -m web.livefeed [--open thoughts|memory|portrait]`: the pages
    without Luna. If the server's already up (Luna's running), this just
    opens the page in your browser."""
    import socket
    import sys
    import webbrowser

    page = ""
    if "--open" in sys.argv[1:-1]:
        page = sys.argv[sys.argv.index("--open") + 1].strip("/")
    target = url() + ("/" + page + "/" if page and page != "live" else "/")
    with socket.socket() as probe:
        probe.settimeout(0.3)
        running = probe.connect_ex(("127.0.0.1", port())) == 0
    if running:
        webbrowser.open(target)
        print(target)
        return
    server = _Server(("127.0.0.1", port()), _Handler)
    server.daemon_threads = True
    print(f"{url()}  - live, /portrait/, /thoughts/, /memory/  (Ctrl+C stops it)")
    threading.Timer(0.4, lambda: webbrowser.open(target)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
