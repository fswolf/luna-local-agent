"""Tools the model can call for itself.

Before this, capabilities were bolted on with keyword matching: `"remind"
in text` fired a second model call to extract a reminder, `"web search"`
had to appear literally in your sentence, and a memory extractor ran
after every single turn whether or not there was anything to learn. The
model never chose any of it.

With tool calling the model decides, which means it can ask a follow-up
before scheduling, search only when a question actually needs it, and
chain steps together - look something up, then set a reminder about it.

Each tool is a JSON schema the model sees plus a Python function it
never sees. Everything returns a string; exceptions become error strings
rather than propagating, because a failed tool should be something the
model can talk about, not something that kills the turn.
"""
import inspect
import json

import re

import config

# Deliberately nothing else. Anything imported here becomes an
# attribute of the package, and a name that matches a submodule -
# `reminders`, `desktop` - wins over it in `from . import reminders`.
# That doesn't raise; the tools in that module just never register.
# Nine of them went missing exactly once, which was enough.

_REGISTRY = {}


def tool(name, description, properties, required=(), available=None, why=None, plans=None, now=None):
    """Register a function as a callable tool.

    `plans` is a pattern for how her thinking says she'll use it, in plain
    words ("read both files" for read_file): her thinking deciding on a
    step like that, with nothing called after it, gets her sent back to do
    the job (llm/second_look.py _planned_step). Without it, only deciding on
    the tool by its own name counts ("I should use send_email",
    mind/thoughtlog.py decided).

    `available` is checked each turn - a tool whose dependencies aren't
    installed is simply not offered.

    `now` is given the tool's spec each time it's offered and returns it as it
    should read this turn (change_outfit's examples: what this avatar wears).
    """
    def decorator(fn):
        _REGISTRY[name] = {
            "run": fn,
            "plans": re.compile(plans, re.IGNORECASE) if plans else None,
            "available": available or (lambda: True),
            "why": why or (lambda: ""),
            "now": now,
            "spec": {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": {
                        "type": "object",
                        "properties": properties,
                        "required": list(required),
                    },
                },
            },
        }
        return fn

    return decorator


def _spec(entry):
    """A tool as it's offered right now."""
    try:
        return entry["now"](entry["spec"]) if entry.get("now") else entry["spec"]
    except Exception:
        from core import logbook

        logbook.exception("tools", "wording a tool failed")
        return entry["spec"]


def plans_for(name):
    """The pattern for her planning to use this tool in plain words, or None."""
    return (_REGISTRY.get(name) or {}).get("plans")


_EXTERNAL_GROUPS = {}   # tool name -> group, for tools registered at run time


def register_external(name, description, properties, required=(), run=None, group="Other",
                      available=None, why=None, outside=False, schedules=False,
                      looks=False):
    """A tool that isn't in this package - an MCP server's, say. Same
    shape as @tool, registered at run time, grouped as given. outside:
    what it returns was written by someone else (an MCP server, a game's
    chat), so a turn that calls it counts as having read outside content.
    schedules: it deals with something timed (a plugin's scheduled jobs),
    so a turn that calls it isn't a reminder she forgot to set. looks: it
    only tells her something (LOOKS below)."""
    tool(name, description, properties, required, available, why)(run)
    _EXTERNAL_GROUPS[name] = group

    if schedules:
        SCHEDULES.add(name)

    if outside:
        OUTSIDE.add(name)
    else:
        OUTSIDE.discard(name)

    (LOOKS.add if looks else LOOKS.discard)(name)


# Tools whose results are someone else's words. Once one has run, the
# turn is marked (turnctx: the turn's `seen`) and file reads, and web requests
# after a file read, ask first - see tools/files.py and tools/web.py.
OUTSIDE = {"web_search", "read_page", "research", "hunt_device", "network_map", "watch_device"}

