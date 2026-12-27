"""Projects, as a page: every project, its log, and its background work.

At /projects/ on the live monitor (her menu's Projects). Everything
/projects does in the terminal, with buttons: start one, edit its name,
goal and next step, add to its log, mark a note wrong, pause, finish,
drop and restore. For background work (mind/worker.py): the folder, the
check command, steps to give it, Stop, and how it's going (working now,
steps left, the last check and its output, the git branch).

Its Recipes tab: the steps of jobs that went right (mind/skills.py), to see,
add, edit, forget, restore and delete. They were on the memory page until
2026-12-19; a recipe is about the work, so it's here now.
"""
import json
import os
import secrets
import shutil

from core import logbook

NAME = "projects"
KEY = secrets.token_urlsafe(24)       # this run's; a POST without it is refused
HISTORY_STEPS = 300                    # work steps a project's history sends (all that are kept)
ASKS_SHOWN = 500                       # questions to a bigger model the Asks history sends (all that are kept)


def _entry(e):
    return {"id": e["id"], "at": e["at"][:16].replace("T", " "), "ts": e["at"], "kind": e["kind"], "text": e["text"]}


def _step(s):
    return {"n": s["n"], "at": s["at"][:16].replace("T", " "), "ts": s["at"], "outcome": s["outcome"], "commit": s["commit"],
            "files": s["files"], "added": s["added"], "removed": s["removed"], "said": s["said"],
            "check_ok": s["check_ok"], "check_line": s["check_line"], "review": s["review"],
            "calls": s["calls"], "seconds": s["seconds"], "error": s["error"], "trace": s["trace"],
            "asks": [_ask(a) for a in s["asks"] if isinstance(a, dict)]}


def _lookups_everywhere(n):
    """The web lookups work steps made, every project, newest first (they're kept with the step)."""
    from mind import projects

    out = [_ask(a, pid) for pid, a in projects.lookups(n)]
    return sorted(out, key=lambda a: a["ts"], reverse=True)[:n]


def _ask(a, project=None):
    if a.get("kind") == "lookup":
        # a web lookup a work step made, kept with only what it went on to use (mind/worker.py _lookups)
        return {"kind": "lookup", "tool": a.get("tool", ""), "query": a.get("query", ""), "used": a.get("used", ""),
                "ok": bool(a.get("ok")), "at": str(a.get("at", ""))[:16].replace("T", " "), "ts": str(a.get("at", "")),
                "project": a.get("project", project)}
    return {"provider": _label(a.get("provider")), "model": a.get("model", ""), "seconds": a.get("seconds", 0),
            "why": a.get("why", ""), "question": a.get("question", ""), "code": a.get("code", ""),
            "answer": a.get("answer", ""),
            "ok": bool(a.get("ok")), "at": str(a.get("at", ""))[:16].replace("T", " "), "ts": str(a.get("at", "")),
            "who": a.get("who", ""), "job": a.get("job", ""), "project": a.get("project")}


def _label(provider):
    try:
        from plugins import ask
        return ask.PROVIDERS.get(provider, {}).get("label", provider or "?")
    except Exception:
        return provider or "?"


def _project(p, running):
    from mind import allow
    from mind import plan
    from mind import projects

    home = os.path.expanduser("~")
    folder = p["workspace"] or ""
    steps = projects.steps(p["id"], HISTORY_STEPS)
    return {
        "id": p["id"], "title": p["title"], "goal": p["goal"], "status": p["status"], "next": p["next"],
        "updated": p["updated"][:16].replace("T", " "), "retired": bool(p["retired"]),
        "game": projects.is_game(p["title"]),
        "folder": folder, "folder_shown": folder.replace(home, "~", 1) if folder.startswith(home) else folder,
        "check": p["check_cmd"], "check_ok": p["check_ok"], "last_check": p["last_check"],
        "role": p["role"], "steps_left": p["steps_left"], "stuck": p["stuck"], "branch": p["branch"],
        "working": p["status"] == "active" and bool(folder) and p["steps_left"] > 0,
        "running": running == p["id"],
        "n_log": len(projects.entries(p["id"])),
        "plan": plan._parse(p.get("plan")),
        "allow": allow.rules(p),
        "recipe": _draft(p),
        "ongoing": bool(p["ongoing"]), "play": bool(p["play"]), "next_by": p["next_by"],
        "n_steps": len(steps),
        "collect": _collect(p, steps),
    }


