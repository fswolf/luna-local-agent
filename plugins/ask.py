"""Ask a bigger model: Luna asks Claude, Grok, ChatGPT or DeepSeek when you tell her to.

    "Luna, ask Claude how a heat pump works"
    "ask Grok what's new in Fedora 45"
    "ask your big brother ..."              (the default provider)

She sends one question, gets an answer (a few lines, or the whole code when
she asks for code), does what you wanted with it, and tells you in her own
words. She's still herself; the bigger model is a reference book.

Only when you ask, on purpose. A small model either never calls a tool
or calls it every turn, so the tool runs only on a turn where your own
message said "ask Claude" (or Grok, ChatGPT, your big brother). Not a
guest's or a stranger's turn, not stream chat, Discord, a job or a game,
not while she's lewd (aroused), and only so many a day.

Only the question leaves the machine: no prompt, memories, people files
or conversation. With it go her last couple of questions to the same model and
its answers (EARLIER), so "ask Claude to add windows" is a follow-up. Turns that call tools never become patch examples, so
a bigger model's words never train her.

On her own (off by default, /ask auto on): when she's stuck on a
script or sysadmin problem she has already tried to solve with her tools
(an error she can't fix, a service that won't start), she may ask the default
provider herself. Only on your own turns, only after she's used a tool
that turn, once per turn, at most auto_daily a day (inside daily_cap),
never while lewd. Every time, it shows on your screen what she
asked, and she tells you she did.

    /ask on | off               start or stop it (saved)
    /ask                        provider, model, keys found, used today
    /ask <question>             ask directly, answer shown here (she isn't involved)
    /ask with grok <question>   the same, another provider
    /ask use grok               the default provider (claude, grok, openai, deepseek)
    /ask auto on | off          let her ask on her own when she's stuck (saved)
    /ask log [n]                the last n questions sent (10): why, what, the answer

Every question sent is written down in agent/asks.jsonl (the last
LOG_KEPT): when, who to (provider and model), why she asked (her reason,
or that you told her to), the question, the whole answer, how long it took,
and from where (your chat, a job, a project). One she sends shows in the
chat as it happens, all of it, so a question that makes no sense is seen.

Keys, never in config.json (it's in the repo):
    ~/.config/ai-voice/ask.json   {"claude": "...", "grok": "...", "openai": "...", "deepseek": "..."}
or ANTHROPIC_API_KEY, XAI_API_KEY, OPENAI_API_KEY, DEEPSEEK_API_KEY in the environment.

Settings, config.json plugins.ask:
    provider    "claude"
    models      {"claude": "claude-haiku-5-5", "grok": "grok-4.7", "openai": "gpt-5.4-mini",
                 "deepseek": "deepseek-flash"}
    daily_cap   30 questions a day, all providers together
    auto        false: true lets her ask on her own when stuck (/ask auto on)
    auto_daily  5 of those a day, at most
    max_tokens  8192 (Claude only): room to think and answer. Claude thinks by
                default and the thinking counts toward this. The others get no limit.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

import config
from core import logbook
from core import turnctx

NAME = "ask"
SUMMARY = "asks Claude, Grok, ChatGPT or DeepSeek a question: when you say to, or on its own when stuck (auto)"
CREDENTIALS_FILE = os.path.expanduser("~/.config/ai-voice/ask.json")

PROVIDERS = {
    "claude": {"label": "Claude", "env": "ANTHROPIC_API_KEY", "model": "claude-haiku-5-5"},
    "grok": {"label": "Grok", "env": "XAI_API_KEY", "model": "grok-4.7",
             "url": "https://api.x.ai/v1/chat/completions"},
    "openai": {"label": "ChatGPT", "env": "OPENAI_API_KEY", "model": "gpt-5.4-mini",
               "url": "https://api.openai.com/v1/chat/completions"},
    "deepseek": {"label": "DeepSeek", "env": "DEEPSEEK_API_KEY", "model": "deepseek-flash",
                 "url": "https://api.deepseek.com/chat/completions"},
}
_NAMES = {"claude": "claude", "grok": "grok", "chatgpt": "openai", "chat gpt": "openai", "gpt": "openai",
          "openai": "openai", "deepseek": "deepseek", "deep seek": "deepseek"}
# "ask Claude", "ask your big brother", "check with Grok"
_ASKED = re.compile(r"\b(?:ask|check with)\s+(?:your\s+|my\s+)?(big\s+brother|claude|grok|chat\s?gpt|gpt|openai|deep\s?seek)\b", re.I)
SYSTEM = ("You're answering a question from a small AI assistant running on someone's own computer, "
          "which asks you when it doesn't know. Answer the question directly in under 300 words of plain "
          "text: no markdown, no lists unless they're needed, no follow-up questions. It'll pass it on "
          "in its own words. When it asks for code, the limit is off: give the complete code, as long as "
          "it needs to be, ready to run as written, in one ``` block, with anything to say about it outside.")
EARLIER = 2                 # her last questions to the same model that go along with a new one...
EARLIER_CHAT = 3 * 3600     # ...from your chat, this recent (seconds)
EARLIER_PROJECT = 24 * 3600  # ...or from the same project's steps
ASK_WINDOW = 180            # seconds your "ask Claude" stays good for
PER_MESSAGE = 2             # questions per message of yours (a follow-up, at most)
PER_WORK_STEP = 3           # a project's work step: a question and two follow-ups, one conversation
CODE_MAX = 6000             # characters of a project's code a work step's question carries (ask_bigger_model code)
CODE_LINES = 200            # lines from one file at most
CODE_PIECES = 4             # file:lines pieces in one question
MAX_QUESTION = 2000
TIMEOUT = 180               # seconds to wait: a whole script takes a while to write
# Claude's room to think and answer. Current Claude models think by default and
# the thinking counts toward max_tokens: at 600, a question worth thinking about
# used it all up and came back as a thinking block with no answer.
MAX_TOKENS = 8192

LOG_KEPT = 500             # questions kept in asks.jsonl
_sent = threading.local()  # .entry: what this thread's last ask() sent, None when it sent nothing

_lock = threading.Lock()
_running = False
_asked = {}                 # {"provider", "at", "left"} from your last message
_used = {"day": "", "count": 0}
_alone = {"day": "", "count": 0}   # questions she asked on her own today
AUTO = "auto"                      # _why_not(): she may ask on her own


def settings():
    s = config.plugin_settings(NAME)
    return {"provider": str(s.get("provider") or "claude").lower(),
            "models": dict(s.get("models") or {}),
            "daily_cap": int(s.get("daily_cap", 30)),
            "max_tokens": int(s.get("max_tokens", MAX_TOKENS)),
            "auto": s.get("auto") is True,
            "auto_daily": int(s.get("auto_daily", 5))}


def _key(provider):
    try:
        with open(CREDENTIALS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        key = str(saved.get(provider) or "") if isinstance(saved, dict) else ""
    except (OSError, ValueError):
        key = ""                                # missing or mangled: fall back to the environment
    key = (key or os.environ.get(PROVIDERS[provider]["env"], "")).strip()
    return "" if key.lower().startswith(("your", "paste", "put")) else key


def _keys():
    return [p for p in PROVIDERS if _key(p)]


def _model(provider):
    return str(settings()["models"].get(provider) or PROVIDERS[provider]["model"])


# ---------------------------------------------------------------------------
# The call
# ---------------------------------------------------------------------------
def _post(url, headers, body, timeout=TIMEOUT):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            why = json.load(e).get("error")
            why = why.get("message") if isinstance(why, dict) else why
        except Exception:
            why = ""
        raise RuntimeError(f"HTTP {e.code}{': ' + str(why)[:200] if why else ''}") from None


def _call(provider, question, earlier=()):
    """The bigger model's answer, as text. Raises with a reason: why it came
    back empty (out of room, declined), never just "empty". earlier: the
    questions and answers before it, [(q, a)] (_earlier), so a follow-up is a
    conversation and not a stranger's question."""
    key, model, limit = _key(provider), _model(provider), settings()["max_tokens"]
    said = []
    for q, a in earlier:
        said += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
    said.append({"role": "user", "content": question})
    if provider == "claude":
        data = _post("https://api.anthropic.com/v1/messages",
                     {"x-api-key": key, "anthropic-version": "2023-06-01"},
                     {"model": model, "max_tokens": limit, "system": SYSTEM, "messages": said})
        blocks = [b for b in data.get("content") or [] if isinstance(b, dict)]
        text = "".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text")
        stop = str(data.get("stop_reason") or "")
        got = ", ".join(sorted({str(b.get("type")) for b in blocks})) or "nothing"
        out_of_room, declined = stop == "max_tokens", stop == "refusal"
    else:
        # No token limit: the two name it differently, and a reasoning model spends it thinking.
        data = _post(PROVIDERS[provider]["url"], {"Authorization": f"Bearer {key}"},
                     {"model": model, "messages": [{"role": "system", "content": SYSTEM}] + said})
        choice = (data.get("choices") or [{}])[0] or {}
        text = (choice.get("message") or {}).get("content") or ""
        stop = str(choice.get("finish_reason") or "")
        got = "text" if text else "nothing"
        out_of_room, declined = stop == "length", stop == "content_filter"
    text = str(text).strip()
    if stop not in ("", "end_turn", "stop", "stop_sequence"):
        logbook.info("ask", "%s stopped: %s (sent back: %s)", provider, stop, got)
    if not text:
        if out_of_room:
            raise RuntimeError("it ran out of room thinking before it wrote an answer" +
                               (f" (max_tokens {limit}; plugins.ask.max_tokens raises it)"
                                if provider == "claude" else ""))
        if declined:
            raise RuntimeError("it declined to answer that")
        raise RuntimeError(f"an empty answer (stopped: {stop or 'no reason given'}, sent back: {got})")
    if out_of_room:
        text += "\n[cut off: it ran out of room partway]"
    return text


