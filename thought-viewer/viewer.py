"""A window into her reasoning.

    thought-viewer/start.sh      # or: python thought-viewer/viewer.py

opens http://127.0.0.1:8791. The list down the left is every turn the
model thought about, newest first; whatever is selected is laid out on
the right: what you said, the tools it could call, the reply, and the
scratchpad itself, round by round, verbatim. Each part folds away by its
heading, and the reply and the thinking each have their confidence, token
by token, in a fold of its own underneath. Arrow
through the list and the right side follows.

While the assistant is running the page keeps itself current, so it
can sit on a second monitor and show the thinking as the reply is said.

Localhost only, and read-mostly: a turn can be starred, annotated or
deleted, but the reasoning is never edited. What the model thought is
what it thought.
"""
import html
import json
import math
import os
import sys
import threading
import webbrowser

from datetime import datetime

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

PORT = 8791
PAGE_SIZE = 40


def _log():
    from mind import thoughtlog

    return thoughtlog


def _budget():
    """generation.max_tokens from config.json, read fresh - it is the
    ceiling a long think block runs into, so each turn can say how
    close it got."""
    try:
        with open(os.path.join(BASE_DIR, "config.json"), encoding="utf-8") as f:
            return int(json.load(f).get("generation", {}).get("max_tokens") or 0)
    except Exception:
        return 0


def _request_ok(handler, post=False):
    """Only this machine's own page may talk to this server.

    Host must be 127.0.0.1 or localhost on our port: a page on some other
    site that re-points its own name at 127.0.0.1 (DNS rebinding) still
    sends its own name as Host, and is turned away here. A browser always
    sends Origin on a cross-site POST, so that must be ours too. And a
    POST must say application/json - a plain HTML form can't send that,
    and a script on another site can't send it without a preflight that
    this server never answers.

    Served through the live monitor (/memory/, /thoughts/), the monitor
    has already checked Host and Origin against its own port.
    """
    if not getattr(handler, "_checked_by_monitor", False):
        here = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}

        if handler.headers.get("Host") not in here:
            return False

        origin = handler.headers.get("Origin")

        if origin is not None and origin.split("://", 1)[-1] not in here:
            return False

    if post:
        kind = (handler.headers.get("Content-Type") or "").split(";")[0].strip().lower()

        if kind != "application/json":
            return False

    return True


MAX_BODY = 1024 * 1024      # a note or an id: far less than this
MAX_ID = 2 ** 62            # SQLite's integers stop at 2**63: past that it raises OverflowError


def _int(text, default=0):
    """A number from the address (?offset=, ?id=), or default: "abc" or a
    40-digit one is a bad request, not a traceback from the server."""
    try:
        n = int(text) if isinstance(text, int) else int(str(text).strip() or default)
    except ValueError:
        return default
    return max(0, min(n, MAX_ID))


def _length(headers):
    """Content-Length, 0 to MAX_BODY. Negative or broken is 0: read(-1)
    would wait until the page hung up."""
    try:
        return max(0, min(int(headers.get("Content-Length") or 0), MAX_BODY))
    except ValueError:
        return 0


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body, content_type="application/json", extra=()):
        payload = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")

        for key, value in extra:
            self.send_header(key, value)

        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if not _request_ok(self):
            self._send(403, '{"error": "forbidden"}')

            return

        url = urlparse(self.path)
        qs = parse_qs(url.query)
        arg = lambda key: qs.get(key, [""])[0].strip()

        if url.path == "/":
            self._send(200, PAGE, "text/html")
        elif url.path == "/api/rows":
            log = _log()
            where = dict(search=arg("q"), kind=arg("kind"), flag=arg("flag"),
                         day=arg("day"), model=arg("model"))
            offset = _int(arg("offset"))
            self._send(200, json.dumps({
                "total": log.count(**where),
                "stats": log.stats(),
                "offset": offset,
                "page_size": PAGE_SIZE,
                "enabled": log.enabled(),
                "budget": _budget(),
                "baselines": log.baselines(),
                "rows": log.rows(limit=PAGE_SIZE, offset=offset, **where),
            }))
        elif url.path == "/report":
            where = dict(search=arg("q"), kind=arg("kind") or "starred",
                         flag=arg("flag"), day=arg("day"), model=arg("model"))
            self._send(200, report(where), "text/html")
        elif url.path == "/api/tokens":
            row = _int(arg("id"))
            log = _log()
            # each token with how open the choice was there (mind/thoughtlog.py openness);
            # branch: which runs can be branched from: their prompt was kept
            self._send(200, json.dumps({"runs": [[[*t, log.openness(t)] for t in run] for run in log.tokens_for(row)],
                                        "branch": [bool(r) for r in log.requests_for(row)]}))
        elif url.path == "/api/offered":
            # the tools that turn could call (mind/thoughtlog.py offered), null when not kept
            self._send(200, json.dumps(_log().offered(_int(arg("id")))))
        elif url.path == "/api/asked":
            # what that turn asked a bigger model, and the answers (mind/thoughtlog.py asked)
            self._send(200, json.dumps(_log().asked(_int(arg("id")))))
        elif url.path == "/api/export":
            self._send(200, _log().export(), "application/x-ndjson",
                       [("Content-Disposition",
                         'attachment; filename="luna-thoughts.jsonl"')])
        else:
            self._send(404, '{"error":"not found"}')

    def do_POST(self):
        if not _request_ok(self, post=True):
            self._send(403, '{"error": "forbidden"}')

            return

        try:
            length = _length(self.headers)
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("expected a JSON object")
            action = self.path[5:] if self.path.startswith("/api/") else ""
            log = _log()

            if action == "branch":
                # what she'd have said with the runner-up at one token (llm/branch.py)
                from llm import branch

                try:
                    out = branch.branch(_int(body.get("id")), _int(body.get("run")), _int(body.get("index")),
                                        str(body.get("alt", "")))
                except branch.BranchError as e:
                    self._send(200, json.dumps({"ok": False, "error": str(e)}))
                    return
                self._send(200, json.dumps(dict(out, ok=True)))
                return

            if action == "eval":
                # this turn's first tool call as an eval item (training/evalset.py, docs/eval.md)
                from training import evalset

                try:
                    ok, said = evalset.add_turn(_int(body.get("id")))
                except evalset.Bad as e:
                    ok, said = False, str(e)
                self._send(200, json.dumps({"ok": ok, "message": said, **({} if ok else {"error": said})}))
                return

            if action == "delete":
                log.delete_row(_int(body["id"]))
            elif action == "clear":
                log.clear(keep_starred=bool(body.get("keep_starred", True)))
            elif action == "star":
                log.star(_int(body["id"]), bool(body.get("on", True)))
            elif action == "note":
                log.set_note(_int(body["id"]), body.get("note", ""))
            elif action == "recording":
                log.set_enabled(bool(body.get("on")))
            else:
                raise ValueError(f"unknown action {action!r}")

            self._send(200, '{"ok":true}')
        except Exception as e:
            self._send(400, json.dumps({"ok": False, "error": str(e)}))


# ---------------------------------------------------------------------------
# The printable report - /report, starred turns by default
# ---------------------------------------------------------------------------
def _e(text):
    return html.escape(str(text or ""))


def _tokens_html(runs, part):
    """A part of the turn as token spans, shaded by probability - the
    same scale as the viewer, in colours that survive a printer."""
    out = []

    for run in runs:
        for text, kind, lp, _alts in run:
            if kind != part:
                continue

            p = math.exp(lp)
            cls = "" if p >= 0.9 else "p2" if p >= 0.6 else "p3" if p >= 0.3 else "p4"
            out.append(f'<span class="{cls}">{_e(text)}</span>' if cls else _e(text))

    return "".join(out)


