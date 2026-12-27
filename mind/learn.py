"""Learning from project work.

Two things worth keeping come out of working on a project:

  What worked.  When a project is finished with its check passing, a
                recipe is drafted from its goal and log: how that kind of
                job is done, as steps (mind/skills.py). It isn't saved on
                its own: a recipe rides in the prompt from then on, so it's
                yours to approve, like any other. The draft waits on the
                project's card on the Projects page (Save as recipe or
                Dismiss), and the chat says one is there.

                A project kept open (its card's Keep open) never finishes
                on the agent's say-so: each done finishes a piece of work,
                marked in its log as a finished entry, and the recipe is
                drafted from that piece's part of the log.

  What didn't.  When a background step is undone because it broke a check
                that passed before (mind/worker.py), what it changed and the
                error go into the project's AGENTS.md, under "Mistakes not
                to repeat", so every later step and chat turn reads it
                (mind/coding.py). What it changed is read from the change
                itself (describe): the step's own words were often missing,
                cut off, or about something else. A step that was
                interrupted leaves none: half a change says nothing. The
                newest MAX_MISTAKES are kept there.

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
MAX_MISTAKE = 260
MAX_ERROR = 100            # of them for the check's error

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
def _short(text, most):
    """text in most characters, cut between words."""
    text = " ".join(str(text).split())
    if len(text) <= most:
        return text
    cut = text[:most - 3]
    return (cut[:cut.rfind(" ")] if " " in cut[most // 2:] else cut).rstrip(" ,;:([{") + "..."


def describe(diff, room=140):
    """What a change did, from its git diff, in a line: the file, the function when git names one,
    and the line it changed. '' when there's nothing to say."""
    places = []
    for part in re.split(r"(?m)^(?=diff --git )", diff):
        m = re.search(r"(?m)^\+\+\+ b/(.+)$", part) or re.search(r"(?m)^--- a/(.+)$", part) \
            or re.match(r"diff --git a/.+ b/(.+)", part)
        if not m:
            continue
        path = m.group(1).strip()
        if "@@ " not in part:
            places.append((path, "changed", [], []))          # a picture, a mode: no lines to name
        for hunk in re.split(r"(?m)^(?=@@ )", part)[1:]:
            head, _, body = hunk.partition("\n")
            rows = body.split("\n")
            old = [r[1:].strip() for r in rows if r.startswith("-") and r[1:].strip()]
            new = [r[1:].strip() for r in rows if r.startswith("+") and r[1:].strip()]
            if old or new:
                where = path + "".join(f", {_short(x, 40)}" for x in [head.split("@@")[-1].strip(" {:")] if x)
                kind = "new file" if "\nnew file mode" in part else "deleted" if "\ndeleted file mode" in part else ""
                places.append((where, kind, old, new))
    if not places:
        return ""
    # code before its tests: a step that did both was after the code
    places.sort(key=lambda p: bool(re.search(r"(^|/)(tests?|spec|__tests__)/", p[0])))
    where, kind, old, new = places[0]
    more = f" (and {len(places) - 1} more change{'s' if len(places) != 2 else ''})" if len(places) > 1 else ""
    room = max(20, room - len(where) - len(more))
    if kind:
        return f"{where}: {kind}{more}"
    first = next(((a, b) for a, b in zip(old, new) if a != b), None)
    if first:
        what = f"`{_short(first[0], room // 2)}` changed to `{_short(first[1], room // 2)}`"
    elif len(new) == len(old):
        what = "only its spacing changed"
    else:
        what = f"added `{_short(new[len(old):][0], room)}`" if len(new) > len(old) else f"removed `{_short(old[len(new):][0], room)}`"
    return f"{where}: {what}{more}"


def note_mistake(ws, change, error):
    """Add a mistake to the project's AGENTS.md (made if it isn't there): the change (describe) and
    the check's error. True when written. Never through a link out of the folder."""
    if not enabled() or not str(change or "").strip():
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
    error = _short(error, MAX_ERROR)
    line = f"- {_short(change.strip().rstrip('.'), MAX_MISTAKE - len(error) - 30)}. This broke the check: {error}"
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
    piece: from the piece of work a kept-open project just finished (its log
    between the last two finished entries), while the project stays active."""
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
        ends = [i for i, e in enumerate(log) if e["kind"] == "finished"]
        if not ends:
            return False
        goal += "; the piece of work just finished: " + log[ends[-1]]["text"]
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

        ui.add_message("system", f"Project #{project_id} {'finished a piece of work' if piece else 'is done'}: "
                       f"a recipe was drafted from it "
                       f"({draft['name']}). Save it or dismiss it on its card on the Projects page.")
    except Exception:
        pass
    return True


def draft_soon(project_id, model, piece=False):
    """draft_recipe on a worker thread: it's a model request, never in a turn's way."""
    from mind import projects

    if not enabled() or not model or (projects.get(project_id) or {}).get("play"):      # free play is no recipe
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
