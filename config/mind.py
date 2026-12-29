"""How she thinks and remembers: history, long-term memory, the thought
log, adaptive thinking, grounding, lessons, skills, projects, situation.

Part of the config package (it was one config.py); see config/__init__.py.
"""
from .base import flag, setting

_history_cfg = setting("history", {})
MAX_RAW_MESSAGES = _history_cfg.get("max_raw_messages", 15)
SUMMARIZE_CHUNK = _history_cfg.get("summarize_chunk", 8)
# The running summary is re-compressed once it passes this, rather than
# being appended to forever.
SUMMARY_MAX_CHARS = int(_history_cfg.get("summary_max_chars", 2500))
# A full archive of every turn, which summarization never prunes. It is
# what search_history reads; the prompt never sees it.
TRANSCRIPT_ENABLED = flag(_history_cfg.get("transcript", True))
# On a server with a 32k+ window, keep more history word for word, sized to
# what's left after every tool, her prompt, a reply and a turn's tool results
# (core/history.py limits()). Never below the two settings above; never past
# scale_cap messages.
HISTORY_AUTO_SCALE = flag(_history_cfg.get("auto_scale", True))
HISTORY_SCALE_CAP = int(_history_cfg.get("scale_cap", 60))
# The knobs behind it, for trying other models (settings page, History).
HISTORY_SCALE_FROM = int(_history_cfg.get("scale_from", 32768))
HISTORY_SCALE_PROMPT = int(_history_cfg.get("scale_prompt_reserve", 6000))
HISTORY_SCALE_RESULTS = int(_history_cfg.get("scale_results_reserve", 4000))
HISTORY_SCALE_USE = float(_history_cfg.get("scale_use", 0.75))
HISTORY_SCALE_SUMMARY_SHARE = float(_history_cfg.get("scale_summary_share", 0.2))
HISTORY_SCALE_MESSAGE_TOKENS = int(_history_cfg.get("scale_message_tokens", 150))
HISTORY_SCALE_SUMMARY_CAP = int(_history_cfg.get("scale_summary_cap", 8000))
TRANSCRIPT_MAX_MB = float(_history_cfg.get("transcript_max_mb", 20))

_memory_cfg = setting("long_term_memory", {})
# Facts live in agent/facts.db (mind/factstore.py): uncapped, searched,
# tidied while she's idle, and able to retire a fact that stops being true
# instead of keeping both. (The old "backend" and "max_facts" keys were for
# the json list it replaced; they're ignored if still in a config.json.)
LONG_TERM_MEMORY_ENABLED = _memory_cfg.get("enabled", True)
# How many facts may go into one system prompt. Under this, all of them
# do; over it, the ones relevant to what was just said.
LONG_TERM_MEMORY_CONTEXT_FACTS = _memory_cfg.get("context_facts", 25)
# Pinned facts: always in her prompt on top of those, never changed by the
# background. At most this many can be pinned (mind/factstore.py pin_row).
LONG_TERM_MEMORY_PINNED_MAX = _memory_cfg.get("pinned_max", 10)

# The reasoning log - see mind/thoughtlog.py. Every turn from the keyboard
# or the mic keeps the model's scratchpad (<think> blocks, or the
# reasoning_content field) in agent/thoughts.db for review with
# /thoughts. Capped by record count; the oldest go first.
#   "thoughts": { "enabled": true, "max_records": 2000 }
_thoughts_cfg = setting("thoughts", {})
THOUGHTS_ENABLED = flag(_thoughts_cfg.get("enabled", True))
THOUGHTS_MAX_RECORDS = int(_thoughts_cfg.get("max_records", 2000))
# On llama-server, keep each token's probability too (and the runners-up
# when it was unsure). Nothing on LM Studio, which doesn't expose them.
THOUGHTS_TOKEN_PROBS = flag(_thoughts_cfg.get("token_probs", True))