def _today(counter):
    """Today's count for _used or _alone (reset at midnight). Call with _lock held."""
    day = time.strftime("%Y-%m-%d")
    if counter["day"] != day:
        counter.update(day=day, count=0)
    return counter["count"]


def _out_of_questions():
    with _lock:
        return _today(_used) >= settings()["daily_cap"]


def _spend():
    """Count one question against today's cap. False when it's used up."""
    with _lock:
        if _today(_used) >= settings()["daily_cap"]:
            return False
        _used["count"] += 1
        return True


def _log_file():
    return os.path.join(config.AGENT_DIR, "asks.jsonl")


def _record(provider, question, answer, ok, seconds, why="", who="", code="", carried=0):
    """One question sent, written down (asks.jsonl). Returns the entry."""
    turn = turnctx.current()
    entry = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "provider": provider, "model": _model(provider),
             "who": who or "asked directly", "why": " ".join(str(why or "").split())[:500],
             "question": question, "code": code, "answer": answer, "ok": bool(ok), "seconds": round(seconds, 1),
             "carried": carried,                 # how many earlier questions and answers went along
             "source": turn.source or "", "job": turn.job or "", "project": turn.project_id}
    path = _log_file()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with _lock:
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            # trimmed now and then, not on every question
            if os.path.getsize(path) > 400_000:
                with open(path, encoding="utf-8") as f:
                    lines = f.readlines()
                if len(lines) > LOG_KEPT + 50:          # by count: whole scripts make a short log a big file
                    with open(path + ".tmp", "w", encoding="utf-8") as f:
                        f.writelines(lines[-LOG_KEPT:])
                    os.replace(path + ".tmp", path)
    except OSError as e:
        logbook.warn("ask", "couldn't write %s: %s", path, e)
    _sent.entry = entry
    return entry


