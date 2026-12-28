"""Session-wide switches for the conversation engine.

Part of the llm package (it was one llm.py); see llm/__init__.py.
"""

from config import TOOLS_ENABLED

# Flipped off for the rest of the session the first time LM Studio
# rejects a tools payload, so a model without a tool template falls back
# to the old keyword triggers instead of erroring on every turn.
_tools_supported = TOOLS_ENABLED


def tools_active():
    return _tools_supported


# Turns that aren't your conversation keep their tools in roleplay mode:
# her own reminders, tasks and alarms firing, and jobs and games.
_NOT_CONVERSATION = ("reminder", "task", "alarm")


def roleplay():
    """Roleplay mode (tools.roleplay) for this turn: on, and the turn is your
    conversation with her (typed, said, from a station or a touch), not a
    job, a game, a reminder firing or stream chat. Such a turn goes without
    tools but her clothes' and toys', without the tool nudge and its worked example.

    2026-12-02: a scene kept turning into "your code, your servers, our
    midnight debugging session" - forty lines about files and reminders in
    front of every reply pull a 9B toward work."""
    import config
    from core import turnctx

    if not getattr(config, "TOOLS_ROLEPLAY", False):
        return False
    turn = turnctx.current()
    return bool(turn.private) and not turn.job and turn.source not in _NOT_CONVERSATION
