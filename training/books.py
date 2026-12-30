#!/usr/bin/env python3
"""Drop books on this and they turn into text for a style patch.

Drop .epub files, or a folder of them, on this file. Or run it and drag them
into the window:

    python3 training/books.py

Each one becomes "Title - Author.txt" in OUT, ready for
training/train.sh style novels. Only the story goes in: the copyright page and
the contents before it, and the acknowledgements and "about the author" after
it, are left out. The books themselves aren't touched. Locked (DRM) books and
.mobi/.azw files can't be read.
"""
import os
import re
import shlex
import shutil
import subprocess
import sys
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "agent", "dataset", "style", "novels")     # the folder's name is the style's name

sys.path.insert(0, ROOT)
from core import epub  # noqa: E402

# what comes after the story: only these are cut from the end (a last chapter called "Map" stays)
_BACK = re.compile(r"(also by|other books|books by|by the same|copyright|praise for|acknowledg\w*"
                   r"|about the (author|publisher)|back ?matter)\b", re.I)
# other ebooks a folder can hold: named as left out, not passed over
_OTHER = (".mobi", ".azw", ".azw3", ".kfx", ".pdf")


def story(path):
    """(file name, text) of a book."""
    book = epub.open_book(path)
    chapters = list(book.chapters[epub.first_chapter(book):])
    while chapters and _BACK.match(chapters[-1].title or ""):
        chapters.pop()
    name = " - ".join(x for x in (book.title, book.author) if x) or os.path.basename(path)[:-5]
    name = " ".join(re.sub(r'[/\\:*?"<>|\0]', " ", name).split()).strip(".")[:120]
    return f"{name}.txt", "\n\n".join(p for ch in chapters for p in ch.paragraphs)


def found(paths):
    """Every .epub in what was dropped: files, and folders searched all the way down."""
    for path in paths:
        path = os.path.expanduser(unquote(path[7:]) if path.startswith("file://") else path)
        if os.path.isdir(path):
            for folder, _dirs, files in os.walk(path):
                yield from (os.path.join(folder, f) for f in sorted(files) if f.lower().endswith((".epub",) + _OTHER))
        else:
            yield path


def convert(paths):
    """How it went, in words."""
    done, failed, taken = 0, [], set()
    os.makedirs(OUT, exist_ok=True)
    for path in found(paths):
        try:
            if not path.lower().endswith(".epub"):
                raise epub.BookError("only .epub can be read")
            name, text = story(path)
            if not text.strip():
                raise epub.BookError("no text in it")
            stem, n = name[:-4], 2
            while name in taken:                    # two books with the same title and author
                name, n = f"{stem} ({n}).txt", n + 1
            taken.add(name)
            with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
                f.write(text + "\n")
        except Exception as e:                      # one bad book doesn't stop the rest
            failed.append(f"{os.path.basename(path)}: {e}")
            print(f"  left out  {failed[-1]}")
        else:
            done += 1
            print(f"  {len(text.split()):>8,} words  {name}")
    said = f"{done} book{'' if done == 1 else 's'} converted" + (f", {len(failed)} left out" if failed else "")
    print(f"{said}. They're in {OUT}")
    return "\n".join([said, *failed[:5]])


def main():
    if sys.argv[1:]:
        said = convert(sys.argv[1:])
        if not sys.stdout.isatty() and shutil.which("notify-send"):      # dropped on the icon: no window to read
            subprocess.run(["notify-send", "Books to text", said], check=False)
        return
    while True:
        try:
            line = input("\nDrag books or a folder in here and press Enter (just Enter to quit): ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if not line:
            return
        convert(dropped(line))


def dropped(line):
    """The paths in what a drop typed into the window. Windows quotes a path only when it has a
    space and keeps its backslashes; Linux and Mac terminals quote or escape it the shell's way."""
    if os.path.exists(line):
        return [line]
    if os.name == "nt":
        return [a or b for a, b in re.findall(r'"([^"]+)"|(\S+)', line)]
    try:
        return shlex.split(line)
    except ValueError:                              # an apostrophe in a name that came in bare
        return [line]


if __name__ == "__main__":
    main()
