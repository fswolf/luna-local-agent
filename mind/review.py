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
"""
import re

import config
from core import logbook

DIFF_MAX = 12000           # characters of diff a review reads
MAX_ISSUES = 6

_PROMPT = """You review a change to code. Read what was asked and the change, nothing else.

What was asked:
{request}

The change (a git diff{cut}):
{diff}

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


def parse(answer):
    """(passed, [problems]) from a review's answer. Anything that isn't a
    clean OK and has no '- ' lines counts as passed: an unreadable review
    is no reason to hold work back."""
    text = re.sub(r"<think>.*?</think>", "", str(answer or ""), flags=re.S).strip()
    issues = [" ".join(line.strip()[2:].split()) for line in text.splitlines() if line.strip().startswith("- ")]
    issues = [i for i in issues if i and i.lower() not in ("none", "ok", "no problems")][:MAX_ISSUES]
    return not issues, issues


def review(request, diff, model):
    """(passed, [problems]) for a diff against what was asked. Passed when
    reviews are off, the diff is empty, or the request fails (logged)."""
    diff = str(diff or "").strip()
    if not enabled() or not diff or not str(request or "").strip():
        return True, []
    cut = ""
    if len(diff) > DIFF_MAX:
        diff, cut = diff[:DIFF_MAX], f", cut to its first {DIFF_MAX} characters"
    prompt = _PROMPT.format(request=" ".join(str(request).split())[:1500], diff=diff, cut=cut)
    try:
        answer = _ask(model, prompt)
    except Exception as e:
        logbook.warn("review", "the review didn't run: %s", e)
        return True, []
    passed, issues = parse(answer)
    logbook.info("review", "%s", "passed" if passed else "found: " + " | ".join(issues))
    return passed, issues
