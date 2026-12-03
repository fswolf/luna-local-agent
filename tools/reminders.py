"""Scheduling: reminders that speak once, alarms that keep going.

One free-text field for the time rather than a number, because
the model is good at repeating "next friday at 4" and bad at
turning it into minutes. timeutil.parse_when does the maths.
"""
from life import reminders
from core import timeutil

from . import tool


# ---------------------------------------------------------------------------
# Reminders
# ---------------------------------------------------------------------------
# Each firing is a model call, a message and speech, so "every second"
# would fill the screen until the app was closed.
_TOO_OFTEN = ("Error: repeats have to be at least a minute apart, so nothing was "
              "scheduled. Tell the user, and ask how often they actually want it.")

# One tool, one free-text field. This used to be two tools - one taking
# minutes, one taking a clock time - because small models fill in a
# polymorphic schema badly. That is still true, but the fix was the
# wrong way round: the model was being asked to *translate* ("in two
# days" -> 2880 minutes), which is exactly the arithmetic it gets wrong.
#
# Now it repeats the user's own timing words and timeutil.parse_when()
# does the work, so there is nothing left to choose between.
# 2026-12-03: "once a month, on the 1st at 4am, run the nuc-update.sh
# script" went to set_reminder twice, which can't read it and couldn't run
# a script anyway. A job takes a cron line, so the 1st of the month is easy
# there.
_MAYBE_A_JOB = (" If it's work to run on a schedule (one of the user's scripts, a regular check), "
                "that's schedule_job, with a cron line such as '0 4 1 * *' for 4am on the 1st of "
                "each month.")


@tool(
    "set_reminder",
    "Schedule a reminder. Pass the user's own timing words through "
    "unchanged - 'in ten minutes', 'tomorrow at 9', 'next friday', "
    "'every morning at 8', 'tonight'. Never convert them to a number "
    "and never calculate a date yourself. Running a script or doing work "
    "on a schedule is schedule_job, not this.",
    {
        "text": {
            "type": "string",
            "description": "What to remind the user about, in plain words, "
                           "without 'remind me to'.",
        },
        "when": {
            "type": "string",
            "description": "When it should fire, exactly as the user said "
                           "it. Repeats are fine: 'every 30 minutes', "
                           "'every monday at 9', 'daily at 7:30'.",
        },
    },
    required=("text", "when"),
)
def _set_reminder(text, when):
    due, repeat = timeutil.parse_when(when)

    if due is None:
        return (
            f"Couldn't read {when!r} as a time, so nothing was scheduled. "
            "Ask the user when they want it - do not guess a time." + _MAYBE_A_JOB
        )

    if timeutil.too_frequent(repeat):
        return _TOO_OFTEN

    return "Scheduled: " + reminders.describe(reminders.add(text, due, repeat))

# An alarm is the same schedule with a different delivery, so it is the
# same parser and the same store - but it gets its own tool rather than a
# `kind` parameter on set_reminder. A boolean flag is a choice the model
# has to make *after* it has already decided which tool to call, and that
# is the point at which small models stop reading the description. Two
# names it can match against the user's own word ("remind me" / "wake me")
# is a lookup, not a judgement.
@tool(
    "set_alarm",
    "Set a wake-up alarm. Use this instead of set_reminder when the user "
    "wants waking up or getting out of bed - 'wake me at 7', 'alarm for "
    "6:30am', 'get me up in the morning'. An alarm rings repeatedly with "
    "a tone until dismissed; a reminder is said once. Pass the user's own "
    "timing words through unchanged and never calculate a date yourself.",
    {
        "text": {
            "type": "string",
            "description": "Why they are getting up, in plain words - "
                           "'work', 'the gym', or just 'wake up' if they "
                           "didn't say.",
        },
        "when": {
            "type": "string",
            "description": "When it should ring, exactly as the user said "
                           "it. Repeats are fine: 'every weekday at 7:30', "
                           "'daily at 6'.",
        },
    },
    required=("text", "when"),
)
def _set_alarm(text, when):
    due, repeat = timeutil.parse_when(when, morning=True)

    if due is None:
        return (
            f"Couldn't read {when!r} as a time, so no alarm was set. "
            "Ask the user when they want waking - do not guess a time."
        )

    if timeutil.too_frequent(repeat):
        return _TOO_OFTEN

    return "Alarm set: " + reminders.describe(
        reminders.add(text, due, repeat, kind="alarm")
    )

# A task is the same schedule again, but it's hers to do when it comes
# due rather than something to tell the user: its own tool, for the same
# reason set_alarm is one (a name to match is easier than a flag to set).
@tool(
    "set_task",
    "Schedule something for YOU to do yourself at a time - when it's due you "
    "do it with your tools, with the day's conversation in front of you. For "
    "'check my email every evening at 6 and answer Lumen', 'look at the server "
    "logs tomorrow at 9'. Use set_reminder instead when the user just wants "
    "telling about something. Pass the user's own timing words through "
    "unchanged and never calculate a date yourself. Running one of the "
    "user's scripts on a schedule is schedule_job, not this.",
    {
        "text": {
            "type": "string",
            "description": "What to do, step by step, as an instruction to yourself: "
                           "'check email from lumen@example.com, read any new ones, reply'.",
        },
        "when": {
            "type": "string",
            "description": "When to do it, exactly as the user said it. Repeats are "
                           "fine: 'every day at 6pm', 'every monday at 9'.",
        },
    },
    required=("text", "when"),
)
def _set_task(text, when):
    due, repeat = timeutil.parse_when(when)

    if due is None:
        return (
            f"Couldn't read {when!r} as a time, so nothing was scheduled. "
            "Ask the user when they want it done - do not guess a time." + _MAYBE_A_JOB
        )

    if timeutil.too_frequent(repeat):
        return _TOO_OFTEN

    return "Task scheduled: " + reminders.describe(reminders.add(text, due, repeat, kind="task"))

@tool(
    "list_reminders",
    "List the pending reminders, alarms and your own tasks with their due times.",
    {},
)
def _list_reminders():
    items = reminders.pending()

    if not items:
        return "No reminders pending."

    return "\n".join(
        f"{i}. {reminders.describe(r)}" for i, r in enumerate(items, 1)
    )

@tool(
    "cancel_reminder",
    "Cancel a pending reminder, alarm or task by its number from "
    "list_reminders. Call list_reminders first to find the number.",
    {
        "number": {
            "type": "integer",
            "description": "Position in the list, starting at 1.",
        },
    },
    required=("number",),
)
def _cancel_reminder(number):
    try:
        number = int(number)
    except (TypeError, ValueError, OverflowError):
        return f"Error: {number!r} isn't a number from list_reminders."

    removed = reminders.cancel(number)

    if removed is None:
        return "No reminder with that number."

    return f"Cancelled: {removed.get('text', '?')}"
