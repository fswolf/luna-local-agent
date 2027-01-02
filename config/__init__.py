"""Every setting, as one namespace: config.LM_URL, config.MOOD_ENABLED...

config.json (how the machine runs) and agent/agent.json (who she is) are
read once, at import, into the constants below. The sections that compute
them are separate files, one job each:

  base.py         where things are read from, and her persona
  server.py       the model server, embeddings, reranking
  voice.py        the TTS server and her voice
  desk.py         the control socket, the TUI and its theme
  listening.py    speech-to-text, voice activity, barge-in, the wake word
  abilities.py    logging, vision, the desktop, tool switches, knowledge, ComfyUI, the camera
  moods.py        her moods
  permissions.py  what needs asking: email, files, job folders, the clipboard
  chat.py         plugins and the shared stream-chat policy
  mind.py         history, memory, the thought log, adaptive thinking, lessons, skills...
  portrait.py     her portrait, MCP servers, the live monitor
  actions.py      tool calling, alarms, reminders, the shell, the web

This file is the namespace itself. Every section's values are pulled in
here, in that order, and the functions that run later - /set (current,
save_setting), plugin_settings - live here too, so the value they read or
change is the one everyone else reads as config.X. Read settings as
config.X (or `from config import X` for ones that never change at run
time); never from a section module, which keeps its import-time value.
"""
import json
import os
import re

from .base import *  # noqa: F401,F403
from .server import *  # noqa: F401,F403
from .voice import *  # noqa: F401,F403
from .desk import *  # noqa: F401,F403
from .listening import *  # noqa: F401,F403
from .abilities import *  # noqa: F401,F403
from .moods import *  # noqa: F401,F403
from .permissions import *  # noqa: F401,F403
from .chat import *  # noqa: F401,F403
from .mind import *  # noqa: F401,F403
from .portrait import *  # noqa: F401,F403
from .actions import *  # noqa: F401,F403
from .base import CONFIG_FILE, _load_json, settings  # noqa: F401 - used below
from .chat import CHAT_CONTEXT_LINES, CHAT_COOLDOWN_SECONDS, CHAT_MAX_MESSAGE_CHARS, CHAT_TOOLS  # noqa: F401
from .chat import CHAT_USER_COOLDOWN_SECONDS, _plugins_cfg  # noqa: F401


# -------------------------
# Plugins: each one's settings at run time
# -------------------------
def plugin_settings(name):
    """One plugin's settings, over the shared chat defaults.

    Merged rather than either/or so a chat plugin gets the limits for
    free and overrides only what is genuinely its own - a channel name,
    a list of bots to ignore.
    """
    merged = {
        "tools": list(CHAT_TOOLS),
        "cooldown_seconds": CHAT_COOLDOWN_SECONDS,
        "user_cooldown_seconds": CHAT_USER_COOLDOWN_SECONDS,
        "max_message_chars": CHAT_MAX_MESSAGE_CHARS,
        "context_lines": CHAT_CONTEXT_LINES,
    }

    block = _plugins_cfg.get(name)

    if isinstance(block, dict):
        merged.update(block)

    return merged


def set_plugin_enabled(name, on):
    """Remember that a plugin was switched on, for next launch."""
    _store(f"plugins.{name}.enabled", bool(on))

    block = _plugins_cfg.setdefault(name, {})

    if isinstance(block, dict):
        block["enabled"] = bool(on)


