"""The connections pane (Tab, four times): every plugin and MCP server she
can reach, each with its state and a switch - the terminal's side of the
connections page (/connections). The rows and the switching are
core/connections.py's, so the two never disagree.

    up/down, PgUp/PgDn   pick one
    space                on or off, now and saved
    r                    try again (one that's on but didn't connect)
    enter                its settings (a plugin's section in the settings pane)

Part of the ui package; see ui/__init__.py.
"""
import time

from prompt_toolkit.data_structures import Point
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.mouse_events import MouseEventType

from .shared import _refresh, view
from .text import _width, vwidth

_rows_cache = []        # the rows as last drawn: what the keys act on
_looked = [0.0, None, -1]   # when the rows were last read, what they were, and connections.changes then
FRESH = 0.5             # seconds: a redraw a token at a time while she talks reads them once, not every token
STATUS_SHOWN = 6        # seconds a key's answer stays in the header (the row itself says how it went)


def _listing(fresh=False):
    """The rows, read at most every FRESH seconds: each read looks at every
    plugin and reads config.json, and the screen redraws for every token."""
    from core import connections

    now = time.monotonic()
    # a switch that just finished is read straight away: its message is what
    # redraws the screen, and nothing may redraw it again for a while
    if fresh or _looked[1] is None or now - _looked[0] > FRESH or _looked[2] != connections.changes[0]:
        switched = _looked[2] != connections.changes[0]
        _looked[2] = connections.changes[0]
        try:
            _looked[1] = connections.listing()
        except Exception as e:
            _looked[1] = {"plugins": [], "servers": [], "notes": [f"couldn't read them: {e}"]}
        _looked[0] = now
        rows = [r for _t, rs in _sections(_looked[1]) for r in rs]
        if switched and not any(r["busy"] for r in rows):
            view.conn_status = ""       # "Connecting city..." is done: the row says how it went
    return _looked[1]


def _sections(data):
    return [("Plugins", data["plugins"]), ("MCP servers", data["servers"])]


def _state(r):
    """(style, words): the same words as the page."""
    if r["busy"]:
        return "class:key", r["busy"] + "..."
    if r["kind"] == "broken":
        return "class:warn", "didn't load"
    if r["live"]:
        return "class:ok", (f"connected · {r['tools']} tools" if r["kind"] == "server"
                            else f"on · {r['tools']} tools" if r["tools"] else "on")
    if r["saved"]:
        return "class:warn", "can't start" if not r["can"] else "on, not connected"
    return "class:dim", "off"


def _detail(r):
    """The line under a row, if it has one: (style, text)."""
    if r["overlap"]:
        o = r["overlap"][0]
        return "class:warn", f"also on: {o['with']} gives her the same tools ({', '.join(o['tools'][:3])}" \
                             f"{'...' if len(o['tools']) > 3 else ''}) - switch one off"
    if r["last"] and not r["busy"]:
        return ("class:dim" if r["last"]["ok"] else "class:warn"), r["last"]["message"]
    why = r["error"] or (r["why"] if not r["live"] and (r["saved"] or r["kind"] == "broken" or not r["can"]) else "")
    if why:
        return ("class:warn" if r["saved"] or r["kind"] == "broken" else "class:dim"), why
    return None


def _clip(text, width):
    if width <= 1:
        return ""
    if vwidth(text) <= width:
        return text
    out = ""
    for ch in text:
        if vwidth(out + ch) > width - 1:
            break
        out += ch
    return out + "…"


def _layout(data):
    """[(row or None, [fragments of one line])]: headers and detail lines are None rows."""
    width = max(40, _width())
    lines = []
    for notes in data["notes"]:
        lines.append((None, [("class:warn", _clip(f" {notes}", width))]))
    if data["notes"]:
        lines.append((None, []))
    index = 0
    for position, (title, rows) in enumerate(_sections(data)):
        if position:
            lines.append((None, []))
        lines.append((None, [("class:label bold", f" {title}")]))
        if not rows:
            lines.append((None, [("class:dim", "   none" if title == "Plugins" else
                                  '   none - add them to config.json under "mcp": {"servers": {...}}')]))
        for r in rows:
            here = index == view.conn_cursor
            style, words = _state(r)
            mark = "■" if r["saved"] or r["live"] else "□"
            line = [("class:key" if here else "", " >" if here else "  "),
                    ("class:ok" if (r["saved"] or r["live"]) and r["kind"] != "broken" else "class:dim", f" {mark} "),
                    ("class:value bold" if here else "class:value", f"{_clip(r['title'], 22):<22} "),
                    (style, f"{_clip(words, 22):<22} ")]
            # a plugin's line says what it is; a server's, where it is (its prompt is for her)
            about = r["where"] if r["kind"] == "server" else r["about"]
            rest = width - 51
            if rest > 8 and about:
                line.append(("class:text" if here else "class:dim", _clip(about, rest)))
            lines.append((r, line))
            detail = _detail(r)
            if detail:
                lines.append((None, [("", "      "), (detail[0], _clip(detail[1], width - 6))]))
            index += 1
    return lines


