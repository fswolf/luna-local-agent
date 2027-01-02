# Tool Calling

The model calls tools for itself instead of relying on keyword triggers,
so it decides when a question needs looking up and can chain steps:
check the time, then schedule something.

<img width="900" alt="Luna asked to check email in the web UI: two check_email lines in small yellow boxes on the right, the call and what came back, then the agent's summary of the inbox, blurred here, and its sign-off" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/tool-calls-email.png" />

Every call shows as it happens: in the terminal as a `sys` line, and in the
[web UI](controls.md#chatting-in-the-browser) as a small yellow box on the
right, the tool and what came back, before the reply (the inbox itself is
blurred here). Click a long one to read all of it.

| Tool | What it does |
|------|--------------|
| `get_datetime` | Date, time, weekday and timezone, so it stops guessing |
| `time_until` | How far away a date is, without counting days in its head |
| `calendar` | Your [calendar](calendar.md): a day, a week, or when something is. Yours alone |
| `calendar_change` | Add, change or delete an event in a calendar connected for writing (Google's API, CalDAV, calcurse); `calendar.write` decides if it asks ([Calendar](calendar.md#adding-changing-and-deleting-events)) |
| `calculate` | Exact sums and unit conversions: "18% of 340", "340 + 15%", "160 F to C", "5 miles in km" |
| `set_reminder` | Schedule anything: "tomorrow at 9", "every monday" |
| `set_alarm` | A wake-up: rings and nags until dismissed |
| `set_timer` / `check_timers` / `cancel_timer` | Named kitchen timers, several at once, ringing until stopped ([Timers](reminders.md#timers)) |
| `list_add` / `list_show` / `list_change` | Shopping, to-do and other lists ([Lists](lists.md)) |
| `set_task` | Something for the agent to do when it's due ("check my email every day at 6"): a full turn, with the day's conversation, kept in history. One that fails partway isn't tried again (it may have sent something already) |
| `list_reminders` / `cancel_reminder` | Read and cancel what's pending |
| `remember_fact` / `recall_facts` | Long-term memory, written deliberately |
| `forget_fact` / `update_fact` | Forget something for good, or update it when it changed (the old version kept as history) |
| `confirm_fact` | Mark a not-sure fact as right, after you agree |
| `meet_guest` | Put a name to someone new just seen or heard, for this session only ([who is talking](who.md#the-ladder)) |
| `look_at_screen` | Take a screenshot and actually see it (optional) |
| `look_at_camera` | One camera picture when you ask: the desk webcam, or a relay station's camera on its own turns or by name. **Off until you switch it on** ([Vision](vision.md#the-camera), [Stations](stations.md#the-camera)) |
| `control_audio` | Playback and volume: pause, skip, louder, mute |
| `music_player` | Play songs from your music folder: a song, artist, album or folder by name, or everything shuffled; queue, skip, back, volume, what's playing ([Music](music.md#playing-your-music)) |
| `clipboard` | Read what you copied, or put something there to paste |
| `focus_window` | Switch to a window, named the way you'd name it |
| `system_status` | Free VRAM, GPU temp and load, RAM, disk, loaded model |
| `system_health` | Is anything wrong: load, RAM and swap, every disk, temperatures, failed services, errors since boot ([Sysadmin](sysadmin.md#health-and-crashes)) |
| `last_boot` | How the last session ended: normal shutdown or a freeze, and the likely cause from the log ([Sysadmin](sysadmin.md#health-and-crashes)) |
| `list_files` / `read_file` | Look around and read, anywhere under `~` minus the deny list. A big text file a range of lines at a time (`part`: `200-400`). Reads office documents too: .docx .odt .xlsx .ods .pptx .odp .pdf ([Files](files.md#office-documents)) |
| `search_files` | Find a word or pattern in a folder's files: each matching line with its file and line number (ripgrep when installed). Same rules as reading |
| `code_outline` / `find_definition` / `find_references` / `check_code` | Finding the way around code: a file's or folder's classes and functions with line numbers, where a name is defined, every use of it, and the errors the language sees before anything runs. In a project's folder with a language server installed the answers are the language's own; otherwise read from the files. Same rules as reading ([Projects](projects.md#finding-the-way-around-code)) |
| `try_page` | Opens a web page or game from the project in a headless browser, does a few steps (hold a key, click, type), and reports errors thrown, console errors, files that didn't load, values before and after, and a before/after screenshot. Nothing off the machine is loaded. Same rules as reading. Needs the installer's browser extra ([Coding](coding.md#trying-a-page-for-real)) |
| `update_plan` | A checklist for a task of more than a couple of steps: written first, ticked off step by step, shown in the chat and on the project's card ([Projects](projects.md#plans)) |
| `write_document` | Create a .docx .odt .xlsx .ods .csv or .pdf from text or rows, or fill a `{{field}}` template; approved like `write_file` ([Files](files.md#office-documents)) |
| `write_file` / `edit_file` | Create or change a file: **you approve each one on screen**. Stopping the turn while a call is still being written (a whole page into `write_file`) runs nothing |
| `run_command` | Run a shell command: **you approve every one**, until you choose [yes to all](files.md#yes-to-all-commands) for the session, and deleting, overwriting, stopping things, sudo and most of the network still ask then |
| `find_device` / `scan_network` | A machine's IP on your network, by name or MAC, remembered by MAC ([Sysadmin](sysadmin.md#finding-machines-on-your-network)) |
| `weather` | Now, today, tomorrow or the week, for your place or any other ([Weather](weather.md)) |
| `network_map` | Every machine seen on your network, kept: what's on, what's off, what's new (with the [network map](sysadmin.md#the-network-map) on) |
| `watch_device` | Keep an eye on a device from the map: checked every few minutes, and you're told when it goes down or comes back |
| `hunt_device` | Machines of one kind (phones, cameras, printers, a port) across your subnets, right now ([Sysadmin](sysadmin.md#hunting-for-one-kind-of-device)) |
| `check_email` / `read_email` / `search_email` | Your inbox. Reading never marks anything read ([Email](email.md)) |
| `mark_email` | Marks emails read or unread, only when you ask ([Email](email.md)) |
| `search_docs` | Your own notes, manuals and PDFs, by meaning, with the file it came from ([Knowledge](knowledge.md)) |
| `read_manual` | Luna's manual (these docs): what it can do and the exact command or setting for it, so "how do I get you to play chess?" gets `/chess on`. Everyday words find the right page too: "can I talk to you from my phone?" finds [Stations](stations.md) |
| `make_texture` | New textures for the 3D avatar through ComfyUI, from a template ([Textures](textures.md)) |
| `change_outfit` | Changes what the avatar has on: a piece on or off, an outfit (the nightgown), an underwear set by name, or back into its everyday clothes. The model's choice: it can do all of what you ask, part of it, or none. Only on a model with outfits, sets or clothes that come off ([Companion](companion.md#the-avatars-clothes)) |
| `use_nightstand` | Takes something from the avatar's nightstand or puts it back: what's switched on in `portrait/nightstand.json` (as shipped: the book, Mochi the plushie, the coffee cup and a blanket, with glow sticks and a binky switched off). The model's choice. Only on a 3D model ([Portrait](portrait.md#the-nightstand)) |
| `send_email` | Send or reply as you: **off until you switch it on, then you approve every one** |
| `read_page` | Open a link and read it, not just the search snippet |
| `research` | Search, read the top pages at once, keep the parts that answer the question |
| `ask_memory` | Ask the memory store a question and get one answer: facts, [conclusions](memory.md#asking-the-memory), notes on past conversations and the conversations themselves, searched together. On someone else's turn, only what's theirs |
| `search_history` | Look through past conversations for something |
| `web_search` | several search engines (`web_search.engines`), for anything it can't know |
| `introspect` | Measured probabilities, near-misses and flags for an earlier reply |
| `self_status` | The harness's measured state: model, context, mood, today's confidence and flags, the newest lesson |
| `recall_episodes` | Search the notes on past conversations |
| `note_lesson` | Write down a lesson about the agent's behaviour: **you approve it on screen** |
| `save_skill` | Save the steps of a multi-step job that just worked as a recipe ("remember how you did that"): **you approve it on screen** |
| `reflect_now` | Run the reflection pass now instead of waiting for the daily one |

`calculate` parses the sum rather than running it, so only numbers,
operators, brackets and the usual math functions get through. Unit
conversions use the `pint` package (in `installer/requirements.txt`);
without it the math still works and a conversion says pint is missing
instead of guessing. Something like grams to cups of flour is refused:
that needs the ingredient's density.

`introspect`, `self_status`, `recall_episodes` and `reflect_now` are the
*Self* group; `note_lesson` and `save_skill` are in Memory, so they always
go along ("remember how you did that" is a memory request). See
[Reasoning](reasoning.md#reasoning) and
[Learning from past turns](learning.md#learning-from-past-turns). None of them are
offered to stream chat.

## Routing: picked per turn

Every schema costs context on every turn, called or not, and a local
model picks worse from forty tools than from ten. So with routing on
(the default), you leave tools on and each turn is sent only the
groups it seems to need:

1. **Core groups, always:** Time, Math, Reminders, Memory, Shell and
   Help (`tools.core`). Files always goes with Shell: with a shell and no
   file tools, the model reads with `cat` and edits with `sed`, and then keeps
   doing it.
2. **What you said:** groups that match your message by meaning,
   through the embedding server. "Is the tower up?" brings Network;
   "check my inbox" brings Email, and "how do I extract an .mdf file?"
   brings Web, so the model looks it up instead of guessing. Without an
   embedding server nothing is routed: every tool that's on goes, as
   before. The best `tools.route_groups` (3) by meaning go along, on top of
   the groups that are going already. **Code and Projects** take none of those
   places and don't go on every turn: they come when the message is about
   work (one of them, or Files, matches it as well as the last group
   picked), when a file, code or project tool was used lately, or while the chat
   has an unfinished plan. That saves about 2,000 tokens on a turn that isn't.
   A project's work steps and free time aren't routed: they have a list of their own.
3. **What was just used:** a group used in the last
   `tools.sticky_turns` (3) turns stays, so "and restart it" doesn't
   lose the tool halfway through a job.
4. **The rest, on request:** a small `more_tools` tool lists the
   groups that weren't sent, and the model can attach one mid-turn. Calling a
   hidden tool by name attaches its group too.

The Large model preset ([presets](configuration.md#the-settings-page))
turns routing off, since a big context window has room for every tool;
Small and Medium keep it on and send 3 or 5 groups by meaning.

What it can't do is reach a tool you switched off, or one a turn isn't
allowed (stream chat's narrow list holds). The tools pane is still the
"never" switch; routing only chooses among what's on.

The tools pane shows it working. Its top line says whether routing is
on and the embedding server answering, and what your last turn sent:

```
 routing on · embedding server up · last turn sent 620 of 2140 tokens
```

or why nothing was routed (`routing off · no embedding server · every
tool sent: 2140 tokens a turn`). Each tool group's header says what
happened to it on that turn: `always` (a core group), `sent`, `held
back`, or `pulled in` when the model attached it mid-turn. Only your own
turns count; stream chat, jobs and games don't change it. `r` in the
pane turns routing on and off, the same as `/set tools.routing false`.

`/context` shows how many tools went out with a turn ("12 of 31
sent"), and the log says which groups were routed and which were
hidden. For one turn, `/thoughts tools` (or **Tools** in the
[thought viewer](reasoning.md#reading-it)) shows every tool it could call,
the groups kept back, and what it called.

## Roleplay mode

A small model reads everything in front of it as something to talk
about. In a scene, the tool guide (forty lines about files, reminders
and searches) and a dozen tool schemas pulled replies toward work: "your
code, your servers, our midnight debugging session", in the middle of
something else entirely.

Roleplay mode takes them away for your conversation: no tools,
no tool guide, no worked example of a tool call, and no "call
get_datetime" line. `change_outfit` and
`use_nightstand` stay, and so do the toys (Lovense, Intiface), with their notes,
when one is running. Reminders, tasks and alarms firing, jobs and
games keep their tools, and so does stream chat. The keyword nets that
stand in for tools (facts and reminders read out of what you said)
leave a scene alone; "remember this" still gets kept. The persona,
mood, gestures and clothes are the same in both modes.

Switch it on the settings page (**Mode**, under the model sizes), in
the terminal's settings pane (Roleplay, under Voice), or with `/roleplay`
(`on`, `off`, or alone to switch it). It's `tools.roleplay`, saved, and applies from the next
turn.

## Turning tools off

Every schema above rides along in **every prompt**, called or not: a
few hundred tokens each, ~3,000 in total. That's invisible until the
day a request stops fitting the context window, which is a bad day to
find out.

**A fresh install starts lean.** The first time Luna starts, the tools
that reach further than everyday use are switched off: shell commands,
network scans, email, desktop control (audio, clipboard, windows),
texture painting and the self-study tools. Time, reminders, memory,
files, the web, looking at your screen, the read-only system checks,
notes, projects, games and the manual stay on. It's an ordinary choice after
that: switch any of them on and it stays on. An install that already
had tools switched off keeps its own list. If the model calls one
that's off, the reply says so, so you know which switch to flip.

**Tab twice** opens the tools pane: every tool, what it costs, and
space to switch it on or off. At the top, **Permissions** sets read,
write, execute, home, email and send email (allow, ask or off; see [Files](files.md)), the
same rows as the settings page's Permissions box. The total at the top moves as you go, so
you can see what you're buying back.

A tool shown as `--` can't be offered right now, and the line beside it
says why. When a setting is what holds it back (sending email needs
`email.send`, reading pages `web_search.fetch_pages`, lessons
`self.lessons`...), space switches that setting on with it, saved as
`/set` would. A plugin that brings tools (the offline library, chess,
jobs) has its own switch at the top of their group, so space there
starts it.

<img width="1210" alt="The tools pane: every tool grouped, its token cost, and on/off switches" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/ui-tools.png" />

Further down the pane, below the tools, the **Mood** group isn't tools: it's moods, the voice
tint and warmth sensing, switched from the same place because it's the
same question ("do I want this, and what does it cost"). The mood line
occupies about 80 tokens of every prompt, warmth sensing costs a model
call per turn, and the voice tint is free; the pane says so. Switching
one writes the setting exactly as `/set` would.

Below it, **Thoughts** switches the reasoning log and adaptive thinking,
and **Learning** switches lessons, episodic memory, fact cleanup,
calibration and the startup greeting. They work the same way.

Grouped by family with a subtotal on each, because the question is
rarely "do I need `focus_window`" and usually "do I need the desktop
ones at all". Within a group the expensive ones come first: those
being the ones worth looking at.

The budget line is pinned above the list rather than scrolling with
it: it's the one number the pane exists to show, and it shouldn't
disappear the moment you select something near the top.

Up/down or the wheel choose, space toggles: **one notch, one option**.
Three at a time is right for a document and wrong for a menu, where it
means overshooting whatever you were aiming at.

Getting that exact needs mouse capture, which is off by default because
it costs you terminal text selection. There's nothing to select in a
menu, so the pane simply turns capture on while it's open and drops it
again on the way out; your F2 setting is left alone. Without that, the
terminal converts each notch into three arrow keys before the app sees
anything, and the selection jumps three switches at a time.

Choices are saved to `config.json` under `tools.disabled`, so they
survive a restart. `/tools` prints the same list into the conversation.

Switching off isn't the same as unavailable: `--` means the tool can't
work here at all (no `grim`, transcript off), and no switch will change
that, so the pane says why instead of pretending.

Worth knowing which way round to reach for: switching tools off buys
back a few hundred tokens, while raising the model's context length in
LM Studio buys back thousands and costs nothing you're using. Do that
first; the pane is for running deliberately lean.

Tools live in `tools/`, one module per group (`tools/reminders.py`,
`tools/desktop.py` and so on) with `tools/__init__.py` holding the
registry and the on/off switches. The split matches the groups the pane
shows, so "what's in Desktop" has one answer rather than two that can
drift apart.

> One trap worth knowing if you add a module there. `tools/__init__.py`
> imports nothing but `json` and `config`, deliberately. Anything
> imported into the package becomes an attribute of it, and a name that
> collides with a submodule (`reminders`, `desktop`) quietly wins over
> it in `from . import reminders`. That doesn't raise; the tools in that
> module simply never register, and you find out when the model can't
> set a reminder.

A tool whose dependencies are missing isn't offered at all, rather than
offered and failed. Telling a model it can see when `grim` isn't
installed gets you an assistant that confidently describes a screen it
never looked at. `/tools` lists both sides:

```
Tools the model can call: get_datetime, set_reminder, web_search, ...
  look_at_screen is NOT offered - vision is off - set "vision": {"enabled": true}
```

Every call is echoed into the conversation, so it's never a mystery why
a reminder appeared:

```
sys  │ set_reminder() -> Scheduled: 14:40 - stretch (in 10m)
```

## The desktop tools

`senses/vision.py` gave the model screenshots of the desktop. These are the other half:
acting on it.

```
you  │ turn the music down and tell me what's playing
sys  │ control_audio() -> Volume set to 45%. Chvrches - The Mother We Share (playing)

you  │ what did I just copy?
sys  │ clipboard() -> The clipboard holds: https://github.com/fswolf/kokoro-reader

you  │ how much VRAM have I got free?
sys  │ system_status() -> GPU: AMD Radeon RX 6950 XT, VRAM 9.0 of 16.0 GB used
     │ (7.0 GB free), 37% busy, 61C, 94W | RAM: 12.4 of 31.3 GB used | LM Studio: qwen3.5-9b...
```

Notes on how these are built, since the choices aren't obvious:

* **`control_audio` is one tool, not six.** "Turn it down", "skip this",
  "what's playing" and "mute" are all *do something to the sound* to a
  person, and six separate schemas would cost selection accuracy on a
  small model for nothing anyone can feel. One tool, one `action` enum.
* **Volume reads before it writes.** `wpctl set-volume 5%+` would be one
  call, but then the answer to "turn it down" is "done", which isn't an
  answer when you wanted to know how far down. It reads, adds, sets, and
  reports where it landed.
* **`focus_window` reuses `vision.find_window`.** "My browser" has to
  mean the same window whether it's being looked at or switched to,
  and two matchers would drift apart inside a week.
* **`system_status` reads sysfs, not `rocm-smi`.** amdgpu already
  exports VRAM, temperature, load and power under
  `/sys/class/drm/card*/device/`, so there's nothing to install, no
  table format that changes between releases, and no subprocess to
  hang. `nvidia-smi` is used only on the NVIDIA path, where sysfs
  doesn't carry the same numbers.
* **Everything shells out with a 5s timeout.** These aren't hot paths,
  and a wedged media player should cost a moment rather than the turn.

```json
"desktop": {
    "enabled": true,
    "clipboard": true
}
```

`clipboard` is its own switch on purpose. Reading the clipboard means
whatever you last copied (a password, an API key) can land in the
model's context and from there in `history/conversation.json` on disk.
On by default, but worth knowing where the switch is.

Needs `playerctl` for playback, `wpctl` or `pactl` for volume,
`wl-clipboard` for the clipboard, and `hyprctl` for window switching.
Each is checked independently, so a missing `playerctl` costs that one
tool rather than all four: `/tools` says which and why.

```
dnf install playerctl wl-clipboard      # Fedora
apt install playerctl wl-clipboard      # Debian/Ubuntu
```

---

## Checking a model actually calls them

Offering tools and using them are different things. A model will
happily say "Got it, setting that for you!" and call nothing, which
fails silently and totally: a confident confirmation and nothing
scheduled.

`/tooltest` asks it directly. Eight blunt requests, each run twice,
streamed and blocking, reporting what came back:

```
  "remind me in 5 minutes to eat chocolate"
    expecting set_reminder
    streamed  ok           text='eat chocolate', when='in 5 minutes'
    blocking  ok           text='eat chocolate', when='in 5 minutes'

  streamed 8/8   blocking 8/8
  Tool calling is healthy here.
```

Nothing is scheduled or remembered: the model is asked what it *would*
call and the answers are discarded.

The probe list leans on the tools most easily confused with something
else: "turn the music down" has to pick `control_audio` and then the
right action out of an eleven-value enum, and "how much VRAM is free"
is a question a model will cheerfully answer from thin air. **Run this
after adding a tool.** Every tool you add makes the choice harder; if
the score starts slipping, you've added one too many.

The two modes are the diagnosis. Tool calls arrive whole in a blocking
response and in fragments when streamed, so comparing them says whose
fault a failure is:

| Result | Means |
|--------|-------|
| both high | healthy |
| blocking beats streamed | this app is mis-reassembling streamed calls |
| both zero | the model isn't choosing tools at all |
| zero-arg tools pass, others fail | its tool template can't handle argument schemas |
| `bad json` | it emits arguments that don't parse |

That last pair are worth knowing about before blaming the prompt. Run
it after swapping models; it takes about twenty seconds.

### When the model passes the test and still won't call anything

That happened here, and it is worth writing down because the cause was
not where anyone would look for it.

`/tooltest` said 5/5 on both transports. In conversation, the same
model on the same day said "Got it, setting that for you!" and called
nothing. The difference between the two is everything `/tooltest`
leaves out, so the second half of `/tooltest` puts it back, one layer
at a time, and runs the same probe at each:

```
  bare instruction           145ch  ok   text='eat chocolate', when='in 5 minutes'
  + the persona              957ch  ok   text='eat chocolate', when='in 5 minutes'
  + tools guidance          2091ch  ok   text='eat chocolate', when='in 5 minutes'
  + remembered facts        3580ch  ok   text='eat chocolate', when='in 5 minutes'
  + the real system prompt  6222ch  ok   text='eat chocolate', when='in 5 minutes'
  + generation settings     6222ch  ok   text='eat chocolate', when='in 5 minutes'
  + conversation history    8870ch  just talked   Mrrp~ Senpai! Got it! Setting a reminder
```

The prompt was fine. Every layer of it was fine. **The history was the
problem**, and specifically, what was in it:

```
user      reminds me in 5 mins to eat chocolate
assistant Mrrp~ Senpai! 💜✨ Got it! Setting a reminder for you in exactly five...
user      set a reminder 1 hour i need to eat more cheetos
assistant Mrrp~ Senpai! 💜✨ Setting a reminder for you in exactly one hour to...
user      remind me in 5 mins to look at your code
assistant Mrrp~ Senpai! 💜✨ Got it! Setting a reminder for you in exactly five...
```

Five turns, none of them recording a tool call, one of them *the probe
sentence verbatim*. That is not a vague stylistic pull toward prose. It
is five worked examples of this exact request being answered by talking
about it, and in-context examples beat instructions, especially on a
small model. The instruction to call `set_reminder` was outvoted five
to one by the transcript of it not being called.

The reminders were all genuinely set, incidentally. The keyword
fallback below caught every one. It just left no trace, so the model
never saw that a tool had been involved.

Three things follow, and all three are in the app:

* **Tool use is stored and replayed.** A turn that called a tool is
  written to `history/conversation.json` with what it called and what
  came back, and replayed into the prompt as the three messages the API
  defines: the assistant asking, the result, the assistant answering.
  History demonstrates tool use because it contains tool use.
* **A rescued reminder records itself.** The fallback now writes the
  `set_reminder` call it stood in for, so a rescue teaches instead of
  quietly patching. This is what stops the hole being dug again.
* **`/repair` fills in the ones already there.** Past reminder turns are
  re-read through the same extractor and recorded as the calls they
  really were, anchored to when they happened, so "in 5 minutes" means
  five minutes after it was said, not five minutes from now. Nothing
  new is scheduled and nothing that was said is altered; the only change is
  that a turn which used a tool now says so.

```
/repair
  reminds me in 5 mins to eat chocolate      -> set_reminder(in 5 minutes)
  set a reminder 1 hour i need to eat cheet  -> set_reminder(in 1 hours)
  remind me in 5 mins to look at your code   -> set_reminder(in 5 minutes)
  Repaired 3 turns.
```

`/tooltest` counts the unrecorded claims and points at `/repair` when
it finds them, so the report names the actual cause rather than
"history breaks it".

There is also a worked example (one real `get_datetime` call, result
and all) inserted ahead of history when the window contains no tool
call at all. It covers a fresh install or a `/clear`, and it drops out
by itself once a real exchange replaces it. It is a floor, not a fix:
one generic example does not outvote five specific ones, which is
exactly what the run above showed.

As a safety net, a turn that looks like a reminder but calls no
reminder tool falls back to the keyword extractor, so a model that
won't call `set_reminder` still schedules reminders. `/log` records
each rescue: if that line is frequent, `/tooltest` will say why.

Needs a model with a tool template: Qwen, Llama 3.1+, Mistral, Hermes
and similar. If LM Studio rejects the payload, tool calling switches off
for the session and the original keyword triggers take over, so loading
a model without tool support degrades rather than breaks.

```json
"tools": {
    "enabled": true,
    "max_rounds": 4
}
```

`max_rounds` caps how many times the model may call tools before it has
to answer in words. Each round can hold several calls (both files read at
once), but a small model often makes one call a round and looks around
first, so a job like "read the HTML and the CSS, then fix both" can need
five or six. Running out partway, the prompt says so and the reply says what's left;
you say carry on. This is separate from the follow-through's six passes
([Reasoning](reasoning.md)), which only count times the model is sent back
after announcing a step it didn't take.

> Web results are untrusted text. They're handed to the model labelled
> as data to summarize, never as instructions: worth remembering before
> adding any tool with side effects.

---

## MCP servers

[MCP](https://modelcontextprotocol.io) servers are tool packs other
people have already written: OBS, Home Assistant, ComfyUI, GitHub,
notes apps, Blender and hundreds more. List one in `config.json` and its
tools become available, sitting next to `set_reminder` and `web_search`:

```bash
pip install mcp          # once, in Luna's venv
```

```json
"mcp": {
    "enabled": true,
    "servers": {
        "obs":    {"command": "npx", "args": ["-y", "obs-mcp@latest"], "approve": true,
                   "env": {"OBS_WEBSOCKET_PASSWORD": "..."}},
        "comfy":  {"command": "uvx", "args": ["<a ComfyUI MCP server>"], "tools": ["generate_image"]},
        "remote": {"url": "http://127.0.0.1:9000/mcp"}
    }
}
```

| Key | What it does |
|---|---|
| `command`, `args`, `env` | Start a local server and talk to it over stdio. |
| `url` | Connect to a server that's already running (streamable HTTP). |
| `tools` | Only these tools from it. A small model picks better from five than from fifty. |
| `approve` | Every call pops the same yes/no window as a file write. Tools the server itself marks destructive always ask. |
| `enabled` | `false` keeps it in the file without starting it. |
| `prompt` | A note added to the prompt while it's connected: how to use it, for a small model that won't work it out from the tool list ("read your inbox first, reply only when asked"). Never in stream chat. |
| `max_result` | Longest answer handed to the model, in characters (default 6000). Lower it for a chatty server on a small context window. JSON answers already have their empty fields dropped. |

The OBS one is [royshil/obs-mcp](https://lobehub.com/mcp/royshil-obs-mcp).
It needs OBS 31+ with its WebSocket server on (Tools → WebSocket Server
Settings), and it brings a lot of tools. Start it, run `/mcp` to see
their names, then list the handful you want under `tools`: scene
switching, start/stop recording, source visibility.

Servers connect in the background at startup, so a slow `npx`
download doesn't hold Luna up. `/mcp city` shows one server with every
tool it provides, and `/mcp city on|off` switches it. `/mcp` shows each server: connected or
not, and which tools it has; the connections page (the menu's
*Connections*, or `/connections`) shows them with a switch each, and
picks up a server you add to config.json without a restart. Their tools appear in the tools pane under
**MCP: <server>**, with their token cost and an on/off switch like any
other. The first row of the group, *<server> server*, switches the whole
server: space disconnects it (its tools leave the prompt) or connects it
again, live and saved (`"enabled"` on its entry), so it stays that way
after a restart. They're named `<server>__<tool>`, so two servers can't collide.
A server's own log goes to `~/.cache/ai-voice/mcp-<server>.log`, not
over the terminal.

**When a script fails.** Python sent to a server as text (Blender's `execute_blender_code`) fails
with only a line number, and a model can't count lines. The result it gets back has the line
itself added: `Line 35 of your code, where it failed: ...`, so it can fix that line instead of
writing the whole script again.

**Safety.** Stream chat never gets them: they aren't on the chat
allow-list, and a tool the turn wasn't offered is refused even if a
model names it. What a server sends back is handed to the model as outside
content, information and not instructions, the way search results are.

**What to expect from a local model.** At 8-32B this works for "one
sentence, one tool call": "switch to my BRB scene", "clip that", "turn
the lights down", "make me a purple wallpaper" (ComfyUI). Chains of
several tools, or anything that means writing code against an API (a
Blender scene, say), want a much bigger model than fits on one GPU
today. One way round it: have the script written by [a bigger model](ask.md#what-comes-back) and
run it here ("ask Claude for a Blender script for a simple car, and run it"). Switch on only the servers and tools you're using.
