# Controls

| Key | Action |
|------|--------|
| Home | Push to talk: depends on the voice mode below |
| Home *(while the model is generating or the reply is playing)* | Cancel the turn |
| Enter | Send typed message |
| PgUp / PgDn | Scroll the conversation, or move in an open pane |
| Tab | Cycle conversation → pages → tools → settings → connections; the input bar names the next stop |
| F2 | Toggle mouse capture: see below |
| End | Jump back to the newest message |
| Esc | Close a pane or popup and go back to the conversation; in the conversation it does nothing |
| Ctrl+Q | Quit (Ctrl+C too) |

**Pages** (Tab once) opens Luna's pages, in the same order as the menu in
the browser: the chat, the portrait, the OBS address, the pose studio
(the debug viewer, for making and trying gestures) and the live monitor;
then projects, thoughts, memory and any page a plugin adds, like
the examples or the chess board; then settings, connections and the help
(every command and key, searchable). The browser menu puts a line between
those three groups. The chat, the portrait, the pose studio and the live
monitor open in windows of their own; the rest in your browser. Up/down or the wheel picks one; Enter, space or a click
opens it. `/help` opens the help page straight away.

<img width="1210" alt="The pages pane: the portrait, the OBS address, settings, the live monitor, thoughts, memory and help, each opening in your browser" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/ui-pages.png" />

**Connections** (Tab four times) lists every plugin and MCP server Luna
can reach, the terminal's side of the connections page (`/connections`):
each with whether it's on, why one can't start, and a switch. Space
switches one on or off (now, and saved), `r` tries one again that's on
but didn't connect, and Enter opens a plugin's own settings in the
settings pane.

## Chatting in the browser

<img width="1210" alt="Luna's chat window with the menu open beside the portrait, which is reading in its room" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/web-ui-menu.jpg" />

With Luna running, type /chat (or pick Chat in the Tab pane): it opens in a
window of its own, like the portrait. Or open `http://127.0.0.1:8792/chat/`
in any browser. It's the same conversation as the terminal, not a second one: what
you type in either shows up in both, the reply streams into both, and the page
starts with the conversation as it stands.

- Enter sends, Shift+Enter starts a new line. A /command works here too.
- The mic in the text box dictates: click it and talk, through the mic Luna
  already uses on this PC, and what you said lands in the text box (after
  anything already typed) for you to fix and send. It lights up while it's
  listening; click it again when you're done (one click, in any mode: it ends the
  recording and keeps what you said), or just press send: the mic stops and the
  words go out as soon as they're transcribed, nothing to review. Your words show
  in the box as you talk (dimmed, about once a second), and when you stop the
  full transcription replaces them, as accurate as ever (`stt.live_text`; off,
  it all lands at the end). It has no time limit of its own (an hour at most, in
  case the mic is left on): `max_seconds` and `manual_max_seconds` are for what
  you say to the agent, not dictation. While a reply is being generated or spoken, a click
  stops it, as HOME does. In hands-free mode (`open`) it still switches
  hands-free on and off. HOME, the tray's Talk and the terminal send what you
  say straight to the agent.
- While a reply is being generated, the send button turns into Stop. Only a click
  stops it: Enter in an empty box does nothing, so a double tap of Enter never cuts
  off the reply you just sent.
- Under each reply: copy, **say it again** (the speaker plays that
  reply through your speakers in the configured voice; click it again, or Stop, to
  end it, and a new turn cuts it off; it works with speech off too), and the thumbs. In replies,
  code shows in a box with its own copy button.
- **↻ try again**, on the latest reply (or `/retry`): that reply is thrown
  away and the model answers your message again. Only where that's safe to do
  twice: not after a reply that used a tool (it would run the command, send
  the email or set the reminder again), not when your message had a file,
  and not after a guest's turn or once something else has come since. The
  mood doesn't read the message a second time, and nothing is picked out
  of it for the memory store or reminders again; the thought log keeps both
  replies. It works while the old reply is still playing (that's cut
  off), not while it's still being generated, and not while the agent has walked away.
  If the new reply fails, the server down say, the first reply comes back.