# ---------------------------------------------------------------------------
# Changing settings from the terminal
#
# Every value above is read once at import and copied into a constant,
# which is fast and simple and means nothing can be changed at runtime.
# That's fine for most of them - you don't retune a Whisper model size
# mid-conversation - but it's wrong for the handful you actually tune by
# ear, where the loop is "change it, say something, listen, change it
# again" and a restart each time makes it useless.
#
# So: the ones worth tuning live are listed here by their dotted path in
# config.json, and the modules that use them read config.<NAME> at call
# time rather than importing the value. Everything else saves to the file
# and waits for a restart, which /set says plainly.
# ---------------------------------------------------------------------------
SETTINGS = {
    # path in config.json          constant        applies without a restart
    "generation.max_tokens":      (None,                           False),
    "generation.reasoning":       (None,                           False),

    "stt.mode":                   ("STT_MODE",                     True),
    "stt.vad_threshold":          ("STT_VAD_THRESHOLD",            True),
    "stt.sensitivity":            ("STT_SENSITIVITY",              True),
    "stt.silence_seconds":        ("STT_SILENCE_SECONDS",          True),
    "stt.max_seconds":            ("STT_MAX_SECONDS",              True),
    "stt.manual_max_seconds":     ("STT_MANUAL_MAX_SECONDS",       True),
    "stt.live_text":              ("STT_LIVE_TEXT",                True),
    "stt.no_speech_timeout":      ("STT_NO_SPEECH_TIMEOUT",        True),
    "stt.settle_seconds":         ("STT_SETTLE_SECONDS",           True),
    "stt.send_audio":             ("STT_SEND_AUDIO",               True),
    "stt.audio_max_seconds":      ("STT_AUDIO_MAX_SECONDS",        True),
    "stt.barge_in":               ("STT_BARGE_IN",                 True),
    "stt.barge_in_seconds":       ("STT_BARGE_IN_SECONDS",         True),
    "stt.barge_in_margin":        ("STT_BARGE_IN_MARGIN",          True),
    "stt.barge_in_boost":         ("STT_BARGE_IN_BOOST",           True),
    "stt.vad":                    ("STT_VAD",                      False),
    "stt.model":                  ("STT_MODEL",                    False),
    "stt.language":               ("STT_LANGUAGE",                 False),

    "tts.enabled":                ("TTS_ENABLED",                  True),
    "tts.speed":                  ("TTS_SPEED",                    True),
    "tts.volume":                 ("TTS_VOLUME",                   True),
    "tts.player":                 ("TTS_PLAYER",                   True),
    "tts.latency":                ("TTS_LATENCY",                  True),
    "tts.pitch":                  ("TTS_PITCH",                    True),
    "tts.strip_tilde":            ("TTS_STRIP_TILDE",              True),
    # Live now, where it used to need a restart: voice/speech.py reads
    # config.VOICE per request rather than importing the value, so
    # /voice can audition a blend while she's mid-conversation. The
    # name goes to the server untouched and the server resolves it -
    # nothing here needs to know what a blend is.
    "voice":                      ("VOICE",                        True),
    "tts.url":                    ("TTS_URL",                      False),
    "tts.provider":               ("TTS_PROVIDER",                 False),
    "tts.openai.model":           ("TTS_OPENAI_MODEL",             True),
    "tts.elevenlabs.voice_id":    ("ELEVENLABS_VOICE_ID",          True),
    "tts.elevenlabs.model":       ("ELEVENLABS_MODEL",             True),
    "tts.elevenlabs.stability":   ("ELEVENLABS_STABILITY",         True),
    "tts.elevenlabs.similarity_boost": ("ELEVENLABS_SIMILARITY",   True),

    "ui.mouse":                   ("UI_MOUSE",                     True),
    "ui.theme":                   ("UI_THEME",                     True),

    "logging.enabled":            ("LOG_ENABLED",                  False),
    "logging.level":              ("LOG_LEVEL",                    False),

    "vision.enabled":             ("VISION_ENABLED",               True),
    "vision.scale":               ("VISION_SCALE",                 True),
    "knowledge.enabled":          ("KNOWLEDGE_ENABLED",            True),
    "knowledge.folders":          ("KNOWLEDGE_FOLDERS",            True),
    "knowledge.auto":             ("KNOWLEDGE_AUTO",               True),
    "knowledge.auto_passages":    ("KNOWLEDGE_AUTO_PASSAGES",      True),
    "knowledge.min_score":        ("KNOWLEDGE_MIN_SCORE",          True),
    "knowledge.summaries":        ("KNOWLEDGE_SUMMARIES",          True),

    "comfyui.url":                ("COMFY_URL",                    True),

    "camera.device":              ("CAMERA_DEVICE",                True),
    "camera.width":               ("CAMERA_WIDTH",                 True),
    "camera.warmup":              ("CAMERA_WARMUP",                True),
    "camera.before":              ("CAMERA_BEFORE",                True),
    "camera.after":               ("CAMERA_AFTER",                 True),
    "camera.presence.enabled":    ("PRESENCE_ENABLED",             True),
    "camera.presence.fps":        ("PRESENCE_FPS",                 True),
    "camera.presence.greet":      ("PRESENCE_GREET",               True),
    "camera.presence.greet_after_minutes": ("PRESENCE_GREET_AFTER", True),
    "camera.presence.look":       ("PRESENCE_LOOK",                True),
    "camera.presence.quiet":      ("PRESENCE_QUIET",               True),
    "camera.presence.quiet_after_minutes": ("PRESENCE_QUIET_AFTER", True),
    "camera.presence.recognise":  ("PRESENCE_RECOGNISE",           True),
    "camera.presence.match":      ("PRESENCE_MATCH",               True),
    "people.voice":               ("PEOPLE_VOICE",                 True),
    "station.enabled":            ("STATION_ENABLED",              True),
    "station.port":               ("STATION_PORT",                 False),
    "people.voice_match":         ("PEOPLE_VOICE_MATCH",           True),
    "people.face_check":          ("PEOPLE_FACE_CHECK",            True),
    "people.face_check_minutes":  ("PEOPLE_FACE_CHECK_MINUTES",    True),
    "people.face_check_seconds":  ("PEOPLE_FACE_CHECK_SECONDS",    True),

    "desktop.enabled":            ("DESKTOP_ENABLED",              True),
    "desktop.clipboard":          ("DESKTOP_CLIPBOARD",            True),

    "mood.enabled":               ("MOOD_ENABLED",                 True),
    "mood.warmth":                ("MOOD_WARMTH",                  True),
    "mood.recovery":              ("MOOD_RECOVERY",                True),
    "mood.voice":                 ("MOOD_VOICE",                   True),
    "mood.affection":             ("MOOD_AFFECTION",               True),
    "mood.intensity":             ("MOOD_INTENSITY",               True),
    "mood.hurt":                  ("MOOD_HURT",                    True),
    "mood.forgive":               ("MOOD_FORGIVE",                 True),
    "mood.settle_minutes":        ("MOOD_SETTLE_MINUTES",          True),
    "mood.arousal_minutes":       ("MOOD_AROUSAL_MINUTES",         True),
    "mood.arousal_build":         ("MOOD_AROUSAL_BUILD",           True),
    "mood.put_off_minutes":       ("MOOD_PUT_OFF_MINUTES",         True),
    "mood.prompt":                ("MOOD_PROMPT",                  True),
    "mood.face":                  ("MOOD_FACE",                    True),
    "mood.gestures":              ("MOOD_GESTURES",                True),
    "mood.emotes":                ("MOOD_EMOTES",                  True),
    "mood.walk_away":             ("MOOD_WALK_AWAY",               True),
    "mood.walk_away_after":       ("MOOD_WALK_AWAY_AFTER",         True),
    "mood.walk_away_minutes":     ("MOOD_WALK_AWAY_MINUTES",       True),

    "email.enabled":              ("EMAIL_ENABLED",                True),
    "email.send":                 ("EMAIL_SEND",                   True),
    "email.max":                  ("EMAIL_MAX",                    True),

    "files.enabled":              ("FILES_ENABLED",                True),
    "files.read":                 ("FILES_READ",                   True),
    "files.write":                ("FILES_WRITE",                  True),
    "files.approval_timeout":     ("FILES_APPROVAL_TIMEOUT",       True),
    "files.office_folder":        ("FILES_OFFICE_FOLDER",          True),
    "calendar.write":             ("CALENDAR_WRITE",               True),

    # Shared by every chat plugin. A plugin's own keys - channels,
    # account ids - are edited in config.json; these are the ones worth
    # turning mid-stream.
    #
    # Marked live, though a ChatRoom copies them when it is built - so
    # "live" here means the next /<plugin> off, /<plugin> on picks them
    # up, rather than a whole restart. Saying "needs a restart" when
    # toggling the plugin is enough sends people the long way round.
    "plugins.chat.cooldown_seconds":      ("CHAT_COOLDOWN_SECONDS",      True),
    "plugins.chat.user_cooldown_seconds": ("CHAT_USER_COOLDOWN_SECONDS", True),
    "plugins.chat.context_lines":         ("CHAT_CONTEXT_LINES",         True),
    "plugins.chat.max_message_chars":     ("CHAT_MAX_MESSAGE_CHARS",     True),

    "wake_word.enabled":          ("WAKE_WORD_ENABLED",            False),
    "wake_word.model":            ("WAKE_WORD_MODEL",              False),
    "wake_word.threshold":        ("WAKE_WORD_THRESHOLD",          True),
    "wake_word.follow_up_seconds": ("WAKE_WORD_FOLLOW_UP_SECONDS", True),

    "tools.enabled":              ("TOOLS_ENABLED",                False),
    "tools.max_rounds":           ("MAX_TOOL_ROUNDS",              True),
    "tools.roleplay":             ("TOOLS_ROLEPLAY",               True),
    "tools.routing":              ("TOOLS_ROUTING",                True),
    "tools.route_groups":         ("TOOLS_ROUTE_GROUPS",           True),
    "tools.sticky_turns":         ("TOOLS_STICKY_TURNS",           True),
    "tools.notify_asks":          ("TOOLS_NOTIFY_ASKS",            True),

    "weather.location":           ("WEATHER_LOCATION",             True),
    "weather.units":              ("WEATHER_UNITS",                True),
    "network_map.enabled":        ("NETMAP_ENABLED",               True),
    "network_map.every":          ("NETMAP_EVERY",                 True),
    "network_map.idle_minutes":   ("NETMAP_IDLE_MINUTES",          True),
    "network_map.alert":          ("NETMAP_ALERT",                 True),
    "network_map.keep_days":      ("NETMAP_KEEP_DAYS",             True),
    "network_map.subnets":        ("NETMAP_SUBNETS",               True),
    "network_map.sweep":          ("NETMAP_SWEEP",                 True),
    "network_map.sweep_per_look": ("NETMAP_SWEEP_PER_LOOK",        True),
    "network_map.watch_every":    ("NETMAP_WATCH_EVERY",           True),
    "shell.enabled":              ("SHELL_ENABLED",                True),
    "shell.timeout":              ("SHELL_TIMEOUT",                True),
    "shell.max_output_chars":     ("SHELL_MAX_OUTPUT",             True),
    "shell.sudo":                 ("SHELL_SUDO",                   True),

    "web_search.enabled":         ("WEB_SEARCH_ENABLED",           True),
    "web_search.max_results":     ("WEB_SEARCH_MAX_RESULTS",       True),
    "web_search.engines":         ("WEB_SEARCH_ENGINES",           True),
    "web_search.fetch_pages":     ("PAGE_FETCH_ENABLED",           True),
    "web_search.page_max_chars":  ("PAGE_MAX_CHARS",               True),
    "web_search.allow_local":     ("PAGE_ALLOW_LOCAL",             True),
    "web_search.research_pages":  ("RESEARCH_PAGES",               True),
    "web_search.research_max_chars": ("RESEARCH_MAX_CHARS",        True),

    "reminders.enabled":          ("REMINDERS_ENABLED",            True),

    "alarms.enabled":             ("ALARMS_ENABLED",               True),
    "alarms.volume":              ("ALARM_VOLUME",                 True),
    "alarms.repeats":             ("ALARM_REPEATS",                True),
    "alarms.gap_seconds":         ("ALARM_GAP_SECONDS",            True),
    "alarms.snooze_minutes":      ("ALARM_SNOOZE_MINUTES",         True),
    "alarms.tone":                ("ALARM_TONE",                   True),

    "history.max_raw_messages":   ("MAX_RAW_MESSAGES",             True),
    "history.summarize_chunk":    ("SUMMARIZE_CHUNK",              True),
    "history.summary_max_chars":  ("SUMMARY_MAX_CHARS",            True),
    "history.transcript":         ("TRANSCRIPT_ENABLED",           True),
    "history.auto_scale":         ("HISTORY_AUTO_SCALE",           True),
    "history.scale_cap":          ("HISTORY_SCALE_CAP",            True),
    "history.scale_from":          ("HISTORY_SCALE_FROM",           True),
    "history.scale_prompt_reserve": ("HISTORY_SCALE_PROMPT",         True),
    "history.scale_results_reserve": ("HISTORY_SCALE_RESULTS",        True),
    "history.scale_use":           ("HISTORY_SCALE_USE",            True),
    "history.scale_summary_share": ("HISTORY_SCALE_SUMMARY_SHARE",  True),
    "history.scale_message_tokens": ("HISTORY_SCALE_MESSAGE_TOKENS", True),
    "history.scale_summary_cap":   ("HISTORY_SCALE_SUMMARY_CAP",    True),

    "long_term_memory.enabled":   ("LONG_TERM_MEMORY_ENABLED",     True),
    "long_term_memory.context_facts": ("LONG_TERM_MEMORY_CONTEXT_FACTS", True),
    "long_term_memory.pinned_max": ("LONG_TERM_MEMORY_PINNED_MAX", True),

    "llm.stable_prompt":          ("LLM_STABLE_PROMPT",            True),

    "thoughts.enabled":           ("THOUGHTS_ENABLED",             True),
    "thoughts.max_records":       ("THOUGHTS_MAX_RECORDS",         True),
    "thoughts.token_probs":       ("THOUGHTS_TOKEN_PROBS",         True),

    "adaptive.enabled":           ("ADAPTIVE_ENABLED",             True),
    "adaptive.first_budget":      ("ADAPTIVE_FIRST_BUDGET",        True),
    "adaptive.job_budget":        ("ADAPTIVE_JOB_BUDGET",          True),
    "adaptive.deep_budget":       ("ADAPTIVE_DEEP_BUDGET",         True),
    "adaptive.rethink_below":     ("ADAPTIVE_RETHINK_BELOW",       True),
    "adaptive.min_gain":          ("ADAPTIVE_MIN_GAIN",            True),
    "adaptive.speak_corrections": ("ADAPTIVE_SPEAK_CORRECTIONS",   True),
    "adaptive.mode":              ("ADAPTIVE_MODE",                True),
    "adaptive.votes":             ("ADAPTIVE_VOTES",               True),
    "adaptive.hold_speech":       ("ADAPTIVE_HOLD_SPEECH",         True),
    "grounding.enabled":          ("GROUNDING_ENABLED",            True),
    "grounding.mode":             ("GROUNDING_MODE",               True),
    "grounding.hedge_line":       ("GROUNDING_HEDGE_LINE",         True),
    "adaptive.follow_through":    ("FOLLOW_THROUGH",               True),

    "self.lessons":               ("SELF_LESSONS",                 True),
    "self.lessons_to_examples":   ("SELF_LESSONS_TO_EXAMPLES",     True),
    "self.lessons_in_prompt":     ("SELF_LESSONS_IN_PROMPT",       True),
    "self.max_lessons":           ("SELF_MAX_LESSONS",             True),
    "self.reflect_every_hours":   ("SELF_REFLECT_HOURS",           True),
    "self.dream_hours":           ("SELF_DREAM_HOURS",             True),
    "self.episodes":              ("SELF_EPISODES",                True),
    "self.episodes_in_prompt":    ("SELF_EPISODES_IN_PROMPT",      True),
    "self.idle_minutes":          ("SELF_IDLE_MINUTES",            True),
    "self.tidy_facts":            ("SELF_TIDY_FACTS",              True),
    "self.calibration":           ("SELF_CALIBRATION",             True),
    "self.hedge_below":           ("SELF_HEDGE_BELOW",             True),
    "self.hedge_line":            ("SELF_HEDGE_LINE",              True),
    "self.greet":                 ("SELF_GREET",                   True),
    "self.skills":                ("SELF_SKILLS",                  True),
    "self.skills_in_prompt":      ("SELF_SKILLS_IN_PROMPT",        True),
    "self.max_skills":            ("SELF_MAX_SKILLS",              True),
    "self.projects":              ("SELF_PROJECTS",                True),
    "self.projects_in_prompt":    ("SELF_PROJECTS_IN_PROMPT",      True),
    "self.work_steps":            ("SELF_WORK_STEPS",              True),
    "self.work_rounds":           ("SELF_WORK_ROUNDS",             True),
    "self.work_idle_seconds":     ("SELF_WORK_IDLE_SECONDS",       True),
    "self.work_stuck":            ("SELF_WORK_STUCK",              True),
    "self.work_check_timeout":    ("SELF_WORK_CHECK_TIMEOUT",      True),
    "self.work_step_minutes":     ("SELF_WORK_STEP_MINUTES",       True),
    "self.work_review":           ("SELF_WORK_REVIEW",             True),
    "self.work_learning":         ("SELF_WORK_LEARNING",           True),
    "self.pages":                 ("SELF_PAGES",                   True),
    "self.pages_in_prompt":       ("SELF_PAGES_IN_PROMPT",         True),
    "self.profiles":              ("SELF_PROFILES",                True),
    "self.conclusions":           ("SELF_CONCLUSIONS",             True),
    "self.free_time":             ("SELF_FREE_TIME",               True),
    "self.free_time_every":       ("SELF_FREE_TIME_EVERY",         True),
    "self.free_time_choices":     ("SELF_FREE_TIME_CHOICES",       True),
    "self.journal_in_prompt":     ("SELF_JOURNAL_IN_PROMPT",       True),
    "self.free_time_project":     ("SELF_FREE_TIME_PROJECT",       True),
    "situation.enabled":          ("SITUATION_ENABLED",            True),
    "situation.clock":            ("SITUATION_CLOCK",              True),
    "music.url":                  ("MUSIC_URL",                    True),
    "music.after":                ("MUSIC_AFTER",                  True),
    "music.seconds":              ("MUSIC_SECONDS",                True),
    "music.dance":                ("MUSIC_DANCE",                  True),
    "music.rave":                 ("MUSIC_RAVE",                   True),
    "music.folder":               ("MUSIC_FOLDER",                 True),
    "music.volume":               ("MUSIC_VOLUME",                 True),
    "music.duck":                 ("MUSIC_DUCK",                   True),

    "portrait.model":             ("PORTRAIT_MODEL",               True),
    "portrait.browser":           ("PORTRAIT_BROWSER",             True),
    "portrait.size":              ("PORTRAIT_SIZE",                True),
    "portrait.frame":             ("PORTRAIT_FRAME",               True),
    "portrait.background":        ("PORTRAIT_BACKGROUND",          True),
    "portrait.scene":             ("PORTRAIT_SCENE",               True),
    "portrait.match_light":       ("PORTRAIT_MATCH_LIGHT",         True),
    "portrait.room_shadow":       ("PORTRAIT_ROOM_SHADOW",         True),
    "portrait.room_shadow_darkness": ("PORTRAIT_ROOM_SHADOW_DARKNESS", True),
    "portrait.jiggle":            ("PORTRAIT_JIGGLE",              True),
    "portrait.touch_talk":        ("PORTRAIT_TOUCH_TALK",          True),
    "portrait.dozing.enabled":    ("PORTRAIT_DOZING",              True),
    "portrait.dozing.from":       ("PORTRAIT_DOZING_FROM",         True),
    "portrait.dozing.to":         ("PORTRAIT_DOZING_TO",           True),
    "portrait.dozing.after":      ("PORTRAIT_DOZING_AFTER",        True),
    "portrait.dozing.minutes":    ("PORTRAIT_DOZING_MINUTES",      True),
    "portrait.sticky_notes":      ("PORTRAIT_STICKY_NOTES",        True),
    "portrait.touch_talk_cooldown": ("PORTRAIT_TOUCH_TALK_COOLDOWN", True),
    "portrait.hologram.enabled":  ("PORTRAIT_HOLOGRAM_ENABLED",    True),
    "portrait.lights.enabled":    ("PORTRAIT_LIGHTS_ENABLED",      True),
    "portrait.lights.color":      ("PORTRAIT_LIGHTS_COLOR",        True),
    "portrait.lights.brightness": ("PORTRAIT_LIGHTS_BRIGHTNESS",   True),
    "portrait.lights.voice":      ("PORTRAIT_LIGHTS_VOICE",        True),
    "portrait.lights.private":    ("PORTRAIT_LIGHTS_PRIVATE",      True),
    "portrait.lights.style":      ("PORTRAIT_LIGHTS_STYLE",        True),
    "portrait.gestures":          ("PORTRAIT_GESTURES",            True),
    "portrait.chat_gestures":     ("PORTRAIT_CHAT_GESTURES",       True),
    "portrait.meaning_margin":    ("PORTRAIT_MEANING_MARGIN",      True),
    "portrait.gestures_offered":  ("PORTRAIT_GESTURES_OFFERED",    True),
    "portrait.clothes":           ("PORTRAIT_CLOTHES",             True),
    "portrait.sounds":            ("PORTRAIT_SOUNDS",              True),
    "portrait.sound_volume":      ("PORTRAIT_SOUND_VOLUME",        True),
}

