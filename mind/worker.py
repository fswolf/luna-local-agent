"""Projects worked on in the background, a small step at a time.

A project with a folder (its workspace, mind/workspace.py) can be given a
number of work steps: /projects work <n> [steps], or the work_on_project
tool when you ask for it. While you're away (nothing typed or said for
self.work_idle_seconds) the worker takes one step at a time:

    1. A fresh, short prompt: the goal, the folder, the check command and
       its last result, the project's recent log and planned next step,
       the files there and what has changed so far. No chat history: a
       small model works as well on step 40 as on step 1.
    2. One turn (assistant.respond_to_job) with the file tools, search,
       run_command and update_project, up to self.work_rounds tool rounds.
       Inside the folder nothing asks (mind/workspace.py); commands run
       boxed in to it.
    3. The check command (tests, a build, a syntax check) runs.
    4. Passed: the step is committed to git. Failed after passing before:
       what the step changed is taken back (mind/changes.py: what you or a
       chat turn changed meanwhile stays), and the log says why. A step that
       changes no file and finishes no step of the plan counts as stuck
       too, whatever it wrote in its notes.
    5. It stops, and says so on screen and in the hello when you're back,
       when the goal is met (marked done with the check passing), after
       self.work_stuck stuck steps in a row, or when its steps run out.

Git: a folder that is already a git repository gets a branch of its own,
work/project-<n>, and uncommitted changes there are committed on that
branch first ("before project #n"); your own branch isn't touched. A
folder that isn't one becomes one. Without git, steps still run and
are checked, but nothing is committed or undone.

You talking or typing cuts the running step off (core/assistant.py);
the work picks up after you've been quiet again.
"""
import json
import os
import re
import shutil
import threading
import time
from datetime import datetime

import config
from core import logbook
from core import safe

from . import changes
from . import coding
from . import learn
from . import plan
from . import projects
from . import workspace

POLL = 15                  # seconds between looks for work to do
TREE_MAX = 60              # entries of the file list in the prompt
LOG_RECENT = 8             # log entries in the prompt
PLAY_RECENT = 12           # ...and of its own, in free play: about four visits

WORK_TOOLS = ["list_files", "search_files", "read_file", "write_file", "edit_file", "run_command",
              "update_project", "project_notes", "update_plan", "code_outline", "find_definition",
              "find_references", "check_code", "try_page", "web_search", "read_page", "get_datetime", "calculate",
              "ask_bigger_model"]

_state = {"model": None, "thread": None, "stop": threading.Event(), "step_end": None, "free_step": None,
          "running": None, "lock": threading.Lock()}
# one step at a time, whoever asks: the loop here, or free time's single steps (one_step)
_step_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def default_steps():
    return safe.whole(getattr(config, "SELF_WORK_STEPS", 20), 20, lo=1, hi=1000)


def _rounds():
    return safe.whole(getattr(config, "SELF_WORK_ROUNDS", 15), 15, lo=1, hi=200)


def _idle_needed():
    return safe.seconds(getattr(config, "SELF_WORK_IDLE_SECONDS", 120), 120, lo=0)


def _stuck_limit():
    return safe.whole(getattr(config, "SELF_WORK_STUCK", 3), 3, lo=1, hi=100)


def _check_timeout():
    return safe.seconds(getattr(config, "SELF_WORK_CHECK_TIMEOUT", 300), 300, lo=1)


def _step_seconds():
    return safe.seconds(getattr(config, "SELF_WORK_STEP_MINUTES", 15), 15, lo=1) * 60


# ---------------------------------------------------------------------------
# Starting and reporting
# ---------------------------------------------------------------------------
def begin(project_id, steps=None):
    """Give a project work steps. Returns the line to show."""
    p = projects.get(project_id)

    if not p or p["retired"]:
        return f"No project {project_id}."

    if not p["workspace"]:
        return (f"Project #{p['id']} has no folder to work in yet: /projects folder {p['id']} <path> "
                "(or the folder argument).")

    try:
        workspace.make(p["workspace"])
    except (workspace.Refused, OSError) as e:
        return f"Project #{p['id']}'s folder can't be worked in: {e}."

    try:
        n = int(steps) if steps not in (None, "") else default_steps()
    except (TypeError, ValueError):
        n = default_steps()
    n = max(1, min(n, 1000))

    projects.set_status(p["id"], "active")
    projects.set_work(p["id"], steps_left=n, stuck=0)
    _ensure_thread()

    notes = []
    missing = workspace.check_missing(p["check_cmd"])
    if missing:
        notes.append(f"its check can't run: {missing}")
    if not p["check_cmd"]:
        notes.append(f"no check command, so a step that breaks it isn't caught or undone "
                     f"(/projects check {p['id']} <command>)")
    ok, why = workspace.sandbox_ok()
    if not ok:
        notes.append(f"commands there will ask, since {why}")
    if not shutil.which("git"):
        notes.append("git isn't installed, so steps aren't committed or undone")
    if not _state["model"]:
        notes.append("the worker starts with the app")

    idle = _idle_needed()
    when = f"once nothing has been said or typed for {idle / 60:g} min" if idle else "now"
    return (f"Project #{p['id']} {p['title']}: up to {n} work steps, {when}."
            + "".join(f"\n  Note: {x}." for x in notes))


def stop_all():
    """Every project's background work stopped (its steps set to 0)."""
    for p in projects.working():
        projects.set_work(p["id"], steps_left=0)


