"""Ongoing projects: the things you're working on together, across sessions.

Her conversation notes say what happened; a project says where a piece
of work stands. "We're fixing the Mac audio" becomes a project with a
goal, a running log of what was tried and what was found, and the next
step - and it rides in her prompt until it's done:

    Ongoing projects:
    #2 fix the Mac audio (goal: Luna's voice plays on NZ_Kitty's Mac)
       found: the headphones refuse 24 kHz; 44.1 kHz plays fine
       tried: afplay with resampling - pushed, waiting on her test
       next: ask whether she heard Luna after pulling

She keeps them current with three tools: start_project, update_project
(tried / found / next / done) and project_notes (the whole log). You can
see and steer them with /projects.

Games use them too: each game she plays (Zork, Vibe City, Minecraft) has
a project of its own - "Zork playthrough" - made the first time she
plays it. Every game turn shows her that project's log, and she keeps
it current with game_note: maps, puzzles, what killed her, the plan. So
a playthrough is remembered across turns and restarts, and in normal
chat it shows up with her other projects.

agent/projects.db, gitignored. Nothing is deleted: a dropped project is
retired and /projects restore <n> brings it back.
"""
import json
import os
import re
import sqlite3
import threading

from datetime import datetime

import config
from core import logbook
from core import safe

DB_FILE = os.path.join(config.AGENT_DIR, "projects.db")

KINDS = ("tried", "found", "decided", "next", "note", "finished")
MAX_ENTRY = 300
MAX_GOAL = 2000         # characters: a goal with a "Done when" list
MAX_NEXT = 1000

