"""Bugs that were really fixed, as examples to learn from (/projects collect <n>, and the Projects
page's Collect examples).

A project's background work (mind/worker.py) can take a dozen steps, a hundred calls and a few wrong
turns to get one failing check to pass. What's worth learning is short: what failed, where to look,
the line that was wrong, what it should be. The project's own history has all of it, and its check
says which change did it, so nothing here is a guess and no model is asked anything.

For each step that turned a failing check into a passing one:

  1. A copy of the project, as it was just before that step, in a scratch folder. The project's own
     folder is only read. With the step's tests in place the check has to fail, and with the step's
     code pass. If the old code passes too, only a test was changed: not a fix, left out.
  2. The change is cut down. It's taken apart into lines, and pieces are left out while the check
     still passes (delta debugging, Zeller 1999): debug lines, dead ends and tidying go.
  3. The short way there is really taken, in the copy as it was: run what fails, find the place, read
     it, make the edit, run it again. Every result in the example is what the tool gave. If the last
     run doesn't pass, there's no example.
  4. It waits like any other example (training/dataset.py; /examples next, or the Examples page):
     nothing is learned from until you approve it.

What became of each step is kept in agent/dataset/fixes.json, so a second press only does what's new,
and what was left out, with the reason, can be tried again.
"""
import difflib
import json
import os
import re
import shutil
import tarfile
import threading
import time

from core import logbook
from training import dataset

STEPS = 300                # work steps looked through (all that are kept)
RUNS = 80                  # times the check may run to cut one change down
SECONDS = 900              # and how long that may take
COPY_MAX = 400_000_000     # bytes of files git ignores (node_modules...) copied along, at most
AROUND = 12                # lines read each side of the place
HITS = 25                  # a name found more often than this says nothing about where to look
FAR = 15                   # lines from a hit that a look there shows
TOOLS = ["list_files", "search_files", "read_file", "write_file", "edit_file", "run_command",
         "code_outline", "find_definition", "find_references", "check_code", "try_page"]
