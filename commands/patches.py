"""Her patches: /good, /fix, /unrate, /examples for the examples, /patches for the trained ones (docs/patches.md),
/eval for scoring a model against your own history (docs/eval.md).

Slash commands never reach her history, transcript or notes, so keeping
or correcting a reply here teaches a future patch without her hearing
about it.

Part of the commands package; see commands/__init__.py.
"""
import os

import ui

_shown = {"id": None}        # the example /examples next or show put up last: approve, bad and drop mean it


def _short(text, n=70):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + "…"


def handle(text):
    """True when text was one of these commands (and it ran)."""
    if text == "/good" or text.startswith("/good "):
        from training import dataset

        try:
            ex = dataset.keep("good")
        except ValueError as e:
            ui.add_message("system", f"Not kept: {e}.")
            return True
        n = dataset.counts()["habit"]["approved"]
        ui.add_message("system", f"Kept the last reply as a good example ({n} so far): {_short(ex['reply'])}")
        return True

    if text == "/fix" or text.startswith("/fix "):
        from training import dataset

        better = text[len("/fix"):].strip()
        if not better:
            ui.add_message("system", "/fix <the reply it should have been> - saves your version "
                           "of the last reply as an example. The model isn't shown it.")
            return True
        try:
            ex = dataset.keep("fix", reply=better)
        except ValueError as e:
            ui.add_message("system", f"Not kept: {e}.")
            return True
        n = dataset.counts()["habit"]["approved"]
        ui.add_message("system", f"Kept your version as an example ({n} so far)"
                       + ("" if ex["original"] else " - it was the same as the reply, so kept as good") + ".")
        return True

    if text == "/unrate":
        from training import dataset

        try:
            was = dataset.unrate()
        except ValueError as e:
            ui.add_message("system", f"Nothing taken back: {e}.")
            return True
        ui.add_message("system", "Taken back: the last reply isn't " + {
            "up": "kept as a good example", "fix": "kept with your version", "down": "kept as a bad one"}[was]
            + " any more.")
        return True

    if text == "/examples" or text.startswith("/examples "):
        from training import dataset

        if text[len("/examples"):].strip():
            _examples(text[len("/examples"):].strip())
            return True

        c = dataset.counts()
        lines = ["Examples for the patches (agent/dataset/, never committed):"]
        for kind, n in c.items():
            lines.append(f"  {kind:8} {n['approved']} approved, {n['bad']} bad (not to give), "
                         f"{n['waiting']} waiting, {n['dropped']} dropped")
        lines.append("/good keeps the last reply, /fix <better> keeps your version, /unrate takes it back. "
                     "A first patch wants 300 to 500.")
        lines.append(_EXAMPLES_HELP)
        try:
            from web import dataset_web

            lines.append(f"Or in the browser: {dataset_web.url()}")
        except Exception:
            pass
        ui.add_message("system", "\n".join(lines))
        return True

    if text == "/patches" or text.startswith("/patches "):
        from training import patches

        words = text.split()[1:]
        if len(words) == 2:
            try:
                p = patches.set_scale(words[0], words[1])
            except ValueError as e:
                ui.add_message("system", f"Not changed: {e}.")
                return True
            ui.add_message("system", f"{_short(p['path'].rsplit('/', 1)[-1], 60)} at {p['scale']:g} "
                           "(until llama-server restarts; 0 = off, 1 = full).")
            return True
        if words:
            ui.add_message("system", "/patches  or  /patches <name or id> <strength 0-1>")
            return True
        model, found, live = patches.current_model(), patches.local(), patches.loaded()
        # Her model server can be another machine (a server, a VM with the card):
        # then the patch files are there, not here, and only what it reports
        # loaded can be shown. The strength still changes from here.
        here = {p["name"] for p in found}
        away = [r for r in live or [] if os.path.basename(r["path"])[:-5] not in here]
        where = model or ("the model server" if away else "not started by server/llama/start.sh yet")
        lines = [f"Patches (server/llama/patches/) - model: {where}"]
        if not found and not away:
            lines.append("  none trained yet: training/train.sh gesture|habit|style|corpus (docs/training.md)")
        for p in found:
            on = next((r for r in live or [] if r["path"].endswith(p["name"] + ".gguf")), None)
            state = (f"loaded, id {on['id']}, strength {on['scale']:g}" if on else
                     "fits, not loaded (restart server/llama/start.sh)" if p["fits"] else f"left out: made for {p['for'] or 'unknown'}")
            size = (f"{p['tokens']:,} tokens" if p["kind"] == "corpus" and p.get("tokens")
                    else f"{p['examples'] or '?'} examples")
            lines.append(f"  {p['name']}  [{p['kind']}, {size}]  {state}")
        for r in away:
            lines.append(f"  {os.path.basename(r['path'])[:-5]}  loaded on the model server, id {r['id']}, "
                         f"strength {r['scale']:g}")
        if live is None:
            lines.append("  (llama-server isn't answering, so what's loaded is unknown)")
        ui.add_message("system", "\n".join(lines))
        return True

    if text == "/eval" or text.startswith("/eval "):
        _eval(text[len("/eval"):].strip())
        return True

    return False


