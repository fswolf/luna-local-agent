"""Looking at her own numbers.

The thought log measures things about each turn that she can't see from
the inside: how likely each token she produced actually was, what she
nearly said instead, which review flags it tripped. This hands one turn
of that back to her - on request, never pushed into every prompt,
because a model that knows its scratchpad is being read starts writing
it for an audience.

Read-only and only ever her own turns. It is not in chatroom's tool
ceiling, so a stranger in stream chat can't ask her to recite her
history; the turns it reads never include chat turns anyway, since
those aren't recorded.

What comes back is measurement, worded as measurement. What she makes
of it is generated text like anything else she says, which is why the
viewer keeps the raw numbers next to it.
"""
from datetime import datetime

from core import timeutil

from . import tool


def _private():
    """Is the turn in flight Ryan's own? These tools answer about him and
    about her history with him; a stream-chat turn gets nothing, even if
    a model names a tool it wasn't offered."""
    from core import turnctx

    return turnctx.current().private


_NOT_HERE = "Not available on a stream-chat turn."


def _available():
    try:
        from mind import thoughtlog

        return thoughtlog.enabled()
    except Exception:
        return False


@tool(
    "introspect",
    "Look at measured data about one of your own earlier replies: how "
    "sure you actually were of each word (from your token probabilities), "
    "the words you nearly said instead, and any problems the review "
    "flagged. Use it when asked how confident you were, why you said "
    "something, or whether you were guessing. It describes a past reply, "
    "not the one you're writing now.",
    {
        "turns_back": {
            "type": "integer",
            "description": "Which reply: 1 is your previous one, 2 the one "
                           "before that. Defaults to 1.",
        },
    },
    available=_available,
    why=lambda: "the reasoning log is off (thoughts.enabled)",
)
def _introspect(turns_back=1):
    if not _private():
        return _NOT_HERE

    import config
    from mind import thoughtlog

    try:
        back = max(1, min(int(turns_back or 1), 50))
    except (TypeError, ValueError, OverflowError):
        back = 1

    # her own replies to him: jobs, games and stream chat are in the log too
    rows = [r for r in thoughtlog.rows(limit=back + 200) if thoughtlog.his_turn(r)]

    if len(rows) < back:
        return "There's no recorded reply that far back."

    row = rows[back - 1]
    lines = []

    try:
        when = timeutil.relative(datetime.fromisoformat(row["timestamp"]),
                                 datetime.now())
    except (ValueError, TypeError):
        when = row["timestamp"]

    said = " ".join(row["user_text"].split())
    lines.append(f"Your reply from {when}, to: \"{said[:160]}\"")

    if row.get("n_tokens"):
        runs = thoughtlog.tokens_for(row["id"])
        shape = thoughtlog.confidence(runs)

        replied = sum(1 for run in runs for t in run if t[1] == "a")

        if shape["conf"] is not None:
            lines.append(
                f"Measured confidence (your token probabilities, not an "
                f"opinion): {shape['conf']:.0%} on average across the reply; "
                f"{shape['low']} of its {replied} tokens "
                f"{'was' if shape['low'] == 1 else 'were'} under {thoughtlog.LOW:.0%}."
            )

        for text, p, alts in thoughtlog.shakiest(runs):
            nearly = ", ".join(f"\"{a.strip() or '(end)'}\" {q:.0%}" for a, q in alts)
            lines.append(f"- \"{text.strip()}\" was only {p:.0%} likely"
                         + (f"; you nearly said {nearly}" if nearly else ""))
    elif getattr(config, "LLM_BACKEND", "") != "llama":
        lines.append("Token confidence isn't measured on this server (LM "
                     "Studio) - only on llama-server.")
    else:
        lines.append("No token confidence was recorded for that reply.")

    flags = row.get("flags") or []

    lines.append("Review flags: " + ("; ".join(flags) if flags else "none."))

    if row.get("tools"):
        lines.append("Tools you called: " + ", ".join(row["tools"]) + ".")

    if row.get("mood_e") or row.get("mood_w"):
        lines.append(f"Your mood then: {row.get('mood_e', '')}, {row.get('mood_w', '')}.")

    if row.get("highlight"):
        lines.append(f"How your thinking ended: \"{row['highlight']}\"")

    return "\n".join(lines)


