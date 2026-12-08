"""Your calendars (senses/calendars.py, senses/calendar_write.py): calendar
reads them, calendar_change adds, changes and deletes events in the ones
connected for writing (Google's API, CalDAV, calcurse). Both in the Time group.

Yours alone: on a guest's turn, in stream chat, Discord or a job it says no,
even if a model names it without being offered it.
"""
import re
from datetime import date, datetime, timedelta

from . import OUTSIDE, tool

_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


# Event titles are written by whoever made the event, and a calendar takes
# invitations from strangers (Google adds them unasked): what this returns
# counts as someone else's words, like a web page (tools.OUTSIDE).
OUTSIDE.add("calendar")
OUTSIDE.add("calendar_change")      # it lists matching events when more than one fits


def _yours():
    """'' on your own turn, else why not."""
    from core import turnctx

    turn = turnctx.current()
    if not turn.private or turn.speaker or turn.remote or turn.job:
        return "Your calendar is only for the person it belongs to, on their own turns."
    return ""


def _day(words, today=None):
    """(first day, how many days it means) from 'today', 'tomorrow', 'friday',
    'this week', 'next week', '2026-12-03', or anything set_reminder reads as
    a day ('december 3', 'in 3 days'); (None, 0) if not a day at all.

    A weekday is today when it's today: on a Monday, "monday" asks about
    today's calendar. Scheduling a reminder reads it as next week instead,
    which is right for that and wrong here."""
    today = today or date.today()
    w = " ".join(str(words or "").lower().replace("this coming", "this").split())
    if w in ("", "today", "now", "tonight"):
        return today, 1
    if w == "tomorrow":
        return today + timedelta(days=1), 1
    if w == "yesterday":
        return today - timedelta(days=1), 1
    if w in ("this week", "the week", "week"):
        return today, 7
    if w == "next week":
        return today + timedelta(days=7 - today.weekday()), 7      # Monday to Sunday
    if w in ("this weekend", "the weekend", "weekend"):
        if today.weekday() == 6:                                        # Sunday: what's left of it
            return today, 1
        return today + timedelta(days=5 - today.weekday()), 2          # Saturday and Sunday (or today, a Saturday)
    try:
        return date.fromisoformat(w), 1
    except ValueError:
        pass
    m = re.fullmatch(r"(next |this )?(" + "|".join(_DAYS) + r")", w)
    if m:
        ahead = (_DAYS.index(m.group(2)) - today.weekday()) % 7
        if m.group(1) == "next " and ahead == 0:
            ahead = 7
        return today + timedelta(days=ahead), 1
    from core import timeutil

    moment, _repeat = timeutil.parse_when(w)
    if moment is None:
        return None, 0
    day = moment.date()
    # parse_when is for reminders: "december 3" on December 3 is next year
    # once its default hour has passed. Reading the calendar, it's today.
    if day.year == today.year + 1 and (day.month, day.day) == (today.month, today.day):
        day = today
    return day, 1


def _available():
    from senses import calendars

    return calendars.enabled()


@tool(
    "calendar",
    "Read the user's own calendar (Google Calendar, CalDAV, calcurse): what's on a day or a "
    "stretch of days, whether they're free, or when something is. Use it before saying "
    "what's planned. To add, move or delete an event, use calendar_change; for 'remind me', "
    "set_reminder.",
    {
        "day": {"type": "string",
                "description": "Which day: 'today', 'tomorrow', a weekday ('friday'), 'this week', "
                               "'next week', 'december 3' or YYYY-MM-DD. Default today."},
        "days": {"type": "integer", "description": "How many days from that day, 1 to 31. Leave it out for "
                                                    "the day (or the week, for a week)."},
        "search": {"type": "string",
                   "description": "Find an event by words in its title or place ('dentist') over the next "
                                  "year, instead of a day."},
    },
    available=_available,
    why=lambda: "no calendar set up (calendar.enabled, calendar.google / calendar.ics / calendar.calcurse)",
)
def _calendar(day="today", days=1, search=""):
    no = _yours()
    if no:
        return no
    from senses import calendars

    search = " ".join(str(search or "").split())[:80]
    when, means = _day(day)
    if when is None and not search:
        return f"{day!r} isn't a day I can read: try today, tomorrow, a weekday, next week or YYYY-MM-DD."
    try:
        n = int(days) if days not in (None, "", 1, "1") else means      # "next week" means seven unless she says
    except (TypeError, ValueError):
        n = means
    return calendars.agenda(when or date.today(), max(1, min(31, n or 1)), search)


