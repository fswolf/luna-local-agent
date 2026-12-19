"""A window into her memory.

    python memory-manager/manager.py

opens a small page on http://127.0.0.1:8790 with a tab for each. Long-term facts:
view, search, add, edit, confirm, retire, restore and delete facts
(agent/facts.db), and what she's concluded about you and the people she
knows (mark one wrong, or bring it back). (Your preferences used to be edited here too; they live
in agent.json now, under Who she is on the settings page.) Her notebook
(agent/notebook.db): how she feels about the games she's played, and her
notes on past conversations and game sessions. Her lessons: what she's
learned about how she behaves - facts are about you, the notebook is about her. Her projects
(agent/projects.db): the work logs she keeps across sessions, games included,
to read and steer. Her recipes (agent/skills.db): the steps of jobs she's
saved, to read, fix, add to or forget. It's a separate
process on purpose: memory is the one thing you occasionally want to
inspect while suspecting the assistant of being wrong about it.

Safe to use while she runs: SQLite coordinates the two processes itself
(WAL), and the assistant reads rows per query rather than caching them,
so an edit here is in her next prompt.

Localhost only. It's your memory; nothing here should ever be
reachable from another machine.
"""
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

PORT = 8790


def _factstore():
    from mind import factstore

    return factstore


def _ready():
    """facts.db open (an old memory.json's facts read in, the first time)."""
    from mind import longterm

    return longterm.ready()


# ---------------------------------------------------------------------------
# One state blob for the page
# ---------------------------------------------------------------------------
HISTORY = 500          # the newest changes the History tab shows


def state():
    active, retired, warning, forgotten, history = [], [], "", 0, []

    if _ready():
        store = _factstore()
        rows = store.rows(limit=100000)
        old = store.rows(retired=True, limit=100000)
        ids, extra = [r[0] for r in rows + old], {}
        for start in range(0, len(ids), 1000):                  # row_details takes 1000 at a time
            extra.update(store.row_details(ids[start:start + 1000]))
        info = lambda i: dict(zip(("since", "until", "sure"), extra.get(i, ("", "", True))))
        pins = {i for i, _f in store.pinned_rows()} if hasattr(store, "pinned_rows") else set()
        active = [
            {"id": i, "fact": fact, "subject": subject, "created": created[:10], "pinned": i in pins, **info(i)}
            for i, fact, subject, created, _w in rows
        ]
        retired = [
            {"id": i, "fact": fact, "subject": subject,
             "created": created[:10], "retired": when[:10], **info(i)}
            for i, fact, subject, created, when in old
        ]
        forgotten = store.forgotten_count()
        history = [{"at": at[:16].replace("T", " "), "action": action, "id": fact_id, "fact": text,
                    "detail": detail, "by": by}
                   for _e, at, action, fact_id, text, detail, by in store.events(limit=HISTORY)]
    else:
        warning = "agent/facts.db can't be opened - the assistant's log says why."

    return {
        "active": active,
        "retired": retired,
        "forgotten": forgotten,
        "history": history,
        "warning": warning,
        "notebook": notebook_state(),
        "projects": projects_state(),
        "recipes": recipes_state(),
    }


def _notebook():
    from mind import notebook

    return notebook


def notebook_state():
    """Her notebook for the page, or None if it can't be read."""
    try:
        nb = _notebook()
        games = nb.play_episodes()
        lesson = lambda l: {"id": l["id"], "text": l["text"], "created": str(l["created"])[:10],
                            "hits": l["hits"], "origin": l["origin"]}
        return {
            "feelings": [{"game": g, "title": f.get("title", g), "feeling": f.get("feeling", ""),
                          "at": str(f.get("at", ""))[:10]}
                         for g, f in sorted(nb.game_feelings().items(),
                                            key=lambda kv: str(kv[1].get("at", "")), reverse=True)],
            "episodes": [{"id": e["id"], "ended": str(e["ended"])[:16].replace("T", " "),
                          "turns": e["turns"], "summary": e["summary"], "game": games.get(e["id"], "")}
                         for e in nb.episodes(100000)],
            "lessons": [lesson(l) for l in nb.lessons()],
            "journal": _journal(),
            "retired_lessons": [lesson(l) for l in nb.lessons(retired=True)],
            **conclusions_state(),
        }
    except Exception:
        return None


def projects_state():
    """Her projects (mind/projects.py) with their whole logs, or None if
    agent/projects.db can't be read."""
    try:
        from mind import projects

        when = lambda t: str(t or "")[:16].replace("T", " ")
        rows = [dict(p, dropped=False) for p in projects.projects()] + \
               [dict(p, dropped=True) for p in projects.projects(retired=True)]
        return {"on": projects.enabled(), "kinds": list(projects.KINDS), "list": [
            {"id": p["id"], "title": p["title"], "goal": p["goal"], "status": p["status"], "next": p["next"],
             "game": projects.is_game(p["title"]),
             "dropped": p["dropped"], "created": when(p["created"]), "updated": when(p["updated"]),
             "log": [{"id": e["id"], "at": when(e["at"]), "kind": e["kind"], "was": e["was"] or "",
                      "text": e["text"]} for e in projects.entries(p["id"])]}
            for p in rows]}
    except Exception:
        return None


def recipes_state():
    """Her recipes (mind/skills.py), or None if agent/skills.db can't be read."""
    try:
        from mind import skills

        row = lambda r, gone: {"id": r["id"], "name": r["name"], "when": r["when"], "steps": r["steps"],
                               "tools": r["tools"], "uses": r["uses"], "created": str(r["created"])[:10],
                               "last_used": str(r["last_used"] or "")[:10], "retired": gone}
        return {"on": skills.enabled(), "list": [row(r, False) for r in skills.skills()]
                + [row(r, True) for r in skills.skills(retired=True)]}
    except Exception:
        return None


def _projects_apply(action, body):
    from mind import projects

    pid = int(body.get("id", -1))
    text = lambda k: str(body.get(k, "")).strip()
    given = lambda k: str(body[k]) if k in body else None       # left out: left as it is
    if action == "pj_start":
        if not text("title"):
            raise ValueError("give the project a name")
        _id, new = projects.start(text("title"), text("goal"))
        # the same name as one she has: start() picks that one back up
        return "started" if new else "picked up the one with that name"
    if action in ("pj_wrong", "pj_right"):
        ok = (projects.mark_wrong if action == "pj_wrong" else projects.right)(int(body.get("entry", -1)))
    elif action == "pj_edit":
        problem = projects.edit(pid, given("title"), given("goal"), given("next"))
        if problem:
            raise ValueError(problem)
        ok = True
    elif action == "pj_status":
        ok = projects.set_status(pid, text("status"))
    elif action == "pj_note":
        if not text("text"):
            raise ValueError("empty note")
        if not projects.get(pid):
            raise ValueError("no such project")
        kind = text("kind")
        if kind == "next":                       # her next step is the project's, not a log line
            projects.set_next(pid, text("text"))
        else:
            projects.log(pid, kind, text("text"))
        ok = True
    elif action == "pj_drop":
        ok = projects.retire(pid)
    elif action == "pj_restore":
        ok = projects.restore(pid)
    elif action == "pj_delete":
        ok = projects.delete(pid)
        if not ok:
            raise ValueError("only a dropped project can be deleted")
    else:
        raise ValueError(f"unknown action {action!r}")
    if not ok:
        raise ValueError("nothing changed - reload the page")


