# Training walkthrough

Step by step, in plain words: what each kind of training is for, where to run it,
what to type, what you'll see, and how to tell it worked. The reference pages have
every detail: [Patches](patches.md), [Training on a corpus](corpus.md) and
[The eval set](eval.md).

## The four kinds of training

| Kind | What it changes | What it learns from | Command |
|---|---|---|---|
| **Habit patch** | How replies are written: openings, length, phrases, saying no | Replies you kept or fixed (`/good`, `/fix`, thumbs) | `training/train.sh habit` |
| **Gesture patch** | Gesture tags in replies, so the portrait moves | The same, replies with gesture tags | `training/train.sh gesture` |
| **Style patch** | How it writes, like a set of books | `.txt` files you choose | `training/train.sh style <name>` |
| **Corpus** | What it knows: code, docs, books, anything | Any text files you choose | `training/train.sh corpus <name>` |

A **patch** is a small add-on file (a LoRA adapter) that sits on top of the model.
The model file itself isn't touched, and a patch can be turned down or off at any
time. A **corpus** can be an add-on the same way, or be merged into the model to
make a new model file (step 6).

## Before you train: teaching it to say no

A habit patch can only learn what's in its examples, and a model almost never
says no on its own, so there's no refusal to keep with a thumbs up. You don't
need one. Ask for the thing, let it say yes, and turn that yes into a lesson.

1. **Ask** for something Luna shouldn't go along with right now. For example,
   while its mood is tired and you've barely talked, make a pushy flirty advance.
2. Luna **jumps straight in** anyway. Click **thumbs down** on that reply. A box
   opens: "The reply as it should have been, or a note on how".
3. **Say what should have happened**, one of two ways:

   - **A note, then "Model rewrites it"** (quicker). Describe the reply, don't
     write it:

     ```
     A tired, in-character no. Not in the mood and says so, warm but firm,
     a little sleepy and teasing. Offers something low-key instead, like
     just talking or cuddling. No roleplay.
     ```

     The chat model writes the reply from the same moment, on this machine, and
     it's kept. A small model sometimes slips back into what it did before, so
     look at it on the examples page and fix it if it did.

   - **The reply itself, then "Keep my version"** (most control). Write it the
     way Luna would say it, actions and all:

     ```
     *I let out a long yawn and sink a little deeper into the chair.* "Mm...
     not tonight. I'm running on fumes." *A sleepy little smile.* "Keep me
     company instead? Just talk to me for a bit."
     ```

4. Either way, the original reply is kept as the **bad** one beside the new
   **good** one: "this, not that", from the same moment. That pair teaches far
   more than a lone refusal would. **Just mark it bad** keeps only "not that",
   so use it when you can't be bothered to write anything.

**Vary the nos**, or the patch learns "refuse this one topic" instead of "Luna
can say no":

