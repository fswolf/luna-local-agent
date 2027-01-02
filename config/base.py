"""Where everything is read from: config.json and agent/agent.json, and
who she is (name, personality, rules).

Part of the config package (it was one config.py); see config/__init__.py.
"""
import json
import os
from datetime import datetime as _datetime

# When this run started - config is the first thing everything imports.
# mind/reflect.py uses it to tell this session's turns from the last one's.
STARTED = _datetime.now()


# The repo folder: this file is config/base.py.
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LM_URL = "http://localhost:1234/v1/chat/completions"
SAMPLE_RATE = 16000

# ---------------------------------------------------------------------------
# Two files, two jobs.
#
#   agent/agent.json  - who she is. Name, personality, tone, traits, rules.
#   config.json       - how the machine runs. Voice, models, thresholds,
#                       timeouts, theme.
#
# They were one file, which meant tuning a VAD threshold and rewriting her
# personality were the same edit, and you couldn't share either one without
# handing over the other.
#
# config.json wins where both define a key, and agent.json is still read as
# a fallback so an install that never split them keeps working untouched.
# ---------------------------------------------------------------------------
# Before the screen is up a problem can be printed; after, print() would
# paint over it, so the log and the conversation carry it instead.
STARTED_UI = [False]


def _load_json(path, on_missing=None, strict=False):
    """Read a JSON file, or explain why not and carry on.

    A stray comma used to take the whole app down on startup with a bare
    JSONDecodeError - and hand-editing these files is the entire point of
    them being JSON, so a typo shouldn't be fatal.
    """
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return {} if on_missing is None else on_missing()
    except (json.JSONDecodeError, OSError) as error:
        if strict:
            raise ValueError(f"{os.path.basename(path)} can't be read ({error}) - "
                             "fix it first, nothing was changed") from None
        _complain(f"Couldn't read {path}: {error}. Carrying on with defaults. The file has "
                  "been left alone - fix the syntax and restart.")
        return {}
    if not isinstance(data, dict):
        if strict:
            raise ValueError(f"{os.path.basename(path)} should hold a {{...}} block, not a "
                             f"{type(data).__name__} - fix it first, nothing was changed")
        _complain(f"{path} should hold a {{...}} block, not a {type(data).__name__}. "
                  "Carrying on with defaults.")
        return {}
    return data


def _complain(text):
    if not STARTED_UI[0]:
        print(f"\n{text}\n")
        return
    try:
        from core import logbook

        logbook.warn("config", "%s", text)
        logbook.tell(text)
    except Exception:
        pass


# Her folder: the agent file, moods, memories, journal, knowledge base, saves and
# backups. agent/ in this folder, unless LUNA_AGENT_DIR names another: the desktop
# app keeps it in Documents/Luna, where people can find it. Everything that reads
# or writes her files goes through AGENT_DIR (core/config_file.py and
# plugins/_zgame.py, which don't import config, follow the same rule).
AGENT_DIR = os.path.abspath(os.path.expanduser(os.environ.get("LUNA_AGENT_DIR") or os.path.join(BASE_DIR, "agent")))
AGENT_FILE = os.path.join(AGENT_DIR, "agent.json")
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
MEMORY_FILE = os.path.join(AGENT_DIR, "memory.json")

# The user's own config folder: API keys, bot tokens and target lists that
# don't belong in the repo. ~/.config/luna on Linux and macOS, %APPDATA%\luna
# on Windows. One place defines the name; a plugin reads a file through
# config.user_file("webtriage.json") and never spells the path out.
if os.name == "nt":
    USER_DIR = os.path.abspath(os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "luna"))
else:
    USER_DIR = os.path.abspath(os.path.expanduser("~/.config/luna"))


def user_file(name):
    """A file in the user's own config folder: user_file("webtriage.json")."""
    return os.path.join(USER_DIR, str(name))


agent = _load_json(AGENT_FILE)
settings = _load_json(CONFIG_FILE)
memory = _load_json(MEMORY_FILE)


def flag(value):
    """An on/off setting as written by hand: "false", "off", "no" and "0"
    are off, as they read. bool() alone would call the text "false" on,
    which for a server that listens on the network is the wrong way round."""
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "on", "yes", "y")
    return bool(value)


def number(block, key, default, lo=None, hi=None, where="mood"):
    """A number from a settings block, as written by hand: "45m" or null
    says so and uses the default instead of stopping Luna at startup.
    Clamped to lo..hi when given."""
    raw = block.get(key, default)
    try:
        value = float(raw)
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError
    except (TypeError, ValueError):
        _complain(f"config.json: \"{where}.{key}\" should be a number, not {raw!r} - using {default}")
        value = float(default)
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def setting(key, default=None):
    """A machine setting: config.json first, then agent.json. A block
    (default {}) that's been set to something else, like null, reads as
    the default rather than breaking every .get() after it."""
    value = settings[key] if key in settings else agent.get(key, default)
    if isinstance(default, dict) and not isinstance(value, dict):
        if value is not None:
            _complain(f"config.json: \"{key}\" should be a {{...}} block, not {value!r} - using the defaults")
        return dict(default)
    return value


def _name(agent):
    return agent.get("name") or settings.get("name") or "Luna"


AGENT_NAME = _name(agent)

# Persona, kept separate from the machine settings so llm.py doesn't have
# to know which file anything came from.
PERSONALITY = agent.get("personality", "")
TONE = agent.get("tone", "")
TRAITS = agent.get("traits", [])
RULES = agent.get("rules", [])

# How her voice says the words Kokoro gets wrong ("nya" spelled out N-Y-A):
# agent.json "pronounce": {"nya": "/njˈɑ/"}, phonemes in Kokoro's own set.
# voice/speech.py sends them as Kokoro's [word](/phonemes/) override; the screen
# never sees it.
def _pronounce(agent):
    return agent.get("pronounce", {}) if isinstance(agent.get("pronounce"), dict) else {}


