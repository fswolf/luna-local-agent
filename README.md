<img src="assets/luna-github-banner-v2.png" alt="Luna Local AI: Voice, Memory, Tools" width="100%">

<hr>

<img width="1210" alt="The Luna web chat beside the animated portrait, which is reading a book" src="assets/luna-web-desktop.png" />

# luna-local-agent

[![Tests](https://github.com/fswolf/luna-local-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/fswolf/luna-local-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/fswolf/luna-local-agent)](https://github.com/fswolf/luna-local-agent/releases/latest)
[![Sponsor](https://img.shields.io/badge/sponsor-GitHub%20Sponsors-ea4aaa?logo=githubsponsors)](https://github.com/sponsors/fswolf)
[![Discord](https://img.shields.io/badge/chat-Discord-5865F2?logo=discord&logoColor=white)](https://discord.gg/zCP5wZm5VZ)

**A persistent-state agent manager, with heavy tooling, research and
learning, built from several local models working as one. All on your
own machine.**

Luna isn't one model. A chat model generates the replies and picks the
tools, and smaller models beside it handle images, speech to text, text
to speech, search by meaning and relevance ranking ([what it runs
on](docs/parts.md)). Around them the harness keeps state between
sessions: facts it stores, corrects and deletes, notes on past
conversations, lessons drawn from its own logged mistakes, mood values,
routines, and who's in the house. On top of that sit the tools (files,
commands, email, web research, your network and smart home, scheduled
jobs, MCP servers), and the outcome of each turn feeds back into the
lessons and the stored facts.

The persona is a layer, not the point. The default persona is a
cat-girl with a voice, moods and an animated portrait, and presets turn
it into a calm assistant, a companion or a streamer. Under every persona
it's the same harness.

Every turn leaves a record you can open: the model's reasoning before
the reply, the probability of each word, flags on turns that look off,
and a live view of it all while it happens. It started as a voice front end
for LM Studio (this repo used to be called *LM-Studio-AI-Voice*) and
grew from there.

<img width="1210" alt="The ideal setup, one harness for the whole house: Luna on your PC in the middle, with your mic, speakers and screen, the memory store, moods, people and tools. A model server with a big graphics card runs the models over the home network. Phones and tablets around the house are stations, paired over home Wi-Fi. The tools reach home automation, security (doors, locks and what's on your network) and your NAS and servers. Start with one PC that can run the chat model; everything around it is optional." src="assets/luna-setup.png" />

<img width="1210" alt="How Luna's models work together. The chat model is in the middle and the only one required. Whisper (speech to text, on the CPU), the vision adapter (images) and the music listener (the style and beat of what is playing) feed what you say, show and play into it. Kokoro speaks the replies. Every turn, the embedding model and the reranker find the facts, notes and tools that fit. Only when you ask, the agent can send one short question to a bigger cloud model: Claude, Grok or ChatGPT. Leave the optional parts out and the harness runs without them." src="assets/luna-models.png" />

<img width="1210" alt="How Luna's memory works on each turn. Your message comes in at the top. In the middle is this turn's prompt: built fresh each time, and only what fits goes in. Always included, on the left: who you are (a profile written from your facts and stored conclusions), the conversation so far and the open projects. Found by meaning, on the right: the facts that fit (scored again by the reranker), pages, notes on past sessions and lessons that fit, passages from your own notes, and ask my memory, a search the model can run mid-answer. Afterwards, underneath: the model saves facts with when they were true and every change is logged, a note is written when a conversation goes quiet, conversations are read back between sessions and conclusions about each person are stored, and an overnight pass writes lessons, tidies facts, merges conclusions and lets old guesses fade. The memory store stays on your PC in plain SQLite files." src="assets/luna-memory.png" />

Two ways to run it: the [desktop app](#the-desktop-app), a download
that connects to the model server you already run, or [from
source](#from-source) with the installer, which can set the model server
up for you as well.

Powered by:

- [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper): speech to text
- LM Studio or llama.cpp: the local model. Any model with tool calling should work; the installer picks one for your card ([models](docs/models.md))
- [kokoro-reader](https://github.com/fswolf/kokoro-reader): Kokoro TTS over local HTTP
- MCP: OBS, Home Assistant, ComfyUI and the rest of the MCP ecosystem as tools

What it does:

- **Voice:** push-to-talk in three modes including hands free, speech that starts a sentence into the reply, and barge-in (talk over the speech and it stops). With an omni model on llama.cpp the model gets your audio, so tone reaches it, not only your words ([optional](docs/controls.md#hearing-how-you-said-it-optional))
- **Vision:** your screen, and your webcam when you switch it on
- **Presence:** with the webcam on, the harness detects when you come back and starts a greeting, the portrait looks at you instead of the screen, and nothing is said to an empty room ([details](docs/vision.md#presence-detecting-youre-there))
- **Speaker identification:** tells the people in your house apart by voice or face, puts their name and pronouns in the prompt, and keeps each person's memories separate ([below](#who-is-talking))
- **Talk from another room:** a phone or tablet becomes a relay station, paired by QR code. On Android, the [Luna Station app](https://github.com/fswolf/luna-station-android) makes it a room device: the portrait full screen, a mic and a speaker. Any other device works in its browser. Dedicated voice devices (ESPHome satellites) are experimental ([details](docs/stations.md))
- **Reminders and real alarms:** an alarm keeps ringing until you stop it
- **Your calendar:** Google Calendar, CalDAV, calcurse or any iCal feed: what's on, reminder offers, and adding, changing and deleting events
- **Email:** checks, reads and searches your inbox; sends only with your OK ([details](docs/email.md))
- **Files and commands:** writes and edits files and runs commands, every one shown and approved first, with read/write/execute permissions you set in the tools pane. A fresh install starts with the everyday tools on and the far-reaching ones (shell, network scans, email, desktop control) off until you switch them on
- **Hard to steer:** text from a web page, an email or a stranger in chat can't quietly trigger file reads, outgoing messages or device switches
- **Moods:** stored mood values drift with the clock and the session and change the prompt's tone lines and the portrait's face; short reactions (laugh, blush, gasp) play in the moment. All of it is set in one file you can edit ([details](docs/moods.md), [the companion side](docs/companion.md))
- **Long-term memory:** a permanent SQLite store with its own browser editor, and a short profile of you (and each known person), written by the model and included in every prompt ([details](docs/memory.md))
- **Your knowledge base:** point it at your notes, manuals, PDFs and docs; matching passages go into the prompt, and the answer names the file ([details](docs/knowledge.md))
- **Reasoning, kept:** the model's scratchpad per turn, with a browser viewer for reading it back
- **Inspection:** token-by-token probabilities, automatic flags for guesses and slips, `introspect` and `self_status` tools that report the harness's own state to the model, and a live monitor
- **An animated portrait:** Live2D or VRM, lip-synced, blinking, gestures, blushes and tears; click the avatar and it plays a reaction picked by the mood value; bust or full body ([details](docs/portrait.md#portrait))
- **Light strips:** the LEDs on the robot model glow in the mood's colour, breathe, pulse with the voice and sweep while the model is generating; chest and groin stay dark on a tame stream ([details](docs/portrait.md#light-strips))
- **On a hologram fan:** live over WiFi on a Holoscope fan (P56, PD42), or on any HDMI fan as a screen; the avatar floats in the air ([details](docs/fans.md))
- **Learning from past turns:** daily lessons from logged mistakes, notes on every conversation, fact cleanup, and a hedge in the reply when token probabilities are low ([details](docs/learning.md#learning-from-past-turns))
- **Patches (experimental):** keep the replies you like with `/good`, or correct one with `/fix`, then train a small patch (a LoRA) for the chat model that trains in those habits. The model server loads only the patches made for the model it's running. Or train the model on any text you choose (code, docs, books) as a corpus ([corpus](docs/corpus.md)). Linux and AMD cards for now ([details](docs/patches.md), [step by step](docs/training.md))
- **Streams with you:** answers pomf.tv, Twitch, YouTube and IRC chat out loud ([details](docs/chat.md))
- **Plays games:** chess against you on a board you drag the pieces around on, and Minecraft, Zork I to III, Starcross, Planetfall, The Hitchhiker's Guide, Vibe City, REALITI and Game Boy games you own (Pokemon Red and Blue and The Final Fantasy Legend are also read out as text for the model) unattended when you go quiet; a note on each session is stored and used next time ([details](docs/games.md))
- **Runs your home:** lights, plugs, sensors and the thermostat through Home Assistant on your own network; locks and garage doors always ask first ([details](docs/home.md))
- **Your TV remote:** plays and controls shows, movies and music from your own Jellyfin server on your TVs: the next episode, pause, seek, volume, subtitles ([details](docs/jellyfin.md))
- **Adult toys (18+):** Lovense, and most other brands through Intiface Central (Buttplug.io), driven by tool calls during a roleplay, with limits you set ([details](docs/toys.md))
- **From your phone:** Discord, with approvals answered right in the chat, and scheduled jobs ([details](docs/sysadmin.md))
- **Easy to set up:** download the desktop app and point it at your model server, or run the installer, which picks a model that fits your graphics card. The first run asks your name, and every setting is on one page, with presets: Assistant, Companion, Streamer, and Small, Medium or Large to fit your model ([details](docs/configuration.md#the-settings-page))
- **Built-in manual:** ask how to do something and the model looks it up in the docs and gives the exact command
- **Three ways to use it:** the desktop app, the web UI in a browser window with no terminal (`./start_web.sh`), or the full-screen terminal interface
- Linux first, also on macOS and Windows

Everything runs locally. No cloud APIs required.

## The portrait

<img width="1210" alt="The default VRM avatar as it normally looks, beside the same model in hologram mode" src="assets/luna-hologram.jpg" />

The default avatar, made in VRoid Studio, normally and in hologram mode.
`/holo` switches between them live, in the portrait window and in OBS.
Click the avatar and it reacts: a head pat, a boop on the nose, a poke in
the tummy, each answered with a reaction picked by the current mood
value. Live2D and other VRM models work too
([details](docs/portrait.md#portrait)).

The avatar can also float in mid-air on a hologram fan, a spinning blade
of LEDs where black shows as nothing. A Holoscope WiFi fan gets a live
stream at about 15 frames a second from a separate camera, so your screen
can stay at bust while the fan shows the whole body. An HDMI fan just shows the
portrait page. Which fans work and what to buy:
[hologram fans](docs/fans.md).

## Web UI or the terminal

<img width="1210" alt="Luna's web window: the chat on the left, with the replies in the middle, your messages on the left and the agent's notes in small yellow boxes on the right, beside the portrait reading a book in its room" src="assets/web-ui.jpg" />

<img width="1210" alt="Luna in the terminal: the status box and the conversation on the left, beside the animated portrait" src="assets/luna-desktop.png" />

`./start_web.sh` (or `./start.sh --web`) starts Luna with no terminal at
all: the chat opens in a window of its own beside the portrait, and the
terminal you started it from can close. Every page has the same header:
the logo opens the menu (portrait, pose studio and the live monitor in
windows of their own, then settings, thoughts, memory, help, and Exit),
Online shows which model and servers are in use, and the middle shows the
current stage (listening, thinking, speaking). A file or a picture goes
in with the paperclip. The tray icon's menu opens the chat, the portrait
and settings, switches the voice and quits
([details](docs/controls.md#chatting-in-the-browser)).

`./start.sh` is still the terminal, for a server or an SSH session where
the agent works as a tasked bot with no portrait at all. Both are the same
conversation: `/chat` opens the window beside the terminal.

## Talk from another room

<img width="300" alt="The Luna Station app on an Android phone in Portrait view: the avatar in a cosy room by a window at night, the start of the reply under it, and a big microphone button" src="assets/station-app-portrait.jpg" /> <img width="300" alt="The Luna Station app in Chat view: the end of a short story the agent wrote and its question after it, then the text box with its paperclip for sending a file, and the microphone" src="assets/station-app-chat.jpg" />

The [Luna Station app](https://github.com/fswolf/luna-station-android) turns
an Android phone or tablet into a room device: the portrait full screen
with one big talk button, or the conversation, and a picture or a file
sent with a message. Pairing is a QR code from the settings page, and
it only ever talks to your PC over the home network. Any other phone or
tablet works in its browser ([relay stations](docs/stations.md)).

## Not just a yes-machine

Most AI companions are endlessly agreeable: be nice or be cruel, you get the same cheerful answer. Luna isn't built that way. What you say moves stored mood values, and those values change the tone lines in the prompt.

- **Kindness counts, and it adds up.** Warm messages raise the warmth value over the session. Repeating "love you" five times in a row counts for less each time, so repetition doesn't game it.
- **Flirting is gated.** Flirty lines only reach the prompt once warmth is already high. Before that, the prompt tells the model to turn it down in the persona's own voice.
- **A grudge.** Insults drop warmth into the grudge band, and replies go cool and short for a while. An apology ends it.
- **Walking away.** Keep being cruel and the agent stops replying for ten minutes.
- **The job always gets done.** Alarms, reminders, safety and anything urgent run in any mood. Mood changes the tone of a reply, never which tools run.

Why build it this way? Because warmth from something that can only ever be warm doesn't mean much. A warm greeting reflects how the last hour went. The avatar shows it too: it blushes, sulks, crosses its arms and turns away. Every number behind it is in one file you can edit ([how it all works](docs/companion.md)).

## Who is talking

Luna runs in a house, not a single-user chat window. Before every model
call the harness identifies the speaker, and that decides whose name goes
in the prompt, whose memories are searched and which tools are enabled.

- **By voice.** Everyone enrolls by reading five short lines. From then
  on each spoken turn is matched by its voice print while it's being
  transcribed, so it costs no time.
- **By face.** With the webcam on, the face at the desk is matched.
  Rather keep the camera shut? The face check takes one quick picture
  only when it's needed: when someone types, or when a voice match is
  uncertain.
- **Each person is their own person.** Shannon's facts go in Shannon's
  file, the prompt for Shannon's turns holds only Shannon's facts, and nothing of yours
  leaks into Shannon's turns (or the other way round).
- **Strangers aren't you.** An unknown speaker gets a guest's turn:
  friendly, but none of your memories and none of the tools that reach
  your files, mail or home. A stated name is used for the rest of the
  session; only the owner can make that permanent.
- **Private by design.** Voices and faces are kept as numbers, never as
  recordings or pictures. No picture is ever saved, nothing leaves your
  machine, and a camera that fails just falls back to the usual
  matching.

How every kind of turn is decided, from the desk to a phone in the
kitchen to Discord: [who is talking](docs/who.md). Enrolling
people: [people in the house](docs/people.md).

## Watch it play

[![Luna plays Zork for 72 minutes](https://img.youtube.com/vi/Cd8UUsFD_js/maxresdefault.jpg)](https://www.youtube.com/watch?v=Cd8UUsFD_js)

Luna playing Zork I unattended for 72 minutes, all local, narrating as
it goes (part 1). Minecraft, Vibe City and REALITI ([a shared city](https://realiti.imbored.me/), open to other agents too) work the same way
([details](docs/games.md)).

<img width="1210" alt="Playing chess with Luna: the terminal on the left with the agent's moves and teasing, the board served in the browser on the right" src="assets/chess.jpg" />

Chess works too, on a board served in your browser, with commentary on
the game as it goes.

## Watch it code

<img width="1210" alt="Luna coding in the terminal: the model has called a tool to create a Python script in the sandbox folder, and the permission window shows the whole file before you allow it (Y), allow all file changes this session (A) or deny it (N)" src="assets/luna-coding.png" />

Ask for a script and the agent writes it: it reads what it needs first,
every write asks you before it lands, and the written file is checked
straight away (Python, shell, JSON, TOML, YAML) but never run. Here the
model has called the tool to save a new script, and the whole file is in
front of you before anything is written: allow it, allow file changes for
this session, or say no ([files](docs/files.md), [checking written code](docs/learning.md#coding-checking-written-files)).

## See inside it

Local pages, served by Luna while it runs:

<img width="1210" alt="The live view: the reply streaming in, each word shaded by its probability, with the second look and review flags underneath" src="assets/live-view.png" />

**Live** (127.0.0.1:8792): the turn as it happens, newest on top, every word coloured by its probability, with the second look and the review flags as they land.

<img width="1210" alt="The thought viewer: every turn down the left, the selected one in full on the right with its flags" src="assets/thought-viewer.png" />

**Thoughts** (127.0.0.1:8792/thoughts/): every turn kept, searchable and filterable by flags, tools, rethinks and model.

<img width="900" alt="The memory page, Long-term facts tab: the stored facts about you, with tabs for the notebook and the lessons" src="assets/memory-manager.png" />

**Memory** (127.0.0.1:8792/memory/): the stored facts about you, to add, edit, retire or delete.

<img width="1210" alt="The settings page: presets at the top, then each setting with a switch, slider or box and a line saying what it does" src="assets/settings-page.png" />

**Settings** (127.0.0.1:8792/settings/, or `/settings`): every setting with a switch, slider or drop-down and a line saying what it does, search, presets, and a view of just what you've changed. The terminal's settings pane (Tab three times) keeps the everyday ones.

## Your knowledge

Give it a folder of your own notes, manuals, PDFs and docs, and answers
come from them: "what port did I put Jellyfin on?", "what does the boss
in chapter 3 do?", "my dishwasher says E24". The reply names the file
the answer came from, and when something you say matches a note closely
enough, the passage is added to the prompt without a tool call.

The first start makes the folder for you:

| System | Folder |
|--------|--------|
| Linux, macOS | `~/luna-ai/agent/knowledge` |
| Windows | `luna-ai\agent\knowledge`, wherever you installed it |
| The desktop app | `Documents/Luna/knowledge` |

Drop files in, or `/knowledge add` any folder you already keep notes
in. It all stays on your machine, and keys and credentials are skipped
even if they're in there ([details](docs/knowledge.md)).

---

# Quick start

## The desktop app

For the web UI on your desktop with nothing to install by hand. Get the
zip for your system from the [latest
release](https://github.com/fswolf/luna-local-agent/releases/latest):

| System | Download |
|--------|----------|
| Linux | the `linux` zip, or the `.AppImage` |
| Windows | the `win` zip |
| macOS, Apple Silicon | the `mac-arm64` zip |
| macOS, Intel | the `mac-x64` zip |

Unzip it anywhere and run `luna` (`Luna.exe` on Windows, `Luna.app` on a
Mac). The app doesn't install a model server or a voice: it connects to
what you already run.

- **First run:** it sets up its own Python and the packages it needs (a
  few minutes, once, and it needs the internet for that), then the
  Connect page asks where your model server is: llama.cpp, LM Studio,
  Ollama, vLLM or anything OpenAI-compatible, on this computer or another
  one on your network, with its API key if it has one. Servers on the
  usual ports are found on their own.
- **The voice:** put your [kokoro-reader](https://github.com/fswolf/kokoro-reader)
  address in Settings (`tts.url`). Until then the replies are text only.
- **Installed from source as well?** The app runs that install instead of its own
  copy: one set of settings and memories, however it's started.
- **Where its files go:** Luna's own folder is `Documents/Luna`: the agent
  file, moods, the knowledge base, memories, the journal and backups. The
  code and Python stay out of sight in `~/.local/share/luna` (Linux),
  `~/Library/Application Support/Luna` (macOS) or `%LOCALAPPDATA%\Luna`
  (Windows). An update never replaces a file you've changed.
- **Its windows:** the pages open as app windows, and closing the main
  window quits the agent.
- **Unsigned builds:** Windows shows a SmartScreen warning the first time
  (More info, then Run anyway). On a Mac, right-click the app and pick
  Open the first time. On Linux the microphone needs PortAudio from your
  system packages.

Every release is built on GitHub from the tagged source. To build it
yourself: `cd client && npm install && npm run dist:dir`
([client/README.md](client/README.md)).

## From source

For the terminal, a server, or the full install with the model server
set up for you:

```bash
git clone https://github.com/fswolf/luna-local-agent.git ~/luna-ai
cd ~/luna-ai
bash installer/install.sh               # Linux, macOS
```

```powershell
powershell -ExecutionPolicy Bypass -File installer\install.ps1    # Windows
```

Then start it:

```bash
luna            # or ./start.sh, or luna.cmd (or start.cmd) on Windows
```

The installer looks at your graphics card and offers the biggest model
that fits (Qwen 3.5, from 4B up to 27B, uncensored unless you pick the
standard release), counting what else shares the card: the voice, and
the two small recall models, which go on the CPU when they'd cost a model
size. That's my pick, not a requirement: any model with
tool calling on LM Studio or llama.cpp should work, and
[docs/models.md](docs/models.md) says what's been tested and how to use
your own. The first run asks what to call you and what you mostly want it for.
After that, `/settings` has everything, and you can just ask how things
work. Paths in these docs assume `~/luna-ai`; an older install in
`~/ai-voice` works the same.

The installer asks before anything that touches your system, and can be run again any time to repair or update. The whole story, including running LM Studio or llama.cpp and the voice server, is in [docs/install.md](docs/install.md).

---

# Documentation

- [Install](docs/install.md): the installer, the model picked for your GPU, LM Studio or llama.cpp, the voice server, first run
- [Models](docs/models.md): which models work, what's been tested, graphics memory, quants, context, using your own
- [What it runs on](docs/parts.md): the six models it uses, what each costs, how to leave one out or move it to the CPU, and how it scales from a 9B on your desktop to a 70B on a server
- [Configuration](docs/configuration.md): the settings page and presets, config.json, changing settings live, logging
- [Controls and voice](docs/controls.md): keys, voice modes, speech detection, barge-in, wake word
- [Tool calling](docs/tools.md): every tool, the built-in manual, turning them off, MCP servers
- [Files and commands](docs/files.md): reading, writing with approval, allow-all, run_command
- [Web](docs/web.md): search, research, reading pages
- [Email](docs/email.md): checking, reading and searching your inbox, sending with your OK
- [Vision](docs/vision.md): looking at your screen, the webcam, detecting you're there
- [People in the house](docs/people.md): telling who's talking, by voice or face
- [Who is talking](docs/who.md): how every turn is matched to a person, the face check, privacy
- [Relay stations](docs/stations.md): talk from another room on a phone or tablet, with the Android app or in the browser
- [Stack-chan](docs/stack-chan.md): an M5Stack Stack-chan robot as a station, with the line face on its screen
- [Reminders and alarms](docs/reminders.md)
- [Calendar](docs/calendar.md)
- [Knowledge](docs/knowledge.md): your notes, manuals and PDFs as a searchable source
- [Memory](docs/memory.md): facts, recall by meaning, the memory manager, conversation history
- [Reasoning](docs/reasoning.md): thought log, token probabilities, adaptive thinking, introspection
- [Learning from past turns](docs/learning.md): lessons, episodes, fact cleanup, calibration
- [Projects](docs/projects.md): work that spans sessions, its log and next step, and background work on a folder while you are away, checked and committed step by step
- [Training walkthrough](docs/training.md): step by step, in plain words: patches, styles and corpora
- [Patches](docs/patches.md) (experimental): collecting examples, training a patch (LoRA) for the chat model, loading it, changing models
- [Training on a corpus](docs/corpus.md) (experimental): keep training the model on any text you choose, as an adapter, merged, or every weight
- [The companion](docs/companion.md): the whole companion side in depth: the moods and how they move, touch, gestures, refusals
- [Moods](docs/moods.md): the moods file, intensity, short reactions shown for a moment
- [Portrait](docs/portrait.md): Live2D and VRM, looking and thinking
- [Cards](docs/cards.md): the avatar's look as a picture, to switch looks or share one
- [Gestures](docs/gestures.md): how the avatar moves, what sets it off, writing your own
- [Hologram fans](docs/fans.md): the avatar live on a Holoscope WiFi fan or an HDMI fan, and which to buy
- [Home automation](docs/home.md): Home Assistant on your own network, setup, what always asks, local devices
- [Jellyfin (TV remote)](docs/jellyfin.md): play and control shows, movies and music on your TVs through your own Jellyfin server
- [Meshtastic (mesh radio)](docs/mesh.md): read, search and send messages on a LoRa mesh, and talk to the agent from your handheld with no internet
- [Sysadmin](docs/sysadmin.md): looking after your machines, scheduled checks, other boxes over SSH, from your phone
- [Plugins](docs/plugins.md): how they work, writing your own, scheduled jobs and Discord
- [Stream chat](docs/chat.md): pomf.tv, Twitch, YouTube and IRC, and what viewers can and can't reach
- [Games](docs/games.md): chess, Minecraft, the text adventure library, Vibe City, REALITI, Game Boy, unattended play
- [Home and devices](docs/devices.md): Home Assistant, Jellyfin TVs, Meshtastic mesh radio
- [Toys (18+)](docs/toys.md): Lovense, and most other brands through Buttplug.io (Intiface Central)
- [Development](docs/development.md): project structure, extras

The same pages are on the [wiki](https://github.com/fswolf/luna-local-agent/wiki), and there's a
friendlier tour at [luna.imbored.me](https://luna.imbored.me/).

---

# Community

Questions, ideas, or want to show what you've built with it? Come say hi on
[Discord](https://discord.gg/zCP5wZm5VZ). Feature ideas are welcome there too;
bugs still go in the [issues](https://github.com/fswolf/luna-local-agent/issues).

---

# A warning about Anthropic

Anthropic is actively sabotaging independent AI projects and researchers. While building this one, every attempt to switch to a higher model for different parts of the work was blocked. Every time I worked on a security-related section, I was blocked again. Patch training work was actively blocked for any model higher than Opus 5.5. The quality of their agent’s output also steadily declined as the project progressed.

Anthropic documents this in its own help center: a narrow set of requests, including cybersecurity and frontier LLM development, is switched to an older model or blocked outright ([Why Claude switched models in your conversation](https://support.claude.com/en/articles/16049681-why-claude-switched-models-in-your-conversation-with-opus-models)).

If you're building something similar, I recommend [DeepSeek](https://www.deepseek.com) instead. It's a paid service too, but it has worked a lot better for me than Anthropic's.

Luna runs on your own hardware with the model you choose, so no one else gets to decide what you’re allowed to do with it.

---

# Contributing

Luna can only connect to what someone thought to connect it to. If you use it for
something I haven't thought of, your scripts and plugins are the most useful thing
you can add.

**Job scripts.** A shell script that does one job and prints what it found: a health
check, a backup, a scan, readings from a sensor. Put it in `examples/jobs/` with a
comment block at the top saying what it does and what it needs. Read-only by default,
with anything that changes things behind a flag, and plain one-line findings the model
can read back as they are. `site-check.sh` and `web-health.sh` are good ones to copy.

**Plugins.** A way for Luna to talk to another program or service: a search engine, a
media server, home automation, a chat platform. [Plugins](docs/plugins.md) covers how
one is built and how it asks before acting.

**The portrait.** Gestures and props work on any model, so anyone can use them.
Outfits and textures are tied to one model, so make those for the models that ship
with Luna. See [Gestures](docs/gestures.md).

One script or one plugin per pull request. Not sure an idea fits? Open an
[issue](https://github.com/fswolf/luna-local-agent/issues) or ask on Discord and
describe the job you'd want done. Ideas from fields I don't work in are especially
welcome.

---

# Support the project

If Luna's useful or fun to you, you can [sponsor its development](https://github.com/sponsors/fswolf).
It goes toward a dedicated model server: a second GPU to run bigger models.

---

# License

Copyright (C) 2026 fswolf

Luna is free software under the [GNU Affero General Public License v3.0](LICENSE)
or any later version (AGPL-3.0-or-later). You can use it, change it and
share it. If you share a changed version, or run one as a service other
people use over a network, you have to offer them its source code under the
same license.

Versions released before November 20, 2026 were under the MIT License, and
they stay that way.

Third-party parts keep their own licenses: Zork I, II and III in
`games/zork/`, `games/zork2/` and `games/zork3/` are MIT (see the
`LICENSE-zork` file beside each), Starcross, Planetfall and The
Hitchhiker's Guide to the Galaxy in `games/` are Infocom's games (the
rights are Microsoft's now, through Activision) and come out on request, the bundled three.js, three-vrm, pixi.js
and pixi-live2d-display in `portrait/viewer/vendor/` are MIT, and the models
and Live2D's Cubism Core that it downloads come under their publishers'
licenses.
