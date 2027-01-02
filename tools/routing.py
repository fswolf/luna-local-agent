"""Tool routing: every tool stays on, each turn gets the ones it needs.

Every schema costs context on every turn, called or not, and a local
model picks worse from forty tools than from ten. The tools pane answers
"may she ever use this"; this answers "does this turn need it".

Per turn, by group (the tools pane's groups, MCP servers' and plugins'
included):

1. Core groups always travel (tools.core: time, math, reminders, memory, shell,
   help - her own manual). Files goes wherever Shell goes (TOGETHER).
   Code and Projects go when the turn is about them (WORK).
2. The groups closest in meaning to what was said (tools.route_groups of
   them, out of those not going already), through the
   embedding server (embedmem: llama-server or LM Studio, whatever
   EMBED_URL points at). "Is the tower up?" brings Network because it
   means network, not because of a word list.
3. Groups used in the last few turns stay (tools.sticky_turns), so "and
   restart it" doesn't lose the tool mid-job.
4. Anything else she can still reach: more_tools(group) attaches a group
   mid-turn, and calling a hidden tool by name attaches its group too.
   Both only ever reach tools this turn was allowed in the first place;
   a stream-chat turn's ceiling holds.

No embedding server, no routing: every tool goes, as before. There is
no keyword fallback on purpose; guessing from words is what tool
calling replaced.

tools.routing false sends everything, as before.
"""
from types import SimpleNamespace

import config
from core import logbook
from core import turnctx

from . import tool

_state = {"turn": 0, "used": {}}           # group -> turn it was last used

# Groups that go wherever another goes. Shell was core and Files wasn't, so on
# half her turns on a website (54 of 113) she had run_command and no read_file
# or edit_file: she read with cat and edited with sed, then kept doing it on
# the turns that did have them, since a small model copies its own history.
TOGETHER = {"Shell": ("Files",), "Code": ("Projects",), "Projects": ("Code",)}

# The groups of a working turn: the code tools are how files of code
# get read without reading them whole, and a coding turn keeps its plan (update_plan) and its
# project's log. They go when what was said is about one of these or files (_best), when one of
# these or files was used in the last few turns, or while the chat's plan is unfinished. They
# came with Files at first, so with Shell, so on every turn: about 2,000 tokens each time, for
# one use in 106 turns (2026-12-26). Project steps and free time have their own list
# (mind/worker.py WORK_TOOLS) and aren't routed.
WORK = ("Code", "Projects")
WORK_SIGNS = ("Files", *WORK)

# What happened on your last turn, for the tools pane: whether it was
# routed (or why not) and which groups went, stayed back or were pulled
# in. Only your own turns write it; stream chat, jobs and games don't.
_last = {}


def _record(**what):
    # Swapped whole rather than cleared and refilled: the pane reads it
    # from another thread and must never catch it half-written.
    global _last
    if getattr(_t(), "track", True):
        _last = dict(what)


def last():
    """The last turn of yours: {"routed": bool, "why": str, "core": set,
    "sent": set, "held": set, "pulled": set} - {} before the first."""
    return dict(_last)


def server_up():
    """Whether the embedding server answered last time anyone asked
    (True/False), None before it's been tried. Never waits on it."""
    try:
        from mind import embedmem

        return embedmem._state.get("up")
    except Exception:
        return None


def _t():
    """This turn's routing state: pool, chosen, hidden, extra, track."""
    return turnctx.current().routing


def enabled():
    return bool(getattr(config, "TOOLS_ROUTING", True))


def begin_turn(track=True):
    """A new turn: its routing state starts empty (it lives on the
    turnctx turn, so nothing can carry over from the last one). track=False
    for turns that aren't the user's own (stream chat, jobs): they don't
    advance or set the sticky groups."""
    if track:
        _state["turn"] += 1

    turnctx.current().routing = SimpleNamespace(extra=set(), track=track)


