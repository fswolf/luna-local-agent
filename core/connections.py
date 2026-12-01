"""What she can reach and whether it's on: every plugin (found in plugins/)
and every MCP server (config.json's mcp.servers, read again on each look,
so one you add shows without a restart), and switching them.

Two views share this: the connections page (web/connections_web.py,
/connections/) and the terminal's connections pane (ui/connections_pane.py,
Tab four times). Neither lists anything by hand.

A switch does what /<name> on|off does for a plugin (plugins.switch) and
what the tools pane's server row does for a server (mcpclient.set_server):
on or off now, and saved for the next launch. Connecting takes a few
seconds, so it runs in a thread and the row says "connecting..." until
it's done; what it said is kept with the row for a while, and in her chat.

Two sources that give her the same tools (the REALITI plugin and a city
server: realiti_look from both) are flagged on both rows. That's worked
out from the tools themselves, not from a list of what overlaps.

Nothing here adds or edits a server: you do that in config.json.
"""
import threading
import time
from urllib.parse import urlsplit

import config
from core import logbook

_lock = threading.Lock()
_busy = {}          # row id -> "connecting" | "disconnecting"
_last = {}          # row id -> {"ok", "message", "at"}
changes = [0]       # bumped when a switch starts or finishes: a view holding rows reads them again
LAST_SHOWN = 60     # seconds a switch's "connected (saved)" stays under its row


# ---------------------------------------------------------------------------
# What she can reach
# ---------------------------------------------------------------------------
def _base(tool):
    """A tool's own name, without its server's prefix: city__realiti_look -> realiti_look."""
    return tool.split("__", 1)[1] if "__" in tool else tool


def _plugin_tools(plugin):
    """The tools a running plugin gives her: its MCP server's, or the ones it registered itself."""
    from core import mcpclient

    server = getattr(plugin.module, "SERVER", None)
    if server:
        return mcpclient.tools_of(server)
    try:
        import tools

        module = plugin.module.__name__
        return [name for name, entry in list(tools._REGISTRY.items())
                if getattr(entry.get("run"), "__module__", "") == module]
    except Exception:
        return []


def _settings_link(plugin):
    """Its section on the settings page, when it has settings."""
    try:
        from config.schema import SCHEMA

        prefix = f"plugins.{plugin.config}."
        has = any(path.startswith(prefix) for path in SCHEMA)     # what the settings page has a section for
    except Exception:
        has = False
    return f"/settings/#plugins.{plugin.config}" if has else ""


def _title(plugin):
    """Its own TITLE if it has one, else the settings page's heading for it, else its NAME."""
    own = getattr(plugin.module, "TITLE", None)
    if own:
        return str(own)
    try:
        from config.schema import PLUGIN_TITLES

        return PLUGIN_TITLES.get(plugin.config) or PLUGIN_TITLES.get(plugin.name) or plugin.name
    except Exception:
        return plugin.name


def _plugin_rows():
    import plugins

    rows = []
    for name in plugins.names():
        plugin = plugins.get(name)
        if plugin is None:
            continue
        rid = f"plugin:{plugin.name}"
        running = plugin.running()
        error = ""
        live = getattr(plugin.module, "live_state", None)
        if callable(live):
            try:
                error = str((live() or {}).get("error") or "")
            except Exception as e:
                error = str(e)[:200]
        rows.append({
            "id": rid, "kind": "plugin", "name": plugin.name, "title": _title(plugin),
            "about": plugin.summary, "saved": bool(config.plugin_settings(plugin.config).get("enabled")),
            "live": running, "can": plugin.available() or running,
            "why": "" if running else plugin.why_unavailable(), "error": error,
            "tools": _plugin_tools(plugin) if running else [], "settings": _settings_link(plugin),
            "where": "", "config": plugin.config,
        })
    for name, reason in sorted(plugins.broken().items()):
        rows.append({"id": f"broken:{name}", "kind": "broken", "name": name, "title": name,
                     "about": "", "saved": False, "live": False, "can": False,
                     "why": f"didn't load: {reason}", "error": "", "tools": [], "settings": "", "where": ""})
    return rows


def _where(spec):
    """Where a server is, for its row: the address without its query, or the
    command it runs. Never its headers or env - that's where tokens live."""
    if spec.get("url"):
        u = urlsplit(str(spec["url"]))
        return f"{u.scheme}://{u.netloc}{u.path}" if u.netloc else str(spec["url"]).split("?")[0]
    return " ".join([str(spec.get("command") or "")] + [str(a) for a in spec.get("args") or []]).strip()[:120]