_TRUE = ("1", "true", "yes", "on", "y")
_FALSE = ("0", "false", "no", "off", "n")


def current(path):
    """The value in effect right now, whatever file it came from."""
    name = SETTINGS.get(path, (None, False))[0]

    if name and name in globals():
        return globals()[name]

    if path.startswith("nightstand."):
        from life import nightstand               # portrait/nightstand.json, not config.json

        return nightstand.setting(path)

    node = settings

    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None

        node = node[part]

    return node


def _stored(path):
    """The value as it sits in config.json, or None if it isn't there.

    Preferred over the live constant when deciding a type: config.py
    wraps most numbers in float(), so "60" in the file becomes 60.0 in
    memory and writing that back turns every integer setting into a
    decimal for no reason.
    """
    node = settings

    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None

        node = node[part]

    return node


def _coerce(path, raw):
    """_typed(), refusing numbers nothing can use: inf, NaN, 1e999. Those
    parse as floats and used to be saved, then raised OverflowError the
    first time something slept, waited or counted with them."""
    import math

    value = _typed(path, raw)
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{path} needs an ordinary number, not {raw!r}")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) > 1e12:
        raise ValueError(f"{path}: {raw!r} is far too big to mean anything here")
    return value


def _typed(path, raw):
    """Turn terminal text into the type the setting already has.

    What the setting is (config/schema.py) decides first: a list is
    comma-separated words, a choice must be one of its values, a nested
    block can't be typed on one line. Without an entry there, the value
    already in the file (or in effect) decides, as it always did.
    """
    if not isinstance(raw, str):
        return raw

    from .schema import SCHEMA

    entry = SCHEMA.get(path)
    kind = entry[0] if entry else None
    text = raw.strip()

    if kind == "dict":
        raise ValueError(f"{path} is a nested block - edit it in config.json")

    if kind == "list":
        return [part.strip() for part in text.split(",") if part.strip()]

    if kind == "choice" and len(entry) > 2 and entry[2]:
        for choice in entry[2]:
            if text.lower() == str(choice).lower():
                return choice

        raise ValueError(f"{path} is one of {', '.join(map(str, entry[2]))}, not {raw!r}")

    existing = _stored(path)

    if existing is None:
        existing = current(path)

    # Nothing to go by in the file yet: the schema's kind stands in, so a
    # first-time setting doesn't get saved as text.
    if existing is None or isinstance(existing, str):
        existing = {"bool": False, "int": 0, "float": 0.0}.get(kind, existing)

    if isinstance(existing, bool):
        if text.lower() in _TRUE:
            return True
        if text.lower() in _FALSE:
            return False

        raise ValueError(f"{path} is on/off - say true or false, not {raw!r}")

    if path == "portrait.frame":
        if text.lower() not in ("bust", "full", "face"):
            raise ValueError(f"portrait.frame is bust, full or face, not {raw!r}")
        return text.lower()

    if path == "portrait.background":
        return background_value(text)

    if path == "portrait.scene":
        if text.lower() not in ("2d", "3d"):
            raise ValueError(f"portrait.scene is 2d or 3d, not {raw!r}")
        return text.lower()

    if path == "portrait.lights.color":
        word = text.strip().lower()
        if word in ("", "mood", "default"):
            return ""
        if word == "own" or re.fullmatch(r"#[0-9a-f]{6}", word):
            return word
        raise ValueError(f"portrait.lights.color is mood (empty), own, or a colour like #ff4fb4, not {raw!r}")

    if path == "portrait.lights.brightness":
        try:
            return max(0.0, min(2.0, float(text)))
        except ValueError:
            raise ValueError(f"{path} is a number from 0 to 2 - {raw!r} isn't one") from None

    if path in ("portrait.match_light", "portrait.jiggle", "portrait.room_shadow_darkness"):
        try:
            return max(0.0, min(1.0, float(text)))
        except ValueError:
            raise ValueError(f"{path} is a number from 0 to 1 - {raw!r} isn't one") from None

    if path == "camera.device":   # a number, a /dev path or a URL
        return int(text) if text.lstrip("-").isdigit() else text

    if isinstance(existing, int) and not isinstance(existing, bool):
        try:
            number = float(text)
        except ValueError:
            raise ValueError(f"{path} is a number - {raw!r} isn't one") from None

        # Keep it an int if it still is one, so config.json doesn't
        # gain a decimal point every time you touch it.
        return int(number) if number.is_integer() else number

    if isinstance(existing, float):
        try:
            return float(text)
        except ValueError:
            raise ValueError(f"{path} is a number - {raw!r} isn't one") from None

    return text


