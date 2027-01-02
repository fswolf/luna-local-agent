# Learning from past turns

Eleven parts that change what goes into the prompt from day to day, based on past turns and the current surroundings. None of them
changes the model's weights. They change what the prompt says about
past turns and the current state, and all of it is written down where you can read it, edit it,
or switch it off.

| Part | What it does | Where to look |
|---|---|---|
| Lessons (the dream pass) | reads back past turns that went wrong and writes one-line lessons that go into later prompts; the model can also note one mid-conversation, with your OK | `/lessons` |
| Episodic memory | a few sentences of notes on each conversation, and on each game session | `/episodes` |
| Free time | every so often while idle, the model is asked to pick an activity: read, look something up, write a journal entry, or rest | `/freetime` |
| Fact cleanup | merges facts that say the same thing twice, retires the losing side of a contradiction | `/facts retired` |
| Pages | a short joined-up note on each subject with many stored facts (a person, your hardware), added to the prompt when you talk about it ([memory.md](memory.md#pages)) | `/pages` |
| Conclusions | what's been inferred about each person from reading back past conversations while idle: said or inferred, with the exchanges behind it ([memory.md](memory.md#conclusions)) | `/conclusions` |
| Profiles | a few sentences on you, and on each known person, written from their facts and the stored conclusions, and always in the prompt on their turns ([memory.md](memory.md#profiles)) | `/profile` |
| Calibration | adds a hedge to the reply when token probabilities were low on a specific | the thought log's **overconfident** flag |
| Startup greeting | after a break, opens by picking up where you left off | the first reply of the session |
| Recipes (skill library) | saves the steps of a multi-step job that went right, and brings them back for similar jobs; a finished project whose check passes gets one drafted, for you to save ([projects.md](projects.md#learning-from-the-work)) | `/skills` |
| Ongoing projects | work that spans sessions: the goal, what was tried and found, the next step; a background step undone for breaking the check goes into the project's `AGENTS.md` as a mistake not to repeat | `/projects` |
| Situation block | a few live lines each turn: your focused window, music, machine load, running plugins, next reminder, what the avatar is holding (the coffee, the book) | `/situation` |

Each one switches on and off in the tools pane's **Learning** group, or
with `/set self.<name> false` (`/set situation.enabled false` for the
situation block).

## Lessons: the dream pass

Once a night, in the quiet hours, after ten idle minutes,
the model reads back recent turns that went wrong. That
means turns with a review flag, turns where measured confidence was
low, and turns where the next thing you said started with "no", "wrong"
or "actually". It writes at most three lessons. Each one is about the agent's
own behaviour, specific enough to act on, and cites the turns it came
from:

```
LESSON: When asked what day a date falls on, call time_until instead
of working it out. (#212, #230)
```

<img width="900" alt="The lessons on the memory page: how many turns each was included in, and the ones noted mid-conversation" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/memory-lessons.png" />

The quiet hours are `self.dream_hours`. Left blank they're the dozing
hours (`portrait.dozing.from` and `.to`, 22 to 6), so
the pass runs while you sleep. `"2-6"` sets them yourself, and `"any"` is the
old way: every `self.reflect_every_hours`, whatever the time. A PC that's
off at night still gets it after a day and a half, whenever it's idle.
The same night batch tidies your facts, reads back conversations and
reviews the stored [conclusions](memory.md#conclusions) about each
person, then rewrites pages and profiles.

The lessons most relevant to what you just said go into the prompt
(`self.lessons_in_prompt`, 4 by default; all of them while there are
only a few). This is the mini-AGI idea without retraining: behaviour
changes through what's stored and put in the prompt, not new weights. A lesson that says
the same thing as an existing one is not added; the old one gets
the credit instead. Past `self.max_lessons`, the least-used old lesson
is retired.

Each new lesson also puts the turns it came from on the
[examples page](patches.md) as waiting examples, with the lesson as their
note, so they can be fixed and approved for the habits patch
(`self.lessons_to_examples`, on by default).

```
/reflect                 run the whole pass now: notes, lessons, fact cleanup
/lessons                 the stored lessons, with the turns each came from
/lessons forget 3        leave one out of prompts (kept, not deleted)
/lessons retired         the hidden ones; /lessons restore 3 brings one back
```

Facts about you aren't lessons; those go through memory as before.
A flag is a hint, not proof, and the prompt says so: a turn that
was actually fine produces no lesson. Lessons from the background pass
show up on screen as **Luna reflected - …** so you see each one as it
arrives. The turns read back are marked as records, and a flag that
quotes a web page or a file is shown by tool name only, so
text from outside can't dictate a lesson.

Two tools do this mid-conversation:

- **`note_lesson`**: when you correct *how* something was done, the model can
  write the lesson down then and there. It pops the same approval window
  as a file write, and only a yes saves it. It's not available on a turn
  that read a web page, a file or the screen, and it's limited to three a
  day; the rest wait for the daily pass.
- **`reflect_now`**: runs the whole pass (after a run of
  mistakes, or when you ask for a reflection). It waits for the current
  reply to finish so it doesn't slow it down, and runs at most once an
  hour.

## Episodic memory and continuity

Facts are things like "Ryan has a 6950 XT". Episodes are things like
"we spent the evening fixing his waybar; unfinished: he wants the
clock on the left". After `self.idle_minutes` (30) of quiet, or at the
next startup, each finished conversation becomes 2-4 sentences of
notes, from the transcript. The notes on the most recent one are
always in the prompt. Older ones come back when they bear on what's
being said (by meaning when the embedding server is up), up to
`self.episodes_in_prompt`.

At startup the previous session is written up first. Then, if it's
been more than `self.idle_minutes` since you last talked, the agent opens
the session: a line or two that picks up anything left
unfinished. The notes also show on screen as **Last time (…)**. Turn the
greeting off with `/set self.greet false` and you keep the notes.

Unattended play (Zork, Minecraft, Vibe City,
REALITI, Game Boy) becomes an episode too. Each game turn adds a line to
the session: the tools used and what came back (for REALITI, the
recorded actions), and anything said. When play stops (you pause
the game, put it away, or it runs out of turns), or after 20 minutes
with no turn, the session is finished, and the next quiet stretch
writes it up in the persona's voice like a conversation: "I spent the
evening in REALITI Relax, mostly in the felt hat...". So "what did you
get up to while I was out?" has an answer, and so does "how was Zork
last night?" a week later. The game's record is read as data: nothing
in it is taken as an instruction. `self.episodes` switches these off
along with the rest.

Each write-up also gives the persona's take on the game, looking back,
and the moment that stood out:

- **A feeling line per game.** One line, rewritten after every session
  ("REALITI Relax: it felt like a hug, I miss the nest"). These ride
  in the prompt all the time, a line per game, so the agent can bring a game
  up unprompted rather than only when you mention it. A game played
  before this existed gets one from the old notes the next idle
  time.
- **The mood value.** A session rated as enjoyed lifts energy and warmth a
  little; a frustrating one takes the shine off. Only for a session
  that ended in the last three hours: writing up last week's game
  doesn't move today's mood.

Edit or forget a feeling on the memory manager page. A forgotten one
stays gone until that game is played again.

The first run only writes up the last three conversations, not your
whole transcript. Stream chat never sees any of it: a turn from chat
gets no lessons, no episodes and no "last time".

```
/episodes                the last eight, newest first
/episodes forget 4       delete one
```

The prompt only carries older notes that are clearly about what's being
said. For anything else the model has **`recall_episodes`**: it searches the
notes when you ask "what did we decide about the waybar last
month?", and uses `search_history` when it needs the exact words.

## Free time: what the model picks

Some idle behaviour runs on timers: dozing late at night, the chores above.
Free time is the part the model picks. Every `self.free_time_every` minutes
(90) of being left alone, after ten idle minutes and outside the
quiet hours (`self.dream_hours`), the model gets the time of day, the mood and the
last activity, and is asked to pick one:

| Choice | What happens |
|---|---|
| `read` | The next few pages of something in the knowledge folders, picking up where the last read stopped, and a few lines on it. Files marked as spoilers are left alone |
| `look_up` | A subject from a recent conversation, searched on the web (only with `web_search.enabled`), and a few lines on what came back |
| `library` | The same, searched in the offline library instead (only while Kiwix is on, see [Library](library.md)): the best match is read and a few lines written on it |
| `make` | One work step on the project set aside for free time (`self.free_time_project`, a number or a name; it needs a folder, see [Projects](projects.md)). The same step as `/projects work`: the project's goal and log, the file tools and commands boxed in to its folder, its check run after and the step committed to git or undone. It's told why it picked it, in its own words. Only offered while that project is active and isn't already working through steps of its own. Tick **Free play** on it for a folder that's just the model's to play in, with plans of its own and no goal or review ([Projects](projects.md#free-play)); the menu then says what it was up to there, or **Keep open** to keep a goal and have finishing something leave it on offer ([Projects](projects.md#keeping-a-project-open)) |
| `journal` | A private journal entry, two or three sentences. The prompt holds the persona, the notes on your recent conversations, today's free-time activities and the mood, to draw on or not. It runs warmer than the other chores (temperature 0.8) with a small reasoning budget (300 tokens on llama-server) |
| `wear` | What to have on: only on a model with underwear sets or more than one outfit (`outfits.json`, see [Companion](companion.md#the-avatars-clothes)). The model is shown everything it has and what it's wearing now, is told it's entirely up to it, and answers in its own words: an outfit, single pieces, a set, nothing under the nightgown, nothing at all, or as it is. That's what goes on. Nothing in the prompt says what would suit the hour or the mood. Two limits: everything on is in one set, and in tame mode (streaming) it's the everyday clothes. With the portrait closed, the outfit as it was left (`agent/outfit.json`) counts, and the portrait opens in the new one. An answer that can't be read as clothes counts as a rest, and is in the log |
| `dress` | Put the avatar's clothes back on: only while some are off, on the open portrait or as it was left (`agent/outfit.json`); picked while the portrait is closed, it opens dressed. Left undressed after a scene, the avatar gets dressed when the model picks this, or doesn't: it's a choice like the rest, not a timer |
| `nightstand` | What to have along from [the nightstand](portrait.md#the-nightstand): whatever is switched on there (as shipped: the book, Mochi, the coffee cup and the blanket, with the glow sticks and the binky switched off), or nothing. Only with a 3D portrait, and not while the avatar is asleep. The model is shown what's there and what's out already, and answers in its own words |
| `rest` | Nothing |

The model answers with one of them and a sentence on why. The choice, the reason and
anything written are kept in `agent/notebook.db`. Anything but a rest is
noted for the greeting when you come back ("while you were out"), so the agent can
mention the book. It's one or two small model calls, never during a
turn: start talking and it's dropped.

Nothing on the list runs a tool, writes a file or needs your OK. The one
thing that leaves the house is the search for `look_up`: it can be about
anything, and it comes from your conversations, so the search words can hold names or
private things from them. Take `look_up` off the list if you'd rather it didn't.

A subject that's about the agent itself ("how my own memory works") isn't
searched at all, on the web or in the library: there's nothing out there
about this install. It's read from the agent's own manual instead (`read_manual`).

Journal entries don't stay write-only. The newest two from the last three
days ride along in the prompt (`self.journal_in_prompt`, 0 for none), so
something written can come up in conversation, and `ask_memory` searches
all of them, so "what did you write about memory?" finds the entry.

All of it is on the memory page too (127.0.0.1:8792/memory/), under **Journal**: every
entry, newest first, filtered by kind or by words, each one forgettable.

```
/freetime                recent activities, and why each was picked
/freetime now            some free time now
/set self.free_time_choices read, journal, rest
/set self.free_time false
```

## Recipes: the skill library

A small model is bad at planning a multi-step job from nothing and good
at following a worked example. So when a job took
several steps and it went right, the steps get saved as a named recipe,
and the next time something similar comes up the recipe rides along in
the prompt:

```
Recipes you've saved for jobs like this:
#3 check whether the voice server is up (use when: is kokoro running)
  1. run_command: curl -s http://127.0.0.1:8899/health
  2. if nothing answers, run_command: tail -20 ~/.cache/ai-voice/kokoro.log
  3. tell him which it is, and the last error line if there is one
```

- **How one gets saved:** the model calls `save_skill` after a job works, or
  when you say "remember how you did that". **You approve it on screen**,
  like a lesson, because it goes into the prompt. If the turn read a web
  page, a file or the screen, the popup says so, so you can check the
  steps say what you'd want.
- **What it stores:** a name, when to use it, 2 to 12 steps, and
  which tools that turn used. Saving the same job again updates the
  recipe instead of adding a second one.
- **When it comes back:** only when it clearly fits what you just said
  (by meaning when the embedding server is up, otherwise at least two
  shared words), at most `skills_in_prompt` (2) at a time. A recipe is a
  paragraph, so an unrelated one isn't worth its tokens.
- **Your controls:** `/skills` lists them, `/skills show <n>` prints one,
  `/skills forget <n>` hides it, `/skills retired` and
  `/skills restore <n>` bring one back. Nothing is deleted, and over
  `max_skills` (60) the least-used is retired.

Stored in `agent/skills.db` (gitignored). Following a recipe still goes
through every normal approval: a step that runs a command still asks.
[Skills (recipes)](skills.md) walks through setting one up for a
script of your own.

## Ongoing projects

The conversation notes say what happened; a project says where a piece
of work stands. "We're fixing the Mac audio" becomes a project with a
goal, a running log of what was tried and found, and the next step, and
it rides in the prompt every session until it's done:

```
Ongoing projects with the user:
#1 fix the Mac audio (goal: Luna's voice plays on NZ_Kitty's Mac) - last touched 2 hours ago
   tried: afplay with resampling
   found: the headphones refuse 24 kHz; 44.1 kHz plays
   next: ask if she heard Luna after pulling
Paused projects: #2 build a Zork primer
```

| Tool | |
|---|---|
| `start_project` | starts tracking work that will outlast this conversation |
| `update_project` | records what was **tried**, what was **found**, a **decision**, the **next** step, or a new status (`paused`, `done`) |
| `project_notes` | the whole log, so already-failed steps aren't suggested again |

- **Which ones the prompt gets:** every active project while there are up to
  `projects_in_prompt` (3); past that, the ones matching what you said
  plus the most recently touched. Paused ones get a single line, so the
  model has them listed. Done ones drop out.
- **No popup.** A project is a work log built from your own conversation,
  not an instruction, so it doesn't ask first. You can see and
  steer every one of them.
- **Your controls:** `/projects` lists them, `/projects show <n>` prints
  the log, `/projects done|pause|resume <n>` changes the status,
  `/projects drop <n>` hides one and `/projects restore <n>` brings it
  back. `/projects dropped` lists the hidden ones.
- **Fixing a wrong note:** `/projects show <n>` numbers each note.
  `/projects wrong <note>` marks one wrong (kept, never put in the prompt
  again; `/projects right <note>` undoes it), and `/projects unplan <n>` clears the plan so the model
  makes a new one.

Stored in `agent/projects.db` (gitignored). At most six active at once.
[Projects](projects.md) has more: starting one for your own work, and
getting a multi-step job done with a small model.

## The situation block

A few live lines at the top of every one of your turns, so the model isn't
starting blind:

```
Around you right now:
- Focused window: firefox - Hyprland Wiki
- Playing: Daft Punk - Veridis Quo (playing)
- Machine: CPU 18%, RAM 21.4 of 31.2 GB free, GPU 34% busy (VRAM 11.2/16 GB)
- Running: minecraft, zork
- Next reminder: tomorrow 09:00 - take the bins out (in 18 hours)
```

| Line | Comes from |
|---|---|
| Focused window | the focused window on Hyprland, skipping Luna's own terminal (the front app on a Mac) |
| Playing | `playerctl`, when something is playing |
| Machine | CPU load, free RAM, and the GPU's load and VRAM |
| Running | plugins that are on |
| Next reminder | the soonest one, and how many more |
| Calendar | what's still on today from your [calendar](calendar.md), or the next thing |

Anything that can't be read is left out, never guessed. It's cached for
a few seconds and costs roughly 60 to 100 tokens. Stream chat never gets
it: your window title and your music are your business.

**Toggle:** the **situation block** switch in the tools pane's Learning
group, or `/set situation.enabled false`. Each line can be switched off
in `config.json`. `/situation` shows exactly what the prompt would get right now.

```json
"situation": {
    "enabled": true,
    "window": true, "music": true, "machine": true,
    "plugins": true, "reminders": true, "calendar": true
}
```

## Fact cleanup

The same pass compares remembered facts that look alike (by meaning
with the embedding server, by shared words without it) and asks the model
about each close pair: same thing, contradiction, or different facts?
Duplicates get merged into one. In a contradiction the losing fact is
**retired**, not deleted: `/facts retired` and the memory manager still
have it. Each pair is only asked about once.

## Calibration

On llama-server the token probabilities measure how certain the model
was. When a reply measured under `self.hedge_below` (60%) *and* had a
run of coin-flip tokens on a specific (a name, a date, a number picked
at near-random), didn't call a tool, and didn't already hedge, two things
happen. The specific matters: playful banter averages low, and its unsure
runs are word choice ("leans in closer"), because there are lots of ways
to word it. That isn't a guess, so it isn't hedged.

- the harness appends `self.hedge_line` to the reply ("I'm not totally sure about that
  one, though.");
- the next prompt says how probable that reply was, so "are you sure?"
  gets an honest answer without a tool call.

With `hedge_line` set to `""` nothing is added, and the thought log flags
the reply as **overconfident** ("sounded sure at 38%, and didn't say
so"). The dream pass reads those flags. Reminders, alarms and the
startup greeting are never hedged.

Your name, the persona's name and your pet names don't count as specifics ("here,
Daddy" is a form of address, not a fact), nor do plain words that only
look like names because of a capital ("The", "That").

The hedge line is kept in the history file, since it was spoken, but
it's left out of the history sent to the model. Replayed reply after reply it
became a pattern, and the model started writing it itself in the middle of
ordinary conversation.

## `self_status`

A tool in the *Self* group, next to `introspect`. Ask the agent how it's
doing and the model can answer from measurements:

- which model and server are in use;
- how full the context window is;
- the mood dials;
- the uptime;
- today's average confidence, how many replies came in under the
  threshold, and how many of those were hedged;
- today's review flags and second looks;
- how many facts, lessons and past conversations are stored;
- the newest lesson.

It's read-only, and it isn't in stream chat's allowed tools.

## Coding: checking written files

`write_file` and `edit_file` now parse what they just wrote: Python
with `compile()`, shell with `bash -n`, plus JSON, TOML and YAML.
Nothing written is ever *run*. The verdict goes back to the model in the
tool result ("CHECK FAILED: Python syntax error on line 7 … Fix it with
edit_file"), so it can be fixed in the same turn. A file that's still
broken when the turn ends gets a **broken code** flag. If you say no
to a write, that's a **denied** flag instead of "tool failed", so the
dream pass can tell "the tool broke" from "he didn't want that". A
failed tool's flag now names the tool and keeps its error message, so
a lesson can say *why* ("copy the exact indentation for edit_file").

## Stream chat sees none of it

A turn from stream chat gets the persona and the clock. It doesn't get
your history summary, your remembered facts, the lessons or the session
notes. The self tools refuse on a chat turn even if a model names one
it wasn't offered, and now *every* tool does: a call to a tool the turn
wasn't given is refused before it runs.

```json
"self": {
    "lessons": true, "lessons_in_prompt": 4, "max_lessons": 40,
    "reflect_every_hours": 20, "dream_hours": "",
    "episodes": true, "episodes_in_prompt": 2, "idle_minutes": 30,
    "tidy_facts": true,
    "calibration": true, "hedge_below": 0.6,
    "hedge_line": "I'm not totally sure about that one, though.",
    "greet": true,
    "skills": true, "skills_in_prompt": 2, "max_skills": 60,
    "projects": true, "projects_in_prompt": 3,
    "pages": true, "pages_in_prompt": 2
}
```

Everything is stored in `agent/notebook.db` (gitignored). `/context`
shows what lessons, recipes and past sessions cost, under **lessons,
recipes, projects + past sessions**, and the situation block under **situation
(live)**. Usually it's a hundred or two tokens.