# Tools that handle something timed. A turn that called one dealt with the
# time it named, so the reminder safety net (llm/turns.py) leaves it alone:
# "every Sunday at 4am, run the backup job" isn't a reminder she forgot.
SCHEDULES = {"set_reminder", "set_alarm", "set_task", "list_reminders", "cancel_reminder"}

# Tools that only tell her something: nothing is different after one has run,
# so it backs no "I've changed it" in her reply (llm/claims.py). A tool that
# isn't marked counts as doing something.
LOOKS = {"ask_memory", "calculate", "calendar", "check_code", "check_email", "check_timers", "code_outline",
         "find_definition", "find_device", "find_references", "get_datetime", "hunt_device", "introspect", "last_boot",
         "list_files", "list_reminders", "list_show", "look_at_camera", "look_at_screen", "more_tools",
         "network_map", "project_notes", "read_email", "read_file", "read_manual", "read_page", "recall_episodes",
         "recall_facts", "research", "scan_network", "search_email", "search_files", "search_history",
         "self_status", "system_health", "system_status", "time_until", "try_page", "weather", "web_search"}

# Tools that exist for the machinery, not as features: never listed in
# the tools pane, never switched off, only sent when routing needs them.
_INTERNAL = {"more_tools"}


def specs(only=None, query=None, previous="", quiet=False):
    """The tool list sent to the model.

    A tool that can't work is left out rather than offered and failed.
    Telling a model it can see, when grim isn't installed, gets you an
    assistant that confidently describes a screen it never looked at.

    `only` narrows it to a named set. That exists for turns that came
    from somewhere other than the person sitting here - stream chat,
    most of all. Everything in this file acts on Ryan's machine or
    Ryan's data, so a turn typed by a stranger must not reach most of
    it, and "the model knows not to" is not a control. Leaving the
    tool out of the request is.

    `query` (the user's message) turns on routing: of what's left, only
    the groups this turn needs travel, plus more_tools to reach the rest
    (tools/routing.py). Without it, everything allowed is sent.
    """
    pool = _pool(only)

    if query is None:
        return [_spec(entry) for entry in pool.values()]

    if not routing.enabled():
        routing.start(pool, group_of)
        return [_spec(entry) for entry in pool.values()]

    return _send(routing.choose(query, pool, group_of, previous=previous, quiet=quiet))


def _pool(only=None):
    """{name: entry} of the tools that can be offered now: working, switched on,
    and in `only` when it's given."""
    allowed = set(only) if only is not None else None
    return {
        name: entry for name, entry in _REGISTRY.items()
        if name not in _INTERNAL and entry["available"]() and enabled(name)
        and (allowed is None or name in allowed)
    }


def routed_groups(query):
    """The tool groups routing would send for this message alone (tools/routing.py
    groups_for), or None when it wouldn't be routed."""
    return routing.groups_for(query, _pool(), group_of)


def _send(chosen):
    out = [_spec(entry) for name, entry in _REGISTRY.items() if name in chosen]
    extra = routing.more_tools_spec()

    return out + [extra] if extra else out


def refresh():
    """This turn's list again, with anything attached since. None if the
    turn wasn't routed (then the list it has is already everything)."""
    chosen = routing.current()

    return None if chosen is None else _send(chosen)


def attach(name):
    """A tool this turn wasn't sent was called by name. If it was allowed
    (on, available, inside the turn's ceiling), attach its group and say
    yes; the caller runs it. Anything else stays refused."""
    return routing.attach_tool(name)


# Tool groups a roleplay turn keeps (llm/session.py roleplay): her toys, her clothes and her nightstand.
ROLEPLAY_GROUPS = ("Toys", "Lovense", "Wardrobe", "Nightstand")


def roleplay_names():
    """The tools a roleplay turn may have: her toys', when they're running, and
    her clothes and the things on her nightstand, which only change by her calling for it."""
    return [n for n in _REGISTRY if group_of(n) in ROLEPLAY_GROUPS]


def begin_turn(track=True):
    routing.begin_turn(track)


