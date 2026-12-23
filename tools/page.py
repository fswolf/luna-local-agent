"""try_page: open a web page in a headless browser, do a few things to it,
and see what happened.

The files and the check say whether a page is well formed; this says
whether it works. A game that freezes without an error passes every
syntax check: here the model holds a key, reads player.x before and
after, and sees the two screenshots side by side.

It's optional. It needs Python's playwright and its headless Chromium
(the installer's "browser" extra); without them it isn't offered, and the
tools pane says how to add it. The browser runs in its own process
(tools/page_runner.py) with nothing allowed off the machine.

A web project's check runs the same thing: when the check is "web" and
the folder has tests/pages.json, each page in it is opened, its steps
done and its expects checked (run_tests, called by mind/workspace.py).
"""
import json
import os
import subprocess
import sys
import threading
import time
from urllib.parse import urlparse

from core import logbook
from core import turnctx
from mind import workspace

from . import tool
from .files import HOME, Refused, _ask_read, _can_read, _display, resolve

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "page_runner.py")
TIMEOUT = 90               # seconds for one page, start to finish
PAGES_FILE = os.path.join("tests", "pages.json")
INSTALL = ("run the installer again and pick the browser extra, or in Luna's Python: "
           "pip install playwright, then python -m playwright install chromium --only-shell")

_probe = {"ok": None, "at": 0.0, "why": ""}
_probe_lock = threading.Lock()
RETRY = 300                # seconds before a failed probe is tried again (installed meanwhile)


def _env():
    # the browser's own folder is under the real home; nothing else of ours goes along
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TMPDIR", "DISPLAY",
                                                         "PLAYWRIGHT_BROWSERS_PATH", "SYSTEMROOT",
                                                         "LOCALAPPDATA", "USERPROFILE", "TEMP", "TMP")}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def ready():
    """(can a headless browser start here, why not). Probed once, in its own
    process; a no is tried again after RETRY seconds."""
    with _probe_lock:
        if _probe["ok"] is None or (not _probe["ok"] and time.time() - _probe["at"] > RETRY):
            import importlib.util

            if importlib.util.find_spec("playwright") is None:
                ok, why = False, "playwright isn't installed"
            else:
                try:
                    done = subprocess.run([sys.executable, RUNNER, "--probe"], capture_output=True, text=True,
                                          timeout=60, env=_env())
                    ok = done.returncode == 0
                    why = "" if ok else f"its browser didn't start ({_reason(done.stderr)})"
                    if not ok:
                        logbook.warn("page", "the headless browser didn't start:\n%s", done.stderr.strip()[-3000:])
                except Exception as e:
                    ok, why = False, f"its browser didn't start ({e})"
            _probe.update(ok=ok, at=time.time(), why=why)
            if not ok:
                logbook.info("page", "try_page unavailable: %s", why)
        return _probe["ok"], _probe["why"]


def _reason(stderr):
    """What went wrong, from playwright's error: its message sits inside a box drawn with
    ═ ║ characters, under a traceback; the box's border and the traceback say nothing."""
    lines = [l.strip(" ║╔╗╚╝═│┌┐└┘─") .strip() for l in str(stderr or "").splitlines()]
    lines = [l for l in lines if l and not l.startswith(("File \"", "Traceback", "^", "raise ", "return "))]
    keys = ("missing", "Executable doesn't exist", "playwright install", "error", "Error", "lib")
    useful = [l for l in lines if any(k in l for k in keys)]
    picked = (useful or lines)[:4]
    return " / ".join(picked)[:400] or "no error was printed"


def available():
    return _can_read() and ready()[0]


def why_unavailable():
    if not _can_read():
        return "Read is off in the tools pane (Permissions)"
    return f"{ready()[1]} - to add it, {INSTALL}"


def _where(page):
    """(url, root folder file:// may load from, what to show, the file or '') for a page:
    a file (relative to the project being worked on, else home) or a
    localhost address. Raises Refused."""
    page = str(page or "").strip()
    if not page:
        raise Refused("no page given")
    u = urlparse(page)
    if u.scheme in ("http", "https"):
        if (u.hostname or "") not in ("localhost", "127.0.0.1", "::1"):
            raise Refused("only pages on this machine: a file, or http://localhost:<port>/")
        return page, "", page, ""
    if u.scheme == "file":
        page = u.path
    ws = workspace.current()
    base = ws or HOME
    full = resolve(page if os.path.isabs(os.path.expanduser(page)) else os.path.join(base, page))
    if not os.path.isfile(full):
        raise Refused(f"{_display(full)} isn't a file")
    root = ws if ws and workspace.inside(full, ws) else os.path.dirname(full)
    return "file://" + full, root, _display(full), full


