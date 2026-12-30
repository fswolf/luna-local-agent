# Models

**Luna isn't tied to one model.** The Qwen3.5 models the installer offers
are what I run and test Luna on, not a requirement. Any model should work
if it:

- does **tool calling** (function calling), and
- runs on **llama.cpp** (`llama-server`) or **LM Studio**.

Luna talks to the model server through the usual OpenAI-style chat API,
so you can swap the model behind it. Most GGUF models on Hugging Face
with a tool-calling chat template should do.

This page is honest about what's been tested and what hasn't. I'm one
person with one graphics card, so a lot here is "should work" rather
than "works". Tried Luna on something else? Please say how it went in
[issue #2](https://github.com/fswolf/luna-local-agent/issues/2) and it'll
go in the table below.

Once a model is running, [Fitting it to your model](tuning.md) says what
to set for its quant and context, and what small models get wrong.

## What's been tested

| Model | Quants | Tool calling | Notes |
|---|---|---|---|
| Qwen3.5 9B (and finetunes of it) | Q4_K_M, Q6_K, Q8_0 | Yes | Used most, every day |
| Qwen3.5 27B | Q4_K_M, Q6_K | Yes | Offered by the installer for 22 GB and up; little testing so far |
| Qwen3.5 4B | Q4_K_M, Q6_K | Yes | For small cards or CPU only; little testing so far, and smaller models tend to miss more tool calls |
| huihui-ai abliterated Qwen3.5 (uncensored) | Same as above | Yes | The installer's default; refusals removed, nothing retrained |

**Untested:** Mistral, Llama 3.x, Gemma, Phi and the rest. Nothing in
Luna's main chat code is Qwen-only, so any of them with good tool
calling should work, but I can't promise it until someone tries.

## How much graphics memory

This is what the installer picks for you (Qwen3.5). It leaves room for
the context and, where it says "sees", the vision files:

| Graphics memory | Model the installer picks | Download |
|---|---|---|
| 32 GB and up | Qwen3.5 27B, Q6_K, sees | ~24 GB |
| 22-31 GB | Qwen3.5 27B, Q4_K_M, sees | ~18 GB |
| 14-21 GB | Qwen3.5 9B, Q8_0, sees | ~10 GB |
| 11-13 GB | Qwen3.5 9B, Q6_K, sees | ~8 GB |
| 8-10 GB | Qwen3.5 9B, Q4_K_M | ~6 GB |
| 6-7 GB | Qwen3.5 4B, Q6_K, sees | ~4 GB |
| less, or none | Qwen3.5 4B, Q4_K_M (runs on the CPU) | ~3 GB |

Apple Silicon counts about two thirds of its shared memory. For another
model, a rough rule: the GGUF file's size, plus 2 to 4 GB for 16k of
context, plus the vision file if it has one.
The embedding model and reranker want about 1.5 GB more beside it;
[What it runs on](parts.md) says how to move them to the CPU, and
[how it scales](parts.md#how-it-scales) with a bigger model or a server.

## Quantization

- **Q4_K_M** works and is the smallest that's usable.
- **Q6_K and Q8_0** call tools more steadily, at least on the 9B. If a reply
  says "done!" without actually doing it, or picks the wrong tool, try a
  bigger quant before giving up on the model.
- Below Q4, tool calling falls apart quickly. Not recommended.

## Context

- The installer sets **16k** on most models and **8k** on the smallest
  ones (`CTX` in `server/llama/server.env` for llama.cpp, or the context length
  slider in LM Studio).
- **16k is the practical minimum** for everyday use. The system prompt,
  memory and tool list take a good share of it before you say anything.
- Tools that bring back a lot of text (web pages, forums, MCP servers)
  fill it fast. In the [tools pane](tools.md) you can switch off tools and
  whole MCP servers you aren't using, and each MCP server can have a cap
  on how much it may return (`max_result`, see [Tool calling](tools.md)).
- More context costs memory. If you have room to spare, 24k or 32k helps.
- **Short on graphics memory?** On llama.cpp the context itself can be
  stored at 8 bits instead of 16 (`-ctk q8_0 -ctv q8_0`), about half the
  memory for next to no change in the replies. See
  [Short on memory?](install.md#short-on-memory).

## Using a different model

**LM Studio:** download the model, load it, start the Local Server. Luna
uses whatever is loaded. With several loaded, set `llm.model` in
`config.json` to the one you want.

**llama.cpp:** put the GGUF's full path in `MODEL=` in
`server/llama/server.local.env` (your own overrides, read after
`server/llama/server.env`). Vision is off by default (`MMPROJ=off`); if the
model takes images and you want vision, put its mmproj file in `MMPROJ=`,
or leave it empty and it's looked for next to the model.
An omni model's mmproj (Qwen3-Omni, Qwen2.5-Omni, Gemma 4 E2B/E4B) gives
the model audio input too, for `stt.send_audio` ([Controls](controls.md#hearing-how-you-said-it-optional)).

**Then check tool calling:** type `/tooltest`. It sends a set of plain
requests ("remind me in 5 minutes...", "what time is it?") two ways each
and reports which tools the model actually called. It takes about twenty
seconds and doesn't touch your conversation. It's the quickest way to
see whether a new model is any good for Luna.

## Sampling settings

How a model picks its next word (temperature, top_k, the repetition
penalties) is the model server's job: your llama-server flags, or LM
Studio's preset for that model. Luna sends none of its own by default.

Each model's card recommends its own values, and they differ from model
to model, so if you want Luna to send them, add them per model, matched by
part of its name:

```json
"generation": {
    "sampling": {
        "<part of the model's name>": { "temperature": 0.7, "top_k": 20, "presence_penalty": 1.0 }
    }
}
```

- A model whose name contains an entry's name (any case) gets that entry;
  if several match, the longest name wins.
- The example config comes with one entry, `qwen3.5`: Qwen's own
  recommended values (thinking mode, from its model card). It only applies
  to a Qwen3.5 model; any other model is untouched.
- **A model with no entry gets nothing sent**, and its server decides.
- What an entry can set: `temperature`, `top_p`, `top_k`, `min_p`,
  `presence_penalty`, `frequency_penalty`, `repeat_penalty`,
  `repeat_last_n`, and llama.cpp's DRY settings (`dry_multiplier`,
  `dry_base`, `dry_allowed_length`, `dry_penalty_last_n`). Anything else,
  or a value out of range, is left out.
- Sent with each reply and each touch reaction, so for those they
  win over the server's own settings.
- **On the settings page** (Replies, under All): a table with a row per
  model and the five common settings, plus a "more" box for the rest
  (`repeat_penalty=1.1, dry_multiplier=0.8`). It shows which model is
  loaded and which row it uses, checks the values when you save, and they're
  used from the next reply, no restart.

### What each setting does

A model writes one word at a time. (Really it's tokens, which are words or
pieces of words.) Before each one, it has a big bag of words it could say
next, and every word has a score for how well it fits. These settings decide
how one gets picked out of the bag.

**`presence_penalty`: "you just said that!"** A word that was just used loses
some points, so the model tries a different one instead of saying the same
thing over and over.
- 0 is off: it can repeat itself all it likes.
- Too high, and it runs out of good words and picks odd ones.

**`top_k`: "only the best few."** At 20, the 20 best words stay and the rest
of the bag is thrown away.

**`top_p`: "no silly ones."** Of the words that are left, it keeps the good
ones and drops the few at the bottom that hardly fit. If one word is clearly
right, almost everything else goes. 1.0 is off.

**`min_p`: another way to drop bad words.** It drops any word that scores far
below the best one. 0 is off.

**`temperature`: how wild it gets.**
- Low: it nearly always picks the best word. Safe, but a bit boring.
- High: it grabs the odd ones more often. More fun, but it can get goofy.
- 1.0 leaves the scores as they are. Below that is calmer, above it is wilder.

What I run on a Qwen3.5 9B, next to what llama.cpp uses when nothing is set:

| Setting | Mine | llama.cpp default | So mine is |
|---|---|---|---|
| `temperature` | 0.75 | 0.8 | A touch calmer |
| `top_k` | 20 | 40 | Pickier: half as many words |
| `top_p` | 0.95 | 0.95 | The same |
| `min_p` | 0.0 | 0.05 | Off |
| `presence_penalty` | 1.2 | 0.0 | Much firmer on repeats: the default is off |

In plain words, mine says: don't repeat yourself, only look at the good words,
and don't get too wild.

**The penalty has a short memory.** llama.cpp only looks back over the last 64
tokens, roughly 45 words, unless `repeat_last_n` says otherwise. So it helps
when a model gets stuck saying the same thing in a loop. It does nothing about
a line repeated from ten messages ago, because that's too far back for it to
see.

These settings also change how sure the model is of its replies: see
[What moves it](thinking.md#what-moves-it).

## Model quirks

- **Chat template:** the model's GGUF needs a chat template that handles
  about tools. Both llama.cpp (Luna starts it with `--jinja`) and LM Studio
  read the template from the GGUF, so most models need nothing extra.
  A model whose GGUF ships without a working tool template will mostly
  just chat and never call a tool; `/tooltest` shows that straight away.
- **Stop tokens:** none needed for Qwen3.5. Untested on others.
- **Thinking models:** fine. The reasoning is kept out of what's spoken
  out loud, whether the server sends it separately or inside
  `<think>` tags.
- **Tool calls written as text:** some models (Qwen among them) sometimes
  write a tool call into their reply (`<tool_call>` or `<function=...>`)
  instead of making a real call. Luna spots that, runs it anyway, and
  never says the markup out loud.
- **The research extras** (concept injection in [Reasoning](reasoning.md))
  are experiments built around Qwen3.5 and llama.cpp. They're optional;
  nothing else depends on them.

## Uncensored or standard

The installer downloads the **uncensored** Qwen3.5 by default:
huihui-ai's abliterated versions (refusals taken out, nothing else
retrained), quantised by mradermacher, vision included. Standard is
Qwen's own release, which turns down some requests. `--standard` picks
it without asking. You can always switch later by loading the other one.

## Help fill this in

The more people report, the better this page gets. If you try a model,
note in [issue #2](https://github.com/fswolf/luna-local-agent/issues/2):

- the model and quant (e.g. "Mistral Small 3.2 24B, Q4_K_M"),
- llama.cpp or LM Studio, and your graphics memory,
- what `/tooltest` said,
- anything odd (template, stop tokens, context).
