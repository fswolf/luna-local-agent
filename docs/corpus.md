# Training on a corpus

> **Experimental.** New in December 2026. The data preparation and the training loop
> are tested, but no full run on a real model has been done yet: start with
> `--dry-run`, then a small corpus. The step-by-step version of all this is the
> [training walkthrough](training.md).

A corpus is a pile of text you choose, and the model keeps training on it word for
word: your own code, a project's docs, a set of novels, manuals, notes, anything.
This is continued training (continued pretraining): it makes the model know the
material and write like it, rather than picking up one habit the way a
[patch](patches.md) does.

```
mkdir -p agent/dataset/corpus/my-code
cp -r ~/projects/site ~/projects/game agent/dataset/corpus/my-code/
training/train.sh corpus my-code --check
training/train.sh corpus my-code
```

## What goes in

Put files in `agent/dataset/corpus/<name>/`, in folders as deep as you like. The name
is letters, numbers, `-` and `_`.

| Kind | Files | How it's read |
|---|---|---|
| Code | `.py .js .ts .php .sh .c .cpp .rs .go .java .gd .lsl .sql .html .css .json .yaml .toml` and similar | As it is, indentation and all, with its path on the first line so the model learns which file is which |
| Prose | `.txt .md .rst .org .tex` | As it is |
| Books | `.epub` | The title, then every chapter's heading and paragraphs (needs Luna's `core/` folder beside `training/`) |

Left out on their own: binary files, files over 20 MB, folders like `.git`,
`node_modules`, `__pycache__`, `build`, `dist` and `venv`, hidden files, lock files
(`package-lock.json`, `Cargo.lock` and the like) and minified `.min.js`/`.min.css`. The same
text twice (a copied file) goes in once.

Each file is cut into sections of up to 20,000 characters, at blank lines or line
breaks, never in the middle of a line. About one section in ten is held back and never
trained on: the run scores it before and after, to show how well it learned.

`python3 -m training.export corpus <name>` does just this step and says what it found.

## Three ways to train it

`CORPUS_MODE` in `training/train.env`:

| Mode | What you get | Memory |
|---|---|---|
| `lora` (default) | An adapter in `server/llama/patches/`, loaded like a patch. Easy to turn off (`/patches corpus-<name> 0`) | A 9B in 4 bits fits a 20 GB card |
| `merge` | The adapter merged into the model: a new model file of its own, no adapter | The same as `lora` to train. The merge then runs on the CPU from `BASE`'s full-size weights (not the 4-bit copy training used, which would bake its rounding in): about 2 bytes a parameter of memory, 18 GB for a 9B, swap counts |
| `full` | Every weight trained, no adapter. Learns the most, changes the model the most | About 16 bytes a parameter: around 150 GB for a 9B. Rented GPUs, or a small model |

**Which one?** Start with `lora`. A 2024 study ("LoRA Learns Less and Forgets Less",
Biderman et al.) trained code and maths both ways: an adapter took in less new
material than full training, even at a high rank, and also damaged the model's
other abilities less. So an adapter is the safer way to add knowledge to a model
that already works, and full training is for a large new field you want the model to
really know, when you can rent the hardware. `merge` gives you `lora`'s result as a
plain model file, for when the corpus should always be part of the model.

A merged or fully trained model is a different model: patches made for the old one
won't load with it (`start.sh` says so). Train them again on it: the run's
`merged/` folder is the `BASE`, and its GGUF's name the `FOR_MODEL`.

## Settings

In `training/train.env`, beside the patch settings. A corpus uses its own, not
`RANK`, `EPOCHS`, `LR` and `MAX_LEN`.

| Setting | Default | What it does |
|---|---|---|
| `CORPUS_MODE` | `lora` | `lora`, `merge` or `full`, above |
| `CORPUS_RANK` | 128 | How big the adapter is. A patch is 16; taking in knowledge needs room: 128 to 256 |
| `CORPUS_EPOCHS` | 1 | Passes over the text. 1 is usual; 2 for a small corpus |
| `CORPUS_LR` | 5e-5 | Learning rate, lower than a patch's: it's learning a lot at once. For `full`, lower again: 1e-5 |
| `CORPUS_BLOCK` | 4096 | Tokens a training block. Lower it if memory runs out |
| `CORPUS_EMBED` | 0 | 1: train the embedding and output layers too, at a tenth of the learning rate. Helps with words, symbols or a language the model rarely saw. More memory |
| `CORPUS_OUTTYPE` | `q8_0` | `merge` and `full`: the GGUF's type (`q8_0`, `f16`, `bf16`) |

`BASE`, `FOR_MODEL`, `LOAD_4BIT`, `ENGINE` and the rest are shared with patches
([Patches: settings](patches.md#settings)).

## Did it learn?

The run prints, and keeps in the run's `luna-patch.json`:

```
held-back text before: loss 2.31, perplexity 10.07
held-back text after: loss 1.62, perplexity 5.05 (lower is the material learned)
```

Perplexity is how surprised the model is by text it never trained on from the same
corpus: lower after than before means it learned the material, not just the pieces it
saw. Then check nothing else broke: run the [eval set](eval.md) with and without it
(`/patches corpus-<name> 0` turns an adapter off for the comparison).

## What it can't do

- **It's familiarity, not a database.** A model trained on a manual writes like the
  manual and knows its shape, but it can still get a detail wrong. For exact facts the
  [knowledge folder](knowledge.md) is the tool: the model looks it up from the real text.
- **Text in, text out.** Pictures, PDFs and audio aren't read; convert them to text
  first.
- **Your text, your rights.** `agent/dataset/` never goes into git. Train on what you
  own or what's free to use, and only share an adapter or model made from text you can
  share.
