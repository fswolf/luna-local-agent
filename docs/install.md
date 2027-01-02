# Install

**What Luna needs:** a model server that speaks the OpenAI API: llama.cpp,
LM Studio, Ollama, vLLM or anything like them, on this PC or another machine
on your network. Luna connects to its address and does the rest. The
installer can get you started with llama.cpp or LM Studio on this machine,
and below is how I run mine and what's been tested. Running and fixing the
server itself (drivers, your graphics card, its settings) belongs to that
server's own project and docs, not this one. If `curl http://<address>/v1/models`
answers, Luna can use it.

```bash
git clone https://github.com/fswolf/luna-local-agent.git ~/luna-ai
cd ~/luna-ai
bash installer/install.sh               # Linux, macOS
```

```powershell
powershell -ExecutionPolicy Bypass -File installer\install.ps1    # Windows
```

**Already running a model server** (Ollama, LM Studio, llama.cpp, vLLM)? The
installer looks for one first, on its usual port (11434, 1234, 8080, 8000) and
at the address in `config.json`. If one answers, Luna is pointed at it and
nothing about model servers is set up or downloaded here: no llama.cpp, no
model, no embedding or reranker models. One on another machine, or on another
port, is found on Luna's first start instead: its Connect page asks for the
address. Luna sits happily next to other agents using the same server.

**A headless server** (no speakers, microphone or keyboard of its own, used
from a browser, a [Luna Station](stations.md) or the terminal over SSH):

```bash
bash installer/install.sh --server
```

That leaves out what only a desk needs: PortAudio (the audio library), the
compiler and headers for `evdev` (the push-to-talk key), and the wake word and
webcam extras. Her voice still works on stations and in the browser, since
it's made here and played there.

The installer walks through it, asking before anything that touches the
system:

1. **Checks.** Python 3.10-3.13 (it offers to install 3.12 if there's
   none), your GPU, disk space.
2. **System packages** through your package manager (dnf, apt, pacman,
   zypper, brew or winget): PortAudio for audio, espeak-ng for the
   voice, git, and on Linux what builds `evdev` for the push-to-talk key.
   On Linux it also offers grim, slurp, wl-clipboard and unrar. It shows
   the exact command first. On Debian and Ubuntu, if the `python3.X-venv`
   package isn't there afterwards, it stops and says what to run, since
   nothing after this step can work without it.
3. **Luna's Python environment.** It reuses `~/luna-ai-venv` (or an
   older `~/ai-voice-venv`) if you already have one, otherwise it makes `.venv`. PyTorch comes as the
   small CPU build, since only voice detection uses it here.