def _earlier(provider, project=None):
    """[(question, answer)]: the last EARLIER answered by the same model, from your own chat or
    from this project's steps, oldest first. Code a step attached is left out: it's from before."""
    since = (datetime.now() - timedelta(seconds=EARLIER_PROJECT if project else EARLIER_CHAT)).isoformat(timespec="seconds")
    mine = [e for e in recent(LOG_KEPT) if e.get("ok") and e.get("provider") == provider and str(e.get("at", "")) >= since
            and (e.get("project") == project if project else not e.get("project") and not e.get("job"))]
    return [(str(e.get("question") or ""), str(e.get("answer") or "")) for e in mine[-EARLIER:]]


def during(turn):
    """What a turn asked a bigger model, oldest first: the logged questions from the same
    place, sent while it ran. turn: a thought log row (mind/thoughtlog.py)."""
    try:
        end = datetime.fromisoformat(turn["timestamp"])
        start = end - timedelta(seconds=float(turn.get("seconds") or 0) + 2)
    except (KeyError, TypeError, ValueError):
        return []
    a, b = start.isoformat(timespec="seconds"), (end + timedelta(seconds=1)).isoformat(timespec="seconds")
    return [dict(e, label=PROVIDERS.get(e.get("provider"), {}).get("label", e.get("provider") or "?"))
            for e in recent(LOG_KEPT)
            if a <= str(e.get("at", "")) <= b and (e.get("source") or "") == (turn.get("source") or "")]


