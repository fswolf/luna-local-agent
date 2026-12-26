import re
import threading
import unicodedata
import requests

import config
from mind import factstore
from core import logbook

# The tunables are read as config.X at each use rather than imported by
# value, so /set changes actually reach them. memory: an older install's
# agent/memory.json, as config loaded it at startup.
from config import memory, LM_URL, LLM_HEADERS

# Facts live in agent/facts.db (mind/factstore.py). Older installs could
# keep a capped list in agent/memory.json instead. If this one did, its
# facts are read into facts.db once ever (facts.db remembers it did, so a
# fact you forget never comes back from the old file), and the file is
# never written again. Preferences in it are still read by
# config.user_preferences() until they're moved to agent.json.

_lock = threading.Lock()
_imported = [False]


def _was_on_json():
    """Was this install keeping its facts in memory.json? Its config.json
    said so, or facts.db has never held a fact. One already on sqlite had
    the old list read in when it switched, and reading it again now would
    bring back every fact forgotten since."""
    wanted = str((config.setting("long_term_memory", {}) or {}).get("backend", "")).lower()

    if wanted.startswith("json"):
        return True

    active, retired = factstore.counts()

    return active + retired == 0


def ready():
    """facts.db is open to use. The first time ever, an old memory.json's
    facts come in, if this install was still keeping them there."""
    if not factstore.available():
        return False

    if _imported[0]:
        return True

    # Held through the import: a second caller waits for the facts rather
    # than seeing an empty memory while they're still coming in.
    with _lock:
        if _imported[0]:
            return True

        old = memory.get("long_term_facts")

        try:
            if isinstance(old, list) and old and not factstore.meta("memory_json_imported"):
                with factstore.acting("import"):
                    moved = factstore.import_facts(old) if _was_on_json() else 0
                factstore.set_meta("memory_json_imported", moved)

                if moved:
                    logbook.info("longterm", "read %d fact(s) from the old memory.json into facts.db", moved)
        except Exception:
            # facts.db itself works; the import is tried again next start
            logbook.exception("longterm", "reading the old memory.json facts failed")

        _imported[0] = True

    return True


# A real "fact" is one short, plain sentence describing something
# durable about the user - not a full assistant reply. Caps length and
# rejects multi-line / in-character text so a model that ignores the
# "one short sentence" instruction in the extraction prompt can't dump
# an entire chatty reply (cat sounds, emoji, search results, etc.)
# straight into permanent memory.
_MAX_FACT_CHARS = 220
# Signs a "fact" is really a leaked piece of her reply. Not the names she
# calls you: "Ryan likes being called Senpai" is a fact, and "senpai" being
# on this list once threw it away (2026-11-15).
_VOICE_TELLS = ("mrrp", "nya~", "purring", "\U0001F63E".lower())
# *something*, which is a roleplay action ("*giggles* Of course~", a leaked
# reply) or a stressed word ("Ryan really *hates* Windows", a fact): _stars
# tells them apart. (Single asterisks only: "**favourite**" is bold.)
_STARRED = re.compile(r"(?<!\*)\*([A-Za-z][^*\n]*)\*(?!\*)")
_CODE = re.compile(r"`[^`\n]*`")
# a command, a path, a sum: an asterisk in one means something, so it stays as written
_LITERAL = re.compile(r"[/\\|=<>$]|(?:^|\s)--?\w")
# "Ryan likes tea *smiles warmly at him*": several words after the fact that say what she does
_SHE_DOES = re.compile(r"(?!(?:always|his|its|this|is|was|has|does|as|us|less)\b)[a-z]+s\s+\S")
_I_DO = re.compile(r"(?:I|I['\u2019]m|[Mm]y)\s+\S")     # "*I grin slightly*": hers wherever it is

# You asking her outright to keep something: "remember this", "remember that
# I...", "don't forget", "keep in mind", "make a note".
# "remember", typed fast: remeber, rember, remmber, rememeber.
_REMEMBER = r"re?m[ea]?m?[ea]?m?b[ae]?r"
_ASKED = re.compile(r"\b(" + _REMEMBER + r" (this|that|my|i|i'm|im|me|we|our|it)\b|"
                    r"(don'?t|dont|do not) forget\b|"
                    r"keep (this |that |it )?in mind\b|make a note\b|note (this|that) down\b)", re.I)


_ASKED_QUESTION = re.compile(r"\b(do|did|can|could|would|will|don'?t) you (still )?" + _REMEMBER + r"\b", re.I)