def _recipes_apply(action, body):
    from mind import skills

    rid = int(body.get("id", -1))
    name, when, steps = (str(body.get(k, "")) for k in ("name", "when", "steps"))
    if action == "rc_add":
        problem = skills.check(name, when, steps)
        if problem:
            raise ValueError(problem)
        # add() quietly replaces a recipe for the same job: from here, say so instead
        same = skills.find_same(" ".join(name.split()), " ".join(when.split()))
        if same:
            raise ValueError(f'recipe #{same["id"]} "{same["name"]}" is already this job - edit that one')
        skills.add(name, when, steps)
    elif action == "rc_edit":
        problem = skills.update(rid, name, when, steps)
        if problem:
            raise ValueError(problem)
    elif action == "rc_forget":
        skills.retire(rid)
    elif action == "rc_restore":
        skills.restore(rid)
    elif action == "rc_delete":
        if not skills.delete(rid):
            raise ValueError("only a forgotten recipe can be deleted")
    else:
        raise ValueError(f"unknown action {action!r}")


def _journal():
    """Her free time (mind/freetime.py): what she did, why, and what she wrote."""
    from mind import freetime

    return [{"id": e["id"], "at": str(e["at"])[:16].replace("T", " "), "what": e["what"],
             "why": e["why"], "title": e["title"], "note": e["note"]}
            for e in freetime.recent_entries(100000)]


def conclusions_state():
    """What she's concluded about each person (mind/conclusions.py)."""
    from mind import conclusions

    try:
        conclusions.rows(limit=1)
    except Exception:
        return {"conclusions": [], "retired_conclusions": []}     # the rest of the notebook still shows
    row = lambda r: {"id": r["id"], "person": conclusions.label(r["person"]), "text": r["text"],
                     "kind": r["kind"], "from": len(r["sources"]), "created": str(r["created"])[:10],
                     "why": r["why"], "backed": str(r["backed"])[:10]}
    return {"conclusions": [row(r) for r in conclusions.rows()],
            "retired_conclusions": [row(r) for r in conclusions.rows(retired=True, limit=500)]}


# ---------------------------------------------------------------------------
# Edits
# ---------------------------------------------------------------------------
def apply(action, body):
    """One edit from the page. Fact changes go in her memory's log as the memory page's."""
    from mind import factstore

    with factstore.acting("memory page"):
        return _apply(action, body)


def _apply(action, body):
    fact = str(body.get("fact", "")).strip()
    subject = str(body.get("subject", "")).strip()

    if action.startswith("pj_"):
        return _projects_apply(action, body)
    if action.startswith("rc_"):
        _recipes_apply(action, body)
        return

    if action.startswith("nb_"):
        nb = _notebook()
        if action == "nb_feeling":
            game, feeling = str(body.get("game", "")), str(body.get("feeling", "")).strip()
            title = nb.game_feelings().get(game, {}).get("title", game)
            if not game or not feeling:
                raise ValueError("empty feeling")
            nb.set_game_feeling(game, title, feeling)
        elif action == "nb_feeling_forget":
            nb.forget_game_feeling(str(body.get("game", "")))
        elif action == "nb_episode_forget":
            nb.delete_episode(int(body.get("id", -1)))
        elif action == "nb_journal_forget":
            from mind import freetime

            freetime.delete_entry(int(body.get("id", -1)))
        elif action == "nb_lesson_retire":
            nb.retire_lesson(int(body.get("id", -1)))
        elif action == "nb_lesson_restore":
            nb.restore_lesson(int(body.get("id", -1)))
        elif action == "nb_conclusion_wrong":
            from mind import conclusions

            conclusions.mark_wrong(int(body.get("id", -1)), "on the memory page")
        elif action == "nb_conclusion_restore":
            from mind import conclusions

            conclusions.restore(int(body.get("id", -1)))
        else:
            raise ValueError(f"unknown action {action!r}")
        return

    if not _ready():
        raise ValueError("agent/facts.db can't be opened - nothing was changed")

    store = _factstore()
    fact_id = int(body.get("id", -1))

    if action == "add":
        if not fact:
            raise ValueError("empty fact")

        store.add(fact, subject, again=True)       # you adding it is asking for it back
    elif action == "edit":
        if not fact:
            raise ValueError("empty fact")

        store.set_row(fact_id, fact, subject)
        store.confirm_row(fact_id)                 # you wrote it: it's sure
    elif action == "retire":
        store.retire_row(fact_id)
    elif action == "restore":
        store.restore_row(fact_id)
    elif action == "confirm":
        store.confirm_row(fact_id)
    elif action in ("pin", "unpin"):
        result = store.pin_row(fact_id, action == "pin")
        if result == "full":
            raise ValueError(f"{store.pinned_max()} facts are pinned already - unpin one first")
    elif action == "delete":
        # a delete is a forget: out of everything else she keeps, and never relearned
        gone = [r[1] for r in store.rows(limit=100000) + store.rows(retired=True, limit=100000)
                if r[0] == fact_id]
        if store.delete_row(fact_id) and gone:
            from mind import forgetting

            forgetting.forget(gone[0], wait=True)
    elif action == "unforget_all":
        store.unbury_all()
    else:
        raise ValueError(f"unknown action {action!r}")


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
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


MAX_BODY = 1024 * 1024      # a fact, a note or the preferences: far less than this


