"""What a project allows without asking, from the chat.

Every file change and every command from the chat asks first. Working on
a project that's a popup for every edit and every test run. So each
project with a folder can have rules, set by you on its card on the
Projects page or with /projects allow (never by the model: no tool
changes them):

  writes      file changes inside its folder don't ask (its .git folder,
              and the places files are code that runs later, still do)
  commands    commands that don't ask, one per line, run in its folder:
                pytest          exactly that command
                pytest *        that command with any arguments
              A command with anything that chains, redirects or
              substitutes (; & | > < ` $ and the like) never matches, so
              "pytest; rm -rf ~" asks like any other.

A rule only counts on your own turns (not Discord, a job, stream chat or
someone else talking), and never once the turn has taken in outside
content: a web page or an MCP result can write a command as well as you
can. A command allowed by a rule runs boxed in to the folder when
bubblewrap is there, the way a project's own work does.
"""
import json
import os
import re
import shlex

from core import logbook
from core import turnctx

MAX_RULES = 30
MAX_RULE = 200
# anything that chains, redirects, substitutes, expands or escapes: never matched by a rule
_SHELL_SIGNS = re.compile(r"[;&|`$<>(){}\[\]*?!~#\\\n\r]")


def rules(project):
    """{"writes": bool, "commands": [rule]} for a project (a row from mind/projects.py)."""
    try:
        data = json.loads(project.get("allow") or "{}")
    except (ValueError, TypeError, AttributeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    commands = [c for c in data.get("commands") or [] if isinstance(c, str) and c.strip()]
    return {"writes": bool(data.get("writes")), "commands": commands[:MAX_RULES]}


def clean_rule(text):
    """A command rule as stored, or raises ValueError saying why it can't be one."""
    rule = " ".join(str(text or "").split())
    if not rule:
        raise ValueError("an empty rule")
    if len(rule) > MAX_RULE:
        raise ValueError("too long for a rule")
    body = rule[:-2] if rule.endswith(" *") else rule
    if _SHELL_SIGNS.search(body):
        raise ValueError("a rule is a plain command, like pytest or npm test * - no ; | > $ and the like")
    try:
        if not shlex.split(body):
            raise ValueError("an empty rule")
    except ValueError as e:
        raise ValueError(f"can't read it as a command: {e}")
    return rule


def save(project_id, writes=None, commands=None):
    """Change a project's rules; returns them. commands replaces the list."""
    from mind import projects

    p = projects.get(project_id)
    if not p:
        raise ValueError(f"there's no project {project_id}")
    now = rules(p)
    if writes is not None:
        now["writes"] = bool(writes)
    if commands is not None:
        kept = []
        for c in commands:
            c = clean_rule(c)
            if c not in kept:
                kept.append(c)
        if len(kept) > MAX_RULES:
            raise ValueError(f"at most {MAX_RULES} command rules")
        now["commands"] = kept
    projects.set_work(project_id, allow=json.dumps(now))
    logbook.info("allow", "project #%s: writes %s, %d command rule(s)", project_id, now["writes"], len(now["commands"]))
    return now


def matches(command, rule):
    """Does a command line fit a rule?"""
    if _SHELL_SIGNS.search(command):
        return False
    try:
        words = shlex.split(command)
        any_args = rule.endswith(" *")
        want = shlex.split(rule[:-2] if any_args else rule)
    except ValueError:
        return False
    if any_args:
        return words[:len(want)] == want and len(words) >= len(want)
    return words == want


def _mine(turn):
    """Your own turn, nothing outside in it: rules may count."""
    return (turn.private and not turn.job and not turn.remote and turn.speaker is None
            and not turn.workspace and not turn.seen)


def _project_at(full):
    from mind import coding

    return coding.project_at(full)


def write_allowed(full):
    """The project whose rules let this file change go without asking, or None."""
    if not _mine(turnctx.current()):
        return None
    p = _project_at(full)
    if not p or not rules(p)["writes"]:
        return None
    from mind import workspace
    from tools import files

    ws = os.path.realpath(p["workspace"])
    if workspace.inside(full, os.path.join(ws, ".git")) or files._guarded(full):
        return None
    return p


def command_allowed(command, cwd):
    """(project, rule) when a rule lets this command run in cwd without asking, else (None, '')."""
    if not _mine(turnctx.current()):
        return None, ""
    p = _project_at(cwd)
    if not p:
        return None, ""
    for rule in rules(p)["commands"]:
        if matches(command, rule):
            return p, rule
    return None, ""


def describe(project):
    r = rules(project)
    parts = ["file changes in its folder" if r["writes"] else ""] + r["commands"]
    return ", ".join(x for x in parts if x) or "nothing (everything asks)"