BACKGROUND_TYPES = (".png", ".jpg", ".jpeg", ".webp")


def _pictures(folder):
    """The pictures in a folder, by file name (none if it isn't there)."""
    try:
        return sorted(f for f in os.listdir(folder)
                      if f.lower().endswith(BACKGROUND_TYPES) and not f.startswith("."))
    except OSError:
        return []


def backgrounds():
    """The pictures in portrait/backgrounds/, by file name."""
    return _pictures(os.path.join(BASE_DIR, "portrait", "backgrounds"))


def seasonal_backgrounds():
    """The pictures in portrait/backgrounds/seasonal/ (winter-day.png, halloween-night.png ...)."""
    return _pictures(os.path.join(BASE_DIR, "portrait", "backgrounds", "seasonal"))


def room():
    """The 3D room (portrait.scene 3d): None without portrait/room/room.glb, else
    its version (the file's time, so a re-export isn't cached), the window views
    in textures/window/ (picked by date and time like seasonal backgrounds) and
    the pictures in img/ for the frame on the wall, and the decorations in
    seasonal/ (christmas.glb, halloween.glb ...: picked by date the same way)."""
    folder = os.path.join(BASE_DIR, "portrait", "room")
    try:
        version = int(os.path.getmtime(os.path.join(folder, "room.glb")))
    except OSError:
        return None
    return {"v": version, "windows": _pictures(os.path.join(folder, "textures", "window")),
            "pictures": _pictures(os.path.join(folder, "img")), "decor": _decor(os.path.join(folder, "seasonal"))}