# Adaptive thinking (llama-server only): a modest thinking budget for
# every turn, and a second look only when the reply came out shaky on a
# specific (a number, a name) by its own token probabilities. rethink_below
# is how sure the second answer has to be to replace the first. See
# llm/second_look.py.
#   "adaptive": { "enabled": true, "first_budget": 1024, "deep_budget": -1,
#                 "rethink_below": 0.75, "min_gain": 0.05,
#                 "speak_corrections": true, "job_budget": 1024 }
# job_budget: the thinking budget for jobs and game turns (Zork, REALITI,
# Vibe City...), which get no second look. Unbounded, a game turn can
# think for minutes and look stalled. -1 = no limit.
_adaptive_cfg = setting("adaptive", {})
ADAPTIVE_ENABLED = flag(_adaptive_cfg.get("enabled", True))
ADAPTIVE_FIRST_BUDGET = int(_adaptive_cfg.get("first_budget", 1024))
ADAPTIVE_JOB_BUDGET = int(_adaptive_cfg.get("job_budget", 1024))
ADAPTIVE_DEEP_BUDGET = int(_adaptive_cfg.get("deep_budget", -1))
ADAPTIVE_RETHINK_BELOW = float(_adaptive_cfg.get("rethink_below", 0.75))
ADAPTIVE_MIN_GAIN = float(_adaptive_cfg.get("min_gain", 0.05))
ADAPTIVE_SPEAK_CORRECTIONS = flag(_adaptive_cfg.get("speak_corrections", True))
# Wait to speak until the reply has been checked: a reply that gets a second
# look is never half-spoken, and only the answer she settles on is said.
# Costs the time to write the whole reply before the first word is heard.
ADAPTIVE_HOLD_SPEECH = flag(_adaptive_cfg.get("hold_speech", True))
# "vote": on a shaky reply, ask again `votes` more times and go with what
# most of the answers agree on. "rethink": one deeper second look.
ADAPTIVE_MODE = str(_adaptive_cfg.get("mode", "vote")).lower()
ADAPTIVE_VOTES = int(_adaptive_cfg.get("votes", 2))

# The grounding check (mind/grounding.py): specifics she stated with nothing
# behind them. mode: "flag", "hedge" (default) or "check".
_grounding_cfg = setting("grounding", {})
GROUNDING_ENABLED = flag(_grounding_cfg.get("enabled", True))
GROUNDING_MODE = str(_grounding_cfg.get("mode", "hedge")).lower()
GROUNDING_HEDGE_LINE = str(_grounding_cfg.get(
    "hedge_line", "I haven't checked those details, though, so take them with a grain of salt."))
# "Let me read the file~" and then nothing: run the step she announced.
# Any backend, any of your turns that had tools - not just shaky ones.
FOLLOW_THROUGH = flag(_adaptive_cfg.get("follow_through", True))
ADAPTIVE_PREFIX = str(_adaptive_cfg.get("correction_prefix",
                                        "Hang on, let me correct that."))

# Growing up a little (mind/reflect.py, mind/notebook.py): lessons from her own
# mistakes, notes on each conversation, fact cleanup, saying when she's
# unsure, and picking up where the last session left off.
#   "self": { "lessons": true, "episodes": true, "tidy_facts": true,
#             "calibration": true, "greet": true, ... }
_self_cfg = setting("self", {})
SELF_LESSONS = flag(_self_cfg.get("lessons", True))
# a new lesson's turns go into the patch examples (training/dataset.py from_lesson)
SELF_LESSONS_TO_EXAMPLES = flag(_self_cfg.get("lessons_to_examples", True))
SELF_LESSONS_IN_PROMPT = int(_self_cfg.get("lessons_in_prompt", 4))
SELF_MAX_LESSONS = int(_self_cfg.get("max_lessons", 40))
SELF_REFLECT_HOURS = float(_self_cfg.get("reflect_every_hours", 20))
# Her quiet hours for the night batch (mind/reflect.py): "" for her bedtime
# (portrait.dozing.from-to), "2-6", or "any" (every reflect_every_hours).
SELF_DREAM_HOURS = str(_self_cfg.get("dream_hours", "") or "")
SELF_EPISODES = flag(_self_cfg.get("episodes", True))
SELF_EPISODES_IN_PROMPT = int(_self_cfg.get("episodes_in_prompt", 2))
SELF_IDLE_MINUTES = int(_self_cfg.get("idle_minutes", 30))
SELF_TIDY_FACTS = flag(_self_cfg.get("tidy_facts", True))
SELF_CALIBRATION = flag(_self_cfg.get("calibration", True))
SELF_HEDGE_BELOW = float(_self_cfg.get("hedge_below", 0.6))
SELF_HEDGE_LINE = str(_self_cfg.get("hedge_line",
                                    "I'm not totally sure about that one, though."))
