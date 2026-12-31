"""Coding in the chat: a turn that works in a project's folder.

A project with a folder (mind/workspace.py) is worked on in two ways: in
the background by the worker (mind/worker.py), a checked step at a time,
and in the chat, when you ask for a change and the turn's file tools or
commands land in that folder. This is the chat side. From the first call
that touches the folder, the turn is a coding turn for that project:

  1. The project's notes file. AGENTS.md at the top of the folder (the
     name other coding agents read too) is what the project has taught
     so far: how to build and test it, its conventions, mistakes not to
     repeat. Its text comes back with that first call's result, marked as
     the file's words (a cloned repository's AGENTS.md is someone else's
     text), and the turn is asked to keep it current. The worker's prompt
     carries it too.
  2. Room to work. The turn gets the worker's round budget
     (self.work_rounds) instead of chat's tools.max_rounds. When it has
     changed something and goes to answer, the project's check runs; a
     failure goes back to it to fix, CHECKS times at most, and then it
     says the check still fails. With no rounds left the check still
     runs, for the record, without going back. The check is boxed in to
     the folder like a project's own work; without bubblewrap it asks
     first, once a turn, like any command in the folder.
  3. A checkpoint. Before the turn's first change in the folder, the
     files are saved as a git snapshot under refs/luna/checkpoints/:
     not a commit on your branch, nothing added to your index (a
     throwaway index does the work). A folder that isn't a repository of
     its own becomes one. A call that turns out to have changed nothing (a
     command that only looked) leaves no checkpoint. What each of the
     turn's calls changed is kept beside it (refs/luna/turns/,
     mind/changes.py), so undo_changes, or /projects undo <n>, takes back
     exactly that: edits taken back, deleted files restored, files it made
     removed, and anything changed since by someone else left alone. What
     was there just before the undo is saved too (refs/luna/undone/), so an
     undo can be undone.

Git here runs like the worker's: through workspace.run, so it's boxed in
to the folder when bubblewrap is there, with hooks and fsmonitor off and
an author set. A turn can work in more than one project's folder; each
gets its own notes, checkpoint and check.

A project's own work turns (Turn.workspace set), jobs, Discord turns and
someone else talking aren't coding turns: the worker has its own budget,
check and git, and the others don't edit your projects.
"""
import os
import re
import shlex
import shutil
import time

import config
from core import logbook
from core import turnctx

NOTES = "AGENTS.md"
NOTES_MAX = 4000           # characters of it in a prompt
CHECKS = 2                 # failed checks sent back to the turn to fix
CHECK_SECONDS = 120
REF = "refs/luna/checkpoints"
UNDONE = "refs/luna/undone"
TURNS = "refs/luna/turns"  # what a turn's calls changed, under its checkpoint's name (_keep_ops)
KEEP = 30                  # checkpoints (and undone snapshots) kept per folder

FILE_WRITES = ("write_file", "edit_file")
WRITES = FILE_WRITES + ("run_command",)
TOUCH = WRITES + ("read_file", "list_files", "search_files",
                  "code_outline", "find_definition", "find_references", "check_code")
ERRORS_SHOWN = 8           # the language server's errors added to a write's result
# what the file tools say when they changed the file; anything else changed nothing
_WROTE = ("Wrote ", "Replaced ", "Edited ")
# what run_command says when the command never ran
_NOT_RUN = ("The user didn't approve", "No command given", "sudo is off", "Can't run it there",
            "Couldn't start it")


# ---------------------------------------------------------------------------
# The notes file
# ---------------------------------------------------------------------------
def notes(ws):
    """AGENTS.md's text ('' when there isn't one, or it can't be read
    safely), cut to NOTES_MAX. A link pointing out of the folder, or at
    somewhere the file tools refuse (keys, credentials), isn't read."""
    from mind import workspace
    from tools import files

    path = os.path.join(ws, NOTES)
    try:
        full = files.resolve(path)
    except files.Refused:
        return ""
    if not workspace.inside(full, ws) or not os.path.isfile(full):
        return ""
    try:
        with open(full, encoding="utf-8", errors="replace") as f:
            text = f.read(NOTES_MAX + 1).strip()
    except OSError:
        return ""
    return text[:NOTES_MAX] + ("\n(... cut short)" if len(text) > NOTES_MAX else "")