_NAME = re.compile(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*")
_COMMON = {"the", "and", "for", "function", "const", "let", "var", "return", "if", "else", "while", "true", "false",
           "null", "this", "self", "def", "class", "import", "from", "not", "new", "none", "page", "test", "tests",
           "error", "failed", "passed", "html", "expected", "steps", "done", "yes"}

_lock = threading.Lock()
_state = {"project": None, "line": "", "stop": False}
_last = {}                 # project id -> how its last run went


class Skip(Exception):
    """Why a step gives no example, for the page."""


# ---------------------------------------------------------------------------
# Which steps
# ---------------------------------------------------------------------------
def candidates(steps):
    """The steps (projects.steps(), any order) that turned a failing check into a passing one, with
    the ones before it that were failing: [(step, [earlier steps])], oldest first."""
    found, red = [], []
    for s in sorted(steps, key=lambda s: s["n"]):
        if s["outcome"] == "undone" or s["check_ok"] is None:
            continue                                  # its change is gone: the check is as it was
        if not s["check_ok"]:
            red.append(s)
        else:
            if red and s["commit"]:
                found.append((s, red))
            red = []
    return found


def _book_file():
    return os.path.join(dataset.FOLDER, "fixes.json")


def _book():
    try:
        with open(_book_file(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _note(project_id, step, result, why=""):
    with _lock:
        data = _book()
        data[f"{project_id}:{step['commit']}"] = {"step": step["n"], "result": result, "why": why,
                                                  "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        os.makedirs(dataset.FOLDER, exist_ok=True)
        tmp = _book_file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, _book_file())


def summary(p, steps):
    """What the project's card shows: {"new", "all", "running", "line"}."""
    found, book = candidates(steps), _book()
    new = sum(f"{p['id']}:{s['commit']}" not in book for s, _red in found)
    running = _state["project"] == p["id"]
    return {"new": new, "all": len(found), "running": running, "busy": _state["project"] is not None,
            "line": _state["line"] if running else _last.get(p["id"], "")}


# ---------------------------------------------------------------------------
# Starting it: /projects collect (commands/memory.py), the button (web/projects_web.py)
# ---------------------------------------------------------------------------
def start(project_id, done=None):
    """Collect from a project, in the background: (True, a line) or (False, why not).
    done(line, how many were added) is called at the end."""
    from mind import projects

    p = projects.get(project_id)
    if not p or not p["workspace"]:
        return False, "that project has no folder"
    if not shutil.which("git"):
        return False, "git isn't installed: the project's history is what this reads"
    found = candidates(projects.steps(p["id"], STEPS))
    if not found:
        return False, "no step here turned a failing check into a passing one yet"
    with _lock:
        if _state["project"] is not None:
            return False, "it's already collecting: one project at a time"
        _state.update(project=p["id"], line="starting", stop=False)
    book = _book()
    todo = [f for f in found if book.get(f"{p['id']}:{f[0]['commit']}", {}).get("result") != "added"]
    if not todo:
        _state.update(project=None, line="")
        return False, "every fix in this project has an example already"
    threading.Thread(target=_run, args=(p, todo, done), daemon=True, name="collect-fixes").start()
    return True, f"looking at {len(todo)} fix{'es' if len(todo) != 1 else ''} in the background"


def running():
    """(project id, how far it is), or (None, "")."""
    return _state["project"], _state["line"]


def stop():
    if _state["project"] is None:
        return False, "nothing is being collected"
    _state["stop"] = True
    return True, "stopping after this run of the check"


def _say(line):
    _state["line"] = line
    if _state["stop"]:
        raise InterruptedError


def _run(p, todo, done=None):
    added, left = 0, []
    try:
        for step, red in todo:
            _say(f"step {step['n']}: copying the project")
            try:
                collect(p, step, red)
            except Skip as e:
                left.append(f"step {step['n']}: {e}")
                _note(p["id"], step, "skipped", str(e))
                logbook.info("fixes", "project #%s step %s: no example, %s", p["id"], step["n"], e)
            else:
                added += 1
                _note(p["id"], step, "added")
        line = f"{added} new example{'s' if added != 1 else ''} waiting for you."
    except InterruptedError:
        line = f"Stopped. {added} new example{'s' if added != 1 else ''} waiting for you."
    except Exception as e:
        logbook.exception("fixes", "collecting from project #%s failed", p["id"])
        line = f"It broke off: {e} (see /log). {added} added before that."
    if left:
        line += " Left out: " + "; ".join(left) + "."
    _last[p["id"]] = line
    _state.update(project=None, line="", stop=False)
    if done:
        done(line, added)


# ---------------------------------------------------------------------------
# One fix
# ---------------------------------------------------------------------------
def collect(p, step, red):
    """The example for one fix, kept and waiting. Raises Skip."""
    from mind import coding, workspace

    ws = os.path.realpath(p["workspace"])
    sha = step["commit"]
    if not re.fullmatch(r"[0-9a-f]{7,64}", sha) or not coding._git(ws, f"cat-file -e {sha}^ 2>/dev/null")[0]:
        raise Skip("its commit isn't in the project's git history any more")
    top = os.path.join(os.path.expanduser("~"), ".cache", "ai-voice", "fixes", f"{p['id']}-{sha[:10]}")
    shutil.rmtree(top, ignore_errors=True)
    try:
        folder = os.path.join(top, os.path.basename(ws) or "project")
        fixed = os.path.join(top, "fixed")
        _extract(ws, f"{sha}^", folder)
        _extract(ws, sha, fixed)
        names = sorted(_files(folder) | _files(fixed))
        _ignored(ws, folder)
        workspace.check(folder)
        return _Fix(p, step, red, ws, folder, fixed, names).example()
    except workspace.Refused as e:
        raise Skip(str(e))
    finally:
        shutil.rmtree(top, ignore_errors=True)


def _extract(ws, commit, folder):
    """A commit's files, in a folder of their own."""
    from mind import coding

    gitdir = coding._repo(ws)
    tar = os.path.join(gitdir, f"luna-fix-{os.getpid()}-{time.monotonic_ns()}.tar")
    try:
        ok, out = coding._git(ws, f"archive --format=tar -o '{tar}' '{commit}'")
        if not ok:
            raise Skip(f"git couldn't read it ({out.strip()[-120:]})")
        os.makedirs(folder)
        with tarfile.open(tar) as t:
            t.extractall(folder, filter="data")
    except (tarfile.TarError, OSError) as e:
        raise Skip(f"its files couldn't be copied ({e})")
    finally:
        if os.path.exists(tar):
            os.remove(tar)


def _ignored(ws, folder):
    """What git leaves out but the check may need (node_modules, a virtual environment)."""
    from mind import coding

    ok, out = coding._git(ws, "ls-files -z -o -i --exclude-standard --directory", limit=5_000_000)
    paths, size = [x.rstrip("/") for x in out.split("\0") if x.strip("/")] if ok else [], 0
    for path in paths:
        full = os.path.join(ws, path)
        for root, _dirs, names in os.walk(full) if os.path.isdir(full) else [(os.path.dirname(full), [], [os.path.basename(full)])]:
            size += sum(os.lstat(os.path.join(root, n)).st_size for n in names if os.path.lexists(os.path.join(root, n)))
        if size > COPY_MAX:
            raise Skip(f"its folder has over {COPY_MAX // 1_000_000} MB of files git leaves out")
    for path in paths:
        src, dst = os.path.join(ws, path), os.path.join(folder, path)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True) if os.path.isdir(src) else shutil.copy2(src, dst)
        except (OSError, shutil.Error) as e:
            logbook.warn("fixes", "couldn't copy %s: %s", src, e)


def _files(folder):
    found = set()
    for root, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d != ".git"]
        found |= {os.path.relpath(os.path.join(root, n), folder).replace(os.sep, "/") for n in names}
    return found


def _text(path):
    """A file's text, or None when there's no file. Skip when it isn't text."""
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except FileNotFoundError:
        return None
    except (UnicodeDecodeError, OSError):
        raise Skip(f"it changed a file that isn't text ({os.path.basename(path)})")


def _put(path, text):
    if text is None:
        if os.path.exists(path):
            os.remove(path)
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def pieces(old, new):
    """The change from old to new, as small as it comes apart: [(start, end, [new lines])], each
    replacing old's lines start..end. A block that keeps its number of lines comes apart line by
    line, an added block line by line too."""
    a, b, out = old.split("\n"), new.split("\n"), []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        n = i2 - i1
        if n and n == j2 - j1:
            out += [(i1 + k, i1 + k + 1, [b[j1 + k]]) for k in range(n) if a[i1 + k] != b[j1 + k]]
        elif not n:
            out += [(i1, i1, [line]) for line in b[j1:j2]]
        elif j1 == j2:
            out += [(k, k + 1, []) for k in range(i1, i2)]
        else:
            out.append((i1, i2, b[j1:j2]))
    return out


def rebuilt(old, chosen):
    """old with these of its pieces() made."""
    lines, out, at = old.split("\n"), [], 0
    for i1, i2, new in chosen:                        # in order, as pieces() gives them
        out += lines[at:i1] + new
        at = max(at, i2)
    return "\n".join(out + lines[at:])


def smallest(units, works):
    """The units that are needed for works(units) to stay true (ddmin). works(units) is true."""
    n = 2
    while len(units) >= 2:
        size = max(1, len(units) // n)
        parts = [units[i:i + size] for i in range(0, len(units), size)]
        for i in range(len(parts)):
            rest = [u for k, part in enumerate(parts) if k != i for u in part]
            if rest and works(rest):
                units, n = rest, max(n - 1, 2)
                break
        else:
            if size == 1:
                break
            n = min(len(units), n * 2)
    return units


class _Fix:
    """One fix, in its scratch copy (folder: the project before the step, with the step's tests)."""

    def __init__(self, p, step, red, ws, folder, fixed, names):
        from mind import worker, workspace
        from tools import files

        self.p, self.step, self.red, self.ws, self.folder = p, step, red, ws, folder
        self.command = workspace.check_command(p["check_cmd"]) if p["check_cmd"] else ""
        self.runs, self.until = 0, time.monotonic() + SECONDS
        # the copy's path never shows: the example is about the project
        self.shown = files._display(ws)
        self.paths = [(folder, ws), (files._display(folder), self.shown)]

        changed = []
        for name in names:
            a, b = os.path.join(folder, name), os.path.join(fixed, name)
            if os.path.isfile(a) and os.path.isfile(b):
                with open(a, "rb") as f, open(b, "rb") as g:
                    if f.read() == g.read():
                        continue
            changed.append(name)
        # the check's own script counts as a test here: changing it till it passes is never the lesson
        words = {os.path.basename(w) for w in p["check_cmd"].split()} if p["check_cmd"] else set()
        tests = {n for n in changed if worker._TEST_FILE.search(n)
                 or os.path.basename(n) in words and re.search(r"test|check|spec|verify", os.path.basename(n), re.I)}
        for name in tests:                            # judged by the tests the fix was made for
            _put(os.path.join(folder, name), _text(os.path.join(fixed, name)))
        self.old, self.new = {}, {}
        for name in changed:
            if name in tests or name == "AGENTS.md":
                continue
            self.old[name], self.new[name] = _text(os.path.join(folder, name)), _text(os.path.join(fixed, name))
            if self.new[name] is None:
                raise Skip("it was fixed by deleting a file")

    # -- running the check -------------------------------------------------------
    def _pages(self):
        """The project's page tests, or []."""
        from tools import page

        try:
            with open(os.path.join(self.folder, page.PAGES_FILE), encoding="utf-8") as f:
                tests = json.load(f)
        except (OSError, ValueError):
            return []
        tests = [tests] if isinstance(tests, dict) else tests
        return [t for t in tests if isinstance(t, dict) and t.get("page")][:20] if isinstance(tests, list) else []

    def _open(self, test, watch=()):
        """(what try_page says of one page test here, did it pass)."""
        from tools import page

        full = os.path.realpath(os.path.join(self.folder, str(test["page"])))
        out = page.open_page("file://" + full, self.folder, test.get("steps"), watch or test.get("watch"), test.get("expect"))
        return page._report(os.path.join(self.shown, str(test["page"])), out, False)

    def _passes(self, whole=True):
        """Does it pass now: the whole check, or only what was failing."""
        from mind import worker, workspace

        self.runs += 1
        if whole:
            return workspace.run_check(self.p["check_cmd"] or "true", self.folder, timeout=worker._check_timeout())[0] == 0
        if self.command and workspace.run(self.command, self.folder, timeout=worker._check_timeout())[0] != 0:
            return False
        return self.failing is None or self._open(self.failing)[1]

    def _set(self, texts):
        for name in self.old:
            _put(os.path.join(self.folder, name), texts.get(name, self.old[name]))

    def example(self):
        from mind import workspace
        from tools import page

        if not self.old:
            raise Skip("only a test was changed, not the code")
        n = self.step["n"]
        _say(f"step {n}: checking that it was broken")
        pages = self._pages()
        if pages and not page.ready()[0]:
            raise Skip(f"its page tests can't run here ({page.ready()[1]})")
        if self._passes():
            raise Skip("only a test was changed: the code before it passes the same tests")
        self.command_fails = bool(self.command) and workspace.run(self.command, self.folder)[0] != 0
        self.failing = None if self.command_fails else next((t for t in pages if not self._open(t)[1]), None)
        if self.command_fails and not workspace.sandbox_ok()[0]:
            raise Skip(f"its check can't be run boxed in here: {workspace.sandbox_ok()[1]}")
        if not self.command_fails and self.failing is None:
            raise Skip("what failed then doesn't fail now")
        self._set(self.new)
        if not self._passes():
            raise Skip("the fixed version doesn't pass the check here")

        need = self._cut()
        self._set({})
        return self._keep(*self._replay(need))

    def _cut(self):
        """{file: its text with only what the fix needed}."""
        units = [(name, u) for name in self.old for u in
                 (pieces(self.old[name], self.new[name]) if self.old[name] is not None else [None])]
        whole = len(units)
        seen = {}

        def texts(chosen):
            out = {}
            for name in self.old:
                mine = [u for f, u in chosen if f == name]
                if mine:
                    out[name] = self.new[name] if mine == [None] else rebuilt(self.old[name], mine)
            return out

        def works(chosen):
            key = tuple((f, u and (u[0], u[1], tuple(u[2]))) for f, u in chosen)
            if key not in seen:
                if self.runs >= RUNS or time.monotonic() > self.until:
                    return False                      # far enough: what's left is kept as it is
                _say(f"step {self.step['n']}: finding what mattered ({len(chosen)} of {whole} lines, run {self.runs})")
                self._set(texts(chosen))
                seen[key] = self._passes(whole=False)
            return seen[key]

        chosen = smallest(units, works)
        self._set(texts(chosen))
        if len(chosen) < whole and not self._passes():
            chosen = units                            # it needed more than the failing part shows
        self.kept, self.whole = len(chosen), whole
        return texts(chosen)

    # -- the short way there -----------------------------------------------------
    def _real(self, text):
        for copy, project in self.paths:
            text = text.replace(copy, project)
        return text

    def _call(self, name, **args):
        """Run a tool in the copy, and keep the call and what it gave as if in the project."""
        import tools

        here = {k: v.replace(self.shown, self.folder, 1) if isinstance(v, str) and k in ("path", "folder") else v
                for k, v in args.items()}
        self._keep_call(name, args, tools.call(name, json.dumps(here)))
        return self.rounds[-1]["content"]

    def _keep_call(self, name, args, result):
        call = f"call_{len(self.rounds) // 2 + 1}"
        self.rounds += [
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": call, "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]},
            {"role": "tool", "tool_call_id": call, "name": name, "content": self._real(str(result))}]

    def _check_call(self):
        """Run what fails, the way a step would: the command, or the page test."""
        if self.command_fails:
            return self._call("run_command", command=self.command, folder=self.shown)
        watch = self._watched()
        args = {"page": os.path.join(self.shown, self.failing["page"]), "steps": self.failing.get("steps") or [],
                **({"watch": watch} if watch else {}), "expect": self.failing.get("expect") or []}
        self._keep_call("try_page", args, self._open(self.failing, watch)[0])
        return self.rounds[-1]["content"]

    def _watched(self):
        """The values the steps looked at on this page while it was broken."""
        found = list(self.failing.get("watch") or [])
        for s in self.red + [self.step]:
            for c in (c for r in s.get("trace") or [] for c in r.get("calls") or []):
                if c.get("name") != "try_page":
                    continue
                try:
                    a = json.loads(c.get("args") or "{}")
                except ValueError:
                    continue
                if os.path.basename(str(a.get("page"))) == os.path.basename(self.failing["page"]):
                    found += [w for w in a.get("watch") or [] if isinstance(w, str)]
        return list(dict.fromkeys(found))[:6]

    def _replay(self, need):
        """(what was asked, the rounds, the answer): the fix made again, the short way."""
        from core import turnctx

        self.rounds = []
        _say(f"step {self.step['n']}: making the fix again, the short way")
        with turnctx.begin(source="job:collect", private=False, job="collect", workspace=self.folder):
            before = self._check_call()
            for i, name in enumerate(sorted(need, key=lambda n: self.old[n] is None)):
                self._change(name, need[name], before if not i else "")
            after = self._check_call()
        if not self._passes():
            raise Skip("made again, the fix doesn't pass the check")
        if after == before:
            raise Skip("the check says the same before and after")
        asked = (f"The check for {self.p['title']} fails. Find out why and fix it, and change as little as you can.\n"
                 f"Folder: {self.shown}\n" + (f"Check command: {self.command}\n" if self.command else "")
                 + "What it says:\n" + self._failure(before))
        what = "; ".join(self._what(name, need[name]) for name in need)
        return asked, self.rounds, f"Fixed: {what}. The check passes now."

    def _failure(self, text):
        """The lines of the failing run that say what's wrong."""
        if self.command_fails:
            said = re.search(r"--- output ---\n(.*)\n--- end ---", text, re.S)
            return (said.group(1) if said else text)[-1200:].strip()
        steps = ", ".join(self.failing.get("steps") or [])
        bad = [x.strip() for x in text.split("\n") if x.rstrip().endswith(": NO")]
        errors = re.search(r"Errors thrown:\n((?:  .+\n)+)", text)
        return "\n".join([f"{self.failing['page']}" + (f", after {steps}" if steps else "") + ":"]
                         + ([x.strip() for x in errors.group(1).strip().split("\n")] if errors else []) + bad)

    def _what(self, name, text):
        """What the change to one file came to, in a few words."""
        if self.old[name] is None:
            return f"{name} was missing, and now it's there"
        a, b = self.old[name].split("\n"), text.split("\n")
        said = []
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            was, now = " ".join(" ".join(a[i1:i2]).split()), " ".join(" ".join(b[j1:j2]).split())
            if tag == "equal" or was == now:
                continue
            was, now = (x if len(x) <= 160 else x[:157] + "..." for x in (was, now))
            said.append(f"`{was}` is now `{now}`" if was and now else f"added `{now}`" if now else f"took out `{was}`")
        return f"in {name}, " + (", ".join(said[:4]) + (f" and {len(said) - 4} more changes" if len(said) > 4 else "")
                                 if said else "the spacing")

    def _change(self, name, target, clue):
        """Find the place in one file, look at it, and make the change."""
        path = os.path.join(self.shown, name)
        if self.old[name] is None:
            if not self._call("write_file", path=path, content=target).startswith("Wrote"):
                raise Skip(f"{name} couldn't be written")
            return
        lines = self.old[name].split("\n")
        where = [i1 for tag, i1, _i2, _j1, _j2 in
                 difflib.SequenceMatcher(None, lines, target.split("\n"), autojunk=False).get_opcodes() if tag != "equal"]
        self._look(name, path, lines, where, clue)
        for _ in range(40):
            now = _text(os.path.join(self.folder, name))
            if now == target:
                return
            find, replace = self._edit(now, target)
            if not self._call("edit_file", path=path, find=find, replace=replace).startswith("Edited"):
                raise Skip("the edit couldn't be made again")
        raise Skip("the edit couldn't be made again")

    @staticmethod
    def _edit(now, target):
        """(find, replace) for the first difference: whole lines, enough of them to be the only ones."""
        a, b = now.split("\n"), target.split("\n")
        _tag, i1, i2, j1, j2 = next(o for o in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
                                    if o[0] != "equal")
        while True:
            find = "\n".join(a[i1:i2])
            if find.strip() and now.count(find) == 1:
                return find, "\n".join(b[j1:j2])
            if i1 == 0 and i2 == len(a):
                return find, "\n".join(b[j1:j2])
            if i1 > 0:
                i1, j1 = i1 - 1, j1 - 1
            if i2 < len(a) and not (find.strip() and now.count("\n".join(a[i1:i2])) == 1):
                i2, j2 = i2 + 1, j2 + 1

    def _look(self, name, path, lines, where, clue):
        """From what the check said to the place, by names: one it mentions, and where that leads
        doesn't show the place, one that both have. With no such name, by the file's outline."""
        if len(lines) > 4 * AROUND:
            route = self._route(lines, where, clue) if clue else []
            for term in route:
                self._call("search_files", text=term, path=self.shown, files=name)
            if clue and not route:
                self._call("code_outline", path=path)
        spans = []
        for i in where:
            a, b = max(1, i + 1 - AROUND), min(len(lines), i + 1 + AROUND)
            if spans and a <= spans[-1][1] + 1:
                spans[-1][1] = b
            else:
                spans.append([a, b])
        for a, b in spans[:4]:
            self._call("read_file", path=path, **({"part": f"{a}-{b}"} if len(lines) > 4 * AROUND else {}))
            if len(lines) <= 4 * AROUND:
                break

    @staticmethod
    def _route(lines, where, clue):
        """The names to search for, one or two, or []."""
        def names(text):
            full = [n for n in _NAME.findall(text) if n.lower() not in _COMMON and len(n) > 2]
            return list(dict.fromkeys(full + [n.split(".")[-1] for n in full if "." in n and len(n.split(".")[-1]) > 2]))

        def hits(term):
            rx = re.compile(r"(?<![\w$])" + re.escape(term) + r"(?![\w$])")
            return [i for i, x in enumerate(lines) if rx.search(x)]

        near = {j for i in where for j in range(i - FAR, i + FAR + 1)}
        changed = names("\n".join(x for near_by in (0, 1) for i in where     # on the line, then beside it
                                  for x in lines[max(0, i - near_by):i + 1 + near_by]))
        second = []
        for term in names(clue):
            found = hits(term)
            if not 0 < len(found) <= HITS:
                continue
            if near & set(found):
                return [term]
            around = "\n".join(lines[j] for i in found for j in range(max(0, i - FAR), min(len(lines), i + FAR + 1)))
            both = next((n for n in changed if n in names(around) and len(hits(n)) <= HITS and near & set(hits(n))), None)
            if both and not second:
                second = [term, both]
        return second

    # -- the example -------------------------------------------------------------
    def _keep(self, asked, rounds, reply):
        import tools
        from core import turnctx
        from llm import prompts

        with turnctx.begin(source="job:collect"):
            # private=False: the prompt a background work step runs with (llm/turns.py)
            system = prompts.turn_prompt(asked, [], private=False)[0]
            specs = tools.specs(only=TOOLS)
        real = sum(len(r.get("calls") or []) for s in self.red + [self.step] for r in s.get("trace") or [])
        return dataset.add_fix(
            system=system, asked=asked, rounds=rounds, tools=specs, reply=reply,
            fix={"project": self.p["id"], "title": self.p["title"], "step": self.step["n"], "commit": self.step["commit"],
                 "steps": len(self.red) + 1, "calls": real, "lines": self.kept, "of": self.whole})