def start(pool, group_of):
    """Record what this turn may use, routed or not, so attach() and
    current() answer for this turn and no other."""
    _t().pool = pool
    _t().group_of = group_of
    _t().chosen = {group_of(n) for n in pool}
    _t().hidden = {}


_DOC_CHARS = 600   # the embedding server's context is short; a 20-tool MCP server isn't

# The task the embedding model is given for a turn's words (Qwen3-Embedding
# takes one). Without it the query went with the memory search's task,
# "retrieve remembered facts about the user", and was matched as that.
ROUTE_INSTRUCT = ("Instruct: Given what the user just said, retrieve the tools needed to answer "
                  "it or do it\nQuery: ")

# What a group is for, where its tools' own descriptions don't say it.
# 2026-12-02: "how do I extract an .mdf file?" went without Web - its tools
# describe news, prices and pages, not how-to questions - and she made the
# answer up rather than look it up.
ABOUT = {
    "Web": ("Looking things up: how to do something, what something is, software, file formats, "
            "commands and error messages, anything not known for sure."),
    "Code": ("Working on code: programs, scripts, a website or game, where something is defined or used, "
             "errors in code, fixing a bug, changing a function."),
    "Projects": ("Ongoing work over several sessions, and planning any task with several steps: "
                 "a checklist of steps, ticked off as they're done."),
    "Wardrobe": ("What you're wearing in your portrait: putting clothes on or taking them off, changing your "
                 "outfit or underwear, getting dressed or undressed."),
    "Nightstand": ("Things to have with you in your portrait: reading your book, hugging or cuddling Mochi your plushie "
                   "teddy, a cup of coffee, glow sticks, wrapping up in your blanket, your binky or pacifier. Getting one, or putting it away."),
    "Jobs": ("Running a script or a check on a schedule, every day, week or month: updates, backups, "
             "health checks, scripts in agent/jobs."),
}


# {group: function giving a line more}, for what a group is about right now: the
# Wardrobe's is the clothes the portrait has (tools/wardrobe.py). '' when there's nothing.
ABOUT_NOW = {}


def _doc(group, entries):
    """What a group is about, for matching: its name, what it's for (ABOUT, ABOUT_NOW)
    and the first sentence of each of its tools' descriptions."""
    first = [(e["spec"]["function"]["description"] or "").split(". ")[0] for e in entries]
    about = f"{ABOUT[group]} " if group in ABOUT else ""
    try:
        now = ABOUT_NOW[group]() if group in ABOUT_NOW else ""
    except Exception as e:
        logbook.warn("tools", "what %s has now couldn't be read: %s", group, e)
        now = ""
    about += f"{now} " if now else ""
    return (f"{group}. {about}" + " ".join(first))[:_DOC_CHARS]


# Things people say that need no tool in particular. How well a group matches these is how
# well it matches anything, and that comes off its score (_meaning): like zeroing a scale.
SMALL_TALK = (
    "good morning", "hey, how are you?", "I'm back", "thank you", "haha that's funny", "yes please",
    "ok, go ahead", "no, not that one", "what do you think?", "I'm tired today", "can you do something for me?",
    "tell me more about that", "why did you say that?", "that's a good idea", "please do it now",
    "I had a long day at work", "are you sure?", "that didn't work", "what was that again?", "I like it",
    "sorry, I was busy", "let's try something else", "what should we do next?", "goodnight",
)


def _meaning(query, docs):
    """{group: how much more it matches what was said than it matches anything}, or None
    when the embedding server can't answer - and then the turn isn't routed at all.

    By the plain score a vaguely described group beat a specific one whatever was said: "Ask a
    bigger model" went on 115 of 177 turns and Wardrobe, the lowest of all to begin with,
    missed "take off your bra for me" (2026-12-26). Without the usual scores, the plain ones."""
    try:
        from mind import embedmem

        ranked = embedmem.rank(query, list(docs.values()), ROUTE_INSTRUCT)
    except Exception:
        ranked = None

    if not ranked:
        return None

    by_doc = {d: g for g, d in docs.items()}
    usual = embedmem.usual(list(docs.values()), SMALL_TALK, ROUTE_INSTRUCT) or {}
    return {by_doc[d]: s - usual.get(d, 0.0) for s, d in ranked if d in by_doc}


