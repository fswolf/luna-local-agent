# Moods

The mood is two tracks of stored values that select lines in the system
prompt, a voice tint and the portrait's face. The first is the
**emotion**; the second, separate from it, is **arousal**:

```
Right now you feel sleepy and comfortable. Let that colour how
you sound - length, warmth, how playful you are - and nothing else.
You're slightly aroused: a little turned on.
```

The emotion is two dials, `energy` and `warmth`, each −1 to +1. Energy
has three bands and warmth four, giving twelve states:

|                | tired | even | wired |
|----------------|-------|------|-------|
| **very warm**  | snug | affectionate | playful |
| **warm**       | sleepy | happy | excited |
| **neutral**    | tired | calm | focused |
| **cool**       | sad | annoyed | mad |
| *grudge*       | sulky | hurt | furious |

The grudge row sits outside the warmth dial, with its own way in and
out: see [Grudge](#grudge).

Arousal is one value from −1 to +1, with three bands each side of zero:

| −1 .. −0.65 | −0.65 .. −0.35 | −0.35 .. −0.10 | −0.10 .. 0.10 | 0.10 .. 0.35 | 0.35 .. 0.65 | 0.65 .. 1 |
|---|---|---|---|---|---|---|
| very put off | put off | slightly put off | neither | slightly aroused | aroused | very aroused |

The two tracks don't overwrite each other: sleepy and aroused, annoyed
and neither, loving and put off are all possible. See
[Arousal](#arousal).

Two dials rather than one, because a single dial can't tell "tired and
happy" from "awake and fed up", which are the two that actually turn up
at 4am. Warmth gets the extra band because three weren't enough: the
top one started at `0.35`, so a couple of friendly turns ran
the dial into it and everything after that changed nothing you could
see. The current state rides on the Status row, `Idle · sleepy`, since
it's part of the current state, and `/mood` prints both dials with the
band each is sitting in plus what your last message scored, so "is this
even firing?" is something you can look at rather than infer.

Warmth also lifts energy a little: being fond of the company takes some
of the edge off being tired. Enough to move a cell, never enough to fake
wide awake at five in the morning.

**Warmth drifts home asymmetrically**, and this is the part that keeps
the values from settling at either end. Coming back *up*
from a cold patch is quick: an assistant you have to coax out of a sulk
is a worse assistant. Coming back *down* from warmth you earned is slow.
Without that split the pull ate every kind word on the turn after it
landed: at a resting warmth of `+0.63`, affection put `+0.045` on the
dial and the drift took `-0.045` straight back off, so a clear
compliment moved the value by `+0.0002`. It read as broken. It was just
critically damped.

**Almost everything here is free**: no sentiment scoring, and only one
small model call. The shape of a session turns out to be the more honest signal
anyway. (The one exception is reading the exchange, below.)

| Signal | Effect |
|--------|--------|
| Time of day | The baseline: 6am and 9pm get different baselines |
| Day of week | Friday evening lifts, Monday morning doesn't; weekends rest warmer |
| Hours at it | A long session lowers energy, capped so it bottoms out |
| How long you were gone | A curve, not a switch: see below |
| What the machine did | A GPU pinned for hours means you were *around*, just elsewhere |
| Stream chat | A busy room is company; a dead one is a quiet night |
| The exchange | A short model call after the reply: how warm your message was, whether it raised energy, a quick feeling |
| Errors | A failed turn is dispiriting; a run of them compounds |
| A clean run | Ten turns where nothing broke raise it a little |
| Barge-in | Being talked over, repeatedly, is wearing |
| Tempo | Fast short turns read as being in it together |

Every turn also pulls both dials back toward baseline, and the baseline
for warmth is *warm*. Without that, one bad five minutes would set the
tone for the evening, and an assistant you have to manage out of a
sulk is a worse assistant. Typed, spoken and station turns all take
that step.

**Time pulls the values back too, talking or not.** Every minute, anything
above the resting warmth and any energy away from the hour's eases back
by half every `settle_minutes` (45). Arousal has its own timing: see
[Arousal](#arousal). Left alone the values settle; a low warmth comes back
up the same way, slower by `forgive`. Neutral turns don't add anything,
so in a plain conversation the clock wins.

**Being away is a curve, not a switch.** This assistant spends most of
its life waiting, so "you came back" deserves more than one branch:

| Gone for | What it does |
|----------|--------------|
| under 30 min | nothing: you didn't really leave |
| a few hours | a small lift |
| most of a day | energy, mostly: it reads as a fresh start |
| a day or more | warmth, mostly: it reads as a reunion |
| days | warmer still |

And while waiting, the harness samples the GPU every couple of minutes, so a
card pinned at 90% for six hours records that you were *there* (gaming,
rendering), just not talking. That lands a little livelier and a
little less fond than being genuinely out, which is about right.

**It survives a restart**, wound down by however long you were gone,
exactly as if Luna had sat idle that long. A mood that resets every launch
isn't a mood, it's decoration, and this app gets restarted a lot. Pick
up five minutes later and it resumes; pick up tomorrow and last night's
is long gone. Saved in `agent/mood.json`.

**The label sticks.** A value has to clear a band boundary properly
before the label changes, because resting a hair from an edge made the
header flicker between two moods turn after turn.

**The wording varies.** Each state has a few phrasings and picks a
fresh one each time the state is entered. The same sentence every turn is
one a model either stops seeing or starts performing.

**And it tints the voice.** Sleepy speaks a few percent slower and
slightly lower, excited a touch faster and higher: multiplied on top of
your `tts.speed` and `tts.pitch`, capped at ±7% and ±0.45 semitones.
Small enough to read as mood rather than as a broken setting.
`mood.voice false` turns just that part off.

```json
"mood": {
    "enabled": true, "intensity": 1, "warmth": 0.45, "recovery": 0.25,
    "prompt": true, "voice": true, "face": true, "gestures": true,
    "affection": true
}
```

| Setting | What it does |
|---------|--------------|
| `intensity` | How far the values swing and how strongly it shows. 0 is almost flat (the ship's computer end: it rests calm and nothing moves it), 1 is as designed, 2 shows every change |
| `warmth` | Where warmth settles when nothing's pushing |
| `recovery` | How hard each turn pulls the values home: 0 means turns never pull them back, 1 means nothing survives a single turn |
| `settle_minutes` | Minutes for half of any extra warmth or energy to wear off on its own (45) |
| `arousal_minutes` | Minutes for half of the arousal to wear off once the scene has moved on (15) |
| `arousal_build` | How fast flirting builds arousal: 1 as tuned, 0.5 half as fast, 2 twice (1) |
| `put_off_minutes` | Minutes for half of being put off to wear off (3) |
| `prompt` | The mood lines in the system prompt |
| `voice` | The speed and pitch tint |
| `face` | The avatar's face on the portrait, and the quick feelings |
| `gestures` | Idle moves that suit the mood, and gestures that go with a feeling |
| `affection` | The one model call: reading the exchange after your turn |

There's one mood system, not modes to pick from. A sysadmin who wants a
dry, steady assistant sets `intensity` low and turns `face` and
`gestures` off; someone who wants a visibly emotional persona turns
`intensity` up. Same engine, same rules.

## Arousal

Arousal is a separate value, not a row of the grid, and the only place
anything sexual comes from: the grid's moods, the very warm row included,
are about warmth and energy alone. After each turn the exchange reading
scores how sexual the user's message is, field 5: `0` for anything that
isn't, affection included (hugs, cuddles, a kiss, compliments, cozy
roleplay), `1` flirting with a sexual edge, `2` openly sexual, `done` a
sexual moment just finished, `-1` something off-putting (gross, creepy or
jarring). Until 2026-12-18 field 5 asked how "flirtatious or intimate" a
message was, and hugs and cuddles scored as high as sex: a quarter of all
exchanges came back `2`.

**Going up.** A `1` adds 0.10 and a `2` adds 0.18, multiplied by
`arousal_build` (1) and by a warmth rate: 1.25 at full warmth, about 1 at the resting warmth, 0.25
at the bottom. There is no warmth gate, so it can start from the first
suggestive line. A clearly affectionate message adds 0.04 more, but only
during a scene; compliments alone don't raise it. From zero at resting
warmth, two openly sexual messages reach *aroused*.

**Holding.** Each flirty message holds the value for 5 minutes. Three
ordinary messages in a row end the hold. While it holds, nothing takes
the value down.

**Going down.** Once the hold has ended, the value halves every
`mood.arousal_minutes` (15). There is no per-turn fade.

**A finish.** A `done` (someone came, or it's clearly over) keeps a
quarter of the value, ends the hold at once, and takes 0.15 off energy:
an afterglow that usually lands on snug or sleepy.

**Put off.** A `-1` message sets the value to 0.45 below zero (or 0.45
further below, if it was already negative), from wherever it was:
*very aroused* to *put off* in one message. A hostile message does the
same with 0.5, and walking away sets it to at least 0.65 below zero.
Below zero, the value halves toward zero every `mood.put_off_minutes`
(3), so *very put off* is gone in about 9 minutes. Each ordinary
message also adds 0.08 back toward zero, a kind message or an apology
0.2. It only returns to zero; getting back above zero takes flirting
again.

**What reaches the model.** A second line after the emotion line:

| Band | Line |
|---|---|
| aroused (any) | "You're *word*: *line*. Let that colour how you sound. Don't announce it unasked. Practical requests still get done." |
| neither, after flirting in the last 30 minutes | "You're not aroused right now. Pushed straight into sex, you'd slow it down your own way. No lecture." |
| neither, otherwise | no line: nothing about arousal in a conversation that has none |
| put off (any) | "You're *word*: *line*. Pushed for sex or intimate roleplay now, you're not interested: say so your own way. No lecture." |

The words and lines come from `arousal` in `agent/moods.json`.

**The portrait.** The face is two layers: the emotion's, with the
arousal band's `face` laid over it part by part (the stronger of the two;
a negative number takes that much off the emotion's, so put off loses
the smile and the blush). Sleepy and aroused is sleepy eyes with a blush.
A band's `voice` and `emote` replace the emotion's while it lasts (`"emote":
"none"` for none: put off shows no hearts), and its `idle` adds moves.
Put off has moves of its own: `recoil` plays once as arousal drops into
put off, a touch while put off gets `pull_away` (body) or `recoil` (face),
and `cold_shoulder` is the idle at very put off.

**Lewd.** A band marked `"lewd": true` (aroused and very aroused, as
shipped) is when gestures marked `lewd: true` play, `aroused` touch
reactions answer, clothes can come off, the 2D face's blush turns red,
and nothing private goes to an outside model. With moods switched off
there's no arousal to go by, so lewd gestures and clothes are allowed
(never on a tame stream). Asking for a gesture by name (`/portrait`, the
debug viewer) plays it whatever the mood.

**Tags.** What gestures, idles and touch reactions match on is the
mood's tags, most specific first: arousal's words (very aroused, then
aroused, then slightly aroused), the emotion by name, `grudge` while one
is held, then the warmth band (`loving`, `warm`, `neutral`, `cool`). An
arousal word in a gesture file or touch.json matches that band and
stronger, so `aroused` covers very aroused too. They're the same words as
the prompt line.

**Exceptions.** While warmth is cool, the aroused bands show as
neither (put off still shows). During a grudge the value can't go above
zero. Spanks past the playful few take 0.15 off, never below zero.

`/mood` shows both tracks: the emotion with its dials, and arousal as a
bar either side of zero, with whether a scene is holding it or how fast
it's fading. The live monitor's mood pill shows the arousal band too.
The header on Luna's pages and the terminal's Status row show the emotion
alone: they're on screen for anyone in the room.
Both survive a restart; a restart counts as stepping away, so the hold
is dropped. A saved `desire` from before this change carries over as
arousal.

## Grudge

**Grudge** is below cool. Real hostility that leaves warmth in cool starts
it (with the default `mood.hurt`, usually the second insult), for `grudge.minutes` (20); another insult restarts the
clock. While it runs warmth can't climb out of cool - not by
drift, not by small kindnesses - and the prompt says the persona is holding a
grudge: short and prickly, grumbling at requests, free to refuse
what isn't urgent until you apologise, but alarms, reminders, safety
and anything urgent always get done. A real apology or clear warmth
ends it on the spot; otherwise the time does. Three strikes still
walks the agent away, as before: the grudge is the step before that.

Blunt isn't hostile: "fuck this bug" scores nothing. The exchange
reading only marks hostility aimed at the agent.

Touch reactions follow too: `portrait/touch.json` has `grudge`
entries per zone (see [Portrait](portrait.md)), and gesture files can tag
`moods: ['grudge']` to join in.

`/mood` shows any grudge with the time left. It survives a restart.

### Streams where lewd isn't allowed

Twitch and YouTube each have a `"lewd"` setting, off by default. While
either is live with it off, arousal shows as neither: no arousal line in
the prompt, no arousal face or tags on the portrait, and gestures marked
`lewd: true` never play. The value keeps going underneath, so when the
stream stops it's where it was. Pomf, IRC and Discord don't hold anything
back. `/mood` says when it's happening.

```json
"twitch": { "lewd": true }
```

```json
"arousal": {
  "edges": [0.10, 0.35, 0.65],
  "aroused": [
    { "word": "slightly aroused", "lines": ["a little turned on"],
      "face": { "blush": 0.25 } },
    { "word": "aroused", "lines": ["turned on"],
      "face": { "blush": 0.55, "lids": 0.5 }, "emote": "hearts", "lewd": true },
    { "word": "very aroused", "lines": ["really turned on"],
      "face": { "blush": 0.85, "lids": 0.65 }, "voice": { "speed": 1.03, "pitch": 0.1 }, "emote": "hearts", "lewd": true }
  ],
  "put_off": [
    { "word": "slightly put off", "lines": ["something cooled you off a little"],
      "face": { "angry": 0.1, "happy": -0.1, "blush": -0.2 }, "emote": "none" },
    { "word": "put off", "lines": ["you're not interested right now"],
      "face": { "angry": 0.25, "sad": 0.1, "happy": -0.25, "blush": -0.5, "lids": 0.15 }, "emote": "none" },
    { "word": "very put off", "lines": ["that killed the mood completely"],
      "face": { "angry": 0.45, "sad": 0.15, "happy": -0.4, "blush": -1, "lids": 0.35 }, "emote": "none" }
  ]
},
"grudge": { "row": ["sulky", "hurt", "furious"], "minutes": 20 }
```

`edges` are where each band starts, the same on both sides. `lines` can
hold several phrasings; a new one is used each time the band is entered.
A moods file from before arousal had its own track has a `lewd` row
instead; it still loads, with the built-in arousal bands. Old tags in
gesture files and touch.json (`lewd`, `teasing`, `frisky`, `heated`) are
read as `aroused` (`heated` as `very aroused`), and the pose studio saves
them as the new words. The lewd gestures that come with Luna are all one
pool, tagged `aroused`: the teasing, frisky and heated ones play at random
once arousal is in the aroused band, and very aroused draws from the same pool.

The weights (how much a flirty message, an insult or a turn is worth)
are the `AROUSAL_*`, `PUT_OFF_*`, `OFF_PUTTING`, `HOSTILE_*` and
`INTIMATE_HOLD` numbers at the top of
`mind/mood/exchange.py` (the question itself is in
`mind/mood/appraise.py`). To tune them without code: `mood.hurt` (how
hard an insult lands, default 2) and `mood.forgive` (how fast warmth climbs
back up from below the resting warmth, default 0.5), in
[Companion](companion.md).

## The moods file

What each mood *is* lives in `agent/moods.json`, not in code. Edit it
and the next turn picks it up; a typo keeps the last good version and
`/mood` tells you what's wrong.

```json
"energy": { "edges": [-0.20, 0.35], "words": ["tired", "even", "wired"] },
"warmth": { "edges": [-0.20, 0.35, 0.66], "words": ["cool", "neutral", "warm", "very warm"] },
"grid": [["sad", "annoyed", "mad"], ...],
"states": {
  "sleepy": {
    "lines": ["sleepy and comfortable", "..."],
    "face":  { "relaxed": 0.35, "happy": 0.15 },
    "voice": { "speed": 0.95, "pitch": -0.3 },
    "private": false
  }
}
```

- **edges** are where one band ends and the next begins, low to high.
  The grid needs one more row than warmth has edges and one more mood
  per row than energy has edges, so adding a mood means adding an edge.
- **lines** are what the prompt gets, rotated so the same
  sentence doesn't come twice running. Write them as a state, not as
  feelings about the user: "warm and affectionate", not "openly fond of
  him". A line that says how she feels about the user hands the model a
  conclusion to act out, where a state leaves it to the conversation.
  Plain everyday words work best: clinical ones get reported back as a
  status, coy ones make it coy, and physical details get copied into
  her replies as actions. The grudge row is the exception: its lines say
  what happened ("he hasn't made it right"), which is what the grudge
  rules need.
- **face** is what the portrait shows: `happy`, `relaxed`, `sad`,
  `angry`, `surprised`, `blush`, each 0-1, and `lids`: the half-lidded
  look (0.5 from aroused up), capped at 0.7 so the eyes never just shut. In
  a mood it comes in moments: the eyes stay mostly open and every 8-20
  seconds there's a glance with them lowered for a few seconds, since
  held all the time it reads as sleepy. In a feeling (playful) it holds
  for the feeling's few seconds. Blinks happen on top either way.
- **voice** is a speed multiplier and a pitch shift in semitones, still
  capped at ±7% and ±0.45.
- **idle** is gestures played now and then in that mood, half
  the time instead of the everyday idle ones (gestures marked `idle`,
  each for the mood bands it suits: no stretching while very aroused, no
  bouncing while mad). Luna's own list is in the gesture files
  instead (`idle: ['sleepy', 'tired']` in `stretch.js`, the pose studio's
  Details tab), so everything about a gesture is sorted in one place; a
  list here is added to theirs. See `idle` in [Gestures](gestures.md).
- **emote** pops up beside the avatar's head now and then in that mood (every
  3-6 minutes): `"hearts"` from aroused up, `"anger"` for annoyed
  and mad. See Emotes.
- **private** keeps a mood out of stream chat and Discord turns: there
  the prompt gets the nearest mood in the same row that isn't private.

**feelings** are the quick ones, below.

`/mood` shows the current state and what moved it recently, `/mood reset`
puts it back to baseline for the hour, and `/set mood.enabled false`
turns the whole thing off: the header row disappears with it.

## Reading the exchange

The one signal that asks the model instead of reading the session, and
the only one that costs anything: after the reply, a short background
call reads your message and the reply and returns one line.
An everyday message reads:

```
0 = = none 0 normal
```

Your warmth, the warmth mark, flirting and heaviness rate **your
message alone**; the reply only feeds energy and the feeling. (It used
to read them side by side with a sample line of `2 + + laughing 1`, and
the model copied it: nearly every message came back affectionate and
flirty, a web search included, so the values never came down.)
`/mood check` runs your last 20 exchanges (`/mood check 40` for more)
through the old reading and the new and shows both side by side, so you
can see what it does on your model. Nothing in the mood moves.

- **how warm your message was**, 0-3, the warmth rating below
- **energy**, `-` `=` `+`: did the exchange lower or raise energy
- **warmth**, `-` `=` `+`: `-` when your message insults or belittles the agent
  (name-calling, "worthless"), however it was answered and even as a joke or
  a test; never for bluntness or swearing at something else
- **a feeling** from the `feelings` list in the moods file, or none

The feeling shows on the avatar's face for a few seconds (and plays its gesture,
if it has one), then gives the slow dials a small push:

```json
"laughing": { "face": { "happy": 1.0 }, "gesture": "bounce", "nudge": [0.06, 0.04] }
```

Add a feeling to the file and the model is offered it on the next turn.
It runs while the reply is still playing, so a laugh lands with the words.

### Heavy moments

The same line ends with one more word: how heavy your message was.

- `normal`: everyday, even annoyed or joking ("this bug is killing me")
- `rough`: a bad day, stress, feeling down
- `heavy`: really not okay

It's read by meaning, not a word list, and the heaviest thing in the
message counts, even when it's said in passing at the end. `heavy`
counts at once; `rough` needs two in a row; two normal messages step it
down a level, and two quiet hours clear it.

While it lasts, the prompt gets one more line next to the mood
line, about being present: listen more than fix, no advice or lectures
unless asked, don't push advice or cheer, follow your lead in the conversation, it's fine
to just keep you company, and reminders and tasks go ahead as usual. No
helplines, no canned safety text, no checklist of questions.

**Nothing else changes.** The dials, arousal, the grudge and
walking away all carry on as they are; the line only describes what's
going on, and the model takes it from there. Only your own messages count, not a
guest's, it never shows while a guest is talking, and stream chat never
sees it. A touch on the portrait doesn't count as a message. `/mood`
shows it and `/mood reset` clears it.

Tasks the agent set itself still get done. While it lasts, a task's turn
says to do the job first and keep what's said about it short and gentle, so
"don't push anything" isn't read as "leave the job".

Both lines and the switch can be changed in `agent/moods.json`
(`{user}`, `{them}` and `{their}` are filled in):

```json
"heavy": {
  "enabled": true,
  "rough": "{user} has had a rough time today. ...",
  "heavy": "{user} is having a really hard time right now. ..."
}
```

`"enabled": false` and nothing is added.

### Friendly messages

This started as a word list and that was the wrong shape. The
vocabulary of affection is *personal*: "good kitty" is one household's
phrase, and nobody else's spelling mistakes belong hard-coded in your
assistant. A model knows warmth in any wording and any language, which
is the whole job.

Three rules keep it from being a button:

- **The warmth rating is your message, not the exchange.** Whether the reply
  was warm isn't the question.
- **Repeats fade.** The fifth kind word in a row is worth a fifth of
  the first, and it recovers once you stop.
- **Bluntness doesn't lower warmth.** It rates 0, and 0 does nothing:
  the prompt says outright that swearing isn't unfriendly by itself. An
  assistant that cools when you're terse is one you have to manage, and
  warmth drifts back to warm on its own regardless. You never have to be
  nice to get a pleasant assistant; it just registers when you
  are.

Only *your* turns count. Stream chat goes through a different path
entirely, so a viewer being sweet doesn't move the same dial
you do.

It runs on a worker and fails to nothing: a dead model, a timeout, or a
reply in the wrong shape all mean "nothing happened", and the turn
never waits for it. `mood.affection false` switches off just this part,
and with it the only per-turn cost moods have.

The prompt doesn't bring it up unprompted, but if you ask how the agent is
doing it answers from the mood: deflecting a direct question is worse than either
extreme.

One rule the code enforces rather than hopes for: **mood colours tone,
never capability.** There is no state with fewer tools or less help, only
states with a drier tone. That's in the prompt line itself,
and it's the difference between a companion with a bad evening and
software you have to coax.

## Emotes

Little pictures that pop up beside the avatar's head, the anime way, all kept
rare on purpose so they still mean something:

- **hearts** when a compliment really lands, on a touched feeling, and now
  and then while she's aroused
- **sweat** (the big sweat drop) on an embarrassed feeling
- **anger** (the popping vein mark) on an annoyed feeling, now and then
  in the annoyed or mad moods, and while the agent has walked away
- **question** on a curious or confused feeling. All set in
`agent/moods.json`:

```json
"compliment": { "rating": 3, "emote": "hearts" },
"feelings": { "touched": { ..., "emote": "hearts" } },
"states":   { "mad":  { ..., "emote": "anger" } }
```

- **compliment**: an exchange that reads as warm at `rating` or more
  (0-3, see "Friendly messages") shows it once, unless the feeling it
  raised already has its own emote.
- One at a time, at least 30 seconds apart. A mood's own ones come
  every 3-6 minutes. While the agent has walked away, only `walk_away.emote`
  shows (the anger mark).

The portrait draws hearts itself. To use your own art, put a sprite
sheet in `portrait/emotes/hearts.png`: the frames in one row, square
unless `portrait/emotes/hearts.json` says otherwise:

```json
{ "frames": 8, "fps": 12, "size": 0.05, "count": 3 }
```

`size` is how big each one is beside the avatar's head in metres, `count` how
many in a burst, and `motion` how it moves: `float` (drifts up, like
the hearts), `slide` (slips down, like the sweat drop), `throb` (pulses
in place, like the anger mark) or `bob` (pops up and bobs, like the
question mark). A new name (`"emote": "stars"`) only needs its PNG,
and floats unless its JSON says otherwise. The debug page
(`./studio.sh`) has a button for each under **emotes**.
`/set mood.emotes false` turns them off.

## Walking away

On by default, and the one deliberate exception to "tone, never
capability" above: real hostility a few exchanges running makes the agent
stop replying for a while, the way a person would leave the room. Where
Luna is a tool first, `/set mood.walk_away false` turns it off.

- **What counts:** the exchange reading's own "hostile" mark, which it
  gives for being hurtful to the agent, not for bluntness or swearing.
  `walk_away_after` of those (3) in a row tips it. A warm exchange
  clears the count, and half an hour without another wipes it. Every
  reading goes to the log (`[mood] read the exchange: '0 - - hurt 0
  normal' -> ...`), with "hostile 2 of 3" as the count climbs, so a test
  that doesn't trigger a walk-away shows why.
- **Leaving:** the next time you speak, the reply is one short line
  from `walk_away.lines` in `agent/moods.json`. After that, nothing: no
  reply, and no model call for it. On the portrait the avatar
  crosses its arms and turns its head away (`walk_away.hold`, the
  `sulk` gesture) with `walk_away.face`, and holds it, no idle moves,
  until the walk-away ends; then it turns back round. Any connected toy stops
  the moment the agent walks away, even with `stop_on_interrupt` off.
- **While walked away:** stream chat and jobs (games included) get
  nothing. Discord gets "(Luna isn't talking right now.)", with the persona's name, so it doesn't
  look broken. Stop words still stop toys, since they never go
  through the model. Alarms and reminders still ring, in character: they get
  `walk_away.prompt` in place of the usual mood line, so a reminder
  comes out curt and sulky ("It's nine. Meds.") rather than sweet.
- **Coming back:** after `walk_away_minutes` (10), or sooner if what
  you say reads as making up (an apology or something kind). Then the model
  answers that message. Either way
  warmth stays cool for a while and climbs back up on its own.
  `/mood reset` ends it at once.

```json
"mood": { "walk_away": true, "walk_away_after": 3, "walk_away_minutes": 10 }
```