def _report(p, text):
    """On screen now, and in the hello when you're back (life/away.py)."""
    line = f"Project #{p['id']} {p['title']}: {text}"
    logbook.info("worker", "%s", line)

    try:
        import ui
        ui.add_message("system", line)
    except Exception:
        pass

    try:
        from life import away
        away.note("project", line)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Git, inside the workspace (boxed in like the commands: a hook or a config
# line written there runs in the box too)
# ---------------------------------------------------------------------------
def _git(ws, *commands, timeout=60, limit=4000):
    """(ok, output) for `git <command>` in the workspace, each command in
    turn, stopping at the first that fails. Hooks are off and the author
    is set on every one: the box has no ~/.gitconfig."""
    name = re.sub(r"[^\w .-]", "", str(getattr(config, "AGENT_NAME", "agent"))) or "agent"
    prefix = ("git -c core.hooksPath=/dev/null -c commit.gpgsign=false -c core.fsmonitor=false "
              f"-c user.name='{name}' -c user.email=agent@localhost ")
    line = " && ".join(prefix + c for c in commands)
    code, out, _status = workspace.run(line, ws, timeout=timeout, limit=limit)
    return code == 0, out


def _branch(p):
    return p["branch"] or f"work/project-{p['id']}"


def _git_ready(p, ws):
    """Put the workspace on the project's branch. ('' , branch) when it's
    ready, (why not, '') when the work should stop, ('', '') without git."""
    if not shutil.which("git"):
        return "", ""

    branch = _branch(p)
    ok, top = _git(ws, "rev-parse --show-toplevel")
    top = top.strip()

    if not ok or os.path.realpath(top or "/") != os.path.realpath(ws):
        # not a repository of its own (or only a folder inside a bigger one): make it one
        ok, out = _git(ws, "init -q", f"checkout -q -b {branch}")
        if not ok:
            return f"git init failed: {out.strip()[-200:]}", ""
        _git(ws, "add -A", f"commit -q --allow-empty --no-verify -m 'before project #{p['id']}'")
        projects.set_work(p["id"], branch=branch)
        return "", branch

    ok, now = _git(ws, "rev-parse --abbrev-ref HEAD")
    now = now.strip()

    if now == branch:
        _ok, dirty = _git(ws, "status --porcelain")
        if dirty.strip():   # changed between steps (by you, most likely): kept, so an undo can't lose it
            _git(ws, "add -A", f"commit -q --no-verify -m 'changes between steps of project #{p['id']}'")
        projects.set_work(p["id"], branch=branch)
        return "", branch

    _ok, dirty = _git(ws, "status --porcelain")
    _ok, exists = _git(ws, f"rev-parse --verify --quiet refs/heads/{branch}")

    if exists.strip():
        if dirty.strip():
            return (f"the folder is on branch {now} with uncommitted changes; the work is on {branch}. "
                    f"Commit or stash them, then /projects work {p['id']}"), ""
        ok, out = _git(ws, f"checkout -q {branch}")
        if not ok:
            return f"couldn't switch to {branch}: {out.strip()[-200:]}", ""
    else:
        ok, out = _git(ws, f"checkout -q -b {branch}")
        if not ok:
            return f"couldn't make branch {branch}: {out.strip()[-200:]}", ""
        if dirty.strip():
            was = re.sub(r"[^\w./-]", "", now)
            _git(ws, "add -A", f"commit -q --no-verify -m 'before project #{p['id']} (uncommitted on {was})'")

    projects.set_work(p["id"], branch=branch)
    return "", branch


def _git_guard(ws):
    """What's in .git that git runs later (its config and hooks): kept
    before a step so a step can't leave anything there."""
    keep = {}
    root = os.path.join(ws, ".git")
    for rel in ["config"] + [os.path.join("hooks", n) for n in _list(os.path.join(root, "hooks"))]:
        try:
            with open(os.path.join(root, rel), "rb") as f:
                keep[rel] = f.read()
        except OSError:
            pass
    return keep


def _list(folder):
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


def _git_restore(ws, keep):
    """Put .git's config and hooks back as they were; True if anything had changed."""
    root = os.path.join(ws, ".git")
    if not os.path.isdir(root):
        return False
    changed = False
    now = _git_guard(ws)
    for rel in set(now) | set(keep):
        if now.get(rel) == keep.get(rel):
            continue
        changed = True
        full = os.path.join(root, rel)
        try:
            if rel in keep:
                with open(full, "wb") as f:
                    f.write(keep[rel])
            else:
                os.remove(full)
        except OSError as e:
            logbook.warn("worker", "couldn't restore .git/%s: %s", rel, e)
    return changed


# ---------------------------------------------------------------------------
# One step
# ---------------------------------------------------------------------------
def _check(p, ws):
    """(passed: True/False/None without a check, the end of its output)."""
    if not p["check_cmd"]:
        return None, ""

    code, out, status = workspace.run_check(p["check_cmd"], ws, timeout=_check_timeout(), limit=3000)
    return code == 0, f"({status})\n{out}".strip()


def _tree(ws):
    """The files in the workspace, two levels down, for the prompt."""
    lines = []
    for root, dirs, names in os.walk(ws):
        depth = os.path.relpath(root, ws).count(os.sep) + (0 if root == ws else 1)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in
                         ("node_modules", "__pycache__", "venv", ".venv", "dist", "build"))
        if depth >= 2:
            dirs[:] = []
        rel = "" if root == ws else os.path.relpath(root, ws) + "/"
        for d in dirs:
            lines.append(f"  {rel}{d}/")
        for n in sorted(names):
            if not n.startswith("."):
                try:
                    size = os.path.getsize(os.path.join(root, n))
                except OSError:
                    size = 0
                lines.append(f"  {rel}{n} ({size} bytes)")
        if len(lines) > TREE_MAX:
            break
    if not lines:
        return "  (empty)"
    more = "\n  ... and more" if len(lines) > TREE_MAX else ""
    return "\n".join(sorted(lines)[:TREE_MAX]) + more


def _show(ws):
    return ws.replace(os.path.expanduser("~"), "~", 1)


def _seeing_line():
    """What a step is told about looking at its work: with try_page, only what it returned counts."""
    from tools import page

    if page.ready()[0]:
        return ("You can't see the screen. try_page is the only way you can open a page or play a game: "
                "never write that you looked at, played or visually checked something unless try_page "
                "showed it this step.")
    return ("You can't open a browser, see the screen or play anything. Never write that you looked at, "
            "played or visually checked something: the check command is how the work is tested.")


def _page_line(p, ws):
    """What a step is told about testing pages in a real browser ('' without one)."""
    from tools import page

    if not page.ready()[0]:
        return ""
    line = (" For a web page or game, test what you changed in a real browser with try_page: do steps "
            "(hold a key, click), read values before and after, and look at the screenshots. Files that "
            "pass a syntax check can still not work.")
    if p["check_cmd"] and os.path.isfile(os.path.join(ws, page.PAGES_FILE)):
        line += (f" The page tests in {page.PAGES_FILE} also run in a real browser as part of the check, after "
                 "the check command: running the command yourself doesn't run them, so a check that fails on "
                 "them can still pass when you run it. Use try_page with a test's page, steps and expect to "
                 f"run one yourself. {page.PAGES_FILE} is a list: "
                 '[{"page": "game.html", "steps": ["hold ArrowRight 1000"], "expect": ["player.x > 60"]}].')
    elif p["check_cmd"]:
        line += (f" You can add page tests to {page.PAGES_FILE} and they run with the check, e.g. "
                 '[{"page": "game.html", "steps": ["hold ArrowRight 1000"], "expect": ["player.x > 60"]}].')
    return line


def _picked_line(reason):
    """Why it chose this in its free time, in its own words: said, never what to make of it."""
    from mind import freetime

    return f"You picked this yourself just now, in your free time; nobody asked for it. {freetime.own_words(reason)}"