def _collect(p, steps):
    """The Collect examples button (training/fixes.py): what there is to collect, how it's going; or None."""
    if not p["workspace"] or not steps:
        return None
    try:
        from training import fixes

        return fixes.summary(p, steps)
    except Exception as e:
        logbook.warn("projects", "the examples to collect couldn't be counted: %s", e)
        return None


def history(project_id=None):
    """The Logs tab's record of one project (its work steps and every log entry), or with
    no project, every question sent to a bigger model. Asked for when it's shown, not
    sent with every refresh of the list."""
    if project_id in (None, "", "asks"):
        try:
            from plugins import ask
            asks = ask.recent(ASKS_SHOWN)
        except Exception:
            asks = []
        try:
            found = _lookups_everywhere(ASKS_SHOWN)
        except Exception:
            found = []
        both = [_ask(a) for a in reversed(asks)] + found
        return {"asks": sorted(both, key=lambda a: a["ts"], reverse=True)}
    from mind import projects

    p = projects.get(project_id)
    if not p:
        return None
    return {"id": p["id"], "steps": [_step(s) for s in projects.steps(p["id"], HISTORY_STEPS)],
            "log": [_entry(e) for e in projects.entries(p["id"])]}


def _draft(p):
    """A recipe drafted from it when it was done (mind/learn.py), or None."""
    try:
        draft = json.loads(p.get("recipe") or "null")
    except ValueError:
        return None
    return draft if isinstance(draft, dict) and draft.get("steps") else None


def listing():
    from mind import projects, worker, workspace

    running = worker.running()
    order = {"active": 0, "paused": 1, "done": 2}
    rows = sorted(projects.projects(), key=lambda p: p["updated"], reverse=True)
    rows.sort(key=lambda p: order.get(p["status"], 3))
    ok, why = workspace.sandbox_ok()
    return {
        "enabled": projects.enabled(),
        "projects": [_project(p, running) for p in rows],
        "dropped": [_project(p, running) for p in projects.projects(retired=True)],
        "box": {"ok": ok, "why": why},
        "git": bool(shutil.which("git")),
        "steps": worker.default_steps(),
        "recipes": _recipes(),
        "jobs": _jobs(),
    }


def _jobs():
    try:
        from plugins import cron
        return cron.page_list()
    except Exception as e:
        return {"on": False, "jobs": [], "skipped": [], "broken": str(e), "dirs": []}


def _recipes():
    from mind import skills

    return skills.page_list()


MAX_DIRS = 400


def folders(path):
    """The folder picker: the folders in path (under ~, not hidden), its
    parent, and whether it can be a project's workspace and why not."""
    from mind import workspace
    from tools import files

    home = workspace.HOME
    try:
        full = files.resolve(path or "~")
    except files.Refused as e:
        full, refused = home, str(e)
    else:
        refused = ""
    while not os.path.isdir(full) and full != home:
        full = os.path.dirname(full)          # gone or a file: the nearest folder above it
    try:
        names = sorted((n for n in os.listdir(full) if not n.startswith(".")
                        and os.path.isdir(os.path.join(full, n))), key=str.lower)
    except OSError as e:
        names, refused = [], refused or e.strerror
    try:
        workspace.check(full)
        why = ""
    except workspace.Refused as e:
        why = str(e)
    shown = "~" if full == home else "~/" + os.path.relpath(full, home)
    parent = None if full == home else ("~" if os.path.dirname(full) == home else
                                        "~/" + os.path.relpath(os.path.dirname(full), home))
    return {"path": shown, "parent": parent, "dirs": names[:MAX_DIRS], "more": max(0, len(names) - MAX_DIRS),
            "usable": not why, "why": why, "refused": refused}