SELF_GREET = flag(_self_cfg.get("greet", True))
# Recipes for multi-step jobs she's done well (mind/skills.py).
SELF_SKILLS = flag(_self_cfg.get("skills", True))
SELF_SKILLS_IN_PROMPT = int(_self_cfg.get("skills_in_prompt", 2))
SELF_MAX_SKILLS = int(_self_cfg.get("max_skills", 60))
# Ongoing projects (mind/projects.py): work that spans sessions.
SELF_PROJECTS = flag(_self_cfg.get("projects", True))
SELF_PROJECTS_IN_PROMPT = int(_self_cfg.get("projects_in_prompt", 3))
# Background work on a project's folder (mind/worker.py). Sizes to suit the
# model: a small one does better with fewer tool rounds and more steps.
SELF_WORK_STEPS = int(_self_cfg.get("work_steps", 20))
SELF_WORK_ROUNDS = int(_self_cfg.get("work_rounds", 15))
SELF_WORK_IDLE_SECONDS = float(_self_cfg.get("work_idle_seconds", 120))
SELF_WORK_STUCK = int(_self_cfg.get("work_stuck", 3))
SELF_WORK_CHECK_TIMEOUT = float(_self_cfg.get("work_check_timeout", 300))
SELF_WORK_STEP_MINUTES = float(_self_cfg.get("work_step_minutes", 15))
# A second look at a change before it's called done (mind/review.py), and learning
# from work: recipes from finished projects, mistakes into AGENTS.md (mind/learn.py).
SELF_WORK_REVIEW = flag(_self_cfg.get("work_review", True))
SELF_WORK_LEARNING = flag(_self_cfg.get("work_learning", True))
# Pages (mind/pages.py): a short joined-up note per subject she knows a lot about.
SELF_PAGES = flag(_self_cfg.get("pages", True))
SELF_PAGES_IN_PROMPT = int(_self_cfg.get("pages_in_prompt", 2))
# Profiles (mind/profiles.py): a short summary of each person, from their facts.
SELF_PROFILES = flag(_self_cfg.get("profiles", True))
# Conclusions (mind/conclusions.py): what she's worked out about each person
# from talking to them, said or inferred, with the exchanges behind each.
SELF_CONCLUSIONS = flag(_self_cfg.get("conclusions", True))
# Free time (mind/freetime.py): every so often while idle she picks what to do.
SELF_FREE_TIME = flag(_self_cfg.get("free_time", True))
SELF_FREE_TIME_EVERY = float(_self_cfg.get("free_time_every", 90))
SELF_FREE_TIME_PROJECT = str(_self_cfg.get("free_time_project", "") or "")
try:
    SELF_JOURNAL_IN_PROMPT = max(0, min(10, int(_self_cfg.get("journal_in_prompt", 2) or 0)))
except (TypeError, ValueError):
    SELF_JOURNAL_IN_PROMPT = 2
SELF_FREE_TIME_CHOICES = str(_self_cfg.get("free_time_choices", "read, look_up, library, make, journal, wear, dress, nightstand, rest") or "")

# The situation block (mind/situation.py): focused window, music, machine load,
# running plugins, next reminder, what's in her hands - a few live lines in
# every private turn.
_situation_cfg = setting("situation", {})
SITUATION_ENABLED = flag(_situation_cfg.get("enabled", True))
# The clock in her prompt: "part of day" (the date and "night", the minute only
# when the message is about time) or "exact" (llm/prompts.py _now)
SITUATION_CLOCK = str(_situation_cfg.get("clock", "part of day"))
SITUATION_PARTS = {k: bool(_situation_cfg.get(k, True))
                   for k in ("window", "music", "machine", "plugins", "reminders", "calendar", "hands", "clothes", "network", "weather", "timers")}