@tool(
    "self_status",
    "Check on yourself: which model and server you're running on, how "
    "full your context window is, your mood, how long you've been up, how "
    "sure your replies have been today (measured from your own token "
    "probabilities), what the review flagged, and what you've learned and "
    "remember. Use it when asked how you're doing, how today has gone, or "
    "about yourself.",
    {},
)
def _self_status():
    if not _private():
        return _NOT_HERE

    import config

    lines = []

    try:
        from core import lmstudio

        backend = {"llama": "llama-server", "lmstudio": "LM Studio"}.get(
            getattr(config, "LLM_BACKEND", ""), "an unknown server")
        lines.append(f"Running {lmstudio.model or 'an unknown model'} on {backend}.")
    except Exception:
        pass

    try:
        # Her last real prompt, as the context bar shows it, so the two
        # agree; before her first turn, an estimate built the way a turn is.
        total = window = 0
        try:
            from web import livefeed

            last = livefeed.last("context") or {}
            total, window = int(last.get("used") or 0), int(last.get("window") or 0)
        except Exception:
            pass

        if not (total and window):
            import llm

            _parts, total, window = llm.prompt_budget("")

        if window:
            lines.append(f"Each prompt is about {total:,} tokens of a {window:,}-token "
                         f"context window ({total / window:.0%} full).")
    except Exception:
        pass

    try:
        from mind import reflect

        lines.append(f"Started {timeutil.relative(reflect.START, datetime.now())}.")
    except Exception:
        pass

    try:
        from mind import mood

        label, energy, warmth, why = mood.state()

        if label:
            e, w = mood.bands()
            lines.append(f"Mood: {label} (energy {e}, warmth {w})"
                         + (f" - lately: {'; '.join(why[-2:])}" if why else "") + ".")
    except Exception:
        pass

    try:
        from mind import reflect

        t = reflect.today()

        if t["replies"]:
            line = f"Today: {t['replies']} replies recorded."

            if t["conf"] is not None:
                line += (f" Average measured confidence {t['conf']:.0%} over "
                         f"{t['scored']} scored replies; {t['low']} under "
                         f"{config.SELF_HEDGE_BELOW:.0%}")
                line += (f", and you said you were unsure in {t['hedged']} of those."
                         if t["low"] else ".")

            if t["rethinks"]:
                line += f" You took a second look {t['rethinks']} time(s)."

            lines.append(line)
            lines.append("Review flags today: " + (", ".join(f"{name} ×{n}" for name, n in t["flags"])
                                                    if t["flags"] else "none."))
        else:
            lines.append("No replies recorded yet today.")

        if getattr(config, "LLM_BACKEND", "") != "llama":
            lines.append("(Confidence is only measured on llama-server.)")
    except Exception:
        pass

    try:
        from mind import longterm
        from mind import notebook

        n = notebook.counts()
        known = [f"{len(longterm.get_facts())} facts about the user", f"{n['lessons']} lessons about yourself",
                 f"notes on {n['episodes']} past conversations and game sessions"]
        if n.get("games"):
            known.append(f"how you feel about {n['games']} game{'s' if n['games'] != 1 else ''} you've played")
        lines.append("You remember " + ", ".join(known[:-1]) + ", and " + known[-1] + ".")
        newest = notebook.lessons()[-1:]

        if newest:
            lines.append(f"Your newest lesson: \"{newest[0]['text']}\"")

        last = notebook.get("dream_at")

        if last:
            lines.append(f"You last reflected on your mistakes "
                         f"{timeutil.relative(datetime.fromisoformat(last), datetime.now())}.")
    except Exception:
        pass

    return "\n".join(lines) or "Couldn't read anything about yourself right now."


