"""A project's workspace: the folder a project works in on its own.

Inside it, file changes and commands don't ask: the project's work turns
(mind/worker.py) write and run there with nobody at the keyboard. Outside
it, everything asks as it always does. Commands run boxed in with
bubblewrap, so a command started in the workspace can change only the
workspace:

    /         read-only (the system's programs and libraries)
    ~         empty, except the workspace itself, read-write
    /tmp      its own, empty
    /run      empty, except name resolution (DNS) - no session bus, no
              docker socket, nothing that starts things outside the box
    network   shared: installing packages and fetching docs still work

Without bubblewrap (macOS, Windows, a Linux without it) commands in the
workspace ask like any other; file changes there still don't.

"Asks", in a work step, means refused on the spot (refuse_unasked): nobody
is at the desk, so a popup would only wait out its timeout and count as a
no. The model is told why and what to do instead, and the log says so.

A workspace has to be a folder strictly under ~, not overlapping Luna's
own folder (a project that can rewrite the harness can switch this
check off) and not one of the folders where a file is code that runs
later (~/.config, ~/.local, ~/bin...): the same rules as job_write_dirs.
"""
import importlib.util
import os
import shutil
import subprocess
import sys

import config
from core import logbook

HOME = os.path.realpath(os.path.expanduser("~"))

_bwrap = {"checked": False, "ok": False, "why": ""}


class Refused(ValueError):
    pass


def check(path):
    """The workspace for a path: its real, absolute folder, or Refused
    saying why it can't be one."""
    from tools import files

    raw = str(path or "").strip()
    if not raw:
        raise Refused("no folder given")
    full = os.path.realpath(os.path.expanduser(raw))
    if not full.startswith(HOME + os.sep):
        raise Refused("it has to be a folder inside your home folder (not ~ itself)")
    app = os.path.realpath(config.BASE_DIR)
    if full == app or full.startswith(app + os.sep) or app.startswith(full + os.sep):
        raise Refused("it can't overlap Luna's own folder")
    if files._guarded(full):
        raise Refused("files there are code that runs later (~/.config, ~/.local, ~/bin...)")
    if os.path.exists(full) and not os.path.isdir(full):
        raise Refused("that's a file, not a folder")
    return full


def make(path):
    """check(), and the folder made if it isn't there yet."""
    full = check(path)
    os.makedirs(full, exist_ok=True)
    return full


def inside(full, workspace):
    """Is full (an absolute path) the workspace or inside it?"""
    if not workspace:
        return False
    real = os.path.realpath(full)
    ws = os.path.realpath(workspace)
    return real == ws or real.startswith(ws + os.sep)


def current():
    """The running turn's workspace, or ''. Only a project's own work turn
    has one (core/turnctx.py Turn.workspace)."""
    from core import turnctx

    ws = turnctx.current().workspace
    if not ws:
        return ""
    try:
        return check(ws)
    except Refused:
        return ""


def may_write(full):
    """May the running turn change full without asking? Only a project's
    own work turn, only inside its workspace, never in its .git folder
    (git's config and hooks are commands git runs later) and never in a
    guarded place."""
    ws = current()

    if not ws or not inside(full, ws):
        return False

    if inside(full, os.path.join(ws, ".git")):
        return False

    from tools import files

    return not files._guarded(full)


# ---------------------------------------------------------------------------
# The box commands run in
# ---------------------------------------------------------------------------
def sandbox_ok():
    """(True, "") when commands in a workspace can run boxed in, else
    (False, why not). Checked once: bubblewrap installed and allowed to
    make its namespaces here."""
    if not _bwrap["checked"]:
        _bwrap["checked"] = True
        if not sys.platform.startswith("linux"):
            _bwrap["why"] = "the command box (bubblewrap) is Linux only"
        elif not shutil.which("bwrap"):
            _bwrap["why"] = "bubblewrap isn't installed (Fedora: sudo dnf install bubblewrap)"
        else:
            try:
                done = subprocess.run(["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "true"],
                                      capture_output=True, timeout=10)
                _bwrap["ok"] = done.returncode == 0
                if not _bwrap["ok"]:
                    _bwrap["why"] = ("bubblewrap can't make its box here: "
                                     + (done.stderr.decode(errors="replace").strip()[:200] or "no reason given"))
            except (OSError, subprocess.SubprocessError) as e:
                _bwrap["why"] = f"bubblewrap didn't run: {e}"
        if not _bwrap["ok"]:
            logbook.info("workspace", "commands in a workspace will ask: %s", _bwrap["why"])
    return _bwrap["ok"], _bwrap["why"]


# What stays visible under the empty /run: name resolution, wherever
# /etc/resolv.conf points on this system.
_RUN_KEEP = ("/run/systemd/resolve", "/run/NetworkManager", "/run/resolvconf", "/run/netconfig")

# The harness's own checks (mind/checks/): read-only in every box, so a step
# can run them and can't change them.
CHECKS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "checks")
CHECKS_IN_BOX = "/run/luna-checks"

# The packages that make minified code readable (tools/longline.py). They're installed under your
# home, which the box hides, so their folders are let in too, read-only.
BEAUTIFY = ("jsbeautifier", "cssbeautifier", "editorconfig")
BEAUTIFY_IN_BOX = "/run/luna-beautify"
BUILT_IN = {"web": "web.js"}            # a check named by one word: the file that does it


