"""How much a reply copies her own recent replies, word for word.

2026-12-02: a scene where every reply carried the same paragraph ("I spent
all day thinking about how complex everything is, your code, your
servers..."), and the game.js stall, the same "Say no more; I'm going to
update..." turn after turn. A small model copies its own recent pattern
hard, and each copy makes the next likelier. This measures it, from the
text alone: no model call, no token data, so it reads the same for any
model on any server, and for old transcripts.

  run    the longest stretch of words in a row this reply shares with one
         of her last few replies, and which one (back: 1 = the last)
  share  how much of the reply is in shared stretches of SHARE_RUN words
         or more, from any of them: several copied sentences, each short
         of the longest, still add up

Code blocks are left out (the same code twice is the point of code), and
so is what you said in the turn: she quotes you back, that's not a rut.
On today's scene, stock phrases ran 5 to 9 words ("bites my lip softly,
eyes half-lidded"); the copied paragraphs, 28 to 30. COPIED is the line
between a habit and copying herself.
"""
import re
from difflib import SequenceMatcher

COPIED = 12          # a run this long is copying herself, not a turn of phrase
SHARE_RUN = 8        # stretches this long count toward the share
LOOK_BACK = 5        # her replies looked at, newest first
_CODE = re.compile(r"```.*?```", re.S)
_WORD = re.compile(r"[a-z0-9']+")


def words(text):
    """A reply as lowercase words, code blocks out."""
    return _WORD.findall(_CODE.sub(" ", str(text or "")).lower())


def _grams(ws, n):
    return {tuple(ws[i:i + n]) for i in range(len(ws) - n + 1)}


def measure(reply, previous, said=""):
    """{"run", "back", "text", "share"} for reply against previous (her
    earlier replies, oldest first; the last LOOK_BACK count). said: what
    you said this turn - a stretch she copied from it doesn't count."""
    mine = words(reply)
    out = {"run": 0, "back": 0, "text": "", "share": 0.0}
    if not mine:
        return out
    yours = _grams(words(said), SHARE_RUN)
    covered = [False] * len(mine)
    recent = [p for p in previous if str(p or "").strip()][-LOOK_BACK:]
    for back, earlier in enumerate(reversed(recent), 1):
        theirs = words(earlier)
        if not theirs:
            continue
        m = SequenceMatcher(None, mine, theirs, autojunk=False).find_longest_match(0, len(mine), 0, len(theirs))
        stretch = mine[m.a:m.a + m.size]
        if m.size > out["run"] and not _quoted(stretch, yours):
            out.update(run=m.size, back=back, text=" ".join(stretch))
        grams = _grams(theirs, SHARE_RUN) - yours
        for i in range(len(mine) - SHARE_RUN + 1):
            if tuple(mine[i:i + SHARE_RUN]) in grams:
                covered[i:i + SHARE_RUN] = [True] * SHARE_RUN
    out["share"] = round(sum(covered) / len(mine), 2)
    return out


def _quoted(stretch, yours):
    """A stretch made of what you said this turn: she's quoting you."""
    return len(stretch) >= SHARE_RUN and all(g in yours for g in _grams(stretch, SHARE_RUN))


def flag(m):
    """The thought log's flag for a measure, or "" when it's a habit, not a copy."""
    if m["run"] < COPIED:
        return ""
    where = "her last reply" if m["back"] == 1 else f"{m['back']} replies back"
    text = m["text"] if len(m["text"]) <= 120 else m["text"][:117] + "..."
    return (f"self-copy: {m['run']} words in a row from {where}, {round(m['share'] * 100)}% of the reply "
            f"copied: “{text}”")
