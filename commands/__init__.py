"""Every /command typed at the desk, one module per area.

    app        /clear /retry /keys /mode /scroll /mouse /log /help
    reminders  /reminders /cancel /alarms /alarm /snooze /when /repair
    settings   /settings /connections /preset /set /roleplay /tools /tooltest /context /allow /mcp /plugins
    voice      /look /mic /voice /barge /hear /wake
    life       /mood /nightstand /coffee /read /plushie /freetime /doze /music /situation
    portrait   /monitor /holo /outfit /lights /portrait ...
    memory     /facts /thoughts /memory /reflect /lessons /skills /projects /knowledge /episodes
    people     /camera /presence /people
    patches    /good /fix /unrate /examples ... /patches /eval (her patches, their examples, the eval set)
    plugins    /<plugin name> ... (last, so a core command always wins)

Each module has handle(text) -> True when the text was one of its
commands. main.handle_input asks them in turn; anything none of them takes
is a message for her.

They were one 1,400-line function in main.py. That shape had a trap in
it: a module imported anywhere inside the function was local to all of it,
and /settings crashed on a variable the /camera branch had shadowed.
"""
from types import SimpleNamespace

# What main.py knows that the commands need: set once, by setup().
ctx = SimpleNamespace(model=None, socket_path=None)


def setup(model, socket_path=None):
    ctx.model = model
    ctx.socket_path = socket_path


def handle(text):
    """True if text was a command (it has run). Never for a plain message."""
    import ui

    with ui.answering():        # what it prints is what you asked for: shown open
        return _handle(text)


def _handle(text):
    from . import app, life, memory, patches, people, plugins, portrait, reminders, settings, voice
    import ui

    for area in (app, reminders, settings, voice, life, portrait, memory, people, patches, plugins):
        try:
            if area.handle(text):
                return True
        except Exception as e:
            # Typed input is also guarded in ui.app.submit(); this covers the
            # other ways in (a remote, a plugin) so a failing command is a
            # line in the conversation, never a traceback over the screen.
            from core import logbook

            logbook.exception("commands", "%s failed", text.split()[0] if text.split() else text)
            ui.add_message("system", f"{(text.split() or [text])[0]} failed: {e}")
            return True
    return _not_for_her(text)


def _not_for_her(text):
    """A command's own name with words it doesn't know ("/mcp city" before
    /mcp took a name) went to her as a message, and she answered as if it
    had done something. Said here instead. A path or anything else starting
    with / isn't a command's name, so it still reaches her."""
    word = text.split()[0].lower() if text.startswith("/") and text.split() else ""
    if not word or word == text.strip().lower() or word not in _names():
        return False
    import ui

    ui.add_message("system", f"{word} doesn't take \u201c{text[len(word):].strip()}\u201d - /help shows what it does.")
    return True


def _names():
    """Every command's name, from the help (ui/help.py), so the list is never kept twice."""
    try:
        from ui import help as helptext

        return {str(key).split()[0].lower() for _title, rows in helptext.sections() for key in
                [r[0] for r in rows if not isinstance(r, str)] if str(key).startswith("/")}
    except Exception:
        return set()
