"""Learning from project work.

Two things worth keeping come out of working on a project:

  What worked.  When a project is finished with its check passing, a
                recipe is drafted from its goal and log: how that kind of
                job is done, as steps (mind/skills.py). It isn't saved on
                its own: a recipe rides in the prompt from then on, so it's
                yours to approve, like any other. The draft waits on the
                project's card on the Projects page (Save as recipe or
                Dismiss), and the chat says one is there.

                The free-time project (self.free_time_project) never
                finishes on its own: each piece free time finishes is
                marked in its log (PIECE), and the recipe is drafted from
                that piece's part of the log.

  What didn't.  When a background step is undone because it broke a check
                that passed before (mind/worker.py), what it tried and the
                error go into the project's AGENTS.md, under "Mistakes not
                to repeat", so every later step and chat turn reads it
                (mind/coding.py). The newest MAX_MISTAKES are kept there.

self.work_learning false turns both off.
"""
import json
import os
import re
import threading

import config
from core import logbook

MISTAKES = "## Mistakes not to repeat"
MAX_MISTAKES = 15
MAX_MISTAKE = 240
PIECE = "finished a piece: "    # the log line that ends a piece of the free-time project (mind/worker.py)

_DRAFT_PROMPT = """A project was just finished, and its check passes. Write down how this kind of job is done, as a recipe to follow next time a similar job comes up.

The project: {title}
Its goal: {goal}
Its folder: {folder}
Its check command: {check}
Its log, oldest first:
{log}

Answer with JSON only, in this shape:
{{"name": "short name for the job", "when": "when to use it: what someone would ask for", "steps": ["step one", "step two"]}}
2 to 10 steps, each one instruction, naming the tools, files or commands that worked. Leave out the false starts."""


def enabled():
    return bool(getattr(config, "SELF_WORK_LEARNING", True))


# ---------------------------------------------------------------------------
# What didn't: AGENTS.md
# ---------------------------------------------------------------------------
def note_mistake(ws, tried, error):
    """Add a mistake to the project's AGENTS.md (made if it isn't there).
    True when written. Never through a link out of the folder."""
    if not enabled():
        return False
    from mind import coding
    from mind import workspace
    from tools import files

    path = os.path.join(ws, coding.NOTES)
    try:
        full = files.resolve(path)
    except files.Refused:
        return False
    if os.path.islink(path) or not workspace.inside(full, ws):
        return False
    line = "- " + " ".join(f"{tried.strip().rstrip('.')}: broke the check ({error.strip()})".split())[:MAX_MISTAKE]
    try:
        with open(full, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except FileNotFoundError:
        text = ""
    except OSError as e:
        logbook.warn("learn", "couldn't read %s: %s", full, e)
        return False
    text = _with_mistake(text, line)
    try:
        tmp = full + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, full)
    except OSError as e:
        logbook.warn("learn", "couldn't write %s: %s", full, e)
        return False
    logbook.info("learn", "mistake noted in %s", full)
    return True


def _with_mistake(text, line):
    """text with line added to its mistakes section (the newest MAX_MISTAKES kept)."""
    rows = text.splitlines()
    try:
        start = next(i for i, r in enumerate(rows) if r.strip() == MISTAKES)
    except StopIteration:
        head = text.rstrip()
        return (head + "\n\n" if head else "") + MISTAKES + "\n\n" + line + "\n"
    end = next((i for i in range(start + 1, len(rows)) if rows[i].startswith("#")), len(rows))
    items = [r for r in rows[start + 1:end] if r.strip().startswith("- ")]
    if line in items:
        return text
    items = (items + [line])[-MAX_MISTAKES:]
    out = rows[:start + 1] + [""] + items + ([""] + rows[end:] if end < len(rows) else [])
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------------
# What worked: a recipe draft, waiting for you
# ---------------------------------------------------------------------------
def _ask(model, prompt):
    import requests

    from core import lmstudio

    response = requests.post(config.LM_URL, headers=config.LLM_HEADERS, timeout=180,
                             json=lmstudio.chore({"model": model, "messages": [{"role": "user", "content": prompt}]},
                                                 max_tokens=700))
    response.raise_for_status()
    return str(response.json()["choices"][0]["message"]["content"] or "")