# ---------------------------------------------------------------------------
# Her notebook, from her side (mind/notebook.py / mind/reflect.py)
# ---------------------------------------------------------------------------
def _show(line):
    try:
        import ui

        ui.add_message("system", line)
    except Exception:
        pass


def _episodes_on():
    import config

    return bool(getattr(config, "SELF_EPISODES", True))


def _lessons_on():
    import config

    return bool(getattr(config, "SELF_LESSONS", True))


@tool(
    "recall_episodes",
    "Search your own notes on past conversations - what you talked about, "
    "what got decided, what was left unfinished. Use it when asked about an "
    "earlier conversation that isn't in front of you.",
    {
        "query": {
            "type": "string",
            "description": "What the conversation was about, e.g. 'waybar clock'. "
                           "Empty for the most recent ones.",
        },
    },
    available=_episodes_on,
    why=lambda: "episodic memory is off (self.episodes)",
)
def _recall_episodes(query=""):
    if not _private():
        return _NOT_HERE

    from mind import notebook

    found = notebook.search_episodes(query, limit=3)

    if not found:
        return ("No notes on a conversation like that. search_history searches "
                "the word-for-word transcript instead.")

    out = []

    for e in found:
        try:
            when = timeutil.relative(datetime.fromisoformat(e["ended"]), datetime.now())
        except ValueError:
            when = e["ended"]

        out.append(f"({when}, {e['started'][:10]}) {e['summary']}")

    return "\n".join(out)


# Tools whose results are someone else's words. A lesson is permanent and
# rides in every prompt after it, so one noted on a turn that read a web
# page or a file could be that page talking, not him.
_OUTSIDE = {"web_search", "read_page", "read_file", "look_at_screen", "clipboard",
            "list_files", "search_files", "code_outline", "find_definition", "find_references", "check_code"}
_noted = {"n": 0, "day": None}
MAX_NOTED_PER_DAY = 3


def _today(count):
    """How many so far today. It used to count until a restart, so an app left running for a week
    had three lessons for all of it, with "the rest can wait for tonight" every time."""
    day = datetime.now().date()
    if count["day"] != day:
        count.update(n=0, day=day)
    return count["n"]


def _approve(text):
    import config
    from core import turnctx
    import ui

    if turnctx.current().source == "voice":
        try:
            from voice.speech import speak

            speak("Can I remember a lesson from that? It's on screen.")
        except Exception:
            pass

    return ui.ask_approval(
        title="Keep this lesson?",
        note="added to the prompt from now on - /lessons forget <n> undoes it",
        body=[text],
        timeout=getattr(config, "FILES_APPROVAL_TIMEOUT", 300),
    )