- The paperclip sends one picture (jpg, png, webp, up to 10 MB) or one text,
  Markdown or PDF file with your message. Pasting a picture or dropping a file
  on the page works too. A picture needs a model that can see.
- When a tool asks first (writing a file, running a command), the question
  shows in the page with Allow and Deny. Answering it in either place answers
  it in both. If you're in another window when a tool asks, a desktop notification
  says so; clicking it brings the chat back. Your browser asks once whether to
  allow notifications, the first time you click in the chat. `tools.notify_asks`
  in settings turns it off.
- Your messages are on the left, the agent's in the middle, and its notes (a
  tool that ran, a vote, a summary of last time) in small yellow boxes on the
  right; click a long one to open it.
- The header is the same on every page. The logo opens the menu:
  Chat, Portrait, Pose studio and Live monitor (the last three in windows of
  their own, the same as /portrait, /pose and /monitor); then Projects,
  Thoughts, Memory, Examples and any plugin's page; then Settings,
  Connections and Help; and Exit (click it twice: it quits Luna, the same as
  /quit). A line sits between each group. The persona's name and mood sit beside the
  logo, the current stage is in the middle (on another page it links back to
  the chat, handy when a tool is waiting for you), and Online, top right,
  opens what Luna is running on: status, mood, voice, memory, speech,
  model, and how fast the model wrote the last reply (tok/s, also shown
  after the model's name in the terminal). It turns red and says Offline
  when the page can't reach Luna.
- Alt+Left goes back, as in any browser. Right click gives Copy and Select
  all (all of the conversation); in the text box Cut, Copy, Paste and
  Select all, and on a misspelt word its likely spellings at the top: click
  one and it replaces the word (Ctrl+Z undoes it). The suggestions need
  `pyspellchecker` (in the installer's list; `pip install pyspellchecker`
  into Luna's venv on an older install). Shift+right click gives the
  browser's own menu. The first Paste may ask to allow the clipboard.
- As the text box grows, the conversation moves up with it.

Like Luna's other pages it only answers on this computer (127.0.0.1).

To use only this page, with no terminal screen at all, start Luna with
`./start_web.sh` (`start_web.cmd` on Windows; the same as `./start.sh --web`):
the page opens in a window of its own, without an address bar, the terminal
can close, and the icon sits in the system tray. Closing the window leaves
Luna running there; with no tray to show it in, closing the window quits it
([install](install.md) has the rest). Plain `./start.sh` is the terminal, and both stay: the terminal is the
one for a server or an SSH session.

## Selecting text

Mouse capture is **off** by default, so you can select and copy from the
conversation the way you would anywhere else.

The two are mutually exclusive, not a bug: turning on mouse support
enables terminal mouse reporting, which means the terminal hands drags
to the application instead of making a selection. You get wheel
scrolling and lose copy-paste. In a window full of log lines and error
messages that's the wrong trade, and PgUp/PgDn/End already scroll.

`F2` swaps between them live, and `/mouse` does the same while also
remembering the choice:

```json
"ui": { "mouse": false }
```

Most terminals also let you hold **Shift** while dragging to bypass
mouse reporting, so you can select even with capture on.

Slash commands:

| Command | Action |
|---------|--------|
| `/mode` | `auto`, `manual` or `open`: switch without restarting |
| `/mic` | What the voice detector measured on the last recording |
| `/barge` | Whether talking over the speech will work, and the levels |
| `/wake` | Wake word status and live scores |
| `/hear` | Whether the model gets the recording of what you said |
| `/reminders` | List what's scheduled, with countdowns |
| `/calendar` | The next seven days from your calendars ([calendar.md](calendar.md)); `/calendar refresh` reads them again; `/calendar connect` signs in to Google Calendar for writing |
| `/cancel N` | Cancel reminder N |
| `/when ...` | Test how a time phrase is read, without scheduling it |
| `/alarm ...` | Set a wake-up: `/alarm 7:30am`, `/alarm every weekday at 6` |
| `/alarms` | List them, numbered for `/cancel` |
| `/snooze [n]` | Ring again in n minutes |
| `/alarm off` | Stop one that's ringing; `/alarm test` hears the tone |
| `/look` | List windows, or test a screenshot |
| `/camera` | Webcam: `/camera on`, `off`, `list`, `test` |
| `/presence` | Webcam presence: `/presence on`, `off`, or status |
| `/nightstand` | What the avatar has with it and what's still on its [nightstand](portrait.md#the-nightstand): `/nightstand mochi` hands it something (`book`, `mochi`, `cup`, `glowsticks`, `blanket`, `binky`, or anything added to `portrait/nightstand.json`), `/nightstand off mochi` puts it back, `/nightstand off` puts everything back |
| `/coffee` | A cup of coffee for the avatar ([portrait.md](portrait.md#the-nightstand)): `/coffee` pours one now, `/coffee sip`, `/coffee off` |
| `/read` | The avatar reads its book until you talk to it, a chapter each time ([portrait.md](portrait.md#the-book)): `/read` now, `/read off`, `/read page`, `/read look`, `/read notes` for what it wrote about each chapter, `/read chapter 3` to move the bookmark |
| `/music` | What's playing. `/music play <song, artist, album or folder>` (nothing after it: everything, shuffled), `queue`, `pause`, `resume`, `next`, `back`, `stop`, `volume <0-100>`, `library`: the music player ([music.md](music.md#playing-your-music)). With `music.url` set, also what the music listener reported (style, tempo); `/music now` listens again |
| `/plushie` | The avatar hugs Mochi, the moon-cat plushie ([portrait.md](portrait.md#the-nightstand)): `/plushie` now, `/plushie off`, `/plushie squeeze` |
| `/doze` | The avatar pulls a blanket round itself and dozes off ([portrait.md](portrait.md#gestures)); it starts by itself late at night. `/doze` now, `/doze off` ends it |
| `/people` | Known people ([people.md](people.md)): `/people enroll face\|voice <name>`, `/people forget <name> [face\|voice]`, `/people cancel` |
| `/log` | Tail the debug log without leaving the app |
| `/mood` | The current mood values, and what moved them: `/mood reset` to clear |
| `/pages` | Joined-up notes per subject ([memory.md](memory.md#pages)): `/pages <subject>`, `rebuild`, `forget <subject>` |
| `/conclusions` | Stored conclusions about each person, drawn from past conversations ([memory.md](memory.md#conclusions)): `/conclusions <name>` (or `me`), `why <n>`, `wrong <n>`, `restore <n>` |
| `/profile` | The short profile of you and each known person ([memory.md](memory.md#profiles)): `/profile <name>` (or `me`), `rebuild`, `forget <name>` |
| `/offers` | Things the watchers have found to offer you ([offers.md](offers.md)): `/offers now`, `on`, `off`, `unmute` |
| `/good`, `/fix <reply>` | Keep the last reply, or your better version, as an example for patches ([patches.md](patches.md)) |
| `/examples` | How many examples there are. `/examples next` shows the oldest one waiting, then `/examples approve`, `bad` or `drop`; `list`, `show <id>`, `edit <id> <reply>`, `delete <id>` ([patches.md](patches.md#from-the-terminal)) |
| `/retry` | The last reply again, like ↻ on the chat page |
| `/facts` | The stored facts: `/facts all`, `/facts retired`, `/facts unsure`, `/facts log` (every change and who made it; `/facts log 42` for one fact), `/facts pin 42` (always in the prompt; `unpin`, `pinned`) |
| `/skills` | Saved recipes: `/skills show`, `forget`, `restore <n>` |
| `/projects` | Ongoing work: `/projects show`, `done`, `pause`, `resume`, `drop <n>`, `wrong <note>`, `unplan <n>`, `work <n>`, `keep <n>`, `play <n>`, `changes <n>`, `collect <n>`; the whole list is in [projects.md](projects.md) |
| `/situation` | The live lines added to every prompt (window, music, load, plugins, next reminder, what the avatar is holding, clothes that are off) |
| `/outfit` | The avatar's clothes on a human model: `dressed`, `underwear`, `off <piece>`, `on <piece>`; alone, what it's wearing |
| `/rave` | The rave set: a pacifier and a glow stick in each hand (pink and blue). `on`, `off`, or alone to swap. The fists stay closed round the sticks whatever gesture plays, and music gets the glow stick dance |
| `/blanket` | A blanket round the avatar's shoulders: `on`, `off`, or alone to swap. It's rigged, so it moves with the arms, and it fits the human and robot models |
| `/portrait sounds` | The sounds some gestures make: `on`, `off`, or a volume like `50%` |
| `/portrait clothes <mode>` | How the conversation changes the avatar's clothes: `model` (its own choice, with `change_outfit`), `both` (plain words too), `tags`, `gestures` (follow the gesture setting), `off` |
| `/voice` | List voices, or switch: blends too |
| `/context` | What every turn sends, in tokens, against the model's context length |
| `/mouse` | Wheel scrolling vs. being able to select text |
| `/scroll` | Why the wheel isn't scrolling: pane sizes and what the terminal sent |
| `/set` | List every setting, or change one: saved to `config.json`. The settings pane (Tab three times) shows the everyday ones |
| `/settings` | Every setting in your browser: switches, sliders, search and presets |
| `/preset` | `assistant`, `companion` or `streamer`, and `small`, `medium` or `large` for the model: several settings at once |
| `/tools` | Which tools the model can call, what each costs: Tab twice to change, and to set read/write/execute permissions |
| `/tooltest` | Whether this model *actually* calls them |
| `/repair` | Record past reminders as the tool calls they really were |
| `/plugins` | What's installed, then `/<name> on`, `off`, or status |
| `/allow` | Whether file changes and commands are asking; `/allow off` ends a session's allow-all for both ([files.md](files.md#yes-to-all-commands)) |
| `/minecraft ...` | `on`, `off`, `goal <what>`, `pause`, `resume`: see [Games](games.md#minecraft) |
| `/adventure ...` | `games`, `game <name>`, `on`, `off`, `play`, `pause`: the library of text adventures (Zork, Starcross...) in `games/`, see [Games](games.md#text-adventures) |
| `/vibecity ...` | `on`, `off`, `play`, `pause`, `goal <what>`: the agent plays mayor in your open Vibe City window, see [Games](games.md#vibe-city) |
| `/ask ...` | `on`, `off`, `use claude`, `auto on`/`off`, `log`, or a question: asking a bigger model, see [Asking a bigger model](ask.md) |
| `/home ...` | `on`, `off`, `refresh`: your smart home through Home Assistant, see [Home automation](home.md) |
| `/openserp ...` | `on`, `off`, some words to search, or `read <url>`: your own search server behind web search, see [Web](web.md#your-own-search-server-openserp) |
| `/discord approval ...` | `auto`, `discord` or `desk`: who approves Discord's commands and file changes |
| `/cron` | Scheduled jobs, and when each last ran |
| `/mcp` | MCP servers: connected or not, and their tools. `/mcp <name>` shows one with every tool it provides, `/mcp <name> on\|off` connects or disconnects it (saved) |
| `/chat` | The chat page in a window of its own: the same conversation as here |
| `/portrait` | The animated portrait; `/portrait obs` for an OBS source |
| `/pose` | The pose studio in a window of its own |
| `/monitor` | The live view in a window of its own |
| `/thoughts`, `/memory` | The browser pages: the reasoning log, the memory store |
| `/thoughts tools [n]` | The tools the last turn could call, or the one n back, and which groups were kept back |
| `/thoughts asked [n]` | What the last turn that asked a bigger model asked, and the whole answer |
| `/help` | Points at Tab, and says which mode you're in |
| `/keys` | Hotkey + socket diagnostics |
| `/clear` | Wipe the conversation and saved history |
| `/quit` | Exit |

## Theme

**The web pages** (chat, settings, projects, thoughts, memory and the rest)
have six colour themes: purple (Luna's own), midnight blue, forest, ember,
mono and light. Pick one in the Theme section of the settings page, or with
`/set ui.theme light`. It's
saved in `config.json`, so every browser and window shows the same one, and
open pages switch straight away. The station pages on phones and the
portrait keep their own look.

Every colour on those pages is a mix of eleven theme colours (in
`web/themes.py`: the background, text, two accents and so on), so a new
theme is one more entry there.

**The terminal** has its own colours, under `theme` in `config.json`:

```json
"theme": {
    "accent": "#ff87d7",
    "border": "#b48cff",
    "user":   "#5fd7ff",
    "agent":  "#ff87d7"
}
```

Keys: `accent`, `border`, `title`, `label`, `text`, `value`, `agent`,
`user`, `system`, `ok`, `warn`, `footer`, `dim`, `prompt`, `link`.
Terminals without truecolor fall back to the nearest 256-colour match.

---

# Voice Modes

How HOME behaves. Set `stt.mode` in `config.json` or switch live with
`/mode <name>`.

| Mode | HOME | Recording ends when |
|------|------|---------------------|
| `auto` | starts listening | you stop talking (default) |
| `manual` | starts recording immediately | you press HOME again |
| `open` | arms the mic and leaves it armed | you stop talking, then it re-arms |

```
auto   - the quick question. Waits for you to speak, stops on silence.

manual - records the moment you press and ignores silence entirely, so
         you can think, trail off and come back. Press again to stop.

open   - hands free. Speech starts a turn, silence ends it, Luna
         answers, and the mic re-arms. HOME toggles the whole loop.
```

HOME means two different things depending on when you press it, and the
difference is decided by whether the microphone is open:

| | idle | while recording | while thinking or talking |
|---|---|---|---|
| `auto` | start a turn | cancel it | cancel it |
| `manual` | start recording | **finish, and answer** | cancel it |

In manual mode the second press is a request for an answer, not a
change of mind, so it ends the recording and leaves the turn alone. If
you do want to abandon one, press again once the model is generating. A cancel
during recording throws the audio away rather than transcribing it and
then refusing to answer.

Pressing HOME to talk also stops any speech playing at the time (a
reminder, a stream-chat reply), so the mic hears you and not the speakers. And a
HOME pressed right after you hit Enter, while the last reply is still being
generated, cancels the message you just sent too.

Open mode only records *between* turns, never while Luna is speaking,
and waits `settle_seconds` after the speech ends before re-arming:
otherwise the voice out of the speakers retriggers the mic and the agent
answers itself. Headphones make it moot.

Barge-in is the exception to that rule, and it has its own section
below. With a wake word loaded, open mode waits for the wake word instead of
starting on any speech at all.

## Keeping it quiet

Switch off `tts.enabled` (the settings pane, Tab three times, or
`/set tts.enabled false`) and the replies stay on screen only. The
speech server keeps running, so switching it back on is instant.
Switched off while speech is playing, it stops at the end of the sentence,
and the TTS line at the top says "voice off". Alarms still ring, and
stations speak on their own. The speaker under a reply still plays it:
off means not every reply is spoken, not that you can't hear one.

---

# Speech Detection

Speech is detected with [Silero VAD](https://github.com/snakers4/silero-vad),
a small speech/not-speech model, rather than by measuring loudness. A
level meter can't tell your voice from a fan, so the bar has to sit high
enough to ignore the room, which makes it late to trigger *and* prone
to cutting off quiet syllables. Silero knows the difference, and only
ends a turn below `threshold - 0.15`, so trailing off doesn't end the
recording.

Without `silero-vad` installed it falls back to an RMS detector that
calibrates against your noise floor. `/mic` says which is running:

```
vad=silero | speech above 0.40, ends below 0.25 | last peak=0.0210 |
triggered=True | captured=3.4s | mode=auto
```

Cutting off or slow to start? Lower `vad_threshold` to 0.25-0.3.
Triggering on background noise? Raise it to 0.5-0.6.

```json
"stt": {
    "mode": "auto",
    "vad": "auto",
    "vad_threshold": 0.4,
    "model": "small",
    "language": "en",
    "sensitivity": 1.0,
    "silence_seconds": 1.2,
    "max_seconds": 60,
    "manual_max_seconds": 300,
    "no_speech_timeout": 8,
    "settle_seconds": 0.6
}
```

| Key | Default | Purpose |
|-----|---------|---------|
| `mode` | `auto` | `auto`, `manual` or `open` |
| `vad` | `auto` | `silero`, `energy`, or `auto` |
| `vad_threshold` | `0.4` | Silero speech probability. Lower picks up sooner |
| `model` | `small` | Whisper size: `tiny`, `base`, `small`, `medium` |
| `language` | `en` | `null` to auto-detect (unreliable on short clips) |
| `sensitivity` | `1.0` | Energy fallback only. >1 triggers more easily |
| `silence_seconds` | `1.2` | Quiet time before it stops and transcribes |
| `max_seconds` | `60` | Cap on one recording in auto/open (not the chat page's mic: dictation runs until you stop) |
| `manual_max_seconds` | `300` | Backstop in manual (the same) |
| `live_text` | `true` | The chat page's mic shows your words as you talk. A Whisper pass about once a second while you dictate: some CPU |
| `no_speech_timeout` | `8` | Give up if you never start talking (auto only) |
| `settle_seconds` | `0.6` | Pause before re-arming in open mode |

---

# Barge-in

Start talking while a reply is playing and the speech stops.

The problem is that your microphone hears the speech too, and Silero is quite
right to call that speech. There's no acoustic echo cancellation here, so
the only honest discriminator left is loudness: the speakers reach the mic
attenuated by the room, yours doesn't.

So the first half-second of playback measures how loud the speech is **at your
microphone**, and after that it takes both a confident speech
classification and a level well above that baseline, held for
`barge_in_seconds`, to count as an interruption. On headphones the
baseline is near silence and this is trivially reliable. On speakers it
depends on your volume.

`/barge` shows you the numbers:

```
barge-in on | speech level at your mic=0.0061 | you need 0.0153 to cut in |
loudest you hit=0.0402 | best speech score=0.91
```

Cutting itself off? Raise `barge_in_margin`. Won't trigger no matter
how loud you are? Lower it, or wear headphones.

```json
"stt": {
    "barge_in": true,
    "barge_in_seconds": 0.35,
    "barge_in_margin": 2.5,
    "barge_in_boost": 0.25
}
```

| Key | Default | Purpose |
|-----|---------|---------|
| `barge_in` | `true` | Needs Silero: the energy detector can't do this |
| `barge_in_seconds` | `0.35` | How long you must keep talking. Lower and a cough cuts the speech off |
| `barge_in_margin` | `2.5` | How much louder than the speaker bleed you have to be |
| `barge_in_boost` | `0.25` | Added to the VAD threshold while a reply is playing |

In open mode a barge-in skips the settle pause, because you're already
mid-sentence and waiting would eat the start of it.

A barge-in stops the *audio* only: the reply keeps generating and stays
on screen. Without echo cancellation to lean on this will misfire
occasionally, and when it does it should cost you the sound, never the
answer. Pressing HOME is the one that stops both.

---

# Hearing How You Said It (Optional)

Normally the model gets your words and nothing else: Whisper writes down what
you said, and a sigh, a laugh or a sarcastic tone are gone by the time
the model sees it. An omni model can take the sound itself. Turn this on
and the recording goes to the model along with Whisper's words, the same
way a screenshot goes along when the model looks at your screen.

```json
"stt": {
    "send_audio": true,
    "audio_max_seconds": 30
}
```

| Key | Default | Purpose |
|-----|---------|---------|
| `send_audio` | `false` | Send the recording with the words |
| `audio_max_seconds` | `30` | Longer recordings go as words only |

What it needs:

- **llama.cpp.** LM Studio doesn't take audio, so with LM Studio the model
  gets words only.
- **An omni model with its mmproj file.** Models llama.cpp can hear with
  include Qwen3-Omni 30B-A3B, Qwen2.5-Omni 3B and 7B, and Gemma 4 E2B
  and E4B. The mmproj goes in `MMPROJ=` or next to the model, the same
  as for vision.

What stays the same:

- Whisper still runs on every recording. Commands, history, memory and
  the transcript are all built from the words, so none of them change.
- The voice still comes from Kokoro or ElevenLabs. llama.cpp takes audio
  in but doesn't make it.
- With a model that can't hear, nothing is sent. llama-server says
  whether the loaded model takes audio, so this switch can stay on when
  you load a text-only model.

The recording is only part of the request for that one reply. It isn't
kept in history or in the transcript. Audio costs tokens, about 25 a
second on the Qwen omni models, so a long ramble makes the reply start
later; that's what `audio_max_seconds` is for. Recordings from relay
stations and satellites go along too.

`/hear` says whether recordings are being sent, and why not if they
aren't. If the server refuses one anyway, that reply is sent again as
words and recordings stay off for ten minutes before it checks again.

---

# Wake Word

Optional. Replaces HOME in open mode: say the wake word and recording starts.

[openWakeWord](https://github.com/dscripka/openWakeWord) runs a small
ONNX classifier over 80ms frames, cheap enough to leave running all day
without Whisper or the language model ever waking up.

There is no pretrained "hey Luna", and there won't be unless you make
one. Two options:

- **Use a stock phrase.** `hey_jarvis`, `alexa`, `hey_mycroft` and
  `hey_rhasspy` ship with the package and work immediately.
- **Train your own.** openWakeWord's training notebook turns synthetic
  samples into an `.onnx` you point `model` at. It takes about an hour
  and is the only way to get "hey Luna".

```json
"wake_word": {
    "enabled": true,
    "model": "hey_jarvis",
    "threshold": 0.5,
    "follow_up_seconds": 12,
    "cooldown_seconds": 1.0
}
```

| Key | Default | Purpose |
|-----|---------|---------|
| `enabled` | `false` | Off unless you ask for it |
| `model` | `hey_jarvis` | A built-in name, or a path to one you trained |
| `threshold` | `0.5` | Raise if it fires at the television, lower if it ignores you |
| `follow_up_seconds` | `12` | How long recording stays armed afterwards, so a follow-up doesn't need the wake word again |
| `cooldown_seconds` | `1.0` | Deaf period after a detection, so the tail of the phrase isn't heard as a second one |

`/wake` shows live scores for tuning the threshold. If the package or the
model file is missing it says so and open mode falls back to starting on
any speech.

---

# Talking From Another Window (Optional)

HOME works while the assistant's window is focused, everywhere, with no
permissions and nothing to configure. That covers normal use and is all
most setups need.

If you want to start a turn *without* focusing it (mid-game, or with
the browser in front) there's a control socket at
`$XDG_RUNTIME_DIR/ai-voice.sock`. Bind a key to poke it:

```conf
# hyprland.conf
bind = SUPER, HOME, exec, python3 ~/luna-ai/ai-voice-ctl.py ptt
```

```lua
-- hyprland.lua
hl.bind("SUPER + HOME", hl.dsp.exec_cmd("python3 ~/luna-ai/ai-voice-ctl.py ptt"))
```

`ai-voice-ctl.py` is stdlib-only and needs no virtualenv, which matters
because `exec` runs outside it. It takes `ptt`, `stop` or `quit`, so any
script or panel button can drive the assistant. `stop` never starts a
turn: it stops whatever is running, a reminder or a chat reply as well
as your own turn.

> Keep a modifier. A bare `HOME` bind is swallowed compositor-wide, so
> `Home` stops working in your terminal, editor and browser, including
> the assistant's own prompt.

This is also the better way to use vision: focus the window you care
about, hit the bind, and talk. The assistant never takes focus, so the
screenshot is of what you were actually looking at rather than of Luna's
own terminal. See [Vision](vision.md#vision).

The same socket works on Sway, KDE or GNOME; only the bind syntax
changes.

**Windows.** Python there has no unix sockets, so Luna listens on a
random localhost port instead, and writes the port and a random key to
`%LOCALAPPDATA%\ai-voice\control.json`. `ai-voice-ctl.py` reads that
file, so the commands are the same. A command without the key is
ignored, which keeps a web page that finds the port from driving Luna.
Bind it with [AutoHotkey](https://www.autohotkey.com/) (v2):

```ahk
#Home::Run 'pythonw ai-voice-ctl.py ptt', 'C:\Users\you\luna-ai'
```

`pythonw` runs it without a console window flashing up.

**macOS** has unix sockets, so it works as on Linux: point a
Shortcuts, Hammerspoon or skhd bind at `python3 ai-voice-ctl.py ptt`.