def recent(n=10):
    """The last n questions sent, oldest first."""
    try:
        with open(_log_file(), encoding="utf-8") as f:
            lines = f.readlines()[-max(1, int(n)):]
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            out.append(entry)
    return out


def _shown(entry, full=True):
    """An entry as the chat shows it."""
    label = PROVIDERS.get(entry.get("provider"), {}).get("label", entry.get("provider", "?"))
    head = (f"{config.AGENT_NAME} asked {label} ({entry.get('model', '?')}, {entry.get('seconds', 0)}s)"
            f" - {entry.get('who', '')}")
    if not full:
        head = f"{str(entry.get('at', ''))[:16].replace('T', ' ')}  " + head
    answer = entry.get("answer") or ""
    if not full and len(answer) > 400:
        answer = answer[:397] + "..."
    code = entry.get("code") or ""
    files = [l[4:].split(", lines")[0] + ", lines" + l.split(", lines")[1].split(" of ")[0]
             for l in code.splitlines() if l.startswith("--- ") and ", lines" in l]
    return "\n".join([head, f"  why: {entry.get('why') or '(no reason given)'}",
                      f"  asked: {entry.get('question', '')}"]
                     + ([f"  sent along: the last {entry['carried']} asked before it, and the answers"] if entry.get("carried") else [])
                     + ([f"  code sent: {'; '.join(files)}"] if files else [])
                     + [f"  {'answer' if entry.get('ok') else 'failed'}: {answer}"])


def _show(entry):
    try:
        import ui
        ui.add_message("system", _shown(entry))
    except Exception:
        pass


def ask(provider, question, why="", who="", earlier=(), code=""):
    """(ok, text): the answer, or why not. A question actually sent is
    written down (asks.jsonl), answered or not."""
    _sent.entry = None
    question = str(question or "").strip()[:MAX_QUESTION]
    if not question:
        return False, "no question"
    if provider not in PROVIDERS:
        return False, f"no such provider {provider!r} (claude, grok, openai, deepseek)"
    if not _key(provider):
        return False, f"no {PROVIDERS[provider]['label']} key (docs/ask.md)"
    if not _spend():
        return False, f"that's all {settings()['daily_cap']} questions for today"
    started = time.time()
    try:
        answer = _call(provider, question + (f"\n\nThe code, attached from the project's files as they are now:\n{code}" if code else ""), earlier)
    except Exception as e:
        logbook.warn("ask", "%s: %s", provider, e)
        _record(provider, question, str(e), False, time.time() - started, why, who, code, len(earlier))
        return False, f"{PROVIDERS[provider]['label']} didn't answer ({e})"
    logbook.info("ask", "%s (%s) answered in %.1fs: %s", provider, _model(provider), time.time() - started,
                 question[:120])
    _record(provider, question, answer, True, time.time() - started, why, who, code, len(earlier))
    return True, answer