def asked_to_remember(text):
    """Did you ask her to keep something? (Then a turn where she didn't
    call remember_fact still gets the extraction pass.)"""
    text = str(text or "")
    if _ASKED_QUESTION.search(text) and not re.search(r"\b" + _REMEMBER + r" (this|that)\s*[:,-]", text, re.I):
        return False            # "do you remember my birthday?" asks, it doesn't tell
    return bool(_ASKED.search(text))


def status():
    """One short line for the Memory row: what's in it."""
    if not config.LONG_TERM_MEMORY_ENABLED:
        return "off"

    if not ready():
        return "facts.db can't be opened"

    active, retired = factstore.counts()
    line = f"sqlite · {active} fact{'s' if active != 1 else ''}"

    return f"{line}, {retired} retired" if retired else line


def _announce():
    """Push the current status to the header. Lazy import: ui is a
    consumer of this module, not a dependency of it."""
    try:
        import ui

        ui.set_memory(status())
    except Exception:
        pass  # headless, or the UI isn't up yet


def guest():
    """Is someone other than the owner talking (their name), for callers outside."""
    return _guest()


def _guest():
    """Someone other than the owner is talking this turn (senses/people.py): their
    name, and their facts are the ones used. None for the owner."""
    try:
        from senses import people

        return people.guest()
    except Exception:
        return None


def get_facts() -> list:
    guest = _guest()

    if guest:
        from senses import people

        return people.facts(guest)

    return factstore.active_facts() if ready() else []


# ---------------------------------------------------------------------------
# Choosing which facts to put in front of the model
#
# Every fact used to go into every system prompt. That is fine at thirty
# and wasteful at three hundred - and worse than wasteful, because a
# wall of unrelated trivia is exactly what makes a small model start
# answering questions nobody asked ("speaking of your cat...").
#
# Below the cap nothing changes and everything is sent. Above it, the
# facts that share vocabulary with what was just said are sent, plus the
# most recent few regardless - the newest facts are usually the ones
# still in play.
# ---------------------------------------------------------------------------
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "did",
    "do", "does", "for", "from", "had", "has", "have", "he", "her", "him",
    "his", "how", "i", "if", "in", "is", "it", "its", "me", "my", "not",
    "of", "on", "or", "our", "she", "so", "that", "the", "their", "them",
    "then", "there", "they", "this", "to", "was", "we", "were", "what",
    "when", "where", "which", "who", "why", "will", "with", "would",
    "you", "your", "am", "been", "being", "get", "got", "just", "like",
    "want", "need", "know", "think", "make", "let", "about",
}


def _words(text):
    return {
        word for word in re.findall(r"[a-z0-9']+", str(text).lower())
        if len(word) > 2 and word not in _STOPWORDS
    }


def relevant_facts(query, limit=None):
    """The facts worth showing for this turn, oldest first: the pinned ones
    always (the owner's, never on a guest's turn), and the rest picked."""
    chosen = _relevant(query, limit)
    if _guest() or not ready():
        return chosen
    try:
        pinned = factstore.pinned_facts()
    except Exception:
        return chosen
    missing = [f for f in pinned if f not in chosen]
    if not missing:
        return chosen
    keep = set(chosen) | set(missing)
    return [f for f in get_facts() if f in keep]


def pin_fact(phrase, on=True):
    """Pin (or unpin) a remembered fact: (fact, result) or (None, candidates).
    result is factstore.pin_row's word. The owner's facts only."""
    if _guest() or not ready():
        return None, []
    index, found = find_fact(phrase)
    if index is None:
        return None, found
    return (found, factstore.pin(found, on)), []


def _relevant(query, limit=None):
    """The facts picked for this turn by what was said, oldest first: all of
    them under the limit, by meaning, by FTS, or by shared words over it."""
    limit = limit or config.LONG_TERM_MEMORY_CONTEXT_FACTS
    _announce()  # cheap, and it catches edits made in the memory manager

    # By meaning first, when the embedding server is running and there are
    # more facts than fit - under the limit every fact travels anyway.
    # None means it couldn't (server down, request failed), and the
    # word matching below takes over exactly as before.
    facts = get_facts()

    if _guest():
        return _by_words(facts, query, limit)   # their own few facts, never the owner's

    if len(facts) > limit:
        try:
            from mind import embedmem

            chosen = embedmem.select(query, facts, limit)
        except Exception:
            chosen = None

        if chosen is not None:
            return chosen

    if ready():
        found = factstore.search(query, limit)

        if found is not None:          # None: no FTS5 here, the word ranking below does it
            return found

    return _by_words(facts, query, limit)