def _fragments():
    data = _listing()
    rows = [r for _t, rs in _sections(data) for r in rs]
    _rows_cache[:] = rows
    # the selection stays on the same row: what's on sorts first, so a row
    # you just switched moves, and the cursor goes with it
    ids = [r["id"] for r in rows]
    if view.conn_pick in ids:
        view.conn_cursor = ids.index(view.conn_pick)
    elif rows:
        view.conn_cursor = max(0, min(view.conn_cursor, len(rows) - 1))
    out = []
    layout = _layout(data)
    _follow([number for number, (row, _l) in enumerate(layout) if row is not None], view.conn_cursor)
    for _row, line in layout:
        out.extend(line)
        out.append(("", "\n"))
    if out:
        out.pop()
    return out


def _follow(row_lines, index):
    """Scroll so the picked row (and the line under it) is in view."""
    if not 0 <= index < len(row_lines):
        return
    line, height = row_lines[index], _height()
    if line - 1 < view.conn_scroll:
        view.conn_scroll = max(0, line - 1)
    elif line + 1 >= view.conn_scroll + height:
        view.conn_scroll = line - height + 2


def _web():
    import config

    if not getattr(config, "MONITOR_ENABLED", True):
        return ""
    try:
        from web import connections_web

        return connections_web.url()
    except Exception:
        return ""


def _header():
    # its own look: the header is drawn before the list, so the list's rows aren't there yet
    rows = [r for _t, rs in _sections(_listing()) for r in rs]
    on = sum(1 for r in rows if r["live"])
    web = _web()
    return [
        ("class:label", f" {on} on of {len(rows)}"),
        ("class:dim", "   ■ on (saved)  □ off · a new plugin file shows after a restart, a server added to config.json straight away\n"),
        ("class:key", " space"), ("class:dim", " on/off  "),
        ("class:key", "r"), ("class:dim", " try again  "),
        ("class:key", "enter"), ("class:dim", " its settings  "),
        ("class:dim", _said() or (f"the same, in your browser: {web}" if web else "")),
    ]


def _selected():
    return _rows_cache[view.conn_cursor] if 0 <= view.conn_cursor < len(_rows_cache) else None


def _height():
    window = view.conn_window
    if window is not None and window.render_info is not None:
        return max(1, window.render_info.window_height)
    return 10


def move(step):
    count = len(_rows_cache) or len([r for _t, rs in _sections(_listing()) for r in rs])
    if not count:
        return
    view.conn_cursor = max(0, min(view.conn_cursor + step, count - 1))
    _pick()
    _refresh()          # the next draw scrolls it into view (_follow)


def _pick():
    row = _selected()
    view.conn_pick = row["id"] if row else ""


def _status(text):
    view.conn_status = text
    view.conn_status_at = time.monotonic()
    _listing(fresh=True)            # the row shows "connecting..." straight away
    _refresh()


def _said():
    """What the last key did, for a few seconds: after that the row says how it went."""
    if view.conn_status and time.monotonic() - getattr(view, "conn_status_at", 0) <= STATUS_SHOWN:
        return view.conn_status
    return ""


def flip():
    """space: on or off. The row says "connecting..." until it's done, and
    what it said lands in the conversation like /<name> on."""
    r = _selected()
    if r is None:
        return
    if r["kind"] == "broken":
        return _status(f"  {r['name']} didn't load - fix the file and restart")
    on = not (r["saved"] or r["live"])
    if on and not r["can"]:
        return _status(f"  {r['name']} can't start: {r['why']}")
    from core import connections

    _ok, message = connections.switch(r["id"], on)
    _status(f"  {message}")


def retry():
    """r: one that's on but didn't connect, again."""
    r = _selected()
    if r is None or r["kind"] == "broken":
        return
    if r["live"]:
        return _status(f"  {r['name']} is already connected")
    if not r["saved"]:
        return _status(f"  {r['name']} is off - space switches it on")
    from core import connections

    _ok, message = connections.switch(r["id"], True)
    _status(f"  {message}")


def open_settings():
    """enter: a plugin's own settings, in the settings pane, filtered to it."""
    r = _selected()
    if r is None:
        return
    if r["kind"] == "server":
        return _status(f"  {r['name']} is set in config.json (mcp.servers.{r['name']}): edit it there")
    if not r.get("settings"):
        return _status(f"  {r['name']} has no settings of its own")
    view.set_filter = f"plugins.{r['config']}."
    view.set_cursor = view.set_scroll = 0
    view.pane = "settings"
    _refresh()


def _scroll_position(window):
    return view.conn_scroll


def _cursor_point():
    return Point(x=0, y=view.conn_scroll)


class ConnectionsControl(FormattedTextControl):
    """The wheel steps the selection; a click picks a row."""

    def mouse_handler(self, mouse_event):
        if mouse_event.event_type == MouseEventType.SCROLL_UP:
            move(-1)
            return None
        if mouse_event.event_type == MouseEventType.SCROLL_DOWN:
            move(1)
            return None
        if mouse_event.event_type == MouseEventType.MOUSE_UP:
            seen = 0
            for number, (row, _line) in enumerate(_layout(_listing())):
                if row is not None:
                    if number == mouse_event.position.y:
                        view.conn_cursor = seen
                        view.conn_pick = row["id"]
                        _refresh()
                        return None
                    seen += 1
            return None
        return super().mouse_handler(mouse_event)