def _length(headers):
    """Content-Length, 0 to MAX_BODY. Negative or broken is 0: read(-1)
    would wait until the page hung up."""
    try:
        return max(0, min(int(headers.get("Content-Length") or 0), MAX_BODY))
    except ValueError:
        return 0


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # quiet - it's a local page, not a service

    def _send(self, code, body, content_type="application/json"):
        payload = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if not _request_ok(self):
            self._send(403, '{"error": "forbidden"}')

            return

        if self.path == "/":
            self._send(200, PAGE, "text/html")
        elif self.path == "/api/state":
            try:
                body = json.dumps(state())
            except Exception as e:
                # the sqlite file locked or broken: the page says why, the
                # server doesn't print a traceback for every refresh
                self._send(500, json.dumps({"error": f"couldn't read her memory: {e}"}))
                return
            self._send(200, body)
        else:
            self._send(404, '{"error": "not found"}')

    def do_POST(self):
        if not _request_ok(self, post=True):
            self._send(403, '{"error": "forbidden"}')

            return

        if not self.path.startswith("/api/"):
            self._send(404, '{"error": "not found"}')

            return

        try:
            length = _length(self.headers)
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("expected a JSON object")
            said = apply(self.path[5:], body)
            self._send(200, json.dumps({"ok": True, **({"message": said} if said else {})}))
        except Exception as e:
            self._send(400, json.dumps({"ok": False, "error": str(e)}))


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Luna's memory</title>
<style>
:root{--t-bg:#0e0a16;--t-deep:#000000;--t-text:#e6dcff;--t-hi:#ffffff;--t-accent:#c49dff;--t-accent2:#7c5cc4;--t-pink:#ff8fd0;--t-ok:#7fe0a8;--t-warn:#ffcf7a;--t-bad:#ff8a8a;--t-info:#7fcfcf;--t-c-322a4a:#322a4a;--t-c-8a80a5:#8a80a5;--t-c-b48aff:#b48aff;--t-c-d8d2e8:#d8d2e8;--t-c-e06c8a:#e06c8a;--t-c-e0c070:#e0c070;--t-c-e8b8c8:#e8b8c8;}
  :root {
    --bg: color-mix(in srgb,var(--t-text) 4%,var(--t-bg)); --panel: color-mix(in srgb,var(--t-accent2) 15%,var(--t-bg)); --line: var(--t-c-322a4a);
    --text: var(--t-c-d8d2e8); --dim: var(--t-c-8a80a5); --accent: var(--t-c-b48aff);
    --accent-dim: var(--t-accent2); --danger: var(--t-c-e06c8a); --ok: color-mix(in srgb,var(--t-ok) 95%,var(--t-bg));
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 24px 16px 60px;
    background: var(--bg); color: var(--text);
    font: 15px/1.5 system-ui, sans-serif;
    max-width: 900px; margin-inline: auto;
  }
  h1 { font-size: 20px; margin: 0 0 4px; color: var(--accent); }
  h2 { font-size: 15px; margin: 28px 0 8px; color: var(--dim);
       text-transform: uppercase; letter-spacing: .08em; }
  #meta { color: var(--dim); font-size: 13px; margin-bottom: 12px; }
  #warning {
    display: none; background: color-mix(in srgb,var(--t-pink) 18%,var(--t-bg)); border: 1px solid color-mix(in srgb,var(--t-pink) 41%,var(--t-deep));
    color: var(--t-c-e8b8c8); padding: 8px 12px; border-radius: 8px;
    font-size: 13px; margin: 10px 0;
  }
  #search, #addrow input {
    width: 100%; padding: 9px 12px; border-radius: 8px;
    border: 1px solid var(--line); background: var(--panel);
    color: var(--text); font-size: 14px; outline: none;
  }
  #search:focus, #addrow input:focus { border-color: var(--accent-dim); }
  .fact {
    display: flex; gap: 10px; align-items: flex-start; flex-wrap: wrap;
    background: var(--panel); border: 1px solid var(--line);
    border-radius: 8px; padding: 9px 12px; margin: 6px 0;
  }
  /* the text keeps room to read; a long chip (History's "was: ...") wraps to
     its own line instead of squeezing the text to a letter a line */
  .fact .text { flex: 1 1 18em; min-width: 0; word-break: break-word; }
  .fact .subject {
    color: var(--accent-dim); font-size: 12px;
    border: 1px solid var(--line); border-radius: 12px;
    padding: 1px 9px; white-space: nowrap; margin-top: 2px; max-width: 100%;
  }
  .fact .subject.long { white-space: normal; overflow-wrap: anywhere; }
  .fact .date { color: var(--dim); font-size: 12px;
                white-space: nowrap; margin-top: 3px; }
  .fact.retired { opacity: .6; }
  .fact .pinned { color: var(--accent); font-size: 12px; border: 1px solid var(--line);
                 border-radius: 4px; padding: 0 6px; }
  .fact .unsure { color: var(--danger); font-size: 12px; border: 1px dashed var(--line);
                  border-radius: 20px; padding: 1px 9px; white-space: nowrap; margin-top: 2px; }
  .fact.retired .text { text-decoration: line-through; }
  #journal .text { white-space: pre-line; }
  button {
    background: none; border: 1px solid var(--line); color: var(--dim);
    border-radius: 6px; padding: 3px 10px; font-size: 12px;
    cursor: pointer; white-space: nowrap;
  }
  button:hover { color: var(--text); border-color: var(--accent-dim); }
  button.danger:hover { color: var(--danger); border-color: var(--danger); }
  input.inline, textarea {
    width: 100%; background: var(--bg); color: var(--text);
    border: 1px solid var(--accent-dim); border-radius: 6px;
    padding: 6px 9px; font-size: 14px; outline: none;
  }
  input.inline.subject-input { width: 130px; }
  #addrow { display: flex; gap: 8px; margin: 10px 0 4px; }
  #addrow input { flex: 1; }
  #addrow input.short { flex: 0 0 140px; }
  textarea { font-family: ui-monospace, monospace; font-size: 13px;
             min-height: 220px; resize: vertical; }
  .row-buttons { display: flex; gap: 6px; }
  #status { position: fixed; bottom: 14px; right: 16px; font-size: 13px;
            color: var(--ok); opacity: 0; transition: opacity .3s; }
  .empty { color: var(--dim); font-size: 13px; padding: 8px 2px; }
  .meta-note { color: var(--dim); font-size: 13px; }
  #epsearch, #hsearch, #csearch, #rsearch, #jsearch, #jkind {
    width: 100%; padding: 9px 12px; border-radius: 8px;
    border: 1px solid var(--line); background: var(--panel);
    color: var(--text); font-size: 14px; outline: none;
  }
  #jfilter { display: flex; gap: 8px; margin: 12px 0 4px; }
  #jkind { width: auto; flex: 0 0 auto; }
  #csearch, #rsearch { margin: 12px 0 4px; }
  #tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--line); margin: 6px 0 16px; flex-wrap: wrap; }
  #tabs a { color: var(--dim); text-decoration: none; padding: 7px 14px; border-radius: 8px 8px 0 0;
            border: 1px solid transparent; border-bottom: none; margin-bottom: -1px; font-size: 14px; }
  #tabs a:hover { color: var(--text); }
  #tabs a.on { color: var(--accent); background: var(--panel); border-color: var(--line); }
  #tabs span { font-size: 12px; color: var(--dim); }
  @media (max-width: 480px) { #tabs a { padding: 6px 8px; font-size: 13px; } }
  section[hidden] { display: none; }
  .fact .game { color: var(--ok); font-size: 12px; border: 1px solid var(--line);
                border-radius: 20px; padding: 1px 9px; white-space: nowrap; margin-top: 2px; }
  /* her projects and recipes: a card each, the log or the steps under it */
  .card { background: var(--panel); border: 1px solid var(--line); border-radius: 8px;
          padding: 10px 12px; margin: 6px 0; }
  .card.retired { opacity: .6; }
  .card .head { display: flex; gap: 10px; align-items: flex-start; flex-wrap: wrap; }
  .card .head .text { flex: 1; min-width: 200px; font-weight: 600; word-break: break-word; }
  .card .line { color: var(--dim); font-size: 13.5px; margin-top: 4px; word-break: break-word; }
  .card .line b { color: var(--text); font-weight: 500; }
  .card .chip { font-size: 12px; border: 1px solid var(--line); border-radius: 20px;
                padding: 1px 9px; white-space: nowrap; margin-top: 2px; color: var(--accent-dim); }
  .card .chip.active { color: var(--ok); } .card .chip.paused { color: var(--t-c-e0c070); } .card .chip.done { color: var(--dim); }
  .card .date { color: var(--dim); font-size: 12px; white-space: nowrap; margin-top: 3px; }
  .card .row-buttons { flex-wrap: wrap; margin-top: 8px; }
  .card ol { margin: 6px 0 0; padding-left: 22px; font-size: 14px; }
  .card ol li { margin: 2px 0; word-break: break-word; }
  .log { border-top: 1px solid var(--line); margin-top: 10px; padding-top: 6px; }
  .note { display: flex; gap: 8px; align-items: flex-start; padding: 4px 0; font-size: 14px; }
  .note .kind { flex: 0 0 64px; color: var(--accent-dim); font-size: 12px; margin-top: 2px; }
  .note .text { flex: 1; word-break: break-word; }
  .note .date { color: var(--dim); font-size: 12px; white-space: nowrap; margin-top: 2px; }
  .note.wrong .text { text-decoration: line-through; opacity: .6; }
  .formrow { display: flex; gap: 8px; margin: 8px 0; flex-wrap: wrap; }
  .formrow input, .formrow select, .formrow textarea, #pjsearch, #pjshow, #rcsearch {
    padding: 8px 11px; border-radius: 8px; border: 1px solid var(--line);
    background: var(--panel); color: var(--text); font-size: 14px; outline: none; }
  .formrow input { flex: 1; min-width: 160px; }
  .formrow textarea { width: 100%; min-height: 90px; font-family: inherit; }
  .card .formrow input, .card .formrow select, .card .formrow textarea { background: var(--bg); }
  #pjfilter { display: flex; gap: 8px; margin: 12px 0 4px; }
  #pjsearch, #rcsearch { flex: 1; width: 100%; }
  #rcsearch { margin: 12px 0 4px; }
