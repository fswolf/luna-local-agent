"""Connections, as a page: everything she can reach, each with a switch.

At /connections/ on the live monitor (her menu's Connections, /connections
in the terminal). The rows and the switching are core/connections.py's,
shared with the terminal's connections pane; this is the page and its API.
"""
import json
import os
import secrets

from core import connections

NAME = "connections"
KEY = secrets.token_urlsafe(24)       # this run's; a POST without it is refused


# ---------------------------------------------------------------------------
# The page (livefeed.add_page)
# ---------------------------------------------------------------------------
def handle(method, sub, body):
    sub = sub or "/"
    if method == "GET" and sub == "/":
        return 200, "text/html; charset=utf-8", PAGE.replace("__KEY__", KEY)
    if method == "GET" and sub == "/api":
        return 200, "application/json", json.dumps(connections.listing())
    if method == "POST" and sub == "/api":
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict) or not secrets.compare_digest(str(data.get("key", "")), KEY):
            return 403, "application/json", json.dumps({"ok": False, "message": "this page is out of date - reload it"})
        action = data.get("action")
        if action not in ("on", "off", "retry"):
            return 400, "application/json", json.dumps({"ok": False, "message": "unknown action"})
        ok, message = connections.switch(data.get("id"), action != "off")
        return 200, "application/json", json.dumps({"ok": ok, "message": message})
    return 404, "text/plain; charset=utf-8", "not found"


def register():
    from web import livefeed

    livefeed.add_page(NAME, "connections", lambda method, sub, body: handle(method, sub, body))


def url():
    from web import livefeed

    return f"{livefeed.url()}/{NAME}/"


def _web_page(name):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), encoding="utf-8") as f:
        return f.read()


PAGE = _web_page("connections.html")