def _server_rows():
    """config.json's own servers (a plugin's server has the plugin's row)."""
    import plugins
    from core import mcpclient

    rows = []
    for name, spec in (getattr(config, "MCP_SERVERS", {}) or {}).items():
        if not isinstance(spec, dict) or plugins.get(name):
            continue
        st = mcpclient.server_state(name)
        saved = spec.get("enabled", True) is not False
        why = "" if st["connected"] else (
            st["error"] if st["started"] and saved else
            "not started yet - switch it on" if saved else "")
        rows.append({"id": f"server:{name}", "kind": "server", "name": name, "title": name,
                     "about": " ".join(str(spec.get("prompt") or "").split())[:160],
                     "saved": saved, "live": st["connected"], "can": True, "why": why, "error": "",
                     "tools": mcpclient.tools_of(name) if st["connected"] else [], "settings": "",
                     "where": _where(spec), "approve": bool(spec.get("approve"))})
    return rows


def _overlaps(rows):
    """Rows that are on and give her the same tools, both flagged:
    {row id: [{"with": title, "tools": [names]}]}."""
    on = [(r, {_base(t) for t in r["tools"]}) for r in rows if r["live"] and r["tools"]]
    out = {}
    for i, (a, ta) in enumerate(on):
        for b, tb in on[i + 1:]:
            same = sorted(ta & tb)
            if same:
                out.setdefault(a["id"], []).append({"with": b["title"], "tools": same})
                out.setdefault(b["id"], []).append({"with": a["title"], "tools": same})
    return out


def listing():
    """Everything for the page: {plugins, servers, notes}."""
    from core import mcpclient

    notes = []
    problem = mcpclient.reload_servers()
    if problem:
        notes.append(f"config.json can't be read, so the servers are as Luna started with them: {problem}")
    if (getattr(config, "MCP_SERVERS", {}) or {}) and not getattr(config, "MCP_ENABLED", True):
        notes.append("MCP servers are switched off as a whole (mcp.enabled in config.json): none of them start with Luna.")
    if (getattr(config, "MCP_SERVERS", {}) or {}) and not mcpclient.available():
        notes.append("The MCP SDK isn't installed, so no server can connect: pip install mcp, in Luna's venv.")

    plugin_rows, server_rows = _plugin_rows(), _server_rows()
    rows = plugin_rows + server_rows
    overlap = _overlaps(rows)
    now = time.time()
    with _lock:
        for r in rows:
            last = _last.get(r["id"])
            # what the last switch said: a success for a minute, a failure until it's up
            if last and ((last["ok"] and now - last["at"] > LAST_SHOWN) or (not last["ok"] and r["live"])):
                _last.pop(r["id"], None)
                last = None
            r["busy"] = _busy.get(r["id"], "")
            r["last"] = last
            r["overlap"] = overlap.get(r["id"], [])
            r["tools"] = len(r["tools"])
    return {"plugins": sorted(plugin_rows, key=_rank), "servers": sorted(server_rows, key=_rank), "notes": notes}


def _rank(row):
    """What's on (or meant to be) first, then the rest, each by name."""
    return (0 if row["busy"] or row["live"] else 1 if row["saved"] else 2 if row["kind"] == "broken" else 3,
            row["title"].lower())


# ---------------------------------------------------------------------------
# Switching
# ---------------------------------------------------------------------------
def _say(message):
    try:
        import ui

        ui.add_message("system", message)
    except Exception:
        pass


def switch(rid, on):
    """Start switching one row on or off, in a thread. (ok, message) for the
    page now; the outcome lands in the row's "last" when it's done."""
    kind, _, name = str(rid or "").partition(":")
    if kind not in ("plugin", "server") or not name:
        return False, "nothing to switch"
    with _lock:
        if _busy.get(rid):
            return False, f"{name} is still {_busy[rid]}"
        _busy[rid] = "connecting" if on else "disconnecting"
        changes[0] += 1

    def go():
        try:
            if kind == "plugin":
                import plugins

                ok, message = plugins.switch(name, on)
            else:
                from core import mcpclient

                ok, message = mcpclient.set_server(name, on)
        except Exception as e:
            logbook.exception("connections", "%s %s failed", rid, "on" if on else "off")
            ok, message = False, f"{name}: couldn't {'connect' if on else 'disconnect'}: {e}"
        with _lock:
            _last[rid] = {"ok": bool(ok), "message": str(message), "at": time.time()}
            _busy.pop(rid, None)
            changes[0] += 1
        _say(message)

    threading.Thread(target=go, daemon=True, name=f"connections-{name}").start()
    return True, f"{'Connecting' if on else 'Disconnecting'} {name}..."
