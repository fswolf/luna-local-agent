"""What she remembers and learns: /facts, /thoughts, /memory, /reflect, /lessons, /skills,
/projects, /knowledge, /episodes.

Part of the commands package; see commands/__init__.py.
"""
import os
import sys
import threading

import config
from web import livefeed
from mind import longterm
from web import portrait_window
from mind import reflect
import ui

from . import ctx

# SQLite's INTEGER tops out here; a bigger id typed by hand was an
# OverflowError from inside the database call rather than "no such one".
_MAX_ID = 2 ** 63 - 1


def _id(word):
    """A typed id ("12" or "#12") as an int SQLite can take, or None."""
    word = word.lstrip("#")

    if not word.isdigit() or len(word) > 19 or int(word) > _MAX_ID:
        return None

    return int(word)


def _real(detail, lead="; "):
    """'; true from 2026-10 to 2026-11-14' and/or 'not sure', if there's either."""
    since, until, sure = detail or ("", "", True)
    notes = []
    if since or until:
        notes.append("true " + " ".join(x for x in (f"from {since}" if since else "",
                                                    f"to {until}" if until else "") if x))
    if not sure:
        notes.append("not sure")
    return lead + ", ".join(notes) if notes else ""


def _event_line(event):
    """One row of the audit log: "  11-24 09:12  #42 corrected by the agent's tools: <fact> (was: ...)"."""
    _id, at, action, fact_id, fact, detail, by = event
    what = f"#{fact_id} " if fact_id is not None else ""
    words = f": {fact}" if fact else (": (the words were forgotten)" if action != "unforgotten" else "")
    return f"  {at[5:16].replace('T', ' ')}  {what}{action} by {by}{words}" + (f"  ({detail})" if detail else "")