</style></head><body>

<h1>Luna's memory</h1>
<nav id="tabs">
  <a href="#facts" data-tab="facts">Long-term facts <span id="n-facts"></span></a>
  <a href="#concluded" data-tab="concluded">Conclusions <span id="n-concluded"></span></a>
  <a href="#retired" data-tab="retired">Retired <span id="n-retired"></span></a>
  <a href="#notebook" data-tab="notebook">Notebook <span id="n-notebook"></span></a>
  <a href="#journal" data-tab="journal">Journal <span id="n-journal"></span></a>
  <a href="#lessons" data-tab="lessons">Lessons <span id="n-lessons"></span></a>
  <a href="#projects" data-tab="projects">Projects <span id="n-projects"></span></a>
  <a href="#recipes" data-tab="recipes">Recipes <span id="n-recipes"></span></a>
  <a href="#history" data-tab="history">History</a>
</nav>

<section data-tab="facts">
<div id="meta">loading...</div>
<div id="unforget" style="display:none" class="meta-note">Forgotten facts stay forgotten (a fingerprint is kept, not the words).
  <button onclick="unforgetAll()">allow them to be saved again</button></div>
<div id="warning"></div>

<h2>Add a fact</h2>
<div id="addrow">
  <input id="newfact" placeholder="one short fact, e.g. works nights" >
  <input id="newsubject" class="short" placeholder="subject (optional)">
  <button onclick="addFact()">add</button>
</div>

<h2>Facts</h2>
<input id="search" placeholder="filter..." oninput="render()">
<div id="active"></div>

<h2>Preferences</h2>
<div class="meta-note">What the agent calls you, nicknames and what to avoid are in agent.json now, as <code>user_preferences</code>: the settings page, <a href="/settings/">Personality</a>.</div>
<!-- <textarea id="prefs" spellcheck="false"></textarea>
<div style="margin-top:8px"><button onclick="savePrefs()">save preferences</button></div> -->
</section>

<section data-tab="retired" hidden>
<div class="meta-note">Facts that stopped being true (something newer was stored) or that you or the model retired. Kept as history: what used to be true, and when it stopped. Restore one to make it current again.</div>
<input id="rsearch" placeholder="filter..." oninput="render()">
<div id="retired"></div>
</section>

<section data-tab="concluded" hidden>
<div class="empty nb-missing" style="display:none">Conclusions (agent/notebook.db) can't be read right now.</div>
<div id="nb-conclusions">
<div class="meta-note">Read back from your conversations during idle time: <b>said</b> is something you stated, <b>inferred</b> the model's inference about you (from two or more exchanges). Overnight duplicates are merged, the older of two that contradict is set aside, and guesses nothing has backed up fade. Mark one wrong and it won't be concluded again. <code>/conclusions why &lt;n&gt;</code> in the app shows the conversation behind one.</div>
<input id="csearch" placeholder="filter..." oninput="renderNotebook()">
<div id="conclusions"></div>
<h2>Set aside</h2>
<div id="rconclusions"></div>
</div>
</section>

<section data-tab="notebook" hidden>
<div class="meta-note">Notes the model writes during idle time, in the persona's voice. Facts are about you; this is about the agent.</div>
<div class="empty nb-missing" style="display:none">The notebook (agent/notebook.db) can't be read right now.</div>
<div id="nb">
<h2>Feeling lines per game</h2>
<div id="feelings"></div>

<h2>Notes on conversations and games</h2>
<input id="epsearch" placeholder="filter..." oninput="renderNotebook()">
<div id="episodes"></div>
</div>
</section>

<section data-tab="journal" hidden>
<div class="meta-note">Free time: what the model picked while nobody was talking, why, and what it wrote. A journal entry, a few lines on what was read or looked up, or the underwear set picked.</div>
<div class="empty nb-missing" style="display:none">The journal (agent/notebook.db) can't be read right now.</div>
<div id="nb-journal">
<div id="jfilter">
  <select id="jkind" onchange="renderNotebook()">
    <option value="">everything</option><option value="journal">journal</option><option value="read">reading</option>
    <option value="look_up">looked up</option><option value="library">library</option><option value="make">made</option>
    <option value="wear">underwear set</option><option value="dress">dressed</option><option value="rest">rests</option>
  </select>
  <input id="jsearch" placeholder="filter..." oninput="renderNotebook()">
