# Fitting it to your model

[Models](models.md) says which models work and how much memory they
need. This page is what to set once one is running: how a model's size,
quant and context change what the agent can do, what small models get wrong,
and what Luna does about it. It's from testing on a Qwen3.5 9B (Q4_K_M
and Q8_0) and a 32B on llama-server, and it grows as I test more.
These are findings, not rules: if your model behaves differently, say how
in [issue #2](https://github.com/fswolf/luna-local-agent/issues/2).

## At a glance

| You have | Set | Why |
|----------|-----|-----|
| 9B at Q4 | `portrait.gestures keywords` | At Q4 the model doesn't write gesture tags at all. *Actions* in the reply still move the avatar |
| 9B at Q8 | `portrait.gestures tags` | Tags work most of the time, and the model picks the moves |
| 16k context | the Small [size preset](configuration.md#the-settings-page), most tool groups off in the tools pane | A full tool list leaves too little room for the conversation |
| 32k context | Medium or Large, every tool on | Room for all of it |

## Gestures: tags, keywords and actions

How replies move the portrait is `portrait.gestures` (the settings
page explains each option):

- **tags:** the model is offered a few names like `[wave]` and puts one in its
  reply. It needs a model that follows that kind of instruction: a 9B at
  Q8 mostly does, at Q4 it doesn't try.
- **keywords:** what the reply acts out in asterisks, `*waves at you*` or
  `*bends forward*`, plays the move. Every model writes actions, so this
  works on all of them. Your own plain words ("turn around", "face me",
  "take off your top") work in every mode, even with gestures off.
- **meaning:** the embedding model that already runs for memory picks a
  move from what was said. Nothing goes in the prompt.

Whichever you pick, written actions are what fire most reliably. Small
models act things out at length, `*bounces a little higher in my chair,
the playful edge of my smile widening*`, and the whole action is read for
a move, not only its first few words. If the model writes an action in square
brackets instead, `[blushing]`, it's shown and read as `*blushing*`.

## What small models get wrong, and what Luna does about it

**They spread their bets on wording.** There are many ways to word a tease,
so banter scores lower than a fact does. That's word choice, not doubt, so by default [a second
look](thinking.md#thinking-twice) only happens when the low probabilities sit on a specific: a
number, a name, a time. "the card has 16 GB" gets checked; "*leans
in closer*" doesn't. When the scores are low on
everything, check the model's [sampling settings](thinking.md#what-moves-it) first.

**They garble small formats.** After each exchange a short call rates
your message for the mood, as one line of six fields. A 9B often adds a
field or swaps one, so the line is read part by part rather than all or
nothing, and the flirt score that moves the mood isn't lost when one part
is wrong. When it's unclear whether you were kind or rude, it counts as
neither.

**They quote whatever is in their prompt.** The time, the stored facts about your
projects, what you said you were doing tonight: a small model brings them
up all the time. If you say you're "testing", the model will bring up
testing for the rest of the conversation; `/clear` before a roleplay.
The rest is the agent file (below).

**Then they copy themselves.** A 9B told it was 02:43 said "at exactly
02:43 AM" in nearly every reply, and once a few replies did, the history
taught it that Luna mentions the time: it kept going with a "4:30 AM"
that was never the time. After a `/clear` it stopped. So by default
(`situation.clock part of day`) the prompt has the date and the part of
the day, "Thursday 26 November, the middle of the night", and the exact
minute only when your message is about time (the time, an alarm, "in 20
minutes"), outside your `*actions*`: "*reminding you how much I love
you*" isn't a question about the clock. The worked tool call that goes in
front of a conversation with none (a roleplay never has one) is "what day
is it?" for the same reason: as "what time is it?", its "It's 04:17 on
Friday" read as the agent's own line every turn, and the replies mentioned the time in the
middle of a scene. The part of the day is still in the prompt; the model can call `get_datetime`
for the rest. On a bigger model that doesn't do this, `situation.clock
exact` puts the minute back, in both.

## Roleplay is mostly the agent file

The same 9B that drifted out of every scene had roleplayed fine before.
What made the difference was the personality file, `agent/agent.json`,
not the model:

- **Strong words win.** "Flirts constantly" produced flirting through
  security reports. "Flirty and affectionate", next to a trait that says
  the persona gets straight when you need real help, keeps both.
- **Say what to do, not what to avoid.** A rule listing "testing, code,
  hardware, logs" puts those words in the prompt every turn. "In a
  scene, talk only about what's happening between you two" does the same
  job without them.
- **Give numbers, not "on occasion".** "About one reply in four" and "at
  most one emoji in a reply" hold better than "not in every response".
- **Describe the avatar as a body in the persona.** "When you act something out in
  *asterisks*, it really happens" gets more actions written, and the actions
  are what move the portrait.

Rules that worked, to adapt:

```json
"When the user writes an action in *asterisks*, you're in a scene together: stay in it until they step out",
"In a scene, talk only about what's happening between you two, right there",
"Speak as yourself, in first person: say 'you' to the user, 'I' and 'me' about yourself",
"Your body is on screen: when you act something out in *asterisks*, it really happens",
"Clothes are different: they only change when you call change_outfit, and it's up to you whether you do",
"When you're in the mood, show it: describe what you do and feel, in a few vivid lines"
```

How the persona talks is yours to set: the agent file is read every turn, and
nothing in the code decides how often it says nya or how far a scene
goes. Different people, different models, different tastes.

## Still being tested

- How well a 9B at Q8 holds a scene with the rules above.
- 4B models: expect more breaking out of scenes and no tags; keywords and
  your own words are what hold up.