def _decor(folder):
    """The decoration sets in portrait/room/seasonal/, by file name."""
    try:
        return sorted(f for f in os.listdir(folder) if f.lower().endswith(".glb") and not f.startswith("."))
    except OSError:
        return []


def background_value(text):
    """portrait.background, checked: "" (her usual gradient), "none"
    (see-through), a #rgb / #rrggbb colour, or a picture that's really in
    portrait/backgrounds/ - never a path."""
    text = str(text or "").strip()
    low = text.lower()
    if low in ("", "default"):
        return ""
    if low in ("none", "transparent", "see-through"):
        return "none"
    if low in ("seasonal", "seasons"):
        return "seasonal"
    if re.fullmatch(r"#[0-9a-f]{3}([0-9a-f]{3})?", low):
        return low
    if text in backgrounds():
        return text
    raise ValueError(f"portrait.background is default, none, seasonal, a colour like #1a1025, or a picture in "
                     f"portrait/backgrounds/ ({', '.join(backgrounds()) or 'none there yet'}), not {text!r}")


def save_setting(path, raw):
    """Write one dotted key into config.json, and apply it if it can be.

    Returns (value, applied_now). Raises ValueError for an unknown key or
    a value of the wrong shape, so /set can say what went wrong.
    """
    if path not in SETTINGS:
        raise ValueError(f"unknown setting {path!r}")

    value = _coerce(path, raw)
    name, live = SETTINGS[path]

    # Write the file first: if saving fails, nothing should look applied.
    _store(path, value)

    if name:
        globals()[name] = value

    return value, live