4. **The voice server.** It clones [kokoro-reader](https://github.com/fswolf/kokoro-reader)
   next to this folder, in its own environment, with PyTorch for your GPU
   (NVIDIA, AMD with ROCm, Apple) or the CPU. If a voice server is
   already answering on :8899, it uses that instead.
5. **The model server**, only when none was found already running: LM Studio
   (it tells you what to click), or llama.cpp built here (Linux) for the
   research features. Choosing llama.cpp is when it asks about the two recall
   models (embeddings and the reranker), since only Luna's own llama.cpp uses
   them.
6. **The chat model, picked for your machine.** These are the models I run
   and test Luna on, not the only ones it works with: any model with tool
   calling on llama.cpp or LM Studio should do (see [Models](models.md)
   for what's tested, quants, context and using your own). The installer
   reads how much graphics memory you have and offers the biggest one that
   fits, with room for the context and the vision adapter:

   | Graphics memory | Model | Download |
   |---|---|---|
   | 32 GB and up | Qwen3.5 27B, Q6_K, sees | 24 GB |
   | 22-31 GB | Qwen3.5 27B, Q4_K_M, sees | 18 GB |
   | 14-21 GB | Qwen3.5 9B, Q8_0, sees | 10 GB |
   | 11-13 GB | Qwen3.5 9B, Q6_K, sees | 8 GB |
   | 8-10 GB | Qwen3.5 9B, Q4_K_M | 6 GB |
   | 6-7 GB | Qwen3.5 4B, Q6_K, sees | 4 GB |
   | less, or none | Qwen3.5 4B, Q4_K_M (runs on the CPU) | 3 GB |

   Apple Silicon counts about two thirds of its shared memory. On Linux,
   integrated graphics (an AMD APU, Intel) runs the model out of system
   RAM, so it counts half your RAM (no more than the driver lets the card
   borrow), and at most 10 GB: shared memory is slow, and past a 9B Q4
   replies would come too slowly to talk to. `--model` picks another anyway. The
   card is shared, so it counts what else goes on it: the voice server
   on the GPU takes about 0.8 GB first, and the embedding model and
   reranker (extras below, about 0.8 GB each) only go on the card when
   the chat model still fits with them. Otherwise they run on the CPU
   (`EMBED_NGL=0`, `RERANK_NGL=0`), which a 0.6B model barely notices,
   rather than cost a model size. On a card under 16 GB the chat server
   also gets a smaller batch (`UBATCH=512`), which shrinks the scratch
   space llama.cpp sets aside on the card. You can pick another model from the list. With llama.cpp it downloads the model
   into `server/llama/models` and points `server/llama/server.local.env` at it; with
   LM Studio it fetches it through LM Studio's own `lms` command, or
   tells you what to search for. All Apache-2.0, with tool calling.

   **Uncensored by default.** It then asks uncensored or standard, with
   uncensored first: the same Qwen3.5 sizes with the refusals taken out
   (huihui-ai's abliterated versions, quantised by mradermacher, eyes
   included). That's what most people run a companion on. Standard is
   Qwen's own release, which turns down some requests; `--standard`
   picks it without asking. The download sizes are the same as above,
   give or take a few hundred MB.
7. **Extras, pick any**, from one checklist: wake word, MCP, portrait
   tools, Live2D runtime, pomf.tv chat, PDFs, toys, webcam, voices,
   stations and more. Each line says what it adds and what leaving it out
   means. Type the numbers to tick or untick (like `2 5`), then Enter.
   MCP and portrait tools start ticked; running the installer again starts
   from what you picked last time.
8. **Launchers.** A `luna` command and an app-launcher entry on Linux,
   `Luna.command` on macOS, `luna.cmd` and a Start menu shortcut on
   Windows.
9. **A health check**, then a summary of what's ready and what isn't.

Then start it:

```bash
luna            # or ./start.sh, or luna.cmd (or start.cmd) on Windows
```

The launcher starts the voice server too if the installer set one up,
and stops it again when Luna exits. One you were already running is
left alone.

**The first time**, before anything else, the first run asks three things: what
to call you, your pronouns, and what you mostly want Luna for
(Assistant, Companion or Streamer, see
[presets](configuration.md#the-settings-page)). Type the answers; `skip`
passes on one, `/skip` on all of it. Your name and pronouns go into
`agent/agent.json`'s `user` block, where you can change them later, and
it doesn't ask again.

In the desktop app and with `--web`, the setup window asks these instead,
on an **About you** page after the server connections: what to call you,
nicknames (optional), pronouns, and the preset. **Skip** leaves them for
later. The chat doesn't ask again after that; everything else about the
agent is in the settings, under Personality.

**The Luna app (no installer to run):** `app/luna.sh` (Linux and macOS),
`app/Luna.command` (double-click on a Mac: right-click > Open the first
time) or `app/Luna.cmd` (Windows) sets everything up by itself and starts
Luna. The first run downloads [uv](https://github.com/astral-sh/uv) and a
private Python 3.12 into Luna's own folder (`~/.local/share/luna`,
`~/Library/Application Support/Luna` or `%LOCALAPPDATA%\Luna`), then shows a
setup window that ticks through the installer's steps without asking
anything: no admin password, nothing installed system-wide. System packages
it can't install without one (PortAudio, espeak-ng) are listed there with
the command and a Copy button; Luna starts without them, typing only. When
it's done the window closes, the chat opens, and Luna is in your app menu
(Linux) or Start menu (Windows). Later starts go straight to the chat; an update
that changes its packages shows the setup window again. `--setup` runs it
again on purpose. With no model server answering yet, the window asks where
one is (below). The Windows and macOS launchers haven't been tested yet.

**Updating:** `./update.sh` gets the latest version. It saves a copy of
your `config.json` and `portrait/nightstand.json` in `agent/backups/` first, pulls the update while
keeping any changes you made, installs any Python packages the update
added, and then checks everything (below). If you and the update both
changed one of those two, your settings win. On Windows it's `update.cmd`,
which does the same; if the pull clashes over anything else, it stops
and tells you where your saved copies are. (It hasn't been tested
on Windows yet.)

`config.json` is yours and isn't in git: the first start makes it from
`config.example.json`. The same goes for `portrait/nightstand.json`, made
from `portrait/nightstand.example.json`. Both used to be tracked, so the
update that took one out of git removes the old copy - `update.sh` and
`update.cmd` put yours straight back from the backup they just made.

**Without the terminal:** `./start_web.sh` (`start_web.cmd` on Windows), the
same as `./start.sh --web`, starts Luna with no terminal screen. The [chat page](controls.md#chatting-in-the-browser)
opens in a window of its own with no address bar, the way the portrait
does, and everything happens there: talking, /commands, a tool asking
first. It runs on its own, so the terminal you started it from can
close; its output goes to `~/.cache/ai-voice/web.log`. The icon sits in
the system tray: a right click has Open app (the chat window), the portrait,
settings, the voice on or off, push to talk, Stop and Quit, a left click
does nothing, and hovering shows the status and model. If the chat window is
already open, Open app (and
starting Luna again) brings it to the front instead of opening a second
one. That works on Hyprland, Sway, X11 (with `xdotool` or `wmctrl`) and
Windows; GNOME and KDE on Wayland don't let an app raise a window, so
there it stays where it is.
With the tray there, closing the chat window leaves Luna running in it, like any
app with a tray icon; without one (GNOME needs the AppIndicator extension),
closing the chat window quits Luna. /quit always does, and quitting closes every
window Luna opened (the chat, the portrait, the pose studio, the live
monitor). `monitor.tray` false turns
the icon off; the icon's own log is `~/.cache/ai-voice/tray.log`.

**No model server yet?** Started this way, Luna doesn't quit: the chat window
asks where one is. It keeps looking where `config.json` says and where LM
Studio (port 1234) and llama.cpp (port 8080) usually are on this computer,
explains how to get LM Studio going, and takes the address of a server on
another computer (and its API key, if it has one). On Linux and macOS it
can also set one up for you: **Set it up** downloads llama.cpp's ready-made
release (Vulkan, or Metal on a Mac, under 50 MB) and a Qwen 3.5 model sized
for your graphics card into Luna's folder, with a progress bar, then starts
it (the same as `bash installer/install.sh --only llama --backend llama
--prebuilt`). Luna starts the moment one answers with a model loaded, and what it found is saved (`llm` in
`config.json`; a key goes in `~/.config/ai-voice/llm.json`, outside the
repo), so next time it starts straight away. "Not now" closes it. Running it
again while Luna is up just opens the window. `--web --here` keeps it on the terminal instead (Ctrl+C quits).
Plain `./start.sh` is the terminal screen, as before.

**Checking:** `./start.sh --check` says in plain words what's missing
and how to fix it: Python packages, the model server, the voice server.
`./start.sh` runs the package part on every start, and offers to install
anything new before Luna starts instead of stopping with an error.

```
Luna's check:
  ✓ Python packages
  ✗ no model server answering (llama.cpp :8080 or LM Studio :1234)
      → open LM Studio's Local Server, or build llama.cpp: bash server/llama/install.sh
  ✓ the voice server is installed - ./start.sh starts it
```

Run the installer again any time to repair or update. It picks up
where it left off and only does what's missing. `--yes` takes every
default, and `--check` only runs the health check. Other options:
`--backend lmstudio|llama|skip`,
`--voice install|url:http://host:port|skip`,
`--gpu auto|cpu|cuda|rocm`, `--extras wakeword,mcp,portrait,...`,
`--model auto|skip|4b|9b-q4|9b|27b...`, `--standard` (Qwen's own
release instead of the uncensored one).
`python installer/uninstall.py` removes what it added and never touches
your memory, history or settings.

**Platforms, honestly:** Linux is where Luna is developed and tested. On
macOS and Windows it installs and runs as a voice and text companion.
The Linux-only parts (the global hotkey through evdev, Hyprland window
tools, grim screenshots) say "not available" instead of working, and
nobody has run it there much yet, so reports are welcome. The full list
of what differs, and what's planned, is on [Platforms](platforms.md).

### By hand

```bash
python3.12 -m venv ~/luna-ai-venv && source ~/luna-ai-venv/bin/activate
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
pip install -r installer/requirements.txt
```

You'll also need PortAudio (`portaudio-devel` / `portaudio19-dev` /
`brew install portaudio`), a model server (below) and
[kokoro-reader](https://github.com/fswolf/kokoro-reader) running on
:8899. Speech isn't synthesized inside Luna: it's a client of that
server, and stays text-only without it.

---

# Running LM Studio

1. Install LM Studio
2. Download a model with tool calling ([which ones](models.md))
3. Start the Local Server
4. Verify it is running on:

```
http://localhost:1234
```

---

## Or llama.cpp directly

LM Studio runs llama.cpp underneath but only lets the chat API through.
Running llama.cpp's own server instead serves the same GGUF file and
opens up what LM Studio keeps inside: token probabilities, control
vectors, LoRA adapters, saved KV-cache slots. Luna works with either and
picks one by itself at startup, llama-server first if both are up.

Everything for it lives in `server/llama/`, beside the other server pieces
(`server/music/`). Before November 2026 it was `llama/` at the top of the
folder. If yours is still there, Luna moves your build, models, key and
settings across the next time it starts.

```bash
server/llama/install.sh          # build it - Vulkan on Linux ("rocm" for ROCm/HIP), Metal on a Mac
./start.sh                # starts llama.cpp too, then Luna; the header says "· llama.cpp"
```

Once llama.cpp is built, `./start.sh` starts it for you when no model
server is answering, waits for the model to load, and stops it again
when Luna exits. Its output goes to `server/llama/server.log`. A server you
started yourself (`server/llama/start.sh` in its own terminal, or LM Studio)
is used as it is and left running. To never auto-start it, set
`"autostart": false` (or `"backend": "lmstudio"`) in the `llm` block of
`config.json`.

`install.sh` clones llama.cpp into `server/llama/llama.cpp/` and builds only
`llama-server` and `llama-bench`, for this card. If a build tool or the
Vulkan headers are missing it prints the install line for your system
(dnf, apt, pacman or zypper) and stops, before the build starts. It
doesn't run sudo itself; the installer offers to install them first
when you pick llama.cpp there. A ROCm build is for the cards `rocminfo`
finds; `GPU_TARGETS=gfx1100 server/llama/install.sh rocm` names one by hand.
Vulkan and ROCm builds can sit side by side; `bin/`
points at whichever was built last. Run `server/llama/bin/llama-bench -m
<model>` under each to see which is faster on your GPU.
`install.sh update` pulls the latest llama.cpp and rebuilds.

**On a Mac** it builds for Metal, Apple's GPU, so an Apple-silicon Mac
runs the model on its GPU with no setup beyond the tools:

```bash
xcode-select --install         # Apple's compiler
brew install cmake bash        # Homebrew: https://brew.sh
server/llama/install.sh
```

The newer bash is for `start.sh`: macOS still ships bash 3.2, and
`start.sh` switches to Homebrew's by itself. The GPU shares the Mac's
memory, so the model plus macOS has to fit in RAM.

On a Mac, `server/llama/start.sh` reads `server/llama/server.mac.env` instead of
`server.env`: lighter settings (one slot, smaller batches, the reranker
off) so the model leaves room for macOS and its audio. On any machine,
put your own overrides in `server/llama/server.local.env`, which is read last
and never committed. That's the place for `MODEL=` with your model's
full path; the default pattern matches one particular model and won't
find yours. `LLAMA_ENV=<file>` picks a settings file by hand.

`start.sh` reads `server/llama/server.env`, which holds the same load settings
as LM Studio's model page: context 16384, every layer on the GPU, 9
threads, batch 4096/2048, 4 parallel slots sharing one KV cache, 32
context checkpoints. Edit it there.

llama.cpp keeps copies of recent prompts in system RAM to reuse them, up
to 8 GB per server unless told otherwise. `CACHE_RAM` (MiB, default
2048) caps the chat server's; the embedding and reranker servers keep
none, since every text they get is new. Older llama.cpp builds that
don't know the setting simply start without it. With `MODEL` left empty it finds the
GGUF in LM Studio's own model folders (the Flatpak's included), so there's no second 10 GB copy.
If LM Studio still has a model loaded it says so, because two copies
won't fit in 16 GB of VRAM. Eject it in LM Studio first.

Thinking comes back in `reasoning_content`, where the thought log
already looks. How many reasoning tokens the model may use is `REASONING_BUDGET` in
`server.env` (-1 unlimited, 0 off). `generation.reasoning` in
`config.json` is an LM Studio setting and llama-server ignores it.

Which server Luna uses:

```json
"llm": {
    "backend": "auto",
    "lmstudio_url": "http://localhost:1234/v1/chat/completions",
    "llama_url":    "http://127.0.0.1:8080/v1/chat/completions"
}
```

`auto` checks once at startup. `lmstudio` or `llama` forces one. To
switch servers mid-session, restart Luna.

Two more keys in the same block, both optional:

| Key | |
|-----|--|
| `model` | The model id to ask for, like `"qwen3.8-27b"`. Leave it out and Luna uses whatever the server has loaded. Set it on a server that holds several models (LM Studio with JIT loading, Ollama, vLLM); if that model isn't there, Luna shows offline instead of quietly using another |
| `api_key` | For a server that wants a key (LM Studio with authentication, vLLM `--api-key`, a hosted OpenAI-compatible endpoint). Better kept outside the repo in `~/.config/ai-voice/llm.json` as `{"api_key": "..."}`. Not needed for llama.cpp: `server/llama/.api_key` is used automatically |

**The model on another machine.** Put that machine's address in the
URLs above (`http://192.168.1.50:8080/...`), then on the model machine:

* llama.cpp: set `HOST="0.0.0.0"` in `server/llama/server.env` (the default
  only answers that machine itself), and copy its `server/llama/.api_key` into
  `server/llama/.api_key` on Luna's machine. Without the key, `auto` quietly
  falls back to LM Studio.
* LM Studio: turn on **Serve on Local Network** in the Developer tab.
* Open the port in its firewall (1234, 8080, 8081 for embeddings and
  8082 for the reranker),
  e.g. `sudo firewall-cmd --add-port=8080/tcp --permanent && sudo firewall-cmd --reload`.

`embed_url` and `rerank_url` in the same block point at the embedding
and reranker servers, if those run elsewhere too.

**Vision.** llama-server only takes images when it's started with the
model's vision adapter, a separate `mmproj-*.gguf`. It's off by
default (`MMPROJ=off` in `server.env`), because it costs about 1 GB of
VRAM as F16 and 2 GB as F32. To turn it on, set `MMPROJ=` empty and
`start.sh` looks for one in the model's own folder, which is where LM
Studio puts it, or set it to the file's full path. It prints
`vision: <file>` or `vision: off` when it starts. Without one, every
screenshot comes back "image input is not supported". A finetune that
doesn't ship its own mmproj uses its base model's (a Qwen3.5-9B
finetune takes the Qwen3.5-9B one). If there's a choice, take the F16
file: it reads images as well as the F32 at half the memory. Luna asks the server whether the loaded model takes images, and when
it doesn't, `look_at_screen` is left out of the tools and the tools pane
says why, instead of a turn failing.

**The key.** The first time `start.sh` runs it makes a random key in
`server/llama/.api_key` (gitignored, readable only by you) and starts the
server with it, with CORS limited to localhost. Luna reads the same
file and sends it with every request; LM Studio never sees it. Without
it, any web page open in your browser could reach a server on
localhost, and this one can write files (saved slots) and keep the GPU
busy. llama-server's own web page at :8080 will ask for the key too:
paste the contents of `server/llama/.api_key`.

**Token confidence.** On llama-server every turn also records the
probability of each token the model produced, and the top alternatives
whenever the pick was under 90%. LM Studio doesn't expose this.
See *Reasoning* below for what the viewer does with it. Switch it
off with `/set thoughts.token_probs false`.

### Recalling facts by meaning

`server/llama/start.sh` also starts a small embedding model on
127.0.0.1:8081, beside the chat server, whenever it finds one. Its
output goes to `server/llama/embed.log`, and Ctrl+C stops both.

With more facts than fit in a prompt, Luna normally picks the ones that
share words with what you said. With the embedding server running it
picks the ones closest in *meaning*, so "I got a new graphics card"
finds the fact about the 6950 XT even though no word is shared. The
newest few facts still always travel, and a fact has to clear a
similarity floor (`llm.embed_min_score`, 0.35) to come along at all.

The model is Qwen3-Embedding-0.6B. Either download it into
`server/llama/models`:

```bash
mkdir -p ~/luna-ai/server/llama/models
curl -L -o ~/luna-ai/server/llama/models/Qwen3-Embedding-0.6B-Q8_0.gguf \
  https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF/resolve/main/Qwen3-Embedding-0.6B-Q8_0.gguf
```

or search for it in LM Studio and download the Q8_0 GGUF. `start.sh`
looks in both places. It needs about 0.6 GB of VRAM. Without the model,
`start.sh` says so and starts the chat server alone. `EMBED` in
`server.env` is `auto` (start it if found), `off`, or `on` (refuse to
start without it).
Each fact is embedded once and cached in `agent/embeddings.db`; per
turn only what you said is embedded. If the server isn't answering Luna
goes back to matching words, with nothing to switch.

### The reranker (optional)

A second small model, Qwen3-Reranker-0.6B, can sharpen the pick. The
embedding model compares what you said and each fact as two separate
summaries; the reranker reads them side by side, so it's better at
telling a fact that answers you from one that's only on the same
topic. It's slower per fact, so it only reads the embedding's best
matches (`llm.rerank_candidates`, 24), and only on turns where more
facts match than there's room for. The similarity floor still decides
what counts as a match.

```bash
curl -L -o ~/luna-ai/server/llama/models/qwen3-reranker-0.6b-q8_0.gguf \
  https://huggingface.co/ggml-org/Qwen3-Reranker-0.6B-Q8_0-GGUF/resolve/main/qwen3-reranker-0.6b-q8_0.gguf
```

or `installer/install.py --extras reranker`. `start.sh` then runs it on
127.0.0.1:8082, logging to `server/llama/rerank.log`. It costs about 0.6 GB on
disk and under 1 GB of VRAM. `RERANK` in `server.env` works like
`EMBED`: `auto` (start it if the model is found), `off` (never, even if
it is) or `on` (refuse to start without it). Without it, recall works
exactly as before.

### Short on memory?

On a 16 GB machine, especially a Mac where the model shares memory with
everything else, these lines in `server/llama/server.env` free the most:

| Setting | Saves | What you give up |
|---------|-------|------------------|
| `EMBED_NGL=0`, `RERANK_NGL=0` | about 1.5 GB of VRAM | nothing but a moment: both run on the CPU instead |
| `RERANK=off` | under 1 GB | the reranker's sharper pick |
| `EMBED=off` | about 0.7 GB | recall by meaning (back to matching words) |
| `MMPROJ=off` (the default) | about 1 GB (F16) to 2 GB (F32) | screenshots, the webcam and Vibe City pictures |
| `EXTRA="-ctk q8_0 -ctv q8_0"` | about half the context memory | next to nothing: the context is kept at 8 bits instead of 16 |
| `CTX=8192` | half the context memory | shorter conversations before old turns drop |
| `PARALLEL=1` | slot overhead | jobs and chat wait for each other |
| `CACHE_RAM=512` | up to 1.5 GB of system RAM | reusing old prompts, so some turns start slower |

A smaller quant of the chat model (Q4 instead of Q6 or Q8) saves the
most of all.

**Compressing the context** (`-ctk q8_0 -ctv q8_0`) is the one to try
first on a smaller card: the model's working memory of the conversation
(its KV cache) is stored at 8 bits instead of 16, which roughly halves it,
and replies are about the same. Use it to fit the context you want on less
memory, or to keep headroom at the size you have. `q4_0` halves it again,
but that's where replies start to slip. It needs flash attention, which
`start.sh` turns on wherever the card supports it (`-fa auto`). If
`EXTRA` already holds something, add these after it. The llama-server log
shows the KV cache size at startup, so you can see what it saved.

### If the server dies mid-reply

If llama-server dies while a reply is streaming, the reply stops where it was,
followed by "llama.cpp stopped answering mid-reply ... the reply was cut
off there". The live monitor marks it **cut off**, and the half reply
isn't kept in the history. On AMD, a GPU reset (a `ring ... timeout` in
`dmesg`) wipes VRAM and takes llama-server down with it. After that,
every message says "llama.cpp unreachable ... nothing is listening
there" until you start it again with `server/llama/start.sh`.

---

# Running the Kokoro Server

Speech is synthesized by [kokoro-reader](https://github.com/fswolf/kokoro-reader)
rather than loading Kokoro in-process. One loaded model serves every app
that asks, so the assistant starts in seconds instead of waiting on its
own copy.

```bash
git clone https://github.com/fswolf/kokoro-reader.git ~/kokoro-reader

source ~/luna-ai-venv/bin/activate
KOKORO_VOICE=af_bella python3 ~/kokoro-reader/server/kokoro_server.py
```

Check it:

```bash
curl -s localhost:8899/health
curl -s localhost:8899/voices
```

Replies are streamed. Each sentence is sent to the server the moment the
model finishes writing it, so speech starts about a sentence in
rather than after the whole reply exists, and the next chunk is
synthesized while the current one plays, so there's no gap between them.
Chunks stay under the server's 1200-character limit.

If the server isn't answering, the assistant says so and keeps working
as a text chat.

In `config.json`:

```json
"tts": {
    "url": "http://127.0.0.1:8899",
    "speed": 1.0,
    "volume": 1.0,
    "pitch": 0.0
}
```

`pitch` is in semitones, applied to the audio after it comes back, so
it works with whatever engine is on the port, not just Kokoro. `+3` is
noticeably younger, `-3` older, and past about `±6` it stops sounding
like a person.

It shifts the formants along with the pitch, which is the naive
resample and deliberately so: a formant-preserving shift keeps the same
speaker's identity and only moves the note, which is right for music
and wrong for "give me a younger-sounding character". Moving them
together is what reads as a different person.

```
/set tts.pitch 3
```

applies immediately: no restart, so you can dial it in while it speaks.

| Variable | Default | Purpose |
|----------|---------|---------|
| `TTS_URL` | `http://127.0.0.1:8899` | Server address |
| `TTS_VOICE` | `config.json` → `voice` | Voice (`af_bella`, `am_adam`, ...) |
| `TTS_SPEED` | `1.0` | 0.5 - 2.0 |
| `TTS_PITCH` | `0.0` | Semitones. `+3` younger, `-3` older |
| `TTS_VOLUME` | `1.0` | Playback gain |

Environment variables win over `config.json`. The `KOKORO_*` names still
work too, since that's what kokoro-reader itself uses.

## Using a different speech server

Nothing in the assistant is tied to Kokoro. The client speaks a
three-endpoint contract and knows nothing else about what's behind it:

```
POST /tts   {"text": ..., "voice": ..., "speed": ...}  ->  WAV bytes
GET  /health                                           ->  {"ok": true}
GET  /voices                                           ->  the voice list
```

Two things worth knowing if you write your own:

Text arrives **pre-chunked** (split on sentence boundaries, under 1000
characters) and the next chunk is requested while the current one is
still playing. So the server never sees a wall of text and doesn't need
to stream; it just needs to return a sentence's worth of audio promptly.

Audio can come back in **any common WAV format**: 8/16/32-bit integer,
float32, float64, mono or stereo, at any sample rate. The client reads
the header and scales accordingly. That matters because most PyTorch
speech models emit float32, which Python's `wave` module refuses to
open at all.

Point `tts.url` at the new port and nothing else changes.

## Or a server speaking the OpenAI speech API

Many speech servers answer the OpenAI speech API (`POST /v1/audio/speech`)
rather than kokoro-reader's own three endpoints: Kokoro-FastAPI, wrappers
for Pocket TTS and Chatterbox, OpenAI itself, and more. Luna speaks both.
Pick the protocol, point `tts.url` at the server, restart:

```
/set tts.provider openai
/set tts.url http://127.0.0.1:8880
```

or choose **OpenAI speech API** as the protocol on the setup page's speech
step, which checks the server in that protocol and tells you when it speaks
the other one. On the settings page it's **tts.provider**.

- **The address** can be written with or without the `/v1` on the end.
  "This computer" on the setup page means port 8880, Kokoro-FastAPI's usual one.
- **The voice** is `voice`, by its **id** on that server, written exactly as
  the server lists it (capitals count: `Luna2` is not `luna2`). `/voice` lists
  the server's voices when it offers a list (Kokoro-FastAPI and Pocket TTS do);
  otherwise `/voice <id>` sets one.
- **The model** is `tts.openai.model`, `tts-1` by default, which most local
  servers accept or ignore. Set it when the server's docs name another.
- **A key** only when the server wants one (OpenAI's own does; one at home
  usually doesn't). Type it into `tts.api_key` on the settings page, which
  keeps it outside the repo in `~/.config/ai-voice/tts.json` (`{"api_key": "..."}`,
  readable by you only) rather than in config.json. Empty clears it.
  `TTS_API_KEY` in the environment wins over the file.
- **Audio** is asked for as WAV, including the streamed kind some servers
  send. A server that can only answer MP3 isn't supported.

Speed, pitch, volume, the mood's nudges and lip sync all work as with
kokoro-reader. The pronunciation table (`pronounce` in agent.json) is
Kokoro's own markup and isn't sent, since another engine would read it out.
The launcher doesn't start the bundled kokoro-reader while this protocol is
picked. With a server on another machine, or OpenAI's, each sentence to be
spoken is sent there. `/set tts.provider kokoro` switches back.

[Speech servers](speech-servers.md) compares the servers that have been tried
(Kokoro, Pocket TTS, Chatterbox, Qwen3-TTS) and walks through running Pocket
TTS in Docker, its languages and voice cloning.

## Or ElevenLabs

The voice can come from [ElevenLabs](https://elevenlabs.io) instead,
with no speech server at home at all. This is the one part of Luna that
then leaves your machine: **every sentence to be spoken is sent to
ElevenLabs** to be spoken, and it costs whatever your ElevenLabs plan
charges per character. Everything else stays local.

1. Put your API key outside the repo, in
   `~/.config/ai-voice/elevenlabs.json`:

   ```json
   {"api_key": "your key"}
   ```

   (or set `ELEVENLABS_API_KEY` in the environment).
2. Switch providers, then restart:

   ```
   /set tts.provider elevenlabs
   ```

3. `/voice` lists the voices on your account, your own clones
   included, and `/voice <name>` picks one.

The settings, all in the `tts` block of `config.json`:

```json
"tts": {
    "provider": "elevenlabs",
    "elevenlabs": {
        "voice_id": "",                  // set by /voice <name>
        "model": "eleven_flash_v2_5",    // the quick one; eleven_multilingual_v2 is richer and slower
        "stability": null,               // 0 to 1; null keeps the voice's own setting
        "similarity_boost": null         // 0 to 1; null keeps the voice's own setting
    }
}
```

The mood still nudges the speed (ElevenLabs takes 0.7 to 1.2, so
`tts.speed` and the mood are kept inside that), and `tts.pitch` and
`tts.volume` work the same as with Kokoro. The pronunciation table
(`pronounce` in agent.json) is Kokoro's and isn't used here. The
launcher doesn't start the local voice server while ElevenLabs is the
provider. `/set tts.provider kokoro` switches back.

---

# Run the Assistant

```bash
luna            # or ./start.sh, or luna.cmd (or start.cmd) on Windows
```

These find the virtualenv themselves, work from any directory, and pass
any arguments through. If the installer set up the voice server, the
launcher (`launch.py`) starts it first and stops it when Luna exits.
It checks the model server and the voice on the way past and *says* if
either is down rather than refusing to start. Luna runs as a text chat
without speech, and a launcher that won't launch is worse than one that
tells you why it'll be quiet.

Or without it:

```bash
source ~/luna-ai-venv/bin/activate
python main.py
```