@tool(
    "note_lesson",
    "Write down a lesson about your own behaviour that you'll follow from now "
    "on - when the user corrects how you did something, or you notice a "
    "mistake you keep making. The user approves it on screen first. One "
    "line, an instruction to yourself, specific "
    "enough to act on: \"When asked for a time in another timezone, call "
    "get_datetime first.\" Not for facts about the user - remember_fact is "
    "for those.",
    {
        "lesson": {
            "type": "string",
            "description": "The lesson, one line, as an instruction to yourself.",
        },
    },
    required=("lesson",),
    available=_lessons_on,
    why=lambda: "lessons are off (self.lessons)",
)
def _note_lesson(lesson):
    if not _private():
        return _NOT_HERE

    import config
    from mind import notebook

    try:
        import llm

        outside = set(llm._last_raw.get("called") or ()) & _OUTSIDE
    except Exception:
        outside = set()

    if outside:
        return (f"Refused: this turn read outside content ({', '.join(sorted(outside))}). "
                "Lessons only come from the conversation itself - ask the user if "
                "they want it noted, next turn.")

    if _today(_noted) >= MAX_NOTED_PER_DAY:
        return ("Nothing was saved: you've noted enough lessons for today. The rest can wait "
                "for your daily reflection.")

    text = " ".join(str(lesson or "").split())

    if len(text) < 12:
        return "Refused: too short to act on - say what to do, and when."

    if len(text) > 300:
        return "Refused: keep it to one line, under 300 characters."

    same = notebook.similar(text, [l["text"] for l in notebook.lessons()])

    if same:
        notebook.add_lesson(same)  # counts as a hit on the one she has

        return "You already have a lesson that says that - it's been reinforced."

    # A lesson rides in every prompt from now on, so it gets the same
    # treatment as a file write: he sees it and says yes. Whatever talked
    # her into it - a page she read three turns ago, a viewer - this is
    # the step it can't skip.
    if not _approve(text):
        return ("That wasn't approved, so it wasn't saved. Don't ask again "
                "this turn.")

    new = notebook.add_lesson(text, origin="self")

    if new is None:
        return "You already have a lesson that says that - it's been reinforced."

    _noted["n"] += 1
    _show(f"Lesson #{new} saved: {text}\n  (/lessons forget {new} drops it)")

    return f"Noted as lesson #{new}. It applies from your next reply on."


@tool(
    "reflect_now",
    "Look back over your own recent mistakes and low-confidence replies right "
    "now, and write lessons from them - instead of waiting for the daily "
    "reflection. Runs in the background for a minute or two. Use it after a "
    "run of mistakes, or when the user asks you to reflect.",
    {},
    available=_lessons_on,
    why=lambda: "lessons are off (self.lessons)",
)
def _reflect_now():
    if not _private():
        return _NOT_HERE

    from core import lmstudio
    from mind import reflect

    return reflect.reflect_soon(lmstudio.model, show=_show)


# ---------------------------------------------------------------------------
# Skills: recipes for multi-step jobs that went right (mind/skills.py)
# ---------------------------------------------------------------------------
_saved_skills = {"n": 0, "day": None}
MAX_SKILLS_PER_DAY = 5


def _skills_on():
    from mind import skills

    return skills.enabled()


def _approve_skill(name, when, steps, warn=""):
    import config
    from core import turnctx
    import ui

    body = [f"name: {name}", f"use when: {when}", ""] + [f"{i}. {s}" for i, s in enumerate(steps, 1)]

    if warn:
        body += ["", warn]

    approver = turnctx.current().approver

    if approver is not None:
        return bool(approver("skill", name, body, bool(warn)))

    if turnctx.current().source == "voice":
        try:
            from voice.speech import speak

            speak("Can I save how I did that? It's on screen.")
        except Exception:
            pass

    return ui.ask_approval(
        title="Save this recipe?",
        note="it goes into the prompt when a similar job comes up - /skills forget <n> undoes it",
        body=body,
        timeout=getattr(config, "FILES_APPROVAL_TIMEOUT", 300),
    )