def names():
    return sorted(
        name for name, entry in _REGISTRY.items()
        if name not in _INTERNAL and entry["available"]() and enabled(name)
    )


# ---------------------------------------------------------------------------
# Switching tools off
#
# Separate from `available` on purpose: that answers "can this tool
# work here" (is grim installed, is the transcript on), which is about
# the machine. This answers "do you want it offered", which is about
# the context window - every schema costs a few hundred tokens of it,
# every turn, whether or not it is ever called.
#
# Stored as an off-list rather than an on-list so a tool added later is
# offered by default. Opting out is a decision; opting in shouldn't be
# a chore.
# ---------------------------------------------------------------------------
# Which family each tool belongs to, for the tools pane. A dict rather
# than an argument on @tool because the decorator calls have half a
# dozen shapes between them and this is one place to read. A tool that
# isn't listed lands in "Other", which is visible rather than silent -
# so the drift announces itself the first time you open the pane.
_GROUPS = (
    ("Time", ("get_datetime", "time_until", "calendar", "calendar_change")),
    ("Weather", ("weather",)),
    ("Timers", ("set_timer", "check_timers", "cancel_timer")),
    ("Lists", ("list_add", "list_show", "list_change")),
    ("Math", ("calculate",)),
    ("Reminders", ("set_reminder", "set_alarm", "set_task", "list_reminders",
                   "cancel_reminder")),
    # note_lesson and save_skill are here, not in Self: "remember how you did
    # that" is a memory request, and Memory always travels. Routed with Self,
    # a "remember how" turn was sent Memory and Shell instead, and she faked
    # saving the recipe with an echo through run_command.
    ("Memory", ("remember_fact", "recall_facts", "forget_fact",
                "update_fact", "confirm_fact", "pin_fact", "ask_memory", "search_history", "meet_guest", "stop_offering",
                "note_lesson", "save_skill")),
    ("Files", ("list_files", "search_files", "read_file", "write_file", "edit_file", "write_document")),
    ("Code", ("code_outline", "find_definition", "find_references", "check_code", "try_page")),
    ("Desktop", ("look_at_screen", "control_audio", "clipboard",
                 "focus_window")),
    ("Music", ("music_player",)),
    ("System", ("system_status", "system_health", "last_boot")),
    ("Camera", ("look_at_camera",)),
    ("Web", ("web_search", "research", "read_page")),
    ("Shell", ("run_command",)),
    ("Network", ("find_device", "scan_network", "network_map", "watch_device", "hunt_device")),
    ("Email", ("check_email", "read_email", "search_email", "mark_email", "send_email")),
    ("Knowledge", ("search_docs",)),
    ("Textures", ("make_texture",)),
    ("Wardrobe", ("change_outfit",)),
    ("Nightstand", ("use_nightstand",)),
    ("Self", ("introspect", "self_status", "recall_episodes", "reflect_now")),
    ("Projects", ("start_project", "update_project", "project_notes", "work_on_project", "undo_changes",
                  "update_plan")),
    ("Games", ("game_note",)),
    ("Help", ("read_manual",)),
)


def group_of(name):
    if name in _EXTERNAL_GROUPS:
        return _EXTERNAL_GROUPS[name]

    for label, members in _GROUPS:
        if name in members:
            return label

    return "Other"


def grouped():
    """[(group, [(name, on, available, why, cost), ...], live, total)].

    Ordered as _GROUPS declares, tools within a group by cost so the
    expensive ones are the ones you see first - that being the whole
    reason for looking. `live` is what this group currently costs,
    `total` what it would cost with everything in it switched on.
    """
    rows = {}

    for row in inventory():
        rows.setdefault(group_of(row[0]), []).append(row)

    order = [label for label, _members in _GROUPS] + ["Other"] + sorted(set(_EXTERNAL_GROUPS.values()))
    out = []

    for label in order:
        members = rows.get(label)

        if not members:
            continue

        members.sort(key=lambda r: (-r[4], r[0]))
        live = sum(r[4] for r in members if r[1] and r[2])
        total = sum(r[4] for r in members if r[2])
        out.append((label, members, live, total))

    return out


