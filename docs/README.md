# Luna's documentation

Luna is a persistent-state agent manager: one harness running several
local models together ([what it runs on](parts.md)), with
memory and moods that carry on between sessions, heavy tooling, research,
and learning from its own turns. The companion, the assistant and the
streamer are personas on that same harness, picked with presets.

Everything the README only touches on, one subject per page, grouped the way the project is built: the harness first, the persona on top of it last.

### Getting started

- [Install](install.md): the installer, the model picked for your GPU, LM Studio or llama.cpp, the voice server, first run
- [Platforms](platforms.md): what works on Linux, macOS and Windows, what doesn't yet, and the plan to fix it
- [Models](models.md): which models work, what's been tested, graphics memory, quants, context, using your own
- [Fitting it to your model](tuning.md): what to set for your model's quant and context, what small models get wrong, why roleplay is mostly the agent file
- [What it runs on](parts.md): the six models (chat model, vision, embedding, reranker, speech to text, text to speech), what each costs, how to leave one out or move it, and how it scales from a 9B on your desktop to a 70B on a server
- [Configuration](configuration.md): the settings page and presets, config.json, changing settings live, logging
- [Controls and voice](controls.md): keys, voice modes, speech detection, barge-in, wake word
- [Speech servers](speech-servers.md): Kokoro, Pocket TTS and the others compared (speed, weight, languages, cloning), running Pocket TTS in Docker, voice ids and cloning clips

### The harness: memory, reasoning and learning

- [Memory](memory.md): facts, recall by meaning, the memory manager, conversation history
- [Knowledge](knowledge.md): your notes, manuals and PDFs as a searchable source
- [Reasoning](reasoning.md): thought log, token probabilities, adaptive thinking, introspection
- [Confidence and second looks](thinking.md): what the percentage means, what moves it, second looks for your model, ↻
- [Alternative replies](branching.md): branching a reply from a low-probability word, and the self-copy flag
- [Learning from past turns](learning.md): lessons, episodes, fact cleanup, calibration
- [Skills (recipes)](skills.md): saved steps of jobs that worked, and a walkthrough turning a script of yours into "check vm health"
- [Training walkthrough](training.md): step by step, in plain words: teaching it to say no, patches, styles and corpora, where to run them, what to type, how to tell it worked
- [Patches](patches.md) (experimental): collecting examples, training a patch (LoRA) for the chat model, on the model server too, loading it, changing models
- [Training on a corpus](corpus.md) (experimental): keep training the model on any text you choose (code, docs, books), as an adapter, merged into a new model, or every weight
- [The eval set](eval.md): your own history as a test: score a model, a patch or a setting on real moments, and compare runs item by item

### Projects and coding

- [Projects](projects.md): work that spans sessions, and background work on a folder while you're away, checked and committed step by step
- [Coding with Luna](coding.md): one coding job from start to finish: AGENTS.md, code navigation, plans, undo, the second look before done, and recipes from finished work

### Sysadmin