def prompt(p, ws, changes="", run=True, reason=""):
    """The whole of what a work step is told. Plain words: it has to work
    on whatever model is loaded. run: one of a run of steps you gave it, not
    a single one in its free time; reason: why it picked that one."""
    if p.get("play"):
        return play_prompt(p, ws, reason)
    check = p["check_cmd"]
    if check:
        state = {1: "it passed last time", 0: "it FAILED last time"}.get(p["check_ok"], "it hasn't run yet")
        command = workspace.check_command(check)
        what = (" (it loads every page, runs its scripts and plays it for a few seconds with keys and "
                "clicks, and reports every error with its file and line)") if command != check else ""
        check_line = (f"Check command: {command}{what} ({state}). Run it yourself with run_command to see "
                      "what fails. It also runs after your step. If it passed before your step and fails "
                      "after it because of your changes, your step is undone. A test you add that fails "
                      "because the code has the bug it tests for is kept (the tests that were there still "
                      "have to pass): fix the code next, don't loosen the test.")
    else:
        check_line = "There is no check command, so test your change yourself if you can."
    check_line += _page_line(p, ws)

    log = [e for e in projects.entries(p["id"]) if e["kind"] not in ("wrong", "next")][-LOG_RECENT:]
    lines = [
        "You are working on a project by yourself while the user is away. Nobody is watching "
        "and the user won't answer questions, so don't ask them any.",
        f"Work steps left after this one: {max(0, p['steps_left'] - 1)}.",
        "",
        f"Project #{p['id']}: {p['title']}",
        f"Goal: {p['goal'] or p['title']}",
    ]
    if reason:
        lines += [_picked_line(reason)]
    if p.get("role"):
        lines += [f"Your role on this project: {p['role']}",
                  "Work, decide and write your notes the way that role would. You're still yourself."]
    lines += [
        f"Folder: {_show(ws)} (the file tools and run_command work here without asking; a relative path "
        "like tests/pages.json means this folder. Nothing outside it can be read or changed while you "
        "work alone: that's refused, with nobody to ask)",
        check_line,
    ]
    if p["check_ok"] == 0 and p["last_check"]:
        lines += ["", "Last check output (the end of it):", p["last_check"][-1200:]]
    if p.get("undone"):
        why, _, change = p["undone"].partition("\n")
        lines += ["", f"The last step was undone: the check passed before it and failed after it ({why}). "
                      "Its change is gone from the files. This is what it was, so you can see what broke the check "
                      "and do it differently (don't put it back as it was):", change or "(no diff kept)"]
    if run:
        lines += _no_change_line(p)
    lines += _help_lines(p)
    from . import coding

    lines += [""] + coding.notes_lines(ws)
    lines += ["", "Notes so far, oldest first:"]
    lines += [f"  {e['kind']}: {e['text']}" for e in log] or ["  (none yet: this is the first step)"]
    # a next step the user or the harness set comes before the agent's own plan: on 2026-12-23
    # its old plan (test the jumps) kept winning over the user's "fix movement first"
    first = p["next"] if p["next"] and p.get("next_by") in projects.NEXT_BY else ""
    if first:
        who = "the user set it" if p["next_by"] == "you" else "the check or a review found it"
        lines += ["", f"Do this first ({who}, and it comes before your plan): {first}"]
    elif p["next"]:
        lines += ["", f"Planned next step: {p['next']}"]
    steps = plan.get(p["id"])
    if steps and first:
        lines += ["", "The project's " + plan.for_prompt(steps),
                  "Your plan comes after the step above. If that step changes what's needed, rewrite the plan "
                  "with update_plan (steps); tick a plan step off with update_plan (done) when it's finished."]
    elif steps:
        lines += ["", "The project's " + plan.for_prompt(steps),
                  "Work on the next unfinished step. Tick it off with update_plan (done) when it's finished; "
                  "rewrite the steps with update_plan if they turn out wrong."]
    else:
        lines += ["", "There's no plan yet. If the goal needs more than a couple of steps, write them first "
                      "with update_plan (steps), short and in order, then start"
                  + (" with the step above." if first else " on step 1.")]
    lines += ["", "Files in the folder:", _tree(ws)]
    if changes:
        lines += ["", "Changed since the work started:", changes]
    lines += [
        "",
        _seeing_line(),
        "",
        f"Do ONE small step toward the goal, then stop. You have {_rounds()} rounds of tool calls for it:",
        "1. Look before you change anything: search_files, list_files, read_file. Don't guess "
        "what a file says.",
        "2. Change files with edit_file for small changes and write_file for new files. Keep what "
        "already works. Don't rewrite or replace a working file unless the goal needs it.",
        "3. If you can, run the check or a quick test with run_command.",
        f"4. Last, call update_project for project {p['id']} with tried (what you changed and "
        "what happened), found (anything you learned) and next (the next small step). "
        + ("If the thing you are working on now is finished and the check passes, also give status done. "
           "This project stays open: next time you start the next thing. " if p.get("ongoing") else
           "If the whole goal is met and the check passes, also give status done. ")
        + "Only say done when you have checked every part of it against the files themselves, "
        "not from memory or notes.",
        "Then reply with one short line saying what you did.",
    ]
    return "\n".join(lines)


def play_prompt(p, ws, reason=""):
    """What a free play step is told: it's its own time. With the work prompt, 14 turns of
    "work on something you feel like" went into one script, 6 of them on what the review
    said about it (2026-12-26). No ideas in it: a small model copies an example. What it
    planned, found and wanted to do next is there, as its own to go by or not: without that
    nothing it made could be bigger than one sitting (2026-12-27)."""
    did = projects.play_notes(p, PLAY_RECENT)
    steps = plan.get(p["id"])
    # From the app, said so: it reaches her as the message, after the notes' "The message:", and a
    # 9B took it, and everything unsigned in it, as the user's (2026-12-31: "the scripts he's built",
    # all of them hers; the notes nudge read as "the user is reminding me")
    user = getattr(config, "USER_NAME", "") or "the user"
    lines = [f"(This is from the app, not from {user}. {user[:1].upper() + user[1:]} isn't here.)",
             "This is your free time. Nobody is waiting on anything, and what you do with it is up to you.", "",
             f"This folder is yours: {_show(ws)}. You can write and run whatever you like in it. "
             "Nothing outside it can be read or changed."]
    if p.get("role"):
        lines += ["", f"Who you are here: {p['role']}"]
    if p["check_cmd"]:
        lines += ["", f"After you, the check runs here: {p['check_cmd']}. If it passed before and fails because of what "
                      "you changed, your change is taken back."]
    if p["next"] and p["next_by"] == "you":
        lines += ["", f"The user left you a note: {p['next']}"]
    if did:
        lines += ["", "Your own notes from before, oldest first:"] + [f"  {e['kind']}: {e['text']}" for e in did]
    if p.get("undone"):
        why, _, change = p["undone"].partition("\n")
        lines += ["", f"What you changed last time was taken back, because the check failed with it ({why}). It was:",
                  change or "(no diff kept)"]
    if steps:
        lines += ["", "The " + plan.for_prompt(steps), "You wrote it. Go on with it, change it, or leave it."]
    if p["next"] and not p["next_by"]:
        lines += ["", f"What you wanted to do next: {p['next']}"]
    lines += ["", "What's in the folder. You made all of it, in your earlier free time:", _tree(ws), ""]
    if reason:
        # after the folder: it wanted a car eight times running, was never told so, and
        # went back to the one script that was there (2026-12-27)
        lines += [_picked_line(reason), ""]
    return "\n".join(lines + [
        "Make something new, go back to something old, look something up, or leave it for today. "
        "It doesn't have to be useful or finished.", "", _seeing_line(), "",
        f"You have {_rounds()} rounds of tool calls. Before you stop, use update_project (project {p['id']}, tried) "
        "to leave yourself a line about what you did. For something bigger than one sitting, update_plan keeps your steps "
        "and update_project next says where to pick it up; both are here next time, and status done puts them away."])


