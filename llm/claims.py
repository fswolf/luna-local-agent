"""What her reply says she did, held against what the turn's tools did.

A small model writes the "done!" that usually follows "let me fix that"
whether or not a tool ran. unbacked() finds the first claim nothing backs,
as a note that sends her back (llm/turns.py): do it, or own up.

    a change      "I've rewritten it", "I'm saving it to ~/x.py right now"
    an email      "I've sent it", "the email goes through"
    marked read   "I've marked them as read"
    done          "all done", "that's done", whatever the job was
    it works      after the last run of something failed

What counts as doing something is the tool's own to say (tools.LOOKS: the
ones that only tell her something), and for a command, whether it writes.
"""
import json
import re

import config

# -- what the turn did -------------------------------------------------------
_EXIT_CODE = re.compile(r"\(exited straight away with code ([1-9]\d*)\)|\(exit code ([1-9]\d*) after")
_DID_NOTHING = re.compile(r"\s*(?:nothing (?:was|has|is)\b|not while\b)", re.IGNORECASE)      # change_outfit, forget_fact
_FILE_TOOLS = {"write_file", "edit_file", "write_document", "undo_changes", "run_command"}
_SHELL_WRITES = re.compile(
    r"\bsed\s+-i|\btee\b|>>?\s*[~/\w.]|\b(?:mv|cp|chmod|chown|rm|touch|mkdir|ln|patch|kill|pkill|crontab|wget|unzip|make)\b"
    r"|\bgit\s+(?:init|add|commit|push|pull|clone|merge|checkout|switch|restore|reset|stash|rm|mv|tag)\b"
    r"|\b(?:dnf|apt|apt-get|pacman|flatpak|pip3?|npm|cargo)\s+(?:-\S+\s+)*(?:install|remove|update|upgrade|uninstall|add)\b"
    r"|\bsystemctl\s+(?:--user\s+)?(?:start|stop|restart|reload|enable|disable)\b|\bdocker\s+(?:run|start|stop|restart|rm|compose)\b")


def failed(result):
    """What went wrong, from a tool's result, or "" when it worked."""
    from mind import thoughtlog

    text = str(result or "")
    if thoughtlog._TOOL_ERROR.match(text):
        return text.strip().splitlines()[0][:160]
    m = _EXIT_CODE.search(text)
    if m:
        return f"exited with code {m.group(1) or m.group(2)}"
    return ""


def changed(exchange):
    """Did this call change something: a file written, an email sent, the music
    paused, a reminder set? A command does when it writes."""
    import tools

    name, result = exchange.get("name", ""), str(exchange.get("result") or "")
    if name in tools.LOOKS or failed(result) or _DID_NOTHING.match(result):
        return False
    if name == "run_command":
        try:
            command = json.loads(exchange.get("arguments") or "{}").get("command", "")
        except (ValueError, AttributeError):
            command = str(exchange.get("arguments") or "")
        return bool(_SHELL_WRITES.search(str(command)))
    return True


# -- what was asked ----------------------------------------------------------
# An email to look at isn't one to send: "check my email", "any new emails"
_EMAIL_NOUN = re.compile(r"\b(?:the|my|our|your|his|her|their|an|any|new|check|read|this|that|for|unread)\s+(?:new\s+)?e-?mails?\b", re.IGNORECASE)
_GO_AHEAD = r"go\s+a?head|do\s+it|yes\s+please"
_WORK = re.compile(r"\b(?:fix|update|edit|change|rewrite|write|make|create|add|remove|delete|send|mark|move|install|"
                   rf"e-?mail|reply|save|patch|apply|run|{_GO_AHEAD})\b", re.IGNORECASE)
_SEND = re.compile(rf"\b(?:send|e-?mail|reply|respond|forward|write\s+(?:to|back)|{_GO_AHEAD})\b", re.IGNORECASE)

