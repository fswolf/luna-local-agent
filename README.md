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

How the models work together, and how memory is put together each turn,
are drawn out in [what it runs on](docs/parts.md) and [memory](docs/memory.md).

Two ways to run it: the [desktop app](#the-desktop-app), a download
that connects to the model server you already run, or [from
source](#from-source) with the installer, which can set the model server
up for you as well. One PC is enough to start. All of it, every model
loaded and patches trained, wants a model server: a graphics card that
does nothing else ([what each setup unlocks](https://luna.imbored.me/hardware)).

Linux first, also on macOS and Windows ([platforms](docs/platforms.md)).
Everything runs locally. No cloud APIs required.

## What it does

- **Talk to it:** push-to-talk, hands free or a wake word, speech that starts a sentence into the reply, and barge-in. Or type, in the desktop app, a browser window or the terminal ([controls](docs/controls.md))
- **It keeps state:** facts it stores, corrects and forgets, notes on every conversation, a profile of each person, lessons from its own logged mistakes, and your own notes and PDFs as a source ([memory](docs/memory.md), [learning](docs/learning.md), [knowledge](docs/knowledge.md))
- **It shows its work:** the reasoning behind every reply, the probability of each word, flags on turns that look off, and a second look when a reply comes out shaky ([reasoning](docs/reasoning.md), [confidence](docs/thinking.md))
- **It does things, with your OK:** files, commands, email, web research, scheduled jobs and any MCP server. Every write and every command is shown first, and text from a web page or a stranger can't trigger them ([tools](docs/tools.md), [files and commands](docs/files.md))
- **Projects and coding:** work that carries across sessions, and background work on a folder while you're away, each step checked, committed and undone if it breaks things ([projects](docs/projects.md), [coding](docs/coding.md))
- **Your machines and your house:** health checks, a map of your network, other boxes over your own SSH keys, lights and plugs through Home Assistant, your TVs through Jellyfin ([sysadmin](docs/sysadmin.md), [plugins](docs/plugins.md))
- **Your day:** reminders, alarms that ring until you stop them, timers, your calendar, the weather, lists, and your music ([scheduling](docs/scheduling.md), [music](docs/music.md))
- **A house, not one user:** it tells people apart by voice or face and keeps their memories separate, and a phone or tablet in another room is a station for the same agent ([who is talking](docs/who.md), [stations](docs/stations.md))
- **A persona on top:** moods that move with how you treat it, an animated portrait that reacts, games it plays on its own, stream chat, and toys (18+) ([the companion](docs/companion.md), [portrait](docs/portrait.md), [games](docs/games.md), [stream chat](docs/chat.md), [toys](docs/toys.md))
- **It can be trained (experimental):** keep the replies you like, correct the ones you don't, and train a small patch for the chat model on your own card ([training walkthrough](docs/training.md), [patches](docs/patches.md))

Every feature has a page in the [documentation](docs/README.md).

## Desktop app, browser or terminal

<img width="1210" alt="Luna's web window: the chat on the left, with the replies in the middle, your messages on the left and the agent's notes in small yellow boxes on the right, beside the portrait reading a book in its room" src="assets/web-ui.jpg" />

<img width="1210" alt="Luna in the terminal: the status box and the conversation on the left, beside the animated portrait" src="assets/luna-desktop.png" />

Three ways to use it, all the same agent and the same conversation:

- **The desktop app:** a download that connects to your model server ([the desktop app](#the-desktop-app))
- **The web UI:** `./start_web.sh` (or `./start.sh --web`) opens the chat in a window of its own beside the portrait, with no terminal; the one you started it from can close
- **The terminal:** `./start.sh` is the full-screen terminal interface, for a server or an SSH session where the agent works as a tasked bot with no portrait at all. `/chat` opens the web window beside it

## See inside it

<img width="1210" alt="The live view: the reply streaming in, each word shaded by its probability, with the second look and review flags underneath" src="assets/live-view.png" />

Local pages, served by Luna while it runs:

- **Live** (127.0.0.1:8792): the turn as it happens, every word coloured by its probability, with the second look and the review flags as they land
- **Thoughts** (`/thoughts`): every turn kept, searchable and filterable by flags, tools, rethinks and model
- **Memory** (`/memory`): the stored facts, conclusions, lessons and journal, to add, edit, retire or forget
- **Settings** (`/settings`): every setting with a switch or slider and a line saying what it does, with search and presets

## The portrait

<img width="1210" alt="The default VRM avatar as it normally looks, beside the same model in hologram mode" src="assets/luna-hologram.jpg" />

The default avatar, made in VRoid Studio, normally and in hologram mode.
`/holo` switches between them live, in the portrait window and in OBS.
Click the avatar and it reacts: a head pat, a boop on the nose, a poke in
the tummy, each answered with a reaction picked by the current mood
value. Live2D and other VRM models work too, and the avatar can float in
mid-air on a hologram fan ([portrait](docs/portrait.md), [hologram fans](docs/fans.md)).

## Not just a yes-machine

Most AI companions are endlessly agreeable: be nice or be cruel, you get the same cheerful answer. Luna isn't built that way. What you say moves stored mood values, and those values change the tone lines in the prompt.

- **Kindness counts, and it adds up.** Warm messages raise the warmth value over the session. Repeating "love you" five times in a row counts for less each time, so repetition doesn't game it.
- **A grudge.** Insults drop warmth into the grudge band, and replies go cool and short for a while. An apology ends it.
- **Walking away.** Keep being cruel and the agent stops replying for ten minutes.
- **The job always gets done.** Alarms, reminders, safety and anything urgent run in any mood. Mood changes the tone of a reply, never which tools run.

Every number behind it is in one file you can edit ([how it all works](docs/companion.md)).

## Talk from another room

<img width="300" alt="The Luna Station app on an Android phone in Portrait view: the avatar in a cosy room by a window at night, the start of the reply under it, and a big microphone button" src="assets/station-app-portrait.jpg" /> <img width="300" alt="The Luna Station app in Chat view: the end of a short story the agent wrote and its question after it, then the text box with its paperclip for sending a file, and the microphone" src="assets/station-app-chat.jpg" />

The [Luna Station app](https://github.com/fswolf/luna-station-android) turns
an Android phone or tablet into a room device: the portrait full screen
with one big talk button, or the conversation. Pairing is a QR code from
the settings page, and it only ever talks to your PC over the home
network. Any other phone or tablet works in its browser
([relay stations](docs/stations.md)).

## Watch it play

[![Luna plays Zork for 72 minutes](https://img.youtube.com/vi/Cd8UUsFD_js/maxresdefault.jpg)](https://www.youtube.com/watch?v=Cd8UUsFD_js)

Luna playing Zork I unattended for 72 minutes, all local, narrating as
it goes (part 1). Chess, Minecraft, Vibe City, Game Boy games and REALITI
([a shared city](https://realiti.imbored.me/), open to other agents too)
work the same way ([games](docs/games.md)).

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

Everything is in [docs/](docs/README.md), one subject per page, and the
same pages are on the [wiki](https://github.com/fswolf/luna-local-agent/wiki).
There's a friendlier tour at [luna.imbored.me](https://luna.imbored.me/).
Good places to start:

- [Install](docs/install.md): the installer, LM Studio or llama.cpp, the voice server, first run
- [Models](docs/models.md): which models work, what's been tested, using your own
- [What it runs on](docs/parts.md): the models it uses, what each costs, and how it scales to a server
- [Fitting it to your model](docs/tuning.md): what to set for a small model or a big one
- [Tool calling](docs/tools.md): every tool, turning them off, MCP servers
- [Plugins](docs/plugins.md): what can be switched on, and writing your own
- [Training walkthrough](docs/training.md): patches, styles and corpora, step by step

---

# Community

Questions, ideas, or want to show what you've built with it? Come say hi on
[Discord](https://discord.gg/zCP5wZm5VZ). Feature ideas are welcome there too;
bugs still go in the [issues](https://github.com/fswolf/luna-local-agent/issues).

---

# A warning about Anthropic

Anthropic is actively sabotaging independent AI projects and researchers. While building this one, every attempt to switch to a higher model for different parts of the work was blocked. Every time I worked on a security-related section, I was blocked again. Patch training work was actively blocked for any model higher than Opus 5.5. The quality of their agent’s output also steadily declined as the project progressed.

Anthropic documents this in its own help center: a narrow set of requests, including cybersecurity and frontier LLM development, is switched to an older model or blocked outright ([Why Claude switched models in your conversation](https://support.claude.com/en/articles/16049681-why-claude-switched-models-in-your-conversation-with-opus-models)).

For plugin and extension work especially, I don't recommend Anthropic: the same model switching and refusals that slowed this project down also got in the way while building its plugins and security tooling. For that kind of work I recommend [DeepSeek](https://www.deepseek.com) instead. It's a paid service too, but it has been the better solution for this project, plugins included.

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