@tool(
    "save_skill",
    "Save how you just did a multi-step job as a recipe, so next time you can follow "
    "it instead of working it out again. Use it when a job took several steps or "
    "tool calls and it worked, or when the user says to remember how you did "
    "something. The user approves it on screen. Write the steps as instructions to "
    "yourself, naming the tools and the exact commands or arguments that worked.",
    {
        "name": {"type": "string",
                 "description": "Short name for the job: 'check if the voice server is up'."},
        "when": {"type": "string",
                 "description": "When to use it - what the user would say or need."},
        "steps": {"type": "array", "items": {"type": "string"},
                  "description": "The steps in order, one instruction each (2-12)."},
    },
    required=("name", "when", "steps"),
    available=_skills_on,
    why=lambda: "skills are off (self.skills)",
)
def _save_skill(name, when, steps):
    if not _private():
        return _NOT_HERE

    from mind import skills

    if _today(_saved_skills) >= MAX_SKILLS_PER_DAY:
        return "Nothing was saved: you've saved enough recipes for today. The rest can wait."

    problem = skills.check(name, when, steps)

    if problem:
        return f"Not saved: {problem}."

    clean = skills.clean_steps(steps)
    name = " ".join(str(name).split())[:skills.MAX_NAME_CHARS]
    when = " ".join(str(when).split())[:skills.MAX_WHEN_CHARS]

    try:
        import llm

        called = set(llm._last_raw.get("called") or ())
    except Exception:
        called = set()

    outside = called & _OUTSIDE
    warn = (f"(this turn read outside content: {', '.join(sorted(outside))} - "
            "check the steps say what you'd want)" if outside else "")
    same = skills.find_same(name, when)

    if not _approve_skill(name, when, clean, warn):
        return "That wasn't approved, so it wasn't saved. Don't ask again this turn."

    new = skills.add(name, when, clean, tools=called - {"save_skill"})
    _saved_skills["n"] += 1
    verb = "updated" if same else "saved"
    _show(f"Recipe #{new} {verb}: {name}\n  (/skills show {new} prints it, /skills forget {new} drops it)")

    return f"Recipe #{new} {verb}. It comes back in your prompt when a similar job does."


# ---------------------------------------------------------------------------
# Ongoing projects (mind/projects.py)
# ---------------------------------------------------------------------------
MAX_ACTIVE_PROJECTS = 6


def _find_project(ref):
    """projects.find(), with an id too big for SQLite read as no match
    rather than an OverflowError from inside the database call."""
    from mind import projects

    digits = str(ref or "").strip().lstrip("#")

    if digits.isdigit() and (len(digits) > 19 or int(digits) > 2 ** 63 - 1):
        return None

    return projects.find(ref)


def _projects_on():
    from mind import projects

    return projects.enabled()


def _own_work(p):
    """Is this turn a project's own work turn (mind/worker.py), on p? It
    may keep its own log, though it isn't a private turn."""
    from core import turnctx

    turn = turnctx.current()
    return bool(p and turn.workspace and turn.project_id is not None
                and int(turn.project_id) == int(p["id"]))


def _work_setup(pid, folder, check, role=""):
    """Give a project a folder, a check command and a role. '' when done, else why not."""
    from mind import projects, workspace

    fields = {}

    if str(folder or "").strip():
        try:
            fields["workspace"] = workspace.make(folder)
        except (workspace.Refused, OSError) as e:
            return f"that folder can't be its workspace: {e}"

    if str(check or "").strip():
        fields["check_cmd"] = check
        fields["check_ok"] = None

    if str(role or "").strip():
        fields["role"] = role

    if fields:
        projects.set_work(pid, **fields)

    return ""


@tool(
    "start_project",
    "Start tracking a piece of work you and the user are doing together that will "
    "outlast this conversation - fixing something, building something, a plan. It "
    "stays in your prompt every session until it's done. Not for one-off questions.",
    {
        "title": {"type": "string", "description": "Short name: 'fix the Mac audio'."},
        "goal": {"type": "string", "description": "What done looks like, one line."},
        "folder": {"type": "string", "description": "For work on files: the folder it lives in, under ~. Optional."},
        "check": {"type": "string", "description": "For work on files: a command that exits 0 when the work "
                                                   "still runs (tests, a build, a syntax check). Optional."},
        "role": {"type": "string", "description": "Optional: who to be while working on it, a line or two "
                                                 "('a game designer who cares how jumps feel')."},
    },
    required=("title",),
    available=_projects_on,
    why=lambda: "projects are off (self.projects)",
)
def _start_project(title, goal="", folder="", check="", role=""):
    if not _private():
        return _NOT_HERE

    from mind import projects

    if len(" ".join(str(title or "").split())) < 4:
        return "Not started: give it a name, a few words."

    if len(projects.projects("active")) >= MAX_ACTIVE_PROJECTS:
        return ("There are already enough active projects - finish or pause one with "
                "update_project first, or ask the user which to drop.")

    pid, new = projects.start(title, goal)
    bad = _work_setup(pid, folder, check, role)
    _show(f"Project #{pid} {'started' if new else 'picked back up'}: {' '.join(str(title).split())}"
          f"\n  (/projects show {pid}, /projects drop {pid})")

    return (f"Project #{pid} {'started' if new else 'is active again'}. Record each step with "
            "update_project as you go." + (f" Not set: {bad}." if bad else ""))


