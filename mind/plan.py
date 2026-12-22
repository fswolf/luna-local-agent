"""A plan: the steps of a task, ticked off as they're done.

For anything over a couple of steps, the model writes its steps down
first with update_plan, then does them one at a time and ticks each off.
It keeps a long task on track (the plan is in the prompt, so step six
still knows what step two decided), and you see it: each change shows in
the chat as the whole checklist, and a project's plan is on its card on
the Projects page, where you can see where it got to and redirect it.

A plan belongs to a project: the one named, or the one the turn is
working in (mind/coding.py). Without one it's the chat's plan, kept in
agent/plan.json: in the prompt until it's finished or STALE_HOURS go by
without a change, whichever is first.

A step is plain text, up to MAX_TEXT characters; a plan is up to
MAX_STEPS of them.
"""
import json
import os
import time

import config
from core import logbook

MAX_STEPS = 15
MAX_TEXT = 200
STALE_HOURS = 12


class Bad(ValueError):
    pass


def _chat_file():
    return os.path.join(config.AGENT_DIR, "plan.json")


def clean(steps):
    """Steps as given (a list, or text with one per line): [{"text", "done"}]."""
    if isinstance(steps, str):
        steps = [s for s in steps.splitlines()]
    if not isinstance(steps, (list, tuple)):
        raise Bad("steps should be a list of short lines")
    out = []
    for s in steps:
        text = s.get("text", "") if isinstance(s, dict) else s
        text = " ".join(str(text or "").split()).lstrip("-*• ").strip()
        for prefix in ("[ ]", "[x]", "[X]"):
            if text.startswith(prefix):
                text = text[len(prefix):].strip()
        if text:
            out.append({"text": text[:MAX_TEXT], "done": bool(s.get("done")) if isinstance(s, dict) else False})
    if not out:
        raise Bad("a plan needs at least one step")
    if len(out) > MAX_STEPS:
        raise Bad(f"that's {len(out)} steps - keep a plan to {MAX_STEPS} at most; group the small ones")
    return out


def _parse(text):
    try:
        data = json.loads(text or "[]")
    except ValueError:
        return []
    if isinstance(data, dict):
        data = data.get("steps") or []
    return [s for s in data if isinstance(s, dict) and s.get("text")] if isinstance(data, list) else []


# ---------------------------------------------------------------------------
# Where a plan is kept
# ---------------------------------------------------------------------------
def get(project_id=None):
    """The steps of a project's plan, or the chat's (project_id None)."""
    if project_id is not None:
        from mind import projects

        p = projects.get(project_id)
        return _parse(p.get("plan")) if p else []
    try:
        with open(_chat_file(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return _parse(json.dumps(data))


def _chat_updated():
    try:
        return os.path.getmtime(_chat_file())
    except OSError:
        return 0


def save(steps, project_id=None):
    if project_id is not None:
        from mind import projects

        if not projects.set_work(project_id, plan=json.dumps(steps, ensure_ascii=False)):
            raise Bad(f"there's no project {project_id}")
        return
    path = _chat_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"steps": steps, "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Changing it
# ---------------------------------------------------------------------------
def update(project_id=None, steps=None, done=None, undone=None):
    """Write a new plan (steps) and/or tick steps (done, 1-based numbers) or
    untick them (undone). Returns the plan after."""
    plan = clean(steps) if steps not in (None, "", []) else get(project_id)
    if not plan:
        raise Bad("there's no plan yet - give the steps first")

    def numbers(given):
        if given in (None, "", []):
            return []
        if not isinstance(given, (list, tuple)):
            given = str(given).replace(",", " ").split()
        out = []
        for n in given:
            try:
                n = int(str(n).strip().lstrip("#"))
            except ValueError:
                raise Bad(f"{n!r} isn't a step number")
            if not 1 <= n <= len(plan):
                raise Bad(f"there's no step {n}: the plan has {len(plan)}")
            out.append(n)
        return out

    for n in numbers(done):
        plan[n - 1]["done"] = True
    for n in numbers(undone):
        plan[n - 1]["done"] = False
    save(plan, project_id)
    logbook.info("plan", "%s: %d/%d done", f"project #{project_id}" if project_id is not None else "chat",
                 sum(s["done"] for s in plan), len(plan))
    return plan


# ---------------------------------------------------------------------------
# Showing it
# ---------------------------------------------------------------------------
def progress(plan):
    done = sum(1 for s in plan if s["done"])
    return done, len(plan)


def next_step(plan):
    """(number, text) of the first step not done, or (0, '')."""
    for i, s in enumerate(plan, 1):
        if not s["done"]:
            return i, s["text"]
    return 0, ""


def lines(plan, width=0):
    out = []
    for i, s in enumerate(plan, 1):
        text = s["text"] if not width or len(s["text"]) <= width else s["text"][:width - 1] + "…"
        out.append(f"[{'x' if s['done'] else ' '}] {i}. {text}")
    return out


def for_chat(plan, title="Plan"):
    """The whole checklist, for the chat."""
    done, total = progress(plan)
    head = f"{title} ({done}/{total} done)" if done < total else f"{title}: all {total} steps done"
    return "\n".join([head] + lines(plan))


def for_prompt(plan):
    """A plan as the prompt carries it: every step, its box, the next one named."""
    done, total = progress(plan)
    n, text = next_step(plan)
    after = f" Next: step {n}, {text}" if n else " All done."
    return f"plan ({done}/{total} done):\n" + "\n".join("     " + line for line in lines(plan, 120)) + "\n    " + after


def prompt_block():
    """The chat's own plan for the prompt, while it's unfinished and recent."""
    plan = get()
    if not plan or next_step(plan)[0] == 0:
        return ""
    if time.time() - _chat_updated() > STALE_HOURS * 3600:
        return ""
    return ("Your plan for the task in hand - do the steps in order and tick each off with update_plan "
            "(done) as soon as it's finished; change the plan the same way if it turns out wrong:\n  "
            + for_prompt(plan))