_EXAMPLES_HELP = ("/examples next shows the oldest one waiting, then /examples approve, bad or drop is about that one. "
                  "/examples list [waiting|approved|bad|dropped|all] [habit|gesture]; show|prompt <id>; "
                  "approve|bad|drop|delete <id> [<id> ...]; edit <id> <the reply it should be>; "
                  "kind <id> habit|gesture. The start of an id is enough.")
_LISTED = 40


def _examples(rest):
    """/examples and its subcommands: what the Examples page does (web/dataset_web.py), typed."""
    from training import dataset

    say = lambda line: ui.add_message("system", line)
    word, _, arg = rest.partition(" ")
    word, arg = word.lower(), arg.strip()
    rows = dataset.examples()                          # oldest first

    def one(start):
        """The example whose id starts so, or None (said)."""
        found = [r for r in rows if str(r.get("id")).startswith(start.lower().lstrip("#"))] if start.strip("#") else []
        if len(found) == 1:
            return found[0]
        say(f"No example {start}." if not found else f"{len(found)} examples start with {start}: type more of the id.")
        return None

    if word == "next":
        waiting = [r for r in rows if dataset.state(r) == "waiting"]
        if not waiting:
            say("No examples are waiting.")
            return
        _shown["id"] = waiting[0]["id"]
        say(_example(waiting[0]) + f"\n\n{len(waiting)} waiting. /examples approve, bad or drop is about this one; "
            "/examples edit " + waiting[0]["id"][:6] + " <reply> changes its answer first.")
    elif word == "list":
        asked = arg.lower().split()
        states = [w for w in asked if w in ("waiting", "approved", "bad", "dropped")]
        kinds = [w for w in asked if w in dataset.KINDS]
        if len(states) + len(kinds) + ("all" in asked) != len(asked):
            say(_EXAMPLES_HELP)
            return
        if not states and "all" not in asked:
            states = ["waiting"]
        found = [r for r in reversed(rows) if (not states or dataset.state(r) in states) and (not kinds or r.get("kind") in kinds)]
        say("\n".join([f"Examples, {' '.join(states + kinds) or 'all'} ({len(found)}), newest first:"]
                      + [f"  {r['id'][:6]}  {dataset.state(r):8}  {r.get('kind')}, {r.get('source')}  {_short(r.get('reply') or '', 80)}"
                         for r in found[:_LISTED]]
                      + ([f"  ... and {len(found) - _LISTED} more"] if len(found) > _LISTED else [])))
    elif word in ("show", "prompt"):
        row = one(arg) if arg else next((r for r in rows if r["id"] == _shown["id"]), None)
        if row:
            _shown["id"] = row["id"]
            say(_example(row, prompt=word == "prompt"))
        elif not arg:
            say(f"/examples {word} <id>")
    elif word in ("approve", "bad", "drop", "delete"):
        starts = arg.split()
        if not starts and (word == "delete" or not _shown["id"]):      # for good: only one you named
            say(f"/examples {word} <id>" + ("" if word == "delete" else ", or /examples next first."))
            return
        do = {"approve": dataset.approve, "bad": dataset.mark_bad, "drop": dataset.drop, "delete": dataset.remove}[word]
        said = {"approve": "approved", "bad": "marked bad (a reply not to give)", "drop": "dropped (kept, never trained on)",
                "delete": "deleted for good"}[word]
        chosen = [one(s) for s in starts] if starts else [r for r in rows if r["id"] == _shown["id"]]
        done = [r["id"][:6] for r in chosen if r and do(r["id"])]
        if any(r and r["id"] == _shown["id"] for r in chosen):
            _shown["id"] = None                        # a second /examples approve isn't about it any more
        if done:
            left = sum(dataset.state(r) == "waiting" for r in dataset.examples())
            say(f"{', '.join(done)} {said}. {left} waiting" + (": /examples next." if left else "."))
        elif not starts:
            say("That example is gone.")
    elif word == "edit":
        start, _, reply = arg.partition(" ")
        if not reply.strip():
            say("/examples edit <id> <the reply it should be>")
            return
        row = one(start)
        if row:
            dataset.update(row["id"], reply=reply)
            _shown["id"] = row["id"]
            say(f"{row['id'][:6]}'s answer changed; it's {dataset.state(row)}"
                + (": /examples approve keeps it." if dataset.state(row) == "waiting" else "."))
    elif word == "kind":
        start, _, kind = arg.partition(" ")
        if kind.strip().lower() not in dataset.KINDS:
            say(f"/examples kind <id> {'|'.join(dataset.KINDS)}")
            return
        row = one(start)
        if row:
            dataset.update(row["id"], kind=kind.strip().lower())
            say(f"{row['id'][:6]} is a {kind.strip().lower()} example now.")
    else:
        say(_EXAMPLES_HELP)