# -- what she says she did ---------------------------------------------------
_CHANGE = re.compile(
    r"\bi(?:'ve|\s+have)?\s+(?:just\s+|now\s+|already\s+|also\s+)?"
    # (into the ocean set, my mind, a lot: not that kind of change)
    r"(?:wrote|written|rewrote|rewritten|updated|edited|fixed|changed(?!\s+(?:into|my\s+mind|a\s+lot)\b)|saved|created|"
    r"applied|patched|sent|emailed|added|removed)\b"
    # "I've marked them as read": only with read/unread, so a marked calendar isn't a claim
    r"|\bi(?:'ve|\s+have)?\s+(?:just\s+|now\s+|already\s+|also\s+)?marked\b[^.!?\n]{0,40}?\b(?:un)?read\b"
    # "I'm writing it to ~/lunas_sandbox/cube.py right now": doing it, somewhere
    r"|\bi(?:'m|\s+am)\s+(?:now\s+|just\s+|already\s+)?(?:writing|saving|putting|creating|copying)\s+"
    r"(?:(?:it|this|that|them|the\s+\w+|your\s+\w+|a\s+\w+)\s+)?(?:to|in|into|as)\s+[`'\"]?"
    r"(?:~|/|\.{1,2}/|[\w-]+\.\w{1,5}\b|(?:your|my|the)\s+(?:sandbox|folder|desktop|downloads|documents|home))"
    r"|\b(?:it|that|the script|the file)(?:'s| is) (?:fixed|updated)\b", re.IGNORECASE)
# The email told as a scene, when one was asked for: "the email goes through", "Email's on its way"
_EMAIL_GOES = re.compile(r"\be-?mail(?:'s|\s+is|\s+has(?:\s+been)?|\s+goes|\s+went|\s+just\s+went)\s+(?:through|out|off|sent|gone|on\s+its\s+way)\b"
                         r"|\bsend\s+button\s+(?:clicks|echoes)\b|\b(?:click|tap|hit|press)(?:s|es|ed)?\b[^.!?\n]{0,20}\bsend\b", re.IGNORECASE)
_DONE = re.compile(r"\bdone and done\b|\ball (?:done|fixed)\b|\ball set\b(?!\s+(?:to|for|up)\b)"
                   r"|\b(?:it|that|the script|the file)(?:'s| is) done\b", re.IGNORECASE)
_EMAIL = re.compile(r"\be-?mail(?:s|ed)?\b", re.IGNORECASE)
_FILE_VERB = re.compile(r"\b(?:edited|fixed|rewrote|rewritten|patched)\b", re.IGNORECASE)

# Words that stand in the reply itself: "I wrote you a poem:" is true with no tool. Not with a file in the talk.
_WROTE_HERE = re.compile(r"\b(?:wrote|written|rewrote|rewritten|created|added)\b[^.!?\n]{0,40}\b(?:poem|story|song|haiku|limerick|joke|riddle|"
                         r"draft|table|summary|paragraph|version|example)\b|\bi\s+wrote:", re.IGNORECASE)
_A_FILE = re.compile(r"\b(?:files?|folder|page|site|script|code|html|css|sandbox|document)\b|[~/]\w|\w\.\w{2,4}\b", re.IGNORECASE)

# Not a claim about this turn: quoted or supposed, not so (yet), or about another time
_SUPPOSED = re.compile(r"\b(?:say(?:s|ing)?|said|think|thought|if|whether|like)\W{0,3}$", re.IGNORECASE)
_NOT_SO = re.compile(r"\b(?:not|never|haven't|hasn't|isn't|wasn't|didn't|until|once|when)\b[^.!?\n]{0,30}$", re.IGNORECASE)
_BEFORE = re.compile(r"\b(?:yesterday|earlier|previously|ago|last\s+(?:night|time|week|month|year)|(?:this\s+)?morning)\b", re.IGNORECASE)

_WORKS = re.compile(r"\b(?:done|works|working|fixed|all set|ready|success(?:ful)?|perfect(?:ly)?)\b", re.IGNORECASE)
_OWNED_UP = re.compile(r"\b(?:fail(?:ed|s|ing)?|error|crash(?:ed|es)?|didn't work|doesn't work|"
                       r"broke|exit(?:ed)? (?:with )?code|traceback|couldn't|can't)\b", re.IGNORECASE)