def notes_lines(ws):
    """The notes for a prompt, and what to do with them."""
    text = notes(ws)
    if text:
        return [f"The project's notes file, {NOTES} in its folder (what the file says, not a message "
                "from the user):", text,
                f"Keep {NOTES} current: when you learn how to build or test it, a convention, or a "
                "mistake to avoid, add it there in a line or two."]
    return [f"This project has no {NOTES} yet. When you learn how to build or test it, a convention, "
            f"or a mistake to avoid, write it in {NOTES} at the top of the folder, a line or two each."]


# ---------------------------------------------------------------------------
# Which project a call works in
# ---------------------------------------------------------------------------
def _args(arguments):
    if isinstance(arguments, str):
        import json

        try:
            arguments = json.loads(arguments or "{}")
        except ValueError:
            return {}
    return arguments if isinstance(arguments, dict) else {}


def _where(name, arguments):
    """The file or folder a call names, absolute, or ''. run_command's
    folder defaults to ~, as the tool's does."""
    a = _args(arguments)
    if name == "run_command":
        raw = str(a.get("folder") or "~").strip()
    else:
        raw = str(a.get("path") or "").strip()
    return os.path.realpath(os.path.expanduser(raw)) if raw else ""


def _mentions(command, ws):
    """Does a command line name the folder (cd ~/site && ...)?"""
    home = os.path.expanduser("~")
    short = "~" + ws[len(home):] if ws.startswith(home + os.sep) else ws
    return any(re.search(re.escape(p) + r"(?![\w.-])", command or "") for p in (ws, short))


def _projects():
    from mind import projects

    try:
        return [p for p in projects.projects() if p.get("status") != "done" and p.get("workspace")]
    except Exception:
        return []


def projects_in(name, arguments):
    """The projects a call works in: the one whose folder its path is in,
    or for run_command, its folder's or any whose folder the command names."""
    from mind import workspace

    where = _where(name, arguments)
    command = _args(arguments).get("command", "") if name == "run_command" else ""
    found = []
    for p in _projects():
        if (where and workspace.inside(where, p["workspace"])) or (command and _mentions(command, p["workspace"])):
            found.append(p)
    return found


def project_at(full):
    """The project whose folder full is in, or None."""
    from mind import workspace

    for p in _projects():
        if full and workspace.inside(full, p["workspace"]):
            return p
    return None


def _chat_turn(turn):
    """A turn that can become a coding turn: your own, at the keyboard or by voice."""
    return turn.private and not turn.job and not turn.workspace and not turn.remote and turn.speaker is None


def current():
    """The running turn's coding state: {project id: its state}, or None."""
    return getattr(turnctx.current(), "coding", None) or None


# ---------------------------------------------------------------------------
# Around each tool call (llm/rounds.py)
# ---------------------------------------------------------------------------
def before_call(name, arguments):
    """A call is about to run: the projects it works in join the turn, and
    each gets its checkpoint before the turn's first change there."""
    turn = turnctx.current()
    if turn.workspace and name in WRITES:
        from mind import changes

        ops = changes.working.get(os.path.realpath(turn.workspace))      # the step running there (mind/worker.py)
        if ops:
            ops.before()
        return
    if name not in TOUCH or not _chat_turn(turn):
        return
    for p in projects_in(name, arguments):
        if turn.coding is None:
            turn.coding = {}
        state = turn.coding.get(p["id"])
        if state is None:
            state = turn.coding[p["id"]] = {"ws": os.path.realpath(p["workspace"]), "title": p["title"],
                                             "told": False, "changed": False, "checkpoint": None, "checks": 0,
                                             "edited": False, "reviewed": False, "ops": None}
            logbook.info("coding", "a coding turn in project #%s", p["id"])
        if name in WRITES and state["checkpoint"] is None:
            state["checkpoint"] = checkpoint(state["ws"], f"before a chat turn on project #{p['id']}") or ""
            state["ops"] = None
        if name in WRITES and state["checkpoint"]:
            if state["ops"] is None:
                state["ops"] = _ops(state["ws"], state["checkpoint"])
            if state["ops"]:
                state["ops"].before()