def _no_change_line(p):
    """The last step only looked and wrote notes: said to the next one, with what that leads to."""
    last = projects.steps(p["id"], 1) if p["stuck"] else []
    if not last or last[0].get("files") or last[0].get("outcome") not in ("kept", "nothing"):
        return []
    return ["", f"The last step changed no files. Looking and writing notes don't count as getting further: after "
                f"{_stuck_limit()} steps in a row that get nowhere the work stops, and this project is at {p['stuck']}. "
                "Make the change the notes point to. If you've checked and nothing is left to change, give status done."]


def _can_search():
    """Is web_search offered to a work step: working, switched on, in WORK_TOOLS."""
    import tools

    entry = tools._REGISTRY.get("web_search")
    try:
        return bool(entry and "web_search" in WORK_TOOLS and entry["available"]() and tools.enabled("web_search"))
    except Exception:
        return False


def _help_lines(p, quiet=False):
    """Help from outside, offered side by side: look it up on the web, or ask a bigger model
    (plugins/ask.py, /ask auto on), whichever is there. Offered, never ordered: it's the
    model's call. At the stuck limit's last step, said plainly (see _give_last_chance)."""
    stuck = bool(p["stuck"] or p["check_ok"] == 0)
    try:
        from plugins import ask
        why = ask.why_not_for_work()
        per_step = ask.PER_WORK_STEP
    except Exception as e:
        why, per_step = f"the ask plugin can't be reached ({e})", 0
    search = _can_search()
    if stuck and not quiet:
        # said every stuck step, either way: "it didn't reach out" has an answer in the log
        offered = [w for w, on in (("a web search", search), ("a bigger model", not why)) if on]
        logbook.info("worker", "project #%s is stuck: offered %s%s", p["id"], " or ".join(offered) or "nothing",
                     "" if not why else f" (no bigger model: {why})")
    ways = []
    if search:
        ways.append("look it up: web_search for the symptom or the error in a few words, then read_page on the "
                    "most promising result")
    if not why:
        ways.append(f"ask a bigger model: ask_bigger_model with why (what you're stuck on and what you tried), "
                    f"a clear question, and code with the file and lines it should see (assets/js/game.js:380-430: "
                    f"the real lines are attached, so don't paste code); up to {per_step} questions a step, and it "
                    f"remembers the earlier ones")
    if not ways:
        return []
    either = "; or ".join(ways)
    if p["id"] in _last_chance:
        return ["", f"The last {p['stuck']} steps got nowhere and none of them looked for help. This is the "
                "last step before the work stops: get help from outside before changing more code. "
                + either[0].upper() + either[1:] + ". Then use what you learn."]
    if stuck:
        return ["", "The last step got nowhere. If you can't see why after looking, get help from outside: "
                + either + ". Check what you find against the files before you change anything."]
    return ["", "Stuck after trying? You can " + either + "."]


_last_chance = set()        # project ids given one more step at the stuck limit to look for help


def _give_last_chance(p):
    """At the stuck limit: if none of the stuck steps searched or asked and help is there,
    one more step before stopping (once per stuck run), out of the steps you gave it: never
    past them. True when it was given."""
    if (p["id"] in _last_chance or (p["steps_left"] or 0) <= 0 or _reached_out(p)
            or not _help_lines(dict(p, stuck=0, check_ok=1), quiet=True)):
        return False
    _last_chance.add(p["id"])
    projects.log(p["id"], "found", f"{p['stuck']} steps got nowhere and none looked for help: "
                 "one more step, told to search or ask first")
    logbook.info("worker", "project #%s: one more step to look for help before stopping", p["id"])
    return True


def _reached_out(p):
    """Did any of the recent stuck steps search, read a page or ask a bigger model, and get
    something back? A search refused by a popup, or an ask that was switched off, isn't help."""
    outside = set(LOOKUP_TOOLS) | {"ask_bigger_model"}
    for s in projects.steps(p["id"], limit=max(1, int(p["stuck"] or 0))):
        for rnd in s.get("trace") or []:
            if any(c.get("name") in outside and _got_back(c.get("name"), c.get("result")) for c in rnd.get("calls", [])):
                return True
    return False


# how a lookup or an ask that got nothing starts (tools/web.py, plugins/ask.py)
_NOTHING = ("No results", "Error", "The user didn't", "Couldn't", "Refused", "Asking a bigger model on your own is switched",
            "That's all", "Only ask on your own", "Only the user's", "No bigger model", "Not sent")


def _got_back(name, result):
    return bool(str(result or "").strip()) and not str(result).startswith(_NOTHING)


def _respond(text, p, ws):
    """The step's turn. Returns (answer, outcome)."""
    from core import assistant

    outcome, calls = {}, []
    answer = assistant.respond_to_job(
        text, _state["model"] or "", job=f"project #{p['id']}", tools_allowed=WORK_TOOLS,
        speak=False, max_rounds=_rounds(), project_id=p["id"], time_limit=_step_seconds(),
        workspace=ws, outcome=outcome, exchanges=calls,
        outside=False)                       # the step prompt is the project's own: notes, goal, its check
    outcome["calls"] = len(calls)
    outcome["lookups"] = _lookups(calls, outcome.get("trace") or [])
    return answer, outcome


LOOKUP_TOOLS = ("web_search", "read_page", "research")
USED_MAX = 2000          # characters kept of what a lookup gave that the step went on to use


def _flat(text):
    return " ".join(str(text or "").split()).lower()


def _shared(line, later, run=30):
    """Does later hold the line, or a stretch of it at least run characters long (copied code is
    usually part of a line: "call requestAnimationFrame(loop) to start" -> requestAnimationFrame(loop))?"""
    if line in later:
        return True
    return len(line) > run and any(line[i:i + run] in later for i in range(0, len(line) - run + 1, 4))


