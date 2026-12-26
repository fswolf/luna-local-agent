"""write_file over a file the model hasn't seen all of.

A big file is read a part at a time, and older reads are cut from the prompt to make room
(llm/compact.py). A model that then writes "the whole file" writes the part it has in front of it,
and the rest is gone: 900 lines became 381 in a test, and all the result said was "Replaced".

So the old file is held against the prompt as it is at that moment (Turn.prompt): every line the new
text leaves out has to be there somewhere, in a read, a command's output, an edit, a message. What
isn't was never decided on, and the write is refused with the lines to read. Taking lines out on
purpose needs nothing more than having read them.

It holds in a project's folder, and for any file the prompt has a read of. Elsewhere a file nobody
read is replaced as before: a nightly job that writes its report over yesterday's.
"""
import json
import re

from core import turnctx
from . import files

# what goes in front of a line in the tools' results: read_file's number, search_files' path and number
_FRONT = re.compile(r"^(?:\s*\d+\||\S+?:\d+: )")
# llm/compact.py's note in place of a long argument. A model that copies it back would save it as the text
STUB = re.compile(r"<left out to make room: \d+ characters>")
SHORT = 4                  # characters: a shorter piece of an edit says nothing about the line it's in


def stub_in(name, arguments):
    """The argument that holds the note instead of the text it stands for, or ''. In edit_file's
    find it's fine: that's how one gets taken out of a file."""
    for key, value in arguments.items():
        if not isinstance(value, str) or key == "find":
            continue
        if STUB.fullmatch(value.strip()) or (name in ("write_file", "edit_file", "write_document") and STUB.search(value)):
            return key
    return ""


def _calls(message):
    for call in message.get("tool_calls") or ():
        fn = call.get("function") or {}
        try:
            args = json.loads(fn.get("arguments") or "{}") if isinstance(fn.get("arguments"), str) else fn.get("arguments")
        except ValueError:
            continue
        if isinstance(args, dict):
            yield fn.get("name"), args


def _in_front(messages):
    """(every line in the prompt, the pieces edits put in, the files read)."""
    lines, pieces, read = set(), set(), set()

    def take(text):
        for line in str(text).split("\n"):
            lines.add(line.strip())
            lines.add(_FRONT.sub("", line, count=1).strip())

    for m in messages:
        content = m.get("content")
        for part in content if isinstance(content, list) else [content]:
            take(part.get("text") or "" if isinstance(part, dict) else part or "")
        for name, args in _calls(m):
            for value in args.values():
                if isinstance(value, str):
                    take(value)
            if name == "edit_file":
                pieces.update(x.strip() for x in str(args.get("replace") or "").split("\n") if len(x.strip()) >= SHORT)
            elif name == "read_file":
                try:
                    read.add(files.resolve(args.get("path")))
                except files.Refused:
                    pass
    return lines, pieces, read


def _ranges(numbers):
    """[3, 4, 5, 9] as "3-5, 9", gaps of a few lines closed, the first few of them."""
    spans = []
    for n in numbers:
        if spans and n - spans[-1][1] <= 5:
            spans[-1][1] = n
        else:
            spans.append([n, n])
    shown = ", ".join(f"{a}-{b}" if a != b else str(a) for a, b in spans[:4])
    return shown + (f" and {len(spans) - 4} more places" if len(spans) > 4 else ""), spans


def refuse(full, shown, old, new):
    """Why new can't go over old yet, for the model, or ''."""
    turn = turnctx.current()
    if turn.prompt is None:
        return ""
    lines, pieces, read = _in_front(turn.prompt)
    if full not in read:
        from mind import coding

        if not turn.workspace and not coding.project_at(full):
            return ""
    kept = {x.strip() for x in new.split("\n")}
    lost = [i for i, x in enumerate((x.strip() for x in old.split("\n")), 1)
            if x and x not in kept and x not in lines and not any(p in x for p in pieces)]
    if not lost:
        return ""
    from llm import compact

    rows = old.split("\n")
    long = next((i for i in lost if len(rows[i - 1]) > compact.result_limit() - 200), 0)
    if long:
        return (f"Not written: line {long} of {shown} is too long to be shown whole, so nobody can say what this would "
                "delete. Change the file with edit_file instead.")
    where, spans = _ranges(lost)
    return (f"Not written: this would delete {len(lost)} line{'s' if len(lost) != 1 else ''} of {shown} that you don't have "
            f"in front of you, never read or cut to make room (line{'s' if len(lost) != 1 else ''} {where}). "
            "To change part of the file, use edit_file. To replace all of it, read those lines first "
            f"(read_file with part: {spans[0][0]}-{spans[0][1]}), then write it again.")
