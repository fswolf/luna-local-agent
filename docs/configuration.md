# Configuration

Two files, two jobs.

| File | Holds | You edit it when |
|------|-------|------------------|
| `agent/agent.json` | The persona (name, personality, tone, traits, rules) and who you are | You want the agent to behave differently (or edit it under **Personality** on the settings page) |
| `config.json` | How the machine runs: voice, models, thresholds, timeouts, theme | You want it to work differently |

They used to be one file, which meant tuning a VAD threshold and
rewriting the personality were the same edit, and you couldn't share
either one without handing over the other.

Where both define a key, `config.json` wins. `agent.json` is still read
as a fallback, so an older install that never split them keeps working
untouched.

## Your own folder: keys and private lists

Logins, API keys, bot tokens and lists of your own hosts and sites stay out
of the repo, in one folder of their own:

| System | Folder |
|---|---|
| Linux, macOS | `~/.config/luna/` |
| Windows | `%APPDATA%\luna\` |

Each file there belongs to one part of Luna: `llm.json` and `tts.json` for
server keys, `email.json`, `discord.json`, `parcels.json`, and the host and
site lists of [Auth watch](authwatch.md), [Web watch](webwatch.md) and
[Webtriage](webtriage.md). Each page says which file it reads.

Before January 2027 this folder was `~/.config/ai-voice/`. The first start
after the update moves its files to `~/.config/luna/` and says so. A file
already in the new folder is never overwritten, and file permissions are
kept.

## Who the agent is talking to

`agent.json` has a `user` block, so the prompts say "when she asks" or
"tell him instead" correctly rather than assuming:

```json
"user": {"name": "Shannon", "pronouns": "she/her"}
```

- `pronouns`: `he`, `she` or `they` (anything after the first slash is
  just for reading: `she/her` is `she`). Your own set works as three
  words, subject/object/possessive: `xe/xem/xyr`.
- `name`: what the model calls you in its own notes ("Shannon asked...").
  Leave it out and the notes say "the user".
- No `user` block at all: "the user" and he/him everywhere, and no
  line about you in the system prompt.

It changes the wording of the prompt's instructions, not the personality: if
the personality text itself says "him", edit that too. Restart after
changing it.

Every block in `config.json` is optional and every value has a default
in the `config/` package (one file per area: `voice.py`, `listening.py`,
`moods.py`...), so a missing block means "use the defaults" rather than
an error.

`config.json` is yours and never goes to GitHub (it's in `.gitignore`).
What ships is `config.example.json`: every setting, written out at its
default, because you can't turn a dial that isn't there. On every start
(`core/config_file.py`):

- **No `config.json`:** it's made from `config.example.json`, so a first
  start has the whole file to read and change.
- **Settings it doesn't have yet** (an older install, or one an update
  added) are written in at their defaults, in the same order as
  `config.example.json`. A value that's there is never changed by this,
  and anything of your own stays, after the shipped ones.
- **Changed defaults:** when an update changes a default that has to
  reach everyone, the first start after it sets that setting to the new
  default if it's still at the old one (you never changed it), or
  whatever it is, for the rare one that was wrong. It happens once and
  says on screen what it changed, with how to put yours back.

The avatar's nightstand has a file of its own the same way:
`portrait/nightstand.json` is yours, made from the shipped
`portrait/nightstand.example.json` ([Portrait](portrait.md#its-own-file)).

A few settings are left out on purpose, because their absence means
something: `name` lives in `agent.json`; `tools.disabled` missing is how
the first start can pick the starter set of tools; the ElevenLabs
`stability` and `similarity_boost` and `portrait.fan.gain` missing mean
"the voice's own" and "the fan's own".

The settings page marks a setting as changed (•) when it differs from
the shipped default, not just because it's in the file.

For developers: `config.example.json` is the list of shipped defaults.
A new setting goes there (and in `config/schema.py`), and
`tests/test_config_file.py` fails until it's in both. A default that
has to change for existing installs too goes in `CHANGED` in
`core/config_file.py`.

```json
{
    "voice": "af_bella",
    "generation": { "max_tokens": 4800, "reasoning": "low" },
    "stt":        { ... },
    "tts":        { ... },
    "vision":     { ... },
    "desktop":    { ... },
    "mood":       { ... },
    "files":      { ... },
    "plugins":    { ... },
    "wake_word":  { ... },
    "tools":      { ... },
    "web_search": { ... },
    "reminders":  { ... },
    "alarms":     { ... },
    "history":    { ... },
    "long_term_memory": { ... },
    "thoughts":   { ... },
    "adaptive":   { ... },
    "monitor":    { ... },
    "self":       { ... }
}
```

A syntax error in either file is reported and skipped rather than being
fatal: hand-editing them is the whole point of their being JSON. While
config.json has one, `/set` and the settings page refuse to save rather
than write over it, and say why. On/off values can be written as
`true`/`false`, `"on"`/`"off"` or `"yes"`/`"no"`. Numbers that mean
nothing (`inf`, `NaN`, `1e999`) are refused, and ones from a hand-edited
file are kept to sensible limits where they're used.

When something goes wrong while Luna is running, the screen stays up: the
conversation gets one short line about it (once, however often it
repeats) and the full story goes to the log, which `/log` shows.

## Changing settings without leaving the terminal

### The settings page

`/settings` opens every setting in your browser, at
`http://127.0.0.1:8792/settings/`: switches for on/off, drop-downs for
choices, sliders for levels and volumes, a search box, and a line under
each saying what it does. It opens on the everyday settings; **All**
shows every one of the 300-odd, grouped by section with a heading per
plugin. A green dot means it's set in your `config.json`; `↻ restart`
means a change takes effect on the next start; `↺` puts a setting back
to its default.

