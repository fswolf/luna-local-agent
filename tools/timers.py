"""Kitchen timers (life/timers.py): named, several at once, ringing until stopped."""
from . import tool


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except ValueError as e:
        return f"{e}."


@tool(
    "set_timer",
    "Start a countdown timer: 'set a timer for 10 minutes', 'pasta timer, 8 minutes'. Several can run at "
    "once, each by its name. It rings until the user stops it. With add=true, adds time to a running "
    "one ('two more minutes on the eggs'). For a time of day, or anything past a day, use set_reminder "
    "or set_alarm instead.",
    {"duration": {"type": "string", "description": "How long, in the user's words: '10 minutes', '1h30m', '90 seconds', '4:30'."},
     "name": {"type": "string", "description": "What it's for, in a word or two: 'pasta', 'laundry'. Leave out if they didn't say."},
     "add": {"type": "boolean", "description": "true to add the duration to the timer with this name instead."}},
    required=("duration",),
)
def _set_timer(duration, name=None, add=False):
    from life import timers

    return _run(timers.start_timer, duration, name or "timer", add=bool(add))


@tool(
    "check_timers",
    "How long is left on the running timers, or on one: 'how long on the pasta?'",
    {"name": {"type": "string", "description": "One timer's name. Leave out for all of them."}},
)
def _check_timers(name=None):
    from life import timers

    return _run(timers.describe, name)


@tool(
    "cancel_timer",
    "Cancel a running timer by name, or all of them ('all'). To silence one that's ringing, the user "
    "says stop or presses the stop key; that isn't this.",
    {"name": {"type": "string", "description": "The timer's name, or 'all'. Leave out when only one is running."}},
)
def _cancel_timer(name=None):
    from life import timers

    return _run(timers.cancel, name)
