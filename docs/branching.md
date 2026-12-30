# Alternative replies: branching a reply

Every token the model writes is a choice between candidates, and on llama.cpp
Luna keeps the runner-ups (up to 20) wherever the pick was under 90%. Branching takes one of
those runner-ups and lets the model carry on from it, so you can read the
reply the model would have given if that one word had gone the other way.

<img width="610" alt="A reply in the thought viewer, token by token: the token 'no' picked at 2% is selected, 'and' at 47% beside it, and the two continuations side by side" src="https://raw.githubusercontent.com/fswolf/luna-local-agent/main/assets/thought-viewer-branch.png" />

## A real example

Asked how it was doing, the agent said the 7900 XT was purring along "no overheating
or hiccups". No tool result that turn said anything about temperatures, so
where did that come from? The token view shows it: **no** was picked at
**2%**. The likely next word was **and** at 47%. Branching at **and** gave
a reply built from what self_status had actually just returned (the
context window, the model, the day's average confidence).

So the made-up detail wasn't something the model believed. It was a
2% roll that sampling happened to land on, and everything after it
followed from that word. That's a different problem, with a different fix
(sampling, see [Confidence](thinking.md)), from a model that
confidently states something false.

## How to use it

1. Open the thought viewer: **Thoughts** in the Tab pane, `/thoughts`, or
   127.0.0.1:8792/thoughts/.
2. Pick a turn, and open **Reply confidence** under the reply: the reply again,
   token by token. Tokens are coloured by probability: plain 90% and up, faint 60 to 90%, amber 30 to 60%,
   red under 30%.
3. **Hover a coloured token** to see what the model nearly wrote there. **Click it**
   to choose: the words leading up to it, then the candidates at that spot, the
   likeliest first, each with its probability as a bar. The one it wrote is
   marked **said**. The first six show; **more** shows the rest. Below them, how
   open the choice was: how many words made up 90% of the odds.
4. **Pick another one.** The model server carries on from that point. A few seconds
   later the original from there and where the other token went sit side by side.

Pick a second and a third and they line up beside the first two, so you can compare
several ways the same reply could have gone. Pick the same one again for another try at it.
A place further along in the reply gets a row of its own, and **close** puts a row away.

Esc lets go of a clicked token, so hovering shows tokens again.

## What it's good for

- **A made-up detail.** Find the word it started on. A low pick (a few
  percent) is sampling luck; a sure pick is the model believing it.
- **A stall instead of a tool call.** Where the reply says "*bites her lip as I
  grab my tools*" instead of calling one, look at the runner-ups
  there. A tool call close behind means it nearly happened, and a nudge, the
  follow-through or a few training examples can tip it. No call anywhere in
  the list means it was decided earlier, in the reasoning or by the conversation history.
- **A rut.** Branch at the start of the sentence that keeps repeating, and
  see whether the model had a way out at all.
- **Comparing models.** The same moment in the same conversation on two
  models: does the bigger one see the tool call as a real option where the
  small one doesn't?

## What it does and doesn't touch

A branch is a look, not a turn. It sends the model the prompt it had for that
reply, the reply up to the token, and the runner-up in its place, with
thinking switched off (the thinking already happened) and no tools offered,
so a tool call the model would have made shows as text you can read. Nothing goes
into the conversation, the history, the memory store or the examples, and nothing
is spoken.

## Limits

- **llama.cpp only.** LM Studio doesn't report the runner-ups, so there's
  nothing to branch from.
- **Only where the pick was uncertain.** Runner-ups are kept for tokens picked at
  under 90%. A token picked at 90% or more has none.
- **The reply, not the reasoning.** The server can't pick up partway through
  an open think block.
- **The newest 300 turns.** Branching needs the prompt the model answered, which
  is kept beside the turn in the thought log; older turns keep their tokens
  but not their prompt. Turns from before branching was added can't be
  branched.
- **Up to 20 runner-ups each,** any with more than a 0.1% chance, not every word
  it could have written. Turns from before 2026-12-29 have only the top two.

## Self-copying

The thought viewer's other research tool is the self-copy flag: a reply
that repeats one of the last five replies, 12 words or more in a row, with how much
of the reply is copied. A small model copies its own recent replies, and
each copy makes the next likelier. It reads the reply text alone, so it works on
any model and any server. The examples page marks a self-copying reply,
so it doesn't get approved and train the habit. More in
[Reasoning](reasoning.md).