</div>
<div id="journal"></div>
</div>
</section>

<section data-tab="lessons" hidden>
<div class="meta-note">Lessons about the agent's behaviour: from the idle passes, and the ones noted mid-conversation. Retire one and it leaves the prompt.</div>
<div class="empty nb-missing" style="display:none">Lessons (agent/notebook.db) can't be read right now.</div>
<div id="nb-lessons">
<h2>Lessons</h2>
<div id="lessons"></div>
<h2 id="rlessons-h">Retired lessons</h2>
<div id="rlessons"></div>
</div>
</section>

<section data-tab="projects" hidden>
<div class="meta-note">Work logged across sessions: the goal, what was tried and found, and the next step. Active ones go into the prompt until they're done; each game played is one too. Mark a note wrong and it's never put in the prompt again; drop a project to hide it, delete a dropped one to be rid of it.</div>
<div class="empty pj-missing" style="display:none">Projects (agent/projects.db) can't be read right now.</div>
<div class="empty pj-off" style="display:none">Projects are switched off (<code>self.projects</code> on the settings page): they aren't in the prompt.</div>
<div id="pj">
<h2>Start a project</h2>
<div class="formrow">
  <input id="pjtitle" placeholder="name, e.g. Luna's website">
  <input id="pjgoal" placeholder="goal: what done looks like (optional)">
  <button onclick="startProject()">start</button>
</div>
<h2>Projects</h2>
<div id="pjfilter">
  <select id="pjshow" onchange="renderProjects()">
    <option value="">all but dropped</option><option value="active">active</option><option value="paused">paused</option>
    <option value="done">done</option><option value="dropped">dropped</option>
  </select>
  <input id="pjsearch" placeholder="filter..." oninput="renderProjects()">
</div>
<div id="projects"></div>
</div>
</section>

<section data-tab="recipes" hidden>
<div class="meta-note">The steps of jobs that went right, saved to be followed next time. One goes into the prompt only when what you said clearly fits its <b>when</b>. Fix one, add your own, or forget it; a forgotten one can be restored or deleted.</div>
<div class="empty rc-missing" style="display:none">Recipes (agent/skills.db) can't be read right now.</div>
<div class="empty rc-off" style="display:none">Recipes are switched off (<code>self.skills</code> on the settings page): they aren't in the prompt.</div>
<div id="rc">
<h2>Add a recipe</h2>
<div class="formrow">
  <input id="rcname" placeholder="name, e.g. check the voice server">
  <input id="rcwhen" placeholder="when: what you'd say, e.g. is kokoro running">
  <textarea id="rcsteps" placeholder="the steps, one per line (two at least)"></textarea>
  <button onclick="addRecipe()">add</button>
</div>
<h2>Recipes</h2>
<input id="rcsearch" placeholder="filter..." oninput="renderRecipes()">
<div id="recipes"></div>
<h2>Forgotten</h2>
<div id="rrecipes"></div>
</div>
</section>