def parse_draft(answer):
    """{"name", "when", "steps"} from the model's answer, or None."""
    from mind import skills

    text = re.sub(r"<think>.*?</think>", "", str(answer or ""), flags=re.S)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    name, when, steps = data.get("name"), data.get("when"), data.get("steps")
    if skills.check(name, when, steps):
        return None
    return {"name": " ".join(str(name).split())[:skills.MAX_NAME_CHARS],
            "when": " ".join(str(when).split())[:skills.MAX_WHEN_CHARS],
            "steps": skills.clean_steps(steps)}


def draft_recipe(project_id, model, piece=False):
    """Draft a recipe from a finished project and leave it on its card.
    True when a draft is waiting. Only for a project whose check passes.
    piece: from the piece the free-time project just finished (the log since
    the PIECE line before the last one), while the project stays active."""
    from mind import projects
    from mind import skills

    if not enabled() or not skills.enabled() or not model:
        return False
    p = projects.get(project_id)
    if (not p or p["status"] != ("active" if piece else "done") or not p["check_cmd"] or p["check_ok"] != 1
            or p.get("recipe")):
        return False
    log = [e for e in projects.entries(project_id) if e["kind"] != "wrong"]
    goal = p["goal"] or p["title"]
    if piece:
        ends = [i for i, e in enumerate(log) if e["text"].startswith(PIECE)]
        if not ends:
            return False
        goal += "; the piece just finished: " + log[ends[-1]]["text"][len(PIECE):]
        log = log[(ends[-2] + 1 if len(ends) > 1 else 0):ends[-1]]
    log = log[-30:]
    prompt = _DRAFT_PROMPT.format(
        title=p["title"], goal=goal, check=p["check_cmd"],
        folder=(p["workspace"] or "").replace(os.path.expanduser("~"), "~", 1) or "(none)",
        log="\n".join(f"  {e['kind']}: {e['text']}" for e in log) or "  (nothing logged)")
    try:
        draft = parse_draft(_ask(model, prompt))
    except Exception as e:
        logbook.warn("learn", "project #%s: no recipe drafted: %s", project_id, e)
        return False
    if not draft:
        logbook.info("learn", "project #%s: the recipe draft wasn't usable", project_id)
        return False
    projects.set_work(project_id, recipe=json.dumps(draft, ensure_ascii=False))
    try:
        import ui

        ui.add_message("system", f"Project #{project_id} {'finished a piece' if piece else 'is done'}: a recipe was drafted from it "
                       f"({draft['name']}). Save it or dismiss it on its card on the Projects page.")
    except Exception:
        pass
    return True


def draft_soon(project_id, model, piece=False):
    """draft_recipe on a worker thread: it's a model request, never in a turn's way."""
    if not enabled() or not model:
        return
    threading.Thread(target=draft_recipe, args=(project_id, model, piece), daemon=True,
                     name=f"recipe-{project_id}").start()


def save_draft(project_id):
    """The waiting draft saved as a recipe (you said yes on the page). (ok, message)."""
    from mind import projects
    from mind import skills

    p = projects.get(project_id)
    try:
        draft = json.loads((p or {}).get("recipe") or "")
    except ValueError:
        draft = None
    if not draft:
        return False, "there's no recipe draft on it"
    problem = skills.check(draft.get("name"), draft.get("when"), draft.get("steps"))
    if problem:
        return False, problem
    new = skills.add(draft["name"], draft["when"], skills.clean_steps(draft["steps"]))
    projects.set_work(project_id, recipe="")
    return True, f"saved as recipe #{new}"


def dismiss_draft(project_id):
    from mind import projects

    projects.set_work(project_id, recipe="")
    return True, "recipe draft dismissed"