def _by_words(facts, query, limit):
    """Facts sharing vocabulary with the query, plus the newest few."""
    if len(facts) <= limit:
        return facts

    # The newest few always travel, relevant or not.
    keep = max(1, limit // 3)
    recent = facts[-keep:]
    candidates = facts[:-keep]

    terms = _words(query)

    if not terms:
        return facts[-limit:]

    scored = []

    for index, fact in enumerate(candidates):
        overlap = terms & _words(fact)

        if not overlap:
            continue

        # Favour the fact that says more about fewer things - a short
        # fact sharing two words beats a rambling one sharing three.
        score = len(overlap) / (1 + len(_words(fact)) ** 0.5)
        scored.append((score, index, fact))

    scored.sort(reverse=True)
    chosen = {index for _score, index, _fact in scored[:limit - keep]}

    return [f for i, f in enumerate(candidates) if i in chosen] + recent


# ---------------------------------------------------------------------------
# Editing what's remembered
#
# Adding was the only thing possible before, which meant a fact she
# misheard was permanent short of hand-editing her memory. Both of
# these take a phrase rather than an index, for the same reason
# set_reminder takes one: the model is good at repeating what was said
# and bad at bookkeeping.
# ---------------------------------------------------------------------------
# Words (stemmed) that only point at a fact: "that thing about the bakery" is about the bakery
_POINTING = {"thing", "stuff", "fact", "forget"}


def _about(text):
    """What a fact or a description is about, as stemmed words, with nobody's
    name in it: the same words recall searches on (mind/recall.py), so
    "favourite colors" meets "favourite color". Names go first, possessives
    too: "lavender is Ryan's favorite color" shares "Ryan's" with half the
    table, and matched "Ryan's Unraid dashboard is at ..." on that alone."""
    from mind import recall

    return recall._words(recall.topic(text)) - _POINTING


def find_fact(phrase):
    """The fact a loose description means: (index, fact) when it's sure,
    (None, candidates) to ask about when it isn't, (None, []) when no fact
    shares a word with it.

    Sure means one fact has more of the description's words than any other,
    and more than half of them. forget_fact deletes on it, and update_fact
    and the extractor replace on it, so a guess is asked about: "my server
    color" shares only "server" with two facts, and "my server" fits both
    of them equally (2026-12-25: it picked one, for being the shorter)."""
    facts = get_facts()

    if not facts:
        return None, []

    phrase = str(phrase or "").strip()
    lowered = phrase.lower()

    if not lowered:
        return None, []

    # An exact or containing match wins outright.
    for index, fact in enumerate(facts):
        if fact.lower() == lowered:
            return index, fact

    # Whole words only: "cat" isn't in "location", "art" isn't in "start".
    inside = re.compile(r"(?<![a-z0-9])" + re.escape(lowered) + r"(?![a-z0-9])")
    contains = [
        (index, fact) for index, fact in enumerate(facts)
        if inside.search(fact.lower())
        or re.search(r"(?<![a-z0-9])" + re.escape(fact.lower()) + r"(?![a-z0-9])", lowered)
    ]

    if len(contains) == 1:
        return contains[0]

    terms = _about(phrase)

    if not terms:
        return None, [fact for _index, fact in contains]

    shared = [(len(terms & _about(fact)), index, fact) for index, fact in enumerate(facts)]
    most = max(n for n, _index, _fact in shared)

    if not most:
        return None, []

    best = [(index, fact) for n, index, fact in shared if n == most]

    if len(best) == 1 and most * 2 > len(terms):
        return best[0]

    return None, [fact for _index, fact in best[:4]]


def forget_fact(phrase):
    """Remove one fact. Returns (removed_text, candidates).

    This really deletes, rather than retiring. "Forget that" is the one case
    where keeping a retired copy would be the opposite of what was
    asked."""
    index, found = find_fact(phrase)

    if index is None:
        return None, found

    guest = _guest()

    if guest:
        from senses import people

        return (found, []) if people.set_fact(guest, found, None) else (None, [])

    if not ready():
        return None, []

    removed = factstore.remove(found)
    if removed:
        # and out of everything else she keeps, so nothing writes it back (mind/forgetting.py)
        from mind import forgetting

        forgetting.forget(found)
    _announce()
    return (found, []) if removed else (None, [])


def confirm_fact(phrase):
    """He says a fact is right: (fact, was_unsure) or (None, candidates)."""
    index, found = find_fact(phrase)

    if index is None:
        return None, found

    if _guest() or not ready():
        return (found, False), []

    return (found, factstore.confirm(found)), []


def update_fact(phrase, replacement, since="", mistake=False):
    """Something changed: the new fact replaces the old, and the old is
    kept as history (true until `since`, when that's known). mistake=True
    is the other case, the old fact was never right (misheard, mistyped):
    it's rewritten in place, with no history of the wrong version.
    Returns (old, new) or (None, candidates)."""
    replacement = plain(replacement)

    if not _looks_like_valid_fact(replacement):
        return None, []

    index, found = find_fact(phrase)

    if index is None:
        return None, found

    guest = _guest()

    if guest:
        from senses import people

        return ((found, replacement), []) if people.set_fact(guest, found, replacement) else (None, [])

    if not ready():
        return None, []

    if replacement == found or mistake:
        # the same words (only a date to add), or a fix: in place, no history
        changed = replacement == found or factstore.update(found, replacement)
        if changed and since:
            factstore.set_since(replacement, since)
        if changed:
            factstore.confirm(replacement)          # he's just spoken to it
    else:
        changed = factstore.replace(found, replacement, since=since)
        if changed:
            logbook.info("longterm", "superseded: %r -> %r", found, replacement)

    if changed:
        _announce()
        return (found, replacement), []

    return None, []


def history(about, limit=10):
    """What's been true about this, then and now (factstore.history). The
    owner's only: a guest's facts have no history kept."""
    if _guest() or not ready():
        return []
    return factstore.history(about, limit)


def details(facts):
    """{fact: (since, until, sure)} for the ones with a real date or not
    confirmed; {} for a guest (theirs have neither)."""
    if _guest() or not ready():
        return {}
    try:
        return factstore.details(facts)
    except Exception:
        logbook.exception("longterm", "fact details failed")
        return {}


def shown(fact, detail):
    """The fact as she sees it: 'fact (since 2026-11)', 'fact (not sure)'."""
    since, until, sure = detail or ("", "", True)
    notes = []
    if since and until:
        notes.append(f"{since} to {until}")
    elif since:
        notes.append(f"since {since}")
    elif until:
        notes.append(f"until {until}")
    if not sure:
        notes.append("not sure")
    return f"{fact} ({', '.join(notes)})" if notes else fact


# what shown() puts on the end of a fact, taken back off when the model copies it
_UNSHOWN = re.compile(r"\s*\((?:not sure|since [^()]*|until [^()]*|\d{4}[^()]* to [^()]*)(?:, not sure)?\)\s*$", re.I)

UNSURE_NOTE = ("Facts marked (not sure) were picked up once in passing and never confirmed: "
               "don't state them as true. Ask when it matters; if the user says it's right, confirm_fact.\n")


def _stars(fact):
    """(the fact with the stars round its stressed words gone, whether there's
    a roleplay action in it). An action stands on its own: it opens the text,
    or follows a sentence that's finished, or it's her saying "I". Anything
    else inside a sentence is stress."""
    code = [m.span() for m in _CODE.finditer(fact)]
    literal = _LITERAL.search(fact)
    drop, at = [], 0
    while True:
        m = _STARRED.search(fact, at)
        if not m:
            break
        start, end = m.span()
        at = end
        if any(a < start < b for a, b in code):
            continue
        spaced = m.group(1)[-1].isspace()
        before, after = fact[:start].rstrip(), fact[end:]
        if spaced and after[:1].isalnum():
            at = end - 1            # "*nix and *BSD": two words with a star, not a pair
            continue
        said = before.rstrip("\"'\u201d\u2019)")          # 'it's fine." *a soft laugh*'
        done = not re.search(r"\w", said) or said[-1] in ".!?~\u2026\ufe0f" or unicodedata.category(said[-1]) == "So"
        aside = not re.search(r"\w", after) or before[-1:] in ("-", "\u2013", "\u2014")
        if done or _I_DO.match(m.group(1)) or (aside and _SHE_DOES.match(m.group(1))):
            return fact, True
        if literal:
            continue
        if spaced or fact[start - 1].isalnum() or after[:1].isalnum():
            return fact, True       # neither one cleanly: not something to rewrite
        drop += [start, end - 1]
    return "".join(c for i, c in enumerate(fact) if i not in drop), False


def plain(fact):
    """The fact as it's kept: "Ryan really *hates* Windows" without the stars."""
    return _stars(str(fact or "").strip())[0]


def _nothing(text):
    """The extractor's way of saying there's nothing to keep: NONE, or "NONE."."""
    return str(text or "").strip(" .*").upper() in ("", "NONE")


_LINK = re.compile(r"(?:https?://|www\.)\S+", re.I)


def _only_link(fact):
    """A web address with nothing saying what it's for ("https://...", "Link: https://..."):
    weeks later nobody knows why it was kept (the wiki's, 2026-12-13)."""
    rest, links = _LINK.subn(" ", str(fact or ""))
    return bool(links) and len(re.findall(r"[^\W\d_]{2,}", rest)) < 2


def _unfit(fact):
    """Why this can't be a fact, whoever says it; "" when it can."""
    if _nothing(fact):
        return "it was empty"
    if len(fact) > _MAX_FACT_CHARS:
        return f"it's too long (keep it under {_MAX_FACT_CHARS} characters, one sentence)"
    if "\n" in fact:  # a real fact is one line - multi-line means a leaked reply
        return "it's more than one line"
    if any(tell in fact.lower() for tell in _VOICE_TELLS) or _stars(fact)[1]:
        return "it reads like part of your reply, not a fact"
    if _only_link(fact):
        return "it's only a link: say what the link is for, in the same sentence"
    return ""


def why_not(fact):
    """Why add_fact would turn this fact away, in words she can repeat;
    "" when it wouldn't on these grounds (it may still be known already)."""
    fact = plain(fact)
    if _nothing(fact):
        return "it was empty"
    try:
        from mind import forgetting

        if not _guest() and forgetting.forgotten(fact):
            return ("the user asked you to forget that. Only if they've just asked for it to be "
                    "remembered again, call remember_fact with again: true")
    except Exception:
        pass
    return _unfit(fact)


def _looks_like_valid_fact(fact: str) -> bool:
    return not _unfit(plain(fact))


def add_fact(fact: str, subject: str = "", since: str = "", sure: bool = True, again: bool = False) -> bool:
    """Returns True if the fact was stored, False if rejected or already
    known - the remember_fact tool reports that back to the model."""
    fact = plain(fact)
    if not _looks_like_valid_fact(fact):
        return False
    guest = _guest()
    if guest:
        from senses import people

        return people.add_fact(guest, fact)
    if not ready():
        return False
    # No cap - permanence is the point.
    stored = factstore.add(fact, subject, since, sure=sure, again=again)
    _announce()
    return stored


def _today():
    from datetime import date

    return date.today().isoformat()


def _strip_think(text):
    """LM Studio with reasoning parsing off sends the scratchpad inline."""
    return re.sub(r"<think>.*?(</think>|$)", "", text, flags=re.IGNORECASE | re.DOTALL).strip()


def _ask_extractor(model, prompt):
    from core import lmstudio

    response = requests.post(
        LM_URL, headers=LLM_HEADERS,
        json=lmstudio.chore({"model": model,
                             "messages": [{"role": "user", "content": prompt}]},
                            max_tokens=300),
        timeout=120,
    )

    return _strip_think(response.json()["choices"][0]["message"].get("content") or "")


BEFORE = 6                  # messages before the one that asks, shown to the extractor
BEFORE_MINUTES = 120        # and no older than this: "that" is something just said


def just_before(messages):
    """The last few things said, as lines for the extractor: what "remember that" points at.
    messages: stored ones (core/history.py), without the turn that asks."""
    from datetime import datetime, timedelta

    since = (datetime.now() - timedelta(minutes=BEFORE_MINUTES)).isoformat(timespec="seconds")
    out, skip = [], False
    for m in messages[-BEFORE:]:
        text = " ".join(str(m.get("content") or "").split())
        mine = m.get("role") == "user"
        if mine:
            # the app's own lines: a start, a task or reminder it fired. "(whispers) hey" is yours
            skip = text.startswith(("(started the app)", "(A task you set", "(This is a reminder", "(These reminders"))
        if not text or skip or str(m.get("timestamp") or since) < since or m.get("role") not in ("user", "assistant"):
            continue
        guest = re.match(r"\[([^\]]{1,40})\]\s*(.+)", text) if mine else None
        who, text = guest.groups() if guest else ("User" if mine else "Assistant", text)
        most = 400 if mine else 200
        out.append(f"{who}: " + (text if len(text) <= most else text[:most] + "..."))
    return out


def _asked_prompt(user_text, answer, known_block, subject_line, before, dates, link=""):
    """What the extractor is told when you asked for something to be kept. You've decided that it
    matters, so nothing here weighs that: it finds what you meant and writes it down. (The strict
    one, with a line at the end saying you asked, said NONE to "I just wanted you to remember that
    detail": the detail was two messages up, and it was told to skip chit-chat. 2026-12-25)"""
    name, reply = config.USER_NAME, " ".join(answer.split())
    earlier = ("The conversation just before, oldest first. It's only here to show what words like \"that\" "
               "or \"this detail\" point at; don't keep anything else from it:\n" + "\n".join(before) + "\n\n") if before else ""
    return (
        f"The user{f' ({name})' if name else ''} has just asked the assistant ({config.AGENT_NAME}) to remember "
        "something. Write it down for them: the one thing they asked to have remembered, as they meant it.\n\n"
        "They have already decided it's worth keeping, whatever it is: a taste, a small detail, something "
        f"about {config.AGENT_NAME}. Don't judge that. Go by the user's words, not by what the assistant made of them. "
        "The sentence is read weeks from now without this conversation, so say plainly who and what it's about"
        + (f" (call the user {name}, and the assistant {config.AGENT_NAME})" if name else "") + ".\n\n"
        f"{known_block}{earlier}"
        f"What they said now:\nUser: {user_text}\nAssistant: {reply[:400]}\n\n"
        "Reply with exactly ONE line, in one of these forms:\n"
        "NEW | <one-word subject> | <what to remember, one short sentence>\n"
        + ("REPLACE | <the old fact, copied exactly from the list above> | <the new fact, one short sentence>   "
           "(when a listed fact is no longer true)\n"
           "CONFIRM | <a listed fact marked (not sure), copied exactly>   (when that is what they mean)\n"
           if known_block else "")
        + "NONE   (only when " + ("a listed fact already says it, or " if known_block else "")
        + "it's something to do at a certain time, a reminder)\n"
        + dates + subject_line
        + (f"\n\nYou wrote only this link: {link}\nWrite the line again with the link in a sentence that says "
           "what it's for, going by what the user said." if link else "")
    ).strip()


def _extract_fact_sqlite(model, user_text, answer, asked=False, before=(), link=""):
    """Extraction with the table in charge: the model may also notice
    that a new statement makes an old fact false.

    The old prompt could only answer "new fact" or "nothing", so "I got
    a 7900 XTX" landed *next to* "Ryan has a 6950 XT" and both got
    served forever after. Here the model gets a third verb - and the
    facts it might be contradicting are chosen by the same search the
    conversation uses, not the last 25 by age, which stops working the
    moment the table outgrows its window.

    Every parse failure degrades toward add(): the worst outcome of a
    mangled reply is the coexistence bug we already had, never a lost
    fact and never a wrongly retired one.

    before: just_before()'s lines, for a turn that asked. Returns what became
    of it, as a line for the screen (shown when you asked). link: it's been
    asked already and gave only this link.
    """
    query = " ".join([*before, user_text, answer])
    limit = 25 if asked else 12         # asked: more words to match on, and "already known" has to be right
    known = factstore.search(query, limit=limit)
    if known is None:                   # no FTS5: the same word ranking the conversation uses
        known = _by_words(factstore.active_facts(), query, limit)
    notes = factstore.details(known or [])
    known_block = ""

    if known:
        known_block = (
            "Facts already remembered that may be relevant:\n"
            + "\n".join(f"- {shown(f, notes.get(f))}" for f in known)
            + "\n\n"
        )

    used = factstore.subjects()
    subject_line = (
        "Reuse one of these subjects when it fits: " + ", ".join(used) + ". "
        if used else ""
    )

    dates = (
        "Only when the user said when it became true, end the line with "
        f"| since YYYY-MM-DD (or YYYY-MM, or YYYY; today is {_today()}). "
        "Never guess a date.\n\n"
    )

    prompt = _asked_prompt(user_text, answer, known_block, subject_line, before, dates, link) if asked else (
        "You are deciding whether to permanently remember something from "
        "this exchange. Be strict - most exchanges contain nothing worth "
        "permanently remembering. Only report a fact if it is durable and "
        "specific (identity, an explicitly stated preference, a concrete "
        "standing project or commitment) - NOT routine chit-chat.\n\n"
        f"{known_block}"
        "Reply with exactly ONE line, in one of these forms:\n"
        "NONE\n"
        "NEW | <one-word subject> | <the fact, one short sentence>\n"
        "REPLACE | <the old fact, copied exactly from the list above> | "
        "<the new fact, one short sentence>\n"
        "CONFIRM | <a listed fact marked (not sure), copied exactly>   (only when "
        "the user plainly said it's true)\n"
        f"{dates}"
        "Use REPLACE only when the exchange shows a listed fact is no "
        "longer true (something was replaced, changed, ended). If both "
        "could still be true at once, use NEW. "
        f"{subject_line}"
        "When in doubt, reply NONE.\n\n"
        f"User: {user_text}\nAssistant: {answer}"
    )

    try:
        raw = _ask_extractor(model, prompt)
    except Exception as e:
        # Never breaks the conversation, but say why in the log: a wrong
        # model name here means no fact is ever learned.
        logbook.info("longterm", "fact extraction failed: %s", e)
        return _NOT_SAVED + "the model didn't answer. " + _AGAIN

    # A reasoning model may think out loud first; the answer is the
    # last non-empty line once any <think> block is gone.
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
    lines = [l.strip() for l in raw.splitlines() if l.strip()]

    if not lines:
        logbook.info("longterm", "extractor said nothing%s", " (you asked for this one)" if asked else "")
        return _NOT_SAVED + "the model gave no answer. " + _AGAIN

    line = lines[-1]
    # What it decided, every time: a fact you asked for that never shows up
    # in /facts was invisible before this line.
    logbook.info("longterm", "extractor said%s: %s", " (you asked)" if asked else "", line[:200])

    if _nothing(line):
        return _NOT_SAVED + "it was taken as known already, or as a reminder. " + _AGAIN

    parts = [p.strip() for p in line.split("|")]
    verb = parts[0].upper()
    since = ""

    if len(parts) >= 3:                 # "| since 2026-11-14" on the end: when it became true
        m = re.match(r"(?i)since\b\s*(.*)$", parts[-1])
        # "since last week" too (dropped, not stored), but never "Since 2019 he has..."
        if m and len(parts[-1].split()) <= 3:
            since = factstore.when(m.group(1))
            parts = parts[:-1]

    if verb == "NEW" and len(parts) > 3:     # a "|" of the fact's own: "df -h | sort"
        parts = parts[:2] + [" | ".join(parts[2:])]

    # a fact copied from the list with its "(not sure)" / "(since ...)" still on
    parts = [_UNSHOWN.sub("", p) for p in parts]
    if asked and not link and verb != "CONFIRM" and _only_link(parts[-1]):
        logbook.info("longterm", "only a link, asking once more what it's for: %s", parts[-1][:200])
        return _extract_fact_sqlite(model, user_text, answer, asked, before, link=parts[-1])

    sure = bool(asked)                  # a guess from one exchange, unless he asked for it
    # Asking for a forgotten fact lifts the forget, when this message is what says it: not
    # something the extractor picked up from the ones before
    again = sure and _says_forgotten(user_text)

    if verb == "CONFIRM" and len(parts) >= 2:
        index, found = find_fact(parts[1])
        if index is not None and factstore.confirm(found):
            logbook.info("longterm", "confirmed: %r", found)
        elif index is None:
            logbook.info("longterm", "nothing to confirm matches %r", parts[1])
            return _NOT_SAVED + "it couldn't be matched to a fact. " + _AGAIN
        return f"Already in memory: {found}"

    # A guess may still retire a confirmed fact here, unlike in the daily tidy
    # (mind/reflect.py): this is the exchange where he said it changed, and
    # the old one stays under /facts retired to restore. The new one is
    # still marked not sure until it comes up again.
    if verb == "REPLACE" and len(parts) >= 3:
        old, new = parts[1], plain(parts[-1])

        if _unfit(new):
            return _not_kept(new)

        # Exact echo first; the fuzzy matcher when the model reworded
        # the old fact, which it will.
        if factstore.replace(old, new, since=since, sure=sure):
            logbook.info("longterm", "superseded: %r -> %r", old, new)
            _announce()

            return f"Saved to memory: {new}"

        index, found = find_fact(old)

        if index is not None and factstore.replace(found, new, since=since, sure=sure):
            logbook.info("longterm", "superseded: %r -> %r", found, new)
            _announce()

            return f"Saved to memory: {new}"

        return _keep(new, since=since, sure=sure, again=again)  # couldn't place the old one - degrade to coexist

    if verb == "NEW" and len(parts) >= 2:
        subject = parts[1] if len(parts) >= 3 else ""

        if len(subject.split()) > 1:  # that's a fact, not a subject
            subject = ""

        return _keep(parts[-1], subject, since, sure=sure, again=again)

    # Not in the format at all - an older-style bare fact still counts.
    # (a bare "NEW" or "CONFIRM" with nothing after it isn't a fact)
    if len(parts) == 1 and verb not in ("NEW", "REPLACE", "CONFIRM") and _looks_like_valid_fact(line):
        return _keep(line, sure=sure, again=again)

    logbook.info("longterm", "extractor reply not understood, nothing kept: %s", line[:200])
    return _NOT_SAVED + "the model's answer made no sense. " + _AGAIN


_NOT_SAVED = "Not saved to memory: "
_AGAIN = "Say it in one full sentence to try again."


def _says_forgotten(text):
    try:
        from mind import forgetting

        return forgetting.forgotten(text)
    except Exception:
        return False


def _keep(fact, subject="", since="", sure=True, again=False):
    """add_fact from the extractor, saying in the log what became of it, and
    returning that as a line for the screen.
    The reason is asked for only after it's turned away: `again` (you asked
    for it) lifts a forget that why_not would still name."""
    if add_fact(fact, subject, since, sure=sure, again=again):
        logbook.info("longterm", "kept%s: %r", "" if sure else " (not sure)", plain(fact))
        return f"Saved to memory: {plain(fact)}"
    return _not_kept(fact)


def _not_kept(fact):
    """A fact the extractor found and this turned away, in the log: nobody
    sees it otherwise."""
    why = why_not(fact)
    logbook.info("longterm", "not kept (%s): %r", why or "known already, or nothing changed", str(fact)[:300])
    if not why:
        return f"Already in memory: {plain(fact)}"
    if _unfit(plain(fact)):
        return _NOT_SAVED + why.replace("part of your reply", "part of a reply") + ". " + _AGAIN
    return _NOT_SAVED + f"you asked for this to be forgotten ({plain(fact)}). Say \"remember\" with the whole thing to bring it back."


def _extract_fact(model, user_text, answer, asked=False, before=()):
    if not _guest():
        said = _extract_fact_sqlite(model, user_text, answer, asked, before) if ready() \
            else _NOT_SAVED + "facts.db can't be opened."
        if asked:
            _show(said)
        return

    # A guest's facts (senses/people.py): the simpler new-fact-or-nothing ask.

    existing = get_facts()
    existing_block = ""
    if existing:
        existing_block = (
            "Facts already remembered (do NOT log anything that repeats "
            "or reworders any of these):\n"
            + "\n".join(f"- {f}" for f in existing[-25:])
            + "\n\n"
        )

    prompt = (
        "You are deciding whether to permanently remember something from "
        "this exchange. Be strict - most exchanges contain nothing worth "
        "permanently remembering. Only report a fact if it is durable and "
        "specific (identity, an explicitly stated preference, a concrete "
        "standing project or commitment) - NOT routine chit-chat, and NOT "
        "already covered by the existing facts below in different words.\n\n"
        f"{existing_block}"
        "If this exchange contains a genuinely new, specific, durable "
        "fact, reply with ONLY that fact as one short sentence. Otherwise "
        "reply with exactly NONE. When in doubt, reply NONE.\n\n"
        f"User: {user_text}\nAssistant: {answer}"
    )
    try:
        from core import lmstudio

        response = requests.post(
            LM_URL, headers=LLM_HEADERS,
            json=lmstudio.chore({"model": model,
                                 "messages": [{"role": "user", "content": prompt}]},
                                max_tokens=120),
            timeout=120,
        )
        result = _strip_think(response.json()["choices"][0]["message"].get("content") or "")
    except Exception as e:
        logbook.info("longterm", "fact extraction failed: %s", e)
        return  # extraction failing shouldn't ever break the conversation

    if not _nothing(result):
        _keep(result)


def _show(line):
    """What became of something you asked to have remembered, on screen: she'll say she'll
    remember it either way."""
    try:
        import ui

        ui.add_message("system", line)
    except Exception:
        pass  # headless, or the UI isn't up yet


def extract_in_background(model, user_text, answer, asked=False, before=()):
    """before: the messages just before this turn (core/history.py), for one that asked."""
    if not config.LONG_TERM_MEMORY_ENABLED:
        return
    from core import turnctx

    # The thread starts with no turn of its own: carry who was talking,
    # so a guest's fact lands in their file and not the owner's.
    speaker = turnctx.current().speaker
    before = just_before(before) if asked else []
    try:
        from senses import people

        if speaker == people.STRANGER:
            return              # nobody to keep facts for: skip the model call
    except Exception:
        pass

    def run():
        # Its own thread: a locked facts.db or a full disk here printed a
        # traceback over the screen, once per turn.
        try:
            with turnctx.begin(source="extract", private=True, speaker=speaker), \
                    factstore.acting("extractor"):
                _extract_fact(model, user_text, answer, asked, before)
        except Exception:
            logbook.exception("longterm", "fact extraction failed")
            if asked:
                _show(_NOT_SAVED + "something went wrong (see /log).")

    threading.Thread(target=run, daemon=True).start()