"""Undo what installer/install.py added. Your data stays.

    python installer/uninstall.py [--yes]

Removes the launchers it made (the 'luna' command, the app-launcher
entry, the Start menu shortcut, luna.cmd / Luna.command), and - after
asking - the virtual environments it created inside this folder, the
kokoro-reader it cloned, and the Luna app's own folder (app/luna.sh and
the rest: uv, its Python and her packages). Never touched: agent/ (memory, mood, lessons),
history/, reminders/, config.json, your models. Delete the folder
yourself if you want those gone too.
"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIN = os.name == "nt"
STATE = os.path.join(ROOT, "install.json")
YES = "--yes" in sys.argv or "-y" in sys.argv


def ask(q, default=False):
    """Yes or no. Enter takes the default; anything that isn't y, yes, n or
    no is asked again (a stray key used to count as no)."""
    if YES:
        return default
    while True:
        try:
            a = input(f"{q} [{'Y/n' if default else 'y/N'}] ").strip().lower()
        except EOFError:
            return default
        if not a:
            return default
        if a in ("y", "yes", "n", "no"):
            return a.startswith("y")
        print(f"  y or n (Enter is {'yes' if default else 'no'})")


def gone(path, what):
    try:
        if os.path.islink(path) or os.path.isfile(path):
            os.remove(path)
        elif os.path.isdir(path):
            shutil.rmtree(path)
        else:
            return
        print(f"  removed {what}: {path}")
    except OSError as e:
        print(f"  couldn't remove {path}: {e}")


def app_dir():
    """The Luna app's folder (app/bootstrap.py data_dir), whether or not it's there."""
    if WIN:
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local"), "Luna")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/Luna")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "luna")


def main():
    try:
        with open(STATE, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    cmd = s.get("command")
    if cmd and os.path.islink(cmd) and os.path.realpath(cmd).startswith(ROOT):
        gone(cmd, "the luna command")
    for key, what in (("desktop", "app launcher entry"), ("shortcut", "Start menu shortcut")):
        if s.get(key):
            gone(s[key], what)
    gone(os.path.join(ROOT, "luna.cmd"), "launcher")
    pointer = os.path.join(app_dir(), "luna-folder")      # the desktop app running this install
    try:
        with open(pointer, encoding="utf-8") as f:
            if os.path.realpath(f.readline().strip()) == os.path.realpath(ROOT):
                gone(pointer, "the desktop app's link to this install")
    except OSError:
        pass
    gone(os.path.join(ROOT, "Luna.command"), "launcher")

    v = s.get("venv")
    app = app_dir()
    if v and os.path.realpath(v).startswith(os.path.realpath(app) + os.sep):
        v = None                   # the app's own: it goes with the app's folder, below
    if v and os.path.realpath(v).startswith(ROOT + os.sep):
        if ask(f"Remove Luna's Python environment ({v}, a few GB)?", True):
            gone(v, "environment")
    elif v:
        print(f"  left alone: {v} (it was there before the installer)")

    k = s.get("kokoro_dir")
    if k and os.path.isdir(k) and s.get("voice", {}).get("mode") == "managed":
        if ask(f"Remove kokoro-reader ({k})? Other apps may use it.", False):
            gone(k, "kokoro-reader")

    if os.path.isdir(app) and ask(f"Remove the Luna app's folder ({app}: uv, its Python and her "
                                  "packages, a few GB)?", True):
        gone(app, "the Luna app's folder")

    gone(STATE, "install record")
    print("Done. Your memory, history and settings are still in", ROOT)


if __name__ == "__main__":
    main()