def _lookups(calls, trace):
    """Each web lookup a step made, kept with only what it used: the lines of the result
    that turn up again in the code it wrote after it (edit_file, write_file) or in its
    thinking, one line either side for context. Nothing matched: just the query, since
    an idea borrowed and rewritten can't be traced. [{kind: "lookup", ...}]"""
    out = []
    # the round each call was made in, from the trace (same calls, same order), so only the
    # thinking that came after a lookup counts: the query itself shouldn't match its own results
    rounds = [k for k, r in enumerate(trace) for _c in r.get("calls", [])]
    rounds = rounds if len(rounds) == len(calls) else None
    for i, c in enumerate(calls):
        if c.get("name") not in LOOKUP_TOOLS:
            continue
        args = _args(c.get("arguments"))
        after = trace[rounds[i] + 1:] if rounds else trace
        later = _flat(" ".join(r.get("think", "") for r in after)) + " " + " ".join(
            _flat(" ".join(str(v) for v in _args(x.get("arguments")).values()))
            for x in calls[i + 1:] if x.get("name") in ("edit_file", "write_file"))
        lines = str(c.get("result") or "").splitlines()
        keep = set()
        for n, line in enumerate(lines):
            flat = _flat(line)
            if len(flat) >= 12 and "untrusted" not in flat and _shared(flat, later):
                keep.update(k for k in (n - 1, n, n + 1) if 0 <= k < len(lines))
        used, size = [], 0
        for n in sorted(keep):
            if used and n - 1 not in keep:
                used.append("...")
            used.append(lines[n].rstrip())
            size += len(lines[n])
            if size > USED_MAX:
                used.append("...")
                break
        out.append({"kind": "lookup", "tool": c["name"], "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "query": str(args.get("query") or args.get("url") or args.get("question") or "")[:300],
                    "used": "\n".join(used)[:USED_MAX + 200], "ok": _got_back(c["name"], c.get("result"))})
    return out[:10]