# ---------------------------------------------------------------------------
# Her side: the tool, only on a turn where you asked for it
# ---------------------------------------------------------------------------
def _lewd():
    try:
        from mind import mood
        return mood.lewd()
    except Exception:
        return False


def _alone_today():
    with _lock:
        return _today(_alone)


def _why_not():
    """'' when you asked her to ask, AUTO when she may ask on her own, else why not
    (said to her, so she can tell you)."""
    turn = turnctx.current()
    work = bool(turn.job and turn.workspace)       # a project's own work step (mind/worker.py)
    if not work and (not turn.private or turn.speaker or turn.remote or turn.job):
        return "Only the user's own conversation can ask a bigger model."
    if _lewd():
        return ("Not sent: while your mood is this warm, nothing goes to an outside model. That's your "
                "own privacy rule, so nothing from a private moment leaves this computer; the other "
                "model never saw the question and didn't refuse anything. It works again once your "
                "mood cools. Tell the user that plainly.")
    with _lock:
        if _asked and time.time() - _asked["at"] <= ASK_WINDOW and _asked["left"] > 0:
            return ""
    s = settings()
    if not s.get("auto"):
        if work:
            return "Asking a bigger model on your own is switched off. Work with what you have."
        return ("The user didn't ask you to ask anyone. Only use this when they say "
                "'ask Claude', 'ask Grok', 'ask ChatGPT', 'ask DeepSeek' or 'ask your big brother'.")
    # on her own: stuck on something she's already been working on; once a turn, or a short
    # conversation in a work step
    if getattr(turn, "asked_alone", 0) >= (PER_WORK_STEP if work else 1):
        return ("That's all the questions for this step. Work with the answers you have." if work else
                "You've already asked a bigger model on your own this turn. Work with what you have.")
    if not [x for x in turn.exchanges if x.get("name") != "ask_bigger_model"] and not (work and _stuck(turn)):
        return ("Only ask on your own when you're stuck on a script or sysadmin problem you've "
                "already tried to solve with your tools this turn (an error you can't fix, a service "
                "that won't start). Try it yourself first.")
    follow_up = work and getattr(turn, "asked_alone", 0)       # the day counts conversations, not each line
    if (_alone_today() >= s.get("auto_daily", 5) and not follow_up) or _out_of_questions():
        return "That's all the questions you can ask on your own today. Tell the user you're stuck."
    return AUTO


def _stuck(turn):
    """A work step on a project whose last step got nowhere or whose check
    fails: it has tried already, in the steps before this one."""
    try:
        from mind import projects
        p = projects.get(turn.project_id)
    except Exception:
        return False
    return bool(p and (p["stuck"] or p["check_ok"] == 0))


def ready_for_work():
    """May a project's work step ask on its own right now? (mind/worker.py
    tells a stuck step to.) On, a key for the default provider, /ask auto
    on, questions left today, not lewd."""
    return not why_not_for_work()


def why_not_for_work():
    """'' when a work step may ask on its own now, else why not, for the log
    (mind/worker.py writes it at each stuck step)."""
    s = settings()
    provider = s.get("provider", "")
    if not running():
        return "the ask plugin isn't running"
    if not s.get("auto"):
        return "/ask auto is off"
    if not _key(provider):
        return f"no API key for {provider or 'the provider'}"
    if _lewd():
        return "the mood is too warm to send anything out"
    if _alone_today() >= s.get("auto_daily", 5):
        return f"today's {s.get('auto_daily', 5)} questions of its own are used up (plugins.ask.auto_daily)"
    if _out_of_questions():
        return "today's questions are used up (plugins.ask.daily_cap)"
    return ""