def _example(r, prompt=False):
    """One example to read, as the Examples page shows it; prompt: with everything the model saw before it."""
    from web import dataset_web

    row, fix = dataset_web._row(r), r.get("fix")
    out = [f"Example {row['id'][:6]}  [{row['state']}]  {row['kind']}, {row['source']}, {str(row['when'])[:16].replace('T', ' ')}"]
    if fix:
        out.append(f"Found in project #{fix['project']} ({fix['title']}), step {fix['step']}. It took {fix['steps']} "
                   f"step{'s' if fix['steps'] != 1 else ''} and {fix['calls']} tool calls; {fix['lines']} of the "
                   f"{fix['of']} changed lines mattered.")
    if prompt:
        out += ["", "The prompt:", row["system"].strip()]
        out += [f"{m.get('role')}: {m.get('content')}" for m in row["context"]]
    out += ["", "The job:" if fix else "You said:", row["said"].strip()]
    if row["original"]:
        out += ["", "The model said:", str(row["original"])]
    if row["note"]:
        out += ["", "Your note:", str(row["note"])]
    if row["steps"]:
        out += ["", "Tools used:"] + [x for s in row["steps"] for x in ("", s)]
    out += ["", "The answer (what is learned):" if row["state"] != "bad" else "The answer (a reply not to give):", str(row["reply"])]
    if row["copied"]:
        out += ["", "It copies earlier replies in the same conversation."]
    return "\n".join(out)


_EVAL_HELP = ("/eval run [label] scores the loaded model against the eval set; /eval compare the last two "
              "runs side by side; /eval propose looks through the logs for new items; /eval recall <question> = "
              "<fact> adds a recall item; /eval remove <id>. The Eval page lists the items and the runs.")


def _eval(rest):
    """/eval and its subcommands (training/evalset.py, training/evaluate.py)."""
    import threading

    from training import evalset, evaluate
    from web import eval_web

    word, _, arg = rest.partition(" ")
    arg = arg.strip()

    if not word:
        c = evalset.counts()
        have = ", ".join(f"{c[k]} {k}" for k in evalset.KINDS)
        last = evaluate.cards()
        ui.add_message("system", f"Eval set: {have}; {c['proposed']} proposed, waiting for you.\n"
                       + (f"Last run, {last[-1][1]['label'] or last[-1][1]['model']}: {evaluate.line(last[-1][1])}\n"
                          if last else "No runs yet.\n")
                       + f"{eval_web.url()}\n{_EVAL_HELP}")
    elif word == "run":
        if evaluate.progress()["running"]:
            p = evaluate.progress()
            ui.add_message("system", f"An eval run is already going ({p['done']} of {p['total']}).")
            return
        n = len(evaluate._plan())
        if not n:
            ui.add_message("system", "The eval set is empty: /eval propose, then add items on the Eval page.")
            return

        def go():
            before = evaluate.cards()
            try:
                _path, card = evaluate.run(arg)
            except Exception as e:
                ui.add_message("system", f"The eval run stopped: {e}")
                return
            said = f"Eval run done, {card['label'] or card['model']}: {evaluate.line(card)}"
            if before:
                said += "\n" + evaluate.describe_compare(before[-1][1], card)
            ui.add_message("system", said)

        threading.Thread(target=go, daemon=True, name="eval-run").start()
        ui.add_message("system", f"Scoring {evaluate.model_name()} on {n} items in the background; "
                       "it says here when it's done.")
    elif word == "compare":
        have = evaluate.cards()
        ui.add_message("system", evaluate.describe_compare(have[-2][1], have[-1][1]) if len(have) >= 2
                       else "There are fewer than two runs to compare yet.")
    elif word == "propose":
        n = evalset.propose()
        ui.add_message("system", f"{n} new candidate{'s' if n != 1 else ''} for the eval set: {eval_web.url()}")
    elif word == "recall":
        question, sep, fact = arg.partition("=")
        if not sep:
            ui.add_message("system", "/eval recall <question> = <the fact that answers it>")
            return
        try:
            item = evalset.recall_item(question, fact)
            ui.add_message("system", "Added." if evalset.add(item) else "That one's in the set already.")
        except evalset.Bad as e:
            ui.add_message("system", f"Not added: {e}.")
    elif word == "remove" and arg:
        ui.add_message("system", "Removed." if evalset.remove(arg) else f"No item {arg}.")
    else:
        ui.add_message("system", _EVAL_HELP)
