"""Tool output too big for the prompt: kept whole in a file, a preview sent.

A command that prints ten thousand lines, a log, a big file: sending all
of it fills the model's context and pushes out the conversation; cutting
it loses the part that mattered. So the whole of it is written to
agent/tool-output/, and the prompt gets the start, the end and where the
rest is. The model reads more with read_file (part: lines like 200-400)
or search_files, like any file.

The folder keeps the newest KEEP files and nothing older than KEEP_DAYS;
it's yours to look in too. Nothing goes there from a stream-chat or
Discord turn: their output isn't kept anywhere.
"""
import os
import re
import time

import config
from core import logbook
from core import turnctx

KEEP = 60
KEEP_DAYS = 7
PREVIEW_HEAD = 0.6         # of the preview: the start; the rest is the end, where errors usually are


def folder():
    return os.path.join(config.AGENT_DIR, "tool-output")


def allowed():
    """Only your own turns keep output (and a project's own work)."""
    turn = turnctx.current()
    return bool(turn.private or turn.workspace)


def _prune(where):
    try:
        names = sorted(os.listdir(where))
    except OSError:
        return
    old = time.time() - KEEP_DAYS * 86400
    paths = [os.path.join(where, n) for n in names if n.endswith(".txt")]
    for i, p in enumerate(paths):
        try:
            if i < len(paths) - KEEP or os.path.getmtime(p) < old:
                os.remove(p)
        except OSError:
            pass


def save(name, text):
    """Write text whole; its path, or '' when it can't (or mustn't) be kept."""
    if not allowed():
        return ""
    where = folder()
    slug = re.sub(r"[^\w.-]+", "-", str(name or "output"))[:40].strip("-") or "output"
    path = os.path.join(where, f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000000:06d}-{slug}.txt")
    try:
        os.makedirs(where, exist_ok=True)
        with open(path, "w", encoding="utf-8", errors="replace") as f:
            f.write(text)
    except OSError as e:
        logbook.warn("spill", "couldn't keep %s's output: %s", name, e)
        return ""
    _prune(where)
    return path


def keep_file(name, source):
    """A file already written (a command's whole output) moved into the
    folder; its new path, or ''."""
    if not allowed():
        return ""
    where = folder()
    slug = re.sub(r"[^\w.-]+", "-", str(name or "output"))[:40].strip("-") or "output"
    path = os.path.join(where, f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000000:06d}-{slug}.txt")
    try:
        os.makedirs(where, exist_ok=True)
        os.replace(source, path)
    except OSError:
        try:
            import shutil

            shutil.move(source, path)
        except OSError as e:
            logbook.warn("spill", "couldn't keep %s's output: %s", name, e)
            return ""
    _prune(where)
    return path


def shown(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home + os.sep) else path


def where_note(path, total_chars, total_lines):
    """The line that tells the model where the rest is."""
    return (f"[the whole output, {total_lines} lines ({total_chars} characters), is saved in {shown(path)}: "
            "read parts of it with read_file (part: lines like 200-400) or search it with search_files]")


def preview(text, limit):
    """The start and the end of text, cut on line ends, in about limit characters."""
    if len(text) <= limit:
        return text
    head_n = int(limit * PREVIEW_HEAD)
    head = text[:head_n]
    head = head[:head.rfind("\n")] if "\n" in head[head_n // 2:] else head
    tail = text[-(limit - len(head)):]
    tail = tail[tail.find("\n") + 1:] if "\n" in tail[:len(tail) // 2] else tail
    skipped = len(text) - len(head) - len(tail)
    return f"{head}\n[... {skipped} characters not shown here ...]\n{tail}"


def fit(name, text, limit):
    """A tool's result for the prompt: as it is when it fits, else a preview
    and where the whole of it was saved (or, when it can't be kept, the
    preview alone, saying so)."""
    if len(text) <= limit:
        return text
    path = save(name, text)
    lines = text.count("\n") + 1
    if not path:
        return preview(text, limit) + f"\n[{len(text)} characters in all; the middle isn't shown]"
    logbook.info("spill", "%s: %d characters kept in %s", name, len(text), path)
    return preview(text, limit) + "\n" + where_note(path, len(text), lines)