def _best(by, n, going=()):
    """The n groups most like what was said, of those not going already. Picked from all of
    them, groups that go on every turn took places: "take off your bra please" was sent Lists
    and no Wardrobe, two of its three picks spent on groups it had (2026-12-26). In that log 91
    of 173 turns got one group more, or none, where tools.route_groups said three.

    Code and Projects (WORK) take none of the places: they come as well when one of them, or
    Files, matches what was said at least as well as the last group picked."""
    picks = sorted((s, g) for g, s in by.items() if g not in going and g not in WORK)[-n:]
    least = picks[0][0] if picks else float("-inf")
    work = set(WORK) & set(by) if any(by[g] >= least for g in WORK_SIGNS if g in by) else set()
    return {g for _s, g in picks} | work


def _with_partners(keep, groups):
    """keep, plus the groups that go along with them (TOGETHER)."""
    keep = set(keep)
    for group, partners in TOGETHER.items():
        if group in keep:
            keep |= set(partners) & set(groups)
    return keep


def _planning():
    """Whether the chat has an unfinished plan: the prompt says to tick it off with update_plan."""
    try:
        from mind import plan

        return bool(plan.prompt_block())
    except Exception as e:
        logbook.warn("tools", "the chat's plan couldn't be read: %s", e)
        return False


def always(groups):
    """Those of these groups that go on every turn: the core ones and what comes with them."""
    core = set(getattr(config, "TOOLS_CORE", ["Time", "Math", "Reminders", "Memory", "Shell", "Help"]))
    return _with_partners(core & set(groups), groups)


def groups_for(query, pool, group_of):
    """The groups routing sends for this message alone: the core ones, the best
    few by meaning and their partners. Nothing from earlier turns (no sticky
    groups), nothing recorded or remembered, so it can be asked any time
    (training/evaluate.py scores routing with it). None when the message
    wouldn't be routed: no embedding server, or too few groups to bother."""
    groups = {}
    for name, entry in pool.items():
        groups.setdefault(group_of(name), []).append(entry)
    top = max(1, int(getattr(config, "TOOLS_ROUTE_GROUPS", 3)))
    going = always(groups)
    if not str(query or "").strip() or len(groups) <= top + len(going):
        return None
    scores = _meaning(query, {g: _doc(g, e) for g, e in groups.items()})
    if scores is None:
        return None
    return _with_partners(going | _best(scores, top, going), groups)


def choose(query, pool, group_of, previous="", quiet=False):
    """The tool names to send this turn, out of pool {name: entry}.
    previous is the user's message before this one: "yes, do it" means
    nothing alone, so the best group for what came before goes too."""
    groups = {}

    for name, entry in pool.items():
        groups.setdefault(group_of(name), []).append(entry)

    core = set(getattr(config, "TOOLS_CORE", ["Time", "Math", "Reminders", "Memory", "Shell", "Help"]))
    top = max(1, int(getattr(config, "TOOLS_ROUTE_GROUPS", 3)))
    sticky = max(0, int(getattr(config, "TOOLS_STICKY_TURNS", 3)))
    extra = getattr(_t(), "extra", set())

    start(pool, group_of)

    # Few enough groups that routing would save nothing: send them all.
    if not str(query or "").strip():
        return set(pool)
    # what goes whatever was said: core, pulled in, used lately, and what comes with those
    lately = {g for g, t in _state["used"].items() if _state["turn"] - t < sticky}
    if lately & set(WORK_SIGNS) or _planning():
        lately |= set(WORK)
    going = _with_partners((core | extra | lately) & set(groups), groups)

    if len(groups) <= top + len(going):
        _record(routed=False, why="few", sent=set(groups))
        return set(pool)

    docs = {g: _doc(g, e) for g, e in groups.items()}
    scores = _meaning(query, docs)

    # No embedding server: every tool, as before.
    if scores is None:
        _record(routed=False, why="server", sent=set(groups))
        return set(pool)

    keep = going | _best(scores, top, going)

    if str(previous or "").strip():
        before = _meaning(previous, docs)    # usually cached: it was last turn's query
        keep |= _best(before, 1, going) if before else set()

    keep = _with_partners(keep, groups)

    _t().chosen = keep
    _t().hidden = {g: e for g, e in groups.items() if g not in keep}
    _record(routed=True, why="", core=core & set(groups), sent=set(keep),
            held=set(_t().hidden), pulled=set())

    if not quiet:
        best = sorted(((s, g) for g, s in scores.items() if g not in going), reverse=True)[:top + 2]
        logbook.info("tools", "routed: %s (hidden: %s) best matches: %s", ", ".join(sorted(keep)),
                     ", ".join(sorted(_t().hidden)) or "none", ", ".join(f"{g} {s:+.2f}" for s, g in best))

    return {n for n in pool if group_of(n) in keep}


