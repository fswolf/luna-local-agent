# Patches: training in habits

> **Experimental.** Collecting examples works and is safe to use every day. Training a
> patch is new: the first full run, start to finish, was done in November 2026 on an
> RX 7900 XT in a Debian VM, and the model server loaded the patch. What it ran into is
> in [The first run](#the-first-run); keep the [limits](#limits-and-known-gaps) in mind.

New to this? The [training walkthrough](training.md) goes through it step by step.
To train the model on raw text you choose (code, docs, books) rather than habits, see
[Training on a corpus](corpus.md).

A patch (a LoRA) is a small file that sits on top of the chat model and changes how it
writes, not what it knows. The persona, moods and memory stay where they are. A
patch trains in a habit by example: show the model a few hundred replies the way you want them,
and it picks up the pattern.

Two are planned:

- **Gestures:** gesture tags in the right places, so the portrait moves with the
  reply. A small model can't follow a gesture instruction in its prompt without its voice
  changing, but it can learn the habit from examples of its own replies.
- **Habits:** the things you'd correct: how a reply opens, emoji pile-ups, reply
  length, an overused phrase.

Each is its own patch, so one can be tested and rolled back without touching the other.

## In short

1. Talk as usual, and keep the good replies (`/good`) or your better version
   (`/fix <reply>`).
2. Look through them on the examples page now and then: approve, drop, edit.
3. With a few hundred approved, stop Luna and the model server, check with
   `training/train.sh gesture --check`, then run `training/train.sh gesture` (or `habit`).
   A writing style learns from text instead: *A writing style* below.
   Leave it running; overnight is a good time.
4. Restart `server/llama/start.sh`. The new patch loads by itself, for the model it was made for.
5. Try it with `/patches`, at half strength first if you like.

## Collecting examples

Talk as usual. When a reply is right, or you know how it should have gone:

```
/good                 keep the last reply as an example, as it is
/fix <better reply>   keep your version of the last reply instead
/unrate               take back the rating on the last reply
/examples             how many there are, and what you can do with them
```

In the web chat, replies have a thumbs up and a thumbs down beside the copy
button (small grey icons that show when you hover over a reply, and stay faintly there
on a phone), so you can keep any recent reply, not only the last one:

- Thumbs up keeps the reply as it is, like `/good`.
- Thumbs down asks how it should have gone. Type your version and it's kept like `/fix`; leave it
  empty ("Just mark it bad") and the reply is kept as a bad example: a reply not to give.
  Training learns from those too (KTO, below). Your version or a note still teaches more,
  since it shows what to do instead, and when you fix a reply, the original is
  kept beside it as a reply not to give.
- Or type a note instead of the reply and press **Model rewrites it**: "a playful no, she's
  not in the mood", "shorter, and tease me back". The chat model writes the reply from the
  same moment (the same prompt, the reply and your note), on your machine only, never a
  bigger model, and it's kept like your own version with the note beside it. A line in the
  conversation shows the rewrite; fix it on the examples page if it's off. This is how
  to train in things the model never does unprompted, like saying no, where there's no reply
  to keep.
- A reply with gesture tags in it goes to the **gesture** examples, the rest to **habit**.
  You can still switch it on the examples page.
- Changed your mind? Click the other thumb: it's still one example. Click the lit
  thumb again and the rating is taken back, the example with it (`/unrate` in the console
  does the same for the last reply).
- **Thumbs down, ↻, thumbs up:** mark a reply bad, have the model try again, and
  give the new one a thumbs up, and the two are kept as one example: the bad
  reply as the original and the new one as the reply, the same as typing the
  better version yourself. No thumb on the new one and nothing extra is kept.
  Take back the thumbs up and the first reply is a plain thumbs down again; take
  back the thumbs down and both go.

None of these reach the model: commands don't go into the history, the transcript or the notes,
so collecting examples doesn't change the conversation you're having.

Only your own turns can be kept. Not a guest's or a stranger's, not stream chat or
Discord, not a game or a job.

**Turns that used tools** are kept whole: each call, what came back, and the
answer after it, with the tools that were offered, so training sees what the model saw. A turn
with no calls keeps the offered tools too: "I'm going to read the
files~" with `read_file` right there is only a bad reply if training can see it was there.
(Ratings from before 2026-12-01 don't have that list; the export says how many.) Your
version replaces the answer after the tools; the calls stay as made. What came
back is never learned (it's the tool's words, not the model's). The calls are learned only where
the model's chat template writes them the way the model would: Qwen's drops the thinking from
calls before the answer, so on Qwen the calls are context and the answer is what's learned.
**A turn that was sent back** (the reply said "I'm going to read the files~" and stopped, and
the follow-through sent the model back to do it) is kept as what should have happened the first
time: your message, every call made across the passes in order, and the answer at the
end. The note that sent it back isn't in it, and a read it was told to repeat ("read it
again first") is kept once, unless something was changed in between. The text written
before it was sent back, after the calls made by then, is kept beside it as a reply
not to give, the same as the original of a fixed reply. So one thumbs up on such a turn is
a good example and a bad one: exactly the lesson. A thumbs down keeps only the first
text, as bad. Your version replaces the answer at the end; the first text is still
the bad half. On the examples page it says which part is which.
A turn stopped partway, out of tool rounds, or where a pass failed or took a screenshot
can't be kept: it shows Copy only.

A first patch wants **300 to 500** examples. There's no rush: they keep.

## Examples from a project's fixes

A project's [background work](projects.md#background-work) can take a dozen steps and a few wrong turns to get
one failing check to pass. What's worth learning from it is short: what failed, where to look,
the line that was wrong, what it should be. **Collect examples** on the project's card, or
`/projects collect <n>`, finds each step that turned a failing check into a passing one, and for each:

1. Makes a copy of the project as it was just before that step. The check has to fail there, and
   pass with the step's change. If only a test was changed, it isn't a fix and is left out.
2. Cuts the change down: pieces are left out for as long as the check still passes, so debug
   lines and dead ends go.
3. Takes the short way there for real, in the copy: run what fails, find the place, read it, make
   the edit, run it again. Every result in the example is what the tool really gave.

No model is asked anything, and the project's own folder is only read. What it finds waits on
the examples page like any other: nothing is learned from until you approve it. A second press
only does what's new.

## From the terminal

Everything the page does, typed:

```
/examples next                 read the oldest one waiting
/examples approve | bad | drop   about the one just shown, or give ids
/examples edit <id> <reply>    change its answer first
/examples list [waiting|approved|bad|dropped|all] [habit|gesture]
/examples show <id>            one of them; prompt <id> with the prompt it answered
/examples kind <id> habit|gesture
/examples delete <id>
```

The start of an id is enough.

## The examples page

`http://127.0.0.1:8792/examples/` (also in the Pages pane, and linked from `/examples`).
Newest first, each with what you said, the reply, and your version if you fixed it.

- **Approve**, **Bad** or **Drop**. Approved is a reply to give. Bad is a reply not to give,
  the same as a thumbs down: training learns from it (KTO). Marking one with your version
  (or a model rewrite) bad keeps the original reply and lets the version go, since it was meant to be
  the good one. Dropped stays on the page but is never trained on either way: Drop means
  "leave it out", Bad means "not this". Approving a bad one makes it a good one.
- When the problem is that the tools weren't used, mark it **Bad**: a version or a note
  can only change the words, not add the missing calls.
- **Edit** the reply in place; the original is kept beside it.
- Each reply can be kept once: `/good` twice keeps it once, and `/fix` after `/good` turns
  that example into your version.
- Switch an example between **habit** and **gesture**.
- **Delete** it for good.
- Fold out the conversation before it and the prompt it answered.
- **self-copy** marks a reply that repeats one of the replies before it, 12 words or more
  in a row (hover it for the stretch). Approving one teaches the copying: fix it or mark it
  Bad. The same measure as the thought log's self-copy flag ([Reasoning](reasoning.md)).

## Training a patch

By hand, when there are enough approved examples. Training needs the whole graphics
card, so stop Luna, `server/llama/start.sh` and LM Studio first. The script won't start while
the model servers or LM Studio still hold a model (`FORCE=1` to try anyway).

```
training/train.sh gesture --check    check first: lists anything missing
training/train.sh gesture --dry-run  a few steps on a small model: the container, the card and the method work
training/train.sh gesture            (or habit) the real run, overnight
```

### Thumbs down: KTO

Plain training (SFT) learns replies to give: there's no way to tell it "not this", so on
its own a thumbs down would teach nothing. KTO (Kahneman-Tversky Optimisation) learns
from both, one example at a time, no pairs needed: your thumbs up, versions and model
rewrites as replies to give, your thumbs down (and the replies you corrected) as ones not
to give. For each it compares how likely the reply is with the patch and without it (the
same model with the patch switched off, so no second copy of the model in memory), and
moves the patch to make the good ones likelier and the bad ones less likely. Good and bad
are weighted by how many of each there are, so a pile of thumbs down doesn't drown the
thumbs up.

`METHOD` in `training/train.env`: `auto` (the default) uses KTO when the export has both
kinds and plain training when there are only replies to give; `kto` or `sft` to choose.
`BETA` (0.1) is how far KTO lets the patch move from the model. A style patch always
trains plainly. At the end of a KTO run it prints the average reward of the last replies
to give and not to give: the first above the second is it learning. Both go in the
patch's `.json` (`reward_good`, `reward_bad`).

KTO scores each reply before training (the model before the patch) and again every step,
so a run takes a bit longer than plain training, in the same memory: only the reply's
tokens are scored, never logits for the whole prompt.

`--dry-run` trains a few steps (`DRY_STEPS`, 4) on a small model (`DRY_BASE`,
Qwen2.5-0.5B-Instruct, downloaded once) with your exported examples and the method it
would pick, then stops: nothing is converted or put in `server/llama/patches`. It needs
the card free like a real run. Do one after an update to the trainer, before leaving a
real run overnight.

What it does:

1. Exports your examples (`python3 -m training.export gesture` does just this step): the
   approved ones as replies to give, thumbs down and the replies you corrected as ones not
   to give. About one in ten is held back for testing and never trained on, the same ones
   every time, a corrected reply and your version always on the same side.
2. Builds the trainer container the first time (`training/Containerfile`: Unsloth with
   PyTorch for ROCm, in podman or docker), so nothing is installed on your system.
3. Trains, in the container, with your graphics card passed through. It prints how many
   examples it used, how many it left out and why, and the loss as it goes.
4. Turns the result into a GGUF patch in `server/llama/patches/`, with a `.json` beside it
   saying which model it was made for, how many examples, and when.

A patch is named for what it is: `gesture-<model>-<date>-n<examples>.gguf`. A second
run on the same day adds the time, so the first one is kept.

### Leaving it running

- **No timer to set.** It's a fixed amount of work, `EPOCHS` passes over your
  examples, then it stops and writes the patch. How long depends on how many examples
  there are and how long they are.
- **Watch the first few minutes.** It prints how many examples it's using (and how many
  were too long), a progress bar with the time left, and the loss every few steps. The
  loss should drift down.
- **The first run takes longest.** It builds the trainer image (PyTorch for ROCm,
  several GB) and downloads the full-size model (`BASE`, about 18 GB for a 9B) into
  `~/.cache/huggingface`. Both happen once.
- **Start it in `screen`** (or `tmux`). If your SSH connection drops, the run goes with
  it. `screen -S train` starts one, Ctrl+A then D leaves it running, and `screen -r train`
  comes back to it (in `tmux`: Ctrl+B then D, and `tmux attach`).
- **Let it finish.** Nothing is saved partway, so a stopped run starts over. Keep the
  machine from sleeping or rebooting.

### Settings

In `training/train.env`. Any of them can also be given on the command line, like
`BASE=/models/qwen-9b training/train.sh gesture`.

| Setting | Default | What it does |
|---|---|---|
| `BASE` | (none, required) | The full-size (safetensors) version of the exact model the server runs, not the GGUF. A Hugging Face id or a folder |
| `FOR_MODEL` | the model `server/llama/start.sh` last started | The GGUF the patch is for, by file name |
| `RANK` | 16 | How much the patch can change. Small, so the habit is picked up without forgetting other things |
| `EPOCHS` | 2 | Passes over the examples |
| `LR` | 1e-4 | Learning rate: low and gentle |
| `MAX_LEN` | 16384 | Tokens. Longer examples are left out; the run says how many. The whole prompt counts, and the tools offered: a tool turn is often 11k to 21k. Lower it if memory runs out |
| `LOAD_4BIT` | 1 | Loads the model in 4 bits so a 9B fits a 16 GB card |
| `ENGINE` | podman, else docker | What runs the trainer |
| `ROCM` | rocm6.4 | The PyTorch build in the container: rocm6.4 for ROCm 6 drivers, rocm7.2 for 7 |

### Setting BASE

`BASE` is the one setting every run needs. Open `training/train.env` and put the
full-size version of the chat model between the quotes:

```
BASE="${BASE:-DavidAU/Qwen3.5-9B-The-Defiant-Fable-Uncensored-Heretic-NEO-IMATRIX-MAX-MTP}"
```

It has to be the **same model the server runs, at full size**: the 16-bit safetensors, not the
GGUF. The GGUF is a packed copy for running; the trainer learns on the original, and the
patch it makes is turned into a GGUF that sits on top of the packed one. A different
finetune, or the stock model it was made from, gives a patch that doesn't fit.

To find it:

1. The model's file name is in `server/llama/server.env` (`MODEL`), and
   `training/train.sh habit --check` prints it on its first line.
2. On Hugging Face, open the GGUF's page. The full-size version is usually the same
   name without `-GGUF`, by the same author, and its page has a *Browse quantizations*
   link back to the GGUF repo. Check it says *Safetensors*.
3. Put that id in `BASE`. The first run downloads it (about 18 GB for a 9B) into
   `~/.cache/huggingface`; or download it yourself and give the folder instead.

What I run, and set:

| | |
|---|---|
| The model (`MODEL`) | `Qwen3.5-9B-The-Defiant-Fable-Uncnr-Heretic-NEO-MAX-MTP-Q8_0.gguf`, from `DavidAU/Qwen3.5-9B-The-Defiant-Fable-Uncensored-Heretic-NEO-IMATRIX-MAX-MTP-GGUF` |
| `BASE` | `DavidAU/Qwen3.5-9B-The-Defiant-Fable-Uncensored-Heretic-NEO-IMATRIX-MAX-MTP` |
| `FOR_MODEL` | left empty: `start.sh` notes the model it starts, and the patch is named for it |

`--check` shows both before anything runs: `patch: habit, for <the GGUF>` and
`trained on: <BASE>`. If those two aren't the same model, stop there.

### What is learned from

Only the last reply in each example: the one you approved or wrote. The prompt, your
lines and the earlier replies in that conversation are there as context, never learned
from, since you never reviewed them. Whatever the model's chat template writes before a
reply (Qwen's empty thinking block) is context too, so a patch doesn't train the model to skip
thinking.

## A writing style

A style patch learns how a pile of writing reads: novels in a genre, an author's voice,
the way a kind of book talks. It learns from text instead of examples:

```
mkdir -p agent/dataset/style/novels         # one folder per style: letters, numbers, - and _
cp ~/books/*.txt agent/dataset/style/novels/
training/train.sh style novels --check
training/train.sh style novels               # overnight, like the others
```

Books as EPUBs? `training/books.py` turns them into text first (below).

Plain text (`.txt` or `.md`, in subfolders too) is cut into pieces of about 1,000
words at paragraph breaks (blank lines, or every line in a file that has none), and every word of each piece is learned. A few MB
of text is plenty for a first try. Strip anything that isn't the writing first: a
licence block, a table of contents, page numbers.

Your approved chat examples go in with it, so replies keep answering you instead of
narrating. Without any, a style patch can turn every reply into a page of a book;
`train.sh` says so, and a low strength (`/patches style-novels 0.3`) keeps it in check.

It loads next to any other patch for the model, each at its own strength:
`/patches style-novels 0.5`.

### Books to text

`training/books.py` turns `.epub` books into text for a style patch. Run it and drag
books, or a folder of them, into the window, then press Enter:

```
python3 training/books.py
```

or give them on the command line (`python3 training/books.py ~/books`). Folders are
searched all the way down. Each book becomes `Title - Author.txt` in
`agent/dataset/style/novels/` (rename the folder for another style), with only the story:
the copyright page and contents before it, and the acknowledgements and "about the
author" after it, are left out. The books themselves aren't touched. It says how many
words it got from each, and names any it couldn't read: DRM-locked books, and `.mobi`
or `.azw` files. Look inside a couple first: EPUBs vary, and now and then an "also by"
page slips through. It runs anywhere Luna's folder is (it needs `core/`), so convert
on the desktop and copy the folder to the server.

It changes how the model writes, not what it knows. Trained on physics books it would sound
like one and make up the physics: for knowledge, the knowledge folder is the tool (the model
looks it up from the real text). `agent/dataset/` never goes into git, so the books
stay on your machine. Train on what you own or what's free to use, and only share a
style patch made from text that's free to share.

## Training on the model server

Training needs the graphics card the model runs on. When that's another machine (a
server, or a VM with the card passed through), train there. That machine needs a little
of Luna's folder, not all of it, and nothing installed in Python: the export runs on
plain `python3`.

1. **A Luna folder on the server**, say `~/luna`, with:
   - `training/` and `config/`, copied from your Luna folder;
   - `agent/dataset/examples.jsonl`, your examples. They're collected where Luna runs
     and never go in git, so copy them over again before every run;
   - the llama folder at `server/llama`. If the server already runs the model from a
     copy of `server/llama` somewhere else (say `~/luna/llama`), link it rather than
     copying: `mkdir -p ~/luna/server && ln -s ~/luna/llama ~/luna/server/llama`. The
     script reads which model is running (`patches/.current_model`, written by
     `start.sh`) and writes the patch where `start.sh` loads it from, so both have to be
     the folder the server really uses.

   Any way of copying works: `scp`, `rsync`, or FileZilla over SFTP.
2. **`BASE` in `training/train.env`**: the full-size version of the exact model the
   server runs ([Setting BASE](#setting-base) above).
3. **Docker or podman.** With Docker, your user has to be in the `docker` group:
   `sudo usermod -aG docker <you>`, then log in again (`docker ps` should list nothing,
   not "permission denied").
4. **Memory.** Loading the full-size 9B to pack it into 4 bits goes through the
   computer's memory first, about 15 GB at the peak. A VM with 16 GB or less needs swap
   or the run is killed while loading (`dmesg` says "Out of memory"):

   ```
   sudo fallocate -l 16G /swapfile && sudo chmod 600 /swapfile
   sudo mkswap /swapfile && sudo swapon /swapfile
   echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
   ```
5. **`screen`** (or `tmux`) for leaving it running: `sudo apt install screen` on Debian.
6. **Stop the model server**, then check and run:

   ```
   cd ~/luna && training/train.sh habit --check
   screen -S train
   cd ~/luna && training/train.sh habit
   ```
7. **Start the model server again.** It loads the new patch by itself.

**Memory and disk.** A 9B loaded in 4 bits (`LOAD_4BIT=1`) takes 5 to 6 GB of the card,
and training a patch adds the room for the examples on top, so a 16 to 20 GB card has
space once the model server is stopped. The model server and the training together don't fit. The
disk needs about 18 GB for the full-size 9B and a few GB for the trainer image.

From Luna on your desktop, `/patches` shows the patches the server has loaded ("loaded
on the model server") and `/patches <name> 0.5` changes their strength, the same as on
one machine.

### The first run

Fourteen examples, two passes, `LOAD_4BIT=1`, on an RX 7900 XT (20 GB) in a Debian VM
with Docker. What it ran into, all handled in the scripts now:

| What happened | Why, and the fix |
|---------------|------------------|
| `permission denied` on the Docker socket | not in the `docker` group: `sudo usermod -aG docker <you>`, log in again |
| `unable to find group render` | the group exists on the host, not in the container: `train.sh` passes the `video` and `render` groups by number |
| `getpwuid(): uid not found: 1000` | your user doesn't exist in the container: `train.sh` sets `USER` and `LOGNAME` |
| killed while loading the model | out of memory (`dmesg`): 16 GB of swap, above |
| `unexpected keyword argument 'warmup_ratio'` | Transformers 5 dropped it: `train.py` passes `warmup_steps` and only the settings the installed version takes |
| `AssertionError: expected size ... stride ...` in `_scaled_dot_product_flash_attention_backward` on the first step | PyTorch's compiler got the attention step's memory layout wrong on ROCm. Off for training by default now; `COMPILE=1` in `train.env` tries it again |
| `FileNotFoundError` writing the `.gguf` | `server/llama` was a link to `~/luna/llama`, outside the folder the container sees. `train.sh` mounts the link's real folder now |
| 7 of 14 examples left out | longer than `MAX_LEN` (16384 tokens) |
| `causal_conv1d is not installed` | a warning only: part of Qwen3.5 uses PyTorch's slower, correct fallback |

If the conversion fails after training, run the same command again the same day: a
run folder that already holds a trained patch is converted without training again.

Container versions that worked: Unsloth 2026.11.12, Transformers 5.17, PyTorch
2.9.1 with ROCm 6.4, which supports the 7900 XT (gfx1100) without `HSA_OVERRIDE_GFX_VERSION`.

Fourteen examples is far too few to change how the model writes; that run proved the route,
from a thumbs-up to a patch the server loads.

## Using a patch

Restart `server/llama/start.sh`. It loads every patch made for the model it's starting and
leaves the others out, saying which and why. `PATCHES` in `server/llama/server.env`: `auto`
(the default), `off`, or the names to load.

```
/patches                  what's there, what's loaded, what's made for another model
/patches gesture 0.5      half strength (0 = off, 1 = full), until the next restart
```

The strength lives in the running model server, not in Luna: `/patches` only asks the
server to change it, from wherever Luna runs. That's why it goes back to full when the
model server restarts. Each patch has its own strength, so several can be loaded at once,
each turned up or down on its own.

To roll a patch back, set `/patches <name> 0`, or take it out of `PATCHES` (or delete the
file) and restart.

### Changing models

A patch only fits the model it was trained on. Change `MODEL` in `server.env` and the old
patches stay out by themselves; nothing breaks, and `/patches` says they're for another
model. It goes by the GGUF's file name, so another quant of the same model (Q8_0 instead
of Q4_K_S) counts as another model too. The patch does fit it, since both come from the
same full-size model: set `"for"` in the patch's `.json` to that file's name (without
`.gguf`) to load it there. Train new ones for the new model from the same examples, with `BASE` set to its
safetensors version.

The examples are what matters. They're plain conversations, not tied to a model, so
they carry over to every model you use.

## Where things are kept

| What | Where | In git? |
|---|---|---|
| Examples | `agent/dataset/examples.jsonl` | Never: they hold the whole prompt, your facts included |
| Text for a style patch | `agent/dataset/style/<name>/` | Never |
| Exports for training | `agent/dataset/export/` | Never |
| Training runs | `agent/dataset/runs/<name>/` | Never |
| Patches | `server/llama/patches/` | Never: built from your examples, for your model |
| Settings | `training/train.env`, `PATCHES` in `server/llama/server.env` | Yes |

## Limits and known gaps

- **One real run so far**, on an RX 7900 XT ([The first run](#the-first-run)). It's
  Linux only, on an AMD card through ROCm for now.
- **Luna's own model server only.** Patches are loaded by `server/llama/start.sh` (llama.cpp's
  server). LM Studio and other servers don't load them; `/patches` can only change the
  strength on llama.cpp's server.
- **AMD cards.** ROCm support for the RX 6000 series is listed as limited, and 4-bit
  loading on AMD is newer than on NVIDIA. If the model won't load in 4 bits, that's
  where to look first.
- **Tools.** Plain examples train without the tool list; tool turns carry it.
  A tool turn is long (the tool list and every result count), so `MAX_LEN` in
  `training/train.env` may leave some out: the trainer says how many. Keep patches gentle
  and check tools still work after loading one (`/tooltest`).
- **Gesture tagging.** Gesture examples have to be tagged by hand for now: `/fix` with
  the tags where they belong, or edit them in on the examples page. A reply with a tag in
  it is filed as **gesture** by itself. Also switch some good replies with no tag to
  **gesture**, so the patch learns that most replies need none. Tagging real replies
  automatically, and scripted practice conversations, are planned.
- **Before and after.** The [eval set](eval.md) scores the loaded model on your own history: load the patch, `/eval run`, set its strength to 0, run again, then `/eval compare`. Training doesn't run it by itself yet.
