"""Every /command typed at the desk, one module per area.

    app        /clear /retry /keys /mode /scroll /mouse /log /help
    reminders  /reminders /cancel /alarms /alarm /snooze /when /repair
    settings   /settings /connections /preset /set /tools /tooltest /context /allow /mcp /plugins
    voice      /look /mic /voice /barge /hear /wake
    life       /mood /coffee /read /freetime /doze /plushie /music /situation
    portrait   /monitor /holo /outfit /lights /portrait ...
    memory     /facts /thoughts /memory /reflect /lessons /skills /projects /knowledge /episodes
    people     /camera /presence /people
    patches    /good /fix /unrate /examples /patches (her patches and their examples)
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
    return False