def _args(text):
    """A tool call's arguments as a dict ({} when they don't parse)."""
    try:
        value = json.loads(text) if isinstance(text, str) else text
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def step(project_id, respond=None, quiet_end=False, reason=""):
    """Take one work step on a project. Returns what happened, one word:
    'committed', 'undone', 'kept', 'nothing', 'skipped', 'stopped'.
    quiet_end: no "its work steps ran out" (free time's single steps);
    reason: why it picked it, then."""
    respond = respond or _respond
    p = projects.get(project_id)

    if not p or p["retired"] or p["status"] != "active" or p["steps_left"] <= 0:
        return "stopped"

    try:
        ws = workspace.make(p["workspace"])
    except (workspace.Refused, OSError) as e:
        projects.set_work(p["id"], steps_left=0)
        _report(p, f"stopped: its folder can't be worked in ({e}).")
        return "stopped"

    why, branch = _git_ready(p, ws)
    if why:
        projects.set_work(p["id"], steps_left=0)
        _report(p, f"stopped: {why}.")
        return "stopped"

    p = projects.get(project_id)

    # A check that has never run: run it first, so a step is judged
    # against how things stood before it, not against nothing.
    if p["check_cmd"] and p["check_ok"] is None:
        ok, out = _check(p, ws)
        projects.set_work(p["id"], check_ok=int(bool(ok)), last_check=out)
        p = projects.get(project_id)

    before_ok = p["check_ok"]
    so_far = ""
    if branch:
        _ok, so_far = _git(ws, f"diff --stat {_work_base(ws, branch)} HEAD")
        so_far = so_far.strip()[-1500:]
    logged_before, next_before = len(projects.entries(p["id"])), p["next"]
    keep = _git_guard(ws) if branch else {}
    head_before = _head(ws) if branch else ""
    stamp_before = {} if branch else _stamp(ws)
    ops = changes.Ops(ws, coding._repo(ws)) if branch else None      # what its own calls change (mind/coding.py)
    ticked_before = plan.progress(plan.get(p["id"]))[0]

    started = time.monotonic()
    started_at = datetime.now().isoformat(timespec="seconds")
    if ops:
        changes.working[os.path.realpath(ws)] = ops
    try:
        answer, outcome = respond(prompt(p, ws, so_far, run=not quiet_end, reason=reason), p, ws)
        failed = ""
    except Exception as e:
        # the model's server gave up mid-step (a tool call too long to parse, a
        # crash): whatever the step changed is still judged by the check below,
        # kept, committed or undone like any other step, never left lying about
        answer, outcome, failed = "", {"ran": True, "cut": False}, " ".join(str(e).split())
        logbook.warn("worker", "project #%s: the step failed: %s", p["id"], failed[:300])
        projects.log(p["id"], "tried", "this step stopped with an error: " + failed[:160]
                     + (" (a tool call was cut off or broken: change big files a part at a time with "
                        "edit_file instead of writing them whole)" if "tool call" in failed.lower() else ""))
    finally:
        changes.working.pop(os.path.realpath(ws), None)
    took = time.monotonic() - started
    _state["step_end"] = time.monotonic()

    if not outcome.get("ran", True):
        return "skipped"                    # nothing ran (walked away): try again later

    if branch and _git_restore(ws, keep):
        projects.log(p["id"], "found", "the step changed .git/config or .git/hooks; put back as it was")

    cut = bool(outcome.get("cut")) and took < _step_seconds() - 1     # you came back mid-step
    p = projects.get(project_id)
    stopped = p["steps_left"] <= 0 or p["status"] != "active"          # Stop (or pause) while it ran
    if branch:
        _ok, status = _git(ws, "status --porcelain")
        dirty = bool(status.strip())
        if not ops.lost:
            # what its own calls changed, committed by itself or not; a file you changed meanwhile isn't its doing
            mine = ops.paths()
            dirty = bool(mine)
    else:
        dirty = _stamp(ws) != stamp_before
    logged = len(projects.entries(p["id"])) > logged_before

    ok, out = _check(p, ws)
    result, undone_why = "kept", ""
    stuck = p["stuck"]
    said = _said(p, logged_before) or answer
    if not logged and outcome.get("trace"):
        _carry_over(p, outcome["trace"])        # cut off (round limit, time) before it wrote anything down
    # what the step changed, read before it's committed or undone (the Logs tab)
    files = _changed(ws, head_before) if branch and dirty else []
    others = []
    if branch and dirty and not ops.lost:
        others = [f[0] for f in files if f[0] not in mine]
        files = [f for f in files if f[0] in mine]
        dirty = bool(files)                        # not when it put everything back itself
    # the change itself: if it's undone, the next step is shown what it was
    change = _diff(ops) if ok is False and before_ok == 1 and branch and dirty else ""
    mixed = []                                # its files that couldn't be taken back (_broke_it)
    step_ok, step_line = ok, (_last_line(out) if ok is not None else "")
    # Did it get further? A file changed, or a step of its plan got finished (testing something
    # is a step too). Notes alone don't: they used to, and a step always writes notes, so the
    # stuck limit never came (2026-12-22, steps 5 to 10; all 20 of a run in a test). A single
    # step in its free time isn't a run that can go in circles: there notes are fine.
    ticked = plan.progress(plan.get(p["id"]))[0] > ticked_before
    further = dirty or (ticked and ok is not False) or (logged and quiet_end)
    disputed = ""                              # it says done, the second look says no, and nothing changed

    if not dirty and not logged:
        result = "nothing"
        stuck = 0 if further else stuck + (0 if cut else 1)
    elif ok is False and before_ok == 1 and branch and dirty and _caught_by_new_tests(p, ws, files, head_before):
        # the tests that were there still pass with the step's code; only its new or changed tests
        # fail. Kept either way. Usually the test caught a bug, which is the point of writing one;
        # but a page test with a step that can't run (a "release Space" try_page has no word for)
        # fails whatever the code does, so then the test is what's next, not the code.
        broken = _malformed(ws)
        if broken:
            projects.log(p["id"], "found", "the step's new page test can never pass as written, so it's the test "
                         "that needs fixing, not the code: " + "; ".join(broken)[:300])
            if not p["play"]:                   # there it's a fact, and what's next is its own to say
                projects.set_next(p["id"], "fix the page test that can't run as written: " + broken[0][:200], by="harness")
            _commit(ws, p, said, "a new page test that can't run as written: fixing it is next")
        else:
            projects.log(p["id"], "found", "the step's new test fails while the tests that were there still "
                         "pass: it caught a bug in the code"
                         + (": " if p["play"] else ". Next, fix the code; don't loosen the test to make it pass: ")
                         + _last_line(out))
            if not p["play"]:
                projects.set_next(p["id"], "make the new failing test pass by fixing the code: " + _last_line(out)[:200],
                                  by="harness")
            _commit(ws, p, said, "a new test that fails: the bug it found is next")
    elif ok is False and before_ok == 1 and branch and dirty and _broke_it(p, ws, ops, mixed):
        # the check passes without the step's changes and fails with them: they're gone (_broke_it)
        unfinished = bool(outcome.get("cut") or failed)      # you came back, its time ran out, or it failed
        projects.log(p["id"], "tried", "step undone" + (", it was interrupted before it was finished" if unfinished else "")
                     + ": the check passed before it and failed after it: " + _last_line(out))
        if not unfinished:
            # what it changed, into AGENTS.md, so no later step or chat turn does it again (mind/learn.py)
            learn.note_mistake(ws, learn.describe(ops.diff(200_000, context=0)), _last_line(out))
        if others:
            projects.log(p["id"], "found", "changed by something else while that step ran, and left as "
                         "they are: " + ", ".join(others[:8]))
        if mixed:
            projects.log(p["id"], "found", "not taken back with that step, because the same lines were changed by "
                         "the user or the chat too: " + ", ".join(mixed[:8]))
            _report(p, f"a step was undone, but {', '.join(mixed[:8])} had been changed by you or the chat in the same "
                       "lines, so it was left as it is, with the step's change still in it. Have a look at it.")
        undone_why = _last_line(out)
        ok, result = True, "undone"
        out = projects.get(p["id"])["last_check"]     # the check as it stands without the step (_broke_it)
        stuck += 0 if cut else 1
    elif ok is False:
        if before_ok == 1:
            projects.log(p["id"], "found", ("this step's change couldn't be told apart from other changes, so it's "
                                            "kept, and the check fails: " if ops and ops.lost else
                                            "the check fails without this step's changes too, so they're kept: " if dirty else
                                            "the check fails now, and not because of this step, which changed no files: ")
                         + _last_line(out))
        stuck += 0 if cut else 1           # still failing: kept, to build on
        if branch and dirty:
            _commit(ws, p, said, "work in progress, check failing")
    else:
        if branch and dirty:
            _commit(ws, p, said, "step failed" if failed else "")
            result = "committed"
        stuck = 0 if further and not failed else stuck + (0 if cut else 1)

    if p["play"]:
        stuck = 0                              # leaving it for today is fine
    left = p["steps_left"] - (0 if cut and result == "nothing" else 1)
    fields = {"steps_left": max(0, left), "stuck": stuck,
              # shown to the next step only (prompt), then gone
              "undone": f"{undone_why}\n{change}".strip() if result == "undone" else ""}
    if ok is not None:
        fields.update(check_ok=int(bool(ok)), last_check=out)
    projects.set_work(p["id"], **fields)
    p = projects.get(project_id)
    head_after = _head(ws) if branch and result in ("committed", "kept") else ""
    step_id = projects.add_step(
        p["id"], result, commit_id=head_after if head_after and head_after != head_before else "",
        files=files, said=_last_line(said) if said else "", check_ok=step_ok, check_line=step_line,
        calls=outcome.get("calls", 0), seconds=took, error=failed,
        trace=outcome.get("trace") or [], asks=_asks(p["id"], started_at) + outcome.get("lookups", []))

    if p["play"]:
        # nothing to finish or review. Its plan and what it wants to do next are its own and stay;
        # they go when it's through with them (every step ticked, or done said), and a note you
        # left has been read, unless you came back before it got anywhere
        steps, over = plan.get(p["id"]), p["status"] == "done"
        if steps and (over or not plan.next_step(steps)[0]):
            projects.set_work(p["id"], plan="")
        if over:
            projects.set_status(p["id"], "active")
        if p["next"] and (p["next_by"] == "you" and not (cut and result == "nothing")
                          or over and p["next"] == next_before):
            projects.set_next(p["id"], "")
        p = projects.get(project_id)

    if p["status"] == "done":
        if result == "undone":
            # the step that said done broke the check and was undone, so it isn't
            projects.set_status(p["id"], "active")
            projects.log(p["id"], "found", "marked done, but that step broke the check and was undone")
        elif p["check_cmd"] and not p["check_ok"]:
            projects.set_status(p["id"], "active")
            projects.log(p["id"], "found", "marked done, but the check fails: " + _last_line(p["last_check"]))
        else:
            issues = _review_done(p, ws, branch)
            if step_id and _reviews(branch):
                projects.set_step_review(step_id, ("found: " + "; ".join(issues)) if issues else "fine")
            if issues:
                # a second look found problems (mind/review.py): not done until they're dealt with
                projects.set_status(p["id"], "active")
                projects.log(p["id"], "found", "marked done, but a second look at the whole change found: "
                             + "; ".join(issues)[:280])
                projects.set_next(p["id"], "deal with what the review found: " + issues[0][:200], by="harness")
                disputed = "" if dirty else issues[0][:200]
            elif p["ongoing"]:
                # kept open (its card's Keep open): a piece of work is finished, not the project
                what = _last_line(said) if said else ""
                projects.finish_piece(p["id"], what)
                projects.set_work(p["id"], steps_left=0)
                _report(p, f"finished a piece of work ({what or 'see its log'}). It's kept open for the next one.")
                learn.draft_soon(p["id"], _state["model"], piece=True)
                return result
            else:
                projects.set_work(p["id"], steps_left=0)
                _report(p, "done" + (f" - the work is on git branch {branch}" if branch else "") + ".")
                learn.draft_soon(p["id"], _state["model"])
                return result

    if not stuck:
        _last_chance.discard(p["id"])
    if stuck >= _stuck_limit() and not stopped and _give_last_chance(p):
        pass                                  # one more step, told plainly to look for help first
    elif stuck >= _stuck_limit():
        _last_chance.discard(p["id"])
        projects.set_work(p["id"], steps_left=0)
        _report(p, f"stopped after {stuck} steps in a row that got nowhere. "
                + (f"It says the work is done, but the second look still finds: {disputed}. That one is yours to "
                   "judge. " if disputed else "")
                + (f"Last check: {_last_line(p['last_check'])}. " if p["check_ok"] == 0 else "")
                + f"/projects show {p['id']} for its notes.")
    elif p["steps_left"] <= 0 and not stopped and not quiet_end:
        state = (f"the check is {'passing' if p['check_ok'] else 'failing'}" if p["check_cmd"]
                 else "no check command")
        _report(p, f"its work steps ran out ({state}). /projects work {p['id']} gives it more.")

    return result