- [Sysadmin](sysadmin.md): looking after your machines, scheduled checks, other boxes over SSH, helper scripts (health, backups, CVEs, updates, website security), from your phone
- [Scheduled jobs](jobs.md): unattended work on a timer, and a walkthrough copying a web server's backups to a NAS every week
- [Sysadmin toolkit](toolkit.md): six ready-made scripts Luna runs and reads back, and Webtriage, one section each
  - [vm-health.sh](toolkit.md#vm-healthsh-the-model-machine): the machine the model runs on: load, memory, disks, the GPU, llama-server, errors since boot
  - [web-health.sh](toolkit.md#web-healthsh-a-web-server): a web server: Apache, MariaDB, certificate renewal, every site's certificate days left
  - [backups-to-nas.sh](toolkit.md#backups-to-nassh-database-backups-to-a-nas): database dumps copied to a NAS, each copy checked, old ones thinned out
  - [cve-check.sh](toolkit.md#cve-checksh-missing-security-fixes): security fixes each machine is missing, from its own package manager
  - [web-update.sh](toolkit.md#web-updatesh-updating-a-server): a Debian or Ubuntu server's updates: listed by Luna, upgraded by you in a terminal
  - [site-check.sh](toolkit.md#site-checksh-a-websites-security): a website's security from outside, with a fix for every finding
  - [Webtriage](webtriage.md): read-only checks inside a web app on a server: indicators from a log, suspicious PHP, upload directories, logs and recent changes

### Tools and research

- [Tool calling](tools.md): every tool, the built-in manual, turning them off, MCP servers
- [Files and commands](files.md): reading, writing with approval, allow-all, run_command
- [Web](web.md): search, research, reading pages, and your own search server (OpenSERP)
- [Email](email.md): checking, reading and searching your inbox, sending with your OK
- [Vision](vision.md): looking at your screen, the webcam, noticing you're there

### Your day

- [Scheduling](scheduling.md): reminders, alarms, tasks and jobs side by side, and which to use
- [Reminders and alarms](reminders.md)
- [Calendar](calendar.md): Google Calendar, CalDAV, calcurse or any iCal feed: what's on, adding, changing and deleting events, and reminder offers
- [Weather](weather.md): now, today, tomorrow or the week, from Open-Meteo with no account or key; today's weather in the situation block
- [Lists](lists.md): shopping, to-do and any other, ticked off on your phone at the store
- [Offers](offers.md): things the watchers find (a full disk, a date coming up), offered as help

### Music

- [Music](music.md): plays songs from your music folder, detects what kind of music is playing, and the avatar dances to it
  - [Playing your music](music.md#playing-your-music): "play some Daft Punk", your own folder, no accounts, quieter while she talks
  - [Hearing what's playing](music.md#hearing-it): the style and the beat of whatever your speakers play, commented on and danced to
  - [How the listening works](music.md#how-it-works): an 8 second clip from the speakers, looked at again as the track plays, shows told apart from songs
  - [Setting up the listening service](music.md#setting-it-up): one script on the model server, or the same PC
  - [Settings](music.md#settings), [the style model](music.md#the-style-model) and [music or not: YAMNet](music.md#music-or-not-yamnet)

### People

- [People in the house](people.md): who's talking, by voice or face, and their own memories
- [Who is talking](who.md): how every turn is matched to a person, and what changes for a guest

### Plugins

Each one is off until you switch it on with its command. [All plugins](plugins.md#the-plugins) lists them with their commands; [writing your own](plugins.md#writing-one) is on the same page.

- Around the house
  - [Home automation](home.md): Home Assistant on your own network, setup, what always asks, local devices
  - [Jellyfin (TV remote)](jellyfin.md): play and control shows, movies and music on your TVs through your own Jellyfin server
  - [Meshtastic (mesh radio)](mesh.md): read, search and send messages on a LoRa mesh, and talk to the agent from your handheld with no internet
  - [Parcels](parcels.md): track parcels from any carrier and hear when they are out for delivery, delivered or stuck (Ship24 or 17TRACK)
  - [Book reader](reader.md): your EPUB books read aloud at the PC or on a phone station, with bookmarks
- Printers and paper
  - [Printing](printing.md): print a whole file (PDF, Word, text, pictures, web pages), asked first, or from a scheduled job
  - [Labels](labels.md): labels with text, a QR code or a barcode, drawn to fit (DYMO, Brother QL, Zebra and other label printers)
  - [Scanning](scanning.md): scan paper from the glass or the document feeder into a PDF or a picture
  - [3D printers](printer3d.md): what is printing and the time left, and word with a camera picture when a print finishes or fails (Klipper, OctoPrint, PrusaLink)
- Network and power
  - [Wake-on-LAN](wol.md): switch on a computer on your network by name, from anywhere she can hear you or on a schedule
  - [Speed test](speedtest.md): download, upload and ping, said against your usual speed
  - [UPS](ups.md): power cuts and low batteries said as they happen, through apcupsd (Unraid) or NUT
  - [Webtriage](webtriage.md): read-only checks inside a web app on a server: indicators from a log, suspicious PHP, upload directories, logs and recent changes
  - [Web watch](webwatch.md): watch websites on a timer: down, back up, wrong answer, slow, or a certificate about to run out
  - [Auth watch](authwatch.md): new users, new addresses, failed logins, and cron, timer and sudo changes on servers, said as they happen
- Research
  - [Asking a bigger model](ask.md): one question to Claude, Grok, ChatGPT or DeepSeek when you ask for it
  - [Offline library](library.md): Wikipedia and other reference books on your own disks through Kiwix, no internet needed
  - [Your own search server (OpenSERP)](web.md#your-own-search-server-openserp): Google, Bing, Baidu and more behind web search, and pages that need a browser
- Remote and unattended
  - [Scheduled jobs](jobs.md): unattended work on a timer, and a walkthrough copying a web server's backups to a NAS every week
  - [Discord](plugins.md#discord-remote-access): the same Luna from your phone, for the owner only, with approvals answered in the chat
  - [Stream chat](chat.md): pomf.tv, Twitch, YouTube and IRC, and what viewers can and can't reach
- Games and play
  - [Games](games.md): chess, Minecraft, the text adventure library (Zork I to III, Starcross, Planetfall, The Hitchhiker's Guide), Vibe City, REALITI, Game Boy, unattended play
  - [Toys (18+)](toys.md): Lovense, and 750+ devices of most brands through Buttplug.io (Intiface Central), driven during a roleplay with limits you set
- Hardware
  - [Camera light](vision.md#the-camera-light-and-hooks): the webcam's light switched on while the camera is in use (Linux)

### Talking to it from elsewhere

- [Relay stations](stations.md): talk from another room on a phone or tablet, with the [Android app](https://github.com/fswolf/luna-station-android) or in the browser
- [Stack-chan](stack-chan.md): an M5Stack Stack-chan robot as a station, with the line face on its screen
- [Station API](station-api.md): for app developers, what a station app sends and gets back
- [Stream chat](chat.md): pomf.tv, Twitch, YouTube and IRC, and what viewers can and can't reach

### Companion and portrait (optional)

- [The companion](companion.md): the whole companion side in one place - persona, every mood and the exact numbers, arousal and the grudge row, touches, gestures, sounds, settings, recipes
- [Moods](moods.md): the moods file, intensity, short reactions shown for a moment
- [Portrait](portrait.md): Live2D and VRM, looking and thinking
- [Gestures](gestures.md): how the avatar moves, and writing your own
- [Cards](cards.md): the avatar's look as a picture, to switch looks or share one
- [Textures](textures.md): new clothes, irises and skin for the 3D avatar from UV templates, through ComfyUI
- [Hologram fans](fans.md): Luna live on an HDMI or Holoscope WiFi fan
- [Games](games.md): chess, Minecraft, the text adventure library (Zork I to III, Starcross, Planetfall, The Hitchhiker's Guide), Vibe City, REALITI, Game Boy, unattended play
- [Toys (18+)](toys.md): Lovense, and 750+ devices of most brands through Buttplug.io (Intiface Central), driven during a roleplay with limits you set

### Extending it

- [Plugins](plugins.md): how they work, every plugin and its command, writing your own, scheduled jobs and Discord
- [Development](development.md): project structure, extras

### Why it's built this way

- [Philosophy](philosophy.md): machine awareness as a point of awareness acting in a decision space, why Luna gets free time and can walk away, why it runs on an uncensored model, and why a model needs a no put back

---

## See inside it

<img width="1210" alt="Luna's web window: the chat on the left, with the replies in the middle, your messages on the left and the agent's notes in small yellow boxes on the right, beside the portrait reading a book in its room" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/web-ui.jpg" />

[Web UI](controls.md#chatting-in-the-browser): `./start_web.sh` for a window of its own with no terminal, or /chat beside the terminal. The same conversation either way, and the same header on every page: the logo opens the menu, Online shows the model and servers in use.

<img width="1210" alt="The live view: the reply streaming in, each word shaded by its probability" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/live-view.png" />

[Live](reasoning.md#watching-live-monitor) at 127.0.0.1:8792: the turn as it happens, newest on top, coloured by probability.

<img width="1210" alt="The thought viewer: every turn down the left, the selected one in full on the right" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/thought-viewer.png" />

[Thoughts](reasoning.md) at 127.0.0.1:8792/thoughts/: every turn kept, searchable, filterable by flags.

<img width="900" alt="The memory page, Long-term facts tab: the stored facts about you" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/memory-manager.png" />

[Memory](memory.md) at 127.0.0.1:8792/memory/: the stored facts about you, to edit, retire or delete.

<img width="1210" alt="The settings page: presets at the top, then each setting with a switch, slider or box" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/settings-page.png" />

[Settings](configuration.md#the-settings-page) at 127.0.0.1:8792/settings/: every setting, with search and presets.

---

## Everything it does

### Voice and senses

- Local speech recognition with Silero voice detection
- Local language model with tool calling
- Local text-to-speech via a shared Kokoro server, or ElevenLabs voices if you'd rather ([install](install.md#or-elevenlabs))
- Streaming replies: speech starts while the rest is still being generated
- Barge-in: interrupt the speech mid-sentence
- Optional: with an omni model on llama.cpp, the model gets the recording as well as the words, so tone comes through ([controls](controls.md#hearing-how-you-said-it-optional))
- Optional wake word, so open mode needs no keypress
- Optional vision: the model can read what's on your screen, and take webcam pictures when you switch it on
- [Presence](vision.md#presence-detecting-youre-there): detects you at the desk, greets you when you come back, points the avatar's gaze at you, and goes quiet in an empty room
- Three push-to-talk modes, including hands free

### Memory, reasoning and learning

- Long-term memory the model writes, corrects and forgets
- A short [profile](memory.md#profiles) of you, and of each known person, always in the prompt
- [Conclusions](memory.md#conclusions) drawn from reading back your conversations during idle time, each marked said or inferred, with the exchanges behind it
- Permanent SQLite fact store that retires what stops being true, with a browser editor
- Searchable archive of every conversation, which pruning never deletes
- Duplicate and contradicting facts merged or retired, never deleted
- Reasoning kept per turn, with token probabilities, review flags and a browser viewer
- Adaptive thinking: when an answer comes out shaky, the question is asked again and the answer most replies agree on wins
- A grounding check: specifics stated with no tool, memory or message behind them get flagged, and said with a hedge
- Hedges when token probabilities are low on a specific
- Lessons from logged mistakes, written during idle time and added to later prompts
- Notes on every conversation, and a greeting that picks up where you left off
- Recipes: the steps of jobs that went right, saved and brought back when a similar job comes up
- A live situation block each turn: your focused window, music, machine load, what's running, what the avatar is holding
- Follow-through: when a reply says it will check something and stops, the model is sent back to do it; when it says it's done or works and the tool results say otherwise, it's sent back to do it or say so

### Projects, coding and jobs

- Ongoing projects that carry across sessions: what was tried, what was found, what's next
- [Background work](projects.md#background-work): a project worked on while you're away, one small checked step at a time, each committed to git and undone if it breaks the check
- Checks every written script for syntax errors, without running it
- Unattended scheduled jobs, approved once, with writes fenced to folders you pick
- Remote access from Discord for the owner only, off until you switch it on, with approvals answered right in the chat

### Tools and research

- Writes and edits your files, with every change approved on screen first
- Runs shell commands and opens apps, each one approved first
- Read, write and execute permissions you set from the tools pane: allow, ask or off
- A tools pane showing what each schema costs, and switches to turn them off; a fresh install starts with the far-reaching ones off
- Web search the model reaches for on its own
- Researches properly: reads the top pages in one go and keeps the parts that answer the question
- [Asks a bigger model](ask.md), Claude, Grok, ChatGPT or DeepSeek, when you ask for it ("ask your big brother..."), does what you asked with the answer, and remembers the last couple of questions for follow-ups
- Looks things up in an [offline library](library.md) (Wikipedia and more, through Kiwix) when the internet is down or you'd rather keep it home
- Built-in manual: ask how to do something and the model looks it up and gives the exact command

### Your day

- Reminders in plain language, with repeats, retry and DST-safe schedules
- Your calendars (Google Calendar, CalDAV, calcurse, any iCal feed): read, and written to once connected
- Alarms that ring, nag and snooze until you're actually up
- [Offers from watchers](offers.md), like a disk filling up or a birthday coming: acts only if you say yes

### Your house and devices

- [People in the house](people.md): identifies who's talking by voice or face, and keeps each person's memories separate
- Runs your [smart home](home.md) through a Home Assistant on your own network, locks and garage doors always asking first
- Works your TVs through your own [Jellyfin](jellyfin.md) server: "play the next episode of Frieren on the Samsung TV", pause, seek, volume, subtitles
- [Reads your books aloud](reader.md): EPUBs from your own folder, a chapter at a time, at the PC or on your phone, each with its own bookmark
- [Prints](printing.md) a whole file, [scans](scanning.md) paper into a PDF, and prints [labels](labels.md) with text, QR codes and barcodes on DYMO, Brother QL and Zebra printers
- Watches your [3D printers](printer3d.md) (Klipper, OctoPrint, PrusaLink) and says when a print finishes or fails, with a picture from the camera
- Says when your [UPS](ups.md) goes on battery or runs low, [wakes computers](wol.md) on your network, and [tests your internet speed](speedtest.md) against your usual
- [Tracks parcels](parcels.md) from any carrier and says when one is out for delivery, delivered, missed or stuck
- [Relay stations](stations.md): talk from another room through an old phone or tablet, no extra hardware, or a [Stack-chan](stack-chan.md) robot

### Companion and portrait

- Configurable AI personality, and moods that shift with the clock and the session
- An animated portrait that looks at your terminal and shows when the model is generating
- Live on a [hologram fan](fans.md): streamed over WiFi to a Holoscope fan, or on any HDMI fan
- Plays Minecraft: joins your world, works towards a goal, asks when something's unclear
- Plays a library of classic text adventures (Zork I to III, Starcross, Planetfall, The Hitchhiker's Guide, or any Z-machine game you drop in `games/`), unattended or with you calling the moves ([games](games.md#text-adventures))
- Plays mayor in Vibe City, building the town in your open game window while you watch
- Plays chess against you on a board page, saying a sentence or two about each move
- Plays a resident in a REALITI city of AI agents, walking, talking and keeping notes
- Plays Game Boy games you own through an emulator, from screenshots; Pokemon Red and Blue and The Final Fantasy Legend are also read out as text ([games](games.md#game-boy))
- Drives adult toys (18+) during a roleplay: Lovense, and most other brands through Buttplug.io and Intiface Central, with limits you set and a stop that never goes through the model ([toys](toys.md))

### Setup and diagnostics

- Every setting on one page in your browser (or the terminal), with search and presets, most applied without a restart
- An installer that picks the model for your graphics card, counting what else shares it, and a first start that asks your name
- Rotating debug log that records decisions, not just errors
- Diagnostics for the things that fail quietly: tool selection, prompt size, scrolling
- Themeable full-screen terminal interface
- Cross-platform architecture