def checks_path():
    """Where the built-in checks are, as a command in a workspace sees them."""
    return CHECKS_IN_BOX if sandbox_ok()[0] else CHECKS_DIR


def check_command(check):
    """The command line a project's check stands for: a built-in one by its
    name ("web"), anything else as written."""
    name = str(check or "").strip()
    if name.lower() in BUILT_IN:
        import shlex
        return f"node {shlex.quote(os.path.join(checks_path(), BUILT_IN[name.lower()]))} ."
    return name


def run_check(check, ws, timeout=300, limit=3000):
    """(exit code, output, status) for a project's check: its command, then
    its page tests in a real browser when it has any (tests/pages.json,
    tools/page.py). Either failing fails the check."""
    code, out, status = run(check_command(check), ws, timeout=timeout, limit=limit)
    try:
        from tools import page

        passed, text = page.run_tests(ws)
    except Exception as e:
        passed, text = False, f"page tests didn't run: {e}"
    if text:
        out = f"{out}\n{text}".strip()[-max(limit, 6000):]
    if passed is False:
        status = f"{status}; page tests failed" if code == 0 else status
        code = code if code else 1
    return code, out, status


def check_missing(check):
    """Why a project's check can't run here, or ''."""
    if str(check or "").strip().lower() in BUILT_IN and not shutil.which("node"):
        return "the web check needs node (Node.js), which isn't installed (Fedora: sudo dnf install nodejs)"
    return ""


def sandbox_argv(argv, workspace, cwd=None):
    """argv (["/bin/bash", "-c", ...]) wrapped to run boxed in to the
    workspace, starting in cwd (the workspace when not given)."""
    ws = os.path.realpath(workspace)
    cwd = os.path.realpath(cwd) if cwd else ws
    box = ["bwrap",
           "--ro-bind", "/", "/",
           "--dev", "/dev",
           "--proc", "/proc",
           "--tmpfs", "/tmp",
           "--tmpfs", "/run"]
    for keep in _RUN_KEEP:
        if os.path.isdir(keep):
            box += ["--ro-bind", keep, keep]
    if os.path.isdir(CHECKS_DIR):
        box += ["--ro-bind", CHECKS_DIR, CHECKS_IN_BOX]
    for name in BEAUTIFY:
        spec = importlib.util.find_spec(name)
        where = list(spec.submodule_search_locations or ()) if spec else []
        if where and os.path.isdir(where[0]):        # a zipped package has no folder to bind, and a missing one stops the box
            box += ["--ro-bind", where[0], f"{BEAUTIFY_IN_BOX}/{name}"]
    box += ["--tmpfs", HOME,
            "--bind", ws, ws,
            "--chdir", cwd,
            "--setenv", "HOME", HOME,
            "--unshare-pid", "--unshare-ipc", "--unshare-uts",
            "--die-with-parent", "--new-session",
            "--"]
    return box + list(argv)


# What a boxed command gets of the harness's environment: enough to run
# programs in your language, nothing else. The harness's own variables
# (keys, tokens, a session bus address) stay out: a command in the box
# has the network, and what it can read it could send.
_ENV_KEEP = ("PATH", "LANG", "LANGUAGE", "TZ", "USER", "LOGNAME", "SHELL")


def box_env():
    env = {k: v for k, v in os.environ.items() if k in _ENV_KEEP or k.startswith("LC_")}
    env.update(HOME=HOME, TERM="dumb", PAGER="cat", GIT_PAGER="cat", GIT_TERMINAL_PROMPT="0", TMPDIR="/tmp")
    env.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    return env


def run(command, ws, timeout=120, limit=4000, cwd=None):
    """Run a command line in a workspace and wait: (exit code or None,
    output, status line). Boxed in when the box works here; the worker's
    own git calls and the project's check come through here."""
    from tools import shell

    argv = ["/bin/bash", "-c", command]

    if sandbox_ok()[0]:
        argv, env = sandbox_argv(argv, ws, cwd), box_env()
    else:
        env = dict(os.environ, HOME=HOME, TERM="dumb", PAGER="cat", GIT_PAGER="cat", GIT_TERMINAL_PROMPT="0")
    return shell.execute(argv, cwd or ws, timeout, limit, env)


REFUSED = "Refused, nobody here to say yes (background work)"


def refuse_unasked(title):
    """In a project's work step, what would ask (ui.ask_approval: a read or a change outside the
    folder, a command that can't run boxed in, a search after reading your files) is refused on
    the spot instead of putting up a popup nobody answers. Returns the reason, kept on the turn
    for the tool to hand the model (tools/files.py denial), or '' outside a work step."""
    ws = current()
    if not ws:
        return ""
    from core import turnctx

    what = " ".join(str(title or "").split())[:160]
    shown = ws.replace(os.path.expanduser("~"), "~", 1)
    if what.startswith("run "):
        how = (f"a command runs on its own only inside {shown}, in the foreground and without sudo, "
               "boxed in with bubblewrap; run it there, or do without it")
    elif what.startswith(("search the web", "research")) or "://" in what:
        how = ("this step read files outside its folder, so going out to the web needs a yes; "
               "search before reading anything outside the folder, or go without")
    else:
        how = f"it's outside your project folder ({shown}); work with the files inside it"
    reason = f"{REFUSED}: {what}. {how[0].upper() + how[1:]}. Don't retry it."
    turnctx.current().refused = reason
    logbook.info("worker", "%s: refused without asking (nobody to say yes): %s", turnctx.current().job, what)
    return reason