# what counts as a test file: a tests/ or test/ folder, test_x.py, x_test.go, x.test.js, x.spec.ts...
_TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]+$|_test\.[^/]+$|\.(test|spec)\.[^/]+$", re.I)


def _test_files(p, files):
    """The step's changed files that are tests, not the check's own script: a step that breaks
    the script that runs the tests broke the check, it didn't find a bug."""
    words = set(str(p["check_cmd"] or "").replace("/", " / ").split()) | set(str(p["check_cmd"] or "").split())
    return [f for f, _a, _r in files if _TEST_FILE.search(f) and f not in words and os.path.basename(f) not in words]


def _malformed(ws):
    """The project's page tests that can't run as written (tools/page.py), or []."""
    try:
        from tools import page

        return page.malformed_tests(ws)
    except Exception:
        return []


def _caught_by_new_tests(p, ws, files, since):
    """Does the step's code still pass the tests that were there, so the check fails only on the
    tests it added or changed? Then the new test caught a real bug and the step is kept, test and
    all (undoing it would throw away both the test and whatever the step fixed). Its test files go
    back to how they were for one run of the check, then come back."""
    tests = set(_test_files(p, files))
    gitdir = coding._repo(ws) if tests else ""
    now = changes.tree(ws, gitdir) if gitdir else ""
    head = changes.tree_of(ws, since or "HEAD") if now else ""
    if not head or changes.move(ws, gitdir, now, head, only=tests) is None:
        return False
    old_ok, _old_out = _check(p, ws)
    left = changes.move(ws, gitdir, head, now, only=tests)
    if left is None or left:
        logbook.warn("worker", "project #%s: couldn't put the step's tests back (%s); judged as before",
                     p["id"], ", ".join(left or tests))
        return False
    logbook.info("worker", "project #%s: with its old tests the check %s", p["id"],
                 "passes, so the step's new test caught a bug" if old_ok else "fails too")
    return bool(old_ok)


def _broke_it(p, ws, ops, mixed):
    """Did the step's changes break the check, or was it failing anyway? Its last pass can
    be stale (a page test that was skipped then runs now; something outside the folder
    changed), and undoing a step for what it didn't do teaches nothing and loses its work.
    So its changes, and nobody else's (mind/changes.py), are taken out and the check runs without
    them. Passing: they broke it, and they stay out (the step is undone). Failing: they're put back.
    mixed gets the files that couldn't be taken out: someone else changed the same lines."""
    if ops.lost or not ops.pairs:
        return False                        # whose change it is can't be told: nothing is thrown away
    now = changes.tree(ws, ops.gitdir)
    if not now:
        return False
    mixed += ops.take_back()
    without = changes.tree(ws, ops.gitdir)
    base_ok, base_out = _check(p, ws)
    if base_ok:
        projects.set_work(p["id"], check_ok=1, last_check=base_out)
        return True
    stuck_out = changes.move(ws, ops.gitdir, without, now) if without else None
    if stuck_out is None or stuck_out:
        logbook.warn("worker", "project #%s: couldn't put the step's changes back in %s", p["id"],
                     ", ".join(stuck_out or sorted(ops.paths())))
    return False


def _asks(project_id, since):
    """What this step asked a bigger model (plugins/ask.py writes every question down)."""
    try:
        from plugins import ask
        return [e for e in ask.recent(30) if e.get("project") == project_id and str(e.get("at", "")) >= since]
    except Exception:
        return []


def _head(ws):
    """The commit checked out ('' when there's none yet)."""
    ok, out = _git(ws, "rev-parse -q --verify HEAD")
    out = out.strip()
    return out[:12] if ok and re.fullmatch(r"[0-9a-f]{7,64}", out) else ""


def _changed(ws, since):
    """[(path, added, removed)] from `since` to the folder as it is now,
    new files included (marked intent-to-add, which the commit or undo that
    follows takes care of). added/removed are None for a binary file."""
    _git(ws, "add -A -N")
    ok, out = _git(ws, f"-c core.quotepath=false diff --numstat --no-color --no-ext-diff --no-textconv {since or 'HEAD'}", limit=60000)
    rows = []
    for line in out.splitlines() if ok else ():
        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue
        a, r, path = parts
        rows.append((path, int(a) if a.isdigit() else None, int(r) if r.isdigit() else None))
    return rows


def _stamp(ws):
    """The folder's files with their size and time, to tell whether a step changed any when
    there's no git to ask."""
    from tools import files

    out = {}
    for path in files._walk(ws):
        try:
            st = os.stat(path)
        except OSError:
            continue
        out[path] = (st.st_size, st.st_mtime_ns)
    return out


def _reviews(branch):
    from . import review

    return bool(branch) and review.enabled()


def _review_done(p, ws, branch):
    """The problems a second look finds in the whole of the work, from
    where it started, against the goal ([] when none, no git, or reviews off)."""
    from . import review

    if not branch or not review.enabled():
        return []
    ok, diff = _git(ws, f"diff --no-color --no-ext-diff --no-textconv {_work_base(ws, branch)} HEAD",
                    limit=review.GIT_LIMIT)
    if not ok:
        return []
    goal = p["goal"] or p["title"]
    earlier, answered = _last_review(p)
    passed, issues = review.review(f"{p['title']}: {goal}", diff, _state["model"] or "",
                                   earlier=earlier, answered=answered)
    if passed:
        return []
    again = review.repeats(issues, earlier)
    if again and len(again) == len(issues):
        # the same findings, after the model answered them: you judge it, the steps don't loop on it
        projects.log(p["id"], "note", "the second look repeated what it found before, after it was "
                     "answered; done anyway, check it yourself: " + "; ".join(issues))
        return []
    return [i for i in issues if i not in again] or issues


def _last_review(p):
    """([what the last review of this work found], what the model said since) -
    ([], '') when the last review passed or there's none."""
    found = next((s for s in projects.steps(p["id"], 20) if s.get("review")), None)
    if not found or not str(found["review"]).startswith("found: "):
        return [], ""
    earlier = [i.strip() for i in found["review"][len("found: "):].split("; ") if i.strip()]
    since = [e for e in projects.entries(p["id"], 30)
             if e["at"] >= found["at"] and e["kind"] in ("tried", "found", "decided")
             and not e["text"].startswith("marked done, but")]
    said = [s["said"] for s in projects.steps(p["id"], 20) if s["at"] > found["at"] and s.get("said")]
    return earlier, " ".join([e["text"] for e in since] + said)