@tool(
    "update_project",
    "Record progress on an ongoing project: what you tried, what you found out, a "
    "decision, and the next step. Call it after each real step, not just at the end, "
    "so the next session knows where things stand. status 'done' when it's finished, "
    "'paused' when it's on hold.",
    {
        "project": {"type": "string", "description": "Its number or name."},
        "tried": {"type": "string", "description": "What was just tried, and the result."},
        "found": {"type": "string", "description": "Something learned - a cause, a fact."},
        "decided": {"type": "string", "description": "A decision made."},
        "next": {"type": "string", "description": "The next step, replacing the old one."},
        "status": {"type": "string", "enum": ["active", "paused", "done"]},
    },
    required=("project",),
    available=_projects_on,
    why=lambda: "projects are off (self.projects)",
)
def _update_project(project, tried="", found="", decided="", next="", status=""):
    from mind import projects

    p = _find_project(project)

    if not _private() and not _own_work(p):
        return _NOT_HERE

    if not p:
        names = ", ".join(f"#{x['id']} {x['title']}" for x in projects.projects()[:8]) or "none"
        return f"No project matches '{project}'. Projects: {names}."

    wrote = []

    for kind, text in (("tried", tried), ("found", found), ("decided", decided)):
        if str(text or "").strip():
            projects.log(p["id"], kind, text)
            wrote.append(kind)

    if str(next or "").strip():
        projects.log(p["id"], "next", next)
        projects.set_next(p["id"], next)
        wrote.append("next")

    kept_open = ""
    if status == "done" and (p["ongoing"] or p["play"]) and p["status"] == "active":
        from mind import worker

        if worker.running() != p["id"]:
            # kept open (its card's Keep open): this piece of work is finished, not the project.
            # (A background step's done is reviewed first: mind/worker.py does the same after.)
            what = " ".join(str(tried or decided or found or "").split())[:200]
            projects.finish_piece(p["id"], what)
            wrote.append("finished")
            status = ""
            kept_open = (" It's free play, so what you were making is marked finished and the folder stays yours."
                         if p["play"] else
                         " It's kept open (Keep open on its card), so this piece of work is marked finished "
                         "and the project stays active; only the user can finish it, with Done on its card.")
            _show(f"Project #{p['id']} {p['title']}: a piece of work finished; it's kept open")
            try:
                from core import lmstudio
                from mind import learn

                learn.draft_soon(p["id"], lmstudio.model, piece=True)
            except Exception as e:
                from core import logbook

                logbook.warn("projects", "no recipe draft for #%s: %s", p["id"], e)

    if status and status != p["status"]:
        projects.set_status(p["id"], status)
        wrote.append(status)

        if status == "done":
            _show(f"Project #{p['id']} done: {p['title']}")
            try:
                from core import lmstudio
                from mind import learn, worker

                # a recipe from it, if its check passes. A background step saying done is
                # reviewed first: the worker drafts it once the review passes (mind/worker.py)
                if worker.running() != p["id"]:
                    learn.draft_soon(p["id"], lmstudio.model)
            except Exception as e:
                from core import logbook

                logbook.warn("projects", "no recipe draft for #%s: %s", p["id"], e)

    if not wrote:
        return "Nothing recorded - give at least one of tried, found, decided, next or status."

    return f"Project #{p['id']} updated ({', '.join(wrote)})." + kept_open