# The exceptions to on-by-default: tools that reach into the room rather
# than the computer. Off until switched on, and the switch is stored as
# an on-list (tools.opt_in), so an old config.json with an off-list
# that predates the tool doesn't turn it on by saying nothing.
OPT_IN = {"look_at_camera"}

# What a fresh install starts with switched off: the shell, the network,
# email, desktop control and the rarer self-study tools. The everyday ones
# (time, reminders, memory, files, the web, her screen, notes, projects,
# games, the manual) stay on, and so do the read-only system checks: her
# offers ("the disk is filling up") and scheduled jobs lean on them. Written once by the first start
# (core/firstrun.py) as the off-list, so it's an ordinary choice after that:
# switch any of them on in the tools pane. An install that already has an
# off-list keeps it.
STARTER_OFF = (
    "run_command", "find_device", "scan_network", "hunt_device",
    "check_email", "read_email", "search_email", "mark_email", "send_email",
    "control_audio", "clipboard", "focus_window",
    "introspect", "self_status", "reflect_now", "save_skill",
    "make_texture",
)


def starter_set():
    """Switch the STARTER_OFF tools off, unless this install already chose
    (tools.disabled is in config.json). True if it set them."""
    if config._stored("tools.disabled") is not None:
        return False
    config.TOOLS_DISABLED = sorted(set(config.TOOLS_DISABLED) | set(STARTER_OFF))
    try:
        config._store("tools.disabled", config.TOOLS_DISABLED)
    except Exception:
        pass
    return True


def switched_off(name):
    """A tool that exists and could run here but is switched off."""
    entry = _REGISTRY.get(name)
    return bool(entry) and name not in _INTERNAL and not enabled(name)


def enabled(name):
    if name in OPT_IN:
        return name in config.TOOLS_OPT_IN

    return name not in config.TOOLS_DISABLED


def set_enabled(name, on):
    """Turn one tool on or off, saved to config.json. Returns the new
    state, or None if there's no such tool."""
    if name not in _REGISTRY:
        return None

    # _store, not save_setting: a list isn't a /set-able scalar, so it
    # stays out of SETTINGS - same escape hatch plugin switches use.
    if name in OPT_IN:
        chosen = set(config.TOOLS_OPT_IN)
        chosen.add(name) if on else chosen.discard(name)
        config.TOOLS_OPT_IN = sorted(chosen)
        key, value = "tools.opt_in", config.TOOLS_OPT_IN
    else:
        off = set(config.TOOLS_DISABLED)
        off.discard(name) if on else off.add(name)
        config.TOOLS_DISABLED = sorted(off)
        key, value = "tools.disabled", config.TOOLS_DISABLED

    try:
        config._store(key, value)
    except Exception:
        pass  # a failed save costs the preference, not the session

    return on


def cost(name):
    """Roughly what this tool's schema costs in tokens, every turn."""
    entry = _REGISTRY.get(name)

    return int(len(json.dumps(entry["spec"])) / 3.5) if entry else 0


def inventory():
    """(name, enabled, available, why, cost) for every registered tool,
    for the tools pane and /tools."""
    rows = []

    for name, entry in sorted(_REGISTRY.items()):
        if name in _INTERNAL:
            continue

        ready = entry["available"]()
        rows.append((
            name,
            enabled(name),
            ready,
            "" if ready else entry["why"](),
            cost(name),
        ))

    return rows


def budget():
    """(tokens actually being sent, tokens if everything were on)."""
    live = sum(
        cost(name) for name, entry in _REGISTRY.items()
        if name not in _INTERNAL and entry["available"]() and enabled(name)
    )
    possible = sum(
        cost(name) for name, entry in _REGISTRY.items()
        if name not in _INTERNAL and entry["available"]()
    )

    return live, possible