A setting that's a file or folder on this PC (a wake word model, the
alarm tone, the Game Boy's games, the knowledge folders...) has a
**Browse…** button that opens a file browser; on a list of folders it's
**Add…** and adds one. Hidden folders aren't listed, but typing a path in
its box goes there.

The page can stay open while Luna restarts: the next change picks up the
new run by itself, and the page refreshes what it shows.

**Presets** at the top change several settings at once:

| Preset | For |
|---|---|
| Assistant | Calm and to the point: moods turned down, no sulking, no emotes |
| Companion | Luna as designed: moods that move, a voice that follows them, emotes |
| Streamer | Livelier on camera, chat can set off gestures, nothing lewd while live |

Under them, **model size** presets set how much goes into each prompt,
so a small model isn't crowded and a big one isn't held back:

| Preset | For |
|---|---|
| Small model | 4-9B with a window around 16k. These are the defaults |
| Medium model | Around 24B, or a small model with a 32k window |
| Large model | 70B and up with a 64k+ window |

A preset shows **in use** while every value it sets still holds, whether you
picked it or your settings just match it; when none in a row does, that row
shows **Custom**, with a button to the Changed tab. The Model size line says
how big a window your model server reports and which size fits it. Under
it, the **Context** box shows how full the last prompt was, the same meter
as the live view: green, amber past 70%, red past 90%.

They set the history kept word for word, how many facts, lessons and
past-conversation notes go in a prompt, how many tool groups go along
each turn (Large sends every tool), how many gestures are offered, and
how much of a web page or command output goes into the prompt. The sizes are rough
guides: what counts is the context window, so a small model on a server
card with room to spare can take Medium. The [tools pane](tools.md)
shows what each tool costs, for fine-tuning after. Size presets don't
touch the settings the others change, so you can use one of each.

A preset is a starting point, not a mode: it saves its values like any
other change, and you can change any of them after. `/preset` lists
them, `/preset assistant` or `/preset medium` applies one from the
terminal.

The page is served by Luna on your computer only (the live monitor's
server, `monitor.enabled`). Other sites open in your browser can't
change your settings: a change needs a key that only the page itself
carries, and requests from anywhere else are refused. Passwords, tokens
and keys are never sent to the page, only whether one is set.

### The settings pane

Press **Tab three times** (conversation, pages, tools, then settings)
for the everyday settings without leaving the terminal. `a` switches to
all of them, and a filter (`/`) always searches all of them. Each row
shows the name, its value and a line saying what it does:

<img width="1210" alt="The settings pane: the everyday settings grouped by voice, listening, mood and portrait, each with its value and a line saying what it does" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/ui-settings.png" />

- A dot before the name means it's set in your `config.json`; no dot,
  it's the default. Switches show green when on, grey when off.
- `↻` means a change takes effect on the next start; everything else
  applies at once, the same split `/set` uses.
- Passwords, tokens and keys show as `••••`, never in clear.

| Key | Does |
|---|---|
| Up / Down, PgUp / PgDn, wheel | Pick a setting |
| Space | Flip an on/off, step through a choice (`stt.mode`, `portrait.frame`...) |
| Enter | The same, or open a box to type a value: a number, text, or a comma-separated list |
| `/` | Filter: only the settings whose name or line matches, narrowing as you type. Esc clears it |
| `x` | Back to the default: takes the setting out of `config.json` (after a restart) |
| `a` | Everyday settings, or all of them |
| Esc | Cancel the edit box, clear the filter, then close the pane |

Values are checked before they're saved: a number has to be a number, a
choice one of its choices. A nested block like `mcp.servers` is shown but
edited in the file. What each setting is (its kind, allowed values and
explanation) lives in `config/schema.py`; a test fails if a setting in
`config.example.json` or the `/set` table isn't described there.

### /set

`/set` lists everything you can change, with its current value:

```
> /set
  [stt]
    stt.barge_in_margin              2.5
    stt.vad_threshold                0.4
    stt.model                        small   (needs a restart)
  [tts]
    tts.speed                        1.0
```

```
> /set stt.barge_in_margin 3.5
stt.barge_in_margin = 3.5 - saved
```

Changes are written to `config.json` immediately, so they survive a
restart. `/set` also takes any setting the settings pane lists (a
plugin's, the theme's...); those are saved for the next start. Most take effect at once; the few that don't (a Whisper model
size, a wake word file) say so rather than pretending.

That split is real, not cosmetic. Settings are read once at import and
copied into constants, which is why they can't normally change at
runtime. The ones worth tuning by ear are read from the config module
at the point of use instead, because tuning is a loop of *change it,
say something, listen, change it again* and a restart each time around
makes it useless.

`/mode` saves too: a mode you picked and then lost on restart is just
an annoyance.

---

# Logging

Writes to `~/.cache/ai-voice/ai-voice.log`, rotating so it can't grow
without bound. `/log` tails it without leaving the app.

It records decisions, not just errors. "TTS failed" is a line anyone
would write; the one that earns its keep looks like this:

```
[barge-in] fired | level=0.0412 baseline=0.0040 needed>0.0100
           speech=0.96 threshold=0.65 held=0.35s
```

A baseline sitting exactly on the floor means calibration ran during
silence, which is a bug that otherwise costs a screenshot and an hour
to find.

```json
"logging": { "enabled": true, "level": "info", "max_kb": 1024, "keep": 3 }
```

`debug` adds every VAD decision and tool argument, which is a lot;
`info` keeps what went wrong and the reasoning behind it.