@tool(
    "project_notes",
    "The full log of an ongoing project - everything tried and found so far. Use it "
    "before suggesting something, so you don't repeat what already failed.",
    {"project": {"type": "string", "description": "Its number or name."}},
    required=("project",),
    available=_projects_on,
    why=lambda: "projects are off (self.projects)",
)
def _project_notes(project):
    from mind import projects

    p = _find_project(project)

    if not _private() and not _own_work(p):
        return _NOT_HERE

    if not p:
        return f"No project matches '{project}'."

    log = projects.entries(p["id"])
    lines = [f"#{p['id']} {p['title']} [{p['status']}]" + (f" - goal: {p['goal']}" if p["goal"] else "")]
    lines += [f"{e['at'][:16].replace('T', ' ')}  {e['kind']}: {e['text']}" for e in log[-40:]]

    if p["next"] and not (log and log[-1]["kind"] == "next" and log[-1]["text"] == p["next"]):
        lines.append(f"next: {p['next']}")

    return "\n".join(lines) if log or p["next"] else lines[0] + "\n(nothing recorded yet)"


@tool(
    "update_plan",
    "Your checklist for a task with more than two steps. First write the steps (steps), short, in "
    "order; then do them one at a time and tick each off (done, its number) as soon as it's "
    "finished, before starting the next. Rewrite the steps if the plan turns out wrong. The user "
    "sees the plan. In a project's folder it's that project's plan.",
    {
        "steps": {"type": "array", "items": {"type": "string"},
                  "description": "The whole plan, one short step each. Replaces the plan there was."},
        "done": {"type": "array", "items": {"type": "integer"}, "description": "Numbers of steps now finished."},
        "undone": {"type": "array", "items": {"type": "integer"}, "description": "Numbers of steps that aren't, after all."},
        "project": {"type": "string", "description": "A project's number or name, when it isn't the one being worked in. Optional."},
    },
)
def _update_plan(steps=None, done=None, undone=None, project=""):
    from core import turnctx
    from mind import plan as plans

    turn = turnctx.current()
    p = None

    if str(project or "").strip():
        if not _projects_on():
            return "Projects are off (self.projects), so a plan can't go on one. Leave project out."
        p = _find_project(project)
        if not p:
            return f"No project matches '{project}'."
        if not _private() and not _own_work(p):
            return _NOT_HERE
    elif turn.workspace and turn.project_id is not None:
        from mind import projects

        p = projects.get(turn.project_id)              # a project's own work step
    elif not _private():
        return _NOT_HERE
    else:
        from mind import coding

        working = coding.current() or {}
        if len(working) == 1:
            from mind import projects

            p = projects.get(next(iter(working)))

    try:
        plan = plans.update(p["id"] if p else None, steps=steps, done=done, undone=undone)
    except plans.Bad as e:
        return f"Not changed: {e}."

    title = f"Plan for project #{p['id']}, {p['title']}" if p else "Plan"
    _show(plans.for_chat(plan, title))
    n, text = plans.next_step(plan)
    return (f"{title}: {plans.progress(plan)[0]}/{len(plan)} done. "
            + (f"Next: step {n}, {text}." if n else "Every step is done."))


@tool(
    "undo_changes",
    "Put a project's files back the way they were before the last chat turn changed them "
    "(each turn's first change in a project's folder saves them first). Use it when the user "
    "asks to undo or revert what you just did. Each call goes one turn further back.",
    {"project": {"type": "string", "description": "Its number or name."}},
    required=("project",),
    available=_projects_on,
    why=lambda: "projects are off (self.projects)",
)
def _undo_changes(project):
    if not _private():
        return _NOT_HERE

    from mind import coding

    p = _find_project(project)

    if not p:
        return f"No project matches '{project}'."

    if not p.get("workspace"):
        return f"Project #{p['id']} has no folder, so there's nothing to undo."

    said = coding.undo(p["workspace"])
    _show(f"Project #{p['id']}: {said}")
    return said