def unavailable():
    """(name, why) for each tool that isn't being offered."""
    return [
        (name, entry["why"]())
        for name, entry in sorted(_REGISTRY.items())
        if name not in _INTERNAL and not entry["available"]()
    ]


def call(name, arguments):
    """Run a tool by name. `arguments` is the JSON string the model sent."""
    entry = _REGISTRY.get(name)

    if entry is None:
        return f"Error: no tool called {name!r}. Available: {', '.join(names())}"

    if isinstance(arguments, str):
        try:
            # NaN and Infinity aren't JSON, but json.loads takes them, and a
            # tool doing int() on one gets an OverflowError: refused here.
            arguments = json.loads(arguments or "{}", parse_constant=_no_constant,
                                   parse_float=_finite)
        except (json.JSONDecodeError, ValueError):
            return f"Error: arguments for {name} were not valid JSON: {str(arguments)[:300]!r}"

    if not isinstance(arguments, dict):
        return f"Error: arguments for {name} must be an object"

    from . import unseen

    stub = unseen.stub_in(name, arguments)
    if stub:
        return (f"Error: `{stub}` holds the note that a long text was cut from this conversation to make room, not the text "
                "itself. Nothing was done. Read the file again if you need it, then send the real text.")

    # Checked before the call, so a TypeError from deep inside a tool (a
    # bug) is reported as one instead of as the model's wrong arguments.
    try:
        inspect.signature(entry["run"]).bind(**arguments)
    except TypeError as e:
        if name in OUTSIDE:
            _mark_outside(name)
        return f"Error: wrong arguments for {name}: {e}"
    except ValueError:
        pass    # no signature to read (a builtin): let the call say

    try:
        result = str(entry["run"](**arguments))

        if name not in _INTERNAL:
            routing.note_used(name, group_of)

        return result
    except Exception as e:
        from core import logbook

        logbook.exception("tools", "%s failed", name)
        return f"Error running {name}: {e}"
    finally:
        if name in OUTSIDE:
            _mark_outside(name)


def _no_constant(word):
    raise ValueError(f"{word} is not a number a tool can use")


def _finite(text):
    """A JSON float, refused when it overflows to infinity (1e999)."""
    value = float(text)

    if value in (float("inf"), float("-inf")):
        raise ValueError(f"{text} is too big a number")

    return value


def _mark_outside(name):
    """After it runs, so its own request isn't held up by it - and in a
    finally, so one that fails halfway still counts."""
    from core import turnctx

    turn = turnctx.current()

    if not turn.seen:
        turn.seen = name


# ---------------------------------------------------------------------------
# The tools themselves
#
# Imported last, and for their side effects: each module calls @tool at
# import time to register what it defines. They can't be imported any
# earlier than this, because `tool` has to exist before they run.
#
# One module per group, matching the grouping the tools pane shows -
# so "what's in Desktop" has one answer rather than two that can drift.
# ---------------------------------------------------------------------------
from . import time      # noqa: E402,F401
from . import weather   # noqa: E402,F401
from . import timers    # noqa: E402,F401
from . import lists     # noqa: E402,F401
from . import calc      # noqa: E402,F401
from . import system    # noqa: E402,F401
from . import reminders  # noqa: E402,F401
from . import memory     # noqa: E402,F401
from . import files      # noqa: E402,F401
from . import documents  # noqa: E402,F401
from . import desktop    # noqa: E402,F401
from . import music      # noqa: E402,F401
from . import web        # noqa: E402,F401
from . import introspect  # noqa: E402,F401
from . import shell      # noqa: E402,F401
from . import mail       # noqa: E402,F401
from . import textures   # noqa: E402,F401
from . import network    # noqa: E402,F401
from . import manual     # noqa: E402,F401
from . import routing    # noqa: E402,F401
from . import offers     # noqa: E402,F401
from . import calendars  # noqa: E402,F401
from . import code       # noqa: E402,F401
from . import page       # noqa: E402,F401
from . import wardrobe   # noqa: E402,F401
from . import nightstand   # noqa: E402,F401