_lock = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id       INTEGER PRIMARY KEY,
    created  TEXT NOT NULL,
    updated  TEXT NOT NULL,
    title    TEXT NOT NULL,
    goal     TEXT NOT NULL DEFAULT '',
    status   TEXT NOT NULL DEFAULT 'active',   -- active | paused | done
    next     TEXT NOT NULL DEFAULT '',
    retired  TEXT,
    workspace  TEXT NOT NULL DEFAULT '',     -- the folder it works in (mind/workspace.py)
    check_cmd  TEXT NOT NULL DEFAULT '',     -- the command that says it still works
    steps_left INTEGER NOT NULL DEFAULT 0,   -- work steps it may still take on its own
    stuck      INTEGER NOT NULL DEFAULT 0,   -- steps in a row that got nowhere
    branch     TEXT NOT NULL DEFAULT '',     -- the git branch its work goes on
    check_ok   INTEGER,                      -- the last check: 1 passed, 0 failed, NULL not run
    last_check TEXT NOT NULL DEFAULT '',     -- the last check's output, the end of it
    role       TEXT NOT NULL DEFAULT '',     -- who to be while working on it (mind/worker.py)
    plan       TEXT NOT NULL DEFAULT '',     -- its checklist, JSON (mind/plan.py)
    allow      TEXT NOT NULL DEFAULT '',     -- what the chat may do there without asking, JSON (mind/allow.py)
    recipe     TEXT NOT NULL DEFAULT '',     -- a recipe drafted from it when done, waiting for you, JSON (mind/learn.py)
    ongoing    INTEGER NOT NULL DEFAULT 0,   -- kept open: the agent's done finishes a piece, not the project (finish_piece)
    undone     TEXT NOT NULL DEFAULT '',     -- the last step's undone change and why, for the step after (mind/worker.py)
    next_by    TEXT NOT NULL DEFAULT '',     -- who set the next step: 'you', 'harness', or '' (the agent itself)
    play       TEXT NOT NULL DEFAULT '',     -- free play, and since when: its own time, no chores or review (mind/worker.py)
    aside      TEXT NOT NULL DEFAULT ''      -- the plan and next step of the other way it's used, JSON (set_play)
);
CREATE TABLE IF NOT EXISTS entries (
    id         INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL,
    at         TEXT NOT NULL,
    kind       TEXT NOT NULL,
    text       TEXT NOT NULL,
    was        TEXT              -- a note marked wrong: what it was before, for undo
);
CREATE TABLE IF NOT EXISTS steps (            -- each background work step: the Projects page's Logs tab
    id         INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL,
    n          INTEGER NOT NULL,              -- step 1, 2, 3... of this project
    at         TEXT NOT NULL,
    outcome    TEXT NOT NULL,                 -- committed | kept | undone | nothing
    commit_id  TEXT NOT NULL DEFAULT '',      -- what it was committed as ('' when it wasn't)
    files      TEXT NOT NULL DEFAULT '[]',    -- JSON [[path, added, removed], ...]
    said       TEXT NOT NULL DEFAULT '',      -- what it says it did
    check_ok   INTEGER,                       -- after the step: 1 passed, 0 failed, NULL no check
    check_line TEXT NOT NULL DEFAULT '',      -- the check's last line
    review     TEXT NOT NULL DEFAULT '',      -- what a second look said, when one ran
    calls      INTEGER NOT NULL DEFAULT 0,    -- tool calls it made
    seconds    REAL NOT NULL DEFAULT 0,
    error      TEXT NOT NULL DEFAULT '',      -- the model's server gave up mid-step
    trace      TEXT NOT NULL DEFAULT '[]',    -- how it was worked out, JSON a round: think, said, calls
    asks       TEXT NOT NULL DEFAULT '[]'     -- questions it put to a bigger model, JSON (plugins/ask.py)
);
"""

STEPS_KEPT = 300           # per project: older steps' rows go (git still has the commits)


_migrated = set()          # the database files already checked, this run


_WORK_COLS = (("workspace", "TEXT NOT NULL DEFAULT ''"), ("check_cmd", "TEXT NOT NULL DEFAULT ''"),
              ("steps_left", "INTEGER NOT NULL DEFAULT 0"), ("stuck", "INTEGER NOT NULL DEFAULT 0"),
              ("branch", "TEXT NOT NULL DEFAULT ''"), ("check_ok", "INTEGER"),
              ("last_check", "TEXT NOT NULL DEFAULT ''"), ("role", "TEXT NOT NULL DEFAULT ''"),
              ("plan", "TEXT NOT NULL DEFAULT ''"), ("allow", "TEXT NOT NULL DEFAULT ''"),
              ("recipe", "TEXT NOT NULL DEFAULT ''"), ("ongoing", "INTEGER NOT NULL DEFAULT 0"),
              ("undone", "TEXT NOT NULL DEFAULT ''"), ("next_by", "TEXT NOT NULL DEFAULT ''"),
              ("play", "TEXT NOT NULL DEFAULT ''"), ("aside", "TEXT NOT NULL DEFAULT ''"))


def _migrate(conn):
    """Databases from before the undo for a wrong note, or before projects
    could work on their own, get those columns (checked once a run per
    file, not on every game turn's query)."""
    if DB_FILE in _migrated:
        return
    if "was" not in [r[1] for r in conn.execute("PRAGMA table_info(entries)")]:
        conn.execute("ALTER TABLE entries ADD COLUMN was TEXT")
    have = [r[1] for r in conn.execute("PRAGMA table_info(projects)")]
    for name, kind in _WORK_COLS:
        if name not in have:
            conn.execute(f"ALTER TABLE projects ADD COLUMN {name} {kind}")
    have = [r[1] for r in conn.execute("PRAGMA table_info(steps)")]
    for name in ("trace", "asks"):                       # the steps table from before they were kept
        if name not in have:
            conn.execute(f"ALTER TABLE steps ADD COLUMN {name} TEXT NOT NULL DEFAULT '[]'")
    _migrated.add(DB_FILE)


def _run(fn, default=None):
    with _lock:
        try:
            os.makedirs(os.path.dirname(DB_FILE), exist_ok=True)
            conn = sqlite3.connect(DB_FILE, timeout=10)

            try:
                conn.executescript(_SCHEMA)
                _migrate(conn)
                out = fn(conn)
                conn.commit()
                return out
            finally:
                conn.close()
        except sqlite3.Error as e:
            logbook.warn("projects", "db error: %s", e)
            return default


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _clean(text, limit=MAX_ENTRY):
    return " ".join(str(text or "").split())[:limit]


def _text(text, limit):
    """A goal or next step: line breaks kept (a numbered "Done when" stays a
    list), spaces within a line and runs of blank lines tidied."""
    lines = [" ".join(line.split()) for line in str(text or "").splitlines()]
    out = "\n".join(lines)
    while "\n\n\n" in out:
        out = out.replace("\n\n\n", "\n\n")
    return out.strip()[:limit]


def enabled():
    return bool(getattr(config, "SELF_PROJECTS", True))


# ---------------------------------------------------------------------------
_NAMES = ("id", "created", "updated", "title", "goal", "status", "next", "retired",
          "workspace", "check_cmd", "steps_left", "stuck", "branch", "check_ok", "last_check", "role", "plan", "allow", "recipe", "ongoing", "undone", "next_by",
          "play", "aside")
_COLS = ", ".join(_NAMES)


def _row(r):
    return dict(zip(_NAMES, r))


def projects(status=None, retired=False):
    """Newest-touched first. status: 'active', 'paused', 'done', or None for all."""
    where = ["retired IS NOT NULL" if retired else "retired IS NULL"]
    args = []

    if status:
        where.append("status=?")
        args.append(status)

    rows = _run(lambda c: c.execute(
        f"SELECT {_COLS} FROM projects WHERE {' AND '.join(where)} ORDER BY updated DESC",
        args).fetchall(), [])
    return [_row(r) for r in rows]


def get(project_id):
    rows = _run(lambda c: c.execute(f"SELECT {_COLS} FROM projects WHERE id=?",
                                    (int(project_id),)).fetchall(), [])
    return _row(rows[0]) if rows else None


def entries(project_id, limit=None):
    """Oldest first; the last `limit` when given."""
    rows = _run(lambda c: c.execute(
        "SELECT id, at, kind, text, was FROM entries WHERE project_id=? ORDER BY id",
        (int(project_id),)).fetchall(), [])
    rows = [{"id": i, "at": a, "kind": k, "text": t, "was": w} for i, a, k, t, w in rows]
    return rows[-limit:] if limit else rows


def find(ref):
    """A project by id ('2', '#2') or by name - the best title match among
    the ones not retired. None when nothing fits."""
    ref = str(ref or "").strip()

    if re.fullmatch(r"#?\d+", ref):
        found = get(int(ref.lstrip("#")))
        return found if found and not found["retired"] else None

    pool = projects()

    if not pool or not ref:
        return None

    words = set(re.findall(r"[a-z0-9']+", ref.lower()))
    scored = sorted(((len(words & set(re.findall(r"[a-z0-9']+", p["title"].lower()))), p)
                     for p in pool), key=lambda x: x[0], reverse=True)

    return scored[0][1] if scored[0][0] else None


def start(title, goal=""):
    """(id, created) - an active project with the same title is reused."""
    title = _clean(title, 100)
    goal = _text(goal, MAX_GOAL)
    same = next((p for p in projects() if p["title"].lower() == title.lower()), None)

    if same:
        _run(lambda c: c.execute("UPDATE projects SET status='active', updated=?, goal=COALESCE(NULLIF(?, ''), goal) WHERE id=?",
                                 (_now(), goal, same["id"])))
        return same["id"], False

    now = _now()
    new = _run(lambda c: c.execute(
        "INSERT INTO projects (created, updated, title, goal) VALUES (?,?,?,?)",
        (now, now, title, goal)).lastrowid)
    return new, True


def log(project_id, kind, text):
    kind = kind if kind in KINDS else "note"
    text = _clean(text)

    if not text:
        return

    _run(lambda c: c.execute("INSERT INTO entries (project_id, at, kind, text) VALUES (?,?,?,?)",
                             (int(project_id), _now(), kind, text)))
    _touch(project_id)


NEXT_BY = ("you", "harness")    # a next step set by someone other than the agent comes before its own plan


def set_next(project_id, text, by=""):
    """The project's next step. by: who set it, "you" (the page, a command), "harness" (the
    worker: a test to fix, what a review found) or "" (the agent's own update_project). A step
    does one set by you or the harness before its own plan (mind/worker.py prompt)."""
    by = by if by in NEXT_BY else ""
    _run(lambda c: c.execute("UPDATE projects SET next=?, next_by=?, updated=? WHERE id=?",
                             (_text(text, MAX_NEXT), by if str(text or "").strip() else "", _now(),
                              int(project_id))))


def mark_wrong(entry_id):
    """A note the game showed was wrong: kept (kind 'wrong', seen in
    /projects) but never shown to her on a turn again. What it was is kept
    too, so right() can undo it."""
    return _run(lambda c: c.execute(
        "UPDATE entries SET was=CASE WHEN kind='wrong' THEN was ELSE kind END, kind='wrong' WHERE id=?",
        (int(entry_id),)).rowcount, 0) > 0


def right(entry_id):
    """Undo mark_wrong: the note is back as what it was (a note, for one
    marked before that was kept)."""
    return _run(lambda c: c.execute(
        "UPDATE entries SET kind=COALESCE(was, 'note'), was=NULL WHERE id=? AND kind='wrong'",
        (int(entry_id),)).rowcount, 0) > 0


def is_game(title):
    """A game's own project: found again by this name each time she plays."""
    t = str(title or "").strip().lower()
    return t in {g.lower() for g in GAME_TITLES.values()} or t.endswith(" playthrough")


def edit(project_id, title=None, goal=None, next_step=None):
    """Change a project's name, goal or next step (None leaves one as it is).
    '' when done, else why not: no such project, an empty name, or a name
    change to or from a game's (game_project finds a game's log by its name:
    renamed, her next game would start a new one)."""
    p = get(project_id)
    if not p:
        return "no such project"
    title = p["title"] if title is None else _clean(title, 100)
    if not title:
        return "a project needs a name"
    if title.lower() != p["title"].lower() and (is_game(p["title"]) or is_game(title)):
        return ("a game's project keeps its name: her games find their log by it" if is_game(p["title"])
                else f'"{title}" is the name a game uses for its own log')
    goal = p["goal"] if goal is None else _text(goal, MAX_GOAL)
    next_step = p["next"] if next_step is None else _text(next_step, MAX_NEXT)
    # the Edit form sends the next step with every save: it's yours only when you changed it
    next_by = ("you" if next_step else "") if next_step != p["next"] else p.get("next_by", "")
    ok = _run(lambda c: c.execute("UPDATE projects SET title=?, goal=?, next=?, next_by=?, updated=? WHERE id=?",
                                  (title, goal, next_step, next_by, _now(), int(project_id))).rowcount, 0)
    return "" if ok else "no such project"


def delete(project_id):
    """Gone for good, its log too. Only a dropped project: drop it first."""
    def gone(c):
        if not c.execute("DELETE FROM projects WHERE id=? AND retired IS NOT NULL", (int(project_id),)).rowcount:
            return False
        c.execute("DELETE FROM entries WHERE project_id=?", (int(project_id),))
        c.execute("DELETE FROM steps WHERE project_id=?", (int(project_id),))
        return True
    return bool(_run(gone, False))


def _json(value, limit):
    """JSON for a column, the list cut short from the end to fit limit characters."""
    value = list(value or [])
    text = json.dumps(value, ensure_ascii=False)
    while len(text) > limit and value:
        value = value[:-1]
        text = json.dumps(value + [{"think": "", "said": "(the rest was too long to keep)", "calls": []}],
                          ensure_ascii=False)
    return text


def add_step(project_id, outcome, commit_id="", files=(), said="", check_ok=None, check_line="",
             review="", calls=0, seconds=0.0, error="", trace=(), asks=()):
    """One work step, for the Projects page's Logs tab. files: [(path, added, removed)];
    added or removed is None for a binary file. trace: how it was worked out
    (llm/rounds.py trace); asks: what it asked a bigger model (plugins/ask.py
    entries) and what it looked up on the web (kind "lookup", mind/worker.py
    _lookups). Returns the step's id."""
    rows = [[str(f), a, r] for f, a, r in list(files)[:200]]

    def add(c):
        n = (c.execute("SELECT MAX(n) FROM steps WHERE project_id=?", (int(project_id),)).fetchone()[0] or 0) + 1
        cur = c.execute(
            "INSERT INTO steps (project_id, n, at, outcome, commit_id, files, said, check_ok, check_line, review,"
            " calls, seconds, error, trace, asks) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (int(project_id), n, _now(), str(outcome), str(commit_id or "")[:64], json.dumps(rows),
             _clean(said, 600), None if check_ok is None else int(bool(check_ok)), _clean(check_line, 300),
             _clean(review, 600), int(calls or 0), round(float(seconds or 0), 1), _clean(error, 300),
             _json(trace, 80000), json.dumps(list(asks or [])[:20], ensure_ascii=False)))
        c.execute("DELETE FROM steps WHERE project_id=? AND n<=?", (int(project_id), n - STEPS_KEPT))
        return cur.lastrowid
    return _run(add)


def set_step_review(step_id, text):
    """A second look that ran after the step was written down (its done's review)."""
    _run(lambda c: c.execute("UPDATE steps SET review=? WHERE id=?", (_clean(text, 600), int(step_id))))


def steps(project_id, limit=None):
    """Newest first."""
    rows = _run(lambda c: c.execute(
        "SELECT id, n, at, outcome, commit_id, files, said, check_ok, check_line, review, calls, seconds, error,"
        " trace, asks FROM steps WHERE project_id=? ORDER BY n DESC" + (" LIMIT ?" if limit else ""),
        (int(project_id),) + ((int(limit),) if limit else ())).fetchall(), [])
    out = []
    def loads(text):
        try:
            value = json.loads(text or "[]")
        except ValueError:
            return []
        return value if isinstance(value, list) else []

    for i, n, at, outcome, commit_id, files, said, ok, line, review, calls, seconds, error, trace, asks in rows:
        files = [list(f) for f in loads(files)]
        out.append({"id": i, "n": n, "at": at, "outcome": outcome, "commit": commit_id, "files": files,
                    "added": sum(f[1] or 0 for f in files), "removed": sum(f[2] or 0 for f in files),
                    "said": said, "check_ok": ok, "check_line": line, "review": review, "calls": calls,
                    "seconds": seconds, "error": error, "trace": loads(trace), "asks": loads(asks)})
    return out


def lookups(limit=500):
    """Web lookups work steps made, every project, newest first: [(project_id, entry)].
    Reads only the asks column (a step's trace can be 80k characters)."""
    rows = _run(lambda c: c.execute(
        "SELECT project_id, asks FROM steps WHERE asks LIKE '%\"lookup\"%' ORDER BY at DESC LIMIT ?",
        (int(limit),)).fetchall(), [])
    out = []
    for project_id, text in rows:
        try:
            value = json.loads(text or "[]")
        except ValueError:
            continue
        out += [(project_id, a) for a in value if isinstance(a, dict) and a.get("kind") == "lookup"]
    return out[:limit]


def _aside(p):
    try:
        got = json.loads(p["aside"] or "{}")
    except ValueError:
        got = {}
    return got if isinstance(got, dict) else {}


def _played(p):
    """[[from, to]]: when it was free play, "" for still. The notes from then are its own."""
    return list(_aside(p).get("played") or [])[-20:] + ([[p["play"], ""]] if p["play"] else [])


def play_notes(p, n):
    """Its own last n notes on a free play project, oldest first: from this time and the times
    before, not from the work in between."""
    spans = _played(p)
    return [e for e in entries(p["id"]) if e["kind"] in ("tried", "found", "decided")
            and any(a <= e["at"] and (not b or e["at"] <= b) for a, b in spans)][-n:]


def set_play(project_id, on):
    """Free play on or off. The work and the play each have a plan and a next step of their
    own: turning it on puts the work's aside and brings back what it was up to when it last
    played here, turning it off is the other way round. So does a change that was taken back.
    Already that way: nothing changes."""
    p = get(project_id)
    if not p or bool(p["play"]) == bool(on):
        return bool(p)
    mine = {k: p[k] for k in ("plan", "next", "next_by", "undone")}
    mine["played"] = [s for s in _played(p) if s[0] != p["play"]] + ([[p["play"], _now()]] if p["play"] else [])
    other = _aside(p)
    if not on and not p["aside"]:
        other = mine                    # turned on before there was an aside: these are the work's
    return _run(lambda c: c.execute("UPDATE projects SET play=?, plan=?, next=?, next_by=?, undone=?, aside=? "
                                    "WHERE id=?",
                                    (_now() if on else "", other.get("plan", ""), other.get("next", ""),
                                     other.get("next_by", ""), other.get("undone", ""), json.dumps(mine, ensure_ascii=False),
                                     int(project_id))).rowcount, 0) > 0


def finish_piece(project_id, what):
    """A kept-open project (ongoing) said done: that piece of work is finished,
    the project isn't. It stays active, the log gets a finished entry (where
    the piece ends, for mind/learn.py's recipe draft), and the piece's plan,
    all ticked off, is cleared so the next piece writes its own. The next
    step stays: what it said to do next is where the next piece starts."""
    set_status(project_id, "active")
    log(project_id, "finished", what or "a piece of work")
    set_work(project_id, plan="")


def set_status(project_id, status):
    if status not in ("active", "paused", "done"):
        return False
    return _run(lambda c: c.execute("UPDATE projects SET status=?, updated=? WHERE id=?",
                                    (status, _now(), int(project_id))).rowcount, 0) > 0


def retire(project_id):
    return _run(lambda c: c.execute("UPDATE projects SET retired=? WHERE id=? AND retired IS NULL",
                                    (_now(), int(project_id))).rowcount, 0) > 0


def restore(project_id):
    return _run(lambda c: c.execute("UPDATE projects SET retired=NULL WHERE id=?",
                                    (int(project_id),)).rowcount, 0) > 0


_WORK_FIELDS = {"workspace", "check_cmd", "steps_left", "stuck", "branch", "check_ok", "last_check", "role", "plan",
                "allow", "recipe", "ongoing", "undone", "play"}
MAX_ROLE = 600          # characters: a few lines, not a second persona
UNDONE_MAX = 3000       # characters of an undone step's change kept for the next step


def set_work(project_id, **fields):
    """Change how a project works on its own: any of workspace, check_cmd,
    steps_left, stuck, branch, check_ok, last_check, role. True when it exists."""
    fields = {k: v for k, v in fields.items() if k in _WORK_FIELDS}

    if not fields:
        return bool(get(project_id))

    if "check_cmd" in fields:
        fields["check_cmd"] = " ".join(str(fields["check_cmd"] or "").split("\n")).strip()[:500]
    if "last_check" in fields:
        fields["last_check"] = str(fields["last_check"] or "")[-2000:]
    if "undone" in fields:
        fields["undone"] = str(fields["undone"] or "")[:UNDONE_MAX]
    if "steps_left" in fields:
        fields["steps_left"] = max(0, int(fields["steps_left"] or 0))
    if "role" in fields:
        fields["role"] = " ".join(str(fields["role"] or "").split())[:MAX_ROLE]

    sets = ", ".join(f"{k}=?" for k in fields)
    return _run(lambda c: c.execute(f"UPDATE projects SET {sets} WHERE id=?",
                                    (*fields.values(), int(project_id))).rowcount, 0) > 0


def working():
    """Projects with work steps left, a folder to work in, active and not
    dropped: the ones mind/worker.py takes turns on. Longest-waiting first."""
    return [p for p in reversed(projects("active")) if p["workspace"] and p["steps_left"] > 0]


def _touch(project_id):
    _run(lambda c: c.execute("UPDATE projects SET updated=? WHERE id=?", (_now(), int(project_id))))


# ---------------------------------------------------------------------------
# For the prompt
# ---------------------------------------------------------------------------
def _when(iso):
    try:
        from core import timeutil

        return timeutil.relative(datetime.fromisoformat(iso), datetime.now())
    except Exception:
        return iso


def render(project, recent=3):
    head = f"#{project['id']} {project['title']}"

    if project["goal"]:
        head += f" (goal: {project['goal']})"

    if project["status"] != "active":
        head += f" [{project['status']}]"
    elif project.get("play"):
        head += " [free play: yours, for whatever you like in your free time; the plan and next are your own]"
    elif project.get("ongoing"):
        head += " [kept open: done finishes the current piece of work, not the project]"

    lines = [head + f" - last touched {_when(project['updated'])}"]

    if project.get("workspace"):
        where = project["workspace"].replace(os.path.expanduser("~"), "~", 1)
        lines.append(f"   folder: {where}" + (f"; check: {project['check_cmd']}" if project["check_cmd"] else "")
                     + (" (passing)" if project["check_ok"] == 1 else " (failing)" if project["check_ok"] == 0 else ""))
        if project["steps_left"] > 0 and project["status"] == "active":
            lines.append(f"   worked on in the background while the user is away: {project['steps_left']} "
                         f"step{'s' if project['steps_left'] != 1 else ''} left")

    # a note marked wrong is never shown to her again (it used to come along here as "wrong: ...")
    for e in ([e for e in entries(project["id"]) if e["kind"] != "wrong"][-recent:] if recent else []):
        if e["kind"] != "next":
            lines.append(f"   {e['kind']}: {e['text']}")

    if project["next"]:
        lines.append(f"   next: {project['next']}")

    if project.get("plan"):
        from . import plan

        steps = plan._parse(project["plan"])
        if steps and plan.next_step(steps)[0]:
            lines.append("   " + plan.for_prompt(steps))

    return "\n".join(lines)


def _relevance(query, project):
    q = set(re.findall(r"[a-z0-9']{3,}", str(query).lower()))
    text = f"{project['title']} {project['goal']} {project['next']}".lower()
    return len(q & set(re.findall(r"[a-z0-9']{3,}", text)))


def prompt_block(query=""):
    """Active projects for this turn: all of them while they fit, else the
    ones that match what was said plus the most recently touched."""
    if not enabled():
        return ""

    active = projects("active")
    paused = projects("paused")

    if not active and not paused:
        return ""

    limit = safe.whole(getattr(config, "SELF_PROJECTS_IN_PROMPT", 3), 3, lo=0, hi=100)

    if len(active) > limit:
        ranked = sorted(active, key=lambda p: (_relevance(query, p), p["updated"]), reverse=True)
        active = ranked[:limit]

    parts = []

    if active:
        parts.append("Ongoing projects with the user - when you work on one, record it with "
                     "update_project (tried / found / next), and mark it done when it is:\n"
                     + "\n".join(render(p) for p in active))

    if paused:
        parts.append("Paused projects (resume with update_project status active if "
                     f"{config.USER} brings one up): " + "; ".join(f"#{p['id']} {p['title']}" for p in paused[:5]))

    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Games: one project per game, her memory of the playthrough
# ---------------------------------------------------------------------------
GAME_TITLES = {"zork": "Zork playthrough", "starcross": "Starcross playthrough", "vibecity": "Vibe City as mayor",
               "minecraft": "Minecraft world", "realiti": "REALITI visits"}


def game_project(game, goal=""):
    """The id of this game's project, made the first time she plays it.
    An existing one (active, paused or done, not retired) is picked back
    up and made active."""
    title = GAME_TITLES.get(game, f"{game} playthrough")
    pid, _new = start(title, goal)
    return pid


def new_game(game, goal=""):
    """A fresh project for a fresh playthrough. The old one is marked done
    and retired - /projects restore <n> brings it back."""
    title = GAME_TITLES.get(game, f"{game} playthrough")
    old = next((p for p in projects() if p["title"].lower() == title.lower()), None)

    if old:
        set_status(old["id"], "done")
        retire(old["id"])

    return game_project(game, goal)


# A game that can tell a wrong note from a right one registers how for its
# project while its turn runs: {"check": fn(text, now) -> why it's wrong or "",
# "stamp": fn(text) -> the text with where she is in front}. game_note uses it.
_checkers = {}


def set_checker(project_id, checker):
    if checker:
        _checkers[int(project_id)] = checker
    else:
        _checkers.pop(int(project_id), None)


def checker(project_id):
    return _checkers.get(int(project_id)) if project_id is not None else None


HERE_NOTES = 8      # older notes about the place she's in, on top of the recent ones


def _mentions(text, place):
    return bool(re.search(rf"(?<!\w){re.escape(place)}(?!\w)", text, re.IGNORECASE))


def game_block(project_id, recent=15, here="", check=None):
    """What a game turn shows her: the goal, her recent notes, the plan.
    here: where she is (a room's name). Older notes that mention it come
    back too, so a note written forty moves ago is there again when she
    returns to that room, not lost off the end of the list.
    check(text, plan) -> why it's wrong, or "": a note the game shows is
    wrong is marked so and left out for good; a wrong plan is cleared."""
    project = get(project_id)

    if not project:
        return "(no notes yet)"

    lines = [f"{project['title']}" + (f" - goal: {project['goal']}" if project["goal"] else "")]
    notes, dropped = [], 0

    for e in entries(project_id):
        if e["kind"] in ("next", "wrong"):
            continue
        if check and check(e["text"], False):
            mark_wrong(e["id"])
            dropped += 1
            continue
        notes.append(e)

    if check and project["next"] and check(project["next"], True):
        set_next(project_id, "")
        project["next"] = ""
        dropped += 1

    if dropped:
        lines.append(f"   ({dropped} of your notes put a door or stairs where the game shows none - "
                     "taken out; the Ways out line is right)")
    older = notes[:-recent] if len(notes) > recent else []
    about = [e for e in older if here and _mentions(e["text"], here)][-HERE_NOTES:]

    if about:
        lines.append(f"   earlier, about {here}:")
        lines += [f"   {e['kind']}: {e['text']}" for e in about]

    if len(older) > len(about):
        lines.append(f"   ({len(older) - len(about)} older notes - the most recent are below)")

    for e in notes[-recent:]:
        lines.append(f"   {e['kind']}: {e['text']}")

    if not notes:
        lines.append("   (nothing written down yet)")

    if project["next"]:
        lines.append(f"   plan: {project['next']}")

    return "\n".join(lines)