PRONOUNCE = _pronounce(agent)

# Who she's talking to, from agent.json's "user" block:
#
#     "user": {"name": "Shannon", "pronouns": "she/her"}
#
# Every prompt that talks about you ("when she asks", "Tell her instead")
# reads these rather than assuming. pronouns: "he", "she" or "they"
# (anything after a slash is ignored: "she/her" is "she"), or three
# words of your own, "xe/xem/xyr" - subject, object, possessive. No name
# means "the user"; no pronouns, or ones it can't read, mean he/him.
_PRONOUNS = {"he": ("he", "him", "his"), "she": ("she", "her", "her"), "they": ("they", "them", "their"),
             "it": ("it", "it", "its")}


def _three(text):
    """"he/him" or three words of your own as (they, them, their); None when it can't be read."""
    words = [w.strip().lower() for w in str(text or "").split("/") if w.strip()]
    if len(words) >= 3 and all(w.isalpha() and len(w) <= 12 for w in words[:3]):
        return tuple(words[:3])
    return _PRONOUNS.get(words[0]) if words else None


def _who(block):
    """(name, (they, them, their), understood) from the user block. understood:
    the pronouns were given and made sense - only then are they stated to her
    as yours; he/him as a fallback is just how the prompts word things."""
    block = block if isinstance(block, dict) else {}
    name = " ".join(str(block.get("name") or "").split())[:40]
    three = _three(block.get("pronouns"))
    return name, three or _PRONOUNS["he"], bool(three)


USER_NAME, (USER_THEY, USER_THEM, USER_THEIR), _USER_GAVE_PRONOUNS = _who(agent.get("user"))
USER = USER_NAME or "the user"          # the subject of a prompt line: "when {USER} asks"

# What the agent itself goes by, for an avatar that isn't a she: agent.json "pronouns",
# written the same way ("he/him", "they/them", "it/its", "xe/xem/xyr"). (they, them,
# their), or None when the file doesn't say. The prompts never assume one: they use the
# name. Said, it's told to the model once (agent_line), and it's how an action in a
# reply is read as its own clothes: *takes off his jacket* (life/clothes_words.py).
AGENT_PRONOUNS = _three(agent.get("pronouns"))


# Others in the house (senses/people.py): [{"name": "Shannon", "pronouns": "she/her"}]
def _people(agent):
    people = agent.get("people") or []
    return [p for p in people if isinstance(p, dict) and p.get("name")] if isinstance(people, list) else []


PEOPLE = _people(agent)


def user_preferences():
    """What you like, from agent.json's "user_preferences" block: what to
    call you, nicknames, things to avoid. A dict, read at each use, so an
    edit on the settings page counts from her next turn.

    Older installs kept this block in memory.json. That copy is still read
    when agent.json has none, so nobody loses theirs on update; moving it
    into agent.json is all it takes to retire it."""
    prefs = agent.get("user_preferences")
    if isinstance(prefs, dict):
        return prefs
    old = memory.get("user_preferences")      # legacy: memory.json
    return old if isinstance(old, dict) else {}


def preference_lines():
    """user_preferences as prompt lines: "favorite color: Purple",
    "nicknames: Daddy, Senpai" (a list as words, not ['Daddy', 'Senpai'])."""
    lines = []
    for key, value in user_preferences().items():
        if isinstance(value, (list, tuple)):
            value = ", ".join(str(v) for v in value if str(v).strip())
        elif isinstance(value, dict):
            value = ", ".join(f"{k}: {v}" for k, v in value.items())
        value = " ".join(str(value).split())
        if value:
            lines.append(f"{str(key).replace('_', ' ')}: {value}")
    return lines


def user_line():
    """The system prompt's line on who she's talking to, or '' when
    agent.json says nothing about them."""
    if not USER_NAME and not _USER_GAVE_PRONOUNS:
        return ""
    who = USER_NAME or "the user"
    if not _USER_GAVE_PRONOUNS:
        return f"You're talking with {who}.\n"
    return f"You're talking with {who} ({USER_THEY}/{USER_THEM}/{USER_THEIR}).\n"


def agent_line():
    """The system prompt's line on what the agent goes by, or '' when agent.json doesn't say."""
    return f"Your own pronouns are {'/'.join(AGENT_PRONOUNS)}.\n" if AGENT_PRONOUNS else ""


def apply_agent(data):
    """agent.json again, after it was edited while she runs (the settings
    page): her name, persona, pronunciations, who you are and who else
    lives here, from her next turn. Changes this module's values (what
    user_line() reads) and the config namespace's (what everything else
    reads as config.X), the same way the first-start setup applies yours."""
    import config as namespace

    # in place, never empty in between: other threads read it as config.agent
    for key in [k for k in agent if k not in data]:
        agent.pop(key, None)
    agent.update(data)
    name, (they, them, their), gave = _who(agent.get("user"))
    values = {"AGENT_NAME": _name(agent), "PERSONALITY": agent.get("personality", ""),
              "TONE": agent.get("tone", ""), "TRAITS": agent.get("traits", []), "RULES": agent.get("rules", []),
              "PRONOUNCE": _pronounce(agent), "PEOPLE": _people(agent), "AGENT_PRONOUNS": _three(agent.get("pronouns")),
              "USER_NAME": name, "USER_THEY": they, "USER_THEM": them, "USER_THEIR": their,
              "_USER_GAVE_PRONOUNS": gave, "USER": name or "the user"}
    for key, value in values.items():
        globals()[key] = value
        if not key.startswith("_"):
            setattr(namespace, key, value)


GENERATION = setting("generation", {})