# ---------------------------------------------------------------------------
# calendar_change
# ---------------------------------------------------------------------------
def _time(words, day):
    """'15:00', '3pm', '3:30 pm', 'noon' on day -> a datetime; '' -> None (all day)."""
    from datetime import datetime

    w = " ".join(str(words or "").lower().replace(".", "").split())
    if not w or w in ("all day", "allday", "all-day"):
        return None
    w = {"noon": "12:00", "midday": "12:00", "midnight": "0:00"}.get(w, w)
    m = re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?\s*(am|pm|a|p)?", w)
    if not m:
        raise ValueError(f"{words!r} isn't a time: try 15:00 or 3pm")
    hour, minute, half = int(m[1]), int(m[2] or 0), (m[3] or "")[:1]
    if half == "p" and hour < 12:
        hour += 12
    elif half == "a" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        raise ValueError(f"{words!r} isn't a time of day")
    return datetime.combine(day, datetime.min.time()).replace(hour=hour, minute=minute)


def _span(day, at, minutes):
    """(start, end) for an event: a date and the next day for all day."""
    if at is None:
        return day, day + timedelta(days=max(1, int(minutes or 0) // 1440 or 1))
    return at, at + timedelta(minutes=max(1, int(minutes or 60)))


def _available_write():
    from senses import calendar_write, calendars

    return calendars.enabled() and calendar_write.mode() != "off" and bool(calendar_write.writable())


def _why_write():
    from senses import calendar_write

    if calendar_write.mode() == "off":
        return "calendar.write is off"
    return "no calendar connected for writing (calendar.google_api + /calendar connect, calendar.caldav, calcurse)"


def _approve(title, lines):
    """calendar.write: allow goes straight through; ask pops the window (or a
    remote's own approver) - no answer in time is a no."""
    from senses import calendar_write

    if calendar_write.mode() == "allow":
        return True
    import config
    import ui
    from core import turnctx

    if turnctx.current().source == "voice":
        try:
            from voice.speech import speak

            speak("Can I change your calendar? It's on screen.")
        except Exception:
            pass
    return bool(ui.ask_approval(title=title, body=lines, timeout=config.FILES_APPROVAL_TIMEOUT))


def _matches(find, day):
    """Writable events whose title or place has every word of find: on day, or in the next year."""
    from datetime import datetime

    from senses import calendars

    calendars.read_within(60)          # a change acts on what's on the server now
    if day is not None:
        start = datetime.combine(day, datetime.min.time())
        found = calendars.events(start, start + timedelta(days=1), wait=True)
    else:
        start = datetime.combine(date.today(), datetime.min.time())
        found = calendars.events(start, start + timedelta(days=366), wait=True)
    words = [w for w in re.findall(r"\w+", find.lower()) if len(w) > 2] or [find.lower()]
    return [e for e in found if all(w in (e["title"] + " " + e["where"]).lower() for w in words)]


@tool(
    "calendar_change",
    "Add, change or delete an event in the user's calendar. add: title and day, plus time "
    "(none: all day), minutes, where, repeat, alarm. change or delete: find (words from the "
    "event's title) and day if known, plus the new_ values for a change. Use real details "
    "only; ask for any you don't have.",
    {
        "action": {"type": "string", "enum": ["add", "change", "delete"]},
        "title": {"type": "string", "description": "add: the event's title."},
        "day": {"type": "string", "description": "The event's day: 'tomorrow', 'friday', 'december 3', YYYY-MM-DD. "
                                                 "For change/delete, the day it's on now (helps find it)."},
        "time": {"type": "string", "description": "add: start time, 15:00 or 3pm. Leave out for an all-day event."},
        "minutes": {"type": "integer", "description": "add: how long, in minutes (default 60)."},
        "where": {"type": "string", "description": "add: the place."},
        "notes": {"type": "string", "description": "add: a description."},
        "repeat": {"type": "string", "description": "add: daily, weekly, fortnightly, weekdays, monthly, yearly, "
                                                    "or an RRULE."},
        "alarm": {"type": "integer", "description": "add/change: an alert this many minutes before."},
        "find": {"type": "string", "description": "change/delete: words from the event's title ('dentist')."},
        "new_title": {"type": "string"},
        "new_day": {"type": "string"},
        "new_time": {"type": "string", "description": "15:00, 3pm, or 'all day'."},
        "new_minutes": {"type": "integer"},
        "new_where": {"type": "string"},
        "all_repeats": {"type": "boolean",
                        "description": "change/delete a repeating event: every time, not just the one found."},
        "calendar": {"type": "string", "description": "add: google, caldav or calcurse, when there's more than one."},
    },
    required=("action",),
    available=_available_write,
    why=_why_write,
    plans=r"\b(?:add|put|schedule|book|move|reschedule|cancel|delete|remove)\b[^.\n]{0,60}\b(?:calendar|event|appointment)",
)
def _calendar_change(action, title="", day="", time="", minutes=None, where="", notes="", repeat="", alarm=None,
                     find="", new_title="", new_day="", new_time="", new_minutes=None, new_where="",
                     all_repeats=False, calendar=""):
    no = _yours()
    if no:
        return no
    from senses import calendar_write, calendars

    action = str(action or "").strip().lower()
    try:
        if action == "add":
            title = " ".join(str(title or "").split())[:200]
            when, _n = _day(day) if str(day or "").strip() else (None, 0)
            if not title or when is None:
                return "To add an event I need its title and its day."
            start, end = _span(when, _time(time, when), minutes)
            ev = {"title": title, "start": start, "end": end, "where": str(where or "").strip(),
                  "notes": str(notes or "").strip(), "repeat": calendar_write.repeat_rule(repeat),
                  "alarm": int(alarm) if alarm not in (None, "") else None}
            kind = calendar_write.target(calendar)
            line = _line(ev, repeat)
            if not _approve(f"add to {calendar_write.NAMES[kind]}", [line]):
                return "The user said no - nothing was added. Don't retry."
            calendar_write.add(ev, kind)
            return f"Added to {calendar_write.NAMES[kind]}: {line}"
        if action not in ("change", "delete"):
            return "action is add, change or delete."
        find = " ".join(str(find or title or "").split())[:80]
        if not find:
            return f"To {action} an event, say which: find with words from its title."
        on, _n = _day(day) if str(day or "").strip() else (None, 0)
        found = _matches(find, on)
        if not found:
            return f"No event matching {find!r} {'on that day' if on else 'in the next year'}."
        mine = [e for e in found if (e.get("ref") or {}).get("kind")]
        if not mine:
            return (f"{found[0]['calendar']} is read through an iCal link, which can't be changed. Connect it for "
                    "writing (calendar.google_api and /calendar connect for Google, or calendar.caldav).")
        one_series = all(e["repeats"] and e["uid"] for e in mine) and len({e["uid"] for e in mine}) == 1
        if len(mine) > 1 and not (all_repeats and one_series):
            return ("Several events match - say which (the day helps):\n"
                    + "\n".join(f"- {calendars.describe(e)}" for e in mine[:8]))
        e = mine[0]
        every = bool(all_repeats)
        if action == "delete":
            what = calendars.describe(e) + (" (every time)" if every and e["repeats"] else
                                             " (this time only)" if e["repeats"] else "")
            if not _approve(f"delete from {e['calendar']}", [what]):
                return "The user said no - nothing was deleted. Don't retry."
            calendar_write.delete(e, every)
            return f"Deleted: {what}"
        changes = _changes(e, new_title, new_day, new_time, new_minutes, new_where, alarm)
        if not changes:
            return "Nothing to change: give new_title, new_day, new_time, new_minutes, new_where or alarm."
        after = dict(e, **{k: v for k, v in changes.items() if k in ("title", "start", "end", "where")})
        after["all_day"] = not isinstance(after["start"], datetime)
        lines = [f"now:   {calendars.describe(e)}", f"after: {calendars.describe(after)}"
                 + (" (every time)" if every and e["repeats"] else "")]
        if not _approve(f"change in {e['calendar']}", lines):
            return "The user said no - nothing was changed. Don't retry."
        calendar_write.change(e, changes, every)
        return f"Changed: {calendars.describe(after)}" + (" (every time)" if every and e["repeats"] else "")
    except (calendar_write.Failed, ValueError) as err:
        return f"Couldn't {action} that: {err}"


def _changes(e, new_title, new_day, new_time, new_minutes, new_where, alarm):
    """The fields that change, with start and end worked out together."""
    out = {}
    if str(new_title or "").strip():
        out["title"] = " ".join(str(new_title).split())[:200]
    if new_where not in (None, ""):
        out["where"] = str(new_where).strip()
    if alarm not in (None, ""):
        out["alarm"] = int(alarm)
    moved = any(str(x or "").strip() for x in (new_day, new_time)) or new_minutes not in (None, "")
    if moved:
        old_start = e["start"]
        old_day = old_start if e["all_day"] else old_start.date()
        day = _day(new_day)[0] if str(new_day or "").strip() else old_day
        if day is None:
            raise ValueError(f"{new_day!r} isn't a day I can read")
        if str(new_time or "").strip():
            at = _time(new_time, day)
        else:
            at = None if e["all_day"] else datetime.combine(day, old_start.time())
        if new_minutes not in (None, ""):
            length = int(new_minutes)
        elif e["all_day"] or at is None:
            length = 60
        else:
            length = max(1, int((e["end"] - e["start"]).total_seconds() // 60))
        out["start"], out["end"] = _span(day, at, length)
    return out


def _line(ev, repeat=""):
    from senses import calendars

    shown = {"title": ev["title"], "where": ev["where"], "start": ev["start"], "end": ev["end"],
             "all_day": not isinstance(ev["start"], datetime)}
    extra = ([f"repeats {str(repeat).strip().lower()}"] if ev["repeat"] else []) + \
        ([f"alert {ev['alarm']} min before"] if ev["alarm"] is not None else [])
    return calendars.describe(shown) + (f" ({', '.join(extra)})" if extra else "")
