# What she nearly said: branching a reply

Every token she writes is a choice between candidates, and on llama.cpp
Luna keeps the runner-ups wherever she wasn't sure. Branching takes one of
those runner-ups and lets the model carry on from it, so you can read the
reply she would have given if that one word had gone the other way.

<img width="610" alt="A reply in the thought viewer, token by token: the token 'no' picked at 2% is selected, 'and' at 47% beside it, and the two continuations side by side" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/thought-viewer-branch.png" />

## A real example

Asked how she was, she said the 7900 XT was purring along "no overheating
or hiccups". Nothing she'd looked at said anything about temperatures, so
where did that come from? The token view shows it: **no** was picked at
**2%**. The likely next word was **and** at 47%. Branching at **and** gave
a reply built from what self_status had actually just told her (the
context window, the model, her confidence today).

So the made-up detail wasn't something the model believed. It was a
2% roll that sampling happened to land on, and everything after it
followed from that word. That's a different problem, with a different fix
(sampling, see [How sure she is](thinking.md)), from a model that
confidently states something false.

## How to use it

1. Open the thought viewer: **Thoughts** in the Tab pane, `/thoughts`, or
   127.0.0.1:8792/thoughts/.
2. Pick a turn, and find **her reply, token by token**. Tokens are coloured
   by how sure she was: plain 90% and up, faint 60 to 90%, amber 30 to 60%,
   red under 30%.
3. **Tap a token.** The line under the reply shows what she nearly said
   there, with a **continue with ...** button for each.
4. **Pick one.** Her server carries on from that point. A few seconds later
   the two replies sit side by side: what she said from there, and where the
   other token went.

Esc lets go of a tapped token, so hovering shows tokens again.

## What it's good for

- **A made-up detail.** Find the word it started on. A low pick (a few
  percent) is sampling luck; a sure pick is the model believing it.
- **A stall instead of a tool call.** Where she wrote "*bites her lip as I
  grab my tools*" instead of calling one, look at what she nearly wrote
  there. A tool call close behind means she nearly did it, and a nudge, the
  follow-through or a few training examples can tip it. No call anywhere in
  the list means it was decided earlier, in her thinking or by her history.
- **A rut.** Branch at the start of the sentence she keeps repeating, and
  see whether the model had a way out at all.
- **Comparing models.** The same moment in the same conversation on two
  models: does the bigger one see the tool call as a real option where the
  small one doesn't?

## What it does and doesn't touch

A branch is a look, not a turn. It sends her the prompt she had for that
reply, her reply up to the token, and the runner-up in its place, with her
thinking switched off (the thinking already happened) and no tools offered,
so a tool call she would have made shows as text you can read. Nothing goes
into the conversation, her history, her memory or the examples, and nothing
is spoken.

## Limits

- **llama.cpp only.** LM Studio doesn't report the runner-ups, so there's
  nothing to branch from.
- **Only where she wasn't sure.** Runner-ups are kept for tokens picked at
  under 90%. A token she was surer of has none.
- **Her reply, not her thinking.** The server can't pick up partway through
  an open think block.
- **The newest 300 turns.** Branching needs the prompt she answered, which
  is kept beside the turn in the thought log; older turns keep their tokens
  but not their prompt. Turns from before branching was added can't be
  branched.
- **A few runner-ups each.** The model's top few alternatives at that spot,
  not every word it could have written.

## Copying herself

The thought viewer's other research tool is the self-copy flag: a reply
that repeats one of her last five, 12 words or more in a row, with how much
of the reply is copied. A small model copies its own recent replies, and
each copy makes the next likelier. It reads her words alone, so it works on
any model and any server. The examples page marks a reply that copies
herself, so it doesn't get approved and teach the habit. More in
[Her reasoning](reasoning.md).
