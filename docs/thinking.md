# Confidence and second looks

Every reply comes with a measure of its token probabilities, and a shaky
reply can get a quiet second try before it's spoken. This page is the
practical side: what the percentage means, what moves it, and how to set
second looks for your model. [Reasoning](reasoning.md) has the full
mechanics and every setting.

## How certain a reply is

On llama-server, every token the model writes comes with the probability the
model gave it. Put together, that's the percentage beside each reply in the
thought viewer (127.0.0.1:8792/thoughts/). It's measured, not the model's own
account.

- **Every model has its own normal, and its sampling settings move it.** The
  same Qwen3.5 9B has had a median of 66% and of 42% on everyday replies,
  depending on them ([below](#what-moves-it)). Banter can be worded many ways, so
  it scores lower than facts, and bigger models sit higher. A number only means
  something next to that model's usual numbers, on the settings it runs now.
- **Sure isn't the same as good.** Replies that were thrown away with ↻
  scored about the same as the tries that replaced them (41% and 42%, 45%
  and 43% on a Qwen3.5 9B). The number says the model was choosing between many
  words, not whether the reply landed.
- **It matters most on facts.** A run of coin-flip tokens on a number, a
  name or a date is a guess. That's what the review, the hedge line and the
  vote look for.
- **The viewer reads each % against that model's usual.** It works out
  each model's normal from its last 300 replies: amber is its bottom 15%
  ("low for this model"), green its top 15%. Click the turn count at the top
  for the usual range of the model you're looking at and the `rethink_below`
  that fits it.
- **The red "low confidence" tag** is a run of three or more coin-flip
  tokens on a number or a name: a guess at a fact. A run on wording isn't
  flagged: that's word choice. Nor is a name or number already in
  the conversation: it's being repeated, not guessed.

## What moves it

| Setting | What it does | On the percentage |
|---|---|---|
| Model size, quant | A bigger or less squeezed model gives its picks higher probability | Higher |
| `temperature` | How often less likely words are picked | Higher temperature, lower certainty |
| `top_p`, `top_k` | How many candidate words are picked from | Fewer, steadier |
| `presence_penalty` | Pushes generation off words already used, against repeating | Strong values push it to unlikely words: lower certainty, odder replies |
| The subject | Banter has many right answers, a port number one | Banter scores lower, and that's fine |

The same Qwen3.5 9B went from a median of 66% to 42% over a week with no
change of model, after its sampling moved to `temperature 1.0` and
`presence_penalty 1.5`. The replies felt more hit and miss the same week.
Bringing them down to 0.75 and 1.2 brought it back up. If a model seems
unsure of everything, check its sampling before anything else.
Sampling is per model (`generation.sampling`, the table on the settings
page). Change one value at a time, use it for a day, and compare the
percentages.

## Thinking twice

Every turn thinks on a modest budget (`adaptive.first_budget`). A reply is
shaky when it is:

- **less sure than `adaptive.rethink_below`**, whatever it's about, or
- **above that, but with a coin-flip run on a number or a name.**

A shaky reply gets a second look, silently, before anything is said.
`adaptive.mode` picks how:

| Mode | What it does | Good for |
|---|---|---|
| `vote` (default) | Asks `votes` (2) more times at the normal budget. The majority wins, but only when the facts in the answers differ. Only asked when a number or a name is shaky | Catching a wrong fact |
| `rethink` | Asks once more with `deep_budget`. The new reply takes over if it's different and surer | Making an everyday reply better |
| `auto` | The vote when a number or a name is shaky, rethink for everything else | Both |

A rethink replaces the reply only if the new one is different, at least
`min_gain` surer than the first, at least `rethink_below` sure, and not
guessing at a number or a name of its own. Otherwise the first stands. The
thought log keeps both, marked **second look**.

Speech waits until the reply is settled (`adaptive.hold_speech`), so you
only hear the one that's kept. On a shaky reply that's a few seconds of quiet,
longer with `deep_budget: -1` (unlimited), so give it a limit.

## Setting it for your model

1. Use it for a day. The turn count at the top of the thought viewer then opens the usual
   range on that model and the `rethink_below` that fits it (its bottom
   15%).
2. Set `rethink_below` to that, then move it by feel. 0.48 is what I run on a Qwen3.5 9B at
   `temperature 0.75` and `presence_penalty 1.2`, with ↻ and the thumbs for anything it
   lets through. Set above the model's usual, it thinks twice on nearly every reply, and
   almost no second try is sure enough to replace the first.
3. Use `auto`, and a thinking limit for the second try.

```json
"adaptive": {
    "enabled": true,
    "mode": "auto",
    "rethink_below": 0.48,
    "deep_budget": 2048
}
```

Second looks need token probabilities: llama-server, the way Luna runs it.
LM Studio doesn't report them, so there are no percentages and no second
looks there.

## Trying again yourself

↻ under the latest reply on the chat page, or `/retry`, throws that reply
away and has the model answer your message again ([Controls](controls.md)). A
second try at a reply that missed usually lands better, and whether it fit
the moment is the one thing you can judge that the model can't.

Thumbs down on the bad one, ↻, thumbs up on the new one, and the two are
kept together as one example for a habit patch: the bad reply, then the
good one in its place ([Patches](patches.md)). Click a lit thumb again, or
`/unrate`, to take it back.

## A day per model

None of this carries over from one model family to the next. A new family
means a day of setting it up again, in this order:

1. **Context:** how much fits, and so which tools ([Fitting it to your model](tuning.md)).
2. **Sampling:** from the model card, one change at a time.
3. **`rethink_below`:** from a day of the model's own percentages on those settings.

Sampling goes before the bar because it moves the percentages: set the bar
first, and the next sampling change throws it off.
