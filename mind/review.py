"""A second look at a change before it's called done.

The model that made a change is the worst judge of it: it remembers what
it meant to do, not what the diff does. So before a coding turn answers
(mind/coding.py) and before background work is marked done
(mind/worker.py), a separate request reads only two things, what was
asked and the diff, and looks for what good reviewers catch:

  cheating        a test deleted, skipped or weakened, a check switched
                  off, an answer hard-coded to make it pass
  missed parts    something asked for that the diff doesn't do
  leftovers       debug prints, commented-out code, TODOs, stray files

It answers OK, or a short list of problems. A problem found goes back to
the turn (once) or the project's log, to fix or to explain why it's
fine. It's a chore request: no tools, nothing remembered, a few hundred
tokens out. self.work_review false turns it off.

A diff too big to read whole is cut between files (or between a big
file's hunks), never mid-line, and the review is told by name what it
isn't shown: a smaller model reads a diff cut mid-tag as a broken file.
A review that runs again after the model answered an earlier one is shown
that exchange (earlier=), so it can drop what was answered.
"""
import difflib
import re

import config
from core import logbook

DIFF_MAX = 12000           # characters of diff a review reads
GIT_LIMIT = 400000         # characters of diff read from git, before it's fitted to DIFF_MAX
MAX_ISSUES = 6
PART_MIN = 1500           # characters left: below this, a file too big for the rest isn't started
SAME = 0.6                 # how alike two findings are to count as the same one again

_PROMPT = """You review a change to code. Read what was asked and the change, nothing else.

What was asked:
{request}

The change (a git diff):
{diff}
{cut}{earlier}
Look for these problems only:
- cheating: a test deleted, skipped or weakened, a check turned off, a result hard-coded to pass
- missed: part of what was asked that the change doesn't do
- leftovers: debug prints, commented-out code, TODO notes, files that shouldn't be there
- broken: something the change clearly breaks

If there are none, answer with the single word OK.
Otherwise answer with one line per problem, each starting with "- ", naming the file. No other text."""


def enabled():
    return bool(getattr(config, "SELF_WORK_REVIEW", True))


def _ask(model, prompt):
    import requests

    from core import lmstudio

    response = requests.post(config.LM_URL, headers=config.LLM_HEADERS, timeout=180,
                             json=lmstudio.chore({"model": model, "messages": [{"role": "user", "content": prompt}]},
                                                 max_tokens=500))
    response.raise_for_status()
    data = response.json()
    return str(data["choices"][0]["message"]["content"] or "")


def _files(diff):
    """The diff split per file: [(path, text)]."""
    parts = re.split(r"(?m)^(?=diff --git )", diff)
    out = []
    for part in parts:
        if not part.strip():
            continue
        m = re.match(r"diff --git a/(.*?) b/(.*)", part)
        out.append((m.group(2) if m else "", part))
    return out


def fit(diff, budget=DIFF_MAX):
    """(text, note): as much of the diff as fits in budget, cut only between
    files, a file's hunks or a hunk's lines, and a note naming what's left
    out ('' when it's all there). The smaller files go in whole first, so one
    big rewrite can't crowd out the rest; what room is left then goes to the
    big ones, in whole hunks, or a big hunk's first lines."""
    if len(diff) <= budget:
        return diff, ""
    files = _files(diff)
    order = sorted(range(len(files)), key=lambda i: len(files[i][1]))
    shown, whole_out, part_out = {}, [], []
    room = budget
    for i in order:                                   # whole files, smallest first
        if len(files[i][1]) <= room:
            shown[i] = files[i][1]
            room -= len(files[i][1])
    for i in order:                                   # then the start of each that didn't fit
        if i in shown:
            continue
        path, text = files[i]
        hunks = re.split(r"(?m)^(?=@@ )", text)
        head, kept = hunks[0], []
        if len(head) < room and room - len(head) > PART_MIN:
            left = room - len(head)
            for h in hunks[1:]:
                if len(h) > left:
                    # a hunk bigger than what's left (a file rewritten whole is one hunk): its first whole lines
                    if not kept and left > PART_MIN:
                        part = h[:left]
                        part = part[:part.rfind("\n") + 1]
                        if part:
                            kept.append(part)
                            left -= len(part)
                    break
                kept.append(h)
                left -= len(h)
        if kept:
            shown[i] = head + "".join(kept) + "[the rest of this file's change is not shown]\n"
            room = left - 48
            part_out.append(path)
        else:
            whole_out.append(path)
    notes = []
    if part_out:
        notes.append("Only the start of the change to " + ", ".join(part_out) + " is shown.")
    if whole_out:
        notes.append("Not shown at all (too big to fit): " + ", ".join(whole_out) + ".")
    notes.append("The change was cut to fit, between whole lines; the files themselves are complete. "
                 "Don't report a file as cut off or broken because its diff stops, and don't judge what isn't shown.")
    return "".join(shown[i] for i in sorted(shown)), " ".join(notes)


def repeats(issues, earlier):
    """The findings in issues that say again what one in earlier said."""
    earlier = [" ".join(str(e).lower().split()) for e in earlier or () if str(e).strip()]
    return [i for i in issues
            if any(difflib.SequenceMatcher(None, " ".join(i.lower().split()), e).ratio() >= SAME for e in earlier)]


def parse(answer):
    """(passed, [problems]) from a review's answer. Anything that isn't a
    clean OK and has no '- ' lines counts as passed: an unreadable review
    is no reason to hold work back."""
    text = re.sub(r"<think>.*?</think>", "", str(answer or ""), flags=re.S).strip()
    issues = [" ".join(line.strip()[2:].split()) for line in text.splitlines() if line.strip().startswith("- ")]
    issues = [i for i in issues if i and i.lower() not in ("none", "ok", "no problems")][:MAX_ISSUES]
    return not issues, issues


def review(request, diff, model, earlier=(), answered=""):
    """(passed, [problems]) for a diff against what was asked. Passed when
    reviews are off, the diff is empty, or the request fails (logged).

    earlier: what a review of this same work found last time; answered:
    what the model that made the change said about it since. Both go in
    the prompt, so a point that was answered isn't raised again unless
    the change really still has it."""
    diff = str(diff or "").strip()
    if not enabled() or not diff or not str(request or "").strip():
        return True, []
    diff, cut = fit(diff)
    told = ""
    if earlier:
        told = ("\nAn earlier review of this work found:\n" + "\n".join(f"- {e}" for e in earlier)
                + "\nWhat the one who made the change said about it since:\n"
                + (" ".join(str(answered).split())[:1500] or "(nothing)")
                + "\nRaise one of those again only if the change above still clearly has the problem.\n")
    prompt = _PROMPT.format(request=" ".join(str(request).split())[:1500], diff=diff,
                            cut=(cut + "\n") if cut else "", earlier=told)
    try:
        answer = _ask(model, prompt)
    except Exception as e:
        logbook.warn("review", "the review didn't run: %s", e)
        return True, []
    passed, issues = parse(answer)
    logbook.info("review", "%s", "passed" if passed else "found: " + " | ".join(issues))
    return passed, issues