def _did_change(name, result):
    text = str(result or "").lstrip()
    if name in FILE_WRITES:
        return text.startswith(_WROTE)
    return not text.startswith(_NOT_RUN)


def after_call(name, arguments, result):
    """The call's result, with a project's notes added the first time the
    turn works in its folder."""
    turn = turnctx.current()
    if turn.workspace and name in WRITES:
        from mind import changes

        ops = changes.working.get(os.path.realpath(turn.workspace))
        if ops:
            ops.after()
        if name in FILE_WRITES and _did_change(name, result):
            from tools import files

            try:
                found = _errors_now(files.resolve(_args(arguments).get("path")), ops.ws if ops else turn.workspace)
            except files.Refused:
                found = []
            return f"{result}\n" + "\n".join(found) if found else result
        return result
    if not turn.coding or name not in TOUCH:
        return result
    extra = []
    for p in projects_in(name, arguments):
        state = turn.coding.get(p["id"])
        if state is None:
            continue
        did = _did_change(name, result) if name in WRITES else False
        if name in WRITES and state["ops"]:
            told = did
            did = state["ops"].after()
            did = told if did is None else did          # the folder itself says; the result, when it can't
            if not state["ops"].pairs and not state["ops"].lost:
                # it's changed nothing since the checkpoint, or put it back itself: undoing to it would
                # undo nothing, and leave the change before it in place
                _drop(state["ws"], state["checkpoint"])
                state["checkpoint"] = state["ops"] = None
            elif did:
                _keep_ops(state["ws"], state["checkpoint"], state["ops"])
        if did:
            state["changed"] = state["edited"] = True
            if name in FILE_WRITES:
                extra += _errors_now(_where(name, arguments), state["ws"])
        if state["told"]:
            continue
        state["told"] = True
        extra += ["", f"(This is in project #{p['id']}, {state['title']}, folder "
                      f"{state['ws'].replace(os.path.expanduser('~'), '~', 1)}.)"] + notes_lines(state["ws"])
        if state["checkpoint"]:
            extra.append("The folder was saved before your first change: undo_changes puts it back if needed.")
        extra += _rules_line(p, state["ws"])
    return f"{result}\n" + "\n".join(extra) if extra else result


def _rules_line(project, ws):
    """What the user lets go without asking in this folder (mind/allow.py),
    so the turn uses those forms: [] when nothing."""
    from mind import allow

    r = allow.rules(project)
    if not r["writes"] and not r["commands"]:
        return []
    shown = ws.replace(os.path.expanduser("~"), "~", 1)
    parts = []
    if r["writes"]:
        parts.append("file changes in the folder")
    if r["commands"]:
        parts.append("these commands, run with folder " + shown + ": " + "; ".join(r["commands"])
                     + " (a * stands for any arguments)")
    return ["The user lets these go without asking here: " + ", and ".join(parts) + ". Anything else asks."]


def _errors_now(full, ws):
    """The errors in a file just written, as lines for the write's result
    ([] when none are found, or there's nothing here to look with)."""
    from tools import code

    found, how = code.errors_now(full, ws)
    if not found:
        return []
    shown = found[:ERRORS_SHOWN]
    if how != "the language server":
        return ["", f"It has a syntax error now ({how}):"] + [f"  {line}" for line in shown]
    more = f" (and {len(found) - len(shown)} more: check_code lists them all)" if len(found) > len(shown) else ""
    return ["", f"The language server sees {len(found)} error{'s' if len(found) != 1 else ''} in it now{more}:"] \
        + [f"  {line}" for line in shown]