def report(where):
    log = _log()
    rows = log.rows(limit=500, **where)
    rows.reverse()  # oldest first reads like a diary
    what = {"starred": "Starred turns", "flagged": "Flagged turns",
            "scored": "Turns with confidence"}.get(where.get("kind"), "Selected turns")
    parts = []

    for r in rows:
        when = r["timestamp"].replace("T", "  ")
        meta = [m for m in (
            r.get("source") if r.get("source") not in ("", "typed") else "",
            " · ".join(x for x in (r.get("mood_e"), r.get("mood_w")) if x),
            f"{r['seconds']}s" if r.get("seconds") else "",
            f"{r['conf']:.0%} sure" if r.get("conf") is not None else "",
            ", ".join(r.get("tools") or []),
            r.get("model") or "",
        ) if m]
        runs = log.tokens_for(r["id"]) if r.get("n_tokens") else []
        said = _tokens_html(runs, "a") if runs else ""
        flags = "".join(
            f"<li><b>{_e(f.split(': ', 1)[0])}</b>"
            f"{(': ' + _e(f.split(': ', 1)[1])) if ': ' in f else ''}</li>"
            for f in r.get("flags") or []
        )
        parts.append(f"""
<section class="turn">
  <div class="when">{_e(when)}{' &middot; ' + _e(' · '.join(meta)) if meta else ''}{' &nbsp;&#9733;' if r.get('starred') else ''}</div>
  <h3>You said</h3><p class="you">{_e(r['user_text'])}</p>
  <h3>Reply</h3><p class="said">{said or _e(r['answer'] or '(nothing)')}</p>
  {f'<h3>Flags</h3><ul class="flags">{flags}</ul>' if flags else ''}
  {f'<h3>Your note</h3><p class="note">{_e(r["note"])}</p>' if r.get('note') else ''}
  {f'<h3>Thinking</h3><pre class="think">{_e(r["reasoning"])}</pre>' if r.get('reasoning') else ''}
</section>""")

    shading = any(r.get("n_tokens") for r in rows)
    legend = ('<p class="legend">Replies are shaded by how sure the model was of each word: '
              'unshaded 90%+, <span class="p2">60&ndash;90%</span>, '
              '<span class="p3">30&ndash;60%</span>, <span class="p4">under 30%</span>.</p>'
              if shading else "")
    body = "".join(parts) or "<p>Nothing here yet: star a turn in the viewer first.</p>"

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Thoughts - {_e(what.lower())}</title>
<style>
  @page {{ margin: 18mm 16mm; }}
  body {{ font: 11.5pt/1.55 Georgia, "Noto Serif", serif; color: #1d1a26; background: #fff;
          max-width: 760px; margin: 0 auto; padding: 24px 18px 60px; }}
  header {{ border-bottom: 2px solid #7c5cc4; margin-bottom: 18px; padding-bottom: 8px; }}
  h1 {{ font: 600 20pt system-ui, sans-serif; color: #5b3fa6; margin: 0; }}
  .sub {{ font: 10pt system-ui, sans-serif; color: #6b6480; margin-top: 2px; }}
  .bar {{ position: sticky; top: 0; background: #fff; padding: 8px 0; text-align: right; }}
  .bar button {{ font: 600 11pt system-ui, sans-serif; background: #7c5cc4; color: #fff;
                 border: 0; border-radius: 6px; padding: 7px 14px; cursor: pointer; }}
  .turn {{ border-top: 1px solid #ddd6ee; padding: 14px 0 6px; break-inside: avoid-page; }}
  .when {{ font: 9.5pt system-ui, sans-serif; color: #6b6480; }}
  h3 {{ font: 600 8.5pt system-ui, sans-serif; text-transform: uppercase; letter-spacing: .08em;
        color: #8a80a8; margin: 10px 0 2px; }}
  p {{ margin: 0; white-space: pre-wrap; }}
  .you {{ font-weight: 600; }}
  .said {{ border-left: 3px solid #5fb88a; padding-left: 10px; }}
  .note {{ background: #fbf6e3; padding: 6px 9px; border-radius: 4px; }}
  .flags {{ margin: 0; padding-left: 18px; color: #8a2a48; font-size: 10.5pt; }}
  .think {{ font: 9.5pt/1.5 ui-monospace, "DejaVu Sans Mono", monospace; white-space: pre-wrap;
            word-break: break-word; background: #f5f2fb; border: 1px solid #e4dcf4; border-radius: 6px;
            padding: 8px 10px; margin: 0; color: #3a3350; }}
  .legend {{ font: 9.5pt system-ui, sans-serif; color: #6b6480; margin-bottom: 8px; }}
  .p2 {{ background: #ece4fb; }} .p3 {{ background: #f8e3bf; }} .p4 {{ background: #f6c4d0; }}
  .p2, .p3, .p4 {{ border-radius: 2px; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  @media print {{ .bar {{ display: none; }} body {{ padding: 0; }} }}
</style></head><body>
<div class="bar"><button onclick="print()">Save as PDF</button></div>
<header><h1>Thoughts</h1>
<div class="sub">{_e(what)} &middot; {len(rows)} turn{'s' if len(rows) != 1 else ''} &middot; exported {datetime.now():%d %B %Y, %H:%M}</div></header>
{legend}{body}
</body></html>"""


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Thoughts</title>
<style>
:root{--t-bg:#0e0a16;--t-deep:#000000;--t-text:#e6dcff;--t-hi:#ffffff;--t-accent:#c49dff;--t-accent2:#7c5cc4;--t-pink:#ff8fd0;--t-ok:#7fe0a8;--t-warn:#ffcf7a;--t-bad:#ff8a8a;--t-info:#7fcfcf;--t-c-15122a:#15122a;--t-c-1b1829:#1b1829;--t-c-201c33:#201c33;--t-c-2d2548:#2d2548;--t-c-3a3060:#3a3060;--t-c-3f6b6b:#3f6b6b;--t-c-3f7a5a:#3f7a5a;--t-c-5a2a40:#5a2a40;--t-c-5a4a1a:#5a4a1a;--t-c-8880a8:#8880a8;--t-c-8a6a3a:#8a6a3a;--t-c-8a7a3a:#8a7a3a;--t-c-9f93c4:#9f93c4;--t-c-a8d8b8:#a8d8b8;--t-c-b9aee0:#b9aee0;--t-c-d9d4ec:#d9d4ec;--t-c-e06c8a:#e06c8a;--t-c-e0b06c:#e0b06c;--t-c-e8b8c8:#e8b8c8;--t-c-e8c35a:#e8c35a;--t-c-e8dca8:#e8dca8;--t-c-ffe9a0:#ffe9a0;}
  :root {
    --bg: color-mix(in srgb,var(--t-info) 4%,var(--t-bg)); --panel: var(--t-c-1b1829); --panel2: var(--t-c-201c33); --line: var(--t-c-2d2548);
    --text: var(--t-c-d9d4ec); --dim: var(--t-c-8880a8); --accent: var(--t-accent); --accent-dim: var(--t-accent2);
    --cyan: var(--t-info); --danger: var(--t-c-e06c8a); --ok: color-mix(in srgb,var(--t-ok) 95%,var(--t-bg)); --amber: var(--t-c-e0b06c);
    --gold: var(--t-c-e8c35a); --think-bg: var(--t-c-15122a); --think-border: var(--t-c-3a3060);
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; }
  body {
    margin: 0; background: var(--bg); color: var(--text);
    font: 14px/1.5 system-ui, sans-serif; display: flex; flex-direction: column;
  }
  button {
    background: none; border: 1px solid var(--line); color: var(--dim);
    border-radius: 6px; padding: 3px 10px; font-size: 12px; cursor: pointer;
    white-space: nowrap; font-family: inherit;
  }
  button:hover { color: var(--text); border-color: var(--accent-dim); }
  button.on { color: var(--accent); border-color: var(--accent-dim); }
  button.live.on { color: var(--ok); border-color: var(--ok); }
  #rec { display: inline-flex; align-items: center; gap: 6px; }
  #rec .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--line); }
  #rec.on { color: var(--danger); border-color: color-mix(in srgb,var(--t-pink) 41%,var(--t-deep)); }
  #rec.on .dot { background: var(--danger); box-shadow: 0 0 6px var(--danger); }
  button.danger:hover { color: var(--danger); border-color: var(--danger); }
  button:disabled { opacity: .3; cursor: default; }
  mark { background: var(--t-c-5a4a1a); color: var(--t-c-ffe9a0); border-radius: 2px; }
  kbd { font: 11px ui-monospace, monospace; color: var(--dim); }

  /* ---- top ---- */
  header { padding: 14px 18px 10px; border-bottom: 1px solid var(--line); background: var(--panel); }
  .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  h1 { font-size: 18px; margin: 0 14px 0 0; color: var(--accent); }
  #meta { color: var(--dim); font-size: 12.5px; }
  #meta .warn { color: var(--amber); }
  #meta .off { color: var(--danger); }
  #search {
    flex: 1 1 200px; max-width: 420px; min-width: 160px; padding: 7px 11px; border-radius: 8px;
    border: 1px solid var(--line); background: var(--bg); color: var(--text);
    font-size: 13px; outline: none;
  }
  #search:focus { border-color: var(--accent-dim); }
  .top { flex-wrap: nowrap; }
  .top #meta { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  #statsbtn { border: 0; padding: 0; font-size: 12.5px; text-decoration: underline dotted; text-underline-offset: 3px; }
  #stats { display: flex; flex-wrap: wrap; gap: 4px 22px; margin-top: 8px; color: var(--dim); font-size: 12.5px; }
  #stats[hidden] { display: none; }
  .filters { margin-top: 12px; }
  select {
    background: var(--bg); border: 1px solid var(--line); color: var(--dim); border-radius: 8px;
    padding: 6px 8px; font: 12.5px system-ui, sans-serif; width: 145px; cursor: pointer; outline: none;
  }
  select:hover, select:focus { border-color: var(--accent-dim); color: var(--text); }
  select option { background: var(--panel); color: var(--text); }
  #flagsel.on { color: var(--danger); border-color: var(--danger); }
  #modelsel.on { color: var(--cyan); border-color: var(--t-c-3f6b6b); }
  #daychip { color: var(--cyan); border-color: var(--t-c-3f6b6b); }
  .chips { display: flex; gap: 6px; flex: 1 1 auto; overflow-x: auto; scrollbar-width: none; }
  .menu { position: relative; }
  #morebtn { font-size: 14px; line-height: 1; padding: 3px 9px; }
  #more {
    position: absolute; right: 0; top: calc(100% + 4px); z-index: 5; min-width: 150px;
    background: var(--panel2); border: 1px solid var(--line); border-radius: 8px; padding: 4px;
    display: flex; flex-direction: column; box-shadow: 0 6px 20px #0008;
  }
  #more[hidden] { display: none; }
  #more a, #more button { border: 0; text-align: left; color: var(--text); text-decoration: none;
                          font-size: 12.5px; padding: 6px 10px; border-radius: 5px; }
  #more a:hover, #more button:hover { background: var(--line); }
  #more .danger { color: var(--danger); }
  .pill.model { color: var(--dim); font-family: ui-monospace, monospace; font-size: 10px; }

  /* ---- two panes ---- */
  main { flex: 1; display: grid; grid-template-columns: minmax(300px, 380px) minmax(0, 1fr); min-height: 0; }
  #list { overflow: hidden auto; border-right: 1px solid var(--line); padding: 6px 0 40px; }
  #detail { overflow-y: auto; padding: 18px 32px 60px; }

  .day {
    position: sticky; top: 0; background: var(--bg); z-index: 1;
    color: var(--dim); font-size: 12px; font-weight: 600; text-transform: capitalize;
    padding: 12px 16px 5px; cursor: pointer;
  }
  .day:hover { color: var(--cyan); }
  .item {
    padding: 8px 16px 9px; border-left: 3px solid transparent; cursor: pointer;
  }
  .item:hover { background: var(--panel); }
  .item.sel { background: var(--panel2); border-left-color: var(--accent); }
  .item .l1 { display: flex; flex-wrap: wrap; gap: 3px 7px; align-items: center; font-size: 12px; color: var(--dim); }
  .item .l1 .t, .sure { font-variant-numeric: tabular-nums; }
  .item .l1 .sure { margin-left: auto; border: 0; padding: 0; font-size: 11.5px; }
  .item .you { margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .item .hl { color: var(--t-c-9f93c4); font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-style: italic; }
  .pill {
    font-size: 10.5px; border-radius: 20px; padding: 0 7px; border: 1px solid var(--line); color: var(--dim);
    white-space: nowrap;
  }
  .pill.src { color: var(--accent); border-color: var(--accent-dim); }
  .pill.tool { color: var(--cyan); border-color: var(--t-c-3f6b6b); }
  .pill.flag { color: var(--danger); border-color: var(--danger); }
  .pill.warn { color: var(--amber); border-color: var(--t-c-8a6a3a); }
  .pill.ok { color: var(--ok); border-color: var(--t-c-3f7a5a); }
  .pill.star { color: var(--gold); border-color: var(--t-c-8a7a3a); }
  .empty { color: var(--dim); font-size: 13px; padding: 20px 16px; }
  #pager { display: flex; gap: 8px; align-items: center; padding: 12px 16px; color: var(--dim); font-size: 12px; }

  /* ---- detail ---- */
  #detail .hint { color: var(--dim); font-size: 13px; max-width: 520px; line-height: 1.7; }
  .dhead { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-bottom: 14px; }
  .dhead .when { font-size: 13.5px; font-variant-numeric: tabular-nums; margin-right: 4px; }
  .starbtn { border: 0; font-size: 20px; padding: 0 4px; color: var(--dim); line-height: 1; }
  .starbtn.on, .starbtn:hover { color: var(--gold); }
    .dhead .sp { flex: 1; }
  .lab { color: var(--dim); font-size: 12px; margin: 10px 0 4px; }
  section { border-top: 1px solid var(--line); padding: 10px 0 14px; }
  .shead { display: flex; align-items: center; gap: 10px; min-height: 26px; margin-bottom: 6px; }
  .sname { border: 0; padding: 0; font-size: 13px; font-weight: 600; color: var(--accent); }
  .sname::before { content: "▾"; display: inline-block; width: 15px; margin-left: -3px; color: var(--dim); font-weight: 400; }
  .shut .sname::before { content: "▸"; }
  .shut .sbody { display: none; }
  .shut .shead { margin-bottom: 0; }
  .shut { padding-bottom: 10px; }
  section.how { border-top: 0; padding-top: 0; }   /* belongs to the part above it */
  .sside { display: flex; align-items: center; gap: 8px; margin-left: auto; }
  .txt { white-space: pre-wrap; word-break: break-word; }
  .you .txt { font-size: 15.5px; }
  .folded .txt { max-height: 9.6em; overflow: hidden; -webkit-mask-image: linear-gradient(#000 60%, transparent); mask-image: linear-gradient(#000 60%, transparent); }
  .folded.whole .txt { max-height: none; -webkit-mask-image: none; mask-image: none; }
  .folded button { margin-top: 6px; }
  .said .sbody > .txt { color: var(--t-c-a8d8b8); border-left: 3px solid var(--ok); padding-left: 14px; line-height: 1.6; }
  .decided { color: var(--t-c-b9aee0); font-style: italic; margin-bottom: 10px; }
  .flagbox { background: color-mix(in srgb,var(--t-bad) 9%,var(--t-bg)); border-radius: 8px; padding: 8px 12px; margin: 0 0 14px; }
  .flagbox div { font-size: 13px; color: var(--t-c-e8b8c8); }
  .flagbox b { color: var(--danger); }
  .round { margin: 0 0 10px; }
  .round .rl { display: flex; gap: 8px; align-items: center; margin-bottom: 4px; font-size: 12px; color: var(--cyan); }
  .round .rl { flex-wrap: wrap; }
  .round .rl span { white-space: nowrap; }
  .round .rl .n { color: var(--dim); }
  .round .rl code { color: var(--cyan); background: color-mix(in srgb,var(--t-info) 20%,var(--t-deep)); padding: 0 5px; border-radius: 4px; font-size: 11.5px; word-break: break-word; min-width: 0; }
  .think {
    background: var(--think-bg); border: 1px solid var(--think-border); border-radius: 8px;
    padding: 12px 14px; font: 13px/1.65 ui-monospace, "Cascadia Mono", monospace;
    white-space: pre-wrap; word-break: break-word; color: color-mix(in srgb,var(--t-text) 86%,var(--t-bg));
  }
  .think .cut { color: var(--danger); font-style: italic; }

  /* token confidence - colour is the probability the model gave the
     token it actually picked */
  .tokbox { background: var(--panel); border: 1px solid var(--line); border-radius: 8px;
            padding: 12px 14px; white-space: pre-wrap; word-break: break-word; line-height: 1.75; }
  .tokbox.thinking { background: var(--think-bg); border-color: var(--think-border);
                     font: 13px/1.75 ui-monospace, "Cascadia Mono", monospace; color: color-mix(in srgb,var(--t-text) 86%,var(--t-bg)); }
  .tk { border-radius: 3px; cursor: default; }
  .tk.p2 { background: rgba(196,157,255,.10); }
  .tk.p3 { background: rgba(224,176,108,.28); }
  .tk.p4 { background: rgba(224,108,138,.42); color: var(--t-hi); }
  .tk:hover, .tk.pin { outline: 1px solid var(--accent); }
  .legend { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; font-size: 11.5px; color: var(--dim); margin: 4px 0 6px; }
  .legend .tk { padding: 0 5px; }
  .legend .by { display: inline-flex; border: 1px solid var(--line); border-radius: 6px; overflow: hidden; }
  .legend .by button { border: 0; border-radius: 0; background: none; color: var(--dim); padding: 2px 9px; font-size: 11.5px; }
  .legend .by button.on { background: var(--panel2); color: var(--t-hi); }
  /* the same colours, by how open each choice was instead */
  .byopen .tk, .legend.byopen .tk { background: none; color: inherit; }
  .byopen .tk.o2 { background: rgba(196,157,255,.10); }
  .byopen .tk.o3 { background: rgba(224,176,108,.28); }
  .byopen .tk.o4 { background: rgba(224,108,138,.42); color: var(--t-hi); }
  .ofline { display: flex; flex-wrap: wrap; gap: 6px; align-items: baseline; margin: 5px 0; font-size: 12.5px; }
  .ofwhat { color: var(--dim); width: 104px; flex: none; }
  .askbox { display: grid; grid-template-columns: 104px minmax(0, 1fr); gap: 8px 0; font-size: 13.5px; }
  .askbox + .askbox { margin-top: 14px; border-top: 1px dashed var(--line); padding-top: 14px; }
  .askbox .ofwhat { font-size: 12.5px; }
  .askt { white-space: pre-wrap; overflow-wrap: anywhere; }
  .askt.ans { border-left: 3px solid var(--accent-dim); padding-left: 12px; }
  .askt.code { font-family: ui-monospace, monospace; font-size: 12.5px; }
  .askt.bad { color: var(--danger); }
  @media (max-width: 600px) { .askbox { grid-template-columns: minmax(0, 1fr); gap: 3px 0; } .askt { margin-bottom: 8px; } }
  .ofcount { color: var(--dim); font-size: 12px; }
  .ofcount.used { color: var(--ok); }
  .ofline .pills { display: flex; flex-wrap: wrap; gap: 6px; flex: 1; min-width: 0; }
  .ofheld { color: var(--dim); flex: 1; min-width: 200px; }
  .ofline .pill { cursor: pointer; background: none; }
  .ofline .pill.used, .ofnames .used { color: var(--t-ok); border-color: var(--t-ok); }
  .ofnames { margin: 2px 0 8px 110px; line-height: 1.9; }
  .ofnames code { background: var(--panel2); border-radius: 4px; padding: 1px 6px; margin-right: 6px; font-size: 12px; }
  .tokinfo { min-height: 22px; font-size: 12.5px; color: var(--text); margin: 6px 0 2px; }
  .tokinfo code { background: var(--panel2); border-radius: 4px; padding: 0 5px; color: var(--accent); }
  .tokinfo .alt { color: var(--dim); }
  .tk.fork { cursor: pointer; }
  .lead { color: var(--dim); font-size: 13px; }
  .choices { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 10px 0 6px; }
  .choice {
    display: inline-flex; align-items: baseline; gap: 8px; padding: 6px 12px; font-size: 13.5px;
    border: 1px solid var(--accent-dim); border-radius: 8px; color: var(--text);
    background: linear-gradient(90deg, color-mix(in srgb,var(--accent) 24%,transparent) var(--p), transparent var(--p));
  }
  button.choice:hover { border-color: var(--accent); color: var(--t-hi); }
  .choice b { font-weight: 600; }
  .choice i { font-style: normal; font-size: 12px; color: var(--dim); font-variant-numeric: tabular-nums; }
  .choice em { font-style: normal; font-size: 11.5px; color: var(--ok); }
  .choice.took { border: 1px dashed var(--line); cursor: default; }
  .choice[hidden] { display: none; }
  .place { margin-top: 14px; }
  .placehead { display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }
  .placehead button { margin-left: auto; }
  .branch { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 10px; }
  .went { background: var(--panel); border: 1px solid var(--line); border-top: 2px solid var(--accent-dim); border-radius: 8px;
          padding: 8px 12px 10px; white-space: pre-wrap; word-break: break-word; font-size: 13.5px; }
  .went.was { border-top-color: var(--ok); }
  .went .lab { margin: 0 0 4px; }
  .went b { color: var(--accent); font-weight: 600; }
  .went.was b { color: var(--ok); }
  .went.busy { opacity: .6; }
  .went.failed { color: var(--danger); border-top-color: var(--danger); }
  textarea.note {
    width: 100%; min-height: 40px; resize: vertical; margin-top: 4px;
    background: var(--bg); color: var(--t-c-e8dca8); border: 1px dashed var(--line); border-radius: 6px;
    padding: 7px 10px; font: 13px/1.5 system-ui, sans-serif;
  }
  textarea.note:focus { border-style: solid; border-color: var(--accent-dim); outline: none; }
  .dfoot { display: flex; gap: 8px; margin-top: 16px; align-items: center; color: var(--dim); font-size: 12px; }
  .dfoot .sp { flex: 1; }
  #status { position: fixed; bottom: 12px; right: 16px; font-size: 13px; color: var(--ok); opacity: 0; transition: opacity .3s; }
  #back { display: none; }

  @media (max-width: 880px) {
    main { grid-template-columns: 1fr; }
    #list { border-right: 0; }
    body.showing #list { display: none; }
    body:not(.showing) #detail { display: none; }
    #back { display: inline-block; }
  }
  @media (max-width: 600px) {
    header { padding: 10px 12px 8px; }
    .top { flex-wrap: wrap; }
    .top #meta { order: 9; flex-basis: 100%; white-space: normal; }
    .top .sp { flex: 1; }
    #search { min-width: 0; flex-basis: 100%; }
    select { flex: 1 1 40%; min-width: 0; width: auto; }
    #detail { padding: 14px 14px 50px; }
    .ofwhat { width: 100%; } .ofheld { min-width: 0; } .ofnames { margin-left: 0; }
  }
</style></head><body>

<header>
  <div class="row top">
    <h1>Thoughts</h1>
    <div id="meta">loading…</div>
    <span class="sp"></span>
    <button id="rec" onclick="toggleRecording()" title="record the reasoning - saved to config.json, same as /set thoughts.enabled"><span class="dot"></span><span id="rectext">recording</span></button>
    <button class="live on" onclick="toggleLive()" title="refresh as new turns arrive">live</button>
    <div class="menu">
      <button id="morebtn" onclick="menu()" title="more">⋯</button>
      <div id="more" hidden>
        <a href="report?kind=starred" target="_blank" title="a printable page of your starred turns - Save as PDF from there">starred as PDF</a>
        <a id="livelink" href="http://127.0.0.1:8792/" target="_blank" title="watch the thinking as it happens (while the app is running)">watch live ↗</a>
        <a href="api/export" download>export</a>
        <button class="danger" onclick="clearAll()">clear…</button>
      </div>
    </div>
  </div>
  <div id="stats" hidden></div>
  <div class="row filters">
    <input id="search" placeholder="Search thinking, messages, replies, notes  ( / )" autocomplete="off">
    <div id="kindchips" class="chips">
      <button class="on" data-kind="">all</button>
      <button data-kind="tools">used tools</button>
      <button data-kind="voice">voice</button>
      <button data-kind="reminder">reminders</button>
      <button data-kind="starred">★ starred</button>
      <button data-kind="flagged">flagged</button>
      <button data-kind="scored" title="turns recorded on llama-server, with token confidence">confidence</button>
      <button data-kind="introspect" title="turns where the model looked at its own numbers (introspect)">introspected</button>
      <button data-kind="rethink" title="second looks: the same question asked again behind the scenes because the first answer was shaky. Only a correction was said out loud">second looks</button>
    </div>
    <button id="daychip" style="display:none" onclick="setDay('')"></button>
    <select id="flagsel" hidden title="only turns with this flag"></select>
    <select id="modelsel" hidden title="only this model's turns (and how often it was flagged)"></select>
  </div>
</header>

<main>
  <div id="list"></div>
  <div id="detail"></div>
</main>
<div id="status"></div>

<script>
const $ = id => document.getElementById(id);
const S = {offset: 0, total: 0, pageSize: 40, q: "", kind: "", flag: "", day: "", model: "",
           live: true, sel: null, rows: [], budget: 0, newest: -1, timer: null};

function flash(msg, bad) {
  const el = $("status"); el.textContent = msg;
  el.style.color = bad ? "var(--danger)" : "var(--ok)";
  el.style.opacity = 1; setTimeout(() => el.style.opacity = 0, 1800);
}
async function api(action, body) {
  const r = await fetch("api/" + action, {method: "POST",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify(body || {})});
  const d = await r.json().catch(() => ({}));
  if (!r.ok || !d.ok) { flash(d.error || "failed", true); throw new Error(); }
  return d;
}
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}
// Where a turn came from. A second look (adaptive: rethink or vote) is an
// answer checked behind the scenes and never said unless it corrected the
// first, so it says which, or it reads like a reply that went missing.
const SOURCES = {
  rethink: ["second look · not said", "the same question asked again behind the scenes because the first answer was shaky; the first answer was kept, so this was never said"],
  correction: ["correction · said", "a second look that disagreed on a fact: this answer replaced the first one, on screen and in history"],
};
function srcPill(source) {
  const [text, title] = SOURCES[source] || [source, ""];
  const p = el("span", "pill src", text);
  if (title) p.title = title;
  return p;
}
function marked(text) {
  const frag = document.createDocumentFragment();
  if (!S.q) { frag.appendChild(document.createTextNode(text)); return frag; }
  const re = new RegExp(S.q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "ig");
  let last = 0, m;
  while ((m = re.exec(text))) {
    frag.appendChild(document.createTextNode(text.slice(last, m.index)));
    frag.appendChild(el("mark", null, m[0]));
    last = m.index + m[0].length; if (!m[0].length) re.lastIndex++;
  }
  frag.appendChild(document.createTextNode(text.slice(last)));
  return frag;
}
// What's open and what's shown, remembered in this browser.
function kept(key, or) { try { const v = localStorage.getItem("thoughts." + key); return v == null ? or : v === "1"; } catch { return or; } }
function keep(key, on) { try { localStorage.setItem("thoughts." + key, on ? "1" : "0"); } catch {} }
const k = n => n >= 1000 ? (n / 1000).toFixed(1) + "k" : String(n);
const tokens = r => Math.round(r.reasoning.length / 4);
function dayLabel(ts) {
  const d = new Date(ts), now = new Date(), y = new Date(now); y.setDate(now.getDate() - 1);
  const same = (a, b) => a.toDateString() === b.toDateString();
  if (same(d, now)) return "today"; if (same(d, y)) return "yesterday";
  return d.toLocaleDateString(undefined, {weekday: "long", month: "short", day: "numeric"});
}

// ---- loading ----
async function load(quiet) {
  const p = new URLSearchParams({offset: S.offset, kind: S.kind, flag: S.flag, day: S.day, model: S.model});
  if (S.q) p.set("q", S.q);
  const d = await fetch("api/rows?" + p).then(r => r.json());
  const top = d.rows.length ? d.rows[0].id : 0;
  if (quiet && top === S.newest && d.total === S.total) return;
  S.newest = top; S.total = d.total; S.pageSize = d.page_size; S.budget = d.budget; S.rows = d.rows;
  S.base = d.baselines || {};
  meta(d); flagChips(d.stats); modelChips(d.stats); list();
  if (S.sel == null && d.rows.length && !quiet) select(d.rows[0].id, true);
  else if (S.sel != null) {
    const r = d.rows.find(x => x.id === S.sel);
    if (r) { if (!quiet || JSON.stringify(r) !== S.laid) detail(r); } else if (!quiet) { S.sel = null; if (d.rows.length) select(d.rows[0].id, true); else detail(null); }
  }
  if (!d.rows.length) detail(null);
}
// The model being looked at (the filter, or whichever answered last): its
// usual, and the rethink_below that fits it (its bottom 15%)
function usual(d) {
  const m = S.model || (d.rows[0] || {}).model || "", b = (d.baselines || {})[m];
  if (!b) return "";
  return `<span title="${shortModel(m)}: the middle 70% of its last ${b.n} replies. A reply under ${pct(b.low)} is in its bottom 15%: ` +
    `adaptive.rethink_below ${b.low.toFixed(2)} gives those a second look">usually ${pct(b.low)} to ${pct(b.high)} sure; ` +
    `rethink_below fits at ${b.low.toFixed(2)}</span>`;
}
function meta(d) {
  const st = d.stats, share = st.total ? Math.round(100 * st.cut_off / st.total) : 0;
  $("meta").innerHTML =
    `<button id="statsbtn" title="the numbers behind it">${st.total} turn${st.total === 1 ? "" : "s"}</button>` +
    ((S.q || S.kind || S.flag || S.day || S.model) ? ` · ${S.total} shown` : "") +
    (st.flagged ? ` · <span class="warn">${st.flagged} flagged</span>` : "") +
    (share >= 15 ? ` · <span class="warn">${share}% cut off: raise max_tokens or lower generation.reasoning</span>` : "") +
    (d.enabled ? "" : ` · <span class="off">not recording: new turns aren't kept</span>`);
  $("statsbtn").onclick = () => { const on = $("stats").hidden; $("stats").hidden = !on; keep("stats", on); };
  $("stats").hidden = !kept("stats", false);
  $("stats").innerHTML = !st.total ? "" : [`median turn: ${k(st.chars)} characters of thinking${st.seconds ? `, ${st.seconds}s` : ""}`,
    `${st.tools} turns used tools`, st.cut_off ? `${st.cut_off} cut off (${share}%)` : "", usual(d)].filter(Boolean).map(x => `<span>${x}</span>`).join("");
  S.enabled = d.enabled;
  $("rec").classList.toggle("on", d.enabled);
  $("rectext").textContent = d.enabled ? "recording" : "paused";
  const dc = $("daychip");
  dc.style.display = S.day ? "" : "none";
  dc.textContent = S.day ? `${dayLabel(S.day + "T12:00")} ✕` : "";
}
function opt(value, text) { const o = el("option", null, text); o.value = value; return o; }
function flagChips(st) {
  const sel = $("flagsel"), codes = Object.entries(st.by_flag || {}).sort((a, b) => b[1] - a[1]);
  if (S.flag && !codes.some(c => c[0] === S.flag)) codes.unshift([S.flag, 0]);
  sel.hidden = !codes.length;
  sel.replaceChildren(opt("", "flag: any"), ...codes.map(([c, n]) => opt(c, `${c} (${n})`)));
  sel.value = S.flag; sel.classList.toggle("on", !!S.flag);
}
function modelChips(st) {
  // Only once there's a comparison to make. One model is a fact, not a
  // breakdown; two is "which one lies less", as a number from your own turns.
  const sel = $("modelsel"), ms = st.by_model || [];
  sel.hidden = ms.length < 2 && !S.model;
  sel.replaceChildren(opt("", "model: any"), ...ms.map(m => {
    const o = opt(m.model, `${shortModel(m.model)} · ${m.total} turns, ${m.total ? Math.round(100 * m.flagged / m.total) : 0}% flagged`);
    o.title = m.model; return o;
  }));
  if (S.model && !ms.some(m => m.model === S.model)) sel.appendChild(opt(S.model, shortModel(S.model)));
  sel.value = S.model; sel.classList.toggle("on", !!S.model);
}
function shortModel(m) {
  // "qwen3.5-9b-the-defiant-fable-uncensored-heretic-neo-imatrix-max-mtp" is
  // not a chip. Keep the family and the size.
  const s = (m || "(unknown)").replace(/^.*\//, "");
  return s.length > 28 ? s.slice(0, 26) + "…" : s;
}

// ---- the list ----
function list() {
  const box = $("list"); box.replaceChildren();
  if (!S.rows.length) {
    box.appendChild(el("div", "empty", (S.q || S.kind || S.flag || S.day || S.model)
      ? "nothing matches" : "nothing recorded yet - a turn is kept here every time the model thinks before answering"));
    return;
  }
  let day = "";
  for (const r of S.rows) {
    const d = r.timestamp.slice(0, 10);
    if (d !== day) {
      const h = el("div", "day", dayLabel(r.timestamp)); h.title = "only this day";
      h.onclick = () => setDay(S.day === d ? "" : d); box.appendChild(h); day = d;
    }
    box.appendChild(item(r));
  }
  const pg = el("div"); pg.id = "pager";
  const prev = el("button", null, "← newer"), next = el("button", null, "older →");
  prev.disabled = S.offset === 0; next.disabled = S.offset + S.pageSize >= S.total;
  prev.onclick = () => page(-1); next.onclick = () => page(1);
  pg.append(prev, el("span", null, `page ${Math.floor(S.offset / S.pageSize) + 1} of ${Math.max(1, Math.ceil(S.total / S.pageSize))}`), next);
  box.appendChild(pg);
}
// How sure, against this model's own normal (thoughtlog.baselines: its last
// 300 replies): a 9B sits around 45-50% on everyday replies, so a fixed 60%
// line painted every one of them amber. Low and high are its bottom and top
// 15%. A model with too few replies yet is read against 60%, as before.
function surePill(r, long) {
  const b = (S.base || {})[r.model || ""];
  const band = !b ? (r.conf < 0.6 ? "low" : "") : r.conf < b.low ? "low" : r.conf > b.high ? "high" : "";
  const p = el("span", "pill" + (band === "low" ? " warn" : band === "high" ? " ok" : ""),
    pct(r.conf) + " sure");   // the colour says low or high; the tooltip says against what
  p.title = (b ? `this model's usual: ${pct(b.low)} to ${pct(b.high)}, median ${pct(b.median)} (last ${b.n} replies)`
              : "not enough replies from this model yet to know its usual: read against 60%") +
    `\nmean probability of the reply's tokens · ${r.low_tokens} of them under 30%`;
  return p;
}
function item(r) {
  const it = el("div", "item" + (r.id === S.sel ? " sel" : "")); it.dataset.id = r.id;
  it.onclick = () => select(r.id);
  const l1 = el("div", "l1");
  l1.appendChild(el("span", "t", r.timestamp.slice(11, 16)));
  if (r.starred) l1.appendChild(el("span", "pill star", "★"));
  if (r.source && r.source !== "typed") l1.appendChild(srcPill(r.source));
  const used = [...new Set(r.tools)], times = t => r.tools.filter(x => x === t).length;
  for (const t of used.slice(0, 1)) l1.appendChild(el("span", "pill tool", t + (times(t) > 1 ? ` ×${times(t)}` : "")));
  if (used.length > 1) { const m = el("span", "pill tool", "+" + (used.length - 1)); m.title = used.slice(1).join(", "); l1.appendChild(m); }
  if (r.flags.length) l1.appendChild(el("span", "pill flag", r.flags.length === 1 ? r.flags[0].split(":")[0] : r.flags.length + " flags"));
  if (S.budget && tokens(r) > S.budget * 0.6) l1.appendChild(el("span", "pill warn", "~" + k(tokens(r)) + " tok"));
  if (r.conf != null) { const c = surePill(r); c.classList.add("sure"); l1.appendChild(c); }
  it.appendChild(l1);
  const you = el("div", "you"); you.appendChild(marked(r.user_text)); it.appendChild(you);
  if (r.highlight) { const h = el("div", "hl"); h.appendChild(marked(r.highlight)); it.appendChild(h); }
  return it;
}
function select(id, silent) {
  S.sel = id;
  for (const it of document.querySelectorAll(".item")) it.classList.toggle("sel", +it.dataset.id === id);
  const r = S.rows.find(x => x.id === id);
  if (r) detail(r);
  if (!silent) document.body.classList.add("showing");
  location.hash = id;
  document.querySelector(".item.sel")?.scrollIntoView({block: "nearest"});
}
function page(dir) { S.offset = Math.max(0, S.offset + dir * S.pageSize); S.sel = null; load(); }
function setDay(d) { S.day = d; S.offset = 0; S.sel = null; load(); }

// ---- the detail pane ----
function detail(r) {
  const d = $("detail"); d.replaceChildren();
  if (!r) {
    d.appendChild(el("div", "hint",
      "Pick a turn on the left. Keys: j / k move, s stars, n jumps to the note, " +
      "/ searches, Esc clears, [ ] page. Click a day heading to see only that day; " +
      "click a flag above to see only turns with it. Hover the model pill on a turn " +
      "for its prompt hash and session."));
    return;
  }
  S.laid = JSON.stringify(r);
  const head = el("div", "dhead");
  head.appendChild(el("span", "when", r.timestamp.replace("T", "  ")));
  if (r.source && r.source !== "typed") head.appendChild(srcPill(r.source));
  if (r.mood_e || r.mood_w) head.appendChild(el("span", "pill", [r.mood_e, r.mood_w].filter(Boolean).join(" · ")));
  if (r.seconds) head.appendChild(el("span", "pill", r.seconds + "s"));
  if (r.rounds > 1) head.appendChild(el("span", "pill", r.rounds + " rounds"));
  if (r.model) { const mp = el("span", "pill model", shortModel(r.model)); mp.title = `${r.model} · prompt ${r.prompt_hash || "?"} · session ${r.session || "?"}`; head.appendChild(mp); }
  head.appendChild(el("span", "sp"));
  if ((r.tools || []).length) {
    // its first tool call, kept as a test for any model later (the Eval page, docs/eval.md)
    const ev = el("button", null, "add to eval");
    ev.title = "Keep this turn's first tool call as an eval item: later models are scored on making the same call";
    ev.onclick = async () => { try { const d = await api("eval", {id: r.id}); flash(d.message); } catch (e) {} };
    head.appendChild(ev);
  }
  const star = el("button", "starbtn" + (r.starred ? " on" : ""), r.starred ? "★" : "☆");
  star.title = "star it (s)";
  star.onclick = async () => { r.starred = !r.starred; star.classList.toggle("on", r.starred);
    star.textContent = r.starred ? "★" : "☆"; await api("star", {id: r.id, on: r.starred}); list(); };
  head.appendChild(star);
  const back = el("button", null, "← list"); back.id = "back";
  back.onclick = () => document.body.classList.remove("showing"); head.appendChild(back);
  d.appendChild(head);

  if (r.flags.length) {
    const fb = el("div", "flagbox");
    for (const f of r.flags) {
      const [code, ...why] = f.split(": ");
      const line = el("div"); line.appendChild(el("b", null, code));
      line.appendChild(document.createTextNode(why.length ? "  " + why.join(": ") : ""));
      fb.appendChild(line);
    }
    d.appendChild(fb);
  }

  // a job's step, a task or a greeting is the app's prompt, not something you said
  const yours = ["typed", "voice", "station", "discord", "touch", "rethink", "correction", "", null, undefined].includes(r.source);
  section(d, "you", yours ? "You said" : "Prompt").body.appendChild(folded(text(r.user_text)));
  offered(d, r);
  if ((r.tools || []).includes("ask_bigger_model")) asks(d, r);

  // The reply and the thinking as words, and under each its confidence: how sure the model was
  // of every token, folded away until you open it. The tokens come on their own when it's
  // opened, a few KB compressed, and only for a turn from llama-server.
  const scored = r.n_tokens > 0;
  let asked = null;
  const runs = () => asked = asked || fetch("api/tokens?id=" + r.id).then(x => x.json()).catch(e => { asked = null; throw e; });
  const said = section(d, "said", "Reply");
  if (r.conf != null) said.side.appendChild(surePill(r));
  said.body.appendChild(text(r.answer || "(nothing)"));
  if (scored) confidence(d, "said", "Reply confidence", async () => {
    const {runs: rs, branch} = await runs();
    const info = el("div", "tokinfo", "Hover a coloured word to see what it nearly said instead. Click it to choose."), out = el("div", "branches"), box = el("div", "tokbox");
    rs.forEach((run, ri) => run.forEach((t, ti) => {
      if (t[1] === "a") box.appendChild(tokSpan(t, info,  {id: r.id, run: ri, index: ti, out, can: !!(branch || [])[ri],
        lead: () => lead(run.slice(0, ti).filter(x => x[1] === "a").map(x => x[0]).join(""))}));
    }));
    if (!box.childNodes.length) box.textContent = "(no reply tokens were reported)";
    return colourable([legend(), box, info, out]);
  });

  const thought = section(d, "thought", "Thinking"), tk = tokens(r), over = S.budget && tk > S.budget * 0.6;
  thought.side.appendChild(el("span", "pill" + (over ? " warn" : ""), `~${k(tk)} tokens` + (S.budget ? ` of ${k(S.budget)}` : "")));
  if (r.highlight) { const c = el("div", "decided"); c.title = "where the thinking ended up"; c.appendChild(marked(r.highlight)); thought.body.appendChild(c); }
  if (!r.reasoning.trim()) thought.body.appendChild(el("div", "tokinfo", "no thinking this turn: it's here for its flags"));
  else thought.body.append(...scratchpad(r));
  if (scored && r.reasoning.trim()) confidence(d, "thought", "Thinking confidence", async () => {
    const {runs: rs} = await runs(), info = el("div", "tokinfo", "Hover a coloured word to see what it nearly thought instead."), out = [legend(), info];
    rs.forEach((run, i) => {
      const thinking = run.filter(t => t[1] === "t");
      if (!thinking.length) return;
      if (rs.length > 1) out.push(el("div", "lab", `round ${i + 1} of ${rs.length}`));
      const box = el("div", "tokbox thinking");
      for (const t of thinking) box.appendChild(tokSpan(t, info));
      out.push(box);
    });
    return out.length > 2 ? colourable(out) : [el("div", "tokinfo", "(no thinking tokens were reported)")];
  });

  const nb = section(d, "note", "Your note").body;
  const note = el("textarea", "note"); note.id = "note"; note.placeholder = "Anything to remember about this turn";
  note.value = r.note;
  note.onchange = async () => { r.note = note.value; await api("note", {id: r.id, note: note.value}); flash("note saved"); };
  nb.appendChild(note);

  const foot = el("div", "dfoot");
  foot.appendChild(el("span", "sp"));
  const copy = el("button", null, "copy as text");
  copy.onclick = async () => {
    const t = `you: ${r.user_text}\n\n${r.reasoning}\n\nreply: ${r.answer}` + (r.flags.length ? `\n\nflags:\n- ${r.flags.join("\n- ")}` : "");
    try { await navigator.clipboard.writeText(t); flash("copied"); } catch { flash("clipboard blocked", true); }
  };
  const del = el("button", "danger", "delete");
  del.onclick = async () => { if (!confirm("Delete this turn?")) return;
    await api("delete", {id: r.id}); S.sel = null; S.newest = -1; load(); };
  foot.append(copy, del); d.appendChild(foot);
  d.scrollTop = 0;
}
// What the turn could call: the groups routing added, open for their tools; the ones that
// always go; the ones kept back. A tool it did call is lit.
// What the turn asked a bigger model: why, the question, the whole answer.
function asks(d, r) {
  const sec = section(d, "asks", "Asked a bigger model"), b = sec.body;
  fetch("api/asked?id=" + r.id).then(x => x.json()).then(list => {
    if (S.sel !== r.id) return;
    if (!list.length) { b.appendChild(el("div", "tokinfo", "the question wasn't logged for this turn")); return; }
    sec.side.append(el("span", "pill", list.length === 1 ? `${list[0].label} · ${list[0].seconds}s` : `${list.length} questions`));
    for (const a of list) {
      const box = el("div", "askbox");
      const line = (what, words, cls) => { if (words) box.append(el("div", "ofwhat", what), el("div", "askt" + (cls || ""), words)); };
      line("To", `${a.label} (${a.model}), ${String(a.at).slice(11)}`);
      line("Why", a.why); line("Question", a.question);
      if (a.carried) line("Sent along", `the last ${a.carried} asked before it, and the answers`);
      line("Code sent", a.code, " code");
      line(a.ok ? "Answer" : "Failed", a.answer, a.ok ? " ans" : " bad");
      b.appendChild(box);
    }
  }).catch(() => b.appendChild(el("div", "tokinfo", "couldn't be read")));
}
function offered(d, r) {
  const sec = section(d, "offered", "Tools"), b = sec.body;
  fetch("api/offered?id=" + r.id).then(x => x.json()).then(o => {
    if (S.sel !== r.id) return;
    if (!o) { b.appendChild(el("div", "tokinfo", "not kept for this turn (only the newest 300 are)")); return; }
    sec.side.append(el("span", "ofcount" + (o.called.length ? " used" : ""), o.called.length ? `called ${o.called.join(", ")}` : "called none"),
                    el("span", "pill", `${o.n} offered`));
    const row = (what, groups) => {
      if (!groups.length) return;
      const line = el("div", "ofline"), names = el("div", "ofnames"); names.style.display = "none";
      const pills = el("div", "pills");
      line.appendChild(el("span", "ofwhat", what));
      for (const [g, tools] of groups) {
        const p = el("button", "pill" + (tools.some(t => o.called.includes(t)) ? " used" : ""), g ? `${g} ${tools.length}` : `${tools.length} tools`);
        p.onclick = () => {
          const on = names.dataset.of !== g || names.style.display === "none";
          names.dataset.of = g; names.style.display = on ? "" : "none"; names.replaceChildren();
          for (const t of tools) names.appendChild(el("code", o.called.includes(t) ? "used" : null,
            t + (o.later.includes(t) ? " (added partway)" : "")));
        };
        pills.appendChild(p);
      }
      line.appendChild(pills);
      b.append(line, names);
    };
    row("Added this turn", o.added); row(o.added.length ? "Always there" : "", o.always);
    if (o.held.length) {
      const h = el("div", "ofline"); h.appendChild(el("span", "ofwhat", "Kept back"));
      h.appendChild(el("span", "ofheld", o.held.join(", "))); b.appendChild(h);
    }
  }).catch(() => {});
}
function pct(p) { return p > 0 && p < 0.005 ? "<1%" : Math.round(p * 100) + "%"; }

function shown(text) {
  // A special token (end of turn and so on) has no text to show.
  return text === "" ? "⟨special⟩" : JSON.stringify(text).slice(1, -1).replace(/\\"/g, '"');
}

function tokSpan(t, info, at) {
  // t = [text, part, logprob, [[alt, logprob], ...], [n, exact]] - see llm._note_tokens, thoughtlog.openness
  // at: where it is in the reply, to follow another word from there (llm/branch.py); none for the thinking
  const p = Math.exp(t[2]), [n, exact] = t[4], wide = exact ? n : n + 1;
  const s = el("span", "tk " + (p >= 0.9 ? "p1" : p >= 0.6 ? "p2" : p >= 0.3 ? "p3" : "p4")
    + (wide > 10 ? " o4" : wide > 3 ? " o3" : wide > 1 ? " o2" : " o1") + (at && t[3].length ? " fork" : ""), t[0]);
  const describe = (all = false) => {
    info.replaceChildren();
    info.appendChild(el("code", null, shown(t[0])));
    info.appendChild(document.createTextNode(` ${pct(p)}`));
    if (t[3].length) {
      info.appendChild(el("span", "alt", "  ·  nearly said "));
      const some = all ? t[3] : t[3].slice(0, 3);
      some.forEach(([a, lp], i) => {
        if (i) info.appendChild(el("span", "alt", ", "));
        info.appendChild(el("code", null, shown(a)));
        info.appendChild(el("span", "alt", ` ${pct(Math.exp(lp))}`));
      });
      if (t[3].length > some.length) info.appendChild(el("span", "alt", ` and ${t[3].length - some.length} more`));
      info.appendChild(el("span", "alt", "  ·  " + openWords(t[4])));
    }
  };
  s.onmouseenter = () => { if (!document.querySelector(".tk.pin")) describe(); };
  s.onclick = () => {
    document.querySelectorAll(".tk.pin").forEach(x => x.classList.remove("pin")); s.classList.add("pin");
    if (at && t[3].length) choices(t, info, at); else describe(true);
  };
  return s;
}
// How open the choice was, in words: [n, exact] from thoughtlog.openness.
function openWords([n, exact]) {
  return `${exact ? "" : "more than "}${n} word${n === 1 ? "" : "s"} made up 90% of the odds`;
}

// The words just before a place in the reply.
function lead(before) {
  const end = before.slice(-60).trimStart();
  return !end ? "The reply starts:" : before.length > 60 ? "…" + end : end;
}
// A clicked word: every word it could have been there, the likeliest first, the one it
// took marked. The others are buttons: the model carries on from that one instead.
function choices(t, info, at) {
  const row = el("div", "choices");
  row.appendChild(el("span", "lead", at.lead()));
  const all = [[t[0], Math.exp(t[2]), true], ...t[3].map(([a, lp]) => [a, Math.exp(lp), false])].sort((a, b) => b[1] - a[1]);
  const rest = [];           // past the first six: behind a button, except the one it took
  for (const [i, [word, p, took]] of all.entries()) {
    const b = el(took || !at.can ? "span" : "button", "choice" + (took ? " took" : ""));
    b.append(el("b", null, shown(word).trim() || shown(word)), el("i", null, pct(p)));
    b.style.setProperty("--p", Math.max(2, Math.round(p * 100)) + "%");
    if (took) { b.title = "the word it took"; b.appendChild(el("em", null, "said")); }
    else if (at.can) { b.title = "see where the reply goes from here"; b.onclick = () => follow(t, word, at); }
    if (i >= 6 && !took) { b.hidden = true; rest.push(b); }
    row.appendChild(b);
  }
  if (rest.length) {
    const more = el("button", "choice", `${rest.length} more`);
    more.onclick = () => { rest.forEach(b => b.hidden = false); more.remove(); };
    row.appendChild(more);
  }
  info.replaceChildren(row, el("div", "alt", openWords(t[4]) + "."), el("div", "alt", at.can ? "Pick another word to see where the reply would have gone. Pick it again for another try."
    : "This turn's prompt wasn't kept (only the newest 300 are), so it can't be carried on from here."));
}

// The branches tried, one row for each place in the reply: what was said from there, then
// every word tried instead, kept side by side until you close them.
async function follow(t, alt, at) {
  const key = at.run + ":" + at.index;
  let place = [...at.out.children].find(x => x.dataset.at === key);
  if (!place) {
    place = el("div", "place"); place.dataset.at = key;
    const top = el("div", "placehead"), x = el("button", null, "close");
    x.onclick = () => place.remove();
    top.append(el("span", "lead", at.lead() + " …"), x);
    place.append(top, el("div", "branch")); at.out.prepend(place);
  }
  const grid = place.lastChild, card = el("div", "went busy");
  const fill = (box, label, word, rest) => box.replaceChildren(el("div", "lab", label), el("b", null, word), document.createTextNode(rest));
  fill(card, `with "${shown(alt).trim() || shown(alt)}"`, alt.trimStart(), " …");
  grid.appendChild(card);
  let d;
  try {
    const r = await fetch("api/branch", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({id: at.id, run: at.run, index: at.index, alt})});
    d = await r.json();
  } catch (e) { d = {ok: false, error: "the viewer didn't answer"}; }
  card.classList.remove("busy");
  if (!d.ok) { card.classList.add("failed"); card.replaceChildren(el("div", "lab", card.firstChild.textContent), document.createTextNode(d.error || "it couldn't carry on from there")); return; }
  if (!grid.querySelector(".was")) {
    const was = el("div", "went was"); fill(was, "as it was said", d.token.trimStart(), d.said.slice(d.token.length)); grid.prepend(was);
  }
  fill(card, card.firstChild.textContent, d.alt.trimStart(), d.instead.slice(d.alt.length));
}

// A long one shows its start, and the rest on asking, so it doesn't bury the reply.
function folded(t) {
  if (t.textContent.length < 700 || S.q) return t;       // searching: the match could be further down
  const box = el("div", "folded"), b = el("button", null, "show all");
  b.onclick = () => { const on = box.classList.toggle("whole"); b.textContent = on ? "show less" : "show all"; };
  box.append(t, b); return box;
}
function text(t) { const e = el("div", "txt"); e.appendChild(marked(t)); return e; }
// A part of the turn: its heading folds it away, and stays that way for the next one.
// open: whether it starts open; onopen: called each time it's shown.
function section(parent, key, title, open = true, onopen = null) {
  const box = el("section", key), head = el("div", "shead"), name = el("button", "sname", title), side = el("span", "sside"), body = el("div", "sbody");
  const show = on => { box.classList.toggle("shut", !on); name.setAttribute("aria-expanded", on); if (on && onopen) onopen(body); };
  name.onclick = () => { const on = box.classList.contains("shut"); show(on); keep("open." + key, on); };
  show(kept("open." + key, open));
  head.append(name, side); box.append(head, body); parent.appendChild(box);
  return {box, side, body, name};
}
// The confidence of the part above it, in a fold of its own: read the first time it's opened.
function confidence(parent, of, title, draw) {
  let drawn = false;
  const fill = async body => {
    if (drawn) return;
    drawn = true;
    body.replaceChildren(el("div", "tokinfo", "reading…"));
    try { body.replaceChildren(...await draw()); }
    catch (e) { drawn = false; body.replaceChildren(el("div", "tokinfo", "The tokens couldn't be read. Fold this and open it again to retry.")); }
  };
  section(parent, "how how-" + of, title, false, fill);
}
// What the colours show: how sure it was of the word it took, or how open the choice was
// there. The switch is remembered, and turns both folds at once.
function legend() {
  const lg = el("div", "legend"), by = el("span", "by"), open = kept("byopen", false);
  for (const [on, name, what] of [[false, "how sure", "the odds of the word it took"],
                                  [true, "how open", "how many words it takes to make up 90% of the odds at that spot"]]) {
    const b = el("button", on === open ? "on" : "", name); b.title = what;
    b.onclick = () => { keep("byopen", on); document.querySelectorAll(".legend").forEach(x => x.replaceWith(legend())); recolour(); };
    by.appendChild(b);
  }
  lg.appendChild(by);
  for (const [c, t] of open ? [["o1", "1 word"], ["o2", "2-3"], ["o3", "4-10"], ["o4", "more than 10"]]
                            : [["p1", "90%+"], ["p2", "60-90%"], ["p3", "30-60%"], ["p4", "under 30%"]]) lg.appendChild(el("span", "tk " + c, t));
  lg.classList.toggle("byopen", open);
  return lg;
}
function recolour() { const open = kept("byopen", false); document.querySelectorAll(".tokbox").forEach(x => x.classList.toggle("byopen", open)); }
function colourable(parts) {
  for (const p of parts) if (p.classList.contains("tokbox")) p.classList.toggle("byopen", kept("byopen", false));
  return parts;
}
// The scratchpad, round by round. thoughtlog._join writes a heading line before each
// round when there was more than one; a single round has none and is one block.
function scratchpad(r) {
  const parts = r.reasoning.split(/^── (round \d+ of \d+) · (.*?) ──$/m), rounds = [];
  if (parts.length === 1) rounds.push({n: "", did: "", text: parts[0]});
  else for (let i = 1; i < parts.length; i += 3) rounds.push({n: parts[i], did: parts[i + 1], text: parts[i + 2]});
  return rounds.map(rd => {
    const box = el("div", "round");
    if (rd.n) {
      const rl = el("div", "rl"); rl.appendChild(el("span", "n", rd.n));
      const m = rd.did.match(/^then called (.*)$/);
      if (m) { rl.appendChild(el("span", null, "then called")); for (const c of splitCalls(m[1])) rl.appendChild(el("code", null, c)); }
      else rl.appendChild(el("span", null, rd.did));
      box.appendChild(rl);
    }
    const th = el("div", "think");
    for (const line of rd.text.trim().split("\n")) {
      if (/^\[cut off - /.test(line)) th.appendChild(el("span", "cut", line));
      else th.appendChild(marked(line));
      th.appendChild(document.createTextNode("\n"));
    }
    box.appendChild(th);
    return box;
  });
}
function splitCalls(s) {
  // "a, b({"x": 1, "y": 2})" - commas inside parentheses don't split.
  const out = []; let depth = 0, cur = "";
  for (const ch of s) {
    if (ch === "(") depth++; if (ch === ")") depth--;
    if (ch === "," && depth === 0) { out.push(cur.trim()); cur = ""; } else cur += ch;
  }
  if (cur.trim()) out.push(cur.trim()); return out;
}

// ---- controls ----
async function clearAll() {
  if (!confirm("Delete every recorded turn except the starred ones?\n\n(Unstar first if you want those gone too.)")) return;
  await api("clear", {keep_starred: true}); S.sel = null; S.offset = 0; S.newest = -1; flash("cleared"); load();
}
async function toggleRecording() {
  const on = !S.enabled;
  if (!on && !confirm("Stop recording the reasoning?\n\nWhat's already here stays. Turns from now on won't be kept until you switch it back on.")) return;
  await api("recording", {on});
  flash(on ? "recording" : "paused");
  S.newest = -1; load();
}

function menu(open) {
  const m = $("more"); m.hidden = open === undefined ? !m.hidden : !open;
}
document.addEventListener("click", e => { if (!e.target.closest(".menu")) menu(false); });
$("more").addEventListener("click", e => { if (e.target.closest("a, button")) menu(false); });
$("flagsel").onchange = e => { S.flag = e.target.value; S.offset = 0; S.sel = null; load(); };
$("modelsel").onchange = e => { S.model = e.target.value; S.offset = 0; S.sel = null; load(); };
function toggleLive() { S.live = !S.live; document.querySelector("button.live").classList.toggle("on", S.live); schedule(); }
function schedule() {
  clearInterval(S.timer);
  if (S.live) S.timer = setInterval(() => { if (!S.offset && !S.q && !S.kind && !S.flag && !S.day && !S.model) load(true); }, 4000);
}
for (const b of document.querySelectorAll("#kindchips button")) b.onclick = () => {
  S.kind = b.dataset.kind; S.offset = 0; S.sel = null;
  for (const o of document.querySelectorAll("#kindchips button")) o.classList.toggle("on", o === b);
  load();
};
let deb = null;
$("search").addEventListener("input", e => {
  clearTimeout(deb); deb = setTimeout(() => { S.q = e.target.value.trim(); S.offset = 0; S.sel = null; load(); }, 250);
});
document.addEventListener("keydown", e => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
  if (e.key === "Escape") { menu(false); document.activeElement.blur();
    document.querySelectorAll(".tk.pin").forEach(x => x.classList.remove("pin"));   /* hover reads tokens again */
    if (S.q) { $("search").value = ""; S.q = ""; S.offset = 0; load(); } return; }
  if (e.key === "/" && !typing) { e.preventDefault(); $("search").focus(); return; }
  if (typing) return;
  const i = S.rows.findIndex(x => x.id === S.sel);
  if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); if (i < S.rows.length - 1) select(S.rows[i + 1].id, true); }
  if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); if (i > 0) select(S.rows[i - 1].id, true); }
  if (e.key === "s" && i >= 0) document.querySelector(".starbtn")?.click();
  if (e.key === "n" && i >= 0) { e.preventDefault(); if (document.querySelector("section.note.shut")) document.querySelector("section.note .sname").click(); $("note")?.focus(); }
  if (e.key === "[") page(-1);
  if (e.key === "]") page(1);
});

const want = parseInt(location.hash.slice(1));
if (want) S.sel = want;
load(); schedule();
</script>
</body></html>
"""


def main():
    url = f"http://127.0.0.1:{PORT}"

    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        print(f"thought viewer is already up at {url} - opening it")
        webbrowser.open(url)

        return

    print(f"thought viewer: {url}  (Ctrl+C stops it)")

    repaired = _log().repair_from_transcript()

    if repaired:
        print(f"restored the full text of {repaired} turn(s) recorded "
              "before replies were kept whole")

    print(_log().summary())
    threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