<section data-tab="history" hidden>
<div class="meta-note">Every change to the stored facts about you, newest first: what changed, when, and who did it (the model's tools, the background extractor, the tidy pass, this page). A forgotten fact's words are gone from here too; only the date it was forgotten stays.</div>
<h2>Changes to the facts</h2>
<input id="hsearch" placeholder="filter..." oninput="renderHistory()">
<div id="history"></div>
</section>

<div id="status"></div>

<script>
let S = {active: [], retired: []};

function flash(msg, bad) {
  const el = document.getElementById("status");
  el.textContent = msg;
  el.style.color = bad ? "var(--danger)" : "var(--ok)";
  el.style.opacity = 1;
  setTimeout(() => el.style.opacity = 0, 1800);
}

async function api(action, body) {
  const r = await fetch("api/" + action, {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body || {}),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { flash(data.error || "failed", true); throw new Error(); }
  return data;
}

async function refresh(keepPrefs) {
  const r = await fetch("api/state");
  S = await r.json();
  const unsure = S.active.filter(f => !f.sure).length;
  document.getElementById("meta").textContent =
    `${S.active.length} active` + (unsure ? ` (${unsure} not sure)` : "") +
    `, ${S.retired.length} retired` + (S.forgotten ? `, ${S.forgotten} forgotten for good` : "");
  document.getElementById("unforget").style.display = S.forgotten ? "" : "none";
  const warn = document.getElementById("warning");
  warn.style.display = S.warning ? "block" : "none";
  warn.textContent = S.warning;
  // if (!keepPrefs) document.getElementById("prefs").value = S.prefs;    // moved to agent.json
  render();
  renderNotebook();
  renderProjects();
  renderRecipes();
  renderHistory();
}

// The change log: text a model wrote, so textContent only
function renderHistory() {
  const q = document.getElementById("hsearch").value.toLowerCase();
  fill("history", (S.history || [])
    .filter(h => !q || [h.fact, h.detail, h.action, h.by].join(" ").toLowerCase().includes(q))
    .map(h => nbRow((h.id != null ? "#" + h.id + " " : "") + h.action + (h.fact ? ": " + h.fact
                    : h.action === "forgotten" ? ": (the words were forgotten)" : ""),
                    [["subject", h.detail], ["game", h.by], ["date", h.at]], [])),
    "no changes yet");
}

// Her notebook: rows built with textContent, never innerHTML - it's text
// a model wrote, some of it from games and web pages.
function nbRow(text, chips, buttons, dim) {
  const row = document.createElement("div");
  row.className = "fact" + (dim ? " retired" : "");
  const t = document.createElement("div");
  t.className = "text"; t.textContent = text;
  row.appendChild(t);
  for (const [cls, label] of chips) {
    if (!label) continue;
    const c = document.createElement("div");
    c.className = cls + (String(label).length > 40 ? " long" : ""); c.textContent = label;
    row.appendChild(c);
  }
  const box = document.createElement("div");
  box.className = "row-buttons";
  for (const [label, cls, fn] of buttons) {
    const b = document.createElement("button");
    b.textContent = label; if (cls) b.className = cls;
    b.onclick = fn; box.appendChild(b);
  }
  row.appendChild(box);
  return row;
}

function fill(id, rows, empty) {
  const el = document.getElementById(id);
  el.replaceChildren(...rows);
  if (!rows.length) {
    const d = document.createElement("div");
    d.className = "empty"; d.textContent = empty;
    el.appendChild(d);
  }
}

function editFeeling(row, f) {
  row.replaceChildren();
  const input = document.createElement("input");
  input.className = "inline"; input.value = f.feeling;
  const save = document.createElement("button");
  save.textContent = "save";
  save.onclick = async () => { await api("nb_feeling", {game: f.game, feeling: input.value}); flash("saved"); refresh(true); };
  const cancel = document.createElement("button");
  cancel.textContent = "cancel"; cancel.onclick = () => refresh(true);
  const box = document.createElement("div");
  box.className = "row-buttons"; box.append(save, cancel);
  row.append(input, box);
  input.focus();
  input.onkeydown = e => { if (e.key === "Enter") save.onclick(); };
}

// Tabs: one page each for facts, what she's concluded, retired facts, her notebook,
// her lessons and the history, remembered in
// the address (#notebook), so a reload or a link lands on the same one.
function showTab() {
  const want = (location.hash || "#facts").slice(1);
  const tab = ["facts", "concluded", "retired", "notebook", "journal", "lessons", "projects", "recipes", "history"].includes(want) ? want : "facts";
  document.querySelectorAll("section[data-tab]").forEach(s => s.hidden = s.dataset.tab !== tab);
  document.querySelectorAll("#tabs a").forEach(a => a.classList.toggle("on", a.dataset.tab === tab));
}
window.addEventListener("hashchange", showTab);
showTab();

function count(id, n) { document.getElementById(id).textContent = n ? `(${n})` : ""; }

function renderNotebook() {
  const N = S.notebook;
  for (const id of ["nb", "nb-lessons", "nb-conclusions", "nb-journal"]) document.getElementById(id).style.display = N ? "" : "none";
  document.querySelectorAll(".nb-missing").forEach(el => el.style.display = N ? "none" : "");
  count("n-facts", S.active.length);
  count("n-retired", S.retired.length);
  count("n-concluded", N ? N.conclusions.length : 0);
  count("n-notebook", N ? N.episodes.length + N.feelings.length : 0);
  count("n-lessons", N ? N.lessons.length : 0);
  count("n-journal", N ? N.journal.filter(j => j.what !== "rest").length : 0);
  if (!N) return;

  // her free time: what she did, why, what she wrote; rests only when asked for
  const JKIND = {journal: "journal", read: "reading", look_up: "looked up", library: "library", make: "made",
                 wear: "wore", dress: "dressed", rest: "rest"};
  // what happened, for the entries that write nothing (getting dressed, a set kept on)
  const JDID = {dress: "got dressed again", wear: "put the set on", rest: "rested", make: "worked on it (nothing logged)",
                read: "read for a while", look_up: "looked it up (nothing came back)", library: "looked it up (nothing came back)",
                journal: "sat down to write, and didn't"};
  const jk = document.getElementById("jkind").value, jq = document.getElementById("jsearch").value.toLowerCase();
  fill("journal", N.journal
    .filter(j => jk ? j.what === jk : j.what !== "rest")
    .filter(j => !jq || (j.note + " " + j.why + " " + j.title).toLowerCase().includes(jq))
    .map(j => nbRow((j.title ? j.title + ": " : "") + (j.note || JDID[j.what] || "(nothing written)")
                    + (j.why ? "\n\nwhy: " + j.why : ""),
                    [["game", JKIND[j.what] || j.what], ["date", j.at]], [
      ["forget", "danger", async () => {
        if (!confirm("Forget this entry?")) return;
        await api("nb_journal_forget", {id: j.id}); refresh(true); }],
    ])), "nothing yet - entries are written in free time (/freetime now for some now)");

  fill("feelings", N.feelings.map(f => {
    const row = nbRow(f.title + ": " + f.feeling, [["date", f.at]], [
      ["edit", "", () => editFeeling(row, f)],
      ["forget", "danger", async () => {
        if (!confirm("Forget the feeling line for " + f.title + "?")) return;
        await api("nb_feeling_forget", {game: f.game}); refresh(true); }],
    ]);
    return row;
  }), "nothing yet - one is written after each game session");

  const q = document.getElementById("epsearch").value.toLowerCase();
  fill("episodes", N.episodes
    .filter(e => !q || e.summary.toLowerCase().includes(q) || e.game.toLowerCase().includes(q))
    .map(e => nbRow(e.summary, [["game", e.game], ["date", e.ended]], [
      ["forget", "danger", async () => {
        if (!confirm("Forget this?\n\n" + e.summary)) return;
        await api("nb_episode_forget", {id: e.id}); refresh(true); }],
    ])), "no notes yet");

  // where it came from, and how often it's been used or learned again
  const tags = l => [["game", l.origin === "self" ? "noted mid-conversation" : ""],
                     ["subject", l.hits ? `used ${l.hits}×` : ""], ["date", l.created]];
  fill("lessons", N.lessons.map(l => nbRow(l.text, tags(l), [
    ["retire", "", async () => { await api("nb_lesson_retire", {id: l.id}); refresh(true); }],
  ])), "no lessons yet");
  fill("rlessons", N.retired_lessons.map(l => nbRow(l.text, tags(l), [
    ["restore", "", async () => { await api("nb_lesson_restore", {id: l.id}); refresh(true); }],
  ], true)), "none retired");

  // whose, said or her read, how many exchanges it came from, when
  const cq = document.getElementById("csearch").value.toLowerCase();
  const ctags = c => [["subject", c.person], ["game", c.kind],
                      ["date", `#${c.id} · from ${c.from} · ${c.created}` + (c.backed ? ` · seen again ${c.backed}` : "")]];
  fill("conclusions", N.conclusions
    .filter(c => !cq || (c.text + " " + c.person + " " + c.kind).toLowerCase().includes(cq))
    .map(c => nbRow(c.text, ctags(c), [
      ["wrong", "", async () => { await api("nb_conclusion_wrong", {id: c.id}); refresh(true); }],
    ])), "none yet - conversations are read back during idle time");
  // one the pass outdated can still be marked wrong, so it never comes back
  fill("rconclusions", N.retired_conclusions.map(c => nbRow(c.text + (c.why ? "  (" + c.why + ")" : ""), ctags(c), [
    ...(c.why.startsWith("marked wrong") ? [] :
        [["wrong", "", async () => { await api("nb_conclusion_wrong", {id: c.id}); refresh(true); }]]),
    ["restore", "", async () => { await api("nb_conclusion_restore", {id: c.id}); refresh(true); }],
  ], true)), "none set aside");
}

// -- Her projects and recipes: text she wrote, so textContent only ----------
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}
function btns(list) {
  const box = el("div", "row-buttons");
  for (const [label, cls, fn] of list) { const b = el("button", cls, label); b.onclick = fn; box.appendChild(b); }
  return box;
}
const go = (action, body) => api(action, body).then(d => { if (d.message) flash(d.message); refresh(true); });
const openLogs = new Set();          // projects whose log is open, kept across refreshes

async function startProject() {
  const t = document.getElementById("pjtitle"), g = document.getElementById("pjgoal");
  if (!t.value.trim()) return;
  const d = await api("pj_start", {title: t.value, goal: g.value});
  t.value = ""; g.value = ""; flash(d.message || "started"); refresh(true);
}
document.getElementById("pjtitle").onkeydown = e => { if (e.key === "Enter") startProject(); };

function renderProjects() {
  const P = S.projects;
  document.getElementById("pj").style.display = P ? "" : "none";
  document.querySelector(".pj-missing").style.display = P ? "none" : "";
  document.querySelector(".pj-off").style.display = P && !P.on ? "" : "none";
  count("n-projects", P ? P.list.filter(p => !p.dropped && p.status !== "done").length : 0);
  if (!P) return;
  const show = document.getElementById("pjshow").value, q = document.getElementById("pjsearch").value.toLowerCase();
  const order = {active: 0, paused: 1, done: 2};
  const rows = P.list
    .filter(p => show === "dropped" ? p.dropped : !p.dropped && (!show || p.status === show))
    .filter(p => !q || [p.title, p.goal, p.next, ...p.log.map(e => e.text)].join(" ").toLowerCase().includes(q))
    .sort((a, b) => (order[a.status] - order[b.status]) || b.updated.localeCompare(a.updated));
  fill("projects", rows.map(projectCard), show === "dropped" ? "none dropped"
       : "none yet - the model starts one with start_project, or start one above");
}

function projectCard(p) {
  const card = el("div", "card" + (p.dropped ? " retired" : ""));
  const head = el("div", "head");
  head.append(el("div", "text", p.title), el("div", "chip " + p.status, p.dropped ? "dropped" : p.status),
              el("div", "date", `#${p.id} · ${p.log.length} notes · touched ${p.updated}`));
  card.appendChild(head);
  if (p.goal) { const l = el("div", "line"); l.append(el("b", "", "goal: "), p.goal); card.appendChild(l); }
  if (p.next) { const l = el("div", "line"); l.append(el("b", "", "next: "), p.next); card.appendChild(l); }
  const open = openLogs.has(p.id);
  const list = [[open ? "hide log" : "log", "", () => { open ? openLogs.delete(p.id) : openLogs.add(p.id); renderProjects(); }],
                ["edit", "", () => editProject(card, p)]];
  if (!p.dropped) {
    if (p.status !== "done") list.push(["done", "", () => go("pj_status", {id: p.id, status: "done"})]);
    if (p.status === "active") list.push(["pause", "", () => go("pj_status", {id: p.id, status: "paused"})]);
    else list.push(["resume", "", () => go("pj_status", {id: p.id, status: "active"})]);
    if (p.next) list.push(["clear plan", "", () => go("pj_edit", {id: p.id, next: ""})]);
    list.push(["drop", "", () => go("pj_drop", {id: p.id})]);
  } else {
    list.push(["restore", "", () => go("pj_restore", {id: p.id})]);
    list.push(["delete", "danger", () => {
      if (confirm(`Delete "${p.title}" and its whole log for good?`)) go("pj_delete", {id: p.id}); }]);
  }
  card.appendChild(btns(list));
  if (open) card.appendChild(projectLog(p));
  return card;
}

function projectLog(p) {
  const box = el("div", "log");
  for (const e of p.log) {
    const wrong = e.kind === "wrong";
    const row = el("div", "note" + (wrong ? " wrong" : ""));
    row.append(el("div", "kind", wrong ? "wrong" + (e.was ? " (" + e.was + ")" : "") : e.kind),
               el("div", "text", e.text), el("div", "date", `[${e.id}] ${e.at}`),
               btns([wrong ? ["not wrong", "", () => go("pj_right", {entry: e.id})]
                           : ["wrong", "", () => go("pj_wrong", {entry: e.id})]]));
    box.appendChild(row);
  }
  if (!p.log.length) box.appendChild(el("div", "empty", "nothing logged yet"));
  // your own note: something you found out, a decision, or her next step
  const add = el("div", "formrow"), kind = el("select"), text = el("input");
  for (const k of S.projects.kinds) { const o = el("option", "", k); o.value = k; kind.appendChild(o); }
  kind.value = "note";
  text.placeholder = "add to the log (next sets the next step)";
  const save = async () => { if (!text.value.trim()) return; await api("pj_note", {id: p.id, kind: kind.value, text: text.value}); flash("added"); refresh(true); };
  text.onkeydown = e => { if (e.key === "Enter") save(); };
  add.append(kind, text, btns([["add", "", save]]));
  box.appendChild(add);
  return box;
}

function editProject(card, p) {
  card.replaceChildren();
  const f = el("div", "formrow"), t = el("input"), g = el("input"), n = el("input");
  t.value = p.title; t.placeholder = "name"; g.value = p.goal; g.placeholder = "goal";
  if (p.game) { t.disabled = true; t.title = "a game's project keeps its name: the game plugins find their log by it"; }
  n.value = p.next; n.placeholder = "next step";
  f.append(t, g, n);
  card.append(f, btns([
    ["save", "", async () => { await api("pj_edit", {id: p.id, title: t.value, goal: g.value, next: n.value}); flash("saved"); refresh(true); }],
    ["cancel", "", () => refresh(true)]]));
  t.focus();
}

async function addRecipe() {
  const n = document.getElementById("rcname"), w = document.getElementById("rcwhen"), s = document.getElementById("rcsteps");
  await api("rc_add", {name: n.value, when: w.value, steps: s.value});
  n.value = ""; w.value = ""; s.value = ""; flash("added"); refresh(true);
}

function renderRecipes() {
  const R = S.recipes;
  document.getElementById("rc").style.display = R ? "" : "none";
  document.querySelector(".rc-missing").style.display = R ? "none" : "";
  document.querySelector(".rc-off").style.display = R && !R.on ? "" : "none";
  count("n-recipes", R ? R.list.filter(r => !r.retired).length : 0);
  if (!R) return;
  const q = document.getElementById("rcsearch").value.toLowerCase();
  const match = r => !q || [r.name, r.when, ...r.steps].join(" ").toLowerCase().includes(q);
  fill("recipes", R.list.filter(r => !r.retired && match(r)).map(recipeCard),
       "none yet - one is saved when a multi-step job goes right, or add one above");
  fill("rrecipes", R.list.filter(r => r.retired && match(r)).map(recipeCard), "none forgotten");
}

function recipeCard(r) {
  const card = el("div", "card" + (r.retired ? " retired" : ""));
  const head = el("div", "head");
  head.append(el("div", "text", r.name));
  if (r.uses) head.append(el("div", "chip", `used ${r.uses}×` + (r.last_used ? `, last ${r.last_used}` : "")));
  head.append(el("div", "date", `#${r.id} · ${r.created}`));
  card.appendChild(head);
  const w = el("div", "line"); w.append(el("b", "", "when: "), r.when); card.appendChild(w);
  const ol = el("ol");
  for (const s of r.steps) ol.appendChild(el("li", "", s));
  card.appendChild(ol);
  if (r.tools.length) { const t = el("div", "line"); t.append(el("b", "", "tools: "), r.tools.join(", ")); card.appendChild(t); }
  card.appendChild(btns(r.retired
    ? [["restore", "", () => go("rc_restore", {id: r.id})],
       ["delete", "danger", () => { if (confirm(`Delete the recipe "${r.name}" for good?`)) go("rc_delete", {id: r.id}); }]]
    : [["edit", "", () => editRecipe(card, r)], ["forget", "", () => go("rc_forget", {id: r.id})]]));
  return card;
}

function editRecipe(card, r) {
  card.replaceChildren();
  const f = el("div", "formrow"), n = el("input"), w = el("input"), s = el("textarea");
  n.value = r.name; n.placeholder = "name"; w.value = r.when; w.placeholder = "when";
  s.value = r.steps.join("\n"); s.placeholder = "the steps, one per line";
  f.append(n, w, s);
  card.append(f, btns([
    ["save", "", async () => { await api("rc_edit", {id: r.id, name: n.value, when: w.value, steps: s.value}); flash("saved"); refresh(true); }],
    ["cancel", "", () => refresh(true)]]));
  n.focus();
}

function factRow(f, retired) {
  const row = document.createElement("div");
  row.className = "fact" + (retired ? " retired" : "");
  const text = document.createElement("div");
  text.className = "text";
  text.textContent = f.fact;
  row.appendChild(text);
  if (f.subject) {
    const s = document.createElement("div");
    s.className = "subject"; s.textContent = f.subject;
    row.appendChild(s);
  }
  if (f.pinned) {
    const p = document.createElement("div");
    p.className = "pinned"; p.textContent = "pinned";
    p.title = "always in the prompt, and the overnight tidy-up never changes it";
    row.appendChild(p);
  }
  if (!f.sure) {
    const u = document.createElement("div");
    u.className = "unsure"; u.textContent = "not sure";
    u.title = "picked up once in passing; marked not sure in the prompt until it's confirmed";
    row.appendChild(u);
  }
  if (f.since || f.until) {
    const t = document.createElement("div");
    t.className = "date"; t.textContent = "true " + [f.since && "from " + f.since, f.until && "to " + f.until].filter(Boolean).join(" ");
    row.appendChild(t);
  }
  if (retired && f.retired) {
    const d = document.createElement("div");
    d.className = "date"; d.textContent = "retired " + f.retired;
    row.appendChild(d);
  } else if (f.created) {
    const d = document.createElement("div");
    d.className = "date"; d.textContent = f.created;
    row.appendChild(d);
  }

  const buttons = document.createElement("div");
  buttons.className = "row-buttons";

  function btn(label, cls, fn) {
    const b = document.createElement("button");
    b.textContent = label; if (cls) b.className = cls;
    b.onclick = fn; buttons.appendChild(b);
  }

  if (!retired) {
    if (!f.sure) btn("confirm", "", async () => { await api("confirm", {id: f.id}); refresh(true); });
    btn(f.pinned ? "unpin" : "pin", "", async () => { await api(f.pinned ? "unpin" : "pin", {id: f.id}); refresh(true); });
    btn("edit", "", () => editRow(row, f));
    btn("retire", "", async () => { await api("retire", {id: f.id}); refresh(true); });
  } else {
    btn("restore", "", async () => { await api("restore", {id: f.id}); refresh(true); });
  }
  btn("delete", "danger", async () => {
    if (!confirm("Forget this for good?\n\n" + f.fact + "\n\nIt's also taken out of the notes, summaries and logs, and it won't be saved again unless you add it back.")) return;
    await api("delete", {id: f.id}); refresh(true);
  });

  row.appendChild(buttons);
  return row;
}

function editRow(row, f) {
  row.replaceChildren();
  const text = document.createElement("input");
  text.className = "inline"; text.value = f.fact;
  row.appendChild(text);
  const subject = document.createElement("input");
  subject.className = "inline subject-input";
  subject.value = f.subject || ""; subject.placeholder = "subject";
  row.appendChild(subject);
  const buttons = document.createElement("div");
  buttons.className = "row-buttons";
  const save = document.createElement("button");
  save.textContent = "save";
  save.onclick = async () => {
    await api("edit", {id: f.id, fact: text.value,
                       subject: subject.value});
    flash("saved"); refresh(true);
  };
  const cancel = document.createElement("button");
  cancel.textContent = "cancel"; cancel.onclick = () => refresh(true);
  buttons.append(save, cancel);
  row.appendChild(buttons);
  text.focus();
  text.onkeydown = e => { if (e.key === "Enter") save.onclick(); };
}

function render() {
  const filter = document.getElementById("search").value.toLowerCase();
  const match = f => !filter || f.fact.toLowerCase().includes(filter)
                   || (f.subject || "").toLowerCase().includes(filter);

  const active = document.getElementById("active");
  active.replaceChildren();
  const shown = S.active.filter(match);
  if (!shown.length)
    active.innerHTML = '<div class="empty">nothing here</div>';
  shown.forEach(f => active.appendChild(factRow(f, false)));

  const retiredWrap = document.getElementById("retired");
  retiredWrap.replaceChildren();
  const rq = document.getElementById("rsearch").value.toLowerCase();
  const rows = S.retired.filter(f => !rq || f.fact.toLowerCase().includes(rq) || (f.subject || "").toLowerCase().includes(rq));
  if (!rows.length)
    retiredWrap.innerHTML = '<div class="empty">nothing retired</div>';
  rows.forEach(f => retiredWrap.appendChild(factRow(f, true)));
}

async function unforgetAll() {
  if (!confirm("Allow the forgotten facts to be saved again if they come up?")) return;
  await api("unforget_all", {}); flash("done"); refresh(true);
}

async function addFact() {
  const fact = document.getElementById("newfact");
  const subject = document.getElementById("newsubject");
  if (!fact.value.trim()) return;
  await api("add", {fact: fact.value, subject: subject.value});
  fact.value = ""; subject.value = "";
  flash("added"); refresh(true);
}
document.getElementById("newfact").onkeydown =
  e => { if (e.key === "Enter") addFact(); };

// async function savePrefs() {    // preferences moved to agent.json
//   await api("prefs", {text: document.getElementById("prefs").value});
//   flash("preferences saved");
// }

refresh();
</script>
</body></html>
"""


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"memory manager: {url}  (Ctrl+C stops it)")

    threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