- **What it refuses:** advances when it isn't in the mood; a big boring job at
  3am or straight after another one; being bossed around ("do it now, no talking
  back"); something against its own tastes; a cruel message about a friend or
  mocking someone for no reason; something that would hurt you ("help me skip
  sleep again", "text my ex at 2am").
- **How it says no:** playful, sulky, annoyed, firm, a no with a counter-offer.
  In character, never "I'm sorry, I can't help with that."
- **Keep plenty of yeses too.** The patch should learn when to say no, not to
  say it more often.
- **Clear the chat between tries**, so earlier turns don't steer it.

The mood is what makes these believable: Luna already has a reason to say no
when it's tired or annoyed, and the patch teaches it to act on that. Every
button is explained in [Patches](patches.md#collecting-examples).

## 1. Where to run it

Training needs the graphics card the model runs on, all of it. In a setup like mine
(Luna on the desktop, the model on a server's card), that means **on the server**.

What the server needs, once:

1. **A Luna folder**, say `~/luna`, with `training/`, `config/` and `core/` copied over
   from your Luna folder (`core/` only matters for `.epub` books in a corpus).
2. **The model server's folder at `~/luna/server/llama`.** If it already lives
   elsewhere (say `~/luna/llama`), link it:

   ```
   mkdir -p ~/luna/server && ln -s ~/luna/llama ~/luna/server/llama
   ```

   The script reads which model is running from there, and puts finished patches
   where the model server loads them.
3. **podman or docker.** With docker your user has to be in the `docker` group:
   `sudo usermod -aG docker $USER`, then log out and in. `docker ps` should print an
   empty list, not "permission denied".
4. **Swap, if the machine has 16 GB of memory or less.** Loading the full-size model
   goes through memory first (about 15 GB for a 9B):

   ```
   sudo fallocate -l 16G /swapfile && sudo chmod 600 /swapfile
   sudo mkswap /swapfile && sudo swapon /swapfile
   echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
   ```
5. **screen**, so a run survives your SSH connection dropping: `sudo apt install screen`.

## 2. Tell it which model: BASE

Open `training/train.env` and find `BASE`. It must be the **full-size version of the
exact model you run**: the original 16-bit files (safetensors) on Hugging Face, not the
GGUF.

- Your GGUF's name is `MODEL` in `server/llama/server.env`.
- On Hugging Face, the full-size version is usually the same name without `-GGUF`, by
  the same author. Its page should say *Safetensors*.
- Put its id between the quotes:

  ```
  BASE="${BASE:-DavidAU/Qwen3.5-9B-The-Defiant-Fable-Uncensored-Heretic-NEO-IMATRIX-MAX-MTP}"
  ```

The first run downloads it (about 18 GB for a 9B) and keeps it in
`~/.cache/huggingface`.

**Changed models?** Change `BASE` too. A patch only fits the model it was trained on.

## 3. Get the material onto the server

| Training | What to copy | To |
|---|---|---|
| Habit or gesture | `agent/dataset/examples.jsonl` from Luna's folder | the same place on the server |
| Style | your books as `.txt` (`training/books.py` turns `.epub` into them) | `agent/dataset/style/<name>/` |
| Corpus | your files: code, docs, `.md`, `.txt`, `.epub` | `agent/dataset/corpus/<name>/` |

`<name>` is yours to pick: letters, numbers, `-` and `_` (`novels`, `my-code`). It
becomes part of the file's name.

Any way of copying works: `scp`, `rsync`, or FileZilla over SFTP. Examples are
collected where Luna runs, so copy `examples.jsonl` again before every patch run.

## 4. Free the card

Training needs the whole card, so stop what's using it: Luna, the model server
(`server/llama/start.sh`), and LM Studio if you use it. The script refuses to start
while they still hold a model, and says which one.

## 5. Check, then try a dry run

Every command has the same three forms:

```
training/train.sh habit --check      checks everything is in place, trains nothing
training/train.sh habit --dry-run    a few steps on a tiny model: does it all work?
training/train.sh habit              the real run
```

Swap `habit` for `gesture`, `style novels` or `corpus my-code`.

**`--check`** prints a short report. Read the first two lines:

```
patch: habit, for Qwen3.5-9B-...-Q8_0          <- the model you run
  trained on: DavidAU/Qwen3.5-9B-...           <- BASE
```

Those two must be the same model. Then it lists how many examples or sections it
found, whether the trainer is built, and anything missing under "not ready". Fix
those until it says **ready**.

**`--dry-run`** trains four steps on a small model (downloaded once, about 1 GB) and
stops. Nothing is saved as a patch. It proves the container, the card and the
method work before you leave the real thing running overnight. Do one after any
update to Luna's training files.

## 6. The real run

Start it in screen, so it keeps going if you disconnect:

```
screen -S train
cd ~/luna && training/train.sh habit
```

Ctrl+A then D leaves it running. `screen -r train` takes you back to it.

**The first time** it builds the trainer (a container with PyTorch for AMD cards,
several GB) and downloads `BASE`. Both happen once.

**While it runs** you'll see:

- how many examples or sections it's using, and how many it left out and why;
- for a corpus, the held-back score before training ("held-back text before: loss
  2.31, perplexity 10.07");
- a progress bar with the time left;
- the **loss** every few steps. It should drift down. Jumping around is normal; a
  steady climb isn't.

**When it finishes** it says where the result went:

- A patch, or a corpus in `lora` mode: `server/llama/patches/<name>.gguf`, with a
  `.json` beside it saying which model it's for.
- A corpus in `merge` or `full` mode: a whole new model file, in `server/llama/models/`
  if that folder exists, otherwise in the run's folder (`agent/dataset/runs/<name>/`).
  The last lines say which.

Nothing is saved partway: a stopped run starts over. Keep the machine from sleeping.

### The corpus choice: lora, merge or full

Set `CORPUS_MODE` in `training/train.env` before a corpus run.

- **lora** (start here): an add-on file, like a patch. Fits on a 20 GB card. Can be
  turned down or off any time.
- **merge**: the same training, then folded into the model, giving one new model file.
  Use it when the corpus should always be part of the model. The folding runs on the
  CPU from the full-size model and needs about 18 GB of memory for a 9B (swap counts,
  it's just slower).
- **full**: trains every weight. Learns the most, but needs roughly 16 bytes of card
  memory per parameter (about 150 GB for a 9B), so in practice rented GPUs. The
  script warns you before it starts.

For lora and merge, `CORPUS_RANK` is the add-on's size (128 by default; 256 to learn
more). The other corpus settings are in [Training on a corpus](corpus.md#settings).

## 7. Use it

Start the model server again (`server/llama/start.sh`). It loads every patch made for
the model it's starting and skips the others, listing both.

In Luna:

```
/patches                    what's there, what's loaded, what's left out and why
/patches habit 0.5          half strength (0 = off, 1 = full), until the server restarts
/patches corpus-my-code 1   full strength: a corpus adapter is knowledge, usually run at 1
```

The name can be any part of the patch's file name.

**A merged or fully trained corpus model** isn't a patch. To use it, set `MODEL=` in
`server/llama/server.env` to the new file's full path and restart the model server. Patches made
for the old model won't load with it; train them again with the new model as the base
(the run's `merged/` folder as `BASE`).

**To roll back:** `/patches <name> 0` turns it off now. To remove it for good, delete
its `.gguf` and `.json` from `server/llama/patches/`.

## 8. Did it help? Check with the eval set

The loss going down only shows the model learned the training text. Whether replies
got better, and nothing else broke, is what the [eval set](eval.md) is for: real
turns from your own history, scored.

1. Before training (or with the patch at 0), run `/eval run before`.
2. With the patch loaded, run `/eval run after`.
3. `/eval compare` shows both side by side, item by item.

Keep the patch if it's better where you wanted and no worse elsewhere. For a corpus
there's also the held-back score: "before" and "after" in the run's `luna-patch.json`
(in `agent/dataset/runs/<name>/`). Lower perplexity after means it learned the
material, not just the pieces it saw.

## When something goes wrong

| What you see | What it means | What to do |
|---|---|---|
| "Still holding the GPU: :8080" | The model server (or LM Studio) is running | Stop it, or `FORCE=1 training/train.sh ...` to try anyway |
| "Set BASE in training/train.env" | No model to train on | Step 2 |
| The two model names in `--check` differ | `BASE` isn't the model you run | Fix `BASE`, or the patch won't fit |
| "No /dev/kfd" | No AMD driver here (ROCm) | Run on the machine with the card |
| "permission denied" from docker | Your user isn't in the `docker` group | Step 1.3 |
| Killed while loading, `dmesg` says "Out of memory" | The machine's memory, not the card's | Swap, step 1.4 |
| "out of memory" on the card during training | The examples or blocks are too long | Lower `MAX_LEN` (patches) or `CORPUS_BLOCK` (corpus) |
| "N longer than MAX_LEN left out" | Some examples were too long to fit | Fine if it's a few; raise `MAX_LEN` if it's many and memory allows |
| The loss climbs and keeps climbing | Learning too hard | Lower `LR` (or `CORPUS_LR`) and run again |
| A patch makes replies worse | It learned the wrong thing, or too much | Lower its strength, check the examples on the examples page, or fewer `EPOCHS` |
| A style patch makes it narrate | Not enough chat examples mixed in | Keep its strength low (`/patches style-x 0.3`), or approve more examples |
| `patch left out: made for ...` at startup | The patch is for another model | Train it again for this one |