def _attach(spec):
    """(text, why not) for a work step's code field: "assets/js/game.js:380-430", several
    comma-separated, read from the project's own folder as it is now, so what the bigger model
    sees is the real code, not the model's memory of it (on 2026-12-23 a step "pasted" a loop()
    and key handlers that weren't in the file, then chased the difference). Only inside the
    project's folder, the file tools' deny list applies, CODE_LINES a file, CODE_MAX in all."""
    from mind import workspace
    from tools import files

    ws = workspace.current()
    if not ws:
        return "", "code is only attached in a project's work step"
    parts, size = [], 0
    pieces = [x.strip() for x in str(spec or "").split(",") if x.strip()]
    for piece in pieces[:CODE_PIECES]:
        m = re.fullmatch(r"(.+?)(?::(\d+)(?:\s*-\s*(\d+))?)?", piece)
        path, first, last = m.group(1).strip(), m.group(2), m.group(3)
        try:
            full = files.resolve(path)
        except files.Refused as e:
            return "", f"{path}: {e}"
        if not workspace.inside(full, ws) or not os.path.isfile(full):
            return "", f"{path} isn't a file in the project's folder"
        with open(full, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        a = max(1, int(first)) if first else 1
        b = min(len(lines), int(last) if last else (a if first else len(lines)))
        if a > len(lines) or b < a:
            return "", f"{path} has {len(lines)} lines - there's no line {a}"
        b = min(b, a + CODE_LINES - 1)
        shown = os.path.relpath(full, ws)
        text = f"--- {shown}, lines {a}-{b} of {len(lines)} ---\n" + "\n".join(
            files.numbered(n, lines[n - 1], 5) for n in range(a, b + 1))
        if size + len(text) > CODE_MAX:
            text = text[:max(0, CODE_MAX - size)].rsplit("\n", 1)[0] + "\n... (cut: too much code for one question)"
            parts.append(text)
            break
        parts.append(text)
        size += len(text)
    if len(pieces) > CODE_PIECES:
        parts.append(f"... (only the first {CODE_PIECES} of {len(pieces)} were attached)")
    return "\n".join(parts), ""


def _run(question="", why="", code="", **_ignored):
    reason = why
    why = _why_not()
    if why == AUTO:
        return _run_alone(question, reason, code)
    if why:
        return why
    with _lock:
        provider = _asked.get("provider")
        if not provider:
            return "The user didn't ask you to ask anyone."   # a new message came in meanwhile
        _asked["left"] -= 1
    ok, text = ask(provider, question, why=reason, who="you asked for it", earlier=_earlier(provider))
    _show_last()
    label = PROVIDERS[provider]["label"]
    if not ok:
        return f"Couldn't ask {label}: {text}. Tell the user you're stuck."
    # your own conversation sends only the question: code is attached in a project's work step alone
    note = " The code field was left out: only a project's work step attaches code." if code else ""
    return (f"{label} answered:\n{text}\n\n(If the user asked for something to be done with the answer, like "
            f"running it, do that now with your tools. Then tell the user what {label} said, in your own words "
            f"and your own voice, and that you asked {label}.{note})")


def _show_last():
    """The question this thread just sent, as written down, into the chat
    (nothing when it wasn't sent: no key, out of questions)."""
    entry = getattr(_sent, "entry", None)
    if entry:
        _show(entry)


def _run_alone(question, why="", code=""):
    """She's stuck and asks on her own (/ask auto on). It shows on your screen first."""
    provider = settings()["provider"]
    if provider not in PROVIDERS or not _key(provider):
        return "No bigger model to ask (no key for the default provider). Tell the user you're stuck."
    label = PROVIDERS[provider]["label"]
    turn = turnctx.current()
    work = bool(turn.job and turn.workspace)
    attached = ""
    if work and str(code or "").strip():
        attached, bad = _attach(code)
        if bad:   # before anything is spent: fix the field and ask again
            return (f"Nothing was sent: the code field didn't work ({bad}). Give it as file:lines inside the "
                    "project, like assets/js/game.js:380-430, or leave it out.")
    before = getattr(turn, "asked_alone", 0) if turnctx.active() else 0
    # a step's own questions carry the code they were asked with (ask_thread); its first one starts
    # from what the project's last steps asked
    earlier = list(getattr(turn, "ask_thread", None) or _earlier(provider, turn.project_id if work else None))
    if turnctx.active():
        turn.asked_alone = before + 1
    if not before:
        with _lock:
            _alone["count"] += 1
    logbook.info("ask", "asked %s on its own%s: %s", provider, " (a follow-up)" if work and before else "",
                 " ".join(str(question or "").split())[:300])
    ok, text = ask(provider, question, why=why, who="on its own, stuck" + (", a follow-up" if work and before else ""),
                   earlier=earlier, code=attached)
    _show_last()
    if not ok:
        return f"Couldn't ask {label}: {text}. Tell the user you're stuck."
    if work:
        if turnctx.active():
            sent = str(question)[:MAX_QUESTION] + (f"\n\nThe code, attached from the project's files as they are now:\n{attached}"
                                                   if attached else "")
            turn.ask_thread = earlier + [(sent, text)]
        left = PER_WORK_STEP - before - 1
        return (f"{label} answered:\n{text}\n\n(It may be wrong: check what it says against the files, "
                f"or with try_page, before you change anything because of it. "
                + (f"You can ask {left} more follow-up question{'s' if left > 1 else ''} this step; "
                   f"{label} remembers this conversation." if left > 0 else "That was the last question this step.")
                + ")")
    return (f"{label} answered:\n{text}\n\n(You asked {label} on your own because you were stuck. "
            f"Tell the user you did and what you learned, in your own words.)")


def on_user_text(text):
    """Your message: did it ask her to ask someone?"""
    m = _ASKED.search(str(text or ""))
    with _lock:
        _asked.clear()
        if m:
            said = re.sub(r"\s+", " ", m.group(1).lower())
            provider = settings()["provider"] if said.startswith("big") else _NAMES.get(said, "")
            if provider in PROVIDERS:
                _asked.update(provider=provider, at=time.time(), left=PER_MESSAGE)


def _register_tool():
    import tools

    tools.register_external(
        "ask_bigger_model",
        "Ask a bigger AI one short question: when the user says to ('ask Claude', 'ask your big "
        "brother'), or, if switched on, when stuck on a script or sysadmin problem you already tried "
        "with your tools (in a project's work step, up to three). It remembers your last couple of "
        "questions, and writes whole scripts when you ask for code. No personal details. Do what the "
        "user wanted with the answer, then tell them in your own words.",
        {"question": {"type": "string", "description": "Complete on its own."},
         "why": {"type": "string", "description": "Why you're asking: what you need to know, and what you "
                                                  "already tried. One sentence."},
         "code": {"type": "string", "description": "In a project's work step only: the code to show it, as "
                                                   "file:lines, like assets/js/game.js:380-430 (several, "
                                                   "comma-separated). The real lines are read from the file and "
                                                   "attached for you, so don't paste code into the question."}},
        required=("question",), run=_run, group="Ask a bigger model",
        available=running, why=lambda: "the ask plugin is off - /ask on", outside=True, looks=True,
    )



# ---------------------------------------------------------------------------
# Plugin interface
# ---------------------------------------------------------------------------
def available():
    return bool(_keys())


def why_unavailable():
    return "" if _keys() else "no API key - put one in ~/.config/ai-voice/ask.json (docs/ask.md)"


def running():
    return _running


def start(model=None):
    global _running
    if not _keys():
        return False, why_unavailable()
    _running = True
    who = ", ".join(PROVIDERS[p]["label"] for p in _keys())
    if settings().get("auto"):
        return True, f"ask: on, {who} - when you say to, and on its own when stuck (auto)"
    return True, (f"ask: on, {who} - only when you say to (manual; for auto, "
                  f"/ask auto on, or auto under Ask a bigger model in settings)")


def stop():
    global _running
    _running = False
    with _lock:
        _asked.clear()
    return True, "ask is off"


def status():
    s = settings()
    keys = _keys()
    with _lock:
        used = _used["count"] if _used["day"] == time.strftime("%Y-%m-%d") else 0
    lines = [f"ask: {'on' if _running else 'off'}",
             f"  default   {s['provider']} ({_model(s['provider']) if s['provider'] in PROVIDERS else '?'})",
             f"  keys      {', '.join(keys) or 'none (docs/ask.md)'}",
             f"  today     {used} of {s['daily_cap']} questions",
             f"  alone     {'on' if s.get('auto') else 'off'} ({_alone_today()} of {s.get('auto_daily', 5)} today"
             f"{'' if s.get('auto') else ', /ask auto on'})"]
    return "\n".join(lines)


ALONE_LINE = ("If you're stuck on a script or sysadmin problem you've already tried to solve with your "
              "tools (an error you can't fix, a service that won't start), you can ask {label} with "
              "ask_bigger_model, once per turn. Say that you did.")
SEARCH_FIRST = (" Search the web for facts, news and docs; ask {label} when you need it explained or "
                "reasoned through, or searching didn't help.")


def _can_search():
    try:
        import tools
        return tools.enabled("web_search")
    except Exception:
        return False


def prompt_line(private=True):
    """With asking on her own switched on, one line so she knows she can, on your own
    turns only; "" otherwise."""
    try:
        s = settings()
        turn = turnctx.current()
        if (not private or not _running or not s.get("auto") or turn.speaker or turn.remote or turn.job
                or _lewd() or _alone_today() >= s.get("auto_daily", 5) or _out_of_questions()
                or s["provider"] not in PROVIDERS
                or not _key(s["provider"])):
            return ""
        line = ALONE_LINE + (SEARCH_FIRST if _can_search() else "")
        return line.format(label=PROVIDERS[s["provider"]]["label"])
    except Exception:
        return ""


def command(text):
    text = str(text or "").strip()
    m = re.match(r"auto(?:\s+(on|off))?$", text, re.I)
    if m:
        if not m.group(1):
            return status()
        on = m.group(1).lower() == "on"
        config.save_any(f"plugins.{NAME}.auto", on)
        return ("ask: auto - also on its own when stuck (each one shows here; "
                f"{settings().get('auto_daily', 5)} a day at most)" if on else "ask: manual - only when you say to")
    m = re.match(r"use\s+(\w+)$", text, re.I)
    if m:
        provider = _NAMES.get(m.group(1).lower(), m.group(1).lower())
        if provider not in PROVIDERS:
            return "ask: claude, grok, openai or deepseek"
        config.save_any(f"plugins.{NAME}.provider", provider)
        return f"ask: {PROVIDERS[provider]['label']} is the default now"
    provider = settings()["provider"]
    m = re.match(r"with\s+(\w+)\s+(.+)$", text, re.I | re.S)
    if m:
        provider, text = _NAMES.get(m.group(1).lower(), m.group(1).lower()), m.group(2)
    if not text:
        return status()
    m = re.match(r"log(?:\s+(\d+))?$", text, re.I)
    if m:
        rows = recent(int(m.group(1) or 10))
        if not rows:
            return "ask: nothing asked yet"
        return "\n\n".join(_shown(e, full=False) for e in rows)
    ok, answer = ask(provider, text, who="/ask, by you")
    return f"{PROVIDERS.get(provider, {}).get('label', provider)}: {answer}" if ok else f"ask: {answer}"


_register_tool()