# Keys kept out of config.json, each in its own file in ~/.config/ai-voice/
# (readable by you only). The settings pages save and clear them there;
# what uses them reads the file each time, so a change applies at once.
KEY_FILES = {"tts.api_key": ("tts.json", "api_key")}


def key_file(path):
    return os.path.expanduser(os.path.join("~/.config/ai-voice", KEY_FILES[path][0]))


def _key_data(path):
    """The key file's contents, {} when it isn't there. A file that can't
    be read raises ValueError, so it's never written over."""
    try:
        with open(key_file(path), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise ValueError(f"{key_file(path)} can't be read ({e}) - fix or remove it first")
    if not isinstance(data, dict):
        raise ValueError(f"{key_file(path)} isn't a {{...}} - fix or remove it first")
    return data


def stored_key(path):
    """The saved key, or "" (none, or a file that can't be read)."""
    try:
        return str(_key_data(path).get(KEY_FILES[path][1]) or "").strip()
    except ValueError:
        return ""


def save_key(path, value):
    """Save a key to its file, or take it out when value is empty.
    Returns True if the file changed."""
    data, field = _key_data(path), KEY_FILES[path][1]
    value = str(value or "").strip()
    if (data.get(field) or "") == value:
        return False
    if value:
        data[field] = value
    else:
        data.pop(field, None)
    target = key_file(path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    temp = target + ".tmp"
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.chmod(temp, 0o600)       # a .tmp left from before keeps its own mode otherwise
    except OSError:
        pass
    with open(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(temp, target)
    return True


def file_of(path):
    """Which file a setting is kept in, for a message that it couldn't be written."""
    if path in KEY_FILES:
        return f"~/.config/ai-voice/{KEY_FILES[path][0]}"
    return "portrait/nightstand.json" if path.startswith("nightstand.") else "config.json"


def save_any(path, raw):
    """Save any setting, including the ones /set doesn't know.

    The table's keys go through save_setting and may apply at once; the
    rest (plugin blocks, the model server, the theme...) are typed by
    the schema, written to config.json and take effect on a restart.
    Keys (KEY_FILES) go to their own file instead and apply at once.
    Returns (value, applied_now).
    """
    if path in KEY_FILES:
        save_key(path, raw)
        return stored_key(path), True
    if path.startswith("nightstand."):
        from life import nightstand               # portrait/nightstand.json, read again as it changes

        return nightstand.save_setting(path, raw), True
    if path in SETTINGS:
        return save_setting(path, raw)

    value = _coerce(path, raw)
    _store(path, value)

    return value, applies_now(path)


# What she may do to your machine, one table for both places that show it:
# the tools pane's Permissions group and the settings page's Permissions box.
# (label, the setting it's saved as, its values in the order space cycles
# them, what it covers). Execute is shell.enabled: a command always asks
# when it's on, so it has no "allow". Home is the home plugin's ask_all:
# "allow" still asks for locks, doors, alarms and valves (its ask_domains).
PERMISSIONS = (
    ("read", "files.read", ("allow", "ask", "off"), "list and read files"),
    ("write", "files.write", ("ask", "allow", "off"), "create and edit files"),
    ("execute", "shell.enabled", ("ask", "off"), "run commands - each one asks"),
    ("home", "plugins.home.ask_all", ("ask", "allow"), "smart-home changes - locks and doors always ask"),
    ("calendar", "calendar.write", ("ask", "allow", "off"), "add, change and delete calendar events"),
    ("email", "email.enabled", ("allow", "off"), "read your email"),
    ("send email", "email.send", ("ask", "off"), "send email as you - each one asks, showing all of it"),
)


def permission(label):
    """A permission's value now: allow, ask or off ("" for no such one)."""
    for name, path, values, _note in PERMISSIONS:
        if name != label:
            continue
        if name == "home":
            return "ask" if plugin_settings("home").get("ask_all", False) else "allow"
        raw = globals().get(SETTINGS[path][0])
        if isinstance(raw, bool):
            return values[0] if raw else "off"           # a switch: on is its first choice
        raw = str(raw or "").lower()
        return raw if raw in values else values[0]
    return ""


def permission_note(label, value):
    """A permission's line, with what its value means right now: the same
    words on the settings page and in the tools pane."""
    note = next((n for name, _p, _v, n in PERMISSIONS if name == label), "")
    if label == "write" and value == "allow":
        note += " - Luna's folder, ~/.config and ~/.local still ask"
    if label in ("email", "send email") and value != "off":
        try:
            from tools import mail

            if not mail.account():
                note += " - no login yet: ~/.config/ai-voice/email.json (docs/email.md)"
        except Exception:
            pass
    if label == "send email" and value != "off" and not EMAIL_ENABLED:
        note += " - email itself is off"
    if label == "send email" and value != "off":
        try:
            from tools import mail

            unasked = mail.no_ask_to()
            if unasked:
                note += f" - except {', '.join(sorted(unasked))} (email.no_ask_to)"
        except Exception:
            pass
    return note


def set_permission(label, value):
    """Save a permission (applies at once). Returns the value saved; ValueError
    for a permission or value that doesn't exist."""
    entry = next((p for p in PERMISSIONS if p[0] == label), None)
    if entry is None:
        raise ValueError(f"no permission called {label!r}")
    _name, path, values, _note = entry
    value = str(value or "").lower()
    if value not in values:
        raise ValueError(f"{label} can be {', '.join(values)}, not {value!r}")
    if label == "home":
        # a plugin setting, so _store rather than save_setting (which also
        # refreshes the block the plugin reads on its next call)
        _store(path, value == "ask")
    elif isinstance(globals().get(SETTINGS[path][0]), bool):
        save_setting(path, "true" if value != "off" else "false")     # a switch (shell.enabled, email.*)
    else:
        save_setting(path, value)
    return value


def applies_now(path):
    """Does a change to this setting take effect without a restart?"""
    if path in KEY_FILES:
        return True
    if path in SETTINGS:
        return bool(SETTINGS[path][1])
    from config.schema import LIVE_PLUGIN

    parts = path.split(".")
    if len(parts) == 3 and parts[0] == "plugins" and parts[2] == "enabled":
        return True                         # switching connects or disconnects it (settings_pane._after)
    return path in LIVE_PLUGIN


def _write_config(stored):
    """config.json through a temp file, so a crash or a full disk mid-write
    never leaves half a file behind."""
    temp = CONFIG_FILE + ".tmp"
    with open(temp, "w", encoding="utf-8") as file:
        json.dump(stored, file, indent=4)
        file.write("\n")
    os.replace(temp, CONFIG_FILE)


def reset_setting(path):
    """Take a key out of config.json, so the built-in default applies
    (after a restart: the default only lives in the code that reads it).
    Returns True if there was anything to remove."""
    if path in KEY_FILES:
        return save_key(path, "")
    if path.startswith("nightstand."):
        from life import nightstand               # its own file: back to on, or the cup's own numbers

        default = nightstand.DEFAULTS.get(path.split(".")[-1])
        if default is None or nightstand.setting(path) == default:
            return False
        nightstand.save_setting(path, default)
        return True
    stored = _load_json(CONFIG_FILE, strict=True)   # a typo in it: say so, don't overwrite it
    node, parts = stored, path.split(".")

    for part in parts[:-1]:
        node = node.get(part)

        if not isinstance(node, dict):
            return False

    if parts[-1] not in node:
        return False

    del node[parts[-1]]

    _write_config(stored)

    settings.clear()
    settings.update(stored)

    global _plugins_cfg
    _plugins_cfg = settings.get("plugins", {})

    return True


def _store(path, value):
    """Write one dotted key into config.json, creating the nesting.

    Split out of save_setting because plugin switches aren't in
    SETTINGS and never will be - the core doesn't know what plugins
    exist until it has looked in the folder, and a whitelist it can't
    populate isn't a whitelist.
    """
    stored = _load_json(CONFIG_FILE, strict=True)   # a typo in it: say so, don't overwrite it
    node = stored
    parts = path.split(".")

    for part in parts[:-1]:
        existing = node.get(part)
        node = node.setdefault(part, {}) if isinstance(existing, (dict, type(None))) else {}

    node[parts[-1]] = value

    _write_config(stored)

    settings.clear()
    settings.update(stored)

    # plugin_settings reads this; keep it pointing at the fresh block
    global _plugins_cfg
    _plugins_cfg = settings.get("plugins", {})