@tool(
    "work_on_project",
    "Have a project worked on in the background while the user is away: a set number "
    "of small steps, each one checked and saved with git, until its goal is met, it gets "
    "stuck or the steps run out. For work on files in one folder: code, a website, a game. "
    "Use it when the user asks for work to go on without them. stop true ends it.",
    {
        "project": {"type": "string", "description": "Its number or name."},
        "steps": {"type": "integer", "description": "How many steps it may take. Default: self.work_steps."},
        "folder": {"type": "string", "description": "The folder the work is in, under ~ (needed once)."},
        "check": {"type": "string", "description": "A command that exits 0 when the work still runs: "
                                                  "tests, a build, a syntax check. Strongly advised."},
        "role": {"type": "string", "description": "Optional: who to be while working on it, a line or two "
                                                 "('a game designer who cares how jumps feel')."},
        "stop": {"type": "boolean", "description": "true to stop the background work."},
    },
    required=("project",),
    available=_projects_on,
    why=lambda: "projects are off (self.projects)",
)
def _work_on_project(project, steps=None, folder="", check="", stop=False, role=""):
    if not _private():
        return _NOT_HERE

    from mind import projects, worker

    p = _find_project(project)

    if not p:
        names = ", ".join(f"#{x['id']} {x['title']}" for x in projects.projects()[:8]) or "none"
        return f"No project matches '{project}'. Projects: {names}."

    if str(stop).lower() in ("true", "1", "yes"):
        projects.set_work(p["id"], steps_left=0)
        _show(f"Project #{p['id']}: background work stopped.")
        return f"Background work on #{p['id']} stopped."

    bad = _work_setup(p["id"], folder, check, role)

    if bad:
        return f"Not started: {bad}."

    said = worker.begin(p["id"], steps)
    _show(said)
    return said


# ---------------------------------------------------------------------------
# Her notes on the game she's playing
# ---------------------------------------------------------------------------
def _game_project():
    """The project of the game turn in flight, or None outside one. Set
    only by assistant.respond_to_job for a game plugin, on its turn."""
    from core import turnctx

    return turnctx.current().project_id


@tool(
    "game_note",
    "Write in your notes on the game you're playing - they're shown to you every turn and "
    "kept between sessions. Note what you'd want to remember next time: the map (what's "
    "where, which way), puzzles and their answers, items and what they're for, what killed "
    "you, what failed, and your plan. Short and specific. Only works during a game turn.",
    {
        "found": {"type": "string", "description": "Something learned - a place, an item, a rule of the game."},
        "tried": {"type": "string", "description": "What you just tried and what happened."},
        "decided": {"type": "string", "description": "A decision or strategy."},
        "next": {"type": "string", "description": "Your plan from here, replacing the old one."},
    },
)
def _game_note(found="", tried="", decided="", next=""):
    pid = _game_project()

    if not pid:
        return "Only during a game turn."

    from mind import projects

    ck = projects.checker(pid)
    wrote, refused = [], []

    def ok(text):
        """The note as it's kept (stamped with where she is), or None when the game shows it's wrong."""
        text = str(text).strip()
        if ck:
            bad = ck["check"](text, True)
            if bad:
                refused.append(bad)
                return None
            return ck["stamp"](text)
        return text

    for kind, text in (("found", found), ("tried", tried), ("decided", decided)):
        if str(text or "").strip() and (text := ok(text)):
            projects.log(pid, kind, text)
            wrote.append(kind)

    if str(next or "").strip() and (next := ok(next)):
        projects.set_next(pid, next)
        wrote.append("plan")

    if refused:
        return ((f"Noted ({', '.join(wrote)}). " if wrote else "") + "Not saved - "
                + "; ".join(dict.fromkeys(refused)) + ". Go by the Ways out line, not a guess (a note about another place: name that place in it).")
    return f"Noted ({', '.join(wrote)})." if wrote else "Nothing to note - say what you found, tried or decided."
