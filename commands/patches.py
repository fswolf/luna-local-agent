"""Her patches: /good, /fix, /unrate, /examples for the examples, /patches for the trained ones (docs/patches.md),
/eval for scoring a model against your own history (docs/eval.md).

Slash commands never reach her history, transcript or notes, so keeping
or correcting a reply here teaches a future patch without her hearing
about it.

Part of the commands package; see commands/__init__.py.
"""
import os

import ui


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
        ui.add_message("system", f"Kept her last reply as a good example ({n} so far): {_short(ex['reply'])}")
        return True

    if text == "/fix" or text.startswith("/fix "):
        from training import dataset

        better = text[len("/fix"):].strip()
        if not better:
            ui.add_message("system", "/fix <the reply she should have given> - saves your version "
                           "of her last reply as an example. She doesn't see it.")
            return True
        try:
            ex = dataset.keep("fix", reply=better)
        except ValueError as e:
            ui.add_message("system", f"Not kept: {e}.")
            return True
        n = dataset.counts()["habit"]["approved"]
        ui.add_message("system", f"Kept your version as an example ({n} so far)"
                       + ("" if ex["original"] else " - it was the same as hers, so kept as good") + ".")
        return True

    if text == "/unrate":
        from training import dataset

        try:
            was = dataset.unrate()
        except ValueError as e:
            ui.add_message("system", f"Nothing taken back: {e}.")
            return True
        ui.add_message("system", "Taken back: her last reply isn't " + {
            "up": "kept as a good example", "fix": "kept with your version", "down": "kept as a bad one"}[was]
            + " any more.")
        return True

    if text == "/examples":
        from training import dataset

        c = dataset.counts()
        lines = ["Examples for her patches (agent/dataset/, never committed):"]
        for kind, n in c.items():
            lines.append(f"  {kind:8} {n['approved']} approved, {n['bad']} bad (not to give), "
                         f"{n['waiting']} waiting, {n['dropped']} dropped")
        lines.append("/good keeps her last reply, /fix <better> keeps your version, /unrate takes it back. "
                     "A first patch wants 300 to 500.")
        try:
            from web import dataset_web

            lines.append(f"Look through them: {dataset_web.url()}")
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
        where = model or ("her model server" if away else "not started by server/llama/start.sh yet")
        lines = [f"Her patches (server/llama/patches/) - model: {where}"]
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