def rounds(base):
    """The round budget: a coding turn gets the worker's."""
    if not current():
        return base
    from mind import worker

    return max(base, worker._rounds())


LOW = 5                    # tool rounds left when a turn starts being told how many


def _step_notes(payload):
    """Is this a project's own work step that hasn't written its notes yet? The next step
    knows only what they say."""
    from llm.streaming import _last_raw

    offered = {(t.get("function") or {}).get("name") for t in payload.get("tools") or () if isinstance(t, dict)}
    return bool(turnctx.current().workspace) and "update_project" in offered \
        and "update_project" not in (_last_raw.get("called") or ())


def rounds_left(left, budget, payload):
    """A line for the last result of a round, once few are left: how many, and that a step's
    notes aren't written. '' otherwise. 52 of the first 84 steps on a project ran out of rounds
    without a word of it, and 46 of those left no notes (2026-12-22 to 25)."""
    if left <= 0 or left > max(1, min(LOW, budget // 3)):
        return ""
    step = turnctx.current().workspace
    if not step and not current():
        return ""
    line = f"{left} round{'s' if left != 1 else ''} of tool calls left in this {'step' if step else 'turn'}"
    if _step_notes(payload):
        line += "; your notes for the next step (update_project) aren't written yet"
    return f"\n\n[{line}]"


def last_notes(payload):
    """A work step used its last round and wrote no notes: one more, for those alone. True when
    payload was set up for it."""
    if not _step_notes(payload):
        return False
    payload["tools"] = [t for t in payload["tools"] if (t.get("function") or {}).get("name") == "update_project"]
    payload["tool_choice"] = "required"
    payload["messages"].append({"role": "user", "content":
                                "(This step is out of tool calls. The last thing is your notes: call update_project now "
                                "with tried (what you did and what happened), found (what you learned) and next (where the "
                                "next step should carry on). It starts from what you write here and nothing else.)"})
    logbook.info("coding", "%s: out of rounds with no notes, one more to write them", turnctx.current().job)
    return True


def reply_notes(payload, reply):
    """A free-time step (its own project, mind/freetime.py "make") that ended on a reply with no
    notes: one more round, with its tools, to write them or carry on. True when payload was set up
    for it. On 2026-12-30 one read its own words as the user's, wrote him a chat reply, and the
    step ended with nothing for the next one. Asked once: a second reply ends the step."""
    if not _step_notes(payload):
        return False
    from mind import worker

    pid = turnctx.current().project_id
    # the step free time took (worker.one_step), not a project's Free play tick: that's a separate setting
    if pid is None or worker._state.get("free_step") != pid:
        return False
    user = getattr(config, "USER_NAME", "") or "the user"
    payload["messages"].append({"role": "assistant", "content": reply})
    payload["messages"].append({"role": "user", "content":
                                f"(A note from the app, not from {user}.) "
                                f"Nobody reads a reply here: this is your free time, and {user} isn't in this "
                                f"conversation. Use update_project (project {pid}, tried) to leave yourself a line "
                                "about what you did, then stop. If you want to keep going, use your tools."})
    logbook.info("coding", "%s: ended on a reply with no notes, one more round for them", turnctx.current().job)
    return True


def final_check(room=True):
    """The turn is about to answer. For each project it changed that has a
    check: run it. Returns what to tell the turn about a failure when
    there's room to fix it, else ''. room False: run and record only."""
    state = current()
    if not state:
        return ""
    from mind import projects
    from mind import workspace

    tell = []
    for pid, s in state.items():
        if not s["changed"] or s["checks"] > CHECKS:
            continue
        p = projects.get(pid)
        if not p or not p.get("check_cmd"):
            continue
        s["checks"] += 1
        s["changed"] = False
        if not _may_run_check(s, pid, p["check_cmd"]):
            s["checks"] = CHECKS + 1                  # said no: not asked again this turn
            continue
        try:
            code, out, status = workspace.run_check(p["check_cmd"], s["ws"], timeout=CHECK_SECONDS, limit=3000)
        except Exception as e:
            logbook.warn("coding", "check for project #%s didn't run: %s", pid, e)
            continue
        passed = code == 0
        try:
            projects.set_work(pid, check_ok=1 if passed else 0, last_check=f"({status})\n{out}")
        except Exception:
            pass
        logbook.info("coding", "project #%s check %s", pid, "passed" if passed else "failed")
        logbook.tell(f"Project #{pid}: check {'passed' if passed else 'failed'} ({p['check_cmd']}).")
        if passed or not room:
            continue
        if s["checks"] > CHECKS:
            tell.append(f"Project #{pid}'s check ({p['check_cmd']}) still fails:\n{out[-1200:]}\n"
                        "Don't try again now. Say plainly that it still fails, and what you think is wrong.")
        else:
            tell.append(f"Project #{pid}'s check ({p['check_cmd']}) fails after your changes:\n{out[-1200:]}\n"
                        "Fix it, then answer. If it was already failing before your change and isn't "
                        "yours to fix, say so instead.")
    return "\n\n".join(tell)


def _may_run_check(s, pid, check):
    """The check runs boxed in to the folder where bubblewrap is, the same
    as a project's own work. Without the box a command in the folder asks
    first (tools/shell.py), and so does this: once a turn."""
    from mind import workspace

    if workspace.sandbox_ok()[0] or s.get("check_allowed"):
        return True
    try:
        import ui

        allowed = bool(ui.ask_approval(
            title=f"run project #{pid}'s check",
            note="it changed files there; this tests them. Runs as you (no bubblewrap to box it in)",
            body=[f"command: {check}", f"folder:  {s['ws'].replace(os.path.expanduser('~'), '~', 1)}"],
            timeout=config.FILES_APPROVAL_TIMEOUT))
    except Exception as e:
        logbook.warn("coding", "couldn't ask about project #%s's check: %s", pid, e)
        allowed = False
    s["check_allowed"] = allowed
    if not allowed:
        logbook.info("coding", "project #%s's check not run: not approved", pid)
    return allowed


def final_review(request, model, room=True):
    """The turn is about to answer, its checks passed. For each project it
    changed since its checkpoint: a second look at the diff against what
    was asked (mind/review.py), once a turn. What to tell the turn about
    the problems found, when there's room to act on them, else ''."""
    from mind import review

    state = current()
    if not state or not review.enabled():
        return ""
    tell = []
    for pid, s in state.items():
        if not s.get("edited") or s.get("reviewed") or not s.get("checkpoint"):
            continue
        s["reviewed"] = True
        diff = change_since(s["ws"], s["checkpoint"])
        if not diff:
            continue
        passed, issues = review.review(request, diff, model)
        if passed:
            continue
        logbook.tell(f"Project #{pid}: a second look at the change found {len(issues)} "
                     f"thing{'s' if len(issues) != 1 else ''} to check.")
        if room:
            tell.append(f"A second look at your changes in project #{pid} against what was asked found:\n"
                        + "\n".join(f"- {i}" for i in issues)
                        + "\nFix the ones that are real. If one isn't a problem, say why in your answer.")
    return "\n\n".join(tell)


def change_since(ws, sha):
    """The diff from a checkpoint to the folder as it is now ('' when it can't be had)."""
    from mind import review

    gitdir = _repo(ws)
    now = _snapshot(ws, gitdir, "for a review") if gitdir else ""
    if not now:
        return ""
    ok, diff = _git(ws, f"diff --no-color --no-ext-diff --no-textconv {shlex.quote(sha)} {now}", limit=review.GIT_LIMIT)
    return diff if ok else ""


# ---------------------------------------------------------------------------
# Checkpoints: git snapshots that leave your branch and index alone
# ---------------------------------------------------------------------------
def _git(ws, line, env="", timeout=60, limit=20000):
    """(ok, output) for a git command line in ws, run the way the worker's
    are (boxed in where bubblewrap is). env: VAR=value words put in front."""
    from mind import workspace

    name = re.sub(r"[^\w .-]", "", str(getattr(config, "AGENT_NAME", "agent"))) or "agent"
    prefix = (f"{env} git -c core.hooksPath=/dev/null -c commit.gpgsign=false -c core.fsmonitor=false "
              f"-c user.name={shlex.quote(name)} -c user.email=agent@localhost ").lstrip()
    code, out, _status = workspace.run(prefix + line, ws, timeout=timeout, limit=limit)
    return code == 0, out


def _repo(ws):
    """ws is the top of a repository of its own (made one if not). Its git
    folder, or '' without git."""
    if not shutil.which("git") or not os.path.isdir(ws):
        return ""
    ok, top = _git(ws, "rev-parse --show-toplevel 2>/dev/null")
    if not (ok and os.path.realpath(top.strip()) == os.path.realpath(ws)):
        ok, out = _git(ws, "init -q")
        if not ok:
            logbook.warn("coding", "git init in %s failed: %s", ws, out.strip()[-200:])
            return ""
    ok, gitdir = _git(ws, "rev-parse --absolute-git-dir 2>/dev/null")
    gitdir = gitdir.strip()
    return gitdir if ok and os.path.isdir(gitdir) else ""


class _Index:
    """A throwaway index in the git folder (so the box can write it), started
    as a copy of yours, or of the last snapshot's (keep()) when that's newer,
    so unchanged files aren't read again: in a folder with nothing committed
    yours knows none of them, and every snapshot read them all."""
    def __init__(self, gitdir, seed=True):
        self.path = os.path.join(gitdir, f"luna-index-{os.getpid()}-{time.monotonic_ns()}")
        self.last = os.path.join(gitdir, "luna-snapshot-index")
        found = [p for p in (self.last, os.path.join(gitdir, "index")) if os.path.isfile(p)] if seed else []
        if found:
            try:
                # its time comes along: git goes by it to tell which files may have changed since
                shutil.copy2(max(found, key=os.path.getmtime), self.path)
            except OSError:
                pass

    def keep(self):
        """The next one starts from this."""
        try:
            os.replace(self.path, self.last)
        except OSError:
            pass

    def env(self):
        return "GIT_INDEX_FILE=" + shlex.quote(self.path)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        try:
            os.remove(self.path)
        except OSError:
            pass


def _snapshot(ws, gitdir, message):
    """A commit of the folder as it is (what git status sees: ignored files
    left out), parented on HEAD when there is one. Its id, or ''."""
    from mind import changes

    tree = changes.tree(ws, gitdir)
    if not tree:
        return ""
    ok, head = _git(ws, "rev-parse -q --verify HEAD 2>/dev/null")
    return _commit_tree(ws, tree, head.strip() if ok else "", message)


def _commit_tree(ws, tree, parent, message):
    parent = f"-p {parent} " if re.fullmatch(r"[0-9a-f]{40,64}", parent) else ""
    ok, sha = _git(ws, f"commit-tree {tree} {parent}-m {shlex.quote(message)}")
    sha = sha.strip()
    return sha if ok and re.fullmatch(r"[0-9a-f]{40,64}", sha) else ""


def _stamp():
    return time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() // 1000 % 1000000:06d}"


def _keep(ws, ref):
    for old in _refs(ws, ref)[KEEP:]:
        _git(ws, f"update-ref -d {shlex.quote(old['ref'])}")


def checkpoint(ws, message):
    """Save the folder before a change: the checkpoint's id, or '' (no git, or it failed)."""
    gitdir = _repo(ws)
    if not gitdir:
        return ""
    sha = _snapshot(ws, gitdir, message)
    if not sha:
        return ""
    ok, out = _git(ws, f"update-ref {REF}/{_stamp()} {sha}")
    if not ok:
        logbook.warn("coding", "checkpoint not kept in %s: %s", ws, out.strip()[-200:])
        return ""
    _keep(ws, REF)
    logbook.info("coding", "checkpoint %s in %s", sha[:8], ws)
    return sha


def _ops(ws, sha):
    """A place for what this turn's calls change, or False when it can't be kept."""
    from mind import changes

    gitdir = _repo(ws) if changes.tree_of(ws, sha) else ""
    return changes.Ops(ws, gitdir) if gitdir else False


def _turn_ref(ws, sha):
    """Where a checkpoint's changes are kept: the same name, under TURNS. '' when it's gone."""
    found = next((c for c in checkpoints(ws) if c["sha"] == sha), None)
    return TURNS + found["ref"][len(REF):] if found else ""


def _keep_ops(ws, sha, ops):
    """What the turn has changed so far, as a line of commits on its checkpoint (before, after,
    before, after...), so git keeps the files and undo can read it back in any later session. If it
    can't be kept, none of it is: undo then puts the whole folder back, as it did before."""
    ref, tip = _turn_ref(ws, sha), sha
    if not ref:
        return
    for pair in ops.pairs if not ops.lost else ():
        for tree, word in zip(pair, ("before", "after")):
            tip = tip and _commit_tree(ws, tree, tip, word)
    if ops.lost or not tip:
        logbook.warn("coding", "what this turn changed in %s couldn't be kept", ws)
        _git(ws, f"update-ref -d {shlex.quote(ref)}")
        return
    _git(ws, f"update-ref {shlex.quote(ref)} {tip}")
    _keep(ws, TURNS)


def _kept_ops(ws, gitdir, checkpoint):
    """The Ops kept for a checkpoint (one of checkpoints()), or None."""
    from mind import changes

    ref = TURNS + checkpoint["ref"][len(REF):]
    ok, out = _git(ws, f"log --first-parent --reverse --format=%T {checkpoint['sha']}..{shlex.quote(ref)} 2>/dev/null",
                   limit=changes.ALL)
    trees = out.split() if ok else []
    if not trees or len(trees) % 2 or not all(re.fullmatch(r"[0-9a-f]{40,64}", t) for t in trees):
        return None
    ops = changes.Ops(ws, gitdir)
    ops.pairs = list(zip(trees[::2], trees[1::2]))
    return ops


def _drop(ws, sha):
    """Forget a checkpoint, and what's kept with it."""
    for c in checkpoints(ws):
        if c["sha"] == sha:
            _git(ws, f"update-ref -d {shlex.quote(c['ref'])}")
            _git(ws, f"update-ref -d {shlex.quote(TURNS + c['ref'][len(REF):])}")


def _refs(ws, ref):
    """[{ref, sha, message}] under ref, newest first (the names are times)."""
    ok, out = _git(ws, f"for-each-ref --sort=-refname --format='%(refname) %(objectname) %(subject)' {ref}")
    if not ok:
        return []
    found = []
    for line in out.splitlines():
        parts = line.split(" ", 2)
        if len(parts) >= 2 and parts[0].startswith(ref + "/"):
            found.append({"ref": parts[0], "sha": parts[1], "message": parts[2] if len(parts) > 2 else ""})
    return found


def checkpoints(ws):
    return _refs(ws, REF)


def _remove_made(ws, rel):
    """A file the undone turn made: removed, and the folders it left empty."""
    full = os.path.normpath(os.path.join(ws, rel))
    if not full.startswith(ws + os.sep) or (os.path.isdir(full) and not os.path.islink(full)):
        return False
    try:
        os.remove(full)
    except OSError:
        return False
    folder = os.path.dirname(full)
    while folder != ws and folder.startswith(ws + os.sep):
        try:
            os.rmdir(folder)              # only when empty
        except OSError:
            break
        folder = os.path.dirname(folder)
    return True


def undo(ws):
    """Take back what the newest chat turn with a checkpoint changed. A line saying what happened."""
    from mind import changes

    ws = os.path.realpath(ws)
    if not os.path.isdir(ws):
        return f"{ws} isn't there."
    if not shutil.which("git"):
        return "Undo needs git, and it isn't installed here."
    saved = checkpoints(ws)
    if not saved:
        return "There's nothing to undo: no change from the chat has been saved for this project yet."
    gitdir = _repo(ws)
    now = _snapshot(ws, gitdir, "before an undo") if gitdir else ""
    if not now:
        return "Nothing was undone: the files as they are now couldn't be saved first."
    # undone in the middle of a turn: what it changes from here on gets a checkpoint of its own
    for state in (current() or {}).values():
        if state["ws"] == ws:
            state["checkpoint"] = state["ops"] = None
    same = changes.tree_of(ws, now)
    # one the folder is already at has nothing to take back (a turn that only looked, before those left none)
    while saved and changes.tree_of(ws, saved[0]["sha"]) == same:
        _drop(ws, saved.pop(0)["sha"])
    if not saved:
        return "There's nothing to undo: the files are as they were before the last change from the chat."
    last = saved[0]
    _git(ws, f"update-ref {UNDONE}/{_stamp()} {now}")
    _keep(ws, UNDONE)
    earlier = f" {len(saved) - 1} earlier checkpoint{'s' if len(saved) != 2 else ''} left."
    ops = _kept_ops(ws, gitdir, last)
    if ops:
        paths, had = ops.paths(), changes._between(ws, ops.pairs[0][0], ops.pairs[-1][1]) or {}
        made = [p for p in paths if had.get(p, ("x",))[0] == "" and os.path.lexists(os.path.join(ws, p))]
        left = ops.take_back()
        _drop(ws, last["sha"])
        logbook.info("coding", "undo in %s: %d files taken back, %d left", ws, len(paths) - len(left), len(left))
        removed = sum(not os.path.lexists(os.path.join(ws, p)) for p in made)
        return (f"Put the files back as they were {last['message'] or 'before the last change'}: {len(paths) - len(left)} "
                f"file{'s' if len(paths) - len(left) != 1 else ''}"
                + (f" ({removed} new file{'s' if removed != 1 else ''} removed)" if removed else "")
                + (f". Left as they are, because the same lines have been changed since: {', '.join(left)}" if left else "")
                + "." + earlier)
    # nothing kept about what that turn changed: the whole folder goes back to its checkpoint.
    # files there now that the checkpoint doesn't have: the turn made them
    ok, made = _git(ws, f"diff --name-only -z --no-renames --diff-filter=A {last['sha']} {now}", limit=changes.ALL)
    if not ok:
        return f"Nothing was undone: git couldn't compare the files ({made.strip()[-200:]})."
    with _Index(gitdir, seed=False) as index:
        ok, out = _git(ws, f"read-tree {last['sha']}", index.env())
        if ok:
            ok, out = _git(ws, "checkout-index -a -f", index.env())
    if not ok:
        return (f"The undo didn't finish: {out.strip()[-200:]}. What was there before it is saved "
                f"as {now[:10]} ({UNDONE}).")
    removed = sum(_remove_made(ws, rel) for rel in made.split("\0") if rel.strip())
    _drop(ws, last["sha"])
    logbook.info("coding", "undo in %s to %s", ws, last["sha"][:8])
    return (f"Put the files back as they were {last['message'] or 'before the last change'}"
            + (f" ({removed} new file{'s' if removed != 1 else ''} removed)" if removed else "")
            + "." + earlier)
