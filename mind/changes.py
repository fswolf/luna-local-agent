"""What the agent itself changed in a folder, so only that is taken back.

An undo used to put the whole folder back: a background step that broke the check, or a chat turn you
didn't want, took with it whatever else had changed meanwhile, your own typing in an editor included.

Ops brackets each call that can change files (a write, an edit, a command) with two snapshots of the
folder, git trees that touch neither your branch nor your index (mind/coding.py). What differs between
the two is the call's; what differs between one call and the next is someone else's.

move() is the one way files are put back: it takes the paths that differ between two trees from the
first one's version to the second one's, in the folder as it is now. A file nobody else touched is
simply swapped. One that also has other changes is merged (git merge-file), which keeps them. When the
two are in the same lines there's no telling them apart: the file is left as it is and named.
"""
import os
import re
import shlex
import time

from core import logbook

_ID = re.compile(r"[0-9a-f]{40,64}")
ALL = 50_000_000           # characters of git's output: a list of files must never be cut

working = {}               # {folder: Ops} of the work step running there (mind/worker.py)


def tree(ws, gitdir):
    """The folder as it is, as a git tree (ignored files left out): its id, or ''."""
    from mind import coding

    with coding._Index(gitdir) as index:
        ok, out = coding._git(ws, "add -A -- .", index.env())
        if not ok:
            logbook.warn("coding", "snapshot: git add failed in %s: %s", ws, out.strip()[-200:])
            return ""
        ok, out = coding._git(ws, "write-tree", index.env())
        index.keep()
    return out.strip() if ok and _ID.fullmatch(out.strip()) else ""


def tree_of(ws, commit):
    """A commit's tree, or ''."""
    from mind import coding

    ok, out = coding._git(ws, f"rev-parse -q --verify {shlex.quote(commit + '^{tree}')} 2>/dev/null")
    return out.strip() if ok and _ID.fullmatch(out.strip()) else ""


def _between(ws, a, b):
    """{path: (its blob in a, its blob in b)}, '' where it isn't there. None when git can't say."""
    from mind import coding

    ok, out = coding._git(ws, f"diff-tree -r -z --no-renames --no-abbrev {a} {b}", limit=ALL)
    if not ok:
        return None
    parts, found = out.split("\0"), {}
    for head, path in zip(parts[::2], parts[1::2]):
        f = head.lstrip(":").split()
        if len(f) >= 5:
            found[path] = tuple("" if not int(x, 16) else x for x in f[2:4])
    return found


def move(ws, gitdir, a, b, only=None):
    """Take what differs between trees a and b from a's version to b's, in the folder as it is now.
    The paths left alone because someone else changed the same lines; None when nothing could be done."""
    from mind import coding

    wanted = _between(ws, a, b)
    now = tree(ws, gitdir)
    other = _between(ws, a, now) if now else None         # what isn't a's version any more
    if wanted is None or other is None:
        return None
    if only is not None:
        wanted = {p: v for p, v in wanted.items() if p in only}
    swap, left = [], []
    for path, (old, new) in wanted.items():
        here = other[path][1] if path in other else old
        if here == new:
            continue
        if path not in other:
            swap.append((path, new))
        elif not (old and new and here and _merge(ws, gitdir, path, old, new)):
            left.append(path)
    back = [p for p, new in swap if new]
    if back:
        with coding._Index(gitdir, seed=False) as index:
            names = index.path + ".paths"
            try:
                with open(names, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
                    f.write("".join(p + "\0" for p in back))
                ok, out = coding._git(ws, f"read-tree {b}", index.env())
                if ok:
                    ok, out = coding._git(ws, f"checkout-index -f -z --stdin < {shlex.quote(names)}", index.env())
            finally:
                if os.path.exists(names):
                    os.remove(names)
        if not ok:
            logbook.warn("coding", "couldn't put files back in %s: %s", ws, out.strip()[-200:])
            left += back
    for path, new in swap:
        if not new:
            coding._remove_made(ws, path)
    return left


def _merge(ws, gitdir, path, old, new):
    """A file that is old plus someone's changes, made new plus those changes. False when they
    overlap (or it isn't text), and then it's not touched."""
    from mind import coding

    full = os.path.join(ws, path)
    if os.path.islink(full):
        return False
    t = os.path.join(gitdir, f"luna-merge-{os.getpid()}-{time.monotonic_ns()}")
    q, here = {k: shlex.quote(f"{t}.{k}") for k in ("old", "new", "out")}, shlex.quote("./" + path)
    try:
        ok, _out = coding._git(ws, f"cat-file blob {old} > {q['old']} && git cat-file blob {new} > {q['new']} && "
                                   f"git merge-file -p {here} {q['old']} {q['new']} > {q['out']} 2>/dev/null && "
                                   f"cat {q['out']} > {here}")
    finally:
        for k in q:
            try:
                os.remove(f"{t}.{k}")
            except OSError:
                pass
    return ok


class Ops:
    """The changes one turn or work step makes in a folder: pairs of trees, before and after."""

    def __init__(self, ws, gitdir):
        self.ws, self.gitdir = ws, gitdir
        self.pairs = []
        self.lost = not gitdir           # a snapshot failed: what's whose can't be told
        self._before = ""

    def before(self):
        self._before = "" if self.lost else tree(self.ws, self.gitdir)
        self.lost = self.lost or not self._before

    def after(self):
        """Did the call change anything? None when that can't be told."""
        a, self._before = self._before, ""
        b = tree(self.ws, self.gitdir) if a and not self.lost else ""
        if not b:
            self.lost = True
            return None
        if a == b:
            return False
        if self.pairs and self.pairs[-1][1] == a:        # nobody else in between
            first = self.pairs.pop()[0]
            if first != b:                               # the same: it put its own change back
                self.pairs.append((first, b))
        else:
            self.pairs.append((a, b))
        return True

    def paths(self):
        """The files it changed."""
        return {p for a, b in self.pairs for p in (_between(self.ws, a, b) or ())}

    def diff(self, limit, context=1):
        """The changes as a git diff, with that many lines around each."""
        from mind import coding

        return "".join(coding._git(self.ws, f"-c core.quotepath=false diff-tree -r -p -U{context} --no-ext-diff --no-textconv --no-color {a} {b}", limit=limit)[1]
                       for a, b in self.pairs)

    def take_back(self):
        """Undo them, newest first, leaving everyone else's changes: the paths that couldn't be."""
        left = []
        for a, b in reversed(self.pairs):
            got = move(self.ws, self.gitdir, b, a)
            left += sorted(self.paths()) if got is None else got
        return sorted(set(left))