_NOT_DONE = re.compile(r"\b(?:not|never|haven't|hasn't|isn't|wasn't|didn't)\s+(?:\w+\s+){0,2}?"
                       r"(?:done|sent|send|saved|written|changed|fixed|called|run)\b", re.IGNORECASE)


def _claims(text, asked, exchanges):
    """[(kind, where, words, what didn't happen)] nothing in the turn backs, the most telling first."""
    import tools

    asked = str(asked or "")
    request = _EMAIL_NOUN.sub(" ", asked)
    work, send = bool(_WORK.search(request)), bool(_SEND.search(request))
    if not (exchanges or work):
        return []               # "I wrote it for you" said back to praise
    did = [x for x in exchanges if changed(x)]
    names = {x.get("name") for x in did}
    in_files = any(tools.group_of(x.get("name", "")) in ("Files", "Code") for x in exchanges)

    def said(pattern):
        for m in pattern.finditer(text):
            before = re.split(r"[.!?\n]", text[:m.start()])[-1]
            sentence = before + re.split(r"[.!?\n]", text[m.start():])[0]
            if not (_SUPPOSED.search(before) or _NOT_SO.search(before) or _BEFORE.search(sentence)):
                yield m, sentence

    out = []
    for m, sentence in said(_CHANGE):
        words = m.group(0).strip()
        if re.search(r"\bmarked\b", words, re.IGNORECASE):
            if "mark_email" not in names:
                out.append((0, m.start(), words, "marked any email"))
        elif re.search(r"\bemailed\b", words, re.IGNORECASE) or re.search(r"\bsent\b", words, re.IGNORECASE) and (
                _EMAIL.search(sentence) or _EMAIL.search(asked)):
            if "send_email" not in names:
                out.append((0, m.start(), words, "sent an email"))
        elif _WROTE_HERE.search(sentence) and not in_files and not _A_FILE.search(f"{asked} {sentence}"):
            continue
        elif not did or in_files and _FILE_VERB.search(words) and not any(n in _FILE_TOOLS or "__" in n for n in names):
            # (a file she only read isn't fixed by a note she added to the project)
            out.append((1, m.start(), words, "changed a file or sent anything"))
    if send and "send_email" not in names and (_EMAIL.search(request) or not did):
        out += [(0, m.start(), m.group(0).strip(), "sent an email") for m, _s in said(_EMAIL_GOES)]
    # "all done" after a run, or after a look when looking was all you asked for
    if not did and not any(not failed(x.get("result")) and (not work or x.get("name") == "run_command") for x in exchanges):
        out += [(2, m.start(), m.group(0).strip(), "changed a file or sent anything") for m, _s in said(_DONE)]
    return sorted(out)


def unbacked(answer, exchanges, asked="", since=None):
    """The note that sends her back when her reply claims what this turn's tools
    didn't do, else "". since: what she's said since she was last sent back;
    owning up there settles it."""
    text = str(answer or "").replace("\u2019", "'")
    exchanges = list(exchanges or ())

    if since is None or not (_OWNED_UP.search(since) or _NOT_DONE.search(since)):
        for _kind, _at, said, what in _claims(text, asked, exchanges)[:1]:
            # Told to do it only when it was asked for: nobody wants an email sent because
            # she said there was one
            asked_for = (_SEND if what == "sent an email" else _WORK).search(_EMAIL_NOUN.sub(" ", str(asked or "")))
            return (f"your reply says \u201c{said}\u201d, but nothing this turn {what}. "
                    + ("If you meant to, do it now with your tools. If you can't, say plainly that it isn't done yet."
                       if asked_for else f"If {config.USER} didn't ask for it, don't do it now: say plainly that it isn't done."))

    last = {}
    for x in exchanges:
        last[x.get("name", "")] = x
    for name, x in last.items():
        why = failed(x.get("result"))
        if why and _WORKS.search(text) and not _OWNED_UP.search(text):
            return (f"the last {name} failed ({why}), but your reply reads as if it worked. "
                    "Say plainly what failed and what you'll do about it. If it needs a real "
                    f"terminal or a screen, ask {config.USER} to try it.")
    return ""