def hidden():
    """{group: [entries]} not sent this turn."""
    return getattr(_t(), "hidden", {}) or {}


def allowed(name):
    """Was this tool in the turn's pool (on, available, inside the ceiling)?"""
    return name in (getattr(_t(), "pool", None) or {})


def attach(group):
    """Load a hidden group for the rest of this turn."""
    if group in hidden():
        _t().extra = getattr(_t(), "extra", set()) | {group}
        _t().chosen = getattr(_t(), "chosen", set()) | {group}
        _t().hidden = {g: e for g, e in hidden().items() if g != group}
        if getattr(_t(), "track", True) and _last.get("routed"):
            _record(**dict(_last, pulled=_last.get("pulled", set()) | {group},
                           held=_last.get("held", set()) - {group}))
        logbook.info("tools", "attached %s mid-turn", group)
        return True

    return False


def attach_tool(name):
    """A hidden tool called by name: attach its group. True if it may run."""
    if not allowed(name):
        return False

    attach(_t().group_of(name))
    return True


def current():
    """The names to send now, after anything attached mid-turn, or None
    when this turn wasn't routed."""
    pool = getattr(_t(), "pool", None)

    if pool is None or not hasattr(_t(), "chosen") or not hasattr(_t(), "group_of"):
        return None

    return {n for n in pool if _t().group_of(n) in _t().chosen}


def note_used(name, group_of):
    if getattr(_t(), "track", True):
        _state["used"][group_of(name)] = _state["turn"]


def more_tools_spec():
    """more_tools, described with exactly what's hidden this turn."""
    groups = hidden()

    if not groups:
        return None

    listing = "; ".join(f"{g} ({', '.join(e['spec']['function']['name'] for e in entries)})"
                        for g, entries in sorted(groups.items()))

    return {
        "type": "function",
        "function": {
            "name": "more_tools",
            "description": ("Not every tool is attached every turn. If you need one that isn't in your "
                            "list, attach its group here, then call it. Check here before telling the "
                            "user you can't do something. Groups not attached now: " + listing),
            "parameters": {
                "type": "object",
                "properties": {"group": {"type": "string", "enum": sorted(groups)}},
                "required": ["group"],
            },
        },
    }


@tool("more_tools", "Attach a group of tools for the rest of this turn.",
      {"group": {"type": "string"}}, required=("group",))
def _more_tools(group):
    group = str(group or "").strip()
    match = next((g for g in hidden() if g.lower() == group.lower()), None)

    if match is None:
        on = sorted(getattr(_t(), "chosen", ()) or ())
        return f"No hidden group called {group!r}. Already attached: {', '.join(on) or 'none'}."

    names = [e["spec"]["function"]["name"] for e in hidden()[match]]
    attach(match)

    return f"Attached {match}: {', '.join(names)}. Call them now."