def handle(text):
    """True when text was one of these commands (and it ran)."""
    if text.startswith("/facts"):

        argument = text[6:].strip().lower()

        if not longterm.ready():
            ui.add_message("system", "Memory: agent/facts.db can't be opened - the log says why.")
            return True

        from mind import factstore

        active, retired = factstore.counts()

        if argument == "retired":
            listing = factstore.rows(retired=True, limit=30)
            real = factstore.row_details([r[0] for r in listing])
            shown = "\n".join(
                f"  ~ {fact}  (retired {when[:10]}{_real(real.get(i))})"
                for i, fact, _s, _c, when in listing
            ) or "  (none)"
            ui.add_message(
                "system",
                f"{retired} retired fact(s) - superseded, kept for "
                f"history:\n{shown}",
            )
            return True

        if argument == "log" or argument.startswith("log "):
            # the audit log: every change, newest first; "/facts log 42" is one fact's history
            what = argument[3:].strip().lstrip("#")
            fact_id = int(what) if what.isdigit() else None
            listing = factstore.events(limit=40, fact_id=fact_id)
            shown = "\n".join(_event_line(e) for e in reversed(listing)) or "  (nothing yet)"
            ui.add_message(
                "system",
                (f"Fact #{fact_id}, every change:" if fact_id is not None else
                 "The memory's last changes, oldest of these first (/facts log <number> for one fact's whole history):")
                + f"\n{shown}")
            return True

        if argument == "pinned" or argument.split(" ", 1)[0] in ("pin", "unpin"):
            verb, _, what = argument.partition(" ")
            if verb == "pinned" or not what.strip():
                listing = factstore.pinned_rows()
                shown = "\n".join(f"  #{i} {fact}" for i, fact in listing) or "  (none)"
                ui.add_message(
                    "system",
                    f"Pinned ({len(listing)} of {factstore.pinned_max()}): always in front of the model, and the "
                    f"overnight tidy-up never changes them.\n{shown}\n/facts pin <number> pins one "
                    "(the numbers are in /facts), /facts unpin <number> lets it go.")
                return True
            number = what.strip().lstrip("#")
            if not number.isdigit():
                ui.add_message("system", f"/facts {verb} <number> - the numbers are in /facts.")
                return True
            with factstore.acting("you"):
                result = factstore.pin_row(int(number), verb == "pin")
            fact = factstore.fact_text(int(number))
            ui.add_message("system", {
                "pinned": f"Pinned #{number}: {fact}",
                "unpinned": f"Unpinned #{number}: {fact}",
                "already": f"#{number} is already {'pinned' if verb == 'pin' else 'not pinned'}.",
                "full": f"{factstore.pinned_max()} are pinned already (long_term_memory.pinned_max): "
                        "/facts unpin one first. /facts pinned lists them.",
            }.get(result, f"No current fact #{number}. /facts lists them with their numbers."))
            return True

        if argument == "unsure":
            listing = [r for r in factstore.rows(limit=2000) if not factstore.is_sure(r[0])]
            shown = "\n".join(f"  ? {fact}" for _i, fact, _s, _c, _w in reversed(listing)) or "  (none)"
            ui.add_message(
                "system",
                f"{len(listing)} not sure - picked up once in passing. They're confirmed when they "
                f"come up again, when you say so, or on the memory page (/memory):\n{shown}",
            )
            return True

        limit = 500 if argument == "all" else 20
        listing = factstore.rows(retired=False, limit=limit)
        real = factstore.row_details([r[0] for r in listing])
        pins = {i for i, _f in factstore.pinned_rows()}
        shown = "\n".join(
            f"  #{i} {fact}" + (f"  [{subject}]" if subject else "") + ("  (pinned)" if i in pins else "")
            + _real(real.get(i), "  ")
            for i, fact, subject, _c, _w in reversed(listing)
        ) or "  (none yet)"
        more = (
            f"\n  ... /facts all shows the rest of the {active}."
            if argument != "all" and active > limit else ""
        )
        ui.add_message(
            "system",
            f"Memory: {active} active, {retired} retired"
            + (f", {factstore.forgotten_count()} forgotten for good" if factstore.forgotten_count() else "")
            + f". Newest {min(active, limit)}:\n{shown}{more}"
            "\n/facts retired shows what's been superseded, /facts unsure what isn't certain, "
            "/facts log every change and who made it, /facts pin <number> keeps one always in front of the model.",
        )
        return True

    if text == "/thoughts tools" or text.startswith("/thoughts tools "):
        ui.add_message("system", _offered(text[len("/thoughts tools"):].strip()))
        return True

    if text == "/thoughts asked" or text.startswith("/thoughts asked "):
        ui.add_message("system", _asked(text[len("/thoughts asked"):].strip()))
        return True

    if text in ("/thoughts", "/memory"):
        # Both pages live on the live monitor's server while she runs -
        # one port, no extra process. With the monitor off, the old
        # standalone servers still work.

        from mind import thoughtlog

        page = text[1:]
        if config.MONITOR_ENABLED:

            url = f"{livefeed.url()}/{page}/"

            portrait_window.quiet_open(url)
        else:
            import subprocess

            folder, file, port = (("thought-viewer", "viewer.py", 8791) if page == "thoughts"
                                  else ("memory-manager", "manager.py", 8790))
            url = f"http://127.0.0.1:{port}"
            subprocess.Popen([sys.executable, os.path.join(config.BASE_DIR, folder, file)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        ui.add_message("system", (f"{thoughtlog.summary()} - " if page == "thoughts" else "Memory editor: ")
                       + url)
        return True

    if text == "/reflect":

        def run():
            ui.set_status("Reflecting...")

            try:
                reflect.run_all(ctx.model, report=lambda line: ui.add_message("system", line))
            except Exception as e:
                ui.add_message("system", f"Reflection failed: {e}")
            finally:
                ui.set_status("Idle")

        ui.add_message("system", "Reflecting - session notes, then lessons, then "
                       "fact cleanup. A minute or two.")
        threading.Thread(target=run, daemon=True).start()
        return True

    if text == "/lessons" or text.startswith("/lessons "):
        from mind import notebook

        words = text.split()

        if len(words) == 3 and words[1] in ("forget", "restore") and words[2].isdigit():
            if _id(words[2]) is None:
                ui.add_message("system", f"No lesson {words[2]}.")
                return True

            ok = (notebook.retire_lesson if words[1] == "forget"
                  else notebook.restore_lesson)(_id(words[2]))
            done = "restored" if words[1] == "restore" else "hidden from the model"
            ui.add_message("system", f"Lesson {words[2]} {done}." if ok
                           else f"No lesson {words[2]} to {words[1]}.")
            return True

        retired = len(words) > 1 and words[1] == "retired"
        rows = notebook.lessons(retired=retired)

        if not rows:
            ui.add_message("system", "No retired lessons." if retired else
                           "No lessons yet - they come from the dream pass "
                           "(/reflect, or on its own once a day while nobody's talking).")
            return True

        ui.add_message("system", "\n".join(
            [f"{'Retired' if retired else 'Lessons'} ({len(rows)}):"]
            + [f"{l['id']:>3}. {l['text']}"
               + (f"  [from #{', #'.join(map(str, l['from']))}]" if l["from"]
                  else "  [its own note]" if l.get("origin") == "self" else "")
               + (f"  ×{l['hits']}" if l["hits"] else "") for l in rows]
            + ["/lessons forget <n> hides one; /lessons retired lists hidden ones."]))
        return True

    if text == "/skills" or text.startswith("/skills "):
        from mind import skills

        words = text.split()

        if len(words) == 3 and words[1] in ("forget", "restore", "show") and words[2].isdigit():
            n = _id(words[2])

            if n is None:
                ui.add_message("system", f"No recipe {words[2]}.")
                return True

            if words[1] == "show":
                found = skills.get(n)
                ui.add_message("system", skills.render(found) + (
                    f"\n  tools: {', '.join(found['tools'])}" if found and found["tools"] else "")
                    + (f"\n  used {found['uses']}x" if found and found["uses"] else "")
                    if found else f"No recipe {n}.")
                return True

            ok = (skills.retire if words[1] == "forget" else skills.restore)(n)
            done = "restored" if words[1] == "restore" else "hidden from the model"
            ui.add_message("system", f"Recipe {n} {done}." if ok else f"No recipe {n} to {words[1]}.")
            return True

        retired = len(words) > 1 and words[1] == "retired"
        rows = skills.skills(retired=retired)

        if not rows:
            ui.add_message("system", "No retired recipes." if retired else
                           "No recipes yet - one is saved with save_skill after a multi-step "
                           "job goes right, or when you ask for how it was done to be remembered.")
            return True

        ui.add_message("system", "\n".join(
            [f"{'Retired recipes' if retired else 'Recipes'} ({len(rows)}):"]
            + [f"{s['id']:>3}. {s['name']}  - when: {s['when']}  ({len(s['steps'])} steps"
               + (f", used {s['uses']}x" if s["uses"] else "") + ")" for s in rows]
            + ["/skills show <n> prints one; /skills forget <n> hides it; /skills retired lists hidden ones."]))
        return True

    if text == "/projects" or text.startswith("/projects "):
        from mind import projects

        words = text.split()
        verbs = ("show", "changes", "done", "pause", "resume", "drop", "restore", "unplan")

        # a note of hers that's wrong ("the lab is upstairs"): kept, marked, never shown to her again
        if len(words) == 3 and words[1] == "wrong" and words[2].lstrip("#").isdigit():
            ok = projects.mark_wrong(int(words[2].lstrip("#")))
            ui.add_message("system", f"Note {words[2]} marked wrong - the model won't see it again "
                           f"(/projects right {words[2]} undoes it)." if ok else f"No note {words[2]}.")
            return True

        if len(words) == 3 and words[1] == "right" and words[2].lstrip("#").isdigit():
            ok = projects.right(int(words[2].lstrip("#")))
            ui.add_message("system", f"Note {words[2]} is back in the log." if ok
                           else f"No note {words[2]} marked wrong.")
            return True

        # the bugs its steps fixed, as training examples (training/fixes.py)
        if len(words) >= 2 and words[1] == "collect":
            _collect(words[2:])
            return True

        # background work on a project's folder (mind/worker.py)
        if len(words) >= 2 and words[1] in ("work", "stop", "folder", "check", "role", "undo", "allow", "disallow", "keep", "play"):
            _project_work(text, words)
            return True

        if len(words) == 3 and words[1] in verbs and words[2].lstrip("#").isdigit():
            n = _id(words[2])
            p = projects.get(n) if n is not None else None

            if not p:
                ui.add_message("system", f"No project {words[2]}.")
                return True

            if words[1] == "show":
                from training import fixes

                log = projects.entries(n)
                found = fixes.summary(p, projects.steps(n, fixes.STEPS))
                ui.add_message("system", "\n".join(
                    [projects.render(p, recent=0)]
                    + ([f"   role while working on it: {p['role']}"] if p["role"] else [])
                    + [f"  [{e['id']}] {e['at'][:16].replace('T', ' ')}  {e['kind']}: {e['text']}" for e in log[-30:]]
                    + ([] if log else ["  (nothing recorded yet)"])
                    + ([f"  {found['new']} fix{'es' if found['new'] != 1 else ''} not collected as training "
                        f"examples yet: /projects collect {n}"] if found["new"] else [])
                    + (["  /projects wrong <note> hides a wrong note from the model; /projects unplan "
                        f"{n} clears the plan; the memory page's Projects tab edits it."] if log or p["next"] else [])))
                return True

            if words[1] == "changes":
                ui.add_message("system", _changes(p, projects.steps(n, 100)))
                return True

            if words[1] == "unplan":
                projects.set_next(n, "")
                ok, done = True, "has no plan now - a new one is made on the next turn"
            elif words[1] == "drop":
                ok, done = projects.retire(n), "dropped (/projects restore brings it back)"
            elif words[1] == "restore":
                ok, done = projects.restore(n), "restored"
            else:
                status = {"done": "done", "pause": "paused", "resume": "active"}[words[1]]
                ok, done = projects.set_status(n, status), f"marked {status}"

            ui.add_message("system", f"Project {n} {done}." if ok else f"Project {n} unchanged.")
            return True

        if len(words) > 1 and words[1] == "dropped":
            rows = projects.projects(retired=True)
        else:
            rows = projects.projects()

        if not rows:
            ui.add_message("system", "No projects yet - one is started with start_project when "
                           "you begin something that spans sessions, or ask for one to be tracked.")
            return True

        order = {"active": 0, "paused": 1, "done": 2}
        rows.sort(key=lambda p: p["updated"], reverse=True)       # newest first...
        rows.sort(key=lambda p: order.get(p["status"], 3))         # ...within active, paused, done
        ui.add_message("system", "\n".join(
            [f"Projects ({len(rows)}):"]
            + [f"{p['id']:>3}. [{p['status']}] {p['title']}"
               + (f"  (working: {p['steps_left']} step{'s' if p['steps_left'] != 1 else ''} left)" if p["steps_left"] and p["status"] == "active" else "")
               + (f"  - next: {p['next']}" if p["next"] and p["status"] != "done" else "") for p in rows]
            + ["/projects show <n> for the log; done|pause|resume|drop|unplan <n> to steer; "
               "wrong <note> hides a wrong note (right <note> undoes it); "
               "folder|check|work|stop <n> for work in the background; "
               "collect <n> turns its fixes into training examples. The Projects page "
               "(Tab, pages) does all of this with buttons."]))
        return True

    if text == "/knowledge" or text.startswith("/knowledge "):
        from mind import knowledge

        rest = text[len("/knowledge"):].strip()
        word, _, arg = rest.partition(" ")
        word, arg = word.lower(), arg.strip()

        if word in ("reindex", "rescan", "refresh"):
            knowledge.reindex()
            ui.add_message("system", "Knowledge: looking through the folders again - /knowledge shows progress.")
        elif word == "add" and arg:
            path = knowledge.resolve(arg)

            if not os.path.isdir(path):
                ui.add_message("system", f"Knowledge: {arg} isn't a folder.")
            else:
                knowledge.set_folders(knowledge.folders() + [path])
                ui.add_message("system", f"Knowledge: added {path}, indexing it now.")
        elif word == "remove" and arg:
            path = knowledge.resolve(arg)
            knowledge.set_folders([f for f in knowledge.folders() if f != path])
            ui.add_message("system", f"Knowledge: {path} removed; its passages go on the next scan.")
        elif word == "search" and arg:
            found, how = knowledge.search(arg, 5)
            ui.add_message("system", "\n".join(
                [f"Knowledge search ({how}):"] + [f"  {s:.2f}  {knowledge._where(i)}" for s, i in found]
                if found else ["Knowledge: nothing matches."]))
        else:
            ui.add_message("system", knowledge.status())
        return True

    if text == "/pages" or text.startswith("/pages "):
        from mind import pages

        word = text[len("/pages"):].strip()
        if word.lower() == "rebuild":
            n = pages.rebuild_all()
            ui.add_message("system", f"{n} page(s) will be rewritten on the next idle pass (or /reflect now).")
        elif word.lower().startswith("forget "):
            gone = pages.forget(word[7:].strip())
            ui.add_message("system", f"Page on {gone} dropped." if gone else "No page by that name.")
        elif word:
            page = pages.get(word)
            ui.add_message("system", f"{word}: {page['text']}\n(from {page['facts']} facts, {page['updated'][:16].replace('T', ' ')})"
                           if page else f"No page on {word}. /pages lists them.")
        else:
            have = pages.pages()
            waiting = sorted(set(pages.subjects()) - set(have))
            lines = [f"{s} ({p['facts']} facts, {p['updated'][5:10]}): {p['text'][:110]}{'...' if len(p['text']) > 110 else ''}"
                     for s, p in have.items()] or ["No pages yet."]
            if waiting:
                lines.append("Waiting for the next idle pass: " + ", ".join(waiting))
            lines.append("A subject gets a page once 3 of your facts are about it. /pages <subject> reads one; "
                         "/pages rebuild, /pages forget <subject>.")
            ui.add_message("system", "\n".join(lines))
        return True

    if text == "/profile" or text.startswith("/profile "):
        from mind import profiles

        word = text[len("/profile"):].strip()
        if word.lower() == "rebuild":
            n = profiles.rebuild_all()
            ui.add_message("system", f"{n} profile(s) will be rewritten on the next idle pass (or /reflect now).")
        elif word.lower().startswith("forget "):
            gone = profiles.forget(word[7:].strip())
            ui.add_message("system", f"Profile of {gone} dropped." if gone else "No profile by that name.")
        elif word:
            found = profiles.get(word)
            ui.add_message("system", f"{found['text']}\n(from {found['facts']} facts, {found['updated'][:16].replace('T', ' ')})"
                           if found else f"No profile of {word}. /profile lists them.")
        else:
            have = profiles.profiles()
            waiting = [profiles.label(p) for p in profiles.material() if p not in have]
            lines = [f"{profiles.label(p)} ({c['facts']} facts, {c['updated'][5:10]}): {c['text'][:110]}{'...' if len(c['text']) > 110 else ''}"
                     for p, c in have.items()] or ["No profiles yet."]
            if waiting:
                lines.append("Waiting for the next idle pass: " + ", ".join(waiting))
            if not profiles.enabled():
                lines.append("Profiles are off (self.profiles).")
            lines.append("A profile is a few sentences the model writes from someone's facts (3 or more), and it's in the "
                         "prompt whenever they're the one talking. /profile <name> (or me) reads one; /profile rebuild, "
                         "/profile forget <name>.")
            ui.add_message("system", "\n".join(lines))
        return True

    if text == "/conclusions" or text.startswith("/conclusions "):
        ui.add_message("system", _conclusions(text[len("/conclusions"):].strip()))
        return True

    if text == "/episodes" or text.startswith("/episodes "):
        from mind import notebook

        words = text.split()

        if len(words) == 3 and words[1] == "forget" and words[2].isdigit():
            ok = _id(words[2]) is not None and notebook.delete_episode(_id(words[2]))
            ui.add_message("system", f"Episode {words[2]} forgotten." if ok
                           else f"No episode {words[2]}.")
            return True

        rows = notebook.episodes(8)
        felt = notebook.game_feelings()

        if not rows and not felt:
            ui.add_message("system", "No session notes yet - a conversation is "
                           f"written up after {config.SELF_IDLE_MINUTES} quiet "
                           "minutes, or at the next startup.")
            return True

        games = notebook.play_episodes()
        head = ("How the games went down:\n" + "\n".join(
            f"  {f['title']}: {f['feeling']}" for f in felt.values()) + "\n\n") if felt else ""
        ui.add_message("system", head + "\n\n".join(
            f"{e['id']}. {e['started'][:16].replace('T', ' ')} "
            f"({games[e['id']] + ', ' if e['id'] in games else ''}{e['turns']} "
            f"{'turns' if e['id'] in games else 'lines'})\n{e['summary']}"
            for e in rows) + "\n\n/episodes forget <n> deletes one; /memory edits it all.")
        return True

    return False


def _conclusions(word):
    """/conclusions [name|me | why <n> | wrong <n> | restore <n>]"""
    from mind import conclusions

    verb, _, rest = word.partition(" ")
    verb = verb.lower()
    if verb in ("why", "wrong", "restore"):
        if not rest.strip().lstrip("#").isdigit():
            return f"/conclusions {verb} <number> - the numbers are in /conclusions <name>."
        cid = int(rest.strip().lstrip("#"))
        found = conclusions.get(cid)
        if not found:
            return f"No conclusion #{cid}."
        if verb == "wrong":
            return (f"Set aside: {found['text']}\n(it won't be concluded again; /conclusions restore {cid} undoes it)"
                    if conclusions.mark_wrong(cid) else f"#{cid} is already marked wrong.")
        if verb == "restore":
            return f"Back: {found['text']}" if conclusions.restore(cid) else f"#{cid} wasn't set aside."
        lines = [f"#{cid} ({found['kind']}, {found['created'][:10]}): {found['text']}"]
        if found["retired"]:
            lines.append(f"  set aside {found['retired'][:10]}: {found['why']}")
        behind = conclusions.sources_text(cid, reflect._transcript())
        for at, said, answered in behind:
            lines.append(f"  {at[:16].replace('T', ' ')}  {conclusions.label(found['person'])}: {conclusions._short(said, 160)}")
            lines.append(f"  {' ' * 16}  {config.AGENT_NAME}: {conclusions._short(answered, 120)}")
        if len(behind) < len(found["sources"]):
            lines.append(f"  ({len(found['sources']) - len(behind)} of the exchanges it came from aren't in the "
                         "transcript any more)")
        return "\n".join(lines)
    if word:
        person = conclusions.find_person(word)
        if person is None:
            return f"No conclusions about {word}. /conclusions lists who there are some for."
        if not conclusions.rows(person, limit=1) and not conclusions.rows(person, retired=True, limit=1):
            return f"No conclusions about {conclusions.label(person)} yet."
        lines = [f"#{r['id']} {'said    ' if r['kind'] == 'said' else 'inferred'} {r['created'][5:10]}  {r['text']}"
                 + (f"  (from {len(r['sources'])}, seen again {r['backed'][5:10]})" if r["backed"] else "")
                 + (f"  (offered {r['offers']}x, last {r['asked'][5:10]})" if r.get("asked") else "")
                 for r in conclusions.rows(person)]
        old = conclusions.rows(person, retired=True, limit=10)
        if old:
            lines.append("Set aside:")
            lines += [f"#{r['id']} {r['text']}  ({r['why']})" for r in old]
        lines.append("/conclusions why <n> shows the conversation it came from; wrong <n> sets one aside.")
        return "\n".join(lines)
    have = conclusions.counts()
    lines = [f"{conclusions.label(p)}: {n} - newest: {conclusions.rows(p, limit=1)[0]['text']}"
             for p, n in have.items()] or ["No conclusions yet."]
    if not conclusions.enabled():
        lines.append("Conclusions are off (self.conclusions).")
    lines.append("While nobody's talking the model reads back its conversations, one person at a time, and notes what it "
                 "concludes about them: said (you told it) or inferred (its own read). /conclusions <name> (or me) "
                 "lists them; why <n>, wrong <n>, restore <n>.")
    return "\n".join(lines)


def _offered(back):
    """/thoughts tools [n]: the tools the last turn, or the one n back, could call."""
    from mind import thoughtlog

    if back and not (back.isdigit() and int(back)):
        return "/thoughts tools is the last turn, /thoughts tools 2 the one before it, and so on."
    turn = next(iter(thoughtlog.rows(limit=1, offset=int(back or 1) - 1)), None)
    if not turn:
        return "No turn that far back."
    said = " ".join(turn["user_text"].split())
    head = f"{turn['timestamp'][:19].replace('T', ' ')}  {said[:90]}{'...' if len(said) > 90 else ''}"
    got = thoughtlog.offered(turn["id"])
    if not got:
        return f"{head}\n  Its tools weren't kept (only the newest {thoughtlog.REQUESTS_KEPT} turns' are)."
    mark = lambda n: n + ("*" if n in got["called"] else "") + (" (added partway)" if n in got["later"] else "")
    lines = [head, f"  could call {got['n']} tools, called {', '.join(got['called']) or 'none'}"]
    for what, groups in (("added this turn", got["added"]), ("always there", got["always"])):
        if groups:
            lines += [f"  {what}:"] + [f"    {g + ': ' if g else ''}{', '.join(map(mark, names))}" for g, names in groups]
    if got["held"]:
        lines.append(f"  kept back: {', '.join(got['held'])}")
    return "\n".join(lines)


def _asked(back):
    """/thoughts asked [n]: what the last turn that asked a bigger model asked, or the one n
    of those back, with the whole answer."""
    from mind import thoughtlog

    if back and not (back.isdigit() and int(back)):
        return "/thoughts asked is the last turn that asked a bigger model, /thoughts asked 2 the one before it, and so on."
    skip = int(back or 1) - 1
    for turn in thoughtlog.rows(limit=100_000, kind="tools"):
        if "ask_bigger_model" not in turn["tools"]:
            continue
        if skip:
            skip -= 1
            continue
        said = " ".join(turn["user_text"].split())
        lines = [f"{turn['timestamp'][:19].replace('T', ' ')}  {said[:90]}{'...' if len(said) > 90 else ''}"]
        for a in thoughtlog.asked(turn["id"]):
            lines += ["", f"To {a['label']} ({a.get('model', '?')}, {a.get('seconds', 0)}s)", f"Why: {a.get('why') or '(no reason given)'}",
                      f"Question: {a.get('question', '')}",
                      *([f"Sent along: the last {a['carried']} asked before it, and the answers"] if a.get("carried") else []), *([f"Code sent:\n{a['code']}"] if a.get("code") else []),
                      f"{'Answer' if a.get('ok') else 'Failed'}:\n{a.get('answer', '')}"]
        return "\n".join(lines if len(lines) > 1 else lines + ["  The question wasn't logged for this turn."])
    return "No turn that far back asked a bigger model." if back else "No turn has asked a bigger model yet."


def _collect(words):
    """/projects collect [<n> | stop]: the bugs a project's steps fixed, as training examples
    (training/fixes.py). Without a number: how far it is, and which projects have some."""
    from mind import projects
    from training import fixes

    say = lambda line: ui.add_message("system", line)

    if words and words[0] == "stop":
        ok, said = fixes.stop()
        say(f"{said[0].upper()}{said[1:]}.")
        return

    if words:
        n = _id(words[0]) if words[0].lstrip("#").isdigit() else None
        p = projects.get(n) if n is not None else None
        if not p:
            say(f"No project {words[0]}. /projects collect <n>, or /projects collect stop.")
            return

        def done(line, added):
            say(f"Project {n}: {line}" + (" /examples next goes through them." if added else ""))

        ok, said = fixes.start(n, done)
        say(f"Project {n}: {said}. It says here when it's done; /projects collect shows how far it is, "
            "/projects collect stop ends it." if ok else f"Project {n}: not started, {said}.")
        return

    at, line = fixes.running()
    lines = []
    for p in projects.projects():
        found = fixes.summary(p, projects.steps(p["id"], fixes.STEPS))
        if found["all"]:
            lines.append(f"{p['id']:>3}. {p['title']}: {found['new']} not collected yet, of {found['all']} "
                         f"fix{'es' if found['all'] != 1 else ''}")
            if found["line"] and not found["running"]:
                lines.append(f"      last time: {found['line']}")
    if not lines:
        say("Nothing to collect yet: no project has a step that turned a failing check into a passing one.")
        return
    say("\n".join(([f"Collecting from project {at}: {line}."] if at is not None else [])
                  + ["Fixes to collect as training examples:"] + lines
                  + ["/projects collect <n> starts it, /projects collect stop ends it. What it finds waits for you: /examples next."]))


def _changes(p, steps):
    """/projects changes <n>: its work steps, newest first."""
    if not steps:
        return f"Project {p['id']} ({p['title']}) has no work steps yet."
    lines = [f"Project {p['id']} ({p['title']}): its last {len(steps)} work steps, newest first"]
    for s in steps:
        head = f"  step {s['n']}  {s['at'][:16].replace('T', ' ')}  {s['outcome']}"
        if s["commit"]:
            head += f"  {s['commit'][:7]}"
        if s["files"]:
            head += f"  +{s['added']} -{s['removed']} in {len(s['files'])} file{'s' if len(s['files']) != 1 else ''}"
        if s["check_ok"] is not None:
            head += "  check " + ("passed" if s["check_ok"] else "failed")
        lines.append(head)
        if s["said"]:
            lines.append(f"      {s['said']}")
        if s["error"]:
            lines.append(f"      stopped with an error: {s['error']}")
        if s["check_ok"] == 0 and s["check_line"]:
            lines.append(f"      check: {s['check_line']}")
        if s["review"]:
            lines.append(f"      review: {s['review']}")
        for a in s.get("asks") or []:
            answer = " ".join(str(a.get("answer", "")).split())
            lines += [f"      asked {a.get('provider', '?')} ({a.get('model', '?')}): {a.get('question', '')}",
                      f"        why: {a.get('why') or '(no reason given)'}",
                      f"        answer: {answer[:300] + ('...' if len(answer) > 300 else '')}"]
        for path, add, rem in s["files"][:12]:
            lines.append(f"      {'bin' if add is None else '+' + str(add)} {'' if rem is None else '-' + str(rem)}  {path}")
        if len(s["files"]) > 12:
            lines.append(f"      ... and {len(s['files']) - 12} more")
    return "\n".join(lines)


_WORK_HELP = ("/projects folder <n> <path> gives a project a folder to work in; "
              "/projects check <n> <command> the command that says it still works (tests, a build); "
              "/projects role <n> <who> who to be while working on it ('a careful game designer'); "
              "/projects work <n> [steps] has it worked on while you're away; "
              "/projects stop <n> (or just /projects stop) ends that; "
              "/projects undo <n> puts its files back as they were before the last chat turn changed them; "
              "/projects allow <n> [writes | <command> | <command> *] lets the chat do that there without asking, "
              "/projects disallow <n> [writes | <command> | all] takes it back; "
              "/projects keep <n> [off] keeps it open: the agent's done finishes a piece of work, not the project; "
              "/projects play <n> [off] makes it free play: the agent's own time in that folder, with plans of its own and no goal or review; "
              "/projects changes <n> lists its work steps: what each changed, its commit, the check.")


def _project_work(text, words):
    """/projects work|stop|folder|check|role."""
    from mind import projects, worker, workspace

    if words[1] == "stop" and len(words) == 2:
        n = len(projects.working())
        worker.stop_all()
        ui.add_message("system", f"Background work stopped ({n} project{'s' if n != 1 else ''}).")
        return

    if len(words) < 3 or not words[2].lstrip("#").isdigit():
        ui.add_message("system", _WORK_HELP)
        return

    n = _id(words[2])
    p = projects.get(n) if n is not None else None

    if not p or p["retired"]:
        ui.add_message("system", f"No project {words[2]}.")
        return

    rest = text.split(None, 3)[3].strip() if len(words) > 3 else ""

    if words[1] == "work":
        ui.add_message("system", worker.begin(n, rest or None))
    elif words[1] in ("allow", "disallow"):
        from mind import allow

        if not p["workspace"]:
            ui.add_message("system", f"Project {n} has no folder: /projects folder {n} <path> first.")
            return
        now = allow.rules(p)
        try:
            if not rest:
                pass
            elif rest.lower() == "writes":
                now = allow.save(n, writes=words[1] == "allow")
            elif words[1] == "disallow" and rest.lower() == "all":
                now = allow.save(n, writes=False, commands=[])
            elif words[1] == "allow":
                now = allow.save(n, commands=now["commands"] + [rest])
            else:
                rule = " ".join(rest.split())
                if rule not in now["commands"]:
                    ui.add_message("system", f"Project {n} has no rule {rule!r}. It allows: {allow.describe(p)}.")
                    return
                now = allow.save(n, commands=[c for c in now["commands"] if c != rule])
        except ValueError as e:
            ui.add_message("system", f"Not changed: {e}.")
            return
        ui.add_message("system", f"Project {n} lets the chat do this without asking: "
                       f"{allow.describe(projects.get(n))}.")
    elif words[1] == "keep":
        on = rest.lower() not in ("off", "no", "false")
        projects.set_work(n, ongoing=int(on))
        ui.add_message("system", f"Project {n} is kept open: when the agent says it's done, that piece of work is "
                       f"finished and the project stays active. /projects done {n} finishes it." if on
                       else f"Project {n} isn't kept open any more: the agent's done finishes it.")
    elif words[1] == "play":
        on = rest.lower() not in ("off", "no", "false")
        if on and not p["workspace"]:
            ui.add_message("system", f"Project {n} has no folder: /projects folder {n} <path> first.")
            return
        projects.set_play(n, on)
        ui.add_message("system", f"Project {n} is free play: the agent does what it likes in its folder and makes its own "
                       f"plans, with no goal or review. The plan and next step it had are put aside. /projects play {n} off "
                       "ends it and brings them back." if on
                       else f"Project {n} is a normal project again, with the goal, plan and next step it had.")
    elif words[1] == "undo":
        from mind import coding

        ui.add_message("system", f"Project {n}: " + (coding.undo(p["workspace"]) if p["workspace"]
                                                    else "it has no folder, so there's nothing to undo."))
    elif words[1] == "stop":
        projects.set_work(n, steps_left=0)
        ui.add_message("system", f"Project {n}: background work stopped.")
    elif words[1] == "folder":
        if not rest:
            ui.add_message("system", f"Project {n}'s folder: {p['workspace'] or '(none)'}.")
            return
        try:
            folder = workspace.make(rest)
        except (workspace.Refused, OSError) as e:
            ui.add_message("system", f"Not set: {e}.")
            return
        projects.set_work(n, workspace=folder, branch="", check_ok=None)
        ui.add_message("system", f"Project {n} works in {folder}.")
    elif words[1] == "role":
        if not rest:
            ui.add_message("system", f"Project {n}'s role: {p['role'] or '(none)'}. "
                           f"/projects role {n} off removes it.")
            return
        projects.set_work(n, role="" if rest.lower() == "off" else rest)
        ui.add_message("system", f"Project {n}'s role: {projects.get(n)['role'] or 'none'}.")
    else:
        if not rest:
            ui.add_message("system", f"Project {n}'s check: {p['check_cmd'] or '(none)'}. "
                           f"/projects check {n} off removes it.")
            return
        projects.set_work(n, check_cmd="" if rest.lower() == "off" else rest, check_ok=None, last_check="")
        ui.add_message("system", f"Project {n}'s check: {'none' if rest.lower() == 'off' else rest}.")