def _act(data):
    """(ok, message) for one action from the page."""
    from mind import projects, worker, workspace

    action = data.get("action")
    text = lambda k: " ".join(str(data.get(k) or "").split())      # noqa: E731

    if action == "dirs":
        return True, folders(data.get("path"))

    if action == "history":                            # the Logs tab
        h = history(data.get("id"))
        return (True, h) if h is not None else (False, "no such project")

    if action == "job_cancel":                         # the Jobs tab
        from plugins import cron
        try:
            return True, cron.page_cancel(data.get("name"))
        except ValueError as e:
            return False, str(e)

    if str(action or "").startswith("rc_"):          # the Recipes tab
        from mind import skills
        try:
            return True, skills.page_apply(action, data)
        except ValueError as e:
            return False, str(e)

    if action == "new":
        title = text("title")
        if len(title) < 4:
            return False, "give it a name, a few words"
        pid, new = projects.start(title, text("goal"))
        if text("folder"):
            try:
                projects.set_work(pid, workspace=workspace.make(text("folder")), branch="", check_ok=None, last_check="")
            except (workspace.Refused, OSError) as e:
                return True, f"Project #{pid} {'started' if new else 'is active again'}; folder not set: {e}"
        if text("check"):
            projects.set_work(pid, check_cmd=text("check"), check_ok=None)
        if text("role"):
            projects.set_work(pid, role=text("role"))
        return True, f"Project #{pid} {'started' if new else 'is active again'}"

    if action in ("wrong", "right"):
        try:
            entry = int(data.get("entry"))
        except (TypeError, ValueError):
            return False, "no such note"
        ok = projects.mark_wrong(entry) if action == "wrong" else projects.right(entry)
        return ok, ("marked wrong: it won't be shown on a turn again" if action == "wrong" else "back in the log") \
            if ok else "no such note"

    try:
        pid = int(data.get("id"))
    except (TypeError, ValueError):
        return False, "no such project"
    p = projects.get(pid)
    if not p:
        return False, "no such project"

    if action == "edit":
        why = projects.edit(pid, title=data.get("title"), goal=data.get("goal"), next_step=data.get("next"))
        if not why and "role" in data:
            projects.set_work(pid, role=data.get("role") or "")
        return not why, why or "saved"
    if action == "note":
        kind = data.get("kind")
        if kind not in ("tried", "found", "decided", "note", "next"):
            return False, "unknown kind of note"
        if not text("text"):
            return False, "nothing to add"
        projects.log(pid, kind, text("text"))
        if kind == "next":
            projects.set_next(pid, text("text"), by="you")
        return True, "added"
    if action == "unplan":
        projects.set_next(pid, "")
        return True, "next step cleared"
    if action == "allow_save":                         # what the chat may do there without asking
        from mind import allow

        p = projects.get(pid)
        if not p or not p["workspace"]:
            return False, "it has no folder"
        lines = [line for line in str(data.get("commands") or "").splitlines() if line.strip()]
        try:
            now = allow.save(pid, writes=bool(data.get("writes")), commands=lines)
        except ValueError as e:
            return False, str(e)
        return True, "allowed: " + allow.describe({"allow": json.dumps(now)})
    if action in ("plan_tick", "plan_clear"):         # its checklist (mind/plan.py)
        from mind import plan

        if action == "plan_clear":
            projects.set_work(pid, plan="")
            return True, "plan cleared: a new one gets written"
        try:
            n = int(data.get("n"))
            steps = plan.get(pid)
            done = not steps[n - 1]["done"] if 1 <= n <= len(steps) else None
        except (TypeError, ValueError, IndexError):
            done = None
        if done is None:
            return False, "no such step"
        plan.update(pid, done=[n] if done else None, undone=None if done else [n])
        return True, f"step {n} {'ticked off' if done else 'not done after all'}"
    if action in ("recipe_save", "recipe_dismiss"):        # the recipe drafted from it (mind/learn.py)
        from mind import learn

        return learn.save_draft(pid) if action == "recipe_save" else learn.dismiss_draft(pid)
    if action == "keep_open":                          # the agent's done finishes a piece, not the project
        on = bool(data.get("on"))
        projects.set_work(pid, ongoing=int(on))
        return True, "kept open: a done from the agent finishes a piece of work" if on else "not kept open any more"
    if action == "free_play":                          # its own time and its own plans: no chores or review
        on = bool(data.get("on"))
        projects.set_play(pid, on)
        return True, "free play: it does what it likes in there" if on else "a normal project again, with the plan it had"
    if action == "status":
        status = data.get("status")
        if not projects.set_status(pid, status):
            return False, "unknown status"
        if status != "active":
            projects.set_work(pid, steps_left=0)
        if status == "done":
            from core import lmstudio
            from mind import learn

            learn.draft_soon(pid, lmstudio.model)          # a recipe from it, if its check passes
        return True, {"active": "active again", "paused": "paused", "done": "marked done"}[status]
    if action == "drop":
        projects.set_work(pid, steps_left=0)
        return projects.retire(pid), "dropped (restore brings it back)"
    if action == "restore":
        return projects.restore(pid), "restored"
    if action == "delete":
        return (True, "deleted for good") if projects.delete(pid) else (False, "drop it first")
    if action == "folder":
        if not text("folder"):
            projects.set_work(pid, workspace="", branch="", steps_left=0, check_ok=None)
            return True, "no folder now"
        try:
            folder = workspace.make(text("folder"))
        except (workspace.Refused, OSError) as e:
            return False, f"not set: {e}"
        projects.set_work(pid, workspace=folder, branch="", check_ok=None, last_check="")
        return True, f"works in {folder}"
    if action == "check":
        projects.set_work(pid, check_cmd=text("check"), check_ok=None, last_check="")
        return True, "check saved" if text("check") else "no check now"
    if action == "work":
        said = worker.begin(pid, data.get("steps") or None)
        p = projects.get(pid)
        return p["steps_left"] > 0, said
    if action in ("collect", "collect_stop"):         # its fixes, as training examples
        from training import fixes
        return fixes.start(pid) if action == "collect" else fixes.stop()
    if action == "stop":
        projects.set_work(pid, steps_left=0)
        return True, "background work stopped" + (" (the step running now finishes first)"
                                                 if worker.running() == pid else "")
    return False, "unknown action"


def handle(method, sub, body):
    sub = sub or "/"
    if method == "GET" and sub == "/":
        return 200, "text/html; charset=utf-8", PAGE.replace("__KEY__", KEY)
    if method == "GET" and sub == "/api":
        return 200, "application/json", json.dumps(listing())
    if method == "POST" and sub == "/api":
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict) or not secrets.compare_digest(str(data.get("key", "")), KEY):
            return 403, "application/json", json.dumps({"ok": False, "message": "this page is out of date - reload it"})
        ok, message = _act(data)
        if isinstance(message, dict):             # the folder picker's listing
            return 200, "application/json", json.dumps(dict(message, ok=bool(ok)))
        return 200, "application/json", json.dumps({"ok": bool(ok), "message": message})
    return 404, "text/plain; charset=utf-8", "not found"


def register():
    from web import livefeed

    livefeed.add_page(NAME, "projects", lambda method, sub, body: handle(method, sub, body))


def url():
    from web import livefeed

    return f"{livefeed.url()}/{NAME}/"


def _web_page(name):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), encoding="utf-8") as f:
        return f.read()


PAGE = _web_page("projects.html")