def open_page(url, root, steps=(), watch=(), expect=(), shots=False):
    """The runner's result for one page (its 'fatal' says why it didn't run)."""
    req = {"url": url, "root": root, "steps": list(steps or []), "watch": list(watch or []),
           "expect": list(expect or []), "shots": bool(shots)}
    # its own process group: a page that runs past TIMEOUT takes its browser down with it
    posix = os.name == "posix"
    proc = subprocess.Popen([sys.executable, RUNNER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, env=_env(), start_new_session=posix,
                            creationflags=0 if posix else subprocess.CREATE_NEW_PROCESS_GROUP)
    try:
        stdout, stderr = proc.communicate(json.dumps(req), timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        _kill(proc)
        return {"fatal": f"the page didn't finish within {TIMEOUT}s"}
    try:
        return json.loads(stdout)
    except ValueError:
        return {"fatal": (stderr.strip().splitlines() or ["the browser stopped"])[-1][:300]}


def _kill(proc):
    """The runner and the browser it started."""
    try:
        if os.name == "posix":
            import signal
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    except Exception:
        proc.kill()
    try:
        proc.communicate(timeout=5)
    except Exception:
        pass


def _report(shown, out, has_image, footer=True):
    """The result as plain lines for the model, and whether every expect held and nothing broke."""
    if out.get("fatal"):
        return f"Couldn't open {shown}: {out['fatal']}", False
    lines = [f"Opened {shown} in a headless browser" + (f" ({out['title']})" if out.get("title") else "")
             + ". Nothing outside this machine was loaded."]

    def listed(label, items):
        lines.append(f"{label}:" + ("" if items else " none"))
        lines.extend(f"  {i}" for i in items[:15])
        if len(items) > 15:
            lines.append(f"  ...and {len(items) - 15} more")

    listed("Errors thrown", out.get("errors", []))
    listed("Console errors and warnings", out.get("console", []))
    listed("Files that didn't load", out.get("failed", []))
    if out.get("blocked"):
        listed("Blocked (not on this machine)", out["blocked"])
    if out.get("steps"):
        lines.append("Steps:")
        lines.extend(f"  {s} - {why or 'done'}" for s, why in out["steps"])
    if out.get("before"):
        lines.append("Watched (before the steps -> after them):")
        lines.extend(f"  {w}: {out['before'].get(w)} -> {out['after'].get(w)}" for w in out["before"])
    good = (not out.get("errors") and not out.get("failed")
            and not any(c.startswith("error:") for c in out.get("console", []))
            and not any(why for _s, why in out.get("steps", [])))
    if out.get("expect"):
        lines.append("Expected:")
        for e, got in out["expect"].items():
            lines.append(f"  {e}: " + ("yes" if got is True else "NO" if got is False else got))
            good = good and got is True
    if has_image:
        lines.append("The before and after screenshots, side by side, arrive in the next message.")
    if footer:
        lines.append("This is what the page did; report it as it is.")
    return "\n".join(lines), good


@tool(
    "try_page",
    "Open a web page from the project in a headless browser, do a few things to it, and see what "
    "happened: errors thrown, console errors, files that didn't load, values you name read before and "
    "after, and a before/after screenshot. Use it to test a page or game you changed: a syntax check "
    "can't tell you a game froze, this can.",
    {
        "page": {"type": "string",
                 "description": "The page: a file in the project ('game.html', 'site/index.html') "
                                "or http://localhost:<port>/ for a page a dev server is serving."},
        "steps": {"type": "array", "items": {"type": "string"},
                  "description": "What to do after it loads, in order: 'hold ArrowRight 1000' (key, "
                                 "milliseconds), 'press Space', 'click #start', 'click 120,300', "
                                 "'type hello', 'wait 500'. Leave out to just load it."},
        "watch": {"type": "array", "items": {"type": "string"},
                  "description": "JavaScript to read before and after the steps, e.g. 'player.x', "
                                 "'score', 'document.title'. A value that should change and didn't is a "
                                 "bug."},
        "expect": {"type": "array", "items": {"type": "string"},
                   "description": "JavaScript that should be true after the steps, e.g. 'player.x > 60'."},
    },
    required=("page",),
    available=available,
    why=why_unavailable,
)
def _try_page(page, steps=None, watch=None, expect=None):
    try:
        url, root, shown, full = _where(page)
    except Refused as e:
        return f"Can't open that page: {e}."
    if full and not _ask_read("open", full):
        from .files import denial
        return denial("The user didn't allow it - the page wasn't opened.")
    from senses import vision

    see = not vision._model_is_blind()
    logbook.info("page", "try_page %s steps=%s watch=%s expect=%s", shown, steps, watch, expect)
    out = open_page(url, root, steps, watch, expect, shots=see)
    text, _good = _report(shown, out, bool(see and out.get("image")))
    if see and out.get("image"):
        vision.stash(out["image"], f"the before and after screenshots of {shown}")
    if not full:
        try:
            turnctx.current().read_local = True       # a localhost page: whatever that server shows
        except Exception:
            pass
    return text


def run_tests(ws):
    """(passed, text) for a web project's page tests (tests/pages.json), or
    (None, why) when there are none or the browser isn't here. Each entry:
    {"page": "game.html", "steps": [...], "expect": [...]}; a page passes
    when nothing is thrown, every step runs and every expect holds."""
    path = os.path.join(ws, PAGES_FILE)
    if not os.path.isfile(path):
        return None, ""
    ok, why = ready()
    if not ok:
        return None, f"page tests ({PAGES_FILE}) skipped: {why} - to add it, {INSTALL}"
    try:
        with open(path, encoding="utf-8") as f:
            tests = json.load(f)
        if isinstance(tests, dict):
            tests = [tests]
        assert isinstance(tests, list) and all(isinstance(t, dict) and t.get("page") for t in tests)
    except Exception:
        return False, (f"{PAGES_FILE} isn't readable: it should be a list like "
                       '[{"page": "game.html", "steps": ["hold ArrowRight 1000"], "expect": ["player.x > 60"]}]')
    passed, lines, failed = True, [], []
    for t in tests[:20]:
        full = os.path.realpath(os.path.join(ws, str(t["page"])))
        if not workspace.inside(full, ws) or not os.path.isfile(full):
            passed = False
            lines.append(f"{t['page']}: no such page in the project")
            failed.append(f"{t['page']} (no such page)")
            continue
        out = open_page("file://" + full, ws, t.get("steps"), t.get("watch"), t.get("expect"))
        text, good = _report(t["page"], out, False, footer=False)
        passed = passed and good
        lines.append(("PASS " if good else "FAIL ") + text.replace("\n", "\n  "))
        if not good:
            failed.append(f"{t['page']} ({_why_failed(out)})")
    n = min(len(tests), 20)
    # last, the line that stands for the whole check (the worker's "Last check: ...", the step's pill)
    summary = (f"page tests: all {n} passed" if passed else
               f"page tests: {len(failed)} of {n} failed: " + "; ".join(failed))
    return passed, f"page tests ({PAGES_FILE}, real browser):\n" + "\n".join(lines) + "\n" + summary[:300]


def _why_failed(out):
    """The first thing that failed on a page, in a few words, in the order it went wrong: the
    page not opening, a step that couldn't run (an expect after it only fails because of it),
    an error thrown, a file that didn't load, a console error, then an expect."""
    if out.get("fatal"):
        return out["fatal"][:80]
    steps = [f"{s}: {why}" for s, why in out.get("steps", []) if why]
    if steps:
        return steps[0][:120]
    for key, label in (("errors", "error"), ("failed", "didn't load")):
        if out.get(key):
            return f"{label}: {out[key][0][:80]}"
    bad = [c for c in out.get("console", []) if c.startswith("error:")]
    if bad:
        return bad[0][:80]
    for e, got in (out.get("expect") or {}).items():
        if got is not True:
            return f"{e}: " + ("NO" if got is False else str(got)[:60])
    return "failed"


def malformed_tests(ws):
    """The page tests in tests/pages.json written so they can never run, whatever the code does:
    ["game.html: 'release Space': unknown step 'release' (...)"]. A new test like that failing
    isn't a bug it caught (mind/worker.py)."""
    try:
        with open(os.path.join(ws, PAGES_FILE), encoding="utf-8") as f:
            tests = json.load(f)
    except (OSError, ValueError):
        return []
    tests = [tests] if isinstance(tests, dict) else tests if isinstance(tests, list) else []
    from .page_runner import step_problem

    out = []
    for t in tests[:20]:
        if not isinstance(t, dict):
            continue
        for s in t.get("steps") or []:
            problem = step_problem(s)
            if problem:
                out.append(f"{t.get('page', '?')}: {str(s)[:60]!r}: {problem}")
    return out