def _work_base(ws, branch):
    """Where the project's work started: the commit before the first one only
    its branch has. A folder the work made a repository of has only that
    branch; then it's the first commit ("before project #n"), which holds
    what was there before."""
    ok, out = _git(ws, f"rev-list --reverse HEAD --not --exclude={branch} --branches", limit=200000)
    mine = [c for c in out.split() if re.fullmatch(r"[0-9a-f]{7,64}", c)] if ok else []
    if not mine:
        return "HEAD"
    ok, parent = _git(ws, f"rev-parse -q --verify {mine[0]}^")
    parent = parent.strip()
    return parent if ok and re.fullmatch(r"[0-9a-f]{7,64}", parent) else mine[0]


def one_step(project_id, reason=""):
    """Exactly one step on a project that has no steps of its own (free
    time's make; reason: why it picked that). 'skipped' when another step is running right now."""
    if not _step_lock.acquire(blocking=False):
        return "skipped"
    try:
        _state["running"] = _state["free_step"] = project_id     # free time's step (mind/coding.py reply_notes)
        projects.set_work(project_id, steps_left=1)
        try:
            return step(project_id, quiet_end=True, reason=reason)
        finally:
            p = projects.get(project_id)
            if p and p["steps_left"] <= 1:        # not taken (stopped early): none left over for the loop
                projects.set_work(project_id, steps_left=0)
    finally:
        _state["running"] = _state["free_step"] = None
        _step_lock.release()


def _last_line(text):
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    return lines[-1][:200] if lines else "(no output)"


UNDONE_DIFF = 2500        # characters of an undone step's diff shown to the next step


def _diff(ops):
    """The step's change as a short diff, cut to fit."""
    out = ops.diff(UNDONE_DIFF + 2000).strip()
    if len(out) > UNDONE_DIFF:
        out = out[:UNDONE_DIFF].rsplit("\n", 1)[0] + "\n... (the rest of the change was cut)"
    return out


def _carry_over(p, trace):
    """A step that ended without writing notes (it ran out of tool rounds or time, usually) leaves
    the next one nothing to go on, so it starts over: on 2026-12-22 a step's last thought was "the
    accumulator..." and the next step re-read the whole file and chased something else. Its last
    thought and the last things it did go into the log for the next step (projects.MAX_ENTRY long).

    Only a thought that led to a tool call counts: those are tied to what the step was doing. The
    last round, with no call, is where a small model drifts: on 2026-12-23 a FreeTime step that had
    fixed and tested a shell script ended on a made-up React question ("why isn't my component
    updating?"), and that's what got carried over."""
    thoughts = [" ".join(str(r.get("think") or "").split()) for r in trace if r.get("calls")]
    thoughts = [t for t in thoughts if t]
    calls = [c for r in trace for c in r.get("calls", [])][-3:]
    did = ", ".join(f"{c.get('name')}({_target(c.get('args'))})" for c in calls)
    if not thoughts and not did:
        return
    head = "Ended before writing notes."
    tail = f" Last did: {did}." if did else ""
    room = projects.MAX_ENTRY - len(head) - len(tail) - len(" Last thought: \u2026")
    thought = ""
    if thoughts and room > 40:
        last = thoughts[-1]
        thought = " Last thought: " + (last if len(last) <= room else "\u2026" + last[-room:].split(" ", 1)[-1])
    projects.log(p["id"], "tried", (head + thought + tail)[:projects.MAX_ENTRY])
    logbook.info("worker", "project #%s: the step wrote no notes; its last thought is carried over", p["id"])


def _target(args):
    """What a call was about, in a few characters: its path, page, query or command."""
    a = _args(args)
    for key in ("path", "page", "query", "command", "name", "url", "question"):
        if a.get(key):
            return str(a[key]).replace(os.path.expanduser("~"), "~")[:40]
    # the trace keeps the first 600 characters of a call's arguments: cut mid-JSON, look for the field
    m = re.search(r'"(?:path|page|query|command|name|url|question)"\s*:\s*"([^"]{1,80})', str(args or ""))
    return m.group(1).replace(os.path.expanduser("~"), "~")[:40] if m else ""


def _said(p, since):
    """What the step says it did: the first 'tried' it logged (the reply
    itself is often in the persona's voice, no good as a commit message)."""
    new = projects.entries(p["id"])[since:]
    return next((e["text"] for e in new if e["kind"] == "tried"), "")


def _commit(ws, p, answer, note):
    said = " ".join(str(answer or "").split())[:60] or "a step"
    said = re.sub(r"[^\w .,:;()#/+-]", "", said)
    msg = f"project #{p['id']}: {said}" + (f" ({note})" if note else "")
    ok, status = _git(ws, "status --porcelain")
    if ok and not status.strip():
        return                      # committed by the step itself
    ok, out = _git(ws, "add -A", f"commit -q --no-verify -m '{msg}'")
    if not ok:
        logbook.warn("worker", "commit failed: %s", out.strip()[-200:])


# ---------------------------------------------------------------------------
# The loop
# ---------------------------------------------------------------------------
def _user_idle():
    """Has nobody talked or typed for long enough? A work step marks the
    harness busy too (mind/reflect.py), so time since the last step that
    started already idle counts as idle."""
    from mind import reflect

    idle = reflect.idle_seconds()
    end = _state["step_end"]
    if end is not None and time.monotonic() - idle <= end + 2:
        return True                     # nothing since the last step ended
    return idle >= _idle_needed()


def _due():
    from core import assistant

    if not projects.enabled() or assistant.busy() or not _user_idle():
        return None
    try:
        from mind import mood
        if mood.away():
            return None
    except Exception:
        pass
    work = projects.working()
    return work[0] if work else None


def _loop():
    while not _state["stop"].wait(POLL):
        try:
            p = _due()
            if not p:
                _state["step_end"] = None if not projects.working() else _state["step_end"]
                continue
            if not _step_lock.acquire(blocking=False):
                continue                    # free time is taking a step: next time round
            _state["running"] = p["id"]
            try:
                step(p["id"])
            finally:
                _state["running"] = None
                _step_lock.release()
        except Exception as e:
            logbook.warn("worker", "work step failed: %s", e)


def _ensure_thread():
    with _state["lock"]:
        if _state["thread"] is None or not _state["thread"].is_alive():
            if _state["model"] is None:
                return
            _state["thread"] = threading.Thread(target=_loop, daemon=True, name="project-work")
            _state["thread"].start()


def start(model):
    """Called once at startup."""
    _state["model"] = model
    if projects.working():
        _ensure_thread()


def running():
    """The project a step is running for, or None."""
    return _state["running"]
