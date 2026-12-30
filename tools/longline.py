"""A line too long to show whole: minified JavaScript or CSS, or data saved on one line.

read_file reads by lines, so what's past the start of a line like that can't be reached with it. Until
2026-12-29 the start was handed over with nothing to say it was cut. The model hears the same thing when
it reads, edits or replaces such a file: what it has seen, and the command that makes a readable copy.
"""
import importlib.util
import os
import shlex
import shutil
import subprocess
import sys

from core import turnctx

MARGIN = 900               # characters of a result kept for the heading and the note
_CODE = {".js": "js", ".mjs": "js", ".cjs": "js", ".css": "css", ".json": "json", ".map": "json", ".webmanifest": "json"}


def room():
    """Characters of one line that can be shown: read_file's limit, or less with a small context window."""
    from llm import compact

    from . import files

    return min(files.MAX_PROMPT_CHARS, compact.result_limit() - MARGIN)


def first(text):
    """The number of the first line that can't be shown whole, or 0."""
    from . import files

    most = room()
    return next((n for n, x in enumerate(files.lines_of(text), 1) if len(x) > most), 0)


def command(full):
    """The run_command line that writes a readable copy beside the file, or '' when there's none for it."""
    stem, ext = os.path.splitext(full)
    kind = _CODE.get(ext.lower())
    if not kind:
        return ""
    copy = f"{stem}.readable{ext}"
    boxed = False
    if turnctx.current().workspace:
        from mind import workspace

        boxed = workspace.sandbox_ok()[0]
    python = "python3" if boxed else sys.executable
    if kind == "json":
        argv = [python, "-m", "json.tool", full, copy]
    else:
        package = f"{kind}beautifier"
        if importlib.util.find_spec(package) is None:
            return ""
        script = "" if boxed else shutil.which(f"{kind}-beautify", path=os.path.dirname(sys.executable))
        argv = [*([script] if script else [python, "-c", f"import {package}; {package}.main()"]), full]
    join = subprocess.list2cmdline if os.name == "nt" else shlex.join
    line = join(argv)
    if kind != "json":
        line += " > " + join([copy])                 # css-beautify takes -o and writes nothing
    if boxed and kind != "json":
        line = f"PYTHONPATH={workspace.BEAUTIFY_IN_BOX} {line}"
    return line


def note(full, text, number, line, shown=0):
    """What the model is told about line number of text, which is line. The line itself is passed in:
    the caller has it already, and the overwrite check keeps a \r on the end of a line that the others don't."""
    from . import files

    length = len(line)
    said = (f"[Line {number} of {files._display(full)} is {length:,} characters long."
            + (f" Only the first {shown:,} are shown." if shown else ""))
    if length < len(text) / 2:                       # one long line in an ordinary file: a picture, a table
        return said + " Use run_command to search it or change it.]"
    make = command(full)
    return (said + " The file is minified or was saved as one long line. If it was made from a source file, change the "
              "source file instead. "
            + (f"To read it, make a readable copy with run_command: {make}" if make else
               "If there is no source file, use run_command to search it or change it.") + "]")
